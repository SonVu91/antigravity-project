"""Phân tích JSON dump từ SketchUp ABF và sinh báo cáo đối chiếu chuẩn xưởng (Task 18 — GĐ 2).

Nguyên tắc bất biến (docs/tech-document-v5.5.1.md):
- Chỉ đọc và đối chiếu không xâm lấn; KHÔNG tự động ghi đè chuẩn GĐ 1 (ván chính 17.0mm, hậu 9.0mm).
- Mọi khác biệt đều được gắn cờ DIFF_NEED_APPROVAL để người dùng duyệt trước khi áp dụng cho Task 19.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

GD1_PRIMARY_BOARD_THICKNESS_MM = 17.0
GD1_BACK_BOARD_THICKNESS_MM = 9.0
MAX_SAMPLE_VALUES = 5


def _round_half_mm(value: float) -> float:
    return round(float(value) * 2.0) / 2.0


def _is_abf_name(dict_name: str) -> bool:
    return "abf" in str(dict_name).lower()


def _merge_dict_samples(
    bucket: Dict[str, Dict[str, Any]],
    dict_name: str,
    key: str,
    values: List[Any],
) -> None:
    entry = bucket.setdefault(dict_name, {"keys": [], "sample_values": {}})
    if key not in entry["keys"]:
        entry["keys"].append(key)
    samples = entry["sample_values"].setdefault(key, [])
    for val in values:
        if len(samples) >= MAX_SAMPLE_VALUES:
            break
        if val not in samples:
            samples.append(val)


def _ingest_attr_dicts(
    target_level: Dict[str, Dict[str, Dict[str, Any]]],
    attr_dicts: Optional[Dict[str, Any]],
) -> None:
    if not isinstance(attr_dicts, dict):
        return
    for dict_name, payload in attr_dicts.items():
        if not isinstance(payload, dict):
            continue
        group_key = "abf" if _is_abf_name(dict_name) else "other"
        bucket = target_level[group_key]
        # Hỗ trợ cả dạng face_attrs_summary: {"face_count": N, "keys": {k: [v1, v2]}}
        if "keys" in payload and isinstance(payload["keys"], dict) and (
            set(payload.keys()).issubset({"face_count", "keys"})
        ):
            for k, sample_list in payload["keys"].items():
                vals = sample_list if isinstance(sample_list, list) else [sample_list]
                _merge_dict_samples(bucket, str(dict_name), str(k), vals)
        else:
            for k, v in payload.items():
                _merge_dict_samples(bucket, str(dict_name), str(k), [v])


def _finalize_dict_level(level_data: Dict[str, Dict[str, Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {"abf": {}, "other": {}}
    for grp in ("abf", "other"):
        for dict_name in sorted(level_data[grp].keys()):
            entry = level_data[grp][dict_name]
            out[grp][dict_name] = {
                "keys": sorted(entry["keys"]),
                "sample_values": {k: entry["sample_values"].get(k, []) for k in sorted(entry["keys"])},
            }
    return out


def _compare_thickness_gd1(
    field: str,
    detected: Optional[float],
    gd1_value: float,
) -> Dict[str, Any]:
    if detected is None:
        status = "MISSING"
    elif abs(float(detected) - gd1_value) <= 0.01:
        status = "MATCH"
    else:
        status = "DIFF_NEED_APPROVAL"
    return {
        "field": field,
        "gd1_value_mm": gd1_value,
        "detected_value_mm": detected,
        "status": status,
    }


def extract_abf_standards(dump_data: Dict[str, Any]) -> Dict[str, Any]:
    """Trích xuất thống kê độ dày, vật liệu, tag, cấu trúc ABF và cụm đồ từ JSON dump."""
    boards: List[Dict[str, Any]] = list(dump_data.get("boards") or [])
    model_info: Dict[str, Any] = dict(dump_data.get("model_info") or {})

    thickness_counter: Counter[float] = Counter()
    material_counter: Counter[str] = Counter()
    layer_counter: Counter[str] = Counter()

    raw_dicts: Dict[str, Dict[str, Dict[str, Dict[str, Any]]]] = {
        "model": {"abf": {}, "other": {}},
        "entity": {"abf": {}, "other": {}},
        "face": {"abf": {}, "other": {}},
    }
    _ingest_attr_dicts(raw_dicts["model"], model_info.get("model_attrs"))

    groups_acc: Dict[str, Dict[str, Any]] = {}

    for board in boards:
        if not isinstance(board, dict):
            continue

        # 1. Độ dày ván (làm tròn bước 0.5mm)
        thickness_val: Optional[float] = None
        sorted_dims = board.get("sorted_dims_mm")
        if isinstance(sorted_dims, list) and len(sorted_dims) >= 1:
            thickness_val = _round_half_mm(float(sorted_dims[0]))
        elif board.get("thickness_mm") is not None:
            thickness_val = _round_half_mm(float(board["thickness_mm"]))

        if thickness_val is not None:
            thickness_counter[thickness_val] += 1

        # 2. Material & Tag/Layer
        mat = board.get("material_name")
        mat_label = str(mat).strip() if mat and str(mat).strip() else "<unassigned>"
        material_counter[mat_label] += 1

        layer = board.get("layer_tag")
        layer_label = str(layer).strip() if layer and str(layer).strip() else "Untagged"
        layer_counter[layer_label] += 1

        # 3. AttributeDictionaries ở cấp instance/definition & face
        _ingest_attr_dicts(raw_dicts["entity"], board.get("instance_attrs"))
        _ingest_attr_dicts(raw_dicts["entity"], board.get("definition_attrs"))
        _ingest_attr_dicts(raw_dicts["face"], board.get("face_attrs_summary"))
        _ingest_attr_dicts(raw_dicts["face"], board.get("face_attrs"))

        # 4. Gom cụm theo phần tử đầu tiên của parent_path
        parent_path = board.get("parent_path")
        if isinstance(parent_path, list) and len(parent_path) > 0 and str(parent_path[0]).strip():
            group_name = str(parent_path[0]).strip()
        else:
            fallback_name = str(board.get("name") or board.get("definition_name") or "").strip()
            group_name = fallback_name if fallback_name else "<root>"

        grp = groups_acc.setdefault(
            group_name,
            {
                "name": group_name,
                "board_count": 0,
                "world_bbox_mm": None,
            },
        )
        grp["board_count"] += 1

        bbox = board.get("world_bbox_mm")
        if isinstance(bbox, list) and len(bbox) == 6:
            nums = [float(x) for x in bbox]
            if grp["world_bbox_mm"] is None:
                grp["world_bbox_mm"] = nums
            else:
                cur = grp["world_bbox_mm"]
                grp["world_bbox_mm"] = [
                    min(cur[0], nums[0]),
                    min(cur[1], nums[1]),
                    min(cur[2], nums[2]),
                    max(cur[3], nums[3]),
                    max(cur[4], nums[4]),
                    max(cur[5], nums[5]),
                ]

    # Sắp xếp histogram độ dày giảm dần theo số lượng
    thickness_histogram: Dict[str, int] = {
        f"{t:.1f}": count
        for t, count in sorted(thickness_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    }

    # Gợi ý độ dày ván chính (15..20mm) & ván hậu (5..12mm)
    primary_candidates = [
        (t, c) for t, c in thickness_counter.items() if 15.0 <= t <= 20.0
    ]
    primary_board_thickness_mm: Optional[float] = (
        max(primary_candidates, key=lambda kv: (kv[1], kv[0]))[0]
        if primary_candidates
        else None
    )

    back_candidates = [
        (t, c) for t, c in thickness_counter.items() if 5.0 <= t <= 12.0
    ]
    back_board_thickness_mm: Optional[float] = (
        max(back_candidates, key=lambda kv: (kv[1], -kv[0]))[0]
        if back_candidates
        else None
    )

    material_counts = dict(sorted(material_counter.items(), key=lambda kv: (-kv[1], kv[0])))
    layer_counts = dict(sorted(layer_counter.items(), key=lambda kv: (-kv[1], kv[0])))

    abf_dictionaries = {
        "model": _finalize_dict_level(raw_dicts["model"]),
        "entity": _finalize_dict_level(raw_dicts["entity"]),
        "face": _finalize_dict_level(raw_dicts["face"]),
    }

    top_level_groups: List[Dict[str, Any]] = []
    for grp_name, grp in sorted(groups_acc.items(), key=lambda kv: (-kv[1]["board_count"], kv[0])):
        bbox = grp["world_bbox_mm"]
        overall_dims = None
        if bbox is not None:
            bbox_rounded = [round(v, 1) for v in bbox]
            overall_dims = {
                "width_mm": round(bbox[3] - bbox[0], 1),
                "depth_mm": round(bbox[4] - bbox[1], 1),
                "height_mm": round(bbox[5] - bbox[2], 1),
            }
        else:
            bbox_rounded = None
        top_level_groups.append(
            {
                "name": grp_name,
                "board_count": grp["board_count"],
                "world_bbox_mm": bbox_rounded,
                "overall_dims_mm": overall_dims,
            }
        )

    primary_diff = _compare_thickness_gd1(
        "primary_board_thickness_mm",
        primary_board_thickness_mm,
        GD1_PRIMARY_BOARD_THICKNESS_MM,
    )
    back_diff = _compare_thickness_gd1(
        "back_board_thickness_mm",
        back_board_thickness_mm,
        GD1_BACK_BOARD_THICKNESS_MM,
    )

    statuses = {primary_diff["status"], back_diff["status"]}
    if "DIFF_NEED_APPROVAL" in statuses:
        overall_diff_status = "DIFF_NEED_APPROVAL"
    elif statuses == {"MATCH"}:
        overall_diff_status = "MATCH"
    else:
        overall_diff_status = "INCOMPLETE"

    diff_against_gd1 = {
        "overall_status": overall_diff_status,
        "primary_board_thickness_mm": primary_diff,
        "back_board_thickness_mm": back_diff,
    }

    return {
        "model_title": model_info.get("title", ""),
        "model_path": model_info.get("path", ""),
        "mode": dump_data.get("mode", "abf_only"),
        "board_fallback": bool(dump_data.get("board_fallback", False)),
        "board_count": len(boards),
        "thickness_histogram": thickness_histogram,
        "primary_board_thickness_mm": primary_board_thickness_mm,
        "back_board_thickness_mm": back_board_thickness_mm,
        "material_counts": material_counts,
        "layer_counts": layer_counts,
        "abf_dictionaries": abf_dictionaries,
        "top_level_groups": top_level_groups,
        "diff_against_gd1": diff_against_gd1,
    }


def _format_sample_preview(samples: List[Any]) -> str:
    if not samples:
        return "—"
    parts = [repr(s) if isinstance(s, (dict, list)) else str(s) for s in samples[:MAX_SAMPLE_VALUES]]
    text = ", ".join(parts)
    return text.replace("|", "\\|").replace("\n", " ")


def render_abf_summary_markdown(standards: Dict[str, Any], source_name: str = "") -> str:
    """Sinh báo cáo Markdown tiếng Việt đối chiếu tiêu chuẩn xưởng ABF với GĐ 1."""
    title_source = source_name or standards.get("model_title") or standards.get("model_path") or "Unknown SKP"
    lines: List[str] = [
        f"# Báo Cáo Quét Chuẩn Xưởng ABF — `{title_source}`",
        "",
        f"- **Chế độ quét:** `{standards.get('mode', 'abf_only')}` (fallback tấm ván: `{standards.get('board_fallback', False)}`)",
        f"- **Tổng số tấm trích xuất:** **{standards.get('board_count', 0)}** tấm",
        f"- **Gợi ý ván chính (15..20mm):** `{standards.get('primary_board_thickness_mm')}` mm",
        f"- **Gợi ý ván hậu (5..12mm):** `{standards.get('back_board_thickness_mm')}` mm",
        "",
        "## 1. Thống kê độ dày ván",
        "",
        "| Độ dày (mm) | Số lượng tấm |",
        "| --- | ---: |",
    ]

    hist = standards.get("thickness_histogram") or {}
    if hist:
        for thick_str, count in hist.items():
            lines.append(f"| `{thick_str} mm` | {count} |")
    else:
        lines.append("| *(Không có dữ liệu)* | 0 |")

    lines.extend(
        [
            "",
            "## 2. Thống kê Material & Tag/Layer",
            "",
            "### Material",
            "| Tên Material | Số tấm |",
            "| --- | ---: |",
        ]
    )
    mat_counts = standards.get("material_counts") or {}
    if mat_counts:
        for mat, count in mat_counts.items():
            lines.append(f"| `{mat}` | {count} |")
    else:
        lines.append("| *(Không có dữ liệu)* | 0 |")

    lines.extend(
        [
            "",
            "### Tag / Layer",
            "| Tên Tag/Layer | Số tấm |",
            "| --- | ---: |",
        ]
    )
    layer_counts = standards.get("layer_counts") or {}
    if layer_counts:
        for layer, count in layer_counts.items():
            lines.append(f"| `{layer}` | {count} |")
    else:
        lines.append("| *(Không có dữ liệu)* | 0 |")

    lines.extend(
        [
            "",
            "## 3. Cấu trúc `AttributeDictionaries` của ABF",
            "",
            "| Cấp độ | Nhóm | Dictionary | Khóa (Key) | Giá trị mẫu |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    abf_dicts = standards.get("abf_dictionaries") or {}
    dict_rows = 0
    for level in ("model", "entity", "face"):
        level_data = abf_dicts.get(level) or {}
        for grp in ("abf", "other"):
            group_dicts = level_data.get(grp) or {}
            for dict_name, info in group_dicts.items():
                keys = info.get("keys") or []
                sample_map = info.get("sample_values") or {}
                if not keys:
                    lines.append(f"| `{level}` | `{grp}` | `{dict_name}` | *(trống)* | — |")
                    dict_rows += 1
                else:
                    for key in keys:
                        preview = _format_sample_preview(sample_map.get(key) or [])
                        lines.append(f"| `{level}` | `{grp}` | `{dict_name}` | `{key}` | {preview} |")
                        dict_rows += 1
    if dict_rows == 0:
        lines.append("| — | — | *(Không phát hiện AttributeDictionary)* | — | — |")

    lines.extend(
        [
            "",
            "## 4. Danh sách cụm đồ tìm thấy (Top-level Groups)",
            "",
            "| Cụm đồ | Số tấm | Kích thước tổng W × D × H (mm) |",
            "| --- | ---: | --- |",
        ]
    )
    groups = standards.get("top_level_groups") or []
    if groups:
        for grp in groups:
            dims = grp.get("overall_dims_mm")
            if isinstance(dims, dict):
                dim_str = f"{dims['width_mm']} × {dims['depth_mm']} × {dims['height_mm']}"
            else:
                dim_str = "—"
            lines.append(f"| `{grp['name']}` | {grp['board_count']} | {dim_str} |")
    else:
        lines.append("| *(Không có cụm đồ)* | 0 | — |")

    diff = standards.get("diff_against_gd1") or {}
    overall_status = diff.get("overall_status", "INCOMPLETE")
    lines.extend(
        [
            "",
            "## 5. Điểm khác biệt cần anh duyệt so với GĐ 1",
            "",
            f"- **Trạng thái tổng hợp:** `{overall_status}`",
            "",
            "| Hạng mục | Chuẩn GĐ 1 (mm) | Thực tế file `.skp` (mm) | Trạng thái |",
            "| --- | ---: | ---: | --- |",
        ]
    )
    for key, label in (
        ("primary_board_thickness_mm", "Độ dày ván chính"),
        ("back_board_thickness_mm", "Độ dày ván hậu"),
    ):
        item = diff.get(key) or {}
        gd1_val = item.get("gd1_value_mm", "—")
        det_val = item.get("detected_value_mm")
        det_str = f"{det_val}" if det_val is not None else "*(không tìm thấy)*"
        st = item.get("status", "MISSING")
        lines.append(f"| {label} | `{gd1_val}` | `{det_str}` | **`{st}`** |")

    if overall_status == "DIFF_NEED_APPROVAL":
        lines.extend(
            [
                "",
                "> **Cảnh báo cần duyệt (`DIFF_NEED_APPROVAL`):** File xưởng có thông số độ dày khác chuẩn GĐ 1. Hệ thống **KHÔNG tự ghi đè** cấu hình GĐ 1; vui lòng xác nhận trước khi áp dụng sang bộ xuất `.skp` ABF (Task 19).",
            ]
        )

    return "\n".join(lines) + "\n"
