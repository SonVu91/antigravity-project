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
    """Tính tọa độ X (toàn cục & theo từng nhánh SEG_1/SEG_2) cho BASE/FULL/TALL và UPPER."""
    result: Dict[str, List[Dict[str, Any]]] = {"BASE": [], "UPPER": []}
    for tier_key, tier_filter in (("BASE", {"BASE", "FULL", "TALL"}), ("UPPER", {"UPPER"})):
        cursor = 0.0
        seg_cursors: Dict[str, float] = {}
        for mod in spec.modules:
            if mod.tier not in tier_filter:
                continue
            seg_id = str(getattr(mod, "segment_id", None) or "SEG_1").upper()
            w = float(mod.width)
            x0 = cursor
            x1 = cursor + w
            sx0 = seg_cursors.get(seg_id, 0.0)
            sx1 = sx0 + w
            seg_cursors[seg_id] = sx1
            result[tier_key].append(
                {
                    "module": mod,
                    "id": mod.id,
                    "role": str(mod.role or "").strip().upper(),
                    "tier": mod.tier,
                    "segment_id": seg_id,
                    "width": w,
                    "x0": round(x0, 2),
                    "x1": round(x1, 2),
                    "center_x": round(0.5 * (x0 + x1), 2),
                    "seg_x0": round(sx0, 2),
                    "seg_x1": round(sx1, 2),
                    "seg_center_x": round(0.5 * (sx0 + sx1), 2),
                    "hardware_code": mod.hardware_code,
                }
            )
            cursor = x1
    return result


def _compute_mep_elevations(spec: CabinetSpec) -> Dict[str, float]:
    """Tính 4 tầng cao độ MEP chuẩn xưởng MỘC v6 (neo tương đối theo chiều cao tủ, Z tính từ FLOOR)."""
    is_kitchen = spec.cabinet_type == "kitchen"
    has_dw = any(str(m.role or "").upper() == "DISHWASHER" for m in spec.modules)
    counter_h = float(spec.overrides.counter_height or (860.0 if has_dw else 820.0))
    backsplash_h = 600.0
    total_h = float(spec.overrides.total_height or spec.ceiling_height or 2700.0)
    z_lower = 580.0 if counter_h >= 780.0 else round(max(450.0, counter_h - 250.0), 1)
    z_splash = round(min(1180.0, max(1120.0, counter_h + 290.0)), 1)
    upper_z0 = counter_h + backsplash_h
    z_hood_wire = round(upper_z0 + 400.0, 1)
    top_filler_h = 50.0
    ceil_d_ov = spec.overrides.upper_ceiling_depth
    has_ceil_tier = is_kitchen and total_h >= 2400.0 and (ceil_d_ov is None or float(ceil_d_ov) > 0.0)
    avail_above_bs = max(600.0, total_h - top_filler_h - upper_z0)
    ceil_h = max(300.0, round(avail_above_bs - 800.0)) if has_ceil_tier and avail_above_bs >= 1000.0 else 0.0
    upper_h = round(avail_above_bs - ceil_h) if is_kitchen else 500.0
    upper_z1 = upper_z0 + upper_h
    return {
        "counter_h": round(counter_h, 1),
        "backsplash_h": round(backsplash_h, 1),
        "upper_z0": round(upper_z0, 1),
        "upper_z1": round(upper_z1, 1),
        "ceil_h": round(ceil_h, 1),
        "total_h": round(total_h, 1),
        "z_water_supply": 500.0,
        "z_water_drain": 400.0,
        "z_lower": round(z_lower, 1),
        "z_splash": round(z_splash, 1),
        "z_hood_wire": round(z_hood_wire, 1),
    }


def _subtract_intervals(
    base_intervals: List[Tuple[float, float]],
    blocked: List[Tuple[float, float]],
) -> List[Tuple[float, float]]:
    cur = list(base_intervals)
    for b0, b1 in blocked:
        nxt: List[Tuple[float, float]] = []
        for a0, a1 in cur:
            if b1 <= a0 or b0 >= a1:
                nxt.append((a0, a1))
            else:
                if b0 > a0:
                    nxt.append((a0, b0))
                if b1 < a1:
                    nxt.append((b1, a1))
        cur = nxt
    return [(round(a0, 1), round(a1, 1)) for a0, a1 in cur if (a1 - a0) >= 80.0]


def compute_mep_points(spec: CabinetSpec, compiled: Optional[CompiledCabinet] = None) -> List[Dict[str, Any]]:
    """Tính danh sách điểm chờ MEP chuẩn xưởng MỘC v6 (xem docs/workshop_specs/05_dien_nuoc_bep_mep.md)."""
    bounds = _module_bounds_by_tier(spec)
    base_list = bounds["BASE"]
    upper_list = bounds["UPPER"]
    elev = _compute_mep_elevations(spec)
    z_lower = elev["z_lower"]
    z_splash = elev["z_splash"]
    z_hood_wire = elev["z_hood_wire"]
    z_water_supply = elev["z_water_supply"]
    z_water_drain = elev["z_water_drain"]
    upper_z1 = elev["upper_z1"]
    total_h = elev["total_h"]

    # Gom khoang theo nhánh để xử lý chuẩn cả bếp chữ I và chữ L
    seg_ids: List[str] = []
    for item in base_list + upper_list:
        sid = item["segment_id"]
        if sid not in seg_ids:
            seg_ids.append(sid)
    if not seg_ids:
        seg_ids = ["SEG_1"]

    mep_list: List[Dict[str, Any]] = []
    has_dw_global = any(b["role"] == "DISHWASHER" for b in base_list)
    has_cooktop_global = any(b["role"] == "COOKTOP" for b in base_list)
    splash_socket_idx = 0
    at_combo_placed = False

    segs = spec.placement.segments
    is_l_shape = spec.placement.shape == "L_SHAPE" and len(segs) >= 2
    base_d0 = float(segs[0].base_depth or 600.0) if segs else 600.0
    cf_base = float(spec.overrides.corner_filler_base if spec.overrides.corner_filler_base is not None else 25.0)
    seg2_corner_w = round(base_d0 + cf_base, 1) if is_l_shape else 0.0

    # Tính offset để đối chiếu tọa độ X toàn cục và theo nhánh (wall_x đo từ mép tường góc L)
    for seg_id in seg_ids:
        seg_base = [b for b in base_list if b["segment_id"] == seg_id]
        seg_upper = [u for u in upper_list if u["segment_id"] == seg_id]
        sink_entry = next((b for b in seg_base if b["role"] == "SINK"), None)
        dw_entry = next((b for b in seg_base if b["role"] == "DISHWASHER"), None)
        cook_entry = next((b for b in seg_base if b["role"] == "COOKTOP"), None)
        oven_entry = next((b for b in seg_base if b["role"] in {"OVEN_BASE", "OVEN"}), None)
        wall_off = seg2_corner_w if (is_l_shape and seg_id != "SEG_1") else 0.0

        # Offset của khoang UPPER trên nhánh nếu đầu nhánh là FRIDGE / TALL_PANTRY (tầng dưới có tủ cao)
        seg_base_len = seg_base[-1]["seg_x1"] if seg_base else 0.0
        seg_upper_len = seg_upper[-1]["seg_x1"] if seg_upper else 0.0
        left_tall_w = 0.0
        for b in seg_base:
            if b["role"] in {"FRIDGE", "TALL_PANTRY", "OVEN_TOWER"}:
                left_tall_w += b["width"]
            else:
                break
        upper_offset_x = 0.0
        if seg_upper and seg_base_len > 0.0 and (seg_base_len - seg_upper_len) >= (left_tall_w - 50.0) and left_tall_w > 0.0:
            upper_offset_x = left_tall_w

        # Tính trước vị trí ổ cắm đôi gộp cho cặp SINK + DISHWASHER (đặt giữa 1 cánh khoang Chậu sát MRB)
        sink_shared_sx: Optional[float] = None
        sink_shared_x: Optional[float] = None
        if sink_entry is not None:
            if dw_entry is not None:
                # Đặt đúng tim cánh khoang Chậu nằm sát Máy rửa bát (25% từ mép sát MRB)
                frac = 0.25 if sink_entry["width"] >= 550.0 else 0.35
                if dw_entry["seg_center_x"] < sink_entry["seg_center_x"]:
                    sink_shared_sx = round(sink_entry["seg_x0"] + sink_entry["width"] * frac, 1)
                    sink_shared_x = round(sink_entry["x0"] + sink_entry["width"] * frac, 1)
                else:
                    sink_shared_sx = round(sink_entry["seg_x1"] - sink_entry["width"] * frac, 1)
                    sink_shared_x = round(sink_entry["x1"] - sink_entry["width"] * frac, 1)
            else:
                offset_sock = min(180.0, sink_entry["width"] * 0.25) if sink_entry["width"] >= 450.0 else 0.0
                sink_shared_sx = round(sink_entry["seg_center_x"] + offset_sock, 1)
                sink_shared_x = round(sink_entry["center_x"] + offset_sock, 1)

        # Tính trước vị trí nguồn gầm gộp cho cặp COOKTOP + OVEN_BASE (đặt tim nửa khoang/cánh Bếp từ phía sát Lò nướng)
        cook_shared_sx: Optional[float] = None
        cook_shared_x: Optional[float] = None
        if cook_entry is not None:
            if oven_entry is not None:
                frac_c = 0.25 if cook_entry["width"] >= 550.0 else 0.35
                if oven_entry["seg_center_x"] > cook_entry["seg_center_x"]:
                    cook_shared_sx = round(cook_entry["seg_x1"] - cook_entry["width"] * frac_c, 1)
                    cook_shared_x = round(cook_entry["x1"] - cook_entry["width"] * frac_c, 1)
                else:
                    cook_shared_sx = round(cook_entry["seg_x0"] + cook_entry["width"] * frac_c, 1)
                    cook_shared_x = round(cook_entry["x0"] + cook_entry["width"] * frac_c, 1)
            else:
                cook_shared_sx = round(cook_entry["seg_center_x"], 1)
                cook_shared_x = round(cook_entry["center_x"], 1)

        # 1. TẦNG DƯỚI (NƯỚC Z=400/500 & ĐIỆN GẦM Z=580)
        for idx, b in enumerate(seg_base):
            role = b["role"]
            cx = b["center_x"]
            scx = b["seg_center_x"]
            mod_id = b["id"]

            if role == "SINK":
                mrb_note = " (kèm van chia T cho MRB & lọc nước)" if has_dw_global else " (kèm van chia T cho lọc nước)"
                mep_list.append(
                    {
                        "type": "NUOC",
                        "layer": "WATER",
                        "symbol": "WATER_POINT",
                        "code": "CAP_NUOC_NONG_LANH",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "x": round(cx, 1),
                        "seg_x": round(scx, 1),
                        "wall_x": round(wall_off + scx, 1),
                        "elevation_z": z_water_supply,
                        "ref_z": "FLOOR",
                        "spec_note": f"Cấp nóng Ø21 (trái) + Cấp lạnh Ø21 (phải){mrb_note}",
                        "label": f"Cấp nước nóng/lạnh Ø21{mrb_note}",
                    }
                )
                mep_list.append(
                    {
                        "type": "NUOC",
                        "layer": "WATER",
                        "symbol": "WATER_POINT",
                        "code": "THOAT_NUOC_CHAU",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "x": round(cx, 1),
                        "seg_x": round(scx, 1),
                        "wall_x": round(wall_off + scx, 1),
                        "elevation_z": z_water_drain,
                        "ref_z": "FLOOR",
                        "spec_note": "Ống thoát PVC Ø48/60 (+ nhánh chữ Y MRB)" if has_dw_global else "Ống thoát PVC Ø48/60",
                        "label": "Thoát nước chậu rửa PVC Ø48/60 (gộp tim cấp nước)",
                    }
                )
                sock_sx = sink_shared_sx if sink_shared_sx is not None else round(scx, 1)
                sock_x = sink_shared_x if sink_shared_x is not None else round(cx, 1)
                shared_lbl = (
                    "Ổ cắm đôi (dùng chung MRB + Lọc nước)"
                    if dw_entry is not None
                    else "Ổ cắm đôi khoang chậu (Lọc nước RO)"
                )
                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "LOWER_ELEC",
                        "symbol": "DOUBLE_SOCKET",
                        "code": "O_CAM_MAY_LOC_NUOC",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "x": sock_x,
                        "seg_x": sock_sx,
                        "wall_x": round(wall_off + sock_sx, 1),
                        "elevation_z": z_lower,
                        "ref_z": "FLOOR",
                        "short_label": "Ổ cắm đôi\n(MRB + Lọc nước)" if dw_entry is not None else "Ổ cắm đôi\n(Lọc nước)",
                        "spec_note": "Ổ cắm đôi chống ẩm 16A, dây 2x2.5mm² + E (đặt giữa cánh sát MRB)" if dw_entry is not None else "Ổ cắm đôi chống ẩm, dây 2x2.5mm² + E",
                        "label": shared_lbl,
                    }
                )
            elif role in {"OVEN_BASE", "OVEN"}:
                # QUY TẮC BẮT BIẾN: Cấm đặt ổ cắm sau lưng Lò nướng/vi sóng -> gộp chung ổ khoang Bếp từ (nếu cạnh nhau) hoặc đẩy sang khoang kề bên
                target = cook_entry
                if target is None:
                    neighbors = []
                    if idx > 0:
                        neighbors.append(seg_base[idx - 1])
                    if idx + 1 < len(seg_base):
                        neighbors.append(seg_base[idx + 1])
                    valid_nb = [n for n in neighbors if n["role"] not in {"DISHWASHER", "FRIDGE", "TALL_PANTRY", "OVEN_TOWER"}]
                    target = valid_nb[0] if valid_nb else (neighbors[0] if neighbors else None)

                is_shared_with_cook = target is not None and target["role"] == "COOKTOP" and cook_shared_sx is not None
                if is_shared_with_cook:
                    ov_sx = cook_shared_sx
                    ov_x = cook_shared_x
                    target_id = target["id"]
                    target_role = target["role"]
                elif target is not None:
                    frac_n = 0.25 if target["width"] >= 550.0 else 0.35
                    if target["seg_center_x"] > scx:
                        ov_x = round(target["x0"] + target["width"] * frac_n, 1)
                        ov_sx = round(target["seg_x0"] + target["width"] * frac_n, 1)
                    else:
                        ov_x = round(target["x1"] - target["width"] * frac_n, 1)
                        ov_sx = round(target["seg_x1"] - target["width"] * frac_n, 1)
                    target_id = target["id"]
                    target_role = target["role"]
                else:
                    ov_x = round(cx, 1)
                    ov_sx = round(scx, 1)
                    target_id = mod_id
                    target_role = role

                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "LOWER_ELEC",
                        "symbol": "DOUBLE_SOCKET",
                        "code": "CB_LO_NUONG_20A",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "placed_in_module_id": target_id,
                        "shared_with": "O_CAM_BEP_TU" if is_shared_with_cook else None,
                        "x": ov_x,
                        "seg_x": ov_sx,
                        "wall_x": round(wall_off + ov_sx, 1),
                        "elevation_z": z_lower,
                        "ref_z": "FLOOR",
                        "short_label": "Ổ cắm đôi\n(Lò nướng)",
                        "spec_note": "Gộp chung 1 vị trí nguồn gầm với Bếp từ (tim cánh sát Lò), dây 2x2.5mm² + E" if is_shared_with_cook else "Ổ cắm đôi 20A, dây 2x2.5mm² + E (đẩy sang khoang kề bên)",
                        "label": f"Nguồn Lò nướng / vi sóng (gộp chung khoang {target_role} {target_id})",
                    }
                )
            elif role == "DISHWASHER":
                # QUY TẮC BẮT BIẾN: Không đặt điện/nước sau lưng MRB -> gộp chung 1 ổ cắm đôi tại tim cánh khoang Chậu sát MRB
                target = sink_entry
                if target is None:
                    neighbors = []
                    if idx > 0:
                        neighbors.append(seg_base[idx - 1])
                    if idx + 1 < len(seg_base):
                        neighbors.append(seg_base[idx + 1])
                    target = neighbors[0] if neighbors else None

                is_shared_with_sink = target is not None and target["role"] == "SINK" and sink_shared_sx is not None
                if is_shared_with_sink:
                    mrb_elec_sx = sink_shared_sx
                    mrb_elec_x = sink_shared_x
                    mrb_water_sx = round(target["seg_center_x"], 1)
                    mrb_water_x = round(target["center_x"], 1)
                    target_id = target["id"]
                    target_role = target["role"]
                elif target is not None:
                    frac_m = 0.25 if target["width"] >= 550.0 else 0.35
                    if target["seg_center_x"] > scx:
                        mrb_elec_x = round(target["x0"] + target["width"] * frac_m, 1)
                        mrb_elec_sx = round(target["seg_x0"] + target["width"] * frac_m, 1)
                        mrb_water_x = round(target["x0"] + min(200.0, target["width"] * 0.40), 1)
                        mrb_water_sx = round(target["seg_x0"] + min(200.0, target["width"] * 0.40), 1)
                    else:
                        mrb_elec_x = round(target["x1"] - target["width"] * frac_m, 1)
                        mrb_elec_sx = round(target["seg_x1"] - target["width"] * frac_m, 1)
                        mrb_water_x = round(target["x1"] - min(200.0, target["width"] * 0.40), 1)
                        mrb_water_sx = round(target["seg_x1"] - min(200.0, target["width"] * 0.40), 1)
                    target_id = target["id"]
                    target_role = target["role"]
                else:
                    mrb_elec_x = round(cx, 1)
                    mrb_elec_sx = round(scx, 1)
                    mrb_water_x = round(cx, 1)
                    mrb_water_sx = round(scx, 1)
                    target_id = mod_id
                    target_role = role

                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "LOWER_ELEC",
                        "symbol": "DOUBLE_SOCKET",
                        "code": "O_CAM_MAY_RUA_BAT",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "placed_in_module_id": target_id,
                        "shared_with": "O_CAM_MAY_LOC_NUOC" if is_shared_with_sink else None,
                        "x": mrb_elec_x,
                        "seg_x": mrb_elec_sx,
                        "wall_x": round(wall_off + mrb_elec_sx, 1),
                        "elevation_z": z_lower,
                        "ref_z": "FLOOR",
                        "short_label": "Ổ cắm đôi\n(Máy rửa bát)",
                        "spec_note": "Gộp chung 1 mặt ổ cắm đôi khoang Chậu (đặt tim cánh sát MRB)" if is_shared_with_sink else "Ổ cắm đôi chống ẩm 16A, dây 2x2.5mm² + E",
                        "label": f"Ổ cắm Máy rửa bát (dùng chung ổ khoang {target_role} {target_id})",
                    }
                )
                mep_list.append(
                    {
                        "type": "NUOC",
                        "layer": "WATER",
                        "symbol": "WATER_POINT",
                        "code": "CAP_THOAT_MAY_RUA_BAT",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "placed_in_module_id": target_id,
                        "x": mrb_water_x,
                        "seg_x": mrb_water_sx,
                        "wall_x": round(wall_off + mrb_water_sx, 1),
                        "elevation_z": z_water_drain,
                        "ref_z": "FLOOR",
                        "spec_note": "Chia T cấp lạnh Ø21 + nhánh Y thoát Ø48 tại tim khoang chậu",
                        "label": f"Cấp/thoát nước Máy rửa bát (chia T tại khoang {target_role} {target_id})",
                    }
                )
            elif role == "COOKTOP":
                csx = cook_shared_sx if cook_shared_sx is not None else round(scx, 1)
                cx_use = cook_shared_x if cook_shared_x is not None else round(cx, 1)
                with_oven = oven_entry is not None
                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "LOWER_ELEC",
                        "symbol": "DOUBLE_SOCKET",
                        "code": "O_CAM_BEP_TU",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "x": cx_use,
                        "seg_x": csx,
                        "wall_x": round(wall_off + csx, 1),
                        "elevation_z": z_lower,
                        "ref_z": "FLOOR",
                        "short_label": "Ổ đôi + Dây 4.0\n(Bếp từ + Lò)" if with_oven else "Đầu chờ 4.0\n(Bếp từ)",
                        "spec_note": "Gộp 1 vị trí (tim cánh sát Lò): Ổ đôi Lò nướng + Dây 2x4.0mm²+E từ AT 32A kính ốp" if with_oven else "Dây nguồn 2x4.0mm² + E nối từ AT 32A kính ốp",
                        "label": "Nguồn Bếp từ + Ổ đôi Lò nướng (gộp 1 vị trí tim cánh sát Lò)" if with_oven else "Đầu chờ nguồn Bếp từ dưới gầm (dây 4.0mm² nối từ AT 32A kính ốp)",
                    }
                )
            elif role == "FRIDGE":
                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "LOWER_ELEC",
                        "symbol": "DOUBLE_SOCKET",
                        "code": "O_CAM_TU_LANH",
                        "segment_id": seg_id,
                        "module_id": mod_id,
                        "x": round(cx, 1),
                        "seg_x": round(scx, 1),
                        "wall_x": round(wall_off + scx, 1),
                        "elevation_z": z_lower,
                        "ref_z": "FLOOR",
                        "short_label": "Ổ cắm đôi\n(Tủ lạnh 24/7)",
                        "spec_note": "Ổ cắm đôi 24/7 nguồn riêng, dây 2x2.5mm² + E, CB 16A",
                        "label": "Ổ cắm đôi Tủ lạnh (nguồn riêng 24/7)",
                    }
                )

        # 2. TẦNG KÍNH ỐP BẾP (Z ≈ 1150mm): Cụm 2 mặt ghép đôi (AT 32A + CT LED/hút mùi + Ổ cắm) & Ổ cắm đôi rải bàn
        if spec.cabinet_type == "kitchen" and seg_base:
            counter_runs: List[Tuple[float, float]] = []
            for b in seg_base:
                if b["role"] in {"FRIDGE", "TALL_PANTRY", "OVEN_TOWER"}:
                    continue
                if counter_runs and abs(b["seg_x0"] - counter_runs[-1][1]) <= 2.0:
                    counter_runs[-1] = (counter_runs[-1][0], b["seg_x1"])
                else:
                    counter_runs.append((b["seg_x0"], b["seg_x1"]))

            # Trừ vùng cấm Chậu rửa & Bếp từ (cách mép >= 150mm; fallback 60mm nếu bếp ngắn)
            no_go_150: List[Tuple[float, float]] = []
            no_go_60: List[Tuple[float, float]] = []
            for b in seg_base:
                if b["role"] in {"SINK", "COOKTOP"}:
                    no_go_150.append((b["seg_x0"] - 150.0, b["seg_x1"] + 150.0))
                    no_go_60.append((b["seg_x0"] - 60.0, b["seg_x1"] + 60.0))

            free_zones = _subtract_intervals(counter_runs, no_go_150)
            if not free_zones and counter_runs:
                free_zones = _subtract_intervals(counter_runs, no_go_60)

            seg_global_offset = seg_base[0]["x0"] - seg_base[0]["seg_x0"]
            at_sx_in_seg: Optional[float] = None

            should_place_at = (
                not at_combo_placed
                and free_zones
                and (cook_entry is not None or (not has_cooktop_global and seg_id == seg_ids[0]))
            )
            if should_place_at:
                best_zone = None
                if cook_entry is not None and sink_entry is not None:
                    lo = min(sink_entry["seg_center_x"], cook_entry["seg_center_x"])
                    hi = max(sink_entry["seg_center_x"], cook_entry["seg_center_x"])
                    between = [z for z in free_zones if lo <= 0.5 * (z[0] + z[1]) <= hi]
                    if between:
                        best_zone = min(between, key=lambda z: abs(0.5 * (z[0] + z[1]) - cook_entry["seg_center_x"]))
                if best_zone is None and cook_entry is not None:
                    best_zone = min(free_zones, key=lambda z: abs(0.5 * (z[0] + z[1]) - cook_entry["seg_center_x"]))
                if best_zone is None:
                    best_zone = max(free_zones, key=lambda z: z[1] - z[0])

                z0, z1 = best_zone
                if cook_entry is not None and (z1 - z0) >= 650.0:
                    if 0.5 * (z0 + z1) < cook_entry["seg_center_x"]:
                        at_sx = round(z1 - 140.0, 1)
                    else:
                        at_sx = round(z0 + 140.0, 1)
                else:
                    at_sx = round(0.5 * (z0 + z1), 1)
                at_sx_in_seg = at_sx
                at_combo_placed = True
                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "SPLASH_ELEC",
                        "symbol": "AT_SWITCH_COMBO",
                        "code": "CUM_AT_BEP_CONG_TAC_OCAM",
                        "segment_id": seg_id,
                        "module_id": cook_entry["id"] if cook_entry else seg_base[0]["id"],
                        "x": round(seg_global_offset + at_sx, 1),
                        "seg_x": at_sx,
                        "wall_x": round(wall_off + at_sx, 1),
                        "elevation_z": z_splash,
                        "ref_z": "FLOOR",
                        "spec_note": "2 mặt ghép đôi: Mặt 1 AT bếp từ 32A (4.0mm²) | Mặt 2 Công tắc LED, hút mùi + Ổ cắm",
                        "label": "Cụm AT bếp từ 32A (Mặt 1) + Công tắc LED, hút mùi & Ổ cắm (Mặt 2)",
                    }
                )

            placed_splash_xs: List[float] = [at_sx_in_seg] if at_sx_in_seg is not None else []
            for z0, z1 in free_zones:
                span = z1 - z0
                if span < 180.0:
                    continue
                candidates: List[float] = []
                if at_sx_in_seg is not None and z0 <= at_sx_in_seg <= z1:
                    if (at_sx_in_seg - z0) >= 450.0:
                        candidates.append(round(0.5 * (z0 + (at_sx_in_seg - 200.0)), 1))
                    if (z1 - at_sx_in_seg) >= 450.0:
                        candidates.append(round(0.5 * ((at_sx_in_seg + 200.0) + z1), 1))
                else:
                    candidates.append(round(0.5 * (z0 + z1), 1))

                for cand_x in candidates:
                    if any(abs(cand_x - px) < 320.0 for px in placed_splash_xs):
                        continue
                    placed_splash_xs.append(cand_x)
                    splash_socket_idx += 1
                    mep_list.append(
                        {
                            "type": "DIEN",
                            "layer": "SPLASH_ELEC",
                            "symbol": "DOUBLE_SOCKET",
                            "code": f"O_CAM_KINH_OP_{splash_socket_idx}",
                            "segment_id": seg_id,
                            "module_id": f"{seg_id}_SPLASH_{splash_socket_idx}",
                            "x": round(seg_global_offset + cand_x, 1),
                            "seg_x": cand_x,
                            "wall_x": round(wall_off + cand_x, 1),
                            "elevation_z": z_splash,
                            "ref_z": "FLOOR",
                            "spec_note": "Ổ cắm đôi mặt bàn (nồi cơm/ấm siêu tốc), dây 2x2.5mm² + E, RCBO 20A",
                            "label": f"Ổ cắm đôi kính ốp #{splash_socket_idx} (bàn thao tác)",
                        }
                    )

        # 3. TẦNG TRÊN: Dây chờ hút mùi (Z≈1900), Ống nhựa D150 xuyên trần & Dây chờ LED 2x1.5 giấu Driver 12V
        # Lưu ý: trên SEG_2 chữ L, tủ trên chạy sát tường góc L (tức seg_x0 bắt đầu từ 350mm sau tường góc, không phải 625mm!)
        upper_d0 = float(segs[0].upper_depth or 350.0) if segs else 350.0
        upper_wall_off = upper_d0 if (is_l_shape and seg_id != "SEG_1") else 0.0
        for u in seg_upper:
            if u["role"] == "HOOD":
                hx = round(u["center_x"] + upper_offset_x, 1)
                hsx = round(u["seg_center_x"] + upper_offset_x, 1)
                hwx = round(upper_wall_off + hsx, 1)
                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "UPPER_MEP",
                        "symbol": "HOOD_WIRE",
                        "code": "O_CAM_HUT_MUI",
                        "segment_id": seg_id,
                        "module_id": u["id"],
                        "x": hx,
                        "seg_x": hsx,
                        "wall_x": hwx,
                        "elevation_z": z_hood_wire,
                        "ref_z": "FLOOR",
                        "spec_note": "Dây chờ 2x1.5mm² cấp từ công tắc hút mùi kính ốp",
                        "label": "Dây chờ hút mùi (tâm khoang hút mùi)",
                    }
                )
                mep_list.append(
                    {
                        "type": "THONG_GIO",
                        "layer": "VENT",
                        "symbol": "HOOD_PIPE_D150",
                        "code": "ONG_HUT_MUI_D150",
                        "segment_id": seg_id,
                        "module_id": u["id"],
                        "x": hx,
                        "seg_x": hsx,
                        "wall_x": hwx,
                        "elevation_z": total_h,
                        "ref_z": "FLOOR",
                        "spec_note": "Ống nhựa PVC D150 đục thẳng tâm hút mùi xuyên nóc/trần",
                        "label": "Ống nhựa chờ hút mùi D150 xuyên trần",
                    }
                )
                mep_list.append(
                    {
                        "type": "DIEN",
                        "layer": "UPPER_MEP",
                        "symbol": "LED_WIRE",
                        "code": "DAY_CHO_LED_GAM",
                        "segment_id": seg_id,
                        "module_id": u["id"],
                        "x": round(hx + 80.0, 1),
                        "seg_x": round(hsx + 80.0, 1),
                        "wall_x": round(hwx + 80.0, 1),
                        "elevation_z": round(upper_z1, 1),
                        "ref_z": "FLOOR",
                        "spec_note": "Dây chờ 2x1.5mm² từ công tắc LED lên nóc tủ / khoang hút mùi giấu Driver 12V",
                        "label": "Dây chờ nguồn LED gầm (đặt Driver 12V trên nóc tủ / khoang hút mùi)",
                    }
                )

    if spec.cabinet_type == "wardrobe":
        led_mode = str(getattr(spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL").strip().upper()
        if led_mode != "NONE":
            seg0 = spec.placement.segments[0]
            w_total = float(seg0.length or 2400.0)
            top_filler = float(spec.overrides.top_filler or 60.0)
            mep_list.append(
                {
                    "type": "DIEN",
                    "layer": "UPPER_MEP",
                    "symbol": "LED_WIRE",
                    "code": "NGUON_LED_TU_AO_12V",
                    "segment_id": "SEG_1",
                    "module_id": "WARDROBE_LED",
                    "x": round(w_total * 0.5, 1),
                    "seg_x": round(w_total * 0.5, 1),
                    "wall_x": round(w_total * 0.5, 1),
                    "elevation_z": round(total_h - max(top_filler * 0.5, 30.0), 1),
                    "ref_z": "FLOOR",
                    "spec_note": f"Dây chờ 2x1.5mm² trên nóc tủ áo giấu Driver LED 12V (chế độ LED {led_mode})",
                    "label": "Dây chờ nguồn Driver LED 12V trên nóc tủ áo",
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


def _render_wardrobe_a3_svg(
    spec: CabinetSpec,
    bounds: Dict[str, List[Dict[str, Any]]],
    mep_points: List[Dict[str, Any]],
) -> str:
    """Vẽ Tờ Chốt Phương Án 2D A3 Ngang 4-trong-1 chuyên biệt cho Hệ Tủ Áo (MỘC v6):
    1. Mặt đứng đóng cánh (hồi phủ, phào trần 60mm, cánh gỗ / cánh kính nhôm 21mm / khung gỗ 80mm, kệ bo cong)
    2. Mặt đứng mở cánh (X-Ray nội thất: suốt treo, đợt gấp, ngăn kéo âm + thanh đệm 60mm, giá quần âu, LED ABF_LED7)
    3. Mặt cắt ngang A-A (chiều sâu lọt lòng, khớp nối 60mm, khe móc 25mm vát 45°, len chân 80mm, phào 60mm)
    4. Mặt bằng & Sơ đồ cấp nguồn LED 12V (tích hợp dây chờ nguồn Driver LED trên nóc tủ & chú thích xưởng).
    """
    segs = spec.placement.segments
    seg0 = segs[0]
    total_w = float(seg0.length or 2400.0)
    is_sliding = str(getattr(spec.overrides, "door_type", "HINGED") or "HINGED").strip().upper() == "SLIDING"
    is_full_height = bool(getattr(spec.overrides, "wardrobe_full_height", True))
    lwf = max(0.0, float(getattr(spec.overrides, "left_wall_filler", 0.0) or 0.0))
    rwf = max(0.0, float(getattr(spec.overrides, "right_wall_filler", 0.0) or 0.0))
    outer_d = float(seg0.base_depth or (650.0 if is_sliding else 600.0))
    if is_sliding and outer_d < 630.0:
        outer_d = 650.0
    carcass_d = (outer_d - 85.0) if is_sliding else max(400.0, outer_d - 19.0)
    total_h = float(spec.overrides.total_height or spec.ceiling_height or 2700.0)
    plinth_h = float(spec.overrides.plinth_height or 80.0)
    top_filler_h = float(spec.overrides.top_filler or 60.0) if is_full_height else 0.0
    upper_mods = [m for m in spec.modules if m.tier == "UPPER"] if is_full_height else []
    base_mods = [m for m in spec.modules if m.tier in ("BASE", "FULL")]
    upper_h = float(spec.overrides.upper_cabinet_height or 500.0) if upper_mods else 0.0
    lower_h = max(600.0, total_h - plinth_h - top_filler_h - upper_h)

    door_style = str(getattr(spec.overrides, "wardrobe_door_style", "WOOD_HINGED") or "WOOD_HINGED").upper()
    led_mode = str(getattr(spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL").upper()
    handle_mode = str(getattr(spec.overrides, "wardrobe_lower_handle_mode", "HANDLE") or "HANDLE").upper()
    upper_door_style = str(getattr(spec.overrides, "wardrobe_upper_door_style", "BEVELED_45") or "BEVELED_45").upper()
    rounded_style = str(getattr(spec.overrides, "wardrobe_rounded_style", "OPEN_CURVED") or "OPEN_CURVED").upper()
    rounded_r = float(getattr(spec.overrides, "wardrobe_rounded_radius", 120.0) or 120.0)
    rounded_lh = float(getattr(spec.overrides, "wardrobe_rounded_lower_height", 850.0) or 850.0)
    status_txt = (
        "ĐÃ KHÓA CẮT"
        if getattr(spec, "drawing_status", "UNCONFIRMED_NO_CUT") == "LOCKED_FOR_CUT"
        else "CHƯA KHÓA CẮT"
    )
    if is_sliding:
        door_label = "Hệ cánh lùa (sâu 650mm, khấu ray 85mm)"
    else:
        door_label = {
            "WOOD_HINGED": "Cánh gỗ mở MDF 17mm",
            "GLASS_ALUMINUM_20": "Cánh kính khung nhôm mảnh 21mm + kính 5mm",
            "GLASS_FRAME_80": "Cánh khung gỗ MDF giật 80mm + kính 5mm",
        }.get(door_style, "Cánh gỗ mở")
    rounded_label = {
        "OPEN_CURVED": f"Bo cong hở 5 đợt LED (R{int(round(rounded_r))})",
        "SOLID_FULL": f"Bo cong đặc nền→trần (R{int(round(rounded_r))})",
        "CUTOUT_MID": f"Bo cong hở giữa + đáy đặc {int(round(rounded_lh))} (R{int(round(rounded_r))})",
    }.get(rounded_style, "")
    today_str = datetime.now().strftime("%d/%m/%Y")

    svg_w, svg_h = 1680.0, 1120.0
    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}" style="background:#ffffff;font-family:Segoe UI,Arial,sans-serif;">',
        # Header Bar
        f'<rect x="16" y="12" width="{svg_w - 32:.0f}" height="58" rx="4" fill="#102a43"/>',
        f'<text x="{svg_w * 0.5:.0f}" y="37" text-anchor="middle" font-size="21" font-weight="800" fill="#ffffff">'
        f'TỜ CHỐT PHƯƠNG ÁN 2D TỦ ÁO — RỘNG {_fmt_mm(total_w)} × SÂU {_fmt_mm(outer_d)} × CAO {_fmt_mm(total_h)}</text>',
        f'<text x="{svg_w * 0.5:.0f}" y="58" text-anchor="middle" font-size="12.5" fill="#bae6fd">'
        f'{door_label} · Len {_fmt_mm(plinth_h)} · Phào trần {_fmt_mm(top_filler_h)} · LED {led_mode} · {status_txt}</text>',
        f'<text x="{svg_w - 32:.0f}" y="37" text-anchor="end" font-size="12" fill="#e2e8f0">{today_str} · mm</text>',
        f'<text x="32" y="37" font-size="11.5" font-weight="700" fill="#7dd3fc">{html.escape(spec.moc_cabinet_id)}</text>',
    ]

    # 4-panel grid (Top row: 2 wide elevations; Bottom row: Cross-section + Plan/LED/Notes)
    panels = [
        (16, 80, 816, 510, "1 · MẶT ĐỨNG ĐÓNG CÁNH (CHIA CÁNH · HỒI PHỦ · PHÀO TRẦN)"),
        (848, 80, 816, 510, "2 · MẶT ĐỨNG MỞ CÁNH — X-RAY NỘI THẤT & LED ABF_LED7"),
        (16, 606, 540, 498, "3 · MẶT CẮT NGANG A-A (KHỚP NỐI 60MM & LỌT LÒNG)"),
        (572, 606, 1092, 498, "4 · MẶT BẰNG · SƠ ĐỒ CẤP NGUỒN LED 12V & CHÚ THÍCH XƯỞNG"),
    ]
    for px, py, pw, ph, title in panels:
        lines.append(
            f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="4" fill="#fdfcfa" stroke="#cbd5e1" stroke-width="1.3"/>'
        )
        lines.append(
            f'<rect x="{px}" y="{py}" width="{pw}" height="28" rx="4" fill="#f1f5f9" stroke="#cbd5e1" stroke-width="1"/>'
        )
        lines.append(
            f'<text x="{px + 12}" y="{py + 19}" font-size="12" font-weight="800" fill="#0f172a">{title}</text>'
        )

    base_bounds = bounds.get("BASE", [])
    upper_bounds = bounds.get("UPPER", [])
    role_vi = {
        "HANGING_LONG": "Treo dài",
        "LONG_HANG": "Treo dài",
        "HANGING_DOUBLE": "Treo 2 tầng",
        "DOUBLE_HANG": "Treo 2 tầng",
        "FOLDING": "Đợt gấp",
        "SHELVES": "Đợt gấp",
        "TROUSER_RACK": "Giá quần âu",
        "END_CURVED_SHELF": "Kệ bo cong",
        "UPPER_STORAGE": "Tủ kho trên",
    }

    def _draw_wardrobe_elevation(ox: float, oy: float, bw: float, bh: float, xray: bool) -> None:
        pad_l, pad_r, pad_t, pad_b = 58.0, 74.0, 56.0, 54.0
        usable_w = bw - pad_l - pad_r
        usable_h = bh - pad_t - pad_b
        sc = min(usable_w / max(total_w, 600.0), usable_h / max(total_h, 1800.0))
        draw_w = total_w * sc
        draw_h = total_h * sc
        x0 = ox + pad_l + (usable_w - draw_w) * 0.5
        y_floor = oy + pad_t + draw_h

        def sx(mm: float) -> float:
            return x0 + mm * sc

        def sy(z_mm: float) -> float:
            return y_floor - z_mm * sc

        # Sàn + Trần
        lines.append(
            f'<line x1="{x0 - 20:.1f}" y1="{y_floor:.1f}" x2="{x0 + draw_w + 20:.1f}" y2="{y_floor:.1f}" stroke="#0f172a" stroke-width="2"/>'
        )
        lines.append(
            f'<line x1="{x0 - 20:.1f}" y1="{sy(total_h):.1f}" x2="{x0 + draw_w + 20:.1f}" y2="{sy(total_h):.1f}" stroke="#64748b" stroke-width="1.2" stroke-dasharray="6,3"/>'
        )

        # Phào trần 60mm (khi bật tủ kịch trần)
        if top_filler_h > 0:
            lines.append(
                f'<rect x="{sx(0):.1f}" y="{sy(total_h):.1f}" width="{draw_w:.1f}" height="{top_filler_h * sc:.1f}" fill="#e2e8f0" stroke="#334155" stroke-width="1"/>'
            )
        # Nẹp tường trái / phải
        if lwf > 0:
            lines.append(
                f'<rect x="{sx(0):.1f}" y="{sy(total_h):.1f}" width="{lwf * sc:.1f}" height="{draw_h:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>'
            )
        if rwf > 0:
            lines.append(
                f'<rect x="{sx(total_w - rwf):.1f}" y="{sy(total_h):.1f}" width="{rwf * sc:.1f}" height="{draw_h:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>'
            )
        # Len chân 80mm
        lines.append(
            f'<rect x="{sx(lwf):.1f}" y="{sy(plinth_h):.1f}" width="{max(10.0, (total_w - lwf - rwf) * sc):.1f}" height="{plinth_h * sc:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>'
        )

        # Vẽ tầng dưới & tầng trên
        lower_z0 = plinth_h
        lower_z1 = plinth_h + lower_h
        upper_z0 = lower_z1
        upper_z1 = total_h - top_filler_h

        for tier_list, tz0, tz1, is_up in (
            (base_bounds, lower_z0, lower_z1, False),
            (upper_bounds if is_full_height else [], upper_z0, upper_z1, True),
        ):
            for item in tier_list:
                mod: ModuleSpec = item["module"]
                mx0, mx1 = float(item["x0"]) + lwf, float(item["x1"]) + lwf
                mw = mx1 - mx0
                rx, ry = sx(mx0), sy(tz1)
                rw, rh = mw * sc, (tz1 - tz0) * sc
                role_u = str(mod.role or "").upper()
                is_curved = role_u in ("END_CURVED_SHELF", "ROUNDED_END_SHELF")
                is_open_shelf = role_u == "OPEN_SHELF"
                mod_dm = str(mod.door_material or "").strip().upper()
                is_glass = (not is_up) and (not is_curved) and (not is_open_shelf) and (
                    mod_dm in ("CANH_KINH", "GLASS")
                    or (mod_dm != "WOOD" and door_style in ("GLASS_ALUMINUM_20", "GLASS_FRAME_80"))
                )

                if xray:
                    fill_c = "#fefce8" if is_curved else "#ffffff"
                    lines.append(
                        f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="{fill_c}" stroke="#334155" stroke-width="1.2"/>'
                    )
                    bt = max(2.0, 17.0 * sc)
                    ix0, ix1 = rx + bt, rx + rw - bt
                    iw = max(2.0, ix1 - ix0)

                    if not is_up:
                        if is_curved:
                            lvls = int((mod.module_overrides or {}).get("levels", getattr(spec.overrides, "wardrobe_end_shelf_levels", 5)))
                            for i in range(1, lvls + 1):
                                sy_s = ry + rh * (i / (lvls + 1))
                                lines.append(
                                    f'<rect x="{ix0:.1f}" y="{sy_s:.1f}" width="{iw:.1f}" height="{bt:.1f}" fill="#d6bfa6" stroke="#475569" stroke-width="0.8"/>'
                                )
                                if led_mode in ("HORIZONTAL", "BOTH"):
                                    lines.append(
                                        f'<line x1="{ix0 + 3:.1f}" y1="{sy_s + bt + 2:.1f}" x2="{ix1 - 3:.1f}" y2="{sy_s + bt + 2:.1f}" stroke="#f59e0b" stroke-width="2"/>'
                                    )
                        else:
                            # Ngăn kéo âm + thanh đệm bản lề 17x60mm
                            inner_drw = int(mod.inner_drawers or 0)
                            drw_top_y = ry + rh
                            if inner_drw > 0:
                                drw_zone_h = min(inner_drw * 190.0 + 40.0, (tz1 - tz0) * 0.45) * sc
                                drw_top_y = ry + rh - drw_zone_h
                                sp_w = max(3.0, 17.0 * sc)
                                # Cặp thanh đệm bản lề trái/phải
                                lines.append(
                                    f'<rect x="{ix0:.1f}" y="{drw_top_y:.1f}" width="{sp_w:.1f}" height="{drw_zone_h:.1f}" fill="#fde68a" stroke="#b45309" stroke-width="0.8"/>'
                                )
                                lines.append(
                                    f'<rect x="{ix1 - sp_w:.1f}" y="{drw_top_y:.1f}" width="{sp_w:.1f}" height="{drw_zone_h:.1f}" fill="#fde68a" stroke="#b45309" stroke-width="0.8"/>'
                                )
                                slot_h = drw_zone_h / inner_drw
                                for di in range(inner_drw):
                                    dy = drw_top_y + di * slot_h + 2.0
                                    lines.append(
                                        f'<rect x="{ix0 + sp_w + 2:.1f}" y="{dy:.1f}" width="{max(4.0, iw - 2 * sp_w - 4):.1f}" height="{max(4.0, slot_h - 4):.1f}" fill="#f8fafc" stroke="#475569" stroke-width="0.9"/>'
                                    )
                                # Đợt chắn trên ngăn kéo
                                lines.append(
                                    f'<rect x="{ix0:.1f}" y="{drw_top_y - bt:.1f}" width="{iw:.1f}" height="{bt:.1f}" fill="#d6bfa6" stroke="#475569" stroke-width="0.8"/>'
                                )

                            avail_h = max(20.0, drw_top_y - ry)
                            if role_u in ("FOLDING", "SHELVES", "WARDROBE_SHELF"):
                                for i in range(1, 5):
                                    sy_s = ry + avail_h * (i / 5.0)
                                    lines.append(
                                        f'<rect x="{ix0:.1f}" y="{sy_s:.1f}" width="{iw:.1f}" height="{bt:.1f}" fill="#d6bfa6" stroke="#475569" stroke-width="0.8"/>'
                                    )
                            elif role_u == "TROUSER_RACK":
                                sy_tr = drw_top_y - min(avail_h * 0.48, 720.0 * sc)
                                lines.append(
                                    f'<rect x="{ix0:.1f}" y="{sy_tr:.1f}" width="{iw:.1f}" height="{bt:.1f}" fill="#d6bfa6" stroke="#475569" stroke-width="0.8"/>'
                                )
                                # Giá quần âu
                                lines.append(
                                    f'<rect x="{ix0 + 4:.1f}" y="{sy_tr + bt + 4:.1f}" width="{max(4.0, iw - 8):.1f}" height="10" fill="#e0f2fe" stroke="#0284c7" stroke-width="1"/>'
                                )
                                # Suốt trên
                                lines.append(
                                    f'<line x1="{ix0 + 3:.1f}" y1="{ry + 14:.1f}" x2="{ix1 - 3:.1f}" y2="{ry + 14:.1f}" stroke="#0284c7" stroke-width="2.2"/>'
                                )
                            elif role_u in ("HANGING_DOUBLE", "DOUBLE_HANG", "SHORT_HANG"):
                                sy_mid = ry + avail_h * 0.5
                                lines.append(
                                    f'<rect x="{ix0:.1f}" y="{sy_mid:.1f}" width="{iw:.1f}" height="{bt:.1f}" fill="#d6bfa6" stroke="#475569" stroke-width="0.8"/>'
                                )
                                lines.append(
                                    f'<line x1="{ix0 + 3:.1f}" y1="{ry + 14:.1f}" x2="{ix1 - 3:.1f}" y2="{ry + 14:.1f}" stroke="#0284c7" stroke-width="2.2"/>'
                                )
                                lines.append(
                                    f'<line x1="{ix0 + 3:.1f}" y1="{sy_mid + bt + 12:.1f}" x2="{ix1 - 3:.1f}" y2="{sy_mid + bt + 12:.1f}" stroke="#0284c7" stroke-width="2.2"/>'
                                )
                            else:
                                sy_top = ry + 360.0 * sc
                                if sy_top < drw_top_y - 40.0:
                                    lines.append(
                                        f'<rect x="{ix0:.1f}" y="{sy_top:.1f}" width="{iw:.1f}" height="{bt:.1f}" fill="#d6bfa6" stroke="#475569" stroke-width="0.8"/>'
                                    )
                                    lines.append(
                                        f'<line x1="{ix0 + 3:.1f}" y1="{sy_top + bt + 12:.1f}" x2="{ix1 - 3:.1f}" y2="{sy_top + bt + 12:.1f}" stroke="#0284c7" stroke-width="2.2"/>'
                                    )
                                else:
                                    lines.append(
                                        f'<line x1="{ix0 + 3:.1f}" y1="{ry + 14:.1f}" x2="{ix1 - 3:.1f}" y2="{ry + 14:.1f}" stroke="#0284c7" stroke-width="2.2"/>'
                                    )

                            # LED ABF_LED7
                            if led_mode in ("HORIZONTAL", "BOTH"):
                                lines.append(
                                    f'<line x1="{ix0 + 4:.1f}" y1="{ry + 4:.1f}" x2="{ix1 - 4:.1f}" y2="{ry + 4:.1f}" stroke="#f59e0b" stroke-width="2.5"/>'
                                )
                            if led_mode in ("VERTICAL", "BOTH"):
                                lines.append(
                                    f'<line x1="{ix0 + 3:.1f}" y1="{ry + 8:.1f}" x2="{ix0 + 3:.1f}" y2="{ry + rh - 8:.1f}" stroke="#f59e0b" stroke-width="2.5"/>'
                                )

                    # Nhãn công năng + lọt lòng
                    lbl = role_vi.get(role_u, role_u)
                    lines.append(
                        f'<rect x="{rx + rw * 0.5 - 32:.1f}" y="{ry + rh * 0.5 - 9:.1f}" width="64" height="17" rx="3" fill="#ffffff" fill-opacity="0.88"/>'
                    )
                    lines.append(
                        f'<text x="{rx + rw * 0.5:.1f}" y="{ry + rh * 0.5 + 3:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f172a">{html.escape(lbl)}</text>'
                    )
                else:
                    # Mặt đứng đóng cánh
                    if is_curved or is_open_shelf:
                        mod_rs = str((mod.module_overrides or {}).get("rounded_style") or rounded_style).upper() if is_curved else "OPEN_CURVED"
                        if is_curved and mod_rs == "SOLID_FULL":
                            lines.append(
                                f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="#e2c9a9" stroke="#334155" stroke-width="1.2"/>'
                            )
                            lines.append(
                                f'<text x="{rx + rw * 0.5:.1f}" y="{ry + rh * 0.5:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#7c2d12">Bo đặc R{int(round(rounded_r))}</text>'
                            )
                        elif is_curved and mod_rs == "CUTOUT_MID":
                            if is_up:
                                lines.append(
                                    f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="#e2c9a9" stroke="#334155" stroke-width="1.2"/>'
                                )
                            else:
                                bot_px = min(rh * 0.55, rounded_lh * sc)
                                mid_h_px = max(20.0, rh - bot_px)
                                # Khối đáy đặc
                                lines.append(
                                    f'<rect x="{rx:.1f}" y="{ry + mid_h_px:.1f}" width="{rw:.1f}" height="{bot_px:.1f}" fill="#e2c9a9" stroke="#334155" stroke-width="1.2"/>'
                                )
                                # Khoảng giữa hở bo cong + đợt
                                lines.append(
                                    f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{mid_h_px:.1f}" fill="#fef3c7" stroke="#334155" stroke-width="1.1"/>'
                                )
                                for i in range(1, 4):
                                    sy_s = ry + mid_h_px * (i / 4.0)
                                    lines.append(
                                        f'<line x1="{rx + 2:.1f}" y1="{sy_s:.1f}" x2="{rx + rw - 2:.1f}" y2="{sy_s:.1f}" stroke="#92400e" stroke-width="1.4"/>'
                                    )
                        else:
                            lines.append(
                                f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="#fef3c7" stroke="#334155" stroke-width="1.2"/>'
                            )
                            if not is_up:
                                lvls = int((mod.module_overrides or {}).get("levels", getattr(spec.overrides, "wardrobe_end_shelf_levels", 5)))
                                for i in range(1, lvls + 1):
                                    sy_s = ry + rh * (i / (lvls + 1))
                                    lines.append(
                                        f'<line x1="{rx + 2:.1f}" y1="{sy_s:.1f}" x2="{rx + rw - 2:.1f}" y2="{sy_s:.1f}" stroke="#92400e" stroke-width="1.5"/>'
                                    )
                    elif is_sliding and not is_up:
                        dfill = "#cffafe" if is_glass else "#efe0cc"
                        lines.append(
                            f'<rect x="{rx + 1:.1f}" y="{ry + 1:.1f}" width="{rw - 2:.1f}" height="{rh - 2:.1f}" fill="{dfill}" stroke="#1e293b" stroke-width="1.2"/>'
                        )
                        lines.append(
                            f'<text x="{rx + rw * 0.5:.1f}" y="{ry + rh * 0.5 + 5:.1f}" text-anchor="middle" font-size="14" font-weight="800" fill="#1d4ed8">↔</text>'
                        )
                    else:
                        outer_drw = int(mod.drawer_count or 0) if not is_up else 0
                        door_rh = rh
                        if outer_drw > 0:
                            od_zone_px = min(outer_drw * 195.0 + 30.0, (tz1 - tz0) * 0.45) * sc
                            door_rh = max(20.0, rh - od_zone_px)
                            od_slot = od_zone_px / outer_drw
                            for di_o in range(outer_drw):
                                ody = ry + door_rh + di_o * od_slot
                                lines.append(
                                    f'<rect x="{rx + 1:.1f}" y="{ody + 1:.1f}" width="{rw - 2:.1f}" height="{max(6.0, od_slot - 2):.1f}" fill="#ead8be" stroke="#334155" stroke-width="1.1"/>'
                                )
                                lines.append(
                                    f'<line x1="{rx + rw * 0.35:.1f}" y1="{ody + od_slot * 0.4:.1f}" x2="{rx + rw * 0.65:.1f}" y2="{ody + od_slot * 0.4:.1f}" stroke="#475569" stroke-width="2" stroke-linecap="round"/>'
                                )
                        dc = int(mod.door_count or (2 if mw >= 600 else 1))
                        dw_px = rw / max(1, dc)
                        for di in range(dc):
                            dx = rx + di * dw_px
                            if is_glass:
                                fw_px = max(3.5, (80.0 if door_style == "GLASS_FRAME_80" else 21.0) * sc)
                                ffill = "#e7d7c1" if door_style == "GLASS_FRAME_80" else "#334155"
                                lines.append(
                                    f'<rect x="{dx + 1:.1f}" y="{ry + 1:.1f}" width="{dw_px - 2:.1f}" height="{door_rh - 2:.1f}" fill="{ffill}" stroke="#1e293b" stroke-width="1"/>'
                                )
                                lines.append(
                                    f'<rect x="{dx + fw_px:.1f}" y="{ry + fw_px:.1f}" width="{max(4.0, dw_px - 2 * fw_px):.1f}" height="{max(8.0, door_rh - 2 * fw_px):.1f}" fill="#cffafe" fill-opacity="0.72" stroke="#0284c7" stroke-width="0.9"/>'
                                )
                            else:
                                dfill = "#f3e8d8" if not is_up else "#ede2d2"
                                lines.append(
                                    f'<rect x="{dx + 1:.1f}" y="{ry + 1:.1f}" width="{dw_px - 2:.1f}" height="{door_rh - 2:.1f}" fill="{dfill}" stroke="#334155" stroke-width="1.1"/>'
                                )
                                if ((not is_up) and handle_mode == "HANDLE") or (is_up and upper_door_style == "HANDLE"):
                                    hx = (dx + dw_px - 7.0) if (di == 0) else (dx + 5.0)
                                    lines.append(
                                        f'<line x1="{hx:.1f}" y1="{ry + door_rh * 0.45:.1f}" x2="{hx:.1f}" y2="{ry + door_rh * 0.56:.1f}" stroke="#475569" stroke-width="2.2" stroke-linecap="round"/>'
                                    )
                            # Ký hiệu nét đứt mở cánh
                            is_left_hinge = (dc == 1 or di == 0)
                            hx_s = dx + 2.0 if is_left_hinge else dx + dw_px - 2.0
                            ox_s = dx + dw_px - 2.0 if is_left_hinge else dx + 2.0
                            lines.append(
                                f'<polyline points="{hx_s:.1f},{ry + 2:.1f} {ox_s:.1f},{ry + door_rh * 0.5:.1f} {hx_s:.1f},{ry + door_rh - 2:.1f}" '
                                f'fill="none" stroke="#94a3b8" stroke-width="0.8" stroke-dasharray="4,3"/>'
                            )
                        # Khe móc vát 45° tầng trên
                        if is_up and upper_door_style != "HANDLE":
                            lines.append(
                                f'<line x1="{rx + 2:.1f}" y1="{ry + rh - 3:.1f}" x2="{rx + rw - 2:.1f}" y2="{ry + rh - 3:.1f}" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="3,2"/>'
                            )

                # Dim bề rộng từng khoang phía dưới sàn
                if not is_up:
                    dy_dim = y_floor + 20.0
                    lines.append(
                        f'<line x1="{rx:.1f}" y1="{dy_dim:.1f}" x2="{rx + rw:.1f}" y2="{dy_dim:.1f}" stroke="#334155" stroke-width="0.9"/>'
                    )
                    lines.append(
                        f'<line x1="{rx:.1f}" y1="{dy_dim - 4:.1f}" x2="{rx:.1f}" y2="{dy_dim + 4:.1f}" stroke="#334155" stroke-width="0.9"/>'
                    )
                    lines.append(
                        f'<line x1="{rx + rw:.1f}" y1="{dy_dim - 4:.1f}" x2="{rx + rw:.1f}" y2="{dy_dim + 4:.1f}" stroke="#334155" stroke-width="0.9"/>'
                    )
                    lines.append(
                        f'<text x="{rx + rw * 0.5:.1f}" y="{dy_dim + 13:.1f}" text-anchor="middle" font-size="10" font-weight="700" fill="#0f172a">{int(round(mw))}</text>'
                    )

        # Dim tổng rộng trên đỉnh
        ty_dim = sy(total_h) - 14.0
        lines.append(
            f'<line x1="{x0:.1f}" y1="{ty_dim:.1f}" x2="{x0 + draw_w:.1f}" y2="{ty_dim:.1f}" stroke="#0f172a" stroke-width="1.1"/>'
        )
        lines.append(
            f'<text x="{x0 + draw_w * 0.5:.1f}" y="{ty_dim - 4:.1f}" text-anchor="middle" font-size="11" font-weight="800" fill="#0f172a">TỔNG RỘNG: {_fmt_mm(total_w)}</text>'
        )

        # Chuỗi Dim cao độ bên phải
        dx_r = x0 + draw_w + 18.0
        for z_a, z_b, lbl_h in [
            (0.0, plinth_h, f"{int(plinth_h)}"),
            (plinth_h, lower_z1, f"{int(lower_h)}"),
            (lower_z1, upper_z1, f"{int(upper_h)}" if upper_h > 0 else ""),
            (upper_z1, total_h, f"{int(top_filler_h)}"),
        ]:
            if z_b - z_a <= 1.0 or not lbl_h:
                continue
            ya, yb = sy(z_a), sy(z_b)
            lines.append(f'<line x1="{dx_r:.1f}" y1="{ya:.1f}" x2="{dx_r:.1f}" y2="{yb:.1f}" stroke="#475569" stroke-width="0.9"/>')
            lines.append(f'<text x="{dx_r + 6:.1f}" y="{(ya + yb) * 0.5 + 3.5:.1f}" font-size="9.5" font-weight="700" fill="#334155">{lbl_h}</text>')

    _draw_wardrobe_elevation(16, 80, 816, 510, xray=False)
    _draw_wardrobe_elevation(848, 80, 816, 510, xray=True)

    # Panel 3: Mặt cắt ngang A-A
    sc_s = min(380.0 / max(total_h, 1800.0), 320.0 / max(outer_d + 150.0, 750.0))
    sec_x0 = 110.0
    sec_y_fl = 606.0 + 498.0 - 44.0

    def s_y(z: float) -> float:
        return sec_y_fl - z * sc_s

    wall_x = sec_x0
    cd_px = carcass_d * sc_s
    od_px = outer_d * sc_s
    bt_px = max(2.5, 17.0 * sc_s)
    # Tường & sàn
    lines.append(f'<line x1="{wall_x:.1f}" y1="{s_y(total_h) - 10:.1f}" x2="{wall_x:.1f}" y2="{sec_y_fl:.1f}" stroke="#0f172a" stroke-width="2.5"/>')
    lines.append(f'<line x1="{wall_x - 16:.1f}" y1="{sec_y_fl:.1f}" x2="{wall_x + od_px + 60:.1f}" y2="{sec_y_fl:.1f}" stroke="#0f172a" stroke-width="2"/>')
    # Thùng dưới + cánh + len chân + hậu 8mm
    lines.append(f'<rect x="{wall_x:.1f}" y="{s_y(plinth_h + lower_h):.1f}" width="{cd_px:.1f}" height="{lower_h * sc_s:.1f}" fill="#f8fafc" stroke="#334155" stroke-width="1.2"/>')
    lines.append(f'<rect x="{wall_x:.1f}" y="{s_y(plinth_h):.1f}" width="{cd_px:.1f}" height="{plinth_h * sc_s:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>')
    lines.append(f'<rect x="{wall_x + cd_px + 1:.1f}" y="{s_y(plinth_h + lower_h):.1f}" width="{bt_px:.1f}" height="{lower_h * sc_s:.1f}" fill="#e7d7c1" stroke="#334155" stroke-width="1"/>')
    # Ngăn kéo âm (400mm) + suốt treo
    drw_d_px = 400.0 * sc_s
    lines.append(f'<rect x="{wall_x + 12:.1f}" y="{s_y(plinth_h + 520.0):.1f}" width="{drw_d_px:.1f}" height="{480.0 * sc_s:.1f}" fill="#fefce8" stroke="#b45309" stroke-width="1" stroke-dasharray="4,2"/>')
    lines.append(f'<circle cx="{wall_x + cd_px * 0.52:.1f}" cy="{s_y(plinth_h + lower_h - 420.0):.1f}" r="4.5" fill="#0284c7"/>')
    # Tầng trên + khớp nối 60mm + cánh vát 45° khe 25mm + phào trần 60mm
    if upper_h > 0:
        uz0 = plinth_h + lower_h
        uz1 = total_h - top_filler_h
        lines.append(f'<rect x="{wall_x:.1f}" y="{s_y(uz1):.1f}" width="{cd_px:.1f}" height="{upper_h * sc_s:.1f}" fill="#f1f5f9" stroke="#334155" stroke-width="1.2"/>')
        lines.append(f'<rect x="{wall_x + cd_px - bt_px:.1f}" y="{s_y(uz0 + 60.0):.1f}" width="{bt_px:.1f}" height="{60.0 * sc_s:.1f}" fill="#fde68a" stroke="#b45309" stroke-width="0.9"/>')
        lines.append(f'<rect x="{wall_x + cd_px + 1:.1f}" y="{s_y(uz1):.1f}" width="{bt_px:.1f}" height="{(upper_h - 25.0) * sc_s:.1f}" fill="#ede2d2" stroke="#334155" stroke-width="1"/>')
    lines.append(f'<rect x="{wall_x:.1f}" y="{s_y(total_h):.1f}" width="{od_px:.1f}" height="{top_filler_h * sc_s:.1f}" fill="#e2e8f0" stroke="#334155" stroke-width="1"/>')
    # Ghi chú mặt cắt
    note_x = wall_x + od_px + 24.0
    for z_lbl, txt_lbl in [
        (total_h - 30.0, f"Phào trần {int(top_filler_h)}mm phẳng cánh"),
        (plinth_h + lower_h + 40.0, "Khớp nối 60mm · khe móc 25mm vát 45°"),
        (plinth_h + lower_h * 0.55, f"Thùng {int(carcass_d)}mm (phủ bì {int(outer_d)}mm)"),
        (plinth_h + 260.0, "Ngăn kéo âm 400mm + đệm bản lề 60mm"),
        (40.0, f"Len chân {int(plinth_h)}mm"),
    ]:
        lines.append(f'<text x="{note_x:.1f}" y="{s_y(z_lbl):.1f}" font-size="10.5" font-weight="600" fill="#1e293b">← {txt_lbl}</text>')

    # Panel 4: Mặt bằng + Sơ đồ cấp nguồn LED 12V + Chú thích xưởng
    plan_x0 = 610.0
    plan_y0 = 670.0
    sc_p = min(560.0 / max(total_w, 600.0), 170.0 / max(outer_d + 100.0, 700.0))
    pw_px = total_w * sc_p
    pd_px = outer_d * sc_p
    lines.append(f'<line x1="{plan_x0 - 14:.1f}" y1="{plan_y0:.1f}" x2="{plan_x0 + pw_px + 14:.1f}" y2="{plan_y0:.1f}" stroke="#0f172a" stroke-width="2.5"/>')
    if lwf > 0:
        lines.append(f'<rect x="{plan_x0:.1f}" y="{plan_y0 + pd_px - 17.0 * sc_p:.1f}" width="{lwf * sc_p:.1f}" height="{max(3.0, 17.0 * sc_p):.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>')
    if rwf > 0:
        lines.append(f'<rect x="{plan_x0 + (total_w - rwf) * sc_p:.1f}" y="{plan_y0 + pd_px - 17.0 * sc_p:.1f}" width="{rwf * sc_p:.1f}" height="{max(3.0, 17.0 * sc_p):.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1"/>')

    from agents.engine.wardrobe import _make_rounded_rect_2d
    for idx_b, item in enumerate(base_bounds):
        mod = item["module"]
        mx0, mx1 = float(item["x0"]) + lwf, float(item["x1"]) + lwf
        mw = mx1 - mx0
        rx = plan_x0 + mx0 * sc_p
        rw = mw * sc_p
        role_u = str(mod.role or "").upper()
        if role_u in ("END_CURVED_SHELF", "ROUNDED_END_SHELF"):
            round_right = idx_b == len(base_bounds) - 1
            poly_pts = _make_rounded_rect_2d(mw, outer_d, rounded_r, round_right=round_right, segments=20)
            pts_svg = " ".join(f"{plan_x0 + (mx0 + px) * sc_p:.1f},{plan_y0 + py * sc_p:.1f}" for px, py in poly_pts)
            lines.append(f'<polygon points="{pts_svg}" fill="#fef3c7" stroke="#b45309" stroke-width="1.3"/>')
            lines.append(f'<text x="{rx + rw * 0.5:.1f}" y="{plan_y0 + pd_px * 0.5 + 3:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#92400e">R{int(round(rounded_r))}</text>')
        else:
            lines.append(f'<rect x="{rx:.1f}" y="{plan_y0:.1f}" width="{rw:.1f}" height="{pd_px:.1f}" fill="#f8fafc" stroke="#64748b" stroke-width="0.9"/>')
            if is_sliding:
                ty = plan_y0 + (carcass_d + (14.0 if idx_b % 2 == 0 else 46.0)) * sc_p
                lines.append(f'<rect x="{rx:.1f}" y="{ty:.1f}" width="{rw:.1f}" height="{max(3.0, 17.0 * sc_p):.1f}" fill="#93c5fd" stroke="#1d4ed8" stroke-width="1"/>')
            lines.append(f'<text x="{rx + rw * 0.5:.1f}" y="{plan_y0 + pd_px * 0.5 + 3:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f172a">{int(round(mw))}</text>')

    # Sơ đồ cấp nguồn LED 12V ngay trên Mặt bằng (theo chốt /grill-me)
    for mp in mep_points:
        mx_px = plan_x0 + float(mp.get("x", total_w * 0.5)) * sc_p
        lines.append(f'<circle cx="{mx_px:.1f}" cy="{plan_y0 + 10:.1f}" r="8" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>')
        lines.append(f'<text x="{mx_px:.1f}" y="{plan_y0 + 13.5:.1f}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#ffffff">⚡</text>')
        lines.append(
            f'<text x="{mx_px:.1f}" y="{plan_y0 - 8:.1f}" text-anchor="middle" font-size="10.5" font-weight="800" fill="#dc2626">'
            f'NGUỒN LED 12V (Z={int(round(float(mp.get("elevation_z", total_h - 30))))}mm — Nóc tủ)</text>'
        )

    # Khối Chú thích kỹ thuật & Chờ chốt bên phải/dưới Panel 4
    box_nx, box_ny = 610.0, plan_y0 + pd_px + 34.0
    lines.append(f'<rect x="{box_nx:.1f}" y="{box_ny:.1f}" width="1020" height="190" rx="5" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.1"/>')
    notes = [
        ("QUY CÁCH XƯỞNG MỘC v6 (02_tu_ao.md):", "#0f172a", True),
        (f"• Ván chính: MDF chống ẩm 17mm · Hậu 8mm soi rãnh ABF_Soi8.5 · Nẹp cạnh 1mm.", "#334155", False),
        (f"• Hệ cánh: {door_label} · {rounded_label or 'Hồi phủ kịch trần'}.", "#334155", False),
        (f"• Kết cấu: Hồi phủ kịch trần Z=0; tủ >2400mm tách khối hồi kép 2×17mm; ngăn kéo âm có đệm bản lề 17×60mm" + (f"; nẹp tường T/P={int(lwf)}/{int(rwf)}mm." if (lwf + rwf) > 0 else "."), "#334155", False),
        ("• Chống cong: Cánh gỗ cao >2000mm bắt buộc gắn thanh nhôm chống cong (ANTI_WARP_2000).", "#b45309", True),
        (f"• Điện LED ({led_mode}): Dây chờ 2×1.5mm² trên nóc tủ (Z≈{int(total_h - 30)}mm) giấu Driver 12V; ổ cắm tab đầu giường Z=450–650mm nếu có.", "#dc2626", False),
        (f"• Trạng thái hồ sơ: {status_txt} — Chỉ chốt cắt CNC sau khi khách hàng ký duyệt kích thước & công năng.", "#0284c7", True),
    ]
    for idx_n, (txt, col, bold) in enumerate(notes):
        fw = "800" if bold else "500"
        lines.append(f'<text x="{box_nx + 14:.1f}" y="{box_ny + 24 + idx_n * 24:.1f}" font-size="11.5" font-weight="{fw}" fill="{col}">{html.escape(txt)}</text>')

    lines.append("</svg>")
    return "\n".join(lines)


def _render_mep_svg(
    spec: CabinetSpec,
    bounds: Dict[str, List[Dict[str, Any]]],
    mep_points: List[Dict[str, Any]],
) -> str:
    """Vẽ Tờ Bản Vẽ Bổ Kỹ Thuật 4-trong-1 khổ A3 ngang (Mặt đứng + Cắt A-A + Cắt B-B + Mặt bằng + Chú thích)."""
    if spec.cabinet_type == "wardrobe":
        return _render_wardrobe_a3_svg(spec, bounds, mep_points)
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

        # Phào trần 50mm phẳng mặt cánh — kéo liền phủ kín cả nóc Tủ lạnh & Tủ đồ khô
        filler_start_mm = min(u_start, b_start) if (is_l_shape and seg_idx > 0) else 0.0
        filler_x = ox + filler_start_mm * scale_x
        filler_w = max(0.0, (seg_len - filler_start_mm) * scale_x)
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
        elev_ox, elev_sx = _draw_elev_segment(0, elev_y0 + 22.0, 268.0, draw_mep=False)
        _draw_elev_segment(1, elev_y0 + 298.0, 268.0, draw_mep=False)
    else:
        elev_ox, elev_sx = _draw_elev_segment(0, elev_y0 + 22.0, 540.0, draw_mep=False)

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


def _render_mep_cad_page_svg(
    spec: CabinetSpec,
    bounds: Dict[str, List[Dict[str, Any]]],
    mep_points: List[Dict[str, Any]],
    seg_idx: int = 0,
    page_num: int = 1,
    total_pages: int = 1,
) -> str:
    """Vẽ ĐÚNG 1 NHÁNH tủ phóng to tối đa trọn 1 tờ A3 ngang (1680 × 1120) chuẩn CAD MEP.

    - Tỉ lệ 1.5:1 vừa khít khổ giấy A3 ngang, 0 bao giờ bị cắt đôi giữa 2 trang khi in PDF.
    - Đường dim cao độ 580 được đặt lệch thoáng sang trái ổ cắm để không chạm cụm nước N/L/T hay nhãn ổ cắm.
    """
    elev = _compute_mep_elevations(spec)
    counter_h = elev["counter_h"]
    upper_z0 = elev["upper_z0"]
    upper_z1 = elev["upper_z1"]
    total_h = elev["total_h"]
    z_lower = elev["z_lower"]
    z_splash = elev["z_splash"]
    z_hood_wire = elev["z_hood_wire"]
    plinth_h = 100.0 if spec.cabinet_type == "kitchen" else 80.0
    stone_t = 20.0
    top_filler_h = 50.0
    soffit_h = 180.0  # Hộp kỹ thuật trần gọn gàng để tối đa hóa scale bản vẽ

    segs = spec.placement.segments
    is_l_shape = spec.placement.shape == "L_SHAPE" and len(segs) >= 2
    base_d0 = float(segs[0].base_depth or 600.0) if segs else 600.0
    upper_d0 = float(segs[0].upper_depth or 350.0) if segs else 350.0
    cf_base = float(spec.overrides.corner_filler_base if spec.overrides.corner_filler_base is not None else 25.0)
    seg2_corner_w = round(base_d0 + cf_base, 1) if is_l_shape else 0.0
    has_dw_global = any(b["role"] == "DISHWASHER" for b in bounds["BASE"])

    all_seg_ids: List[str] = []
    for b in bounds["BASE"] + bounds["UPPER"]:
        sid = b["segment_id"]
        if sid not in all_seg_ids:
            all_seg_ids.append(sid)
    if not all_seg_ids:
        all_seg_ids = ["SEG_1"]
    seg_idx = max(0, min(seg_idx, len(all_seg_ids) - 1))
    seg_id = all_seg_ids[seg_idx]

    seg_base = [b for b in bounds["BASE"] if b["segment_id"] == seg_id]
    seg_upper = [u for u in bounds["UPPER"] if u["segment_id"] == seg_id]
    seg_mep = [m for m in mep_points if m.get("segment_id", "SEG_1") == seg_id]
    has_hood_pipe = any(m.get("code") == "ONG_HUT_MUI_D150" for m in seg_mep)

    is_seg2_l = is_l_shape and seg_idx > 0
    wall_off_base = seg2_corner_w if is_seg2_l else 0.0
    wall_off_upper = upper_d0 if is_seg2_l else 0.0

    seg_base_span = seg_base[-1]["seg_x1"] if seg_base else 0.0
    seg_upper_span = seg_upper[-1]["seg_x1"] if seg_upper else 0.0
    seg_spec_len = float(segs[seg_idx].length) if seg_idx < len(segs) else 0.0
    seg_wall_len = max(
        seg_spec_len,
        wall_off_base + seg_base_span,
        wall_off_upper + seg_upper_span,
        1200.0,
    )

    left_tall_w = 0.0
    for b in seg_base:
        if b["role"] in {"FRIDGE", "TALL_PANTRY", "OVEN_TOWER"}:
            left_tall_w += b["width"]
        else:
            break
    upper_tall_off = (
        left_tall_w
        if (seg_upper and (seg_base_span - seg_upper_span) >= (left_tall_w - 50.0) and left_tall_w > 0.0)
        else 0.0
    )

    # Khổ chuẩn 1 tờ A3 ngang (1680 × 1120)
    svg_w = 1680.0
    svg_h = 1120.0
    today_str = datetime.now().strftime("%d/%m/%Y")
    page_tag = f"TỜ {page_num}/{total_pages}" if total_pages > 1 else "TỜ 1/1"

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}" style="background:#ffffff;font-family:Segoe UI,Arial,sans-serif;">',
        "<defs>",
        '  <pattern id="mepCornerHatch" width="8" height="8" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">',
        '    <line x1="0" y1="0" x2="0" y2="8" stroke="#94a3b8" stroke-width="1.4"/>',
        "  </pattern>",
        "</defs>",
        f'<rect x="14" y="10" width="{svg_w - 28:.0f}" height="56" rx="5" fill="#0f172a"/>',
        f'<text x="{svg_w * 0.5:.0f}" y="34" text-anchor="middle" font-size="21" font-weight="800" fill="#ffffff">'
        f'BẢN VẼ BỔ ĐIỆN – NƯỚC (MEP) — {html.escape(spec.moc_cabinet_id)} (NHÁNH {seg_idx + 1})</text>',
        f'<text x="{svg_w * 0.5:.0f}" y="54" text-anchor="middle" font-size="13" fill="#bae6fd">'
        f'Đơn vị: mm · Cao độ Z từ sàn hoàn thiện (FLOOR=0) · Điện gầm Z={z_lower:.0f} · Kính ốp Z={z_splash:.0f} · Dây hút mùi Z={z_hood_wire:.0f} · Ống D150 xuyên trần</text>',
        f'<text x="{svg_w - 26:.0f}" y="34" text-anchor="end" font-size="13" font-weight="700" fill="#7dd3fc">{page_tag} · {today_str}</text>',
    ]

    def _cad_dim_h(x1: float, x2: float, y: float, label: str, color: str = "#111827", tick: float = 6.0) -> str:
        if abs(x2 - x1) < 2.0:
            return ""
        mid = 0.5 * (x1 + x2)
        bw = max(46.0, len(label) * 8.4 + 14.0)
        return (
            f'<g stroke="{color}" stroke-width="1.1">'
            f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}"/>'
            f'<line x1="{x1 - tick * 0.6:.1f}" y1="{y + tick * 0.6:.1f}" x2="{x1 + tick * 0.6:.1f}" y2="{y - tick * 0.6:.1f}"/>'
            f'<line x1="{x2 - tick * 0.6:.1f}" y1="{y + tick * 0.6:.1f}" x2="{x2 + tick * 0.6:.1f}" y2="{y - tick * 0.6:.1f}"/>'
            f'</g>'
            f'<rect x="{mid - bw * 0.5:.1f}" y="{y - 16.5:.1f}" width="{bw:.1f}" height="15.5" rx="2" fill="#ffffff" fill-opacity="0.96"/>'
            f'<text x="{mid:.1f}" y="{y - 4:.1f}" text-anchor="middle" font-size="13.5" font-weight="800" fill="{color}">{label}</text>'
        )

    def _cad_dim_v(x: float, y_top: float, y_bot: float, label: str, color: str = "#111827", tick: float = 6.0) -> str:
        mid = 0.5 * (y_top + y_bot)
        return (
            f'<g stroke="{color}" stroke-width="1.1">'
            f'<line x1="{x:.1f}" y1="{y_top:.1f}" x2="{x:.1f}" y2="{y_bot:.1f}"/>'
            f'<line x1="{x - tick * 0.6:.1f}" y1="{y_top + tick * 0.6:.1f}" x2="{x + tick * 0.6:.1f}" y2="{y_top - tick * 0.6:.1f}"/>'
            f'<line x1="{x - tick * 0.6:.1f}" y1="{y_bot + tick * 0.6:.1f}" x2="{x + tick * 0.6:.1f}" y2="{y_bot - tick * 0.6:.1f}"/>'
            f'</g>'
            f'<rect x="{x - 19:.1f}" y="{mid - 21:.1f}" width="17" height="42" rx="2" fill="#ffffff" fill-opacity="0.95"/>'
            f'<text x="{x - 6:.1f}" y="{mid:.1f}" text-anchor="middle" font-size="13.5" font-weight="800" fill="{color}" '
            f'transform="rotate(-90 {x - 6:.1f} {mid:.1f})">{label}</text>'
        )

    def _draw_door_dash(x0p: float, y0p: float, wp: float, hp: float, doors: int = 1, is_flap: bool = False) -> str:
        if wp < 16 or hp < 14:
            return ""
        out = ""
        if is_flap:
            out += f'<polyline points="{x0p:.1f},{y0p + hp:.1f} {x0p + wp * 0.5:.1f},{y0p:.1f} {x0p + wp:.1f},{y0p + hp:.1f}" fill="none" stroke="#94a3b8" stroke-width="0.85" stroke-dasharray="4,3"/>'
            return out
        n = max(1, int(doors))
        dw = wp / n
        for i in range(n):
            cx0 = x0p + i * dw
            if i > 0:
                out += f'<line x1="{cx0:.1f}" y1="{y0p:.1f}" x2="{cx0:.1f}" y2="{y0p + hp:.1f}" stroke="#64748b" stroke-width="0.95"/>'
            if n == 2 and i == 1:
                out += f'<polyline points="{cx0:.1f},{y0p:.1f} {cx0 + dw:.1f},{y0p + hp * 0.5:.1f} {cx0:.1f},{y0p + hp:.1f}" fill="none" stroke="#94a3b8" stroke-width="0.8" stroke-dasharray="4,3"/>'
            else:
                out += f'<polyline points="{cx0 + dw:.1f},{y0p:.1f} {cx0:.1f},{y0p + hp * 0.5:.1f} {cx0 + dw:.1f},{y0p + hp:.1f}" fill="none" stroke="#94a3b8" stroke-width="0.8" stroke-dasharray="4,3"/>'
        return out

    # Phóng to tối đa nhánh tủ trên khổ A3 ngang 1680 × 1120
    draw_left = 40.0
    draw_right = svg_w - 40.0
    draw_top = 158.0 if has_hood_pipe else 108.0
    draw_bot = 842.0  # Chừa 136px cho 2 chuỗi dim đáy + hộp nước, rồi Khung Ghi Chú ở 984..1108

    avail_w = draw_right - draw_left
    avail_h = draw_bot - draw_top
    total_draw_h = total_h + soffit_h
    scale = min(avail_w / max(seg_wall_len, 1.0), avail_h / max(total_draw_h, 1.0))

    ox = draw_left + 0.5 * (avail_w - seg_wall_len * scale)
    floor_y = draw_bot

    def px(wall_mm: float) -> float:
        return ox + wall_mm * scale

    def py(mm_z: float) -> float:
        return floor_y - mm_z * scale

    origin_note = " · Đo từ mép tường góc L (tính cả Góc L)" if is_seg2_l else " · Đo từ mép trái tủ"
    seg_title = f"NHÁNH {seg_idx + 1} ({seg_id}) — DÀI {int(round(seg_wall_len))} × CAO {int(round(total_h))} mm{origin_note}"
    lines.append(
        f'<text x="24" y="90" font-size="16" font-weight="800" fill="#0f172a">{seg_title}</text>'
    )

    # ==============================================================
    # LỚP NỀN: MẶT ĐỨNG CHI TIẾT ĐẦY ĐỦ (LÀM DỊU MÀU 46% ĐỂ MEP NỔI BẬT)
    # ==============================================================
    lines.append('<g opacity="0.46">')

    lines.append(
        f'<rect x="{px(0):.1f}" y="{py(total_h + soffit_h):.1f}" width="{seg_wall_len * scale:.1f}" height="{soffit_h * scale:.1f}" '
        f'fill="#f1f5f9" stroke="#64748b" stroke-width="0.95"/>'
    )
    if seg_base:
        bs_x0 = px(wall_off_base + left_tall_w)
        right_tall_w = 0.0
        for b in reversed(seg_base):
            if b["role"] in {"FRIDGE", "TALL_PANTRY", "OVEN_TOWER"}:
                right_tall_w += b["width"]
            else:
                break
        bs_x1 = px(wall_off_base + seg_base_span - right_tall_w)
        if bs_x1 > bs_x0 + 4:
            lines.append(
                f'<rect x="{bs_x0:.1f}" y="{py(upper_z0):.1f}" width="{bs_x1 - bs_x0:.1f}" height="{(upper_z0 - counter_h) * scale:.1f}" '
                f'fill="#e0f2fe" stroke="#94a3b8" stroke-width="0.75"/>'
            )

    if is_seg2_l and seg2_corner_w > 0:
        lines.append(
            f'<rect x="{px(0):.1f}" y="{py(counter_h):.1f}" width="{seg2_corner_w * scale:.1f}" height="{counter_h * scale:.1f}" '
            f'fill="url(#mepCornerHatch)" stroke="#64748b" stroke-width="1.0" stroke-dasharray="5,3"/>'
        )
        lines.append(
            f'<text x="{px(seg2_corner_w * 0.5):.1f}" y="{py(counter_h * 0.5):.1f}" text-anchor="middle" font-size="14" font-weight="700" fill="#475569">Góc L ({int(round(seg2_corner_w))})</text>'
        )

    for b in seg_base:
        wx0 = wall_off_base + b["seg_x0"]
        x0p = px(wx0)
        wp = b["width"] * scale
        role_u = b["role"]
        mod_obj = b["module"]
        d_cnt = int(getattr(mod_obj, "door_count", 1) or 1)
        lbl_vi = ROLE_LABELS_VI.get(role_u, role_u)

        if role_u == "FRIDGE":
            lines.append(f'<rect x="{x0p:.1f}" y="{py(total_h):.1f}" width="{wp:.1f}" height="{top_filler_h * scale:.1f}" fill="#d6c2a8" stroke="#475569" stroke-width="0.85"/>')
            if total_h - top_filler_h > upper_z1 + 40.0:
                lines.append(f'<rect x="{x0p:.1f}" y="{py(total_h - top_filler_h):.1f}" width="{wp:.1f}" height="{(total_h - top_filler_h - upper_z1) * scale:.1f}" fill="#ebd9c3" stroke="#334155" stroke-width="0.95"/>')
                lines.append(_draw_door_dash(x0p, py(total_h - top_filler_h), wp, (total_h - top_filler_h - upper_z1) * scale, doors=2))
            if upper_z1 > 1820.0:
                lines.append(f'<rect x="{x0p:.1f}" y="{py(upper_z1):.1f}" width="{wp:.1f}" height="{(upper_z1 - 1800.0) * scale:.1f}" fill="#e5d5c0" stroke="#334155" stroke-width="0.95"/>')
                lines.append(_draw_door_dash(x0p, py(upper_z1), wp, (upper_z1 - 1800.0) * scale, doors=1, is_flap=True))
            lines.append(f'<rect x="{x0p:.1f}" y="{py(1800.0):.1f}" width="{wp:.1f}" height="{1800.0 * scale:.1f}" fill="#e2e8f0" stroke="#334155" stroke-width="1.05"/>')
            lines.append(f'<line x1="{x0p + wp * 0.5:.1f}" y1="{py(1800.0):.1f}" x2="{x0p + wp * 0.5:.1f}" y2="{floor_y:.1f}" stroke="#475569" stroke-width="1.05"/>')
            lines.append(f'<text x="{x0p + wp * 0.5:.1f}" y="{py(1350.0):.1f}" text-anchor="middle" font-size="14" font-weight="700" fill="#1e293b">Tủ lạnh {int(round(b["width"]))}</text>')
        elif role_u in {"TALL_PANTRY", "OVEN_TOWER"}:
            lines.append(f'<rect x="{x0p:.1f}" y="{py(total_h):.1f}" width="{wp:.1f}" height="{top_filler_h * scale:.1f}" fill="#d6c2a8" stroke="#475569" stroke-width="0.85"/>')
            lines.append(f'<rect x="{x0p:.1f}" y="{py(total_h - top_filler_h):.1f}" width="{wp:.1f}" height="{(total_h - top_filler_h) * scale:.1f}" fill="#e5d5c0" stroke="#334155" stroke-width="1.05"/>')
            lines.append(f'<rect x="{x0p + 6:.1f}" y="{py(upper_z1):.1f}" width="{max(8.0, wp - 12):.1f}" height="{(upper_z1 - plinth_h) * scale:.1f}" fill="#dbeafe" stroke="#475569" stroke-width="0.9"/>')
            lines.append(f'<text x="{x0p + wp * 0.5:.1f}" y="{py(1350.0):.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="#1e293b">{lbl_vi} {int(round(b["width"]))}</text>')
        else:
            fill_b = "#cbd5e1" if role_u == "DISHWASHER" else "#e5d5c0"
            lines.append(f'<rect x="{x0p:.1f}" y="{py(counter_h - stone_t):.1f}" width="{wp:.1f}" height="{(counter_h - stone_t - plinth_h) * scale:.1f}" fill="{fill_b}" stroke="#334155" stroke-width="1.0"/>')
            lines.append(f'<rect x="{x0p:.1f}" y="{py(counter_h):.1f}" width="{wp:.1f}" height="{stone_t * scale:.1f}" fill="#64748b" stroke="#334155" stroke-width="0.8"/>')
            lines.append(f'<rect x="{x0p:.1f}" y="{py(plinth_h):.1f}" width="{wp:.1f}" height="{plinth_h * scale:.1f}" fill="#334155" stroke="#1e293b" stroke-width="0.8"/>')

            if role_u == "OVEN_BASE":
                ov_y0 = py(counter_h - stone_t - 45.0)
                ov_h_px = min(380.0 * scale, (counter_h - plinth_h - 150.0) * scale)
                lines.append(f'<rect x="{x0p + 5:.1f}" y="{ov_y0:.1f}" width="{max(10.0, wp - 10):.1f}" height="{max(14.0, ov_h_px):.1f}" fill="#334155" stroke="#0f172a" stroke-width="1.05"/>')
            elif role_u == "COOKTOP":
                mid_y = py(plinth_h + (counter_h - stone_t - plinth_h) * 0.5)
                lines.append(f'<line x1="{x0p:.1f}" y1="{mid_y:.1f}" x2="{x0p + wp:.1f}" y2="{mid_y:.1f}" stroke="#475569" stroke-width="1.05"/>')
            elif role_u != "DISHWASHER":
                lines.append(_draw_door_dash(x0p, py(counter_h - stone_t), wp, (counter_h - stone_t - plinth_h) * scale, doors=max(1, d_cnt)))

            if wp >= 42:
                lines.append(f'<text x="{x0p + wp * 0.5:.1f}" y="{py(counter_h - stone_t - 48.0):.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">{html.escape(lbl_vi)} {int(round(b["width"]))}</text>')

    for u in seg_upper:
        uwx0 = wall_off_upper + upper_tall_off + u["seg_x0"]
        ux0 = px(uwx0)
        uwp = u["width"] * scale
        urole = u["role"]
        umod = u["module"]
        ud_cnt = max(1, int(getattr(umod, "door_count", 1) or 1))
        ulbl = ROLE_LABELS_VI.get(urole, urole)

        u_bot_z = (upper_z0 + 70.0) if urole == "HOOD" else upper_z0
        lines.append(f'<rect x="{ux0:.1f}" y="{py(upper_z1):.1f}" width="{uwp:.1f}" height="{(upper_z1 - u_bot_z) * scale:.1f}" fill="#e5d5c0" stroke="#334155" stroke-width="1.0"/>')
        lines.append(_draw_door_dash(ux0, py(upper_z1), uwp, (upper_z1 - u_bot_z) * scale, doors=ud_cnt))
        if uwp >= 44:
            lines.append(f'<text x="{ux0 + uwp * 0.5:.1f}" y="{py(upper_z0 + (upper_z1 - upper_z0) * 0.55):.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">{html.escape(ulbl)} {int(round(u["width"]))}</text>')

        if total_h > upper_z1 + top_filler_h + 40.0:
            ceil_h_seg = total_h - top_filler_h - upper_z1
            lines.append(f'<rect x="{ux0:.1f}" y="{py(total_h - top_filler_h):.1f}" width="{uwp:.1f}" height="{ceil_h_seg * scale:.1f}" fill="#ebd9c3" stroke="#334155" stroke-width="0.95"/>')
            lines.append(_draw_door_dash(ux0, py(total_h - top_filler_h), uwp, ceil_h_seg * scale, doors=1, is_flap=(ceil_h_seg <= 480.0)))
            lines.append(f'<rect x="{ux0:.1f}" y="{py(total_h):.1f}" width="{uwp:.1f}" height="{top_filler_h * scale:.1f}" fill="#d6c2a8" stroke="#475569" stroke-width="0.85"/>')

    lines.append("</g>")

    # Đường sàn hoàn thiện
    lines.append(
        f'<line x1="{px(0) - 24:.1f}" y1="{floor_y:.1f}" x2="{px(seg_wall_len) + 24:.1f}" y2="{floor_y:.1f}" '
        f'stroke="#0f172a" stroke-width="1.9"/>'
    )

    # ==============================================================
    # LỚP TRÊN (100% OPACITY): KÝ HIỆU ĐIỆN – NƯỚC – THÔNG GIÓ & DIM
    # ==============================================================
    lower_elec_pts = sorted(
        [m for m in seg_mep if m.get("layer") == "LOWER_ELEC" and not m.get("shared_with")],
        key=lambda m: float(m.get("wall_x", wall_off_base + float(m.get("seg_x", m["x"])))),
    )
    water_pts = [m for m in seg_mep if m.get("code") == "CAP_NUOC_NONG_LANH"]
    splash_pts = sorted(
        [m for m in seg_mep if m.get("layer") == "SPLASH_ELEC"],
        key=lambda m: float(m.get("wall_x", wall_off_base + float(m.get("seg_x", m["x"])))),
    )
    hood_wire_pts = [m for m in seg_mep if m.get("code") == "O_CAM_HUT_MUI"]
    hood_pipe_pts = [m for m in seg_mep if m.get("code") == "ONG_HUT_MUI_D150"]

    sock_w = max(24.0, 125.0 * scale)
    sock_h = max(14.0, 75.0 * scale)

    # 4a. Ổ cắm đôi tầng dưới (Z = 580)
    for pt in lower_elec_pts:
        wx = float(pt.get("wall_x", wall_off_base + float(pt.get("seg_x", pt["x"]))))
        cxp = px(wx)
        cyp = py(float(pt["elevation_z"]))
        lines.append(
            f'<rect x="{cxp - sock_w * 0.5:.1f}" y="{cyp - sock_h * 0.5:.1f}" width="{sock_w:.1f}" height="{sock_h:.1f}" '
            f'rx="2" fill="#ffffff" stroke="#dc2626" stroke-width="2.3"/>'
        )
        lines.append(f'<circle cx="{cxp - sock_w * 0.22:.1f}" cy="{cyp:.1f}" r="2.2" fill="#dc2626"/>')
        lines.append(f'<circle cx="{cxp + sock_w * 0.22:.1f}" cy="{cyp:.1f}" r="2.2" fill="#dc2626"/>')

        raw_lbl = str(pt.get("short_label") or "Ổ cắm đôi")
        lbl_lines = raw_lbl.split("\n")
        box_w = max(116.0, max(len(t) for t in lbl_lines) * 7.5 + 18.0)
        box_h = 17.5 * len(lbl_lines) + 8.0
        bx = cxp - box_w * 0.5
        by = min(floor_y - box_h - 10.0, cyp + sock_h * 0.5 + 14.0)
        lines.append(f'<line x1="{cxp:.1f}" y1="{cyp + sock_h * 0.5:.1f}" x2="{cxp:.1f}" y2="{by:.1f}" stroke="#dc2626" stroke-width="1.2"/>')
        lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" rx="3" fill="#ffffff" fill-opacity="0.96" stroke="#dc2626" stroke-width="1.2"/>')
        for li, ltxt in enumerate(lbl_lines):
            lines.append(
                f'<text x="{cxp:.1f}" y="{by + 16.0 + li * 17.0:.1f}" text-anchor="middle" font-size="12.5" font-weight="800" fill="#991b1b">{html.escape(ltxt)}</text>'
            )

    # Dim cao độ tầng dưới (580): đặt 1 đường cực thoáng bên trái ổ cắm đầu tiên (tránh tuyệt đối cụm nước N/L/T & nhãn ổ cắm)
    if lower_elec_pts:
        first_wx = float(lower_elec_pts[0].get("wall_x", 0.0))
        dim580_x = px(first_wx) - max(78.0, sock_w * 0.5 + 54.0)
        lines.append(f'<line x1="{dim580_x - 4:.1f}" y1="{py(z_lower):.1f}" x2="{px(first_wx) - sock_w * 0.5:.1f}" y2="{py(z_lower):.1f}" stroke="#dc2626" stroke-width="0.75" stroke-dasharray="3,2"/>')
        lines.append(_cad_dim_v(dim580_x, py(z_lower), floor_y, f"{int(round(z_lower))}", color="#dc2626"))

    # 4b. Cụm 3 đầu chờ CẤP – THOÁT NƯỚC trong khoang Chậu rửa
    for wp_pt in water_pts:
        wwx = float(wp_pt.get("wall_x", wall_off_base + float(wp_pt.get("seg_x", wp_pt["x"]))))
        wxp = px(wwx)
        hot_x = px(wwx - 65.0)
        cold_x = px(wwx + 65.0)
        y_sup = py(500.0)
        y_drn = py(400.0)
        lines.append(f'<circle cx="{hot_x:.1f}" cy="{y_sup:.1f}" r="7.5" fill="#ea580c" stroke="#ffffff" stroke-width="1.5"/>')
        lines.append(f'<text x="{hot_x:.1f}" y="{y_sup + 3.8:.1f}" text-anchor="middle" font-size="10" font-weight="800" fill="#ffffff">N</text>')
        lines.append(f'<circle cx="{cold_x:.1f}" cy="{y_sup:.1f}" r="7.5" fill="#2563eb" stroke="#ffffff" stroke-width="1.5"/>')
        lines.append(f'<text x="{cold_x:.1f}" y="{y_sup + 3.8:.1f}" text-anchor="middle" font-size="10" font-weight="800" fill="#ffffff">L</text>')
        lines.append(f'<circle cx="{wxp:.1f}" cy="{y_drn:.1f}" r="9.5" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2.2"/>')
        lines.append(f'<text x="{wxp:.1f}" y="{y_drn + 3.8:.1f}" text-anchor="middle" font-size="10" font-weight="800" fill="#1d4ed8">T</text>')

        box_w_y = floor_y + 84.0
        mrb_extra = " + chia T MRB/Lọc nước" if has_dw_global else " + chia T Lọc nước"
        drn_extra = " (+ nhánh Y MRB)" if has_dw_global else ""
        w_txt1 = f"CẤP THOÁT NƯỚC (Tim X={int(round(wwx))}): Nóng Ø21 (Z=500) · Lạnh Ø21{mrb_extra} (Z=500)"
        w_txt2 = f"Thoát PVC Ø48/60{drn_extra} (Z=400) — Khoảng cách tim-tim Nóng/Lạnh 120mm"
        wb_w = max(len(w_txt1), len(w_txt2)) * 7.2 + 30.0
        wb_x = max(24.0, min(svg_w - wb_w - 24.0, wxp - wb_w * 0.5))
        lines.append(f'<line x1="{wxp:.1f}" y1="{y_drn + 9.5:.1f}" x2="{wxp:.1f}" y2="{box_w_y:.1f}" stroke="#2563eb" stroke-width="1.2" stroke-dasharray="4,3"/>')
        lines.append(f'<rect x="{wb_x:.1f}" y="{box_w_y:.1f}" width="{wb_w:.1f}" height="44" rx="4" fill="#eff6ff" stroke="#2563eb" stroke-width="1.5"/>')
        lines.append(f'<text x="{wb_x + 14:.1f}" y="{box_w_y + 18:.1f}" font-size="13" font-weight="800" fill="#1e3a8a">{html.escape(w_txt1)}</text>')
        lines.append(f'<text x="{wb_x + 14:.1f}" y="{box_w_y + 36:.1f}" font-size="12.5" font-weight="700" fill="#1d4ed8">{html.escape(w_txt2)}</text>')

    # 4c. Tầng kính ốp (Z = 1150..1180)
    for pt in splash_pts:
        wx = float(pt.get("wall_x", wall_off_base + float(pt.get("seg_x", pt["x"]))))
        cxp = px(wx)
        cyp = py(float(pt["elevation_z"]))
        is_at = pt.get("symbol") == "AT_SWITCH_COMBO"
        if is_at:
            bw = max(34.0, 165.0 * scale)
            bh = max(22.0, 115.0 * scale)
            lines.append(f'<rect x="{cxp - bw * 0.5:.1f}" y="{cyp - bh * 0.5:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="#fef2f2" stroke="#dc2626" stroke-width="2.3"/>')
            lines.append(f'<line x1="{cxp:.1f}" y1="{cyp - bh * 0.5:.1f}" x2="{cxp:.1f}" y2="{cyp + bh * 0.5:.1f}" stroke="#dc2626" stroke-width="1.5"/>')
            lines.append(f'<text x="{cxp - bw * 0.25:.1f}" y="{cyp + 4:.1f}" text-anchor="middle" font-size="10" font-weight="800" fill="#b91c1c">AT</text>')
            lines.append(f'<text x="{cxp + bw * 0.25:.1f}" y="{cyp + 4:.1f}" text-anchor="middle" font-size="10" font-weight="800" fill="#b91c1c">CT</text>')
            at_txt = "M1: AT bếp từ 32A (4.0mm²) | M2: CT LED, hút mùi + Ổ cắm"
            at_bw = len(at_txt) * 7.4 + 24.0
            at_bx = max(24.0, min(svg_w - at_bw - 24.0, cxp - at_bw * 0.5))
            at_by = cyp - bh * 0.5 - 58.0
            lines.append(f'<line x1="{cxp:.1f}" y1="{cyp - bh * 0.5:.1f}" x2="{cxp:.1f}" y2="{at_by + 24:.1f}" stroke="#dc2626" stroke-width="1.3"/>')
            lines.append(f'<rect x="{at_bx:.1f}" y="{at_by:.1f}" width="{at_bw:.1f}" height="24" rx="3" fill="#fef2f2" stroke="#dc2626" stroke-width="1.3"/>')
            lines.append(f'<text x="{at_bx + at_bw * 0.5:.1f}" y="{at_by + 16.5:.1f}" text-anchor="middle" font-size="13" font-weight="800" fill="#991b1b">{at_txt}</text>')
        else:
            lines.append(f'<rect x="{cxp - sock_w * 0.5:.1f}" y="{cyp - sock_h * 0.5:.1f}" width="{sock_w:.1f}" height="{sock_h:.1f}" rx="2" fill="#ffffff" stroke="#dc2626" stroke-width="2.3"/>')
            lines.append(f'<circle cx="{cxp - sock_w * 0.22:.1f}" cy="{cyp:.1f}" r="2.2" fill="#dc2626"/>')
            lines.append(f'<circle cx="{cxp + sock_w * 0.22:.1f}" cy="{cyp:.1f}" r="2.2" fill="#dc2626"/>')
            sp_txt = "Ổ cắm đôi (bàn thao tác)"
            sp_bw = 172.0
            sp_bx = max(24.0, min(svg_w - sp_bw - 24.0, cxp - sp_bw * 0.5))
            sp_by = cyp - sock_h * 0.5 - 56.0
            lines.append(f'<line x1="{cxp:.1f}" y1="{cyp - sock_h * 0.5:.1f}" x2="{cxp:.1f}" y2="{sp_by + 23:.1f}" stroke="#dc2626" stroke-width="1.2"/>')
            lines.append(f'<rect x="{sp_bx:.1f}" y="{sp_by:.1f}" width="{sp_bw:.1f}" height="23" rx="3" fill="#ffffff" fill-opacity="0.96" stroke="#dc2626" stroke-width="1.2"/>')
            lines.append(f'<text x="{sp_bx + sp_bw * 0.5:.1f}" y="{sp_by + 16:.1f}" text-anchor="middle" font-size="12.5" font-weight="800" fill="#991b1b">{sp_txt}</text>')

    if splash_pts:
        last_sp_wx = float(splash_pts[-1].get("wall_x", 0.0))
        lines.append(_cad_dim_v(px(last_sp_wx) + sock_w * 0.5 + 32.0, py(z_splash), floor_y, f"{int(round(z_splash))}", color="#dc2626"))

    # 4d. Ống nhựa chờ hút mùi D150 xuyên trần & Dây chờ hút mùi (Z ≈ 1900)
    for hp in hood_pipe_pts:
        hwx = float(hp.get("wall_x", wall_off_upper + float(hp.get("seg_x", hp["x"]))))
        hxp = px(hwx)
        pipe_w = max(24.0, 150.0 * scale)
        pipe_top = py(total_h + soffit_h + 110.0)
        pipe_bot = py(upper_z1 + 100.0)
        lines.append(f'<rect x="{hxp - pipe_w * 0.5:.1f}" y="{pipe_top:.1f}" width="{pipe_w:.1f}" height="{pipe_bot - pipe_top:.1f}" fill="#bae6fd" stroke="#0369a1" stroke-width="2.0"/>')
        lines.append(f'<polyline points="{hxp - pipe_w * 0.5:.1f},{pipe_top + 14:.1f} {hxp - 55:.1f},{pipe_top - 10:.1f} {hxp - 280:.1f},{pipe_top - 10:.1f}" fill="none" stroke="#0369a1" stroke-width="1.3"/>')
        lines.append(f'<text x="{hxp - 276:.1f}" y="{pipe_top - 15:.1f}" font-size="14" font-weight="800" fill="#0369a1">Ống nhựa chờ hút mùi D150</text>')
        dim_top_y = pipe_top - 26.0
        lines.append(f'<line x1="{hxp:.1f}" y1="{pipe_top:.1f}" x2="{hxp:.1f}" y2="{dim_top_y - 6:.1f}" stroke="#0369a1" stroke-width="0.95"/>')
        lines.append(f'<line x1="{px(seg_wall_len):.1f}" y1="{py(total_h + soffit_h):.1f}" x2="{px(seg_wall_len):.1f}" y2="{dim_top_y - 6:.1f}" stroke="#64748b" stroke-width="0.95"/>')
        lines.append(_cad_dim_h(hxp, px(seg_wall_len), dim_top_y, f"{int(round(seg_wall_len - hwx))}", color="#0369a1"))

    for hw in hood_wire_pts:
        hwx = float(hw.get("wall_x", wall_off_upper + float(hw.get("seg_x", hw["x"]))))
        hxp = px(hwx)
        hyp = py(float(hw["elevation_z"]))
        lines.append(f'<circle cx="{hxp:.1f}" cy="{hyp:.1f}" r="7.0" fill="#ffffff" stroke="#dc2626" stroke-width="2.2"/>')
        lines.append(f'<circle cx="{hxp:.1f}" cy="{hyp:.1f}" r="2.6" fill="#dc2626"/>')
        hw_txt = "dây chờ hút mùi 2x1.5 (+LED Driver 12V trên nóc)"
        lines.append(f'<polyline points="{hxp + 6:.1f},{hyp - 4:.1f} {hxp + 56:.1f},{hyp - 58:.1f} {hxp + 365:.1f},{hyp - 58:.1f}" fill="none" stroke="#dc2626" stroke-width="1.2"/>')
        lines.append(f'<rect x="{hxp + 58:.1f}" y="{hyp - 79:.1f}" width="312" height="20" rx="3" fill="#ffffff" fill-opacity="0.96"/>')
        lines.append(f'<text x="{hxp + 62:.1f}" y="{hyp - 64:.1f}" font-size="13" font-weight="800" fill="#991b1b">{hw_txt}</text>')
        lines.append(_cad_dim_v(hxp + 42.0, hyp, floor_y, f"{int(round(float(hw['elevation_z'])))}", color="#dc2626"))

    # 5. CHUỖI DIM NGANG TẦNG KÍNH ỐP
    if splash_pts:
        dim_sp_y = py(z_splash) - 22.0
        sp_wxs = [0.0] + [float(p.get("wall_x", 0.0)) for p in splash_pts] + [seg_wall_len]
        for i_s in range(len(sp_wxs) - 1):
            xa, xb = sp_wxs[i_s], sp_wxs[i_s + 1]
            if (xb - xa) >= 40.0:
                lines.append(_cad_dim_h(px(xa), px(xb), dim_sp_y, f"{int(round(xb - xa))}", color="#334155"))

    # 6. CHUỖI DIM NGANG ĐÁY (tầng 1 điện gầm + tầng 2 tim cấp thoát nước)
    dim_bot1_y = floor_y + 28.0
    lower_wxs = [0.0] + [float(p.get("wall_x", 0.0)) for p in lower_elec_pts] + [seg_wall_len]
    for i_l in range(len(lower_wxs) - 1):
        xa, xb = lower_wxs[i_l], lower_wxs[i_l + 1]
        if (xb - xa) >= 40.0:
            lines.append(_cad_dim_h(px(xa), px(xb), dim_bot1_y, f"{int(round(xb - xa))}"))
    for lx in lower_wxs:
        lines.append(f'<line x1="{px(lx):.1f}" y1="{floor_y:.1f}" x2="{px(lx):.1f}" y2="{dim_bot1_y + 7:.1f}" stroke="#64748b" stroke-width="0.85"/>')

    if water_pts:
        dim_bot2_y = floor_y + 58.0
        wwx = float(water_pts[0].get("wall_x", 0.0))
        lines.append(_cad_dim_h(px(0.0), px(wwx), dim_bot2_y, f"Tim nước: {int(round(wwx))}", color="#1d4ed8"))
        lines.append(f'<line x1="{px(0.0):.1f}" y1="{dim_bot1_y:.1f}" x2="{px(0.0):.1f}" y2="{dim_bot2_y + 7:.1f}" stroke="#64748b" stroke-width="0.85"/>')
        lines.append(f'<line x1="{px(wwx):.1f}" y1="{floor_y:.1f}" x2="{px(wwx):.1f}" y2="{dim_bot2_y + 7:.1f}" stroke="#1d4ed8" stroke-width="1.0"/>')

    # ==============================================================
    # KHUNG GHI CHÚ KỸ THUẬT THI CÔNG ĐIỆN – NƯỚC (CHÂN TỜ A3)
    # ==============================================================
    ny0 = 984.0
    notes_h = 124.0
    lines.append(f'<rect x="14" y="{ny0:.1f}" width="{svg_w - 28:.0f}" height="{notes_h:.0f}" rx="5" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.3"/>')
    lines.append(f'<text x="30" y="{ny0 + 24:.1f}" font-size="14" font-weight="800" fill="#0f172a">GHI CHÚ QUY CHUẨN THI CÔNG ĐIỆN – NƯỚC KHU BẾP (XƯỞNG MỘC v6)</text>')
    notes_left = [
        "1. Bếp từ: Dây 2x4.0mm² + E đi từ Cụm AT 32A (Mặt 1 kính ốp) xuống gầm khoang Bếp từ (Z=580).",
        "2. Cụm kính ốp 2 mặt ghép đôi: Mặt 1 = AT bếp từ 32A | Mặt 2 = Công tắc LED gầm, hút mùi + 01 Ổ cắm.",
        "3. Ổ cắm đôi bàn thao tác & gầm: Dây 2x2.5mm² + E, RCBO 20A (Tủ lạnh đi nguồn 24/7 riêng CB 16A).",
    ]
    notes_right = [
        "4. CẤM đặt điện/nước sau lưng MRB & Lò nướng — gộp ổ tại tim cánh Chậu sát MRB & tim cánh Bếp sát Lò.",
        "5. Cấp thoát nước chậu: Nóng Ø21 (Z=500, trái) · Lạnh Ø21 (Z=500, phải, chia T MRB/Lọc) · Thoát Ø48/60 (Z=400).",
        "6. Hút mùi & LED: Dây chờ hút mùi 2x1.5mm² (Z≈1890) · Ống nhựa PVC D150 xuyên trần · Driver LED 12V trên nóc.",
    ]
    for i_n, nt in enumerate(notes_left):
        lines.append(f'<text x="30" y="{ny0 + 48 + i_n * 24:.1f}" font-size="12.5" font-weight="600" fill="#1e293b">{html.escape(nt)}</text>')
    for i_n, nt in enumerate(notes_right):
        lines.append(f'<text x="{svg_w * 0.5 + 8:.1f}" y="{ny0 + 48 + i_n * 24:.1f}" font-size="12.5" font-weight="600" fill="#1e293b">{html.escape(nt)}</text>')

    lines.append("</svg>")
    return "\n".join(lines)


def _render_mep_cad_svg(
    spec: CabinetSpec,
    bounds: Dict[str, List[Dict[str, Any]]],
    mep_points: List[Dict[str, Any]],
    branch_filter: str = "all",
) -> str:
    """Trả SVG Bổ Điện Nước chuẩn A3 ngang (1680×1120/nhánh). Khi chọn 'all' với bếp L sẽ ghép 2 trang A3 liên tiếp."""
    all_seg_ids: List[str] = []
    for b in bounds["BASE"] + bounds["UPPER"]:
        sid = b["segment_id"]
        if sid not in all_seg_ids:
            all_seg_ids.append(sid)
    if not all_seg_ids:
        all_seg_ids = ["SEG_1"]

    bf = str(branch_filter or "all").strip().lower()
    if bf == "0" or len(all_seg_ids) == 1:
        return _render_mep_cad_page_svg(spec, bounds, mep_points, seg_idx=0, page_num=1, total_pages=len(all_seg_ids))
    if bf == "1" and len(all_seg_ids) >= 2:
        return _render_mep_cad_page_svg(spec, bounds, mep_points, seg_idx=1, page_num=2, total_pages=len(all_seg_ids))

    # Ghép 2 tờ A3 ngang độc lập (mỗi tờ 1680 × 1120) thành 1 SVG tổng
    pages = [
        _render_mep_cad_page_svg(spec, bounds, mep_points, seg_idx=i, page_num=i + 1, total_pages=len(all_seg_ids))
        for i in range(len(all_seg_ids))
    ]
    total_h = 1120 * len(pages) + 20 * (len(pages) - 1)
    combined = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1680 {total_h}" width="1680" height="{total_h}" style="background:#e2e8f0;">'
    ]
    for idx, p_svg in enumerate(pages):
        y_off = idx * 1140
        combined.append(f'<g transform="translate(0,{y_off})">{p_svg}</g>')
    combined.append("</svg>")
    return "\n".join(combined)


def export_mep_cad_sheet(
    compiled: CompiledCabinet,
    spec: CabinetSpec,
    out_dir: Path,
    branch_filter: str = "all",
) -> Dict[str, Any]:
    """Xuất Tờ Bản Vẽ Bổ Điện Nước (MEP) chuẩn A3 ngang — MỖI NHÁNH = 1 TRANG A3 ĐỘC LẬP (`BO_DIEN_NUOC_<id>.svg` & `.html`)."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    cabinet_id = sanitize_ascii_filename(compiled.moc_cabinet_id or spec.moc_cabinet_id)
    bounds = _module_bounds_by_tier(spec)
    mep_points = compute_mep_points(spec, compiled=compiled)

    all_seg_ids: List[str] = []
    for b in bounds["BASE"] + bounds["UPPER"]:
        sid = b["segment_id"]
        if sid not in all_seg_ids:
            all_seg_ids.append(sid)
    if not all_seg_ids:
        all_seg_ids = ["SEG_1"]

    page_svgs = [
        _render_mep_cad_page_svg(spec, bounds, mep_points, seg_idx=i, page_num=i + 1, total_pages=len(all_seg_ids))
        for i in range(len(all_seg_ids))
    ]
    full_svg = _render_mep_cad_svg(spec, bounds, mep_points, branch_filter="all")
    preview_svg = (
        full_svg
        if str(branch_filter or "all").strip().lower() == "all"
        else _render_mep_cad_svg(spec, bounds, mep_points, branch_filter=branch_filter)
    )
    svg_path = out_path / f"BO_DIEN_NUOC_{cabinet_id}.svg"
    html_path = out_path / f"BO_DIEN_NUOC_{cabinet_id}.html"
    svg_path.write_text(full_svg, encoding="utf-8")

    # Lưu riêng từng tờ SVG nếu có >= 2 nhánh để tiện gửi thợ
    page_blocks_html = []
    png_btns_html = []
    for i, p_svg in enumerate(page_svgs):
        page_blocks_html.append(f'<div class="page-sheet" id="pageSheet{i}">{p_svg}</div>')
        btn_lbl = f"🖼 Tải PNG Nhánh {i + 1} (Zalo)" if len(page_svgs) > 1 else "🖼 Tải ảnh PNG gửi thợ điện nước (Zalo)"
        png_btns_html.append(f'<button class="btn success" onclick="downloadPagePng({i})">{btn_lbl}</button>')

    rows_html = []
    for idx, pt in enumerate(mep_points, start=1):
        ptype = pt.get("type", "DIEN")
        badge_cls = "elec" if ptype == "DIEN" else ("vent" if ptype == "THONG_GIO" else "water")
        tag = f"E{idx}" if ptype == "DIEN" else (f"V{idx}" if ptype == "THONG_GIO" else f"W{idx}")
        seg_txt = pt.get("segment_id", "SEG_1")
        sx_val = float(pt.get("wall_x", pt.get("seg_x", pt["x"])))
        spec_note = pt.get("spec_note", "")
        rows_html.append(
            f"<tr>"
            f"<td><span class='badge {badge_cls}'>{tag}</span></td>"
            f"<td>{html.escape(ptype)}</td>"
            f"<td>{html.escape(seg_txt)}</td>"
            f"<td><code>{html.escape(pt['code'])}</code></td>"
            f"<td>{sx_val:.0f} mm</td>"
            f"<td>+{float(pt['elevation_z']):.0f} mm</td>"
            f"<td>{html.escape(spec_note or pt['label'])}</td>"
            f"</tr>"
        )
    if not rows_html:
        rows_html.append("<tr><td colspan='7' style='text-align:center;color:#64748b'>Không có điểm chờ điện/nước.</td></tr>")

    html_content = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<title>MỘC v6 — Bản Vẽ Bổ Điện Nước MEP ({html.escape(cabinet_id)})</title>
<style>
  @page {{ size: A3 landscape; margin: 5mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; margin: 16px; color: #0f172a; background: #e2e8f0; }}
  .toolbar {{ max-width: 1680px; margin: 0 auto 12px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }}
  .toolbar-btns {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .btn {{ padding: 8px 14px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; color: #0f172a; font-weight: 700; cursor: pointer; font-size: 13px; }}
  .btn.primary {{ background: #0284c7; border-color: #0284c7; color: #fff; }}
  .btn.success {{ background: #16a34a; border-color: #16a34a; color: #fff; }}
  .page-sheet {{ max-width: 1680px; margin: 0 auto 18px; background: #fff; padding: 10px; border: 1px solid #cbd5e1; border-radius: 8px; box-shadow: 0 2px 10px rgba(15,23,42,0.08); }}
  .page-sheet svg {{ width: 100%; height: auto; display: block; }}
  .mep-table-block {{ max-width: 1680px; margin: 0 auto; background: #fff; padding: 16px; border: 1px solid #cbd5e1; border-radius: 8px; }}
  h2 {{ margin: 0 0 10px; font-size: 15px; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 9px; text-align: left; }}
  th {{ background: #f1f5f9; }}
  .badge {{ display: inline-block; padding: 2px 7px; border-radius: 4px; font-weight: 700; font-size: 11px; color: #fff; }}
  .badge.elec {{ background: #dc2626; }}
  .badge.water {{ background: #2563eb; }}
  .badge.vent {{ background: #0369a1; }}
  @media print {{
    body {{ background: #fff; margin: 0; }}
    .toolbar {{ display: none !important; }}
    .page-sheet {{ border: none; box-shadow: none; padding: 0; margin: 0; max-width: none; page-break-after: always; break-after: page; }}
    .page-sheet svg {{ width: 100%; max-height: 282mm; height: auto; }}
    .mep-table-block {{ border: none; padding: 0; max-width: none; page-break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="toolbar">
  <div style="font-weight:700;color:#0f172a;">MỘC STUDIO v6 — Bản Vẽ Bổ Điện Nước MEP ({html.escape(cabinet_id)}) · {len(page_svgs)} tờ vẽ A3 + 1 bảng thống kê</div>
  <div class="toolbar-btns">
    {"".join(png_btns_html)}
    <button class="btn primary" onclick="window.print()">🖨 In / Lưu PDF (Mỗi nhánh 1 tờ A3 Ngang)</button>
  </div>
</div>
{"".join(page_blocks_html)}
<div class="mep-table-block">
  <h2>Bảng Thống Kê Điểm Chờ Điện – Nước – Thông Gió (Chuẩn Xưởng MỘC v6)</h2>
  <table>
    <thead>
      <tr><th>KH</th><th>Hệ</th><th>Nhánh</th><th>Mã kỹ thuật</th><th>X (từ mép tường / mép trái nhánh)</th><th>Cao độ Z (từ sàn)</th><th>Quy cách dây / ống &amp; Lưu ý thi công</th></tr>
    </thead>
    <tbody>{"".join(rows_html)}</tbody>
  </table>
</div>
<script>
function downloadPagePng(idx) {{
  const svgEl = document.querySelector('#pageSheet' + idx + ' svg');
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
    a.download = 'BO_DIEN_NUOC_{html.escape(cabinet_id)}_NHANH_' + (idx + 1) + '.png';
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
        "svg_content": preview_svg,
    }
