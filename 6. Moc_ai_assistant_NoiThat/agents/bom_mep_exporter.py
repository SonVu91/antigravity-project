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
from datetime import datetime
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
    "CORNER_BLIND": "Góc chữ L",
    "CORNER_LAZY_SUSAN": "Giá góc",
    "CORNER_UNIT": "Giá góc",
    "TALL_PANTRY": "Tủ đồ khô",
    "OVEN_BASE": "Lò nướng dưới",
    "OVEN_TOWER": "Tháp lò nướng",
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

    # Phụ kiện đặc thù theo kết cấu Tủ đồ khô (Tip-on nhấn mở + CNC khoét ô kính 80mm / tấm kính 5mm)
    is_hl_spec = str(spec.overrides.kitchen_handle_mode or "HANDLELESS").upper() != "HANDLES"
    for mod in spec.modules:
        r_u = str(mod.role or "").strip().upper()
        if r_u == "TALL_PANTRY":
            ov_p = mod.module_overrides or {}
            n_d = 2 if float(mod.width) >= 700.0 else 1
            if is_hl_spec:
                k_tip = ("TIP_ON_PANTRY", "TALL_PANTRY", mod.tier, round(float(mod.width), 1))
                if k_tip not in hw_grouped:
                    hw_grouped[k_tip] = {
                        "code": "TIP_ON_LONG",
                        "brand": "Hafele/Blum",
                        "name_vi": "Bộ nhấn mở Tip-on cánh tủ đồ khô (không tay nắm)",
                        "role": "TALL_PANTRY",
                        "tier": mod.tier,
                        "module_width_mm": round(float(mod.width), 1),
                        "quantity": 0,
                        "module_ids": [],
                    }
                hw_grouped[k_tip]["quantity"] += n_d
                hw_grouped[k_tip]["module_ids"].append(mod.id)
            if str(ov_p.get("pantry_door_style", "SOLID")).upper() == "GLASS_FRAME_80":
                k_gl = ("PANTRY_GLASS_80", "TALL_PANTRY", mod.tier, round(float(mod.width), 1))
                if k_gl not in hw_grouped:
                    hw_grouped[k_gl] = {
                        "code": "CNC_KHUNG_KINH_80",
                        "brand": "Xưởng MỘC",
                        "name_vi": "Cánh MDF khoét ô kính CNC giật đều 80mm + tấm kính cường lực/trà 5mm",
                        "role": "TALL_PANTRY",
                        "tier": mod.tier,
                        "module_width_mm": round(float(mod.width), 1),
                        "quantity": 0,
                        "module_ids": [],
                    }
                hw_grouped[k_gl]["quantity"] += n_d
                hw_grouped[k_gl]["module_ids"].append(mod.id)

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
        elif role == "OVEN_BASE":
            mep_list.append(
                {
                    "type": "DIEN",
                    "code": "CB_LO_NUONG_20A",
                    "module_id": mod_id,
                    "x": round(cx, 1),
                    "elevation_z": 550.0,
                    "ref_z": "FLOOR",
                    "label": f"Nguồn lò nướng / vi sóng 20A ({mod_id})",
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


def _fmt_mm(val: float) -> str:
    """Định dạng kích thước mm kiểu bản vẽ kỹ thuật (vd 4.000 hoặc 850)."""
    iv = int(round(float(val)))
    if iv >= 1000:
        return f"{iv:,}".replace(",", ".")
    return str(iv)


def _svg_dim_h(x1: float, x2: float, y: float, label: str, bold: bool = False) -> str:
    mid = 0.5 * (x1 + x2)
    sw = 1.2 if bold else 0.85
    fs = 12 if bold else 10.5
    fw = 700 if bold else 600
    return (
        f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" stroke="#475569" stroke-width="{sw}"/>'
        f'<line x1="{x1 - 3.5:.1f}" y1="{y + 3.5:.1f}" x2="{x1 + 3.5:.1f}" y2="{y - 3.5:.1f}" stroke="#475569" stroke-width="1"/>'
        f'<line x1="{x2 - 3.5:.1f}" y1="{y + 3.5:.1f}" x2="{x2 + 3.5:.1f}" y2="{y - 3.5:.1f}" stroke="#475569" stroke-width="1"/>'
        f'<text x="{mid:.1f}" y="{y - 3.5:.1f}" text-anchor="middle" font-size="{fs}" font-weight="{fw}" fill="#0f172a">{html.escape(label)}</text>'
    )


def _svg_dim_v(x: float, y1: float, y2: float, label: str, bold: bool = False) -> str:
    mid = 0.5 * (y1 + y2)
    sw = 1.2 if bold else 0.85
    fs = 11.5 if bold else 10
    fw = 700 if bold else 600
    return (
        f'<line x1="{x:.1f}" y1="{y1:.1f}" x2="{x:.1f}" y2="{y2:.1f}" stroke="#475569" stroke-width="{sw}"/>'
        f'<line x1="{x - 3.5:.1f}" y1="{y1 + 3.5:.1f}" x2="{x + 3.5:.1f}" y2="{y1 - 3.5:.1f}" stroke="#475569" stroke-width="1"/>'
        f'<line x1="{x - 3.5:.1f}" y1="{y2 + 3.5:.1f}" x2="{x + 3.5:.1f}" y2="{y2 - 3.5:.1f}" stroke="#475569" stroke-width="1"/>'
        f'<text x="{x - 5:.1f}" y="{mid:.1f}" text-anchor="middle" font-size="{fs}" font-weight="{fw}" fill="#0f172a" '
        f'transform="rotate(-90 {x - 5:.1f} {mid:.1f})">{html.escape(label)}</text>'
    )


def _draw_plan_appliance_svg(x: float, y: float, w: float, h: float, role: str, vertical: bool = False) -> str:
    r = str(role or "").upper()
    out: List[str] = []
    if r in ("SINK", "VANITY_BASIN"):
        pad = min(w, h) * 0.13
        sw, sh = max(8.0, w - 2 * pad), max(8.0, h - 2 * pad)
        out.append(
            f'<rect x="{x + pad:.1f}" y="{y + pad:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="4" '
            f'fill="#e2eef5" stroke="#475569" stroke-width="1.1"/>'
        )
        if not vertical and sw > 36:
            bw = (sw - 8.0) / 2.0
            out.append(
                f'<rect x="{x + pad + 3:.1f}" y="{y + pad + 3:.1f}" width="{bw:.1f}" height="{sh - 6:.1f}" rx="3" '
                f'fill="#ffffff" stroke="#64748b" stroke-width="0.9"/>'
            )
            out.append(
                f'<rect x="{x + pad + 5 + bw:.1f}" y="{y + pad + 3:.1f}" width="{bw:.1f}" height="{sh - 6:.1f}" rx="3" '
                f'fill="#ffffff" stroke="#64748b" stroke-width="0.9"/>'
            )
            out.append(f'<circle cx="{x + pad + 3 + bw * 0.5:.1f}" cy="{y + pad + sh * 0.5:.1f}" r="3" fill="#94a3b8"/>')
            out.append(f'<circle cx="{x + pad + 5 + bw * 1.5:.1f}" cy="{y + pad + sh * 0.5:.1f}" r="3" fill="#94a3b8"/>')
        elif vertical and sh > 36:
            bh = (sh - 8.0) / 2.0
            out.append(
                f'<rect x="{x + pad + 3:.1f}" y="{y + pad + 3:.1f}" width="{sw - 6:.1f}" height="{bh:.1f}" rx="3" '
                f'fill="#ffffff" stroke="#64748b" stroke-width="0.9"/>'
            )
            out.append(
                f'<rect x="{x + pad + 3:.1f}" y="{y + pad + 5 + bh:.1f}" width="{sw - 6:.1f}" height="{bh:.1f}" rx="3" '
                f'fill="#ffffff" stroke="#64748b" stroke-width="0.9"/>'
            )
    elif r == "COOKTOP":
        pad = min(w, h) * 0.13
        cw, ch = max(8.0, w - 2 * pad), max(8.0, h - 2 * pad)
        out.append(
            f'<rect x="{x + pad:.1f}" y="{y + pad:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="3" '
            f'fill="#1e293b" stroke="#0f172a" stroke-width="1.2"/>'
        )
        rad = max(3.5, min(cw, ch) * 0.18)
        for fx, fy in ((0.28, 0.30), (0.72, 0.30), (0.28, 0.70), (0.72, 0.70)):
            out.append(
                f'<circle cx="{x + pad + cw * fx:.1f}" cy="{y + pad + ch * fy:.1f}" r="{rad:.1f}" '
                f'fill="none" stroke="#f59e0b" stroke-width="1.1"/>'
            )
    return "".join(out)


def _render_mep_svg(
    spec: CabinetSpec,
    bounds: Dict[str, List[Dict[str, Any]]],
    mep_points: List[Dict[str, Any]],
) -> str:
    """Vẽ Tờ Bản Vẽ Bổ Kỹ Thuật 4-trong-1 khổ A3 ngang (Mặt đứng + Cắt A-A + Cắt B-B + Mặt bằng + Chú thích)."""
    segs = spec.placement.segments
    is_l_shape = spec.placement.shape == "L_SHAPE" and len(segs) >= 2
    base_d0 = float(segs[0].base_depth or 600.0)
    upper_d0 = float(segs[0].upper_depth or 350.0)
    seg2_d = float(segs[1].base_depth or 600.0) if is_l_shape else base_d0
    cf_base = float(spec.overrides.corner_filler_base if spec.overrides.corner_filler_base is not None else 25.0)
    cf_upper = float(spec.overrides.corner_filler_upper if spec.overrides.corner_filler_upper is not None else 25.0)
    l_dir = str(spec.overrides.l_direction or "RIGHT").upper()

    total_w = (
        max(0.0, float(segs[0].length) + float(segs[1].length) - base_d0)
        if is_l_shape
        else sum(float(s.length) for s in segs)
    )
    total_h = float(spec.overrides.total_height or spec.ceiling_height or 2700.0)
    is_kitchen = spec.cabinet_type == "kitchen"
    has_dw = any(str(m.role).upper() == "DISHWASHER" for m in spec.modules if m.tier in ("BASE", "FULL"))
    counter_h = float(spec.overrides.counter_height or (850.0 if has_dw else 820.0))
    backsplash_h = 600.0
    stone_t = 20.0
    plinth_h = 100.0 if is_kitchen else 80.0
    top_filler_h = 50.0
    ceil_d_ov = spec.overrides.upper_ceiling_depth
    has_ceil_tier = is_kitchen and total_h >= 2400.0 and (ceil_d_ov is None or float(ceil_d_ov) > 0.0)
    ceil_d = float(ceil_d_ov) if ceil_d_ov else base_d0
    avail_above_bs = max(600.0, total_h - top_filler_h - counter_h - backsplash_h)
    ceil_h = max(300.0, round(avail_above_bs - 800.0)) if has_ceil_tier and avail_above_bs >= 1000.0 else 0.0
    upper_h = round(avail_above_bs - ceil_h) if is_kitchen else 500.0
    handle_txt = (
        "cánh tay móc âm vát 45°, không tay nắm"
        if spec.overrides.kitchen_handle_mode != "HANDLES"
        else "cánh gắn tay nắm inox"
    )
    status_txt = (
        "ĐÃ KHÓA CẮT"
        if getattr(spec, "drawing_status", "UNCONFIRMED_NO_CUT") == "LOCKED_FOR_CUT"
        else "CHƯA KHÓA CẮT"
    )
    today_str = datetime.now().strftime("%d/%m/%Y")

    svg_w, svg_h = 1680.0, 1120.0
    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}" style="background:#ffffff;font-family:Segoe UI,Arial,sans-serif;">',
        "<defs>",
        '  <pattern id="hatchL" width="8" height="8" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">',
        '    <line x1="0" y1="0" x2="0" y2="8" stroke="#cbd5e1" stroke-width="1.4"/>',
        "  </pattern>",
        "</defs>",
        # 0. Header Bar chuẩn bản vẽ bổ kỹ thuật
        f'<rect x="16" y="12" width="{svg_w - 32:.0f}" height="58" rx="4" fill="#102a43"/>',
        f'<text x="{svg_w * 0.5:.0f}" y="37" text-anchor="middle" font-size="21" font-weight="800" fill="#ffffff">'
        f'BẢN VẼ BỔ KỸ THUẬT {("TỦ BẾP" if is_kitchen else spec.cabinet_type.upper())} '
        f'DÀI {_fmt_mm(total_w)} × CAO {_fmt_mm(total_h)}</text>',
        f'<text x="{svg_w * 0.5:.0f}" y="58" text-anchor="middle" font-size="12.5" fill="#bae6fd">'
        f'Mặt đá {_fmt_mm(counter_h)} · khoảng giữa {_fmt_mm(backsplash_h)} · tủ trên {_fmt_mm(upper_h)}'
        f'{f" · tủ kho {_fmt_mm(ceil_h)}" if ceil_h > 0 else ""} · {handle_txt} · {status_txt}</text>',
        f'<text x="{svg_w - 32:.0f}" y="37" text-anchor="end" font-size="12" fill="#e2e8f0">{today_str} · mm</text>',
        f'<text x="32" y="37" font-size="11.5" font-weight="700" fill="#7dd3fc">{html.escape(spec.moc_cabinet_id)}</text>',
    ]

    def _fill_role(role: str) -> str:
        r = str(role or "").upper()
        if r in ("FRIDGE", "DISHWASHER", "OVEN_TOWER", "OVEN"):
            return "#d6e2ec"
        if r == "HOOD":
            return "#cbd5e1"
        if r == "SINK":
            return "#eae0d5"
        if r in ("COOKTOP", "POT_DRAWER"):
            return "#f2e2ce"
        if r == "DISH_RACK":
            return "#f6e8d7"
        return "#f3dec6"

    def _corner_info(mod: ModuleSpec) -> Tuple[bool, float, float]:
        r = str(mod.role or "").upper()
        w = float(mod.width)
        bw = (seg2_d + cf_base) if is_l_shape else 0.0
        if is_l_shape and r in ("CORNER_BLIND", "CORNER_LAZY_SUSAN", "CORNER_UNIT") and mod.tier == "BASE" and w > bw + 180.0:
            return True, bw, round(w - bw, 1)
        return False, 0.0, w

    def _eff_doors(mod: ModuleSpec) -> int:
        r = str(mod.role or "").upper()
        if r in ("DISHWASHER", "FRIDGE", "COOKTOP", "POT_DRAWER", "KNIFE_BOARD", "PULLOUT_SPICE", "TRASH_BIN", "OVEN_BASE"):
            return 0
        has_b, _, ow = _corner_info(mod)
        if has_b:
            return 2 if ow >= 550.0 else 1
        if mod.door_count is not None and mod.door_count > 0:
            return int(mod.door_count)
        return 2 if float(mod.width) >= 550.0 else 1

    # ------------------------------------------------------------------
    # KHỐI 1: 1 · MẶT ĐỨNG (x=24..944, y=82..656)
    # ------------------------------------------------------------------
    elev_x0, elev_y0, elev_w, elev_h = 24.0, 82.0, 920.0, 574.0
    lines.append(f'<text x="{elev_x0:.0f}" y="{elev_y0 + 14:.0f}" font-size="14" font-weight="800" fill="#102a43">1 · MẶT ĐỨNG</text>')

    def _draw_elev_segment(seg_idx: int, box_y: float, box_h: float, draw_mep: bool) -> Tuple[float, float]:
        seg = segs[seg_idx]
        seg_len = float(seg.length)
        base_mods = [m for m in spec.modules if m.segment_id == seg.id and m.tier in ("BASE", "FULL", "TALL")]
        upper_mods = [m for m in spec.modules if m.segment_id == seg.id and m.tier == "UPPER"]
        b_start = (base_d0 + cf_base) if (is_l_shape and seg_idx > 0) else 0.0
        u_start = (upper_d0 + cf_upper) if (is_l_shape and seg_idx > 0) else 0.0

        pad_l = 74.0
        pad_r = 18.0
        dim_bot = 46.0
        top_pad = 16.0 if is_l_shape else 8.0
        usable_w = elev_w - pad_l - pad_r
        usable_h = box_h - top_pad - dim_bot
        # Tỉ lệ chuẩn 1:1 (scale_x == scale_y) để không bẹp chiều cao!
        scale_u = min(usable_w / max(seg_len, 1000.0), usable_h / max(total_h, 2400.0))
        scale_x = scale_u
        scale_y = scale_u
        ox = elev_x0 + pad_l + max(0.0, (usable_w - seg_len * scale_x) * 0.5)
        floor_y = box_y + top_pad + total_h * scale_y

        def sy(z_mm: float) -> float:
            return floor_y - z_mm * scale_y

        if is_l_shape:
            st = f"NHÁNH {seg_idx + 1} ({seg.id} — {_fmt_mm(seg_len)} mm)"
            lines.append(f'<text x="{ox:.1f}" y="{box_y + 11:.1f}" font-size="10.5" font-weight="700" fill="#0369a1">{st}</text>')

        # Left vertical dim chain
        lines.append(_svg_dim_v(ox - 42.0, sy(total_h), sy(0.0), _fmt_mm(total_h), bold=True))
        if is_kitchen:
            if ceil_h > 0:
                lines.append(_svg_dim_v(ox - 16.0, sy(total_h - top_filler_h), sy(counter_h + backsplash_h + upper_h), _fmt_mm(ceil_h)))
            lines.append(_svg_dim_v(ox - 16.0, sy(counter_h + backsplash_h + upper_h), sy(counter_h + backsplash_h), _fmt_mm(upper_h)))
            lines.append(_svg_dim_v(ox - 16.0, sy(counter_h + backsplash_h), sy(counter_h), _fmt_mm(backsplash_h)))
            lines.append(_svg_dim_v(ox - 16.0, sy(counter_h - stone_t), sy(plinth_h), _fmt_mm(counter_h - stone_t - plinth_h)))
            lines.append(_svg_dim_v(ox - 16.0, sy(plinth_h), sy(0.0), _fmt_mm(plinth_h)))

        # Backsplash & countertop stone (dịch qua khối TALL đầu trái nếu có)
        leading_tall_w = 0.0
        for bm in base_mods:
            if bm.tier == "TALL":
                leading_tall_w += float(bm.width)
            else:
                break
        if leading_tall_w > 0.0 and upper_mods:
            u_sum = sum(float(um.width) for um in upper_mods)
            if u_start + leading_tall_w + u_sum <= seg_len + 2.0:
                u_start += leading_tall_w

        if is_kitchen:
            non_tall_w = sum(float(m.width) for m in base_mods if m.tier != "TALL")
            bs_x = ox + (b_start + leading_tall_w) * scale_x
            bs_w = max(0.0, non_tall_w * scale_x)
            if bs_w > 10:
                lines.append(
                    f'<rect x="{bs_x:.1f}" y="{sy(counter_h + backsplash_h):.1f}" width="{bs_w:.1f}" '
                    f'height="{backsplash_h * scale_y:.1f}" fill="#f0f9ff" stroke="#cbd5e1" stroke-width="0.9"/>'
                )
                lines.append(
                    f'<rect x="{bs_x:.1f}" y="{sy(counter_h):.1f}" width="{bs_w:.1f}" '
                    f'height="{max(3.5, stone_t * scale_y):.1f}" fill="#334155"/>'
                )
                lines.append(
                    f'<text x="{bs_x + bs_w - 4:.1f}" y="{sy(counter_h) - 4:.1f}" text-anchor="end" '
                    f'font-size="9.5" font-weight="700" fill="#334155">ĐÁ {int(stone_t)}</text>'
                )

        # Corner zone placeholder on Seg 2
        if is_l_shape and seg_idx > 0:
            cw_px = b_start * scale_x
            lines.append(
                f'<rect x="{ox:.1f}" y="{sy(counter_h - stone_t):.1f}" width="{cw_px:.1f}" '
                f'height="{(counter_h - stone_t) * scale_y:.1f}" fill="url(#hatchL)" stroke="#94a3b8" stroke-dasharray="3,2"/>'
            )
            lines.append(
                f'<text x="{ox + cw_px * 0.5:.1f}" y="{sy(counter_h * 0.45):.1f}" text-anchor="middle" '
                f'font-size="9.5" fill="#64748b">Góc L ({int(b_start)})</text>'
            )

        # Phào trần 50mm phẳng mặt cánh
        filler_x = ox + u_start * scale_x
        filler_w = max(0.0, (seg_len - u_start) * scale_x)
        if filler_w > 12:
            lines.append(
                f'<rect x="{filler_x:.1f}" y="{sy(total_h):.1f}" width="{filler_w:.1f}" '
                f'height="{top_filler_h * scale_y:.1f}" fill="#e6ccb2" stroke="#475569" stroke-width="0.9"/>'
            )

        # Ceiling tier (Kho) + khe móc 25mm vát 45° với T1 (đồng bộ 3D: <= 480mm gộp cặp <= 1000mm cánh lật, > 480mm cánh mở)
        if ceil_h > 0 and upper_mods:
            cx = u_start
            z0_c = counter_h + backsplash_h + upper_h
            z1_c = total_h - top_filler_h
            gap_px = max(3.0, 25.0 * scale_y) if spec.overrides.kitchen_handle_mode != "HANDLES" else 0.0
            use_flip_up_ceil = ceil_h <= 480.0
            ceil_draw_list: List[Tuple[float, int, bool]] = []
            if use_flip_up_ceil:
                protect_last = is_l_shape and seg_idx == 0
                ic = 0
                while ic < len(upper_mods):
                    w_cur = float(upper_mods[ic].width)
                    if (
                        (ic + 1) < len(upper_mods)
                        and not (protect_last and (ic + 1) == len(upper_mods) - 1)
                        and (w_cur + float(upper_mods[ic + 1].width)) <= 1000.0
                    ):
                        ceil_draw_list.append((w_cur + float(upper_mods[ic + 1].width), 1, True))
                        ic += 2
                    else:
                        ceil_draw_list.append((w_cur, 1, True))
                        ic += 1
            else:
                for um in upper_mods:
                    w_cur = float(um.width)
                    c_d = int(um.door_count) if (um.door_count and int(um.door_count) > 0) else (2 if w_cur >= 550.0 else 1)
                    ceil_draw_list.append((w_cur, c_d, False))

            for w, c_doors, is_flip in ceil_draw_list:
                xp = ox + cx * scale_x
                wp = w * scale_x
                cx += w
                yp = sy(z1_c)
                hp = (z1_c - z0_c) * scale_y
                lines.append(f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{wp:.1f}" height="{hp:.1f}" fill="#ebd8c3" stroke="#334155" stroke-width="1"/>')
                if is_flip:
                    lines.append(
                        f'<polyline points="{xp + 2:.1f},{yp + hp - gap_px - 1:.1f} {xp + wp * 0.5:.1f},{yp + 3:.1f} '
                        f'{xp + wp - 2:.1f},{yp + hp - gap_px - 1:.1f}" fill="none" stroke="#64748b" stroke-width="0.8" stroke-dasharray="3,2"/>'
                    )
                elif c_doors >= 2 and wp >= 28:
                    lines.append(
                        f'<line x1="{xp + wp * 0.5:.1f}" y1="{yp:.1f}" x2="{xp + wp * 0.5:.1f}" '
                        f'y2="{yp + hp - gap_px:.1f}" stroke="#334155" stroke-width="1.1"/>'
                    )
                if gap_px > 0:
                    lines.append(f'<rect x="{xp + 0.5:.1f}" y="{yp + hp - gap_px:.1f}" width="{max(2.0, wp - 1.0):.1f}" height="{gap_px:.1f}" fill="#334155" fill-opacity="0.75"/>')
                if wp >= 44:
                    lbl_k = f"KHO LẬT {int(round(w))}" if is_flip else f"KHO {int(ceil_h)}"
                    lines.append(
                        f'<text x="{xp + wp * 0.5:.1f}" y="{yp + (hp - gap_px) * 0.55:.1f}" text-anchor="middle" '
                        f'font-size="9" font-weight="600" fill="#334155">{lbl_k}</text>'
                    )

        # Upper tier
        if upper_mods:
            cx = u_start
            z0_u = (counter_h + backsplash_h) if is_kitchen else (total_h - top_filler_h - upper_h)
            z1_u = z0_u + upper_h
            for um in upper_mods:
                w = float(um.width)
                xp = ox + cx * scale_x
                wp = w * scale_x
                cx += w
                yp = sy(z1_u)
                hp = (z1_u - z0_u) * scale_y
                role_u = str(um.role or "").upper()
                lines.append(
                    f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{wp:.1f}" height="{hp:.1f}" '
                    f'fill="{_fill_role(role_u)}" stroke="#1e293b" stroke-width="1.1"/>'
                )
                if role_u == "HOOD":
                    # 2 cánh gỗ che hút mùi nâng đáy lên 70mm (7cm) so với cánh xung quanh + máy hút mùi âm tủ
                    raise_px = max(5.0, 70.0 * scale_y)
                    door_h = max(10.0, hp - raise_px)
                    hood_y = yp + door_h
                    lines.append(
                        f'<rect x="{xp + 1.5:.1f}" y="{hood_y:.1f}" width="{max(4.0, wp - 3.0):.1f}" '
                        f'height="{raise_px:.1f}" fill="#94a3b8" stroke="#334155" stroke-width="1"/>'
                    )
                    lines.append(
                        f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{wp:.1f}" height="{door_h:.1f}" '
                        f'fill="#f3dec6" stroke="#1e293b" stroke-width="1.1"/>'
                    )
                    lines.append(
                        f'<line x1="{xp + wp * 0.5:.1f}" y1="{yp:.1f}" x2="{xp + wp * 0.5:.1f}" '
                        f'y2="{yp + door_h:.1f}" stroke="#334155" stroke-width="1.1"/>'
                    )
                    if wp >= 40:
                        lines.append(
                            f'<text x="{xp + wp * 0.5:.1f}" y="{hood_y - 3:.1f}" text-anchor="middle" '
                            f'font-size="7.5" font-weight="700" fill="#b45309">nâng 70</text>'
                        )
                elif role_u == "DISH_RACK":
                    mid_y = yp + hp * 0.42
                    lines.append(f'<line x1="{xp:.1f}" y1="{mid_y:.1f}" x2="{xp + wp:.1f}" y2="{mid_y:.1f}" stroke="#334155" stroke-width="1.2"/>')
                    lines.append(f'<polyline points="{xp + 2:.1f},{mid_y:.1f} {xp + wp * 0.5:.1f},{yp + 4:.1f} {xp + wp - 2:.1f},{mid_y:.1f}" fill="none" stroke="#64748b" stroke-width="0.8" stroke-dasharray="3,2"/>')
                    lines.append(f'<polyline points="{xp + 2:.1f},{yp + hp:.1f} {xp + wp * 0.5:.1f},{mid_y + 4:.1f} {xp + wp - 2:.1f},{yp + hp:.1f}" fill="none" stroke="#64748b" stroke-width="0.8" stroke-dasharray="3,2"/>')
                elif _eff_doors(um) >= 2 and wp >= 32:
                    lines.append(f'<line x1="{xp + wp * 0.5:.1f}" y1="{yp:.1f}" x2="{xp + wp * 0.5:.1f}" y2="{yp + hp:.1f}" stroke="#334155" stroke-width="1.1"/>')
                if wp >= 34:
                    lbl = ROLE_LABELS_VI.get(role_u, role_u)
                    lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{yp + hp * 0.52:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f172a">{html.escape(lbl)}</text>')
                    if um.hardware_code:
                        lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{yp + hp * 0.52 + 12:.1f}" text-anchor="middle" font-size="8.2" fill="#0369a1">{html.escape(str(um.hardware_code))}</text>')

        # Base / Tall tier + plinth + bottom dimensions
        bx = b_start
        for idx, bm in enumerate(base_mods, start=1):
            w = float(bm.width)
            xp = ox + bx * scale_x
            wp = w * scale_x
            bx += w
            role_u = str(bm.role or "").upper()
            is_tall = bm.tier == "TALL"
            z0_b = 0.0 if role_u in ("DISHWASHER", "FRIDGE") else plinth_h
            z1_b = (total_h - top_filler_h) if is_tall else ((counter_h - stone_t) if is_kitchen else (total_h - top_filler_h - upper_h))
            yp = sy(z1_b)
            hp = (z1_b - z0_b) * scale_y

            lines.append(
                f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{wp:.1f}" height="{hp:.1f}" '
                f'fill="{_fill_role(role_u)}" stroke="#1e293b" stroke-width="1.2"/>'
            )
            # Plinth
            if z0_b > 0:
                lines.append(
                    f'<rect x="{xp:.1f}" y="{sy(plinth_h):.1f}" width="{wp:.1f}" height="{plinth_h * scale_y:.1f}" '
                    f'fill="#334155" stroke="#1e293b" stroke-width="0.7"/>'
                )

            has_b, bw_mm, ow_mm = _corner_info(bm)
            if has_b:
                bw_px = bw_mm * scale_x
                ow_px = wp - bw_px
                bx_p = xp if l_dir == "LEFT" else (xp + ow_px)
                ox_p = (xp + bw_px) if l_dir == "LEFT" else xp
                lines.append(
                    f'<rect x="{bx_p:.1f}" y="{yp:.1f}" width="{bw_px:.1f}" height="{hp:.1f}" '
                    f'fill="url(#hatchL)" stroke="#64748b" stroke-dasharray="3,2"/>'
                )
                dc = _eff_doors(bm)
                if dc >= 2 and ow_px >= 24:
                    lines.append(f'<line x1="{ox_p + ow_px * 0.5:.1f}" y1="{yp:.1f}" x2="{ox_p + ow_px * 0.5:.1f}" y2="{yp + hp:.1f}" stroke="#334155" stroke-width="1.2"/>')
                lines.append(
                    f'<text x="{ox_p + ow_px * 0.5:.1f}" y="{yp + hp * 0.68:.1f}" text-anchor="middle" '
                    f'font-size="8.5" font-weight="700" fill="#0369a1">Mở {int(ow_mm)} ({dc}C)</text>'
                )
            elif role_u == "FRIDGE":
                # Khối Tủ lạnh Side-by-Side chuẩn: 2 hồi phủ 17mm + hốc tủ lạnh + khoang giữa cánh lật + khe 25mm + khối trên 2 cánh
                bt_px = max(3.0, 17.0 * scale_x)
                in_x = xp + bt_px
                in_w = max(8.0, wp - 2.0 * bt_px)
                ov_m = bm.module_overrides or {}
                raw_fh = ov_m.get("fridge_height")
                fh_mm = (float(raw_fh) if ov_m.get("fridge_is_cavity") else float(raw_fh) + 40.0) if raw_fh else 1800.0
                joint_mm = (counter_h + backsplash_h + upper_h) if is_kitchen else 2280.0
                f_top_y = sy(fh_mm)
                j_y = sy(joint_mm)
                g_px = max(3.0, 25.0 * scale_y) if spec.overrides.kitchen_handle_mode != "HANDLES" else 0.0
                lines.append(f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{bt_px:.1f}" height="{floor_y - yp:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1"/>')
                lines.append(f'<rect x="{xp + wp - bt_px:.1f}" y="{yp:.1f}" width="{bt_px:.1f}" height="{floor_y - yp:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1"/>')
                if j_y > yp + 12:
                    up_dh = max(8.0, (j_y - yp) - g_px)
                    lines.append(f'<rect x="{in_x:.1f}" y="{yp:.1f}" width="{in_w:.1f}" height="{up_dh:.1f}" fill="#ebd8c3" stroke="#334155" stroke-width="1"/>')
                    lines.append(f'<line x1="{in_x + in_w * 0.5:.1f}" y1="{yp:.1f}" x2="{in_x + in_w * 0.5:.1f}" y2="{yp + up_dh:.1f}" stroke="#334155" stroke-width="1.1"/>')
                    if g_px > 0:
                        lines.append(f'<rect x="{in_x:.1f}" y="{yp + up_dh:.1f}" width="{in_w:.1f}" height="{g_px:.1f}" fill="#334155" fill-opacity="0.75"/>')
                if f_top_y > j_y + 8:
                    lines.append(f'<rect x="{in_x:.1f}" y="{j_y:.1f}" width="{in_w:.1f}" height="{f_top_y - j_y:.1f}" fill="#f3dec6" stroke="#334155" stroke-width="1"/>')
                    if (joint_mm - fh_mm) <= 550.0:
                        lines.append(f'<polyline points="{in_x + 2:.1f},{f_top_y:.1f} {in_x + in_w * 0.5:.1f},{j_y + 3:.1f} {in_x + in_w - 2:.1f},{f_top_y:.1f}" fill="none" stroke="#64748b" stroke-width="0.8" stroke-dasharray="3,2"/>')
                    else:
                        lines.append(f'<line x1="{in_x + in_w * 0.5:.1f}" y1="{j_y:.1f}" x2="{in_x + in_w * 0.5:.1f}" y2="{f_top_y:.1f}" stroke="#334155" stroke-width="1.1"/>')
                lines.append(f'<rect x="{in_x:.1f}" y="{f_top_y:.1f}" width="{in_w:.1f}" height="{max(16.0, floor_y - f_top_y):.1f}" fill="#e2e8f0" stroke="#475569" stroke-width="1"/>')
                lines.append(f'<line x1="{in_x + in_w * 0.5:.1f}" y1="{f_top_y + 4:.1f}" x2="{in_x + in_w * 0.5:.1f}" y2="{floor_y - 4:.1f}" stroke="#475569" stroke-width="1.1"/>')
            elif role_u == "TALL_PANTRY":
                # Tủ đồ khô 2 khối cánh lọt + 2 hồi phủ 17mm + khe 25mm thẳng T1-T2 + (Kín / Khung kính 80mm) + (5 khoang / Phụ kiện 6 tầng)
                bt_px = max(3.0, 17.0 * scale_x)
                in_x = xp + bt_px
                in_w = max(8.0, wp - 2.0 * bt_px)
                ov_p = bm.module_overrides or {}
                d_style = str(ov_p.get("pantry_door_style", "SOLID")).upper()
                p_int = str(ov_p.get("pantry_interior", "SHELVES_5")).upper()
                joint_mm = (counter_h + backsplash_h + upper_h) if is_kitchen else 2280.0
                j_y = sy(joint_mm)
                pl_y = sy(plinth_h)
                g_px = max(3.0, 25.0 * scale_y) if spec.overrides.kitchen_handle_mode != "HANDLES" else 0.0
                # 2 hồi phủ 17mm kéo suốt từ sàn lên dưới phào
                lines.append(f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{bt_px:.1f}" height="{floor_y - yp:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1"/>')
                lines.append(f'<rect x="{xp + wp - bt_px:.1f}" y="{yp:.1f}" width="{bt_px:.1f}" height="{floor_y - yp:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1"/>')
                # Khối trên cùng (cánh kín vát 45° + khe móc 25mm thẳng hàng T1-T2)
                if j_y > yp + 12:
                    up_dh = max(8.0, (j_y - yp) - g_px)
                    lines.append(f'<rect x="{in_x:.1f}" y="{yp:.1f}" width="{in_w:.1f}" height="{up_dh:.1f}" fill="#ebd8c3" stroke="#334155" stroke-width="1"/>')
                    if w >= 700.0:
                        lines.append(f'<line x1="{in_x + in_w * 0.5:.1f}" y1="{yp:.1f}" x2="{in_x + in_w * 0.5:.1f}" y2="{yp + up_dh:.1f}" stroke="#334155" stroke-width="1.1"/>')
                    if g_px > 0:
                        lines.append(f'<rect x="{in_x:.1f}" y="{yp + up_dh:.1f}" width="{in_w:.1f}" height="{g_px:.1f}" fill="#334155" fill-opacity="0.75"/>')
                # Khối dưới (cánh lọt phẳng giữa 2 hồi)
                low_h_px = max(16.0, pl_y - j_y)
                lines.append(f'<rect x="{in_x:.1f}" y="{j_y:.1f}" width="{in_w:.1f}" height="{low_h_px:.1f}" fill="#f3dec6" stroke="#334155" stroke-width="1"/>')
                if w >= 700.0:
                    lines.append(f'<line x1="{in_x + in_w * 0.5:.1f}" y1="{j_y:.1f}" x2="{in_x + in_w * 0.5:.1f}" y2="{pl_y:.1f}" stroke="#334155" stroke-width="1.1"/>')
                if d_style == "GLASS_FRAME_80":
                    fr_px = max(4.0, min(80.0 * scale_x, in_w * 0.28))
                    fr_py = max(4.0, min(80.0 * scale_y, low_h_px * 0.16))
                    gx, gy = in_x + fr_px, j_y + fr_py
                    gw, gh = max(4.0, in_w - 2.0 * fr_px), max(8.0, low_h_px - 2.0 * fr_py)
                    lines.append(f'<rect x="{gx:.1f}" y="{gy:.1f}" width="{gw:.1f}" height="{gh:.1f}" fill="#dbeafe" fill-opacity="0.72" stroke="#1e40af" stroke-width="0.9"/>')
                    lines.append(f'<line x1="{gx + 2:.1f}" y1="{gy + 8:.1f}" x2="{gx + min(gw - 2, 16):.1f}" y2="{gy + 2:.1f}" stroke="#3b82f6" stroke-width="0.7"/>')
                    lines.append(f'<line x1="{gx + gw - min(gw - 2, 16):.1f}" y1="{gy + gh - 2:.1f}" x2="{gx + gw - 2:.1f}" y2="{gy + gh - 8:.1f}" stroke="#3b82f6" stroke-width="0.7"/>')
                # Nét đứt chia bên trong (4 đợt chia 5 khoang hoặc 6 tầng giá rổ)
                n_div = 5 if p_int == "PULLOUT_6_TIER" else 4
                for si in range(1, n_div + 1):
                    sy_div = j_y + low_h_px * (si / (n_div + 1))
                    lines.append(f'<line x1="{in_x + 3:.1f}" y1="{sy_div:.1f}" x2="{in_x + in_w - 3:.1f}" y2="{sy_div:.1f}" stroke="#64748b" stroke-width="0.7" stroke-dasharray="3,2"/>')
            elif role_u == "OVEN_BASE":
                # Lò nướng đặt tủ bếp dưới (SX Bep aNguyen): tấm bịt trên 60mm + hốc lò + 1 ngăn kéo dưới vát 45°
                ov_m = bm.module_overrides or {}
                ov_h_mm = max(240.0, float(ov_m.get("oven_height") or 380.0))
                top_str_mm = 60.0
                rem_b_mm = (z1_b - 50.0 - top_str_mm - ov_h_mm) - z0_b
                if rem_b_mm < 150.0:
                    top_str_mm = max(0.0, top_str_mm - (150.0 - rem_b_mm))
                ov_top_y = sy(z1_b - 50.0 - top_str_mm)
                ov_bot_y = min(sy(z0_b) - 4.0, sy(max(z0_b + 20.0, z1_b - 50.0 - top_str_mm - ov_h_mm)))
                # Tấm bịt trên
                if ov_top_y > yp + 2:
                    lines.append(f'<rect x="{xp:.1f}" y="{yp:.1f}" width="{wp:.1f}" height="{ov_top_y - yp:.1f}" fill="#f3dec6" stroke="#334155" stroke-width="1"/>')
                # Hốc & thân máy lò nướng
                ov_h_px = max(14.0, ov_bot_y - ov_top_y)
                lines.append(f'<rect x="{xp + 2:.1f}" y="{ov_top_y:.1f}" width="{max(8.0, wp - 4):.1f}" height="{ov_h_px:.1f}" fill="#1e293b" stroke="#0f172a" stroke-width="1"/>')
                lines.append(f'<rect x="{xp + 6:.1f}" y="{ov_top_y + 4:.1f}" width="{max(4.0, wp - 12):.1f}" height="{max(6.0, ov_h_px - 8):.1f}" fill="#334155" stroke="#94a3b8" stroke-width="0.7"/>')
                # Ngăn kéo dưới (vát 45° cạnh trên)
                drw_h_px = max(6.0, (yp + hp) - ov_bot_y)
                lines.append(f'<rect x="{xp:.1f}" y="{ov_bot_y:.1f}" width="{wp:.1f}" height="{drw_h_px:.1f}" fill="#f3dec6" stroke="#334155" stroke-width="1"/>')
                lines.append(f'<line x1="{xp + 3:.1f}" y1="{ov_bot_y + 2.5:.1f}" x2="{xp + wp - 3:.1f}" y2="{ov_bot_y + 2.5:.1f}" stroke="#64748b" stroke-width="0.9"/>')
            elif role_u in ("COOKTOP", "POT_DRAWER"):
                for r_frac in (0.24, 0.62):
                    ry = yp + hp * r_frac
                    lines.append(f'<line x1="{xp:.1f}" y1="{ry:.1f}" x2="{xp + wp:.1f}" y2="{ry:.1f}" stroke="#334155" stroke-width="1.2"/>')
            elif _eff_doors(bm) >= 2 and wp >= 32:
                lines.append(f'<line x1="{xp + wp * 0.5:.1f}" y1="{yp:.1f}" x2="{xp + wp * 0.5:.1f}" y2="{yp + hp:.1f}" stroke="#334155" stroke-width="1.2"/>')

            if wp >= 28:
                lbl = f"{idx} · {ROLE_LABELS_VI.get(role_u, role_u)}"
                lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{yp + hp * 0.44:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f172a">{html.escape(lbl)}</text>')
                lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{yp + hp * 0.44 + 12:.1f}" text-anchor="middle" font-size="9" font-weight="600" fill="#0369a1">{int(round(w))}</text>')

            # Bottom bay dim
            lines.append(_svg_dim_h(xp, xp + wp, floor_y + 18.0, str(int(round(w)))))

        # Hồi phủ ngoài cùng 17mm khớp 100% 3D SketchUp
        if is_kitchen or spec.cabinet_type == "wardrobe":
            end_t_px = max(3.0, 17.0 * scale_x)
            show_l = (not is_l_shape) or (seg_idx == 0 and l_dir != "LEFT")
            show_r = (not is_l_shape) or (seg_idx == 0 and l_dir == "LEFT") or (seg_idx > 0)
            if base_mods and base_mods[0].tier != "TALL" and show_l:
                by0 = sy(counter_h - stone_t) if is_kitchen else sy(total_h - top_filler_h - upper_h)
                lines.append(f'<rect x="{ox + b_start * scale_x:.1f}" y="{by0:.1f}" width="{end_t_px:.1f}" height="{floor_y - by0:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1.1"/>')
            if base_mods and base_mods[-1].tier != "TALL" and show_r:
                by0 = sy(counter_h - stone_t) if is_kitchen else sy(total_h - top_filler_h - upper_h)
                lines.append(f'<rect x="{ox + bx * scale_x - end_t_px:.1f}" y="{by0:.1f}" width="{end_t_px:.1f}" height="{floor_y - by0:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1.1"/>')
            if upper_mods:
                u_end_mm = u_start + sum(float(um.width) for um in upper_mods)
                uy_top = sy(total_h)
                uy_bot = sy((counter_h + backsplash_h) if is_kitchen else (total_h - top_filler_h - upper_h))
                if show_l and leading_tall_w == 0.0:
                    lines.append(f'<rect x="{ox + u_start * scale_x:.1f}" y="{uy_top:.1f}" width="{end_t_px:.1f}" height="{uy_bot - uy_top:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1.1"/>')
                if show_r and not (base_mods and base_mods[-1].tier == "TALL"):
                    lines.append(f'<rect x="{ox + u_end_mm * scale_x - end_t_px:.1f}" y="{uy_top:.1f}" width="{end_t_px:.1f}" height="{uy_bot - uy_top:.1f}" fill="#c8ad8d" stroke="#1e293b" stroke-width="1.1"/>')

        lines.append(_svg_dim_h(ox, ox + seg_len * scale_x, floor_y + 36.0, f"TỔNG {_fmt_mm(seg_len)}", bold=True))

        # MEP markers on Seg 1 elevation
        if draw_mep:
            for idx_m, pt in enumerate(mep_points, start=1):
                px = ox + float(pt["x"]) * scale_x
                if px < ox - 5 or px > ox + seg_len * scale_x + 5:
                    continue
                py = sy(float(pt["elevation_z"]))
                is_e = pt["type"] == "DIEN"
                col = "#dc2626" if is_e else "#2563eb"
                tag = f"E{idx_m}" if is_e else f"W{idx_m}"
                lines.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{col}" fill-opacity="0.18" stroke="{col}" stroke-width="1.6"/>')
                lines.append(f'<text x="{px:.1f}" y="{py - 8:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="{col}">{tag}</text>')

        return ox, scale_x

    if is_l_shape:
        elev_ox, elev_sx = _draw_elev_segment(0, elev_y0 + 22.0, 268.0, draw_mep=True)
        _draw_elev_segment(1, elev_y0 + 298.0, 268.0, draw_mep=False)
    else:
        elev_ox, elev_sx = _draw_elev_segment(0, elev_y0 + 22.0, 540.0, draw_mep=True)

    # ------------------------------------------------------------------
    # KHỐI 2 & 3: 2 · MẶT CẮT A-A QUA CHẬU & 3 · MẶT CẮT B-B QUA BẾP
    # ------------------------------------------------------------------
    def _draw_cross_section(sec_x: float, sec_y: float, sec_w: float, sec_h: float, title: str, kind: str) -> None:
        lines.append(f'<text x="{sec_x:.0f}" y="{sec_y + 14:.0f}" font-size="14" font-weight="800" fill="#102a43">{html.escape(title)}</text>')
        lines.append(f'<rect x="{sec_x:.0f}" y="{sec_y + 22:.0f}" width="{sec_w:.0f}" height="{sec_h - 22:.0f}" rx="4" fill="#fcfbf9" stroke="#cbd5e1" stroke-width="1"/>')

        wall_x = sec_x + 28.0
        floor_y = sec_y + sec_h - 62.0
        usable_h = sec_h - 102.0
        # Tỉ lệ 1:1 chuẩn giữa chiều cao và chiều sâu
        s_uni = min(usable_h / max(total_h, 2400.0), (sec_w - 72.0) / max(base_d0 + 160.0, 740.0))
        sy_s = s_uni
        sd_s = s_uni

        def s_y(z_mm: float) -> float:
            return floor_y - z_mm * sy_s

        # Wall & floor
        lines.append(f'<line x1="{wall_x:.1f}" y1="{s_y(total_h):.1f}" x2="{wall_x:.1f}" y2="{floor_y:.1f}" stroke="#1e293b" stroke-width="2.5"/>')
        lines.append(f'<line x1="{wall_x - 8:.1f}" y1="{floor_y:.1f}" x2="{sec_x + sec_w - 16:.1f}" y2="{floor_y:.1f}" stroke="#1e293b" stroke-width="1.8"/>')

        base_d_px = base_d0 * sd_s
        carcass_d_px = (base_d0 - 40.0) * sd_s
        door_t_px = max(3.5, 17.0 * sd_s)
        upper_full_d_px = upper_d0 * sd_s
        upper_carcass_d_px = max(12.0, upper_full_d_px - door_t_px)
        ceil_full_d_px = (ceil_d if ceil_h > 0 else upper_d0) * sd_s
        ceil_carcass_d_px = max(12.0, ceil_full_d_px - door_t_px)

        # Phào trần 50mm phẳng bằng mặt cánh tủ
        top_full_px = ceil_full_d_px if ceil_h > 0 else upper_full_d_px
        lines.append(
            f'<rect x="{wall_x:.1f}" y="{s_y(total_h):.1f}" width="{top_full_px:.1f}" '
            f'height="{top_filler_h * sy_s:.1f}" fill="#e6ccb2" stroke="#334155" stroke-width="1"/>'
        )
        lines.append(
            f'<text x="{wall_x + top_full_px + 4:.1f}" y="{s_y(total_h - top_filler_h * 0.65):.1f}" '
            f'font-size="8.2" font-weight="600" fill="#475569">Phào {int(top_filler_h)} (phẳng cánh)</text>'
        )

        # Plinth recessed 60mm
        pl_w = max(20.0, carcass_d_px - 60.0 * sd_s)
        lines.append(f'<rect x="{wall_x:.1f}" y="{s_y(plinth_h):.1f}" width="{pl_w:.1f}" height="{plinth_h * sy_s:.1f}" fill="#334155"/>')
        lines.append(f'<text x="{wall_x + pl_w * 0.5:.1f}" y="{s_y(plinth_h * 0.35):.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="#ffffff">CHÂN {int(plinth_h)} · thụt 60</text>')

        # Base carcass + door + stone
        b_top_y = s_y(counter_h - stone_t)
        b_bot_y = s_y(plinth_h)
        bh_px = b_bot_y - b_top_y
        lines.append(f'<rect x="{wall_x:.1f}" y="{b_top_y:.1f}" width="{carcass_d_px:.1f}" height="{bh_px:.1f}" fill="#f7ede2" stroke="#334155" stroke-width="1.2"/>')
        lines.append(f'<rect x="{wall_x + carcass_d_px:.1f}" y="{b_top_y + 2:.1f}" width="{door_t_px:.1f}" height="{bh_px - 2:.1f}" fill="#e6ccb2" stroke="#1e293b" stroke-width="1"/>')
        lines.append(f'<rect x="{wall_x:.1f}" y="{s_y(counter_h):.1f}" width="{base_d_px:.1f}" height="{max(4.0, stone_t * sy_s):.1f}" fill="#334155"/>')
        lines.append(f'<text x="{wall_x + base_d_px + 4:.1f}" y="{s_y(counter_h) + 4:.1f}" font-size="8.5" font-weight="700" fill="#334155">ĐÁ {int(stone_t)} · sâu {int(base_d0)}</text>')

        u_bot_y = s_y(counter_h + backsplash_h)
        u_top_y = s_y(counter_h + backsplash_h + upper_h)
        c_top_y = s_y(total_h - top_filler_h)

        if kind == "SINK":
            bw = carcass_d_px * 0.66
            bx = wall_x + carcass_d_px * 0.16
            lines.append(
                f'<path d="M {bx + bw * 0.25:.1f} {s_y(counter_h):.1f} L {bx + bw * 0.25:.1f} {s_y(counter_h) - 24:.1f} '
                f'Q {bx + bw * 0.25:.1f} {s_y(counter_h) - 36:.1f} {bx + bw * 0.62:.1f} {s_y(counter_h) - 26:.1f}" '
                f'fill="none" stroke="#1e293b" stroke-width="2"/>'
            )
            lines.append(f'<rect x="{bx:.1f}" y="{b_top_y:.1f}" width="{bw:.1f}" height="{bh_px * 0.30:.1f}" fill="#e0f2fe" stroke="#0284c7" stroke-width="1.2"/>')
            lines.append(f'<text x="{bx + bw * 0.5:.1f}" y="{b_top_y + bh_px * 0.19:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#0369a1">CHẬU 2 HỐ</text>')
            lines.append(f'<path d="M {bx + bw * 0.5:.1f} {b_top_y + bh_px * 0.30:.1f} L {bx + bw * 0.5:.1f} {b_top_y + bh_px * 0.50:.1f} Q {bx + bw * 0.5:.1f} {b_top_y + bh_px * 0.58:.1f} {wall_x + 8:.1f} {b_top_y + bh_px * 0.58:.1f}" fill="none" stroke="#0284c7" stroke-width="1.6"/>')
            lines.append(f'<rect x="{wall_x + 5:.1f}" y="{b_top_y + bh_px * 0.56:.1f}" width="{carcass_d_px * 0.42:.1f}" height="{bh_px * 0.38:.1f}" fill="#dcfce7" stroke="#16a34a" stroke-width="1"/>')
            lines.append(f'<text x="{wall_x + 5 + carcass_d_px * 0.21:.1f}" y="{b_top_y + bh_px * 0.77:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#15803d">LỌC</text>')
            lines.append(f'<rect x="{wall_x + carcass_d_px * 0.52:.1f}" y="{b_top_y + bh_px * 0.58:.1f}" width="{carcass_d_px * 0.42:.1f}" height="{bh_px * 0.36:.1f}" fill="#fef3c7" stroke="#d97706" stroke-width="1"/>')
            lines.append(f'<text x="{wall_x + carcass_d_px * 0.73:.1f}" y="{b_top_y + bh_px * 0.78:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#b45309">RÁC</text>')

            # Upper dish rack + door flush to upper_z0 (đáy thùng = đỉnh kính ốp)
            lines.append(f'<rect x="{wall_x:.1f}" y="{u_top_y:.1f}" width="{upper_carcass_d_px:.1f}" height="{u_bot_y - u_top_y:.1f}" fill="#f5e6d3" stroke="#334155" stroke-width="1.2"/>')
            lines.append(f'<rect x="{wall_x + upper_carcass_d_px:.1f}" y="{u_top_y:.1f}" width="{door_t_px:.1f}" height="{u_bot_y - u_top_y:.1f}" fill="#e6ccb2" stroke="#1e293b" stroke-width="0.9"/>')
            lines.append(f'<line x1="{wall_x + 4:.1f}" y1="{u_bot_y - (u_bot_y - u_top_y) * 0.32:.1f}" x2="{wall_x + upper_carcass_d_px - 4:.1f}" y2="{u_bot_y - (u_bot_y - u_top_y) * 0.32:.1f}" stroke="#0284c7" stroke-width="1.2"/>')
            lines.append(f'<line x1="{wall_x + 4:.1f}" y1="{u_bot_y - (u_bot_y - u_top_y) * 0.58:.1f}" x2="{wall_x + upper_carcass_d_px - 4:.1f}" y2="{u_bot_y - (u_bot_y - u_top_y) * 0.58:.1f}" stroke="#0284c7" stroke-width="1.2"/>')
            lines.append(f'<text x="{wall_x + upper_carcass_d_px * 0.5:.1f}" y="{u_bot_y - (u_bot_y - u_top_y) * 0.42:.1f}" text-anchor="middle" font-size="8.8" font-weight="700" fill="#0369a1">GIÁ BÁT</text>')
        else:
            lines.append(f'<rect x="{wall_x + carcass_d_px * 0.14:.1f}" y="{s_y(counter_h) - 3:.1f}" width="{carcass_d_px * 0.72:.1f}" height="4" fill="#0f172a"/>')
            lines.append(f'<text x="{wall_x + carcass_d_px * 0.5:.1f}" y="{s_y(counter_h) - 9:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="#0f172a">BẾP TỪ · khoét hãng</text>')
            lines.append(f'<rect x="{wall_x + 5:.1f}" y="{b_top_y + 10:.1f}" width="{carcass_d_px - 10:.1f}" height="{bh_px * 0.16:.1f}" fill="#fff7ed" stroke="#ea580c" stroke-width="1"/>')
            lines.append(f'<text x="{wall_x + carcass_d_px * 0.5:.1f}" y="{b_top_y + 10 + bh_px * 0.11:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#c2410c">HỞ GIÓ ≥50</text>')
            lines.append(f'<rect x="{wall_x + 5:.1f}" y="{b_top_y + bh_px * 0.36:.1f}" width="{carcass_d_px - 10:.1f}" height="{bh_px * 0.56:.1f}" fill="#ffffff" stroke="#64748b" stroke-dasharray="3,2" stroke-width="1"/>')
            lines.append(f'<text x="{wall_x + carcass_d_px * 0.5:.1f}" y="{b_top_y + bh_px * 0.65:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="#334155">XOONG / ĐIỆN</text>')

            # Khoang hút mùi: bỏ đợt đáy ngang, 2 thanh nẹp đứng 80mm trước/sau cách đáy 150mm + 2 cánh nâng +70mm
            raise_px = 70.0 * sy_s
            hood_door_bot_y = u_bot_y - raise_px
            rail_bot_y = u_bot_y - 150.0 * sy_s
            rail_h_px = max(4.0, 80.0 * sy_s)
            rail_t_px = max(2.5, 17.0 * sd_s)
            lines.append(f'<rect x="{wall_x:.1f}" y="{u_top_y:.1f}" width="{upper_carcass_d_px:.1f}" height="{rail_bot_y - u_top_y:.1f}" fill="#f5e6d3" stroke="#334155" stroke-width="1.2" stroke-dasharray="3,2"/>')
            lines.append(f'<rect x="{wall_x + 3.0:.1f}" y="{rail_bot_y - rail_h_px:.1f}" width="{rail_t_px:.1f}" height="{rail_h_px:.1f}" fill="#d6bfa6" stroke="#334155" stroke-width="0.9"/>')
            lines.append(f'<rect x="{wall_x + upper_carcass_d_px - rail_t_px:.1f}" y="{rail_bot_y - rail_h_px:.1f}" width="{rail_t_px:.1f}" height="{rail_h_px:.1f}" fill="#d6bfa6" stroke="#334155" stroke-width="0.9"/>')
            lines.append(f'<rect x="{wall_x + upper_carcass_d_px:.1f}" y="{u_top_y:.1f}" width="{door_t_px:.1f}" height="{hood_door_bot_y - u_top_y:.1f}" fill="#e6ccb2" stroke="#1e293b" stroke-width="0.9"/>')
            lines.append(f'<rect x="{wall_x:.1f}" y="{hood_door_bot_y:.1f}" width="{upper_full_d_px:.1f}" height="{raise_px:.1f}" fill="#94a3b8" stroke="#1e293b" stroke-width="1"/>')
            lines.append(f'<text x="{wall_x + upper_full_d_px + 4:.1f}" y="{hood_door_bot_y + raise_px * 0.7:.1f}" font-size="8.2" font-weight="700" fill="#b45309">Hút mùi (+70 · nẹp 80@150)</text>')

        # Tủ kho trên cùng (phẳng tủ trên 350mm hoặc sâu 600mm phẳng tủ lạnh)
        if ceil_h > 0 and u_top_y > c_top_y + 4:
            lines.append(f'<rect x="{wall_x:.1f}" y="{c_top_y:.1f}" width="{ceil_carcass_d_px:.1f}" height="{u_top_y - c_top_y:.1f}" fill="#ebd8c3" stroke="#334155" stroke-width="1.2"/>')
            lines.append(f'<rect x="{wall_x + ceil_carcass_d_px:.1f}" y="{c_top_y:.1f}" width="{door_t_px:.1f}" height="{u_top_y - c_top_y:.1f}" fill="#e6ccb2" stroke="#1e293b" stroke-width="0.9"/>')
            lines.append(f'<text x="{wall_x + ceil_carcass_d_px * 0.5:.1f}" y="{0.5 * (c_top_y + u_top_y) + 3:.1f}" text-anchor="middle" font-size="8.8" font-weight="700" fill="#334155">KHO {int(ceil_d)}</text>')

        # Depth dims at bottom
        lines.append(_svg_dim_h(wall_x, wall_x + upper_full_d_px, floor_y + 18.0, f"TỦ TRÊN {int(upper_d0)}"))
        lines.append(_svg_dim_h(wall_x, wall_x + carcass_d_px + door_t_px, floor_y + 36.0, f"THÙNG {int(base_d0 - 40)} + CÁNH 17"))
        lines.append(_svg_dim_h(wall_x, wall_x + base_d_px, floor_y + 52.0, f"ĐÁ {int(base_d0)}", bold=True))

    _draw_cross_section(964.0, 82.0, 336.0, 574.0, "2 · MẶT CẮT A-A QUA CHẬU", "SINK")
    _draw_cross_section(1318.0, 82.0, 338.0, 574.0, "3 · MẶT CẮT B-B QUA BẾP", "COOKTOP")

    # ------------------------------------------------------------------
    # KHỐI 4: 4 · MẶT BẰNG (x=24..944, y=674..1096)
    # ------------------------------------------------------------------
    plan_x0, plan_y0, plan_w, plan_h = 24.0, 674.0, 920.0, 422.0
    plan_note = (
        "(cùng tỉ lệ & thẳng hàng chiếu với mặt đứng · tường phía trên · nét đứt = tủ trên sâu 350)"
        if not is_l_shape
        else f"(mặt bằng chữ L đúng góc 90° · nẹp góc {int(cf_base)}mm · nét đứt = tủ trên sâu {int(upper_d0)}mm)"
    )
    lines.append(f'<text x="{plan_x0:.0f}" y="{plan_y0 + 16:.0f}" font-size="14" font-weight="800" fill="#102a43">4 · MẶT BẰNG</text>')
    lines.append(f'<text x="{plan_x0 + 128:.0f}" y="{plan_y0 + 16:.0f}" font-size="10.5" fill="#64748b">{html.escape(plan_note)}</text>')

    if not is_l_shape:
        # 1:1 aligned directly beneath Block 1 Elevation!
        s0 = segs[0]
        l1 = float(s0.length)
        p_ox = elev_ox
        p_sc = elev_sx
        p_oy = plan_y0 + 44.0
        d1_px = base_d0 * p_sc
        u1_px = upper_d0 * p_sc

        lines.append(f'<rect x="{p_ox - 6:.1f}" y="{p_oy - 10:.1f}" width="{l1 * p_sc + 12:.1f}" height="10" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>')
        s1_base = [m for m in spec.modules if m.segment_id == s0.id and m.tier in ("BASE", "FULL", "TALL")]
        cx = 0.0
        for idx, bm in enumerate(s1_base, start=1):
            w = float(bm.width)
            xp = p_ox + cx * p_sc
            wp = w * p_sc
            cx += w
            role_u = str(bm.role or "").upper()
            dp = (max(base_d0, 700.0) if role_u == "FRIDGE" else base_d0) * p_sc
            lines.append(f'<rect x="{xp:.1f}" y="{p_oy:.1f}" width="{wp:.1f}" height="{dp:.1f}" fill="#f7ede2" stroke="#1e293b" stroke-width="1.2"/>')
            lines.append(_draw_plan_appliance_svg(xp, p_oy, wp, dp, role_u, vertical=False))
            lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{p_oy - 14:.1f}" text-anchor="middle" font-size="10" font-weight="700" fill="#0f172a">{idx}</text>')
            if wp >= 34:
                lbl = ROLE_LABELS_VI.get(role_u, role_u)
                ly = p_oy + dp + 14.0 if role_u in ("SINK", "COOKTOP") else p_oy + dp * 0.62
                lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="9.2" font-weight="700" fill="#0f172a">{html.escape(lbl)}</text>')
                lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{ly + 11:.1f}" text-anchor="middle" font-size="8.8" fill="#0369a1">{int(round(w))}</text>')
        lines.append(f'<rect x="{p_ox:.1f}" y="{p_oy:.1f}" width="{l1 * p_sc:.1f}" height="{u1_px:.1f}" fill="none" stroke="#0284c7" stroke-width="1.3" stroke-dasharray="6,3"/>')
        lines.append(_svg_dim_v(p_ox + l1 * p_sc + 20.0, p_oy, p_oy + d1_px, f"ĐÁ {int(base_d0)}"))
    else:
        # True 90-degree L-shape plan
        s0, s1 = segs[0], segs[1]
        l1, l2 = float(s0.length), float(s1.length)
        d1, d2 = float(s0.base_depth or 600.0), float(s1.base_depth or 600.0)
        p_sc = min((plan_w - 150.0) / max(l1, 1000.0), (plan_h - 86.0) / max(l2, 1000.0))
        p_ox = plan_x0 + 68.0
        p_oy = plan_y0 + 52.0

        # Wall 1 & Wall 2
        lines.append(f'<rect x="{p_ox - 6:.1f}" y="{p_oy - 10:.1f}" width="{l1 * p_sc + 16:.1f}" height="10" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>')
        lines.append(f'<rect x="{p_ox + l1 * p_sc:.1f}" y="{p_oy - 10:.1f}" width="10" height="{l2 * p_sc + 14:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>')
        lines.append(_svg_dim_h(p_ox, p_ox + l1 * p_sc, p_oy - 16.0, f"NHÁNH 1: {_fmt_mm(l1)}", bold=True))
        lines.append(_svg_dim_v(p_ox + l1 * p_sc + 28.0, p_oy, p_oy + l2 * p_sc, f"NHÁNH 2: {_fmt_mm(l2)}", bold=True))

        s1_base = [m for m in spec.modules if m.segment_id == s0.id and m.tier in ("BASE", "FULL", "TALL")]
        cx = 0.0
        for idx, bm in enumerate(s1_base, start=1):
            w = float(bm.width)
            xp = p_ox + cx * p_sc
            wp = w * p_sc
            cx += w
            dp = d1 * p_sc
            role_u = str(bm.role or "").upper()
            lines.append(f'<rect x="{xp:.1f}" y="{p_oy:.1f}" width="{wp:.1f}" height="{dp:.1f}" fill="#f7ede2" stroke="#1e293b" stroke-width="1.2"/>')
            has_b, bw_mm, ow_mm = _corner_info(bm)
            if has_b:
                bw_px = bw_mm * p_sc
                ow_px = wp - bw_px
                bx_p = xp if l_dir == "LEFT" else (xp + ow_px)
                ox_p = (xp + bw_px) if l_dir == "LEFT" else xp
                lines.append(f'<rect x="{bx_p:.1f}" y="{p_oy:.1f}" width="{bw_px:.1f}" height="{dp:.1f}" fill="url(#hatchL)" stroke="#64748b" stroke-dasharray="3,2"/>')
                lines.append(f'<text x="{ox_p + ow_px * 0.5:.1f}" y="{p_oy + dp * 0.72:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" fill="#0369a1">Mở {int(ow_mm)} ({_eff_doors(bm)}C)</text>')
            else:
                lines.append(_draw_plan_appliance_svg(xp, p_oy, wp, dp, role_u, vertical=False))
            if wp >= 32:
                ly = p_oy + dp + 13.0 if role_u in ("SINK", "COOKTOP") else p_oy + dp * 0.52
                lines.append(f'<text x="{xp + wp * 0.5:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="8.8" font-weight="700" fill="#0f172a">{html.escape(ROLE_LABELS_VI.get(role_u, role_u))} ({int(round(w))})</text>')
        lines.append(f'<rect x="{p_ox:.1f}" y="{p_oy:.1f}" width="{l1 * p_sc:.1f}" height="{upper_d0 * p_sc:.1f}" fill="none" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="5,3"/>')

        corner_x = p_ox + (l1 - d2) * p_sc
        cf_y = p_oy + d1 * p_sc
        lines.append(f'<rect x="{corner_x:.1f}" y="{cf_y:.1f}" width="{d2 * p_sc:.1f}" height="{cf_base * p_sc:.1f}" fill="#dcfce7" stroke="#16a34a" stroke-dasharray="3,2"/>')
        lines.append(f'<text x="{corner_x + d2 * p_sc * 0.5:.1f}" y="{cf_y + cf_base * p_sc * 0.65:.1f}" text-anchor="middle" font-size="8" font-weight="700" fill="#15803d">Nẹp {int(cf_base)}</text>')

        s2_base = [m for m in spec.modules if m.segment_id == s1.id and m.tier in ("BASE", "FULL", "TALL")]
        cy = d1 + cf_base
        for bm in s2_base:
            w = float(bm.width)
            yp = p_oy + cy * p_sc
            hp = w * p_sc
            cy += w
            role_u = str(bm.role or "").upper()
            lines.append(f'<rect x="{corner_x:.1f}" y="{yp:.1f}" width="{d2 * p_sc:.1f}" height="{hp:.1f}" fill="#f7ede2" stroke="#1e293b" stroke-width="1.2"/>')
            lines.append(_draw_plan_appliance_svg(corner_x, yp, d2 * p_sc, hp, role_u, vertical=True))
            if hp >= 22:
                tx = corner_x - 8.0 if role_u in ("COOKTOP", "SINK") else corner_x + d2 * p_sc * 0.5
                anc = "end" if role_u in ("COOKTOP", "SINK") else "middle"
                lines.append(f'<text x="{tx:.1f}" y="{yp + hp * 0.55:.1f}" text-anchor="{anc}" font-size="8.8" font-weight="700" fill="#0f172a">{html.escape(ROLE_LABELS_VI.get(role_u, role_u))} ({int(round(w))})</text>')
        u2_d = float(s1.upper_depth or 350.0)
        lines.append(f'<rect x="{p_ox + (l1 - u2_d) * p_sc:.1f}" y="{p_oy:.1f}" width="{u2_d * p_sc:.1f}" height="{l2 * p_sc:.1f}" fill="none" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="5,3"/>')

    # ------------------------------------------------------------------
    # KHỐI 5: CHÚ THÍCH PHỤ KIỆN · MÃ HÃNG & CHỜ CHỐT (x=964..1656, y=674..1096)
    # ------------------------------------------------------------------
    leg_x, leg_y, leg_w, leg_h = 964.0, 674.0, 692.0, 422.0
    lines.append(f'<rect x="{leg_x:.0f}" y="{leg_y:.0f}" width="{leg_w:.0f}" height="{leg_h:.0f}" rx="5" fill="#fcfbf9" stroke="#334155" stroke-width="1.4"/>')
    lines.append(f'<text x="{leg_x + 16:.0f}" y="{leg_y + 26:.0f}" font-size="14" font-weight="800" fill="#102a43">CHÚ THÍCH PHỤ KIỆN · ĐIỆN NƯỚC &amp; CHỜ CHỐT</text>')
    lines.append(f'<line x1="{leg_x + 14:.0f}" y1="{leg_y + 34:.0f}" x2="{leg_x + leg_w - 14:.0f}" y2="{leg_y + 34:.0f}" stroke="#cbd5e1" stroke-width="1"/>')

    all_base = [m for m in spec.modules if m.tier in ("BASE", "FULL", "TALL")]
    ty = leg_y + 56.0
    for idx, bm in enumerate(all_base[:11], start=1):
        role_u = str(bm.role or "").upper()
        lbl = f"{idx} {ROLE_LABELS_VI.get(role_u, role_u).upper()} {int(round(bm.width))}"
        code_txt = bm.hardware_code or "khoang tiêu chuẩn"
        inner_w = max(0.0, float(bm.width) - 34.0)
        has_b, _, ow_mm = _corner_info(bm)
        detail = f"{code_txt} · lọt {int(round(inner_w))}mm"
        if has_b:
            detail = f"{code_txt} · mặt thoáng mở {int(round(ow_mm))}mm ({_eff_doors(bm)} cánh)"
        lines.append(f'<text x="{leg_x + 16:.0f}" y="{ty:.0f}" font-size="11" font-weight="700" fill="#0f172a">{html.escape(lbl)}</text>')
        lines.append(f'<text x="{leg_x + 215:.0f}" y="{ty:.0f}" font-size="11" fill="#334155">{html.escape(detail)}</text>')
        ty += 21.0

    # Điện / Nước + Chờ chốt
    ty = max(ty + 6.0, leg_y + 298.0)
    lines.append(f'<line x1="{leg_x + 14:.0f}" y1="{ty - 12:.0f}" x2="{leg_x + leg_w - 14:.0f}" y2="{ty - 12:.0f}" stroke="#e2e8f0" stroke-width="1"/>')
    lines.append(f'<text x="{leg_x + 16:.0f}" y="{ty:.0f}" font-size="11" font-weight="700" fill="#dc2626">ĐIỆN / MEP</text>')
    lines.append(f'<text x="{leg_x + 130:.0f}" y="{ty:.0f}" font-size="10.8" fill="#334155">{len(mep_points)} điểm chờ định vị · ổ mặt đá ~1.100 · MRB đẩy điện/nước sang khoang chậu</text>')
    ty += 20.0
    pending = getattr(spec, "pending_confirmations", None) or [
        "mã tủ lạnh / hướng mở · trần/dầm · mã máy rửa bát / bếp từ thực tế"
    ]
    lines.append(f'<text x="{leg_x + 16:.0f}" y="{ty:.0f}" font-size="11" font-weight="700" fill="#b45309">CHỜ CHỐT</text>')
    lines.append(f'<text x="{leg_x + 130:.0f}" y="{ty:.0f}" font-size="10.8" fill="#334155">{html.escape(" · ".join(str(x) for x in pending)[:86])}</text>')

    # Dòng kiểm chứng tổng & khoảng sơ chế
    seg0_base = [m for m in spec.modules if m.segment_id == segs[0].id and m.tier in ("BASE", "FULL", "TALL")]
    sum_expr = "+".join(str(int(round(m.width))) for m in seg0_base)
    sum_val = int(round(sum(float(m.width) for m in seg0_base)))
    # Tính khoảng sơ chế giữa SINK và COOKTOP trên cùng nhánh
    prep_w = 0.0
    sink_i = next((i for i, m in enumerate(all_base) if str(m.role).upper() == "SINK"), None)
    cook_i = next((i for i, m in enumerate(all_base) if str(m.role).upper() == "COOKTOP"), None)
    if sink_i is not None and cook_i is not None and abs(cook_i - sink_i) > 1:
        lo, hi = min(sink_i, cook_i), max(sink_i, cook_i)
        prep_w = sum(float(m.width) for m in all_base[lo + 1 : hi])

    check_line = f"{sum_expr} = {_fmt_mm(sum_val)}"
    if prep_w > 0:
        check_line += f" · sơ chế {_fmt_mm(prep_w)}"
    lines.append(f'<line x1="{leg_x + 14:.0f}" y1="{leg_y + leg_h - 38:.0f}" x2="{leg_x + leg_w - 14:.0f}" y2="{leg_y + leg_h - 38:.0f}" stroke="#cbd5e1" stroke-width="1"/>')
    lines.append(f'<text x="{leg_x + 16:.0f}" y="{leg_y + leg_h - 16:.0f}" font-size="11.5" font-weight="800" fill="#102a43">{html.escape(check_line)}</text>')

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
<title>MỘC v6 — Bản Vẽ Bổ Kỹ Thuật 4-trong-1 ({html.escape(cabinet_id)})</title>
<style>
  @page {{ size: A3 landscape; margin: 6mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 16px; color: #0f172a; background: #f1f5f9; }}
  .toolbar {{ max-width: 1680px; margin: 0 auto 12px; display: flex; align-items: center; justify-content: space-between; gap: 10px; }}
  .toolbar-btns {{ display: flex; gap: 8px; }}
  .btn {{ padding: 8px 14px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; color: #0f172a; font-weight: 700; cursor: pointer; font-size: 13px; }}
  .btn.primary {{ background: #0284c7; border-color: #0284c7; color: #fff; }}
  .btn.success {{ background: #16a34a; border-color: #16a34a; color: #fff; }}
  .sheet {{ max-width: 1680px; margin: 0 auto; background: #fff; padding: 14px; border: 1px solid #cbd5e1; border-radius: 8px; }}
  .svg-wrap {{ overflow-x: auto; background: #fff; }}
  .svg-wrap svg {{ width: 100%; height: auto; display: block; }}
  h2 {{ margin: 18px 0 10px; font-size: 14px; color: #102a43; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 10px; text-align: left; }}
  th {{ background: #f1f5f9; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 4px; font-weight: 700; font-size: 11px; color: #fff; }}
  .badge.elec {{ background: #dc2626; }}
  .badge.water {{ background: #2563eb; }}
  @media print {{
    body {{ background: #fff; margin: 0; }}
    .toolbar {{ display: none !important; }}
    .sheet {{ border: none; padding: 0; max-width: none; }}
    .mep-table-block {{ page-break-before: always; }}
  }}
</style>
</head>
<body>
<div class="toolbar">
  <div style="font-weight:700;color:#102a43;">MỘC STUDIO v6 — Tờ Chốt Phương Án 4-trong-1 ({html.escape(cabinet_id)})</div>
  <div class="toolbar-btns">
    <button class="btn success" onclick="downloadPng()">🖼 Tải ảnh PNG nét cao gửi Zalo</button>
    <button class="btn primary" onclick="window.print()">🖨 In / Lưu PDF (Khổ A3 Ngang)</button>
  </div>
</div>
<div class="sheet">
  <div class="svg-wrap" id="svgWrap">{svg_content}</div>
  <div class="mep-table-block">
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
</div>
<script>
function downloadPng() {{
  const svgEl = document.querySelector('#svgWrap svg');
  if (!svgEl) return;
  const xml = new XMLSerializer().serializeToString(svgEl);
  const blob = new Blob([xml], {{ type: 'image/svg+xml;charset=utf-8' }});
  const url = URL.createObjectURL(blob);
  const img = new Image();
  img.onload = function() {{
    const scale = 2;
    const canvas = document.createElement('canvas');
    canvas.width = (svgEl.viewBox.baseVal.width || 1680) * scale;
    canvas.height = (svgEl.viewBox.baseVal.height || 1120) * scale;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    URL.revokeObjectURL(url);
    const a = document.createElement('a');
    a.download = 'BAN_VE_BO_KY_THUAT_{html.escape(cabinet_id)}.png';
    a.href = canvas.toDataURL('image/png');
    a.click();
  }};
  img.src = url;
}}
</script>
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
