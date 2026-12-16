"""CNC Cutlist, Bill of Materials (BOM) & Configurable Pricing Estimator.

Generates an exact millimeter CNC panel cutlist, board sheet count (1220×2440mm with nesting waste),
edge-banding linear meters, hardware schedule, and preliminary cost estimate using workshop rates
from `config/pricing_config.json`. Exports UTF-8-SIG CSV ready to open cleanly in Microsoft Excel.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Optional

from agents.shop_drawing import ShopDrawingSpec

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PRICING_PATH = BASE_DIR / "config" / "pricing_config.json"


def load_pricing_config(pricing_path: Optional[Path | str] = None) -> dict[str, Any]:
    path = Path(pricing_path) if pricing_path else DEFAULT_PRICING_PATH
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "currency": "VND",
        "waste_factor": 1.12,
        "sheet_area_m2": 2.9768,
        "materials": {
            "carcass_mdf_17_per_m2": 320000,
            "door_melamine_17_per_m2": 380000,
            "door_acrylic_18_per_m2": 620000,
            "door_laminate_18_per_m2": 520000,
            "back_mdf_9_per_m2": 180000,
            "edge_banding_per_m": 12000,
            "countertop_stone_per_m": 1650000,
            "backsplash_glass_per_m": 950000,
            "cnc_labor_and_install_per_m2": 240000,
        },
        "hardware_default_vnd": {},
    }


def _add_panel(
    panels: list[dict[str, Any]],
    module_ref: str,
    part_name: str,
    material: str,
    length_mm: float,
    width_mm: float,
    qty: int,
    edge_sides: int = 2,
) -> None:
    if length_mm <= 0 or width_mm <= 0 or qty <= 0:
        return
    area_m2 = (length_mm * width_mm / 1_000_000.0) * qty
    # Approximate edge banding length (2 long sides or all 4 sides for doors)
    if edge_sides >= 4:
        edge_m = (2.0 * (length_mm + width_mm) / 1000.0) * qty
    elif edge_sides == 2:
        edge_m = ((length_mm + width_mm) / 1000.0) * qty
    elif edge_sides == 1:
        edge_m = (length_mm / 1000.0) * qty
    else:
        edge_m = 0.0
    panels.append(
        {
            "module": module_ref,
            "part": part_name,
            "material": material,
            "length_mm": round(length_mm, 1),
            "width_mm": round(width_mm, 1),
            "qty": int(qty),
            "area_m2": round(area_m2, 4),
            "edge_m": round(edge_m, 3),
        }
    )


def generate_bom_and_cutlist(
    spec: ShopDrawingSpec,
    pricing_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Compute full CNC panel cutlist, hardware BOM & preliminary cost estimate from ShopDrawingSpec."""
    cfg = load_pricing_config(pricing_path)
    mat_rates = cfg.get("materials", {})
    hw_rates = cfg.get("hardware_default_vnd", {})
    waste = float(cfg.get("waste_factor", 1.12))
    sheet_area = float(cfg.get("sheet_area_m2", 2.9768))

    t = float(spec.board_thickness_mm or 17.0)
    door_surface = str(getattr(spec, "door_surface", "melamine") or "melamine").strip().lower()
    raw_door_t = getattr(spec, "door_thickness_mm", None)
    if door_surface in ("acrylic", "laminate") and (raw_door_t is None or float(raw_door_t) <= 17.0):
        door_t = 18.0
    else:
        door_t = float(raw_door_t or t)
    carcass_mm = int(round(t))
    door_mm = int(round(door_t))
    carcass_mat = f"MDF_{carcass_mm}_THUNG"
    door_mat = f"MDF_{door_mm}_CANH_{door_surface.upper()}"
    gap = float(spec.door_gap_mm or 2.0)
    panels: list[dict[str, Any]] = []
    hardware_items: list[dict[str, Any]] = []

    hinge_total = 0
    slide_total = 0

    for m in spec.modules:
        ref = f"M{m.index}_{m.label}"
        mw = float(m.width_mm)
        inner_w = max(100.0, mw - 2.0 * t)
        d_low = float(spec.carcass_depth_mm)
        d_up = float(spec.upper_depth_mm)

        if m.zone == "full_height":
            h_full = float(spec.overall_height_mm - spec.plinth_height_mm)
            _add_panel(panels, ref, "Hồi đứng (trái/phải)", carcass_mat, h_full, d_low, 2, edge_sides=1)
            _add_panel(panels, ref, "Đáy + Nóc + Đợt ngang", carcass_mat, inner_w, d_low, 3, edge_sides=1)
            _add_panel(panels, ref, "Hậu lồng rãnh 9mm", "MDF_9_HAU", h_full - 16.0, inner_w + 14.0, 1, edge_sides=0)
            if m.module_type != "fridge":
                n_doors = 2 if mw >= 650 else 1
                door_w = (mw - gap * (n_doors + 1)) / n_doors
                _add_panel(panels, ref, "Cánh tủ chính", door_mat, h_full - spec.loft_height_mm - gap, door_w, n_doors, edge_sides=4)
                hinge_total += n_doors * 4
                if spec.loft_height_mm > 0:
                    _add_panel(panels, ref, "Cánh tủ kho trên", door_mat, spec.loft_height_mm - gap, door_w, n_doors, edge_sides=4)
                    hinge_total += n_doors * 2
            if m.lower_drawers > 0:
                _add_panel(panels, ref, "Mặt + thành ngăn kéo", carcass_mat, inner_w - 26.0, 160.0, m.lower_drawers * 2, edge_sides=2)
                slide_total += m.lower_drawers
        else:
            # Base cabinet panels (skip carcass for open kneehole / standalone dishwasher)
            if m.module_type not in ("desk_kneehole", "dishwasher"):
                h_low = float(spec.lower_body_height_mm)
                _add_panel(panels, ref, "Hồi dưới (trái/phải)", carcass_mat, h_low, d_low, 2, edge_sides=1)
                _add_panel(panels, ref, "Đáy + Thanh giằng trên", carcass_mat, inner_w, d_low, 2, edge_sides=1)
                _add_panel(panels, ref, "Hậu dưới 9mm", "MDF_9_HAU", h_low - 16.0, inner_w + 14.0, 1, edge_sides=0)
                if spec.plinth_height_mm > 0:
                    _add_panel(panels, ref, "Chân đế mặt trước", carcass_mat, mw, spec.plinth_height_mm, 1, edge_sides=1)
                if m.lower_drawers > 0:
                    dh = (h_low - gap * (m.lower_drawers + 1)) / m.lower_drawers
                    _add_panel(panels, ref, "Mặt ngăn kéo dưới", door_mat, mw - gap, dh, m.lower_drawers, edge_sides=4)
                    slide_total += m.lower_drawers
                else:
                    n_doors = 2 if mw >= 650 else 1
                    dw = (mw - gap * (n_doors + 1)) / n_doors
                    _add_panel(panels, ref, "Cánh tủ dưới", door_mat, h_low - gap, dw, n_doors, edge_sides=4)
                    hinge_total += n_doors * 2
            elif m.module_type == "desk_kneehole":
                _add_panel(panels, ref, "Mặt bàn ván dày", door_mat, mw, spec.lower_depth_mm, 1, edge_sides=4)

            # Upper & Loft panels
            if m.zone == "base_and_upper" and spec.upper_height_mm > 0 and d_up >= 150:
                h_up = float(spec.upper_height_mm)
                _add_panel(panels, ref, "Hồi trên (trái/phải)", carcass_mat, h_up, d_up, 2, edge_sides=1)
                _add_panel(panels, ref, "Đáy + Nóc + Đợt trên", carcass_mat, inner_w, d_up, 3, edge_sides=1)
                _add_panel(panels, ref, "Hậu trên 9mm", "MDF_9_HAU", h_up - 16.0, inner_w + 14.0, 1, edge_sides=0)
                if not m.has_hood:
                    n_ud = 2 if (mw >= 650 and not m.upper_flip_up) else (2 if m.upper_flip_up else 1)
                    if m.upper_flip_up:
                        _add_panel(panels, ref, "Cánh lật giá bát", door_mat, mw - gap, (h_up - gap * 2) / 2.0, 2, edge_sides=4)
                        hinge_total += 4
                    else:
                        udw = (mw - gap * (n_ud + 1)) / n_ud
                        _add_panel(panels, ref, "Cánh tủ trên", door_mat, h_up - gap, udw, n_ud, edge_sides=4)
                        hinge_total += n_ud * 2

                if spec.loft_height_mm > 0:
                    h_lf = float(spec.loft_height_mm)
                    _add_panel(panels, ref, "Hồi tủ kho", carcass_mat, h_lf, d_up, 2, edge_sides=1)
                    _add_panel(panels, ref, "Đáy + Nóc kho", carcass_mat, inner_w, d_up, 2, edge_sides=1)
                    _add_panel(panels, ref, "Cánh tủ kho", door_mat, mw - gap, h_lf - gap, 1, edge_sides=4)
                    hinge_total += 2

        # Hardware item for this module
        if m.hardware_code:
            code_clean = m.hardware_code.strip().upper()
            unit_p = int(hw_rates.get(code_clean, 0))
            if unit_p == 0 and "LED" in code_clean:
                unit_p = int(round((mw / 1000.0) * hw_rates.get("LED_STRIP_PER_M", 280000)))
            elif unit_p == 0 and "SUỐT" in code_clean:
                unit_p = int(round((mw / 1000.0) * hw_rates.get("OVAL_ROD_PER_M", 190000)))
            hardware_items.append(
                {
                    "code": m.hardware_code,
                    "module": ref,
                    "spec": m.hardware_spec,
                    "qty": 1,
                    "unit_price_vnd": unit_p,
                    "subtotal_vnd": unit_p,
                }
            )

    # Standard hinges & slides
    if hinge_total > 0:
        hp = int(hw_rates.get("HINGE_SOFT_CLOSE", 65000))
        hardware_items.append(
            {
                "code": "BẢN LỀ GIẢM CHẤN",
                "module": "Toàn hệ tủ",
                "spec": "Bản lề inox 304 giảm chấn Hafele/Eurogold",
                "qty": hinge_total,
                "unit_price_vnd": hp,
                "subtotal_vnd": hinge_total * hp,
            }
        )
    if slide_total > 0:
        sp = int(hw_rates.get("SLIDE_SOFT_CLOSE", 185000))
        hardware_items.append(
            {
                "code": "RAY BI GIẢM CHẤN",
                "module": "Ngăn kéo",
                "spec": "Cặp ray bi 3 tầng giảm chấn",
                "qty": slide_total,
                "unit_price_vnd": sp,
                "subtotal_vnd": slide_total * sp,
            }
        )

    # Material area totals
    carcass_m2 = round(sum(p["area_m2"] for p in panels if p["material"] == carcass_mat), 2)
    door_m2 = round(sum(p["area_m2"] for p in panels if p["material"] == door_mat), 2)
    back_m2 = round(sum(p["area_m2"] for p in panels if p["material"] == "MDF_9_HAU"), 2)
    edge_m = round(sum(p["edge_m"] for p in panels), 1)
    total_main_sheets = int(math.ceil(((carcass_m2 + door_m2) * waste) / sheet_area))
    total_9_sheets = int(math.ceil((back_m2 * waste) / sheet_area)) if back_m2 > 0 else 0

    # Stone & glass linear meters (kitchen only, excluding full_height fridge/oven towers)
    stone_m = 0.0
    glass_m = 0.0
    if spec.category == "kitchen_cabinet":
        base_len_mm = sum(m.width_mm for m in spec.modules if m.zone != "full_height")
        stone_m = round(base_len_mm / 1000.0, 2)
        glass_m = round(sum(m.width_mm for m in spec.modules if m.zone == "base_and_upper") / 1000.0, 2)

    # Cost estimate (supports 17mm carcass + 17mm Melamine / 18mm Acrylic-Laminate doors, with legacy key fallback)
    carcass_rate = mat_rates.get("carcass_mdf_17_per_m2", mat_rates.get("carcass_mdf_18_per_m2", 320000))
    if door_surface == "acrylic":
        door_rate = mat_rates.get("door_acrylic_18_per_m2", mat_rates.get("door_melamine_18_per_m2", 620000))
    elif door_surface == "laminate":
        door_rate = mat_rates.get("door_laminate_18_per_m2", mat_rates.get("door_melamine_18_per_m2", 520000))
    else:
        door_rate = mat_rates.get("door_melamine_17_per_m2", mat_rates.get("door_melamine_18_per_m2", 380000))

    materials_vnd = int(
        round(
            carcass_m2 * waste * carcass_rate
            + door_m2 * waste * door_rate
            + back_m2 * waste * mat_rates.get("back_mdf_9_per_m2", 180000)
            + edge_m * mat_rates.get("edge_banding_per_m", 12000)
        )
    )
    stone_glass_vnd = int(
        round(
            stone_m * mat_rates.get("countertop_stone_per_m", 1650000)
            + glass_m * mat_rates.get("backsplash_glass_per_m", 950000)
        )
    )
    hardware_vnd = sum(int(h["subtotal_vnd"]) for h in hardware_items)
    labor_vnd = int(round((carcass_m2 + door_m2) * mat_rates.get("cnc_labor_and_install_per_m2", 240000)))
    grand_total_vnd = materials_vnd + stone_glass_vnd + hardware_vnd + labor_vnd

    return {
        "title": spec.title,
        "category": spec.category,
        "layout_shape": spec.layout_shape,
        "board_spec": {
            "carcass_mm": carcass_mm,
            "door_mm": door_mm,
            "door_surface": door_surface,
            "door_gap_mm": gap,
        },
        "panel_count": sum(p["qty"] for p in panels),
        "panels": panels,
        "hardware": hardware_items,
        "totals": {
            "carcass_m2": carcass_m2,
            "door_m2": door_m2,
            "back_m2": back_m2,
            "edge_banding_m": edge_m,
            "sheets_main": total_main_sheets,
            "sheets_18mm": total_main_sheets,
            "sheets_9mm": total_9_sheets,
            "stone_linear_m": stone_m,
            "glass_linear_m": glass_m,
        },
        "estimate_vnd": {
            "materials_vnd": materials_vnd,
            "stone_glass_vnd": stone_glass_vnd,
            "hardware_vnd": hardware_vnd,
            "labor_vnd": labor_vnd,
            "grand_total_vnd": grand_total_vnd,
            "pricing_note": cfg.get("note", "Đơn giá cấu hình tại config/pricing_config.json"),
        },
    }


def export_bom_csv(bom: dict[str, Any], csv_path: str | Path) -> str:
    """Export CNC Cutlist + Hardware BOM + Cost Estimate as UTF-8-SIG CSV (Excel-native Vietnamese)."""
    out = Path(csv_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["BẢNG BÓC TÁCH CNC & DỰ TOÁN SƠ BỘ", bom["title"]])
        w.writerow(["Hạng mục", bom["category"], "Kiểu bố trí", bom["layout_shape"]])
        w.writerow([])

        w.writerow(["1. BẢNG CẮT VÁN CNC (CUTLIST)"])
        w.writerow(["Khoang", "Chi tiết", "Vật liệu", "Dài (mm)", "Rộng (mm)", "SL", "Diện tích (m2)", "Chỉ dán cạnh (m)"])
        for p in bom["panels"]:
            w.writerow([p["module"], p["part"], p["material"], p["length_mm"], p["width_mm"], p["qty"], p["area_m2"], p["edge_m"]])

        w.writerow([])
        w.writerow(["2. BẢNG KÊ PHỤ KIỆN"])
        w.writerow(["Mã phụ kiện", "Khoang", "Mô tả", "SL", "Đơn giá (VND)", "Thành tiền (VND)"])
        for h in bom["hardware"]:
            w.writerow([h["code"], h["module"], h["spec"], h["qty"], h["unit_price_vnd"], h["subtotal_vnd"]])

        t = bom["totals"]
        e = bom["estimate_vnd"]
        bs = bom.get("board_spec", {"carcass_mm": 17, "door_mm": 17, "door_surface": "melamine"})
        c_mm = bs.get("carcass_mm", 17)
        d_mm = bs.get("door_mm", 17)
        d_surf = str(bs.get("door_surface", "melamine")).capitalize()
        w.writerow([])
        w.writerow(["3. TỔNG HỢP VẬT TƯ & DỰ TOÁN SƠ BỘ"])
        w.writerow([f"Ván thùng {c_mm}mm (m2)", t["carcass_m2"], f"Số tấm ván chính {c_mm}/{d_mm}mm (1220×2440, hao hụt 12%)", t.get("sheets_main", t["sheets_18mm"])])
        w.writerow([f"Ván cánh {d_surf} {d_mm}mm (m2)", t["door_m2"], "Số tấm hậu 9mm (1220×2440)", t["sheets_9mm"]])
        w.writerow(["Ván hậu 9mm (m2)", t["back_m2"], "Tổng chỉ dán cạnh (m)", t["edge_banding_m"]])
        if t["stone_linear_m"] > 0:
            w.writerow(["Đá mặt bếp (md)", t["stone_linear_m"], "Kính ốp bếp (md)", t["glass_linear_m"]])
        w.writerow(["Tiền ván & chỉ (VND)", e["materials_vnd"]])
        if e["stone_glass_vnd"] > 0:
            w.writerow(["Tiền đá & kính (VND)", e["stone_glass_vnd"]])
        w.writerow(["Tiền phụ kiện dự kiến (VND)", e["hardware_vnd"]])
        w.writerow(["Công CNC & lắp đặt (VND)", e["labor_vnd"]])
        w.writerow(["TỔNG DỰ TOÁN SƠ BỘ (VND)", e["grand_total_vnd"]])
        w.writerow(["Ghi chú", e["pricing_note"]])
    return str(out)


def format_bom_telegram_summary(bom: dict[str, Any]) -> str:
    """Compact Vietnamese summary of BOM & preliminary cost estimate for Telegram."""
    t = bom["totals"]
    e = bom["estimate_vnd"]
    bs = bom.get("board_spec", {"carcass_mm": 17, "door_mm": 17, "door_surface": "melamine"})
    c_mm = bs.get("carcass_mm", 17)
    d_mm = bs.get("door_mm", 17)
    d_surf = str(bs.get("door_surface", "melamine")).capitalize()
    fmt = lambda v: f"{int(v):,}".replace(",", ".")
    lines = [
        f"🧾 **BÓC TÁCH CNC & DỰ TOÁN SƠ BỘ** ({bom['panel_count']} chi tiết ván)",
        f"• Ván thùng {c_mm}mm ({t['carcass_m2']}m²) + cánh {d_surf} {d_mm}mm ({t['door_m2']}m²) (~**{t.get('sheets_main', t['sheets_18mm'])} tấm** 1220×2440) | Hậu 9mm: {t['back_m2']}m² ({t['sheets_9mm']} tấm)",
        f"• Chỉ dán cạnh: ~{t['edge_banding_m']} md" + (f" | Đá: {t['stone_linear_m']} md | Kính: {t['glass_linear_m']} md" if t["stone_linear_m"] > 0 else ""),
        f"• Dự toán sơ bộ: **~{fmt(e['grand_total_vnd'])} đ** (Ván/chỉ {fmt(e['materials_vnd'])}đ + Phụ kiện {fmt(e['hardware_vnd'])}đ + Công CNC {fmt(e['labor_vnd'])}đ" + (f" + Đá/kính {fmt(e['stone_glass_vnd'])}đ" if e["stone_glass_vnd"] > 0 else "") + ")",
        "_(Đơn giá đọc từ `config/pricing_config.json` — anh tự chỉnh theo xưởng mình)_",
    ]
    return "\n".join(lines)
