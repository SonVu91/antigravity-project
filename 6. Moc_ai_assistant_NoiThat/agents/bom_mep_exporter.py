"""Bộ xuất Bóc Tách Vật Tư (BOM Excel/CSV) & Tờ Chốt Kỹ Thuật 2D + Điểm Chờ MEP (SVG/HTML) — MỘC v6.

- `export_bom_report(compiled, spec, out_dir)`:
  Tính diện tích (m2) & số tấm từng loại ván ABF từ `build_abf_export_payload`,
  tính mét dài (m) mặt đá & kính ốp bếp, tổng hợp danh sách phụ kiện/thiết bị hãng
  từ `catalog_loader`, xuất ra `BOM_<cabinet_id>.csv` (UTF-8-SIG) và `BOM_<cabinet_id>.json`.
- `export_mep_2d_sheet(compiled, spec, out_dir)`:
  Tính điểm chờ Điện/Nước chuẩn kỹ thuật (tọa độ X từ mép trái tủ, cao độ Z tính từ sàn FLOOR;
  riêng Máy rửa bát đẩy toàn bộ điện & cấp thoát nước sang khoang kề bên ưu tiên SINK),
  xuất bản vẽ mặt đứng 2D `MEP_2D_<cabinet_id>.svg` và `MEP_2D_<cabinet_id>.html` sẵn in PDF.
"""

from __future__ import annotations

import csv
import html
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agents.catalog_loader import get_item_by_code
from agents.schemas import CabinetSpec, CompiledCabinet, ModuleSpec
from agents.skp_exporter import build_abf_export_payload, sanitize_ascii_filename

STANDARD_SHEET_AREA_M2 = 1.22 * 2.44  # 2.9768 m2 (khổ ván tiêu chuẩn 1220x2440mm)

ROLE_LABELS_VI: Dict[str, str] = {
    "SINK": "Chậu rửa",
    "COOKTOP": "Bếp từ",
    "HOOD": "Hút mùi",
    "DISHWASHER": "Máy rửa bát",
    "DISH_RACK": "Giá bát",
    "POT_DRAWER": "Giá xoong nồi",
    "KNIFE_BOARD": "Giá dao thớt",
    "PULLOUT_SPICE": "Giá gia vị",
    "RICE_BIN": "Thùng gạo",
    "TRASH_BIN": "Thùng rác",
    "PREP": "Sơ chế",
    "BASE_STORAGE": "Khoang dưới",
    "UPPER_STORAGE": "Khoang trên",
    "OVEN": "Lò nướng",
    "FRIDGE": "Tủ lạnh",
    "HANGING_LONG": "Treo áo dài",
    "HANGING_DOUBLE": "Treo 2 tầng",
    "FOLDING": "Đồ gập",
    "TROUSER_RACK": "Giá quần âu",
}


def _polygon_area_mm2(pts: List[List[float]]) -> float:
    """Tính diện tích đa giác 2D (mm2) theo công thức Shoelace."""
    if not pts or len(pts) < 3:
        return 0.0
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = float(pts[i][0]), float(pts[i][1])
        x2, y2 = float(pts[(i + 1) % n][0]), float(pts[(i + 1) % n][1])
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def _compute_part_face_area_m2(part: Dict[str, Any]) -> float:
    """Tính diện tích bề mặt cắt ván (m2) của 1 tấm ván trong ABF payload."""
    geom_type = str(part.get("geom_type", "BOX")).upper()
    if geom_type == "EXTRUDED_POLY" and part.get("outer_2d"):
        outer_area = _polygon_area_mm2(part["outer_2d"])
        hole_area = sum(_polygon_area_mm2(h) for h in (part.get("holes_2d") or []))
        net_mm2 = max(0.0, outer_area - hole_area)
        return net_mm2 / 1_000_000.0

    size = part.get("size") or {}
    dims = sorted([float(size.get("w", 0.0)), float(size.get("d", 0.0)), float(size.get("h", 0.0))])
    # dims[0] là độ dày tấm (8mm / 17mm), dims[1] * dims[2] là diện tích bề mặt tấm
    return (dims[1] * dims[2]) / 1_000_000.0


def export_bom_report(
    compiled: CompiledCabinet,
    spec: CabinetSpec,
    out_dir: Path,
    base_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Tính toán bóc tách vật tư BOM từ ABF payload & Catalog, xuất file CSV (UTF-8-SIG) + JSON."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    payload = build_abf_export_payload(compiled, spec)
    cabinet_id = sanitize_ascii_filename(payload.get("cabinet_id") or spec.moc_cabinet_id)

    boards_by_material: Dict[str, Dict[str, Any]] = {}
    countertop_linear_m = 0.0
    backsplash_linear_m = 0.0
    total_board_count = 0
    total_board_area_m2 = 0.0

    for part in payload.get("parts", []):
        role_u = str(part.get("role", "")).strip().upper()
        size = part.get("size") or {}
        if role_u == "COUNTERTOP":
            countertop_linear_m += float(size.get("w", 0.0)) / 1000.0
        elif role_u == "BACKSPLASH":
            backsplash_linear_m += float(size.get("w", 0.0)) / 1000.0

        if part.get("is_board") is True:
            mat_name = str(part.get("material_name") or "Mdf Thung 17mm")
            area_m2 = _compute_part_face_area_m2(part)
            total_board_count += 1
            total_board_area_m2 += area_m2
            entry = boards_by_material.setdefault(
                mat_name,
                {
                    "material_name": mat_name,
                    "board_count": 0,
                    "area_m2": 0.0,
                    "estimated_sheets_1220x2440": 0.0,
                },
            )
            entry["board_count"] += 1
            entry["area_m2"] += area_m2

    boards_summary: List[Dict[str, Any]] = []
    for mat_name, entry in sorted(boards_by_material.items()):
        area_r = round(entry["area_m2"], 4)
        # Ước tính số tấm nguyên 1220x2440 có tính hệ số hao hụt cắt nesting 15%
        sheets_est = round((area_r * 1.15) / STANDARD_SHEET_AREA_M2, 2)
        boards_summary.append(
            {
                "material_name": mat_name,
                "board_count": entry["board_count"],
                "area_m2": area_r,
                "estimated_sheets_1220x2440": sheets_est,
            }
        )

    # Tổng hợp danh sách phụ kiện & thiết bị hãng theo module.hardware_code
    hw_grouped: Dict[Tuple[str, float], Dict[str, Any]] = {}
    for mod in spec.modules:
        if not mod.hardware_code:
            continue
        code_raw = str(mod.hardware_code).strip()
        cat_item = get_item_by_code(code_raw, base_dir=base_dir)
        key = (code_raw.upper(), round(float(mod.width), 1))
        if key not in hw_grouped:
            hw_grouped[key] = {
                "code": cat_item.code if cat_item else code_raw,
                "brand": cat_item.brand if cat_item else "Custom",
                "name_vi": cat_item.name_vi if cat_item else f"Phụ kiện tùy chỉnh ({mod.role})",
                "role": str(mod.role or "").upper(),
                "tier": mod.tier,
                "module_width_mm": round(float(mod.width), 1),
                "quantity": 0,
                "module_ids": [],
            }
        hw_grouped[key]["quantity"] += 1
        hw_grouped[key]["module_ids"].append(mod.id)

    hardware_items = sorted(hw_grouped.values(), key=lambda x: (x["tier"], x["code"], x["module_width_mm"]))

    csv_path = out_path / f"BOM_{cabinet_id}.csv"
    json_path = out_path / f"BOM_{cabinet_id}.json"

    # Ghi file CSV UTF-8-SIG chuẩn mở trực tiếp bằng Excel Windows
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["MỘC STUDIO v6 — BẢNG BÓC TÁCH VẬT TƯ (BOM)"])
        writer.writerow(["Mã tủ", cabinet_id, "Phòng", spec.room_name, "Loại tủ", spec.cabinet_type])
        writer.writerow([])

        writer.writerow(["1. TỔNG HỢP VÁN CÔNG NGHIỆP (CHUẨN ABF)"])
        writer.writerow(["Loại ván ABF", "Số tấm", "Diện tích thực (m2)", "Ước tính khổ 1220x2440 (+15% hao hụt)"])
        for row in boards_summary:
            writer.writerow(
                [
                    row["material_name"],
                    row["board_count"],
                    f"{row['area_m2']:.4f}",
                    f"{row['estimated_sheets_1220x2440']:.2f}",
                ]
            )
        writer.writerow(["TỔNG CỘNG VÁN", total_board_count, f"{total_board_area_m2:.4f}", ""])
        writer.writerow([])

        writer.writerow(["2. ĐÁ MẶT BẾP & KÍNH ỐP BẾP"])
        writer.writerow(["Hạng mục", "Mét dài (m)"])
        writer.writerow(["Mặt đá bếp (COUNTERTOP)", f"{countertop_linear_m:.3f}"])
        writer.writerow(["Kính ốp bếp (BACKSPLASH)", f"{backsplash_linear_m:.3f}"])
        writer.writerow([])

        writer.writerow(["3. DANH SÁCH PHỤ KIỆN & THIẾT BỊ HÃNG"])
        writer.writerow(["Mã hãng", "Thương hiệu", "Tên tiếng Việt", "Công năng", "Tầng", "Rộng khoang (mm)", "Số lượng", "Mã khoang"])
        for hw in hardware_items:
            writer.writerow(
                [
                    hw["code"],
                    hw["brand"],
                    hw["name_vi"],
                    hw["role"],
                    hw["tier"],
                    hw["module_width_mm"],
                    hw["quantity"],
                    ", ".join(hw["module_ids"]),
                ]
            )

    report: Dict[str, Any] = {
        "cabinet_id": cabinet_id,
        "room_name": spec.room_name,
        "cabinet_type": spec.cabinet_type,
        "total_board_count": total_board_count,
        "total_board_area_m2": round(total_board_area_m2, 4),
        "boards_by_material": boards_summary,
        "countertop_linear_m": round(countertop_linear_m, 3),
        "backsplash_linear_m": round(backsplash_linear_m, 3),
        "hardware_items": hardware_items,
        "csv_path": str(csv_path),
        "json_path": str(json_path),
    }

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


# ---------------------------------------------------------------------------
# Tờ Chốt Kỹ Thuật 2D & Điểm Chờ MEP (SVG + HTML sẵn in PDF)
# ---------------------------------------------------------------------------

def _module_bounds_by_tier(spec: CabinetSpec) -> Dict[str, List[Dict[str, Any]]]:
    """Tính tọa độ X (x0, x1, center_x) cho từng khoang BASE/FULL và UPPER."""
    result: Dict[str, List[Dict[str, Any]]] = {"BASE": [], "UPPER": []}
    for tier_key, tier_filter in (("BASE", {"BASE", "FULL"}), ("UPPER", {"UPPER"})):
        cursor = 0.0
        for mod in spec.modules:
            if mod.tier not in tier_filter:
                continue
            w = float(mod.width)
            x0 = cursor
            x1 = cursor + w
            result[tier_key].append(
                {
                    "module": mod,
                    "id": mod.id,
                    "role": str(mod.role or "").strip().upper(),
                    "tier": mod.tier,
                    "width": w,
                    "x0": round(x0, 2),
                    "x1": round(x1, 2),
                    "center_x": round(0.5 * (x0 + x1), 2),
                    "hardware_code": mod.hardware_code,
                }
            )
            cursor = x1
    return result


def compute_mep_points(spec: CabinetSpec, compiled: Optional[CompiledCabinet] = None) -> List[Dict[str, Any]]:
    """Tính danh sách điểm chờ MEP chuẩn kỹ thuật (tọa độ X từ mép trái tủ, cao độ Z từ FLOOR)."""
    bounds = _module_bounds_by_tier(spec)
    base_list = bounds["BASE"]
    upper_list = bounds["UPPER"]

    sink_entry = next((b for b in base_list if b["role"] == "SINK"), None)
    mep_list: List[Dict[str, Any]] = []

    for idx, b in enumerate(base_list):
        role = b["role"]
        cx = b["center_x"]
        mod_id = b["id"]

        if role == "SINK":
            mep_list.append(
                {
                    "type": "NUOC",
                    "code": "CAP_NUOC_NONG_LANH",
                    "module_id": mod_id,
                    "x": round(cx - 50.0, 1),
                    "elevation_z": 550.0,
                    "ref_z": "FLOOR",
                    "label": "Cấp nước nóng/lạnh chậu rửa",
                }
            )
            mep_list.append(
                {
                    "type": "NUOC",
                    "code": "THOAT_NUOC_CHAU",
                    "module_id": mod_id,
                    "x": round(cx + 40.0, 1),
                    "elevation_z": 450.0,
                    "ref_z": "FLOOR",
                    "label": "Thoát nước chậu rửa (Ø48/60)",
                }
            )
            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "O_CAM_MAY_LOC_NUOC",
                    "module_id": mod_id,
                    "x": round(cx + 120.0 if b["width"] >= 500.0 else cx, 1),
                    "elevation_z": 550.0,
                    "ref_z": "FLOOR",
                    "label": "Ổ cắm máy lọc nước (chống ẩm)",
                }
            )
        elif role == "DISHWASHER":
            # QUY TẮC BẮT BUỘC: Không đặt điện/nước sau lưng MRB! Đẩy sang khoang kề bên (ưu tiên SINK).
            target = sink_entry
            if target is None:
                neighbors = []
                if idx > 0:
                    neighbors.append(base_list[idx - 1])
                if idx + 1 < len(base_list):
                    neighbors.append(base_list[idx + 1])
                target = neighbors[0] if neighbors else None

            if target is not None:
                # Đặt lệch về phía mép gần máy rửa bát bên trong lòng khoang mục tiêu
                if target["center_x"] > cx:
                    mrb_elec_x = round(target["x0"] + min(120.0, target["width"] * 0.25), 1)
                    mrb_water_x = round(target["x0"] + min(200.0, target["width"] * 0.40), 1)
                else:
                    mrb_elec_x = round(target["x1"] - min(120.0, target["width"] * 0.25), 1)
                    mrb_water_x = round(target["x1"] - min(200.0, target["width"] * 0.40), 1)
                target_id = target["id"]
                target_role = target["role"]
            else:
                mrb_elec_x = round(cx, 1)
                mrb_water_x = round(cx, 1)
                target_id = mod_id
                target_role = role

            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "O_CAM_MAY_RUA_BAT",
                    "module_id": mod_id,
                    "placed_in_module_id": target_id,
                    "x": mrb_elec_x,
                    "elevation_z": 500.0,
                    "ref_z": "FLOOR",
                    "label": f"Ổ cắm Máy rửa bát (đẩy sang khoang {target_role} {target_id})",
                }
            )
            mep_list.append(
                {
                    "type": "NUOC",
                    "code": "CAP_THOAT_MAY_RUA_BAT",
                    "module_id": mod_id,
                    "placed_in_module_id": target_id,
                    "x": mrb_water_x,
                    "elevation_z": 450.0,
                    "ref_z": "FLOOR",
                    "label": f"Cấp/thoát nước Máy rửa bát (đẩy sang khoang {target_role} {target_id})",
                }
            )
        elif role == "COOKTOP":
            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "O_CAM_BEP_TU",
                    "module_id": mod_id,
                    "x": round(cx, 1),
                    "elevation_z": 600.0,
                    "ref_z": "FLOOR",
                    "label": "Aptomat / Nguồn riêng Bếp từ (dây 4.0mm2)",
                }
            )
        elif role == "OVEN":
            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "O_CAM_LO_NUONG",
                    "module_id": mod_id,
                    "x": round(cx, 1),
                    "elevation_z": 600.0,
                    "ref_z": "FLOOR",
                    "label": "Ổ cắm nguồn riêng Lò nướng",
                }
            )
        elif role == "FRIDGE":
            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "O_CAM_TU_LANH",
                    "module_id": mod_id,
                    "x": round(cx, 1),
                    "elevation_z": 600.0,
                    "ref_z": "FLOOR",
                    "label": "Ổ cắm nguồn riêng Tủ lạnh (24/7)",
                }
            )

    for u in upper_list:
        if u["role"] == "HOOD":
            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "O_CAM_HUT_MUI",
                    "module_id": u["id"],
                    "x": round(u["center_x"], 1),
                    "elevation_z": 2150.0,
                    "ref_z": "FLOOR",
                    "label": "Ổ cắm máy hút mùi (trong lòng khoang hút mùi)",
                }
            )

    return mep_list


def _render_mep_svg(
    spec: CabinetSpec,
    bounds: Dict[str, List[Dict[str, Any]]],
    mep_points: List[Dict[str, Any]],
) -> str:
    """Vẽ sơ đồ mặt đứng 2D kỹ thuật + điểm chờ MEP bằng SVG sắc nét."""
    total_w = float(spec.placement.segments[0].length)
    total_h = float(spec.overrides.total_height or spec.ceiling_height or 2700.0)
    is_kitchen = spec.cabinet_type == "kitchen"

    has_dw = any(b["role"] == "DISHWASHER" for b in bounds["BASE"])
    counter_h = float(spec.overrides.counter_height or (850.0 if has_dw else 820.0))
    backsplash_h = 620.0
    plinth_h = 100.0 if is_kitchen else 80.0
    top_filler_h = 50.0
    upper_z0 = (counter_h + backsplash_h) if is_kitchen else (total_h - top_filler_h - 500.0)
    upper_z1 = total_h - top_filler_h
    base_z0 = plinth_h
    base_z1 = (counter_h - 20.0) if is_kitchen else upper_z0

    # Thiết lập khung vẽ SVG (tỉ lệ thu gọn gọn gàng ~ 1100 x 720 px)
    margin_l = 120.0
    margin_r = 90.0
    margin_t = 90.0
    margin_b = 110.0
    draw_w = 880.0
    scale = draw_w / max(total_w, 1000.0)
    draw_h = total_h * scale
    svg_w = margin_l + draw_w + margin_r
    svg_h = margin_t + draw_h + margin_b

    def sx(x_mm: float) -> float:
        return margin_l + x_mm * scale

    def sy(z_mm: float) -> float:
        return margin_t + (total_h - z_mm) * scale

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.1f} {svg_h:.1f}" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}" style="background:#ffffff;font-family:Segoe UI,Arial,sans-serif;">',
        "<defs>",
        '  <marker id="arr" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">',
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>',
        "  </marker>",
        "</defs>",
        # Tiêu đề
        f'<text x="{margin_l:.1f}" y="34" font-size="18" font-weight="700" fill="#0f172a">'
        f'MỘC STUDIO v6 — TỜ CHỐT MẶT ĐỨNG 2D &amp; ĐIỂM CHỜ MEP: {html.escape(spec.moc_cabinet_id)}</text>',
        f'<text x="{margin_l:.1f}" y="56" font-size="12" fill="#475569">'
        f'Phòng: {html.escape(spec.room_name)} | Phủ bì: Rộng {total_w:.0f}mm × Cao {total_h:.0f}mm | '
        f'Cao độ Z tính từ sàn hoàn thiện (FLOOR = 0mm)</text>',
        # Đường sàn FLOOR
        f'<line x1="{margin_l - 30:.1f}" y1="{sy(0):.1f}" x2="{margin_l + draw_w + 30:.1f}" y2="{sy(0):.1f}" '
        f'stroke="#0f172a" stroke-width="2.2"/>',
        f'<text x="{margin_l - 34:.1f}" y="{sy(0) + 4:.1f}" text-anchor="end" font-size="11" font-weight="600" fill="#0f172a">FLOOR 0</text>',
        # Đường trần
        f'<line x1="{margin_l - 20:.1f}" y1="{sy(total_h):.1f}" x2="{margin_l + draw_w + 20:.1f}" y2="{sy(total_h):.1f}" '
        f'stroke="#94a3b8" stroke-dasharray="6,4" stroke-width="1.2"/>',
        f'<text x="{margin_l - 26:.1f}" y="{sy(total_h) + 4:.1f}" text-anchor="end" font-size="10" fill="#64748b">+{total_h:.0f}</text>',
        # Đường kích thước tổng rộng phía trên
        f'<line x1="{sx(0):.1f}" y1="{margin_t - 18:.1f}" x2="{sx(total_w):.1f}" y2="{margin_t - 18:.1f}" '
        f'stroke="#334155" stroke-width="1.2" marker-start="url(#arr)" marker-end="url(#arr)"/>',
        f'<text x="{sx(total_w * 0.5):.1f}" y="{margin_t - 24:.1f}" text-anchor="middle" font-size="12" font-weight="700" fill="#0f172a">{total_w:.0f} mm</text>',
        # Đường kích thước tổng cao bên phải
        f'<line x1="{margin_l + draw_w + 34:.1f}" y1="{sy(0):.1f}" x2="{margin_l + draw_w + 34:.1f}" y2="{sy(total_h):.1f}" '
        f'stroke="#334155" stroke-width="1.2" marker-start="url(#arr)" marker-end="url(#arr)"/>',
        f'<text x="{margin_l + draw_w + 42:.1f}" y="{sy(total_h * 0.5):.1f}" font-size="11" font-weight="700" fill="#0f172a">{total_h:.0f}</text>',
    ]

    # Vẽ Mặt đá & Kính ốp bếp (nếu là bếp)
    if is_kitchen:
        # Kính ốp bếp
        lines.append(
            f'<rect x="{sx(0):.1f}" y="{sy(counter_h + backsplash_h):.1f}" width="{draw_w:.1f}" '
            f'height="{backsplash_h * scale:.1f}" fill="#ecfeff" stroke="#67e8f9" stroke-width="1"/>'
        )
        lines.append(
            f'<text x="{sx(total_w * 0.5):.1f}" y="{sy(counter_h + backsplash_h * 0.5):.1f}" '
            f'text-anchor="middle" font-size="11" fill="#0e7490">KÍNH ỐP BẾP ({backsplash_h:.0f}mm)</text>'
        )
        # Mặt đá
        lines.append(
            f'<rect x="{sx(0):.1f}" y="{sy(counter_h):.1f}" width="{draw_w:.1f}" '
            f'height="{20.0 * scale:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1.2"/>'
        )
        lines.append(
            f'<text x="{margin_l - 8:.1f}" y="{sy(counter_h) + 4:.1f}" text-anchor="end" font-size="10" fill="#334155">Đá +{counter_h:.0f}</text>'
        )

    # Vẽ chân đế
    lines.append(
        f'<rect x="{sx(0):.1f}" y="{sy(plinth_h):.1f}" width="{draw_w:.1f}" '
        f'height="{plinth_h * scale:.1f}" fill="#e2e8f0" stroke="#64748b" stroke-width="1"/>'
    )

    # Vẽ phào nóc
    lines.append(
        f'<rect x="{sx(0):.1f}" y="{sy(total_h):.1f}" width="{draw_w:.1f}" '
        f'height="{top_filler_h * scale:.1f}" fill="#f1f5f9" stroke="#64748b" stroke-width="1"/>'
    )

    # Hàm vẽ 1 hàng khoang
    def _draw_row(entries: List[Dict[str, Any]], z_bot: float, z_top: float, fill_default: str, dim_y: float) -> None:
        h_px = max(12.0, (z_top - z_bot) * scale)
        y_px = sy(z_top)
        for item in entries:
            x_px = sx(item["x0"])
            w_px = item["width"] * scale
            role = item["role"]
            fill = fill_default
            if role == "SINK":
                fill = "#e0f2fe"
            elif role == "DISHWASHER":
                fill = "#ede9fe"
            elif role in ("COOKTOP", "HOOD"):
                fill = "#ffedd5"
            elif role == "DISH_RACK":
                fill = "#dcfce7"

            # Khoang máy rửa bát đụng sàn
            if role == "DISHWASHER":
                box_y = sy(z_top)
                box_h = z_top * scale
            else:
                box_y = y_px
                box_h = h_px

            lines.append(
                f'<rect x="{x_px:.1f}" y="{box_y:.1f}" width="{w_px:.1f}" height="{box_h:.1f}" '
                f'fill="{fill}" stroke="#1e293b" stroke-width="1.3"/>'
            )
            label_vi = ROLE_LABELS_VI.get(role, role)
            cx_px = x_px + w_px * 0.5
            cy_px = box_y + box_h * 0.45
            lines.append(
                f'<text x="{cx_px:.1f}" y="{cy_px:.1f}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0f172a">'
                f'{html.escape(label_vi)}</text>'
            )
            if item.get("hardware_code"):
                lines.append(
                    f'<text x="{cx_px:.1f}" y="{cy_px + 14:.1f}" text-anchor="middle" font-size="9" fill="#0369a1">'
                    f'{html.escape(str(item["hardware_code"]))}</text>'
                )
            lines.append(
                f'<text x="{cx_px:.1f}" y="{dim_y:.1f}" text-anchor="middle" font-size="10" font-weight="600" fill="#334155">'
                f'{item["width"]:.0f}</text>'
            )

    _draw_row(bounds["BASE"], base_z0, base_z1, "#f8fafc", sy(0) + 18.0)
    if bounds["UPPER"]:
        _draw_row(bounds["UPPER"], upper_z0, upper_z1, "#f8fafc", sy(total_h) + 14.0 if False else sy(upper_z0) + 14.0)

    # Vẽ điểm chờ MEP (Đỏ = Điện, Xanh dương = Nước)
    for idx, pt in enumerate(mep_points, start=1):
        px = sx(float(pt["x"]))
        py = sy(float(pt["elevation_z"]))
        is_elec = pt["type"] == "DIEN"
        color = "#dc2626" if is_elec else "#2563eb"
        tag = f"E{idx}" if is_elec else f"W{idx}"
        # Dấu thập + vòng tròn định vị
        lines.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7.5" fill="{color}" fill-opacity="0.18" stroke="{color}" stroke-width="2"/>')
        lines.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.2" fill="{color}"/>')
        lines.append(
            f'<text x="{px:.1f}" y="{py - 11:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="{color}">'
            f'{tag} (X={pt["x"]:.0f}, Z={pt["elevation_z"]:.0f})</text>'
        )

    # Chú giải đáy
    legend_y = svg_h - 32.0
    lines.append(f'<circle cx="{margin_l:.1f}" cy="{legend_y:.1f}" r="6" fill="#dc2626" fill-opacity="0.2" stroke="#dc2626" stroke-width="2"/>')
    lines.append(f'<text x="{margin_l + 12:.1f}" y="{legend_y + 4:.1f}" font-size="11" fill="#0f172a">Điểm chờ ĐIỆN (Đỏ)</text>')
    lines.append(f'<circle cx="{margin_l + 175:.1f}" cy="{legend_y:.1f}" r="6" fill="#2563eb" fill-opacity="0.2" stroke="#2563eb" stroke-width="2"/>')
    lines.append(f'<text x="{margin_l + 187:.1f}" y="{legend_y + 4:.1f}" font-size="11" fill="#0f172a">Điểm chờ CẤP/THOÁT NƯỚC (Xanh dương)</text>')
    lines.append(
        f'<text x="{margin_l + draw_w:.1f}" y="{legend_y + 4:.1f}" text-anchor="end" font-size="10.5" fill="#64748b">'
        f'Lưu ý: Điện/nước Máy rửa bát luôn đẩy sang khoang kề bên (không đặt sau lưng máy).</text>'
    )
    lines.append("</svg>")
    return "\n".join(lines)


def export_mep_2d_sheet(
    compiled: CompiledCabinet,
    spec: CabinetSpec,
    out_dir: Path,
) -> Dict[str, Any]:
    """Xuất tờ chốt mặt đứng 2D + danh sách điểm chờ MEP ra `MEP_2D_<cabinet_id>.svg` và `.html`."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    cabinet_id = sanitize_ascii_filename(compiled.moc_cabinet_id or spec.moc_cabinet_id)
    bounds = _module_bounds_by_tier(spec)
    mep_points = compute_mep_points(spec, compiled=compiled)

    svg_content = _render_mep_svg(spec, bounds, mep_points)
    svg_path = out_path / f"MEP_2D_{cabinet_id}.svg"
    html_path = out_path / f"MEP_2D_{cabinet_id}.html"

    svg_path.write_text(svg_content, encoding="utf-8")

    # Bọc HTML sẵn in PDF (Ctrl+P -> Save as PDF) kèm bảng tọa độ MEP chi tiết
    rows_html = []
    for idx, pt in enumerate(mep_points, start=1):
        badge_cls = "elec" if pt["type"] == "DIEN" else "water"
        tag = f"E{idx}" if pt["type"] == "DIEN" else f"W{idx}"
        rows_html.append(
            f"<tr>"
            f"<td><span class='badge {badge_cls}'>{tag}</span></td>"
            f"<td>{html.escape(pt['type'])}</td>"
            f"<td><code>{html.escape(pt['code'])}</code></td>"
            f"<td>{pt['x']:.1f} mm</td>"
            f"<td>+{pt['elevation_z']:.1f} mm ({pt['ref_z']})</td>"
            f"<td>{html.escape(pt['label'])}</td>"
            f"</tr>"
        )
    if not rows_html:
        rows_html.append("<tr><td colspan='6' style='text-align:center;color:#64748b'>Không có điểm chờ điện/nước bắt buộc cho hệ tủ này.</td></tr>")

    html_content = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<title>MỘC v6 — Tờ Chốt 2D &amp; MEP ({html.escape(cabinet_id)})</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 20px; color: #0f172a; background: #f8fafc; }}
  .sheet {{ max-width: 1120px; margin: 0 auto; background: #fff; padding: 20px; border: 1px solid #cbd5e1; border-radius: 8px; }}
  .svg-wrap {{ overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px; background: #fff; }}
  h2 {{ margin: 18px 0 10px; font-size: 15px; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 7px 10px; text-align: left; }}
  th {{ background: #f1f5f9; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 4px; font-weight: 700; font-size: 11px; color: #fff; }}
  .badge.elec {{ background: #dc2626; }}
  .badge.water {{ background: #2563eb; }}
  @media print {{ body {{ background: #fff; margin: 0; }} .sheet {{ border: none; padding: 0; }} }}
</style>
</head>
<body>
<div class="sheet">
  <div class="svg-wrap">{svg_content}</div>
  <h2>Bảng Tọa Độ Điểm Chờ Điện / Nước (MEP) — Tính Từ Mép Trái Tủ (X) &amp; Sàn Hoàn Thiện (Z)</h2>
  <table>
    <thead>
      <tr><th>Ký hiệu</th><th>Hệ</th><th>Mã kỹ thuật</th><th>Tọa độ X</th><th>Cao độ Z</th><th>Mô tả &amp; Lưu ý thi công</th></tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
    </tbody>
  </table>
</div>
</body>
</html>
"""
    html_path.write_text(html_content, encoding="utf-8")

    return {
        "cabinet_id": cabinet_id,
        "room_name": spec.room_name,
        "cabinet_type": spec.cabinet_type,
        "mep_count": len(mep_points),
        "mep_points": mep_points,
        "svg_path": str(svg_path),
        "html_path": str(html_path),
    }
