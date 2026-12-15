"""Architectural 4-View Shop Drawing Engine (Bản vẽ Bổ Kỹ thuật CNC).

Generates publication-grade 4-view technical shop drawings (PNG + PDF):
  1. MẶT ĐỨNG (Front Elevation with full horizontal & vertical dimension chains)
  2. MẶT CẮT A-A (Section A-A — e.g. Sink / Hanging Zone)
  3. MẶT CẮT B-B (Section B-B — e.g. Hob & Hood / Drawer Zone)
  4. MẶT BẰNG (Plan View aligned directly under Front Elevation)
  5. CHÚ THÍCH PHỤ KIỆN (Eurogold / Hafele / Blum) & KIỂM TOÁN CỘNG DỒN

Also converts any approved ShopDrawingSpec directly into exact millimeter
SketchUp 2023 parametric cabinet/wall-panel payloads.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent


class ShopModule(BaseModel):
    index: int
    label: str
    width_mm: float = Field(..., gt=0)
    zone: Literal["full_height", "base_and_upper", "base_only", "wall_panel"] = "base_and_upper"
    lower_detail: str = ""
    upper_detail: str = ""
    hardware_code: str = ""
    hardware_spec: str = ""


class ShopDrawingSpec(BaseModel):
    title: str
    subtitle: str = ""
    category: Literal["kitchen_cabinet", "wardrobe", "tv_console", "wall_panel", "study_desk"] = "kitchen_cabinet"
    overall_width_mm: float = Field(..., gt=0)
    overall_height_mm: float = Field(2700.0, gt=0)
    lower_depth_mm: float = 600.0
    carcass_depth_mm: float = 580.0
    upper_depth_mm: float = 350.0
    plinth_height_mm: float = 100.0
    plinth_recess_mm: float = 60.0
    lower_body_height_mm: float = 740.0
    countertop_thickness_mm: float = 20.0
    backsplash_height_mm: float = 600.0
    upper_height_mm: float = 940.0
    loft_height_mm: float = 400.0
    board_thickness_mm: float = 18.0
    door_gap_mm: float = 2.5
    modules: list[ShopModule] = Field(default_factory=list)
    section_aa_title: str = "2 • MẶT CẮT A-A"
    section_aa_notes: list[str] = Field(default_factory=list)
    section_bb_title: str = "3 • MẶT CẮT B-B"
    section_bb_notes: list[str] = Field(default_factory=list)
    construction_note: str = "Hồi tủ ván 18 hai bên mỗi khoang • cánh phủ ngoài, khe cánh 2-3mm • cánh tay móc âm vát 45°, không tay nắm"
    electrical_note: str = "Ổ cắm mặt đá cao ~1.100mm; điện chờ bếp/hút mùi/lọc nước trong khoang"
    open_decisions: list[str] = Field(default_factory=list)


def verify_shop_drawing_math(spec: ShopDrawingSpec, tolerance_mm: float = 1.0) -> dict[str, Any]:
    """Verify exact horizontal & vertical millimeter stack-up before rendering or 3D build."""
    errors: list[str] = []
    if not spec.modules:
        errors.append("Chưa có khoang/module nào trong Bản vẽ Bổ Kỹ thuật.")
        return {"ok": False, "errors": errors, "sum_width_mm": 0.0}

    sum_w = sum(m.width_mm for m in spec.modules)
    if abs(sum_w - spec.overall_width_mm) > tolerance_mm:
        errors.append(
            f"Sai lệch cộng dồn chiều ngang: tổng các khoang = {sum_w:.1f}mm != tổng phủ bì {spec.overall_width_mm:.1f}mm."
        )

    if spec.category == "kitchen_cabinet":
        sum_h = (
            spec.plinth_height_mm
            + spec.lower_body_height_mm
            + spec.countertop_thickness_mm
            + spec.backsplash_height_mm
            + spec.upper_height_mm
            + spec.loft_height_mm
        )
        if abs(sum_h - spec.overall_height_mm) > tolerance_mm:
            errors.append(
                f"Sai lệch cộng dồn chiều cao tủ bếp: {sum_h:.1f}mm != tổng cao {spec.overall_height_mm:.1f}mm."
            )

    expr = "+".join(str(int(m.width_mm)) for m in spec.modules) + f" = {int(sum_w)}"
    return {"ok": len(errors) == 0, "errors": errors, "sum_width_mm": sum_w, "width_equation": expr}


def build_default_kitchen_4000_spec(width_mm: float = 4000.0, height_mm: float = 2800.0) -> ShopDrawingSpec:
    """Create a production-ready kitchen ShopDrawingSpec scaled proportionally if width != 4000."""
    scale = width_mm / 4000.0
    widths = [round(w * scale / 10.0) * 10.0 for w in (850, 300, 800, 350, 700, 700, 300)]
    widths[-1] += round(width_mm - sum(widths), 1)
    loft_h = max(0.0, height_mm - (100 + 740 + 20 + 600 + 940))

    return ShopDrawingSpec(
        title=f"BẢN VẼ BỔ KỸ THUẬT TỦ BẾP DÀI {int(width_mm):,} × CAO {int(height_mm):,}".replace(",", "."),
        subtitle=(
            f"Mặt đá 860 • khoảng giữa 600 • tủ trên 940 • tủ kho {int(loft_h)} • "
            "cánh tay móc âm, không tay nắm • chưa khóa cắt"
        ),
        category="kitchen_cabinet",
        overall_width_mm=width_mm,
        overall_height_mm=height_mm,
        loft_height_mm=loft_h,
        modules=[
            ShopModule(index=1, label="TỦ LẠNH", width_mm=widths[0], zone="full_height", lower_detail="TỦ LẠNH", upper_detail="KHO TRÊN TỦ LẠNH\nsâu 650 • hở >=100"),
            ShopModule(index=2, label="GẠO", width_mm=widths[1], zone="base_and_upper", lower_detail="GẠO", upper_detail="KHO", hardware_code="EGA300", hardware_spec="260x390x480"),
            ShopModule(index=3, label="CHẬU 2 HỐ", width_mm=widths[2], zone="base_and_upper", lower_detail="CHẬU 2 HỐ", upper_detail="CÁNH LẬT 612+308\nGIÁ BÁT EPV9080", hardware_code="EPV9080", hardware_spec="763x265x546 • pittong"),
            ShopModule(index=4, label="DAO THỚT", width_mm=widths[3], zone="base_and_upper", lower_detail="THỚT", upper_detail="TỦ TRÊN", hardware_code="EP35", hardware_spec="310x475x455 — sát chậu"),
            ShopModule(index=5, label="XOONG NỒI", width_mm=widths[4], zone="base_and_upper", lower_detail="NGĂN ĐŨA 150\nXOONG / XOONG", upper_detail="TỦ TRÊN", hardware_code="EPV6070", hardware_spec="W664x490 • đo lọt >=664"),
            ShopModule(index=6, label="BẾP TỪ", width_mm=widths[5], zone="base_and_upper", lower_detail="NGĂN NÓNG\nBẾP TỪ", upper_detail="HÚT MÙI 700\nđáy 1.510", hardware_code="BẾP 700", hardware_spec="mặt bếp 680-730 • hút 700"),
            ShopModule(index=7, label="GIA VỊ", width_mm=widths[6], zone="base_and_upper", lower_detail="GIA VỊ", upper_detail="TỦ TRÊN", hardware_code="EP30B", hardware_spec="260x475x465 — cạnh bếp"),
        ],
        section_aa_title="2 • MẶT CẮT A-A QUA CHẬU",
        section_aa_notes=["KHO 400 sâu 350", "GIÁ BÁT EPV9080", "CHẬU 2 HỐ + XI PHÔNG", "LỌC NƯỚC + THÙNG RÁC", "CHÂN 100 • thụt 60"],
        section_bb_title="3 • MẶT CẮT B-B QUA BẾP",
        section_bb_notes=["ỐNG HÚT MÙI", "HÚT MÙI đáy 1.510 • cách bếp 650", "BẾP TỪ • khoét theo hãng", "NGĂN NÓNG • hở gió >=50", "KHOANG DƯỚI BẾP điện chờ"],
        open_decisions=["Mã tủ lạnh / hướng mở", "Trần / dầm thực tế", "Ván 17 hay 18mm theo xưởng", "Máy rửa bát / lò nướng (nếu có)"],
    )


def render_shop_drawing_sheet(
    spec: ShopDrawingSpec,
    png_path: str | Path,
    pdf_path: Optional[str | Path] = None,
) -> dict[str, str]:
    """Render a crisp 4-view architectural Shop Drawing sheet (PNG + optional PDF)."""
    png_out = Path(png_path)
    png_out.parent.mkdir(parents=True, exist_ok=True)

    plt.rcParams["font.sans-serif"] = ["Arial", "DejaVu Sans"]
    fig = plt.figure(figsize=(16, 11.2), dpi=180, facecolor="#F5F3EC")

    # Header Banner
    ax_hdr = fig.add_axes([0.02, 0.92, 0.96, 0.065])
    ax_hdr.set_facecolor("#1E3A5F")
    ax_hdr.set_xticks([])
    ax_hdr.set_yticks([])
    for sp in ax_hdr.spines.values():
        sp.set_visible(False)
    ax_hdr.text(0.5, 0.64, spec.title, color="white", fontsize=14, fontweight="bold", ha="center", va="center")
    ax_hdr.text(0.5, 0.24, spec.subtitle, color="#D6E4F0", fontsize=8.8, ha="center", va="center")
    ax_hdr.text(0.985, 0.64, f"{datetime.now().strftime('%d/%m/%Y')} • mm", color="#CBD5E1", fontsize=8.5, ha="right", va="center")

    W = spec.overall_width_mm
    H = spec.overall_height_mm
    base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
    upper_bot = base_top + spec.backsplash_height_mm
    upper_top = upper_bot + spec.upper_height_mm

    # 1. MẶT ĐỨNG (Top-Left)
    ax_el = fig.add_axes([0.055, 0.40, 0.50, 0.48], facecolor="#FBF9F4")
    ax_el.set_xlim(-350, W + 120)
    ax_el.set_ylim(-360, H + 180)
    ax_el.set_aspect("equal")
    ax_el.axis("off")
    ax_el.text(0, H + 80, "1 • MẶT ĐỨNG", fontsize=11, fontweight="bold", color="#1E3A5F")

    x_cur = 0.0
    for m in spec.modules:
        mw = m.width_mm
        if m.zone == "full_height":
            ax_el.add_patch(patches.Rectangle((x_cur, 0), mw, H, facecolor="#E8DBC8", edgecolor="#334155", linewidth=1.2))
            ax_el.add_patch(patches.Rectangle((x_cur + 40, 0), mw - 80, min(1950, H - 500), facecolor="#CBD5E1", edgecolor="#475569", linewidth=1.0))
            ax_el.text(x_cur + mw / 2, 950, f"{m.index} • {m.label}\n{int(mw)}", ha="center", va="center", fontsize=8, fontweight="bold", color="#1E293B")
            if m.upper_detail:
                ax_el.text(x_cur + mw / 2, H - 300, m.upper_detail, ha="center", va="center", fontsize=7, color="#334155")
        else:
            # Plinth
            ax_el.add_patch(patches.Rectangle((x_cur, 0), mw, spec.plinth_height_mm, facecolor="#334155", edgecolor="#1E293B", linewidth=0.8))
            # Lower cabinet
            ax_el.add_patch(patches.Rectangle((x_cur, spec.plinth_height_mm), mw, spec.lower_body_height_mm, facecolor="#E9DEC9", edgecolor="#475569", linewidth=1.0))
            # Countertop
            ax_el.add_patch(patches.Rectangle((x_cur, spec.plinth_height_mm + spec.lower_body_height_mm), mw, spec.countertop_thickness_mm, facecolor="#475569", edgecolor="#1E293B", linewidth=0.8))
            ax_el.text(x_cur + mw / 2, spec.plinth_height_mm + spec.lower_body_height_mm / 2, f"{m.index} • {m.lower_detail or m.label}\n{int(mw)}", ha="center", va="center", fontsize=7.3, fontweight="bold", color="#1E293B")

            if m.zone == "base_and_upper":
                # Backsplash
                ax_el.add_patch(patches.Rectangle((x_cur, base_top), mw, spec.backsplash_height_mm, facecolor="#EEF6F9", edgecolor="#CBD5E1", linewidth=0.6))
                # Upper cabinet
                ax_el.add_patch(patches.Rectangle((x_cur, upper_bot), mw, spec.upper_height_mm, facecolor="#E8DBC8", edgecolor="#475569", linewidth=1.0))
                if m.upper_detail:
                    ax_el.text(x_cur + mw / 2, upper_bot + spec.upper_height_mm / 2, m.upper_detail, ha="center", va="center", fontsize=6.8, color="#1E3A5F", fontweight="bold")
                # Loft cabinet
                if spec.loft_height_mm > 0:
                    ax_el.add_patch(patches.Rectangle((x_cur, upper_top), mw, spec.loft_height_mm, facecolor="#DFCBB0", edgecolor="#475569", linewidth=1.0))
                    ax_el.text(x_cur + mw / 2, upper_top + spec.loft_height_mm / 2, f"KHO {int(spec.loft_height_mm)}", ha="center", va="center", fontsize=6.5, color="#334155")

        # Horizontal dim tick
        ax_el.plot([x_cur, x_cur + mw], [-110, -110], color="#475569", linewidth=0.8)
        ax_el.text(x_cur + mw / 2, -165, f"{int(mw)}", ha="center", va="center", fontsize=7.5, color="#1E293B")
        x_cur += mw

    # Total width & height dimension lines
    ax_el.plot([0, W], [-260, -260], color="#1E3A5F", linewidth=1.2)
    ax_el.text(W / 2, -315, f"TỔNG {int(W):,}".replace(",", "."), ha="center", va="center", fontsize=9.5, fontweight="bold", color="#1E3A5F")
    ax_el.plot([-180, -180], [0, H], color="#1E3A5F", linewidth=1.2)
    ax_el.text(-260, H / 2, f"{int(H):,}".replace(",", "."), ha="center", va="center", rotation=90, fontsize=9, fontweight="bold", color="#1E3A5F")
    for z_val, lbl in [(spec.plinth_height_mm / 2, f"{int(spec.plinth_height_mm)}"), (base_top / 2, f"{int(spec.lower_body_height_mm)}"), (base_top + spec.backsplash_height_mm / 2, f"{int(spec.backsplash_height_mm)}"), (upper_bot + spec.upper_height_mm / 2, f"{int(spec.upper_height_mm)}")]:
        ax_el.text(-80, z_val, lbl, ha="center", va="center", fontsize=7, color="#475569")

    # Helper to draw Sections A-A & B-B
    def _draw_section(ax, title_txt: str, notes: list[str], highlight_color: str) -> None:
        ax.set_xlim(-120, 1250)
        ax.set_ylim(-360, H + 180)
        ax.set_aspect("equal")
        ax.axis("off")
        ax.text(0, H + 80, title_txt, fontsize=10, fontweight="bold", color="#1E3A5F")
        # Back wall hatch line
        ax.plot([0, 0], [0, H], color="#334155", linewidth=2.2)
        # Plinth recessed
        ax.add_patch(patches.Rectangle((0, 0), spec.carcass_depth_mm - spec.plinth_recess_mm, spec.plinth_height_mm, facecolor="#334155", edgecolor="#1E293B"))
        # Lower body
        ax.add_patch(patches.Rectangle((0, spec.plinth_height_mm), spec.carcass_depth_mm, spec.lower_body_height_mm, facecolor=highlight_color, edgecolor="#334155", linewidth=1.1))
        # Countertop
        ax.add_patch(patches.Rectangle((0, spec.plinth_height_mm + spec.lower_body_height_mm), spec.lower_depth_mm, spec.countertop_thickness_mm, facecolor="#475569", edgecolor="#1E293B"))
        # Upper & loft
        ax.add_patch(patches.Rectangle((0, upper_bot), spec.upper_depth_mm, spec.upper_height_mm, facecolor="#E8DBC8", edgecolor="#334155", linewidth=1.1))
        if spec.loft_height_mm > 0:
            ax.add_patch(patches.Rectangle((0, upper_top), spec.upper_depth_mm, spec.loft_height_mm, facecolor="#DFCBB0", edgecolor="#334155", linewidth=1.1))
        # Depth dimensions
        ax.text(spec.upper_depth_mm / 2, -90, f"TRÊN {int(spec.upper_depth_mm)}", ha="center", fontsize=7.5, color="#334155")
        ax.text(spec.carcass_depth_mm / 2, -180, f"THÙNG {int(spec.carcass_depth_mm)}", ha="center", fontsize=7.5, color="#334155")
        ax.text(spec.lower_depth_mm / 2, -270, f"PHỦ BÌ {int(spec.lower_depth_mm)}", ha="center", fontsize=8, fontweight="bold", color="#1E3A5F")
        # Callout annotations
        y_step = H - 220
        for line in notes[:6]:
            ax.text(spec.lower_depth_mm + 45, y_step, f"• {line}", fontsize=7.2, color="#1E293B", va="center")
            y_step -= 420

    ax_aa = fig.add_axes([0.58, 0.40, 0.19, 0.48], facecolor="#FBF9F4")
    _draw_section(ax_aa, spec.section_aa_title, spec.section_aa_notes, "#DCEEF2")

    ax_bb = fig.add_axes([0.79, 0.40, 0.19, 0.48], facecolor="#FBF9F4")
    _draw_section(ax_bb, spec.section_bb_title, spec.section_bb_notes, "#F2E9DC")

    # 4. MẶT BẰNG (Bottom-Left — aligned with Elevation!)
    ax_pl = fig.add_axes([0.055, 0.06, 0.50, 0.28], facecolor="#FBF9F4")
    ax_pl.set_xlim(-350, W + 120)
    ax_pl.set_ylim(-350, spec.lower_depth_mm + 260)
    ax_pl.set_aspect("equal")
    ax_pl.axis("off")
    ax_pl.text(0, spec.lower_depth_mm + 140, "4 • MẶT BẰNG (chiếu thẳng hàng với Mặt đứng • nét đứt = tủ trên)", fontsize=10, fontweight="bold", color="#1E3A5F")

    x_cur = 0.0
    for m in spec.modules:
        mw = m.width_mm
        d_cur = spec.lower_depth_mm + 120 if m.zone == "full_height" else spec.lower_depth_mm
        ax_pl.add_patch(patches.Rectangle((x_cur, 0), mw, d_cur, facecolor="#F5EFE6", edgecolor="#334155", linewidth=1.1))
        if m.zone == "base_and_upper":
            ax_pl.add_patch(patches.Rectangle((x_cur, d_cur - spec.upper_depth_mm), mw, spec.upper_depth_mm, facecolor="none", edgecolor="#64748B", linewidth=0.9, linestyle="--"))
        ax_pl.text(x_cur + mw / 2, d_cur / 2, f"{m.index}\n{m.label}\n{int(mw)}", ha="center", va="center", fontsize=7.2, fontweight="bold", color="#1E293B")
        x_cur += mw
    ax_pl.text(0, -190, spec.construction_note, fontsize=7.5, color="#334155")

    # 5. CHÚ THÍCH PHỤ KIỆN & KIỂM TOÁN CỘNG DỒN (Bottom-Right)
    ax_tb = fig.add_axes([0.58, 0.05, 0.40, 0.31], facecolor="#FFFFFF")
    ax_tb.set_xticks([])
    ax_tb.set_yticks([])
    for sp in ax_tb.spines.values():
        sp.set_edgecolor("#1E3A5F")
        sp.set_linewidth(1.2)
    math_check = verify_shop_drawing_math(spec)
    lines = ["CHÚ THÍCH PHỤ KIỆN (EUROGOLD / HAFELE / BLUM)", ""]
    for m in spec.modules:
        if m.hardware_code or m.hardware_spec:
            lines.append(f"{m.index}. {m.label} ({int(m.width_mm)}): {m.hardware_code} — {m.hardware_spec}")
    lines.append("")
    lines.append(f"ĐIỆN: {spec.electrical_note}")
    if spec.open_decisions:
        lines.append("CHỜ CHỐT: " + " • ".join(spec.open_decisions))
    lines.append(f"CỘNG DỒN: {math_check['width_equation']} mm ({'ĐẠT' if math_check['ok'] else 'LỆCH!'})")
    ax_tb.text(0.03, 0.94, "\n".join(lines), va="top", ha="left", fontsize=8.0, color="#1E293B", linespacing=1.45)

    fig.savefig(str(png_out), dpi=180)
    result = {"png_path": str(png_out)}
    if pdf_path:
        pdf_out = Path(pdf_path)
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(pdf_out))
        result["pdf_path"] = str(pdf_out)
    plt.close(fig)
    return result


def shop_spec_to_sketchup_payload(spec: ShopDrawingSpec) -> dict[str, Any]:
    """Convert an approved 4-view ShopDrawingSpec into exact millimeter SketchUp 3D modules."""
    items = []
    x_cur = 0.0
    base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
    upper_bot = base_top + spec.backsplash_height_mm
    upper_top = upper_bot + spec.upper_height_mm

    for m in spec.modules:
        mw = m.width_mm
        if m.zone == "full_height":
            items.append(
                {
                    "name": f"M{m.index}_{m.label}",
                    "category": "wardrobe",
                    "build_type": "parametric_ruby",
                    "width_mm": mw,
                    "depth_mm": spec.lower_depth_mm,
                    "height_mm": spec.overall_height_mm,
                    "x_mm": x_cur,
                    "y_mm": 0.0,
                    "z_mm": 0.0,
                    "tag": f"02_Cabinetry_{spec.category}",
                }
            )
        else:
            items.append(
                {
                    "name": f"M{m.index}_Lower_{m.label}",
                    "category": spec.category,
                    "build_type": "parametric_ruby",
                    "width_mm": mw,
                    "depth_mm": spec.lower_depth_mm,
                    "height_mm": base_top,
                    "x_mm": x_cur,
                    "y_mm": 0.0,
                    "z_mm": 0.0,
                    "plinth_height_mm": spec.plinth_height_mm,
                    "tag": f"02_Cabinetry_{spec.category}",
                }
            )
            if m.zone == "base_and_upper":
                items.append(
                    {
                        "name": f"M{m.index}_Upper_{m.label}",
                        "category": spec.category,
                        "build_type": "parametric_ruby",
                        "width_mm": mw,
                        "depth_mm": spec.upper_depth_mm,
                        "height_mm": spec.upper_height_mm + spec.loft_height_mm,
                        "x_mm": x_cur,
                        "y_mm": spec.lower_depth_mm - spec.upper_depth_mm,
                        "z_mm": upper_bot,
                        "plinth_height_mm": 0.0,
                        "tag": f"02_Cabinetry_{spec.category}",
                    }
                )
        x_cur += mw

    return {
        "operation_name": f"Antigravity ShopDrawing Build ({spec.title[:40]})",
        "walls": [],
        "items": items,
    }
