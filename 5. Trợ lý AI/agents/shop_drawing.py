"""Architectural 4-View Shop Drawing & Color-Coded Zoning Engine (Mẫu 1 & Mẫu 2).

Generates two publication-grade vector HTML/SVG drawings (exported to high-DPI PNG + Vector PDF
via native headless Chromium/Edge, with Matplotlib fallback):

  - MẪU 2 (`render_concept_zoning_sheet`): Color-coded conceptual zoning layout (Sơ đồ phân khu
    màu sắc trực quan, đánh số khoang 1..N + bảng chú thích phụ kiện) for rapid discussion & v1→v2→v3
    iteration with Boss on Telegram.
  - MẪU 1 (`render_shop_drawing_sheet`): Full 4-view architectural CNC shop drawing
    (1. Mặt đứng, 2. Mặt cắt A-A, 3. Mặt cắt B-B, 4. Mặt bằng thẳng hàng chiếu, 5. Chú thích phụ kiện
    & kiểm toán cộng dồn) emitted automatically once Boss approves the concept.

Also provides deterministic engineering/ergonomics auditing (`audit_shop_drawing_engineering`)
and exact-millimeter SketchUp 2023 parametric payload conversion (`shop_spec_to_sketchup_payload`).
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

BASE_DIR = Path(__file__).resolve().parent.parent

# Pastel zoning palette matching Reference Image 2 (Mẫu 2)
CONCEPT_PALETTE: tuple[str, ...] = (
    "#A6CEF2",  # 1: Sky blue (Tủ lạnh)
    "#FBD98C",  # 2: Warm amber (Thùng gạo)
    "#8EE2CA",  # 3: Mint teal (Chậu rửa)
    "#CEB5F8",  # 4: Soft lavender (Dao thớt)
    "#FDB996",  # 5: Warm peach (Xoong nồi)
    "#FC9DA7",  # 6: Coral pink (Bếp từ)
    "#C3EC99",  # 7: Fresh lime (Gia vị)
    "#9ADCF4",  # 8: Cyan (Máy rửa bát / phụ)
    "#F7C8E0",  # 9: Rose
    "#E5D4A1",  # 10: Sand
)


def _fmt_mm(val: float) -> str:
    """Format millimeter number with Vietnamese thousands dot (e.g. 4000 -> '4.000')."""
    iv = int(round(val))
    return f"{iv:,}".replace(",", ".")


def _esc(text: Any) -> str:
    return html.escape(str(text or ""), quote=True)


def _infer_module_type(label: str, lower_detail: str = "", upper_detail: str = "", zone: str = "") -> str:
    blob = f"{label} {lower_detail} {upper_detail}".lower()
    if any(k in blob for k in ("tủ lạnh", "tu lanh", "fridge", "lạnh")):
        return "fridge"
    if any(k in blob for k in ("gạo", "gao", "rice")):
        return "rice"
    if any(k in blob for k in ("chậu", "chau", "sink", "rửa chén", "giá bát", "gia bat")):
        return "sink"
    if any(k in blob for k in ("rửa bát", "rua bat", "dishwasher", "mrb")):
        return "dishwasher"
    if any(k in blob for k in ("dao", "thớt", "thot", "knife")):
        return "prep_knife"
    if any(k in blob for k in ("xoong", "nồi", "noi", "pots", "ngăn đũa")):
        return "pots_drawers"
    if any(k in blob for k in ("bếp từ", "bep tu", "bếp", "cooktop", "hob", "hút mùi", "hut mui")):
        return "cooktop"
    if any(k in blob for k in ("gia vị", "gia vi", "vị", "spice")):
        return "spice"
    if any(k in blob for k in ("lò nướng", "lo nuong", "vi sóng", "oven")):
        return "oven_tower"
    if zone == "full_height":
        return "tall_pantry"
    return "generic"


class ShopModule(BaseModel):
    index: int
    label: str
    width_mm: float = Field(..., gt=0)
    zone: Literal["full_height", "base_and_upper", "base_only", "wall_panel"] = "base_and_upper"
    module_type: str = "generic"
    lower_detail: str = ""
    upper_detail: str = ""
    hardware_code: str = ""
    hardware_spec: str = ""
    appliance_note: str = ""
    color_hex: str = ""
    lower_drawers: int = 0
    upper_flip_up: bool = False
    has_hood: bool = False
    has_sink: bool = False
    has_cooktop: bool = False

    @model_validator(mode="after")
    def _auto_populate_semantic_flags(self) -> "ShopModule":
        if not self.module_type or self.module_type == "generic":
            self.module_type = _infer_module_type(
                self.label, self.lower_detail, self.upper_detail, self.zone
            )
        if self.module_type == "sink":
            self.has_sink = True
            if "lật" in self.upper_detail.lower() or "giá bát" in self.upper_detail.lower() or not self.upper_detail:
                self.upper_flip_up = True
        elif self.module_type == "cooktop":
            self.has_cooktop = True
            self.has_hood = True
        elif self.module_type == "pots_drawers" and self.lower_drawers == 0:
            self.lower_drawers = 3
        if not self.color_hex:
            self.color_hex = CONCEPT_PALETTE[(max(self.index, 1) - 1) % len(CONCEPT_PALETTE)]
        return self


class ShopWing(BaseModel):
    """Represents one wall wing (or island) in multi-wall L / U / L+Island layouts."""
    wing_id: str = "A"
    label: str = "NHÁNH A"
    length_mm: float = Field(..., gt=0)
    depth_mm: float = 600.0
    corner_dead_mm: float = 0.0
    modules: list[ShopModule] = Field(default_factory=list)


class ShopDrawingSpec(BaseModel):
    title: str
    subtitle: str = ""
    category: Literal["kitchen_cabinet", "wardrobe", "tv_console", "wall_panel", "study_desk"] = "kitchen_cabinet"
    layout_shape: Literal["I", "L", "U", "L_island"] = "I"
    wings: list[ShopWing] = Field(default_factory=list)
    version: int = 1
    template_id: str = ""
    overall_width_mm: float = Field(..., gt=0)
    overall_height_mm: float = Field(2800.0, gt=0)
    lower_depth_mm: float = 600.0
    carcass_depth_mm: float = 580.0
    upper_depth_mm: float = 350.0
    fridge_depth_mm: float = 720.0
    plinth_height_mm: float = 100.0
    plinth_recess_mm: float = 60.0
    lower_body_height_mm: float = 740.0
    countertop_thickness_mm: float = 20.0
    backsplash_height_mm: float = 600.0
    upper_height_mm: float = 940.0
    loft_height_mm: float = 400.0
    hood_bottom_mm: float = 1510.0
    board_thickness_mm: float = 17.0
    door_thickness_mm: float = 17.0
    door_surface: Literal["melamine", "acrylic", "laminate"] = "melamine"
    door_gap_mm: float = 2.0
    prep_zone_mm: Optional[float] = None
    modules: list[ShopModule] = Field(default_factory=list)
    section_aa_title: str = "2 · MẶT CẮT A-A QUA CHẬU"
    section_aa_notes: list[str] = Field(default_factory=list)
    section_bb_title: str = "3 · MẶT CẮT B-B QUA BẾP"
    section_bb_notes: list[str] = Field(default_factory=list)
    construction_note: str = (
        "Hồi tủ ván 18 hai bên mỗi khoang · cánh phủ ngoài, khe cánh 2-3 · "
        "cánh tay móc âm vát 45°, khe móc 25, không tay nắm"
    )
    electrical_note: str = "ổ mặt đá tầm ~1.100: đoạn sơ chế + phải bếp"
    open_decisions: list[str] = Field(default_factory=list)
    render_style_overrides: dict[str, Any] = Field(default_factory=dict)


def compute_prep_zone_mm(spec: ShopDrawingSpec) -> Optional[float]:
    """Compute counter prep zone width strictly between sink module and cooktop module."""
    if spec.prep_zone_mm is not None:
        return float(spec.prep_zone_mm)
    sink_idx = next((i for i, m in enumerate(spec.modules) if m.has_sink or m.module_type == "sink"), None)
    hob_idx = next((i for i, m in enumerate(spec.modules) if m.has_cooktop or m.module_type == "cooktop"), None)
    if sink_idx is None or hob_idx is None or sink_idx == hob_idx:
        return None
    lo, hi = min(sink_idx, hob_idx), max(sink_idx, hob_idx)
    return round(sum(m.width_mm for m in spec.modules[lo + 1 : hi]), 1)


def verify_shop_drawing_math(spec: ShopDrawingSpec, tolerance_mm: float = 1.0) -> dict[str, Any]:
    """Verify exact horizontal & vertical millimeter stack-up (single-wall & multi-wing L/U/Island)."""
    errors: list[str] = []
    if not spec.modules:
        errors.append("Chưa có khoang/module nào trong Bản vẽ Bổ Kỹ thuật.")
        return {"ok": False, "errors": errors, "sum_width_mm": 0.0, "width_equation": ""}

    if spec.wings:
        wing_eqs: list[str] = []
        total_w = 0.0
        for w in spec.wings:
            ws = sum(m.width_mm for m in w.modules)
            total_w += ws
            if abs(ws - w.length_mm) > tolerance_mm:
                errors.append(
                    f"Sai lệch cộng dồn {w.label}: tổng khoang = {ws:.1f}mm != dài nhánh {w.length_mm:.1f}mm."
                )
            wing_eqs.append(
                f"{w.wing_id}: " + "+".join(str(int(round(m.width_mm))) for m in w.modules) + f"={int(round(ws))}"
            )
        sum_w = total_w
        if abs(sum_w - spec.overall_width_mm) > tolerance_mm:
            errors.append(
                f"Sai lệch tổng chiều dài các nhánh = {sum_w:.1f}mm != tổng phủ bì {spec.overall_width_mm:.1f}mm."
            )
        expr = " | ".join(wing_eqs) + f" (Tổng {int(round(sum_w))})"
    else:
        sum_w = sum(m.width_mm for m in spec.modules)
        if abs(sum_w - spec.overall_width_mm) > tolerance_mm:
            errors.append(
                f"Sai lệch cộng dồn chiều ngang: tổng các khoang = {sum_w:.1f}mm != tổng phủ bì {spec.overall_width_mm:.1f}mm."
            )
        expr = "+".join(str(int(round(m.width_mm))) for m in spec.modules) + f" = {int(round(sum_w))}"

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

    prep = compute_prep_zone_mm(spec)
    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "sum_width_mm": sum_w,
        "width_equation": expr,
        "prep_zone_mm": prep,
    }


def audit_shop_drawing_engineering(spec: ShopDrawingSpec) -> dict[str, Any]:
    """Comprehensive deterministic CNC & Vietnamese kitchen ergonomics audit (used by MAI & LAN)."""
    math_res = verify_shop_drawing_math(spec)
    errors: list[str] = list(math_res["errors"])
    warnings: list[str] = []

    if spec.board_thickness_mm not in (17.0, 17.5, 18.0, 25.0):
        warnings.append(f"Độ dày ván {spec.board_thickness_mm}mm khác chuẩn xưởng VN (17/18mm).")
    if not (1.5 <= spec.door_gap_mm <= 4.0):
        errors.append(f"Khe hở cánh {spec.door_gap_mm}mm không hợp lệ (chuẩn CNC 2-3mm).")

    if spec.category == "kitchen_cabinet":
        base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
        if not (800 <= base_top <= 900):
            warnings.append(f"Cao độ mặt đá {int(base_top)}mm ngoài dải công thái học VN (810-860mm).")
        if spec.plinth_height_mm < 70 or spec.plinth_height_mm > 130:
            warnings.append(f"Chân tủ {int(spec.plinth_height_mm)}mm ngoài chuẩn (80-120mm).")
        if spec.plinth_recess_mm < 40 or spec.plinth_recess_mm > 100:
            warnings.append(f"Chân thụt {int(spec.plinth_recess_mm)}mm nên giữ 50-70mm để không vướng mũi chân.")
        if spec.carcass_depth_mm >= spec.lower_depth_mm:
            errors.append(
                f"Thùng dưới sâu {int(spec.carcass_depth_mm)}mm phải nhỏ hơn mặt đá {int(spec.lower_depth_mm)}mm (thường 580 vs 600mm)."
            )
        hood_gap = spec.hood_bottom_mm - base_top
        if hood_gap < 600:
            errors.append(
                f"Khoảng cách mặt bếp tới đáy hút mùi = {int(hood_gap)}mm < tối thiểu 600mm (khuyến nghị 650-750mm)."
            )
        prep = compute_prep_zone_mm(spec)
        if prep is not None and prep < 600:
            warnings.append(f"Đoạn đá sơ chế giữa chậu và bếp chỉ {int(prep)}mm (nên ≥ 600-1.050mm).")

        # Check hardware internal clearance against module width - 2 * board_thickness
        for m in spec.modules:
            inner_w = m.width_mm - 2 * spec.board_thickness_mm
            if m.module_type == "sink" and m.width_mm < 700:
                warnings.append(f"Khoang chậu {int(m.width_mm)}mm nhỏ hơn chuẩn chậu 2 hố (≥ 750-800mm).")
            if m.module_type == "cooktop" and m.width_mm < 650:
                warnings.append(f"Khoang bếp từ {int(m.width_mm)}mm nhỏ hơn chuẩn bếp đôi (≥ 700mm).")
            if m.module_type == "dishwasher" and m.width_mm < 600:
                errors.append(f"Khoang máy rửa bát {int(m.width_mm)}mm < 600mm (không lọt máy tiêu chuẩn 600mm).")
            if m.hardware_code.upper() == "EPV9080" and inner_w < 760:
                errors.append(f"Giá bát EPV9080 cần lọt lòng ≥ 763mm nhưng khoang {int(m.width_mm)}mm chỉ lọt {int(inner_w)}mm.")
            if m.hardware_code.upper() == "EPV6070" and inner_w < 660:
                errors.append(f"Giá xoong EPV6070 cần lọt lòng ≥ 664mm nhưng khoang {int(m.width_mm)}mm chỉ lọt {int(inner_w)}mm.")

    elif spec.category == "wardrobe":
        if spec.lower_depth_mm < 550:
            errors.append(f"Tủ áo sâu {int(spec.lower_depth_mm)}mm < 550mm (sẽ vướng mắc áo; chuẩn 580-600mm).")
        for m in spec.modules:
            if m.width_mm > 1200:
                warnings.append(f"Khoang tủ áo {int(m.width_mm)}mm quá rộng (nên chia khoang 750-1.000mm để mỗi cánh mở ≤ 500mm).")
    elif spec.category == "tv_console":
        if spec.lower_depth_mm < 320 or spec.lower_depth_mm > 500:
            warnings.append(f"Kệ TV sâu {int(spec.lower_depth_mm)}mm ngoài dải chuẩn phòng khách (350-450mm).")
    elif spec.category == "study_desk":
        desk_h = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
        if not (720 <= desk_h <= 770):
            warnings.append(f"Chiều cao mặt bàn {int(desk_h)}mm ngoài chuẩn công thái học (720-760mm).")
        if spec.lower_depth_mm < 550:
            warnings.append(f"Mặt bàn sâu {int(spec.lower_depth_mm)}mm hơi nông (chuẩn làm việc ≥ 600mm).")

    if not spec.open_decisions:
        warnings.append("Chưa tách bạch Mục mở chờ anh chốt (mã tủ lạnh, trần/dầm, máy rửa bát/lò).")

    score = 100 - len(errors) * 20 - len(warnings) * 5
    return {
        "ok": len(errors) == 0,
        "score": max(0, score),
        "errors": errors,
        "warnings": warnings,
        "math": math_res,
    }


def build_default_kitchen_4000_spec(width_mm: float = 4000.0, height_mm: float = 2800.0) -> ShopDrawingSpec:
    """Create the Golden Reference Kitchen 4.000 × 2.800 ShopDrawingSpec (scales cleanly if resized)."""
    scale = width_mm / 4000.0
    widths = [round(w * scale / 10.0) * 10.0 for w in (850, 300, 800, 350, 700, 700, 300)]
    widths[-1] += round(width_mm - sum(widths), 1)
    loft_h = max(0.0, height_mm - (100 + 740 + 20 + 600 + 940))

    return ShopDrawingSpec(
        title=f"BẢN VẼ BỔ KỸ THUẬT TỦ BẾP DÀI {_fmt_mm(width_mm)} × CAO {_fmt_mm(height_mm)}",
        subtitle=(
            f"Mặt đá 860 · khoảng giữa 600 · tủ trên 940 · tủ kho {int(loft_h)} · "
            "cánh tay móc âm, không tay nắm · chưa khóa cắt"
        ),
        category="kitchen_cabinet",
        template_id="golden_kitchen_4000_v1",
        overall_width_mm=width_mm,
        overall_height_mm=height_mm,
        loft_height_mm=loft_h,
        modules=[
            ShopModule(
                index=1,
                label="TỦ LẠNH",
                width_mm=widths[0],
                zone="full_height",
                module_type="fridge",
                lower_detail="TỦ LẠNH",
                upper_detail="KHO TRÊN TỦ LẠNH\nsâu 650 · hở ≥100",
                appliance_note="máy rộng ≤714, sâu cả tay nắm ≤670 — chờ chốt mã + hướng mở",
            ),
            ShopModule(
                index=2,
                label="GẠO",
                width_mm=widths[1],
                zone="base_and_upper",
                module_type="rice",
                lower_detail="GẠO",
                upper_detail="",
                hardware_code="EGA300",
                hardware_spec="260×390×480",
            ),
            ShopModule(
                index=3,
                label="CHẬU 2 HỐ",
                width_mm=widths[2],
                zone="base_and_upper",
                module_type="sink",
                lower_detail="CHẬU 2 HỐ",
                upper_detail="CÁNH LẬT ↑ 612+308\nGIÁ BÁT EPV9080\n763×265×546 · pittong",
                hardware_code="EPV9080",
                hardware_spec="giá bát EPV9080 763×265×546 · cánh chia ngang lật ↑ 612+308, pittong; dưới chậu: lọc nước + thùng rác, chừa xi phông",
                upper_flip_up=True,
                has_sink=True,
            ),
            ShopModule(
                index=4,
                label="DAO THỚT",
                width_mm=widths[3],
                zone="base_and_upper",
                module_type="prep_knife",
                lower_detail="THỚT",
                upper_detail="",
                hardware_code="EP35",
                hardware_spec="310×475×455 — sát chậu (anh chốt)",
            ),
            ShopModule(
                index=5,
                label="XOONG NỒI",
                width_mm=widths[4],
                zone="base_and_upper",
                module_type="pots_drawers",
                lower_detail="NGĂN ĐŨA 150\nXOONG\nXOONG",
                upper_detail="",
                hardware_code="EPV6070",
                hardware_spec="EPV6070 W664×490 · ngăn đũa 150 · đo lọt ≥664",
                lower_drawers=3,
            ),
            ShopModule(
                index=6,
                label="BẾP TỪ",
                width_mm=widths[5],
                zone="base_and_upper",
                module_type="cooktop",
                lower_detail="NGĂN NÓNG\nBẾP TỪ",
                upper_detail="HÚT MÙI 700\nđáy 1.510",
                hardware_code="BẾP 700",
                hardware_spec="mặt bếp 680-730 · hút 700 đáy 1.510, nẹp 50",
                has_cooktop=True,
                has_hood=True,
            ),
            ShopModule(
                index=7,
                label="GIA VỊ",
                width_mm=widths[6],
                zone="base_and_upper",
                module_type="spice",
                lower_detail="VỊ",
                upper_detail="",
                hardware_code="EP30B",
                hardware_spec="260×475×465 — cạnh bếp",
            ),
        ],
        section_aa_title="2 · MẶT CẮT A-A QUA CHẬU",
        section_aa_notes=[
            "KHO 400 sâu 350",
            "GIÁ BÁT EPV9080",
            "CÁNH LẬT ↑ chia ngang 612+308 pittong",
            "CHẬU 2 HỐ + XI PHÔNG",
            "LỌC NƯỚC + THÙNG RÁC",
            "CHÂN 100 · thụt 60",
        ],
        section_bb_title="3 · MẶT CẮT B-B QUA BẾP",
        section_bb_notes=[
            "ỐNG HÚT",
            "HÚT MÙI đáy 1.510 · cách bếp 650",
            "BẾP TỪ · khoét theo hãng",
            "NGĂN NÓNG · hở gió ≥50",
            "KHOANG DƯỚI BẾP điện chờ trong khoang",
            "CHÂN 100 · thụt 60",
        ],
        open_decisions=[
            "mã tủ lạnh/hướng mở",
            "trần/dầm",
            "máy rửa bát/lò/vi sóng",
        ],
    )


# ---------------------------------------------------------------------------
# Headless Browser Vector Export Engine (Edge / Chrome -> 2x PNG + Vector PDF)
# ---------------------------------------------------------------------------

def _find_headless_browser() -> Optional[str]:
    """Locate Microsoft Edge or Google Chrome for crisp vector HTML/SVG rendering."""
    env_bin = os.getenv("SHOP_DRAWING_BROWSER", "").strip()
    if env_bin and Path(env_bin).exists():
        return env_bin
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    for cmd in ("msedge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def _render_html_via_browser(
    html_content: str,
    png_path: Path,
    pdf_path: Optional[Path],
    width_px: int,
    height_px: int,
    scale_factor: float = 2.0,
) -> bool:
    """Render self-contained HTML+SVG to high-DPI PNG and optional Vector PDF via headless Edge/Chrome."""
    browser = _find_headless_browser()
    if not browser:
        return False

    png_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path:
        pdf_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="shop_svg_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        html_file = tmp_root / "sheet.html"
        html_file.write_text(html_content, encoding="utf-8")
        file_url = html_file.as_uri()
        profile_dir = tmp_root / "profile"

        common_flags = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-extensions",
            "--disable-dev-shm-usage",
            "--allow-file-access-from-files",
            "--hide-scrollbars",
            f"--user-data-dir={profile_dir}",
        ]

        # 1. High-DPI PNG screenshot (render to temp file then replace atomically so Edge always overwrites cleanly)
        tmp_png = tmp_root / "out.png"
        png_cmd = common_flags + [
            f"--window-size={width_px},{height_px}",
            f"--force-device-scale-factor={scale_factor}",
            f"--screenshot={tmp_png.resolve()}",
            file_url,
        ]
        try:
            res_png = subprocess.run(
                png_cmd,
                capture_output=True,
                timeout=35,
                check=False,
            )
            if res_png.returncode != 0 or not tmp_png.exists() or tmp_png.stat().st_size < 5_000:
                # Retry with legacy --headless flag for older Chromium builds
                png_cmd[1] = "--headless"
                subprocess.run(png_cmd, capture_output=True, timeout=35, check=False)
        except Exception:
            return False

        if not tmp_png.exists() or tmp_png.stat().st_size < 5_000:
            return False
        shutil.copyfile(tmp_png, png_path)

        # 2. Vector PDF (optional)
        if pdf_path:
            tmp_pdf = tmp_root / "out.pdf"
            pdf_cmd = common_flags + [
                "--no-pdf-header-footer",
                "--print-to-pdf-no-header",
                f"--print-to-pdf={tmp_pdf.resolve()}",
                file_url,
            ]
            try:
                res_pdf = subprocess.run(
                    pdf_cmd,
                    capture_output=True,
                    timeout=35,
                    check=False,
                )
                if res_pdf.returncode != 0 or not tmp_pdf.exists() or tmp_pdf.stat().st_size < 2_000:
                    pdf_cmd[1] = "--headless"
                    subprocess.run(pdf_cmd, capture_output=True, timeout=35, check=False)
                if tmp_pdf.exists() and tmp_pdf.stat().st_size >= 2_000:
                    shutil.copyfile(tmp_pdf, pdf_path)
            except Exception:
                pass

    return png_path.exists() and png_path.stat().st_size >= 5_000


# ---------------------------------------------------------------------------
# MẪU 1 — Architectural 4-View Technical Shop Drawing (HTML + SVG)
# ---------------------------------------------------------------------------

def build_technical_4view_html(spec: ShopDrawingSpec) -> str:
    """Build crisp publication-grade 4-view architectural SVG/HTML sheet matching Reference Image 1."""
    math_check = verify_shop_drawing_math(spec)
    prep_mm = math_check.get("prep_zone_mm")
    W = max(spec.overall_width_mm, 600.0)
    H = max(spec.overall_height_mm, 1200.0)
    base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
    upper_bot = base_top + spec.backsplash_height_mm
    upper_top = upper_bot + spec.upper_height_mm

    # Coordinate mapping for View 1 (Elevation) & View 4 (Plan) — shared X axis so they align 1:1!
    # Elevation SVG viewport: 900 x 560
    elev_ox = 118.0
    elev_right_pad = 36.0
    elev_w_px = 730.0
    elev_top_y = 48.0
    elev_h_px = 420.0
    # Uniform scale (mm -> px) preserving true architectural aspect ratio
    s_el = min(elev_w_px / W, elev_h_px / H)
    draw_w = W * s_el
    draw_h = H * s_el
    # Center horizontally inside left column
    x0 = elev_ox + (elev_w_px - draw_w) * 0.25
    y_floor = elev_top_y + draw_h

    def ex(mm_x: float) -> float:
        return x0 + mm_x * s_el

    def ey(mm_z: float) -> float:
        return y_floor - mm_z * s_el

    # --- Build Elevation SVG elements ---
    el_parts: list[str] = []
    # Subtle wall background behind elevation
    el_parts.append(
        f'<rect x="{x0:.1f}" y="{ey(H):.1f}" width="{draw_w:.1f}" height="{draw_h:.1f}" '
        'fill="#F8F5EE" stroke="#94A3B8" stroke-width="0.6"/>'
    )

    x_cur = 0.0
    boundary_xs: list[float] = [x0]
    for m in spec.modules:
        mw = m.width_mm
        px = ex(x_cur)
        pw = mw * s_el
        cx = px + pw / 2.0
        boundary_xs.append(px + pw)

        if m.zone == "full_height":
            # Full-height housing (e.g. Fridge bay or Tall Pantry)
            el_parts.append(
                f'<rect x="{px:.1f}" y="{ey(H):.1f}" width="{pw:.1f}" height="{draw_h:.1f}" '
                'fill="#E8DCC7" stroke="#2D3E50" stroke-width="1.3"/>'
            )
            if m.module_type == "fridge":
                # Loft above fridge
                fridge_h = min(1920.0, H - 550.0)
                loft_y = ey(H)
                loft_h_px = (H - fridge_h - 100.0) * s_el
                el_parts.append(
                    f'<line x1="{px:.1f}" y1="{ey(fridge_h + 100):.1f}" x2="{px + pw:.1f}" y2="{ey(fridge_h + 100):.1f}" '
                    'stroke="#475569" stroke-width="1.0"/>'
                )
                # Side-by-side fridge body
                gap_px = max(6.0, 45.0 * s_el)
                fx = px + gap_px
                fw = pw - 2 * gap_px
                fy = ey(fridge_h)
                fh = fridge_h * s_el
                el_parts.append(
                    f'<rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" rx="2" '
                    'fill="#CFDCE6" stroke="#475569" stroke-width="1.2"/>'
                )
                # Center door split + vertical handles
                el_parts.append(
                    f'<line x1="{cx:.1f}" y1="{fy:.1f}" x2="{cx:.1f}" y2="{y_floor:.1f}" stroke="#64748B" stroke-width="1.0"/>'
                )
                h_top = fy + fh * 0.22
                h_bot = fy + fh * 0.56
                el_parts.append(
                    f'<line x1="{cx - 4.5:.1f}" y1="{h_top:.1f}" x2="{cx - 4.5:.1f}" y2="{h_bot:.1f}" stroke="#334155" stroke-width="2.2" stroke-linecap="round"/>'
                    f'<line x1="{cx + 4.5:.1f}" y1="{h_top:.1f}" x2="{cx + 4.5:.1f}" y2="{h_bot:.1f}" stroke="#334155" stroke-width="2.2" stroke-linecap="round"/>'
                )
                # Labels
                el_parts.append(
                    f'<text x="{cx:.1f}" y="{loft_y + loft_h_px * 0.45:.1f}" text-anchor="middle" class="lbl-sm-bold">KHO TRÊN TỦ LẠNH</text>'
                    f'<text x="{cx:.1f}" y="{loft_y + loft_h_px * 0.64:.1f}" text-anchor="middle" class="lbl-xs">sâu 650 · hở ≥100</text>'
                    f'<text x="{cx:.1f}" y="{ey(380):.1f}" text-anchor="middle" class="lbl-mod">{m.index} · {_esc(m.label)} {int(mw)}</text>'
                )
            elif m.module_type in ("wardrobe_hang_long", "wardrobe_hang_double", "wardrobe_drawers"):
                # Wardrobe module: plinth + main cabinet + loft + interior dotted symbols
                pl_h = spec.plinth_height_mm * s_el
                lf_h = spec.loft_height_mm * s_el
                main_top_y = ey(H - spec.loft_height_mm)
                main_bot_y = ey(spec.plinth_height_mm)
                main_h_px = main_bot_y - main_top_y
                # Plinth
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{main_bot_y:.1f}" width="{pw:.1f}" height="{pl_h:.1f}" fill="#3D4652" stroke="#1E293B" stroke-width="0.9"/>'
                )
                # Loft
                if lf_h > 0:
                    el_parts.append(
                        f'<rect x="{px:.1f}" y="{ey(H):.1f}" width="{pw:.1f}" height="{lf_h:.1f}" fill="#DFCEB4" stroke="#334155" stroke-width="1.15"/>'
                        f'<line x1="{cx:.1f}" y1="{ey(H):.1f}" x2="{cx:.1f}" y2="{main_top_y:.1f}" stroke="#64748B" stroke-width="0.8"/>'
                        f'<text x="{cx:.1f}" y="{ey(H) + lf_h * 0.56:.1f}" text-anchor="middle" class="lbl-sm-bold">KHO {int(spec.loft_height_mm)}</text>'
                    )
                # Double door center split + handles
                el_parts.append(
                    f'<line x1="{cx:.1f}" y1="{main_top_y:.1f}" x2="{cx:.1f}" y2="{main_bot_y:.1f}" stroke="#475569" stroke-width="0.9"/>'
                    f'<line x1="{cx - 4:.1f}" y1="{main_top_y + main_h_px * 0.42:.1f}" x2="{cx - 4:.1f}" y2="{main_top_y + main_h_px * 0.60:.1f}" stroke="#334155" stroke-width="2.0" stroke-linecap="round"/>'
                    f'<line x1="{cx + 4:.1f}" y1="{main_top_y + main_h_px * 0.42:.1f}" x2="{cx + 4:.1f}" y2="{main_top_y + main_h_px * 0.60:.1f}" stroke="#334155" stroke-width="2.0" stroke-linecap="round"/>'
                )
                # Interior dashed symbols
                if m.module_type == "wardrobe_hang_long":
                    rod_y = main_top_y + main_h_px * 0.14
                    el_parts.append(
                        f'<line x1="{px + 8:.1f}" y1="{rod_y:.1f}" x2="{px + pw - 8:.1f}" y2="{rod_y:.1f}" stroke="#2A6F7B" stroke-width="2.0" stroke-dasharray="5,2"/>'
                        f'<line x1="{px + 6:.1f}" y1="{main_top_y + main_h_px * 0.78:.1f}" x2="{px + pw - 6:.1f}" y2="{main_top_y + main_h_px * 0.78:.1f}" stroke="#64748B" stroke-width="1.0" stroke-dasharray="4,3"/>'
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.44:.1f}" text-anchor="middle" class="lbl-mod">{m.index} · TREO DÀI</text>'
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.56:.1f}" text-anchor="middle" class="lbl-xs">suốt treo 1.450</text>'
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.90:.1f}" text-anchor="middle" class="lbl-xs-bold">HỘC GẤP</text>'
                    )
                elif m.module_type == "wardrobe_hang_double":
                    r1 = main_top_y + main_h_px * 0.12
                    mid_sh = main_top_y + main_h_px * 0.50
                    r2 = main_top_y + main_h_px * 0.60
                    el_parts.append(
                        f'<line x1="{px + 8:.1f}" y1="{r1:.1f}" x2="{px + pw - 8:.1f}" y2="{r1:.1f}" stroke="#2A6F7B" stroke-width="2.0" stroke-dasharray="5,2"/>'
                        f'<line x1="{px + 6:.1f}" y1="{mid_sh:.1f}" x2="{px + pw - 6:.1f}" y2="{mid_sh:.1f}" stroke="#475569" stroke-width="1.1" stroke-dasharray="4,3"/>'
                        f'<line x1="{px + 8:.1f}" y1="{r2:.1f}" x2="{px + pw - 8:.1f}" y2="{r2:.1f}" stroke="#2A6F7B" stroke-width="2.0" stroke-dasharray="5,2"/>'
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.34:.1f}" text-anchor="middle" class="lbl-mod">{m.index} · TREO ÁO</text>'
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.80:.1f}" text-anchor="middle" class="lbl-mod">TREO QUẦN</text>'
                    )
                else:
                    # 3 shelves on top + 3 drawers below
                    for frac in (0.20, 0.38, 0.56):
                        yy = main_top_y + main_h_px * frac
                        el_parts.append(
                            f'<line x1="{px + 6:.1f}" y1="{yy:.1f}" x2="{px + pw - 6:.1f}" y2="{yy:.1f}" stroke="#64748B" stroke-width="1.0" stroke-dasharray="4,3"/>'
                        )
                    for d_i in range(3):
                        dy = main_top_y + main_h_px * (0.62 + d_i * 0.12)
                        el_parts.append(
                            f'<rect x="{px + 8:.1f}" y="{dy:.1f}" width="{pw - 16:.1f}" height="{main_h_px * 0.10:.1f}" fill="#F6EFE2" stroke="#475569" stroke-width="0.9" stroke-dasharray="3,2"/>'
                        )
                    el_parts.append(
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.30:.1f}" text-anchor="middle" class="lbl-mod">{m.index} · HỘC GẤP</text>'
                        f'<text x="{cx:.1f}" y="{main_top_y + main_h_px * 0.78:.1f}" text-anchor="middle" class="lbl-xs-bold">3 NGĂN KÉO ÂM</text>'
                    )
            elif m.module_type == "tv_fluted_panel":
                # Fluted wood slats (Lam sóng) + floating console extension + gold LED edge
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ey(H):.1f}" width="{pw:.1f}" height="{draw_h:.1f}" fill="#DEC8A8" stroke="#334155" stroke-width="1.1"/>'
                )
                n_slats = max(5, int(pw / 9))
                for si in range(1, n_slats):
                    sx_s = px + pw * si / n_slats
                    el_parts.append(f'<line x1="{sx_s:.1f}" y1="{ey(H):.1f}" x2="{sx_s:.1f}" y2="{ey(568):.1f}" stroke="#B0936E" stroke-width="0.8"/>')
                # Floating console section at bottom
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ey(568):.1f}" width="{pw:.1f}" height="{368 * s_el:.1f}" fill="#EFE5D2" stroke="#1E293B" stroke-width="1.2"/>'
                    f'<line x1="{px:.1f}" y1="{ey(200):.1f}" x2="{px + pw:.1f}" y2="{ey(200):.1f}" stroke="#EAB308" stroke-width="2.2"/>'
                    f'<text x="{cx:.1f}" y="{ey(1600):.1f}" text-anchor="middle" class="lbl-sm-bold">{m.index} · LAM SÓNG</text>'
                    f'<text x="{cx:.1f}" y="{ey(385):.1f}" text-anchor="middle" class="lbl-xs-bold">KỆ TREO</text>'
                )
            elif m.module_type == "bed_side_tab":
                # Vertical wood slats + floating bedside nightstand + switch/outlet at 650mm
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ey(H):.1f}" width="{pw:.1f}" height="{draw_h:.1f}" fill="#E1CEB2" stroke="#334155" stroke-width="1.1"/>'
                )
                n_slats = max(5, int(pw / 10))
                for si in range(1, n_slats):
                    sx_s = px + pw * si / n_slats
                    el_parts.append(f'<line x1="{sx_s:.1f}" y1="{ey(H):.1f}" x2="{sx_s:.1f}" y2="{y_floor:.1f}" stroke="#B89B75" stroke-width="0.7"/>')
                # Floating nightstand (height 200..500) + Outlet icon at 650
                el_parts.append(
                    f'<rect x="{px + 6:.1f}" y="{ey(500):.1f}" width="{pw - 12:.1f}" height="{300 * s_el:.1f}" fill="#F4ECDE" stroke="#1E293B" stroke-width="1.2"/>'
                    f'<rect x="{cx - 10:.1f}" y="{ey(690):.1f}" width="20" height="10" rx="1.5" fill="#FFFFFF" stroke="#1E3A5F" stroke-width="1.0"/>'
                    f'<text x="{cx:.1f}" y="{ey(740):.1f}" text-anchor="middle" class="lbl-xs-bold">Ổ + CT 650</text>'
                    f'<text x="{cx:.1f}" y="{ey(350):.1f}" text-anchor="middle" class="lbl-sm-bold">{m.index} · TAB TREO</text>'
                )
            elif m.module_type == "oven_tower":
                # Built-in Oven + Microwave tall tower
                el_parts.append(
                    f'<rect x="{px + 6:.1f}" y="{ey(1480):.1f}" width="{pw - 12:.1f}" height="{580 * s_el:.1f}" fill="#1F2937" stroke="#0F172A" stroke-width="1.1"/>'
                    f'<rect x="{px + 6:.1f}" y="{ey(1920):.1f}" width="{pw - 12:.1f}" height="{380 * s_el:.1f}" fill="#334155" stroke="#0F172A" stroke-width="1.0"/>'
                    f'<text x="{cx:.1f}" y="{ey(1190):.1f}" text-anchor="middle" fill="#FFFFFF" font-size="8.5" font-weight="700">LÒ NƯỚNG</text>'
                    f'<text x="{cx:.1f}" y="{ey(1730):.1f}" text-anchor="middle" fill="#FFFFFF" font-size="8.0" font-weight="700">VI SÓNG</text>'
                    f'<text x="{cx:.1f}" y="{ey(450):.1f}" text-anchor="middle" class="lbl-mod">{m.index} · TỦ LÒ</text>'
                )
            else:
                el_parts.append(
                    f'<text x="{cx:.1f}" y="{ey(H * 0.5):.1f}" text-anchor="middle" class="lbl-mod">{m.index} · {_esc(m.label)}</text>'
                    f'<text x="{cx:.1f}" y="{ey(H * 0.5) + 14:.1f}" text-anchor="middle" class="lbl-xs">{int(mw)}</text>'
                )
        else:
            # 1) Plinth (Chân tủ)
            el_parts.append(
                f'<rect x="{px:.1f}" y="{ey(spec.plinth_height_mm):.1f}" width="{pw:.1f}" height="{spec.plinth_height_mm * s_el:.1f}" '
                'fill="#3D4652" stroke="#1E293B" stroke-width="0.9"/>'
            )
            # 2) Lower Cabinet Body
            ly = ey(spec.plinth_height_mm + spec.lower_body_height_mm)
            lh = spec.lower_body_height_mm * s_el
            el_parts.append(
                f'<rect x="{px:.1f}" y="{ly:.1f}" width="{pw:.1f}" height="{lh:.1f}" '
                'fill="#ECE2CE" stroke="#334155" stroke-width="1.15"/>'
            )
            # Subtle inner door reveal line
            el_parts.append(
                f'<rect x="{px + 2.5:.1f}" y="{ly + 2.5:.1f}" width="{max(2.0, pw - 5):.1f}" height="{max(2.0, lh - 5):.1f}" '
                'fill="none" stroke="#B6A891" stroke-width="0.6"/>'
            )
            # Module-specific lower front graphics
            if m.module_type == "pots_drawers":
                d1 = 150.0 * s_el
                rem = (spec.lower_body_height_mm - 150.0) * s_el / 2.0
                df_s = "7.4" if pw < 76 else "9.6"
                el_parts.append(
                    f'<line x1="{px:.1f}" y1="{ly + d1:.1f}" x2="{px + pw:.1f}" y2="{ly + d1:.1f}" stroke="#475569" stroke-width="1.1"/>'
                    f'<line x1="{px:.1f}" y1="{ly + d1 + rem:.1f}" x2="{px + pw:.1f}" y2="{ly + d1 + rem:.1f}" stroke="#475569" stroke-width="1.1"/>'
                    f'<text x="{cx:.1f}" y="{ly + d1 * 0.62:.1f}" text-anchor="middle" font-size="{df_s}" font-weight="700" fill="#1E293B">{"ĐŨA 150" if pw < 76 else "NGĂN ĐŨA 150"}</text>'
                    f'<text x="{cx:.1f}" y="{ly + d1 + rem * 0.56:.1f}" text-anchor="middle" font-size="{df_s}" font-weight="700" fill="#1E293B">XOONG</text>'
                    f'<text x="{cx:.1f}" y="{ly + d1 + rem * 1.56:.1f}" text-anchor="middle" font-size="{df_s}" font-weight="700" fill="#1E293B">XOONG</text>'
                )
            elif m.lower_drawers >= 3:
                dh = lh / 3.0
                df_s = "7.8" if pw < 76 else "9.2"
                el_parts.append(
                    f'<line x1="{px:.1f}" y1="{ly + dh:.1f}" x2="{px + pw:.1f}" y2="{ly + dh:.1f}" stroke="#475569" stroke-width="1.0"/>'
                    f'<line x1="{px:.1f}" y1="{ly + 2 * dh:.1f}" x2="{px + pw:.1f}" y2="{ly + 2 * dh:.1f}" stroke="#475569" stroke-width="1.0"/>'
                    f'<text x="{cx:.1f}" y="{ly + dh * 0.56:.1f}" text-anchor="middle" font-size="{df_s}" font-weight="700" fill="#1E293B">NGĂN KÉO 1</text>'
                    f'<text x="{cx:.1f}" y="{ly + dh * 1.56:.1f}" text-anchor="middle" font-size="{df_s}" font-weight="700" fill="#1E293B">NGĂN KÉO 2</text>'
                    f'<text x="{cx:.1f}" y="{ly + dh * 2.56:.1f}" text-anchor="middle" font-size="{df_s}" font-weight="700" fill="#1E293B">NGĂN KÉO 3</text>'
                )
            elif m.module_type == "cooktop":
                d1 = 150.0 * s_el
                cf_s = "7.6" if pw < 76 else "10.5"
                el_parts.append(
                    f'<line x1="{px:.1f}" y1="{ly + d1:.1f}" x2="{px + pw:.1f}" y2="{ly + d1:.1f}" stroke="#475569" stroke-width="1.1"/>'
                    f'<line x1="{cx:.1f}" y1="{ly + d1:.1f}" x2="{cx:.1f}" y2="{ly + lh:.1f}" stroke="#94A3B8" stroke-width="0.7"/>'
                    f'<text x="{cx:.1f}" y="{ly + d1 * 0.62:.1f}" text-anchor="middle" font-size="{"7.4" if pw < 76 else "9.6"}" font-weight="700" fill="#1E293B">NGĂN NÓNG</text>'
                    f'<text x="{cx:.1f}" y="{ly + d1 + (lh - d1) * 0.46:.1f}" text-anchor="middle" font-size="{cf_s}" font-weight="800" fill="#1E293B">{m.index} · BẾP TỪ</text>'
                    f'<text x="{cx:.1f}" y="{ly + d1 + (lh - d1) * 0.68:.1f}" text-anchor="middle" class="lbl-num-green-sm">{int(mw)}</text>'
                )
            elif m.module_type == "sink":
                # Double door split under sink
                el_parts.append(
                    f'<line x1="{cx:.1f}" y1="{ly:.1f}" x2="{cx:.1f}" y2="{ly + lh:.1f}" stroke="#64748B" stroke-width="0.9"/>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.45:.1f}" text-anchor="middle" class="lbl-mod">{m.index} · {_esc(m.lower_detail or m.label)}</text>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.64:.1f}" text-anchor="middle" class="lbl-num-green">{int(mw)}</text>'
                )
            elif m.module_type == "tv_center_wall":
                # Floating TV console (3 compartments) + marble wall + 65" TV screen
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ey(H):.1f}" width="{pw:.1f}" height="{(H - 568) * s_el:.1f}" fill="#F3F5F7" stroke="#64748B" stroke-width="1.0"/>'
                    # Wall-mounted 65" TV centered at height 1100mm
                    f'<rect x="{cx - pw * 0.36:.1f}" y="{ey(1510):.1f}" width="{pw * 0.72:.1f}" height="{820 * s_el:.1f}" rx="3" fill="#1E293B" stroke="#0F172A" stroke-width="1.4"/>'
                    f'<text x="{cx:.1f}" y="{ey(1100):.1f}" text-anchor="middle" fill="#E2E8F0" font-size="11" font-weight="800">TV 65" (TÂM 1.100)</text>'
                    # Floating console
                    f'<rect x="{px:.1f}" y="{ey(568):.1f}" width="{pw:.1f}" height="{368 * s_el:.1f}" fill="#EFE5D2" stroke="#1E293B" stroke-width="1.2"/>'
                    f'<line x1="{px + pw / 3:.1f}" y1="{ey(568):.1f}" x2="{px + pw / 3:.1f}" y2="{ey(200):.1f}" stroke="#64748B" stroke-width="0.9"/>'
                    f'<line x1="{px + 2 * pw / 3:.1f}" y1="{ey(568):.1f}" x2="{px + 2 * pw / 3:.1f}" y2="{ey(200):.1f}" stroke="#64748B" stroke-width="0.9"/>'
                    f'<line x1="{px:.1f}" y1="{ey(200):.1f}" x2="{px + pw:.1f}" y2="{ey(200):.1f}" stroke="#EAB308" stroke-width="2.2"/>'
                    f'<text x="{cx:.1f}" y="{ey(385):.1f}" text-anchor="middle" class="lbl-mod">{m.index} · KỆ TV TREO {int(mw)}</text>'
                )
            elif m.module_type == "bed_headboard":
                # Padded vertical upholstery headboard + upper melamine wall + gold LED line
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ey(H):.1f}" width="{pw:.1f}" height="{(H - 1150) * s_el:.1f}" fill="#F3EFE6" stroke="#64748B" stroke-width="1.0"/>'
                    f'<line x1="{px:.1f}" y1="{ey(1150):.1f}" x2="{px + pw:.1f}" y2="{ey(1150):.1f}" stroke="#EAB308" stroke-width="2.6"/>'
                    f'<rect x="{px:.1f}" y="{ey(1150):.1f}" width="{pw:.1f}" height="{(1150 - 300) * s_el:.1f}" fill="#D6D3CE" stroke="#475569" stroke-width="1.2"/>'
                )
                for fi in range(1, 7):
                    fx = px + pw * fi / 7.0
                    el_parts.append(f'<line x1="{fx:.1f}" y1="{ey(1150):.1f}" x2="{fx:.1f}" y2="{ey(300):.1f}" stroke="#9CA3AF" stroke-width="0.8"/>')
                el_parts.append(
                    f'<text x="{cx:.1f}" y="{ey(1850):.1f}" text-anchor="middle" class="lbl-sm-bold">VÁCH MELAMINE + NẸP INOX</text>'
                    f'<text x="{cx:.1f}" y="{ey(740):.1f}" text-anchor="middle" class="lbl-mod">{m.index} · BỌC NỈ ĐẦU GIƯỜNG {int(mw)}</text>'
                )
            elif m.module_type == "desk_kneehole":
                # Open legroom under desk (750mm) + upper 3-tier bookshelf + LED
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ey(725):.1f}" width="{pw:.1f}" height="{725 * s_el:.1f}" fill="#FAF8F3" stroke="#94A3B8" stroke-width="0.9" stroke-dasharray="3,2"/>'
                    f'<text x="{cx:.1f}" y="{ey(380):.1f}" text-anchor="middle" class="lbl-mod">{m.index} · GẦM BÀN NGỒI {int(mw)}</text>'
                    f'<text x="{cx:.1f}" y="{ey(260):.1f}" text-anchor="middle" class="lbl-xs">cao mặt bàn 750 · sâu 600</text>'
                )
            elif m.module_type == "corner_dead":
                el_parts.append(
                    f'<rect x="{px + 3:.1f}" y="{ly + 3:.1f}" width="{pw - 6:.1f}" height="{lh - 6:.1f}" fill="#E2DDD3" stroke="#64748B" stroke-width="0.9" stroke-dasharray="4,2"/>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.46:.1f}" text-anchor="middle" class="lbl-sm-bold">{m.index} · GÓC L</text>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.64:.1f}" text-anchor="middle" class="lbl-xs">{int(mw)}</text>'
                )
            elif m.module_type == "dishwasher":
                # Dishwasher recessed panel + control strip
                dw_fs = "8.8" if pw < 105 else "10.5"
                el_parts.append(
                    f'<rect x="{px + 4:.1f}" y="{ly + 4:.1f}" width="{max(4.0, pw - 8):.1f}" height="{max(4.0, lh - 8):.1f}" '
                    'fill="#DDE5EC" stroke="#475569" stroke-width="0.9"/>'
                    f'<rect x="{px + 4:.1f}" y="{ly + 4:.1f}" width="{max(4.0, pw - 8):.1f}" height="12" fill="#334155"/>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.44:.1f}" text-anchor="middle" font-size="{dw_fs}" font-weight="800" fill="#1E293B">{m.index} · MÁY</text>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.58:.1f}" text-anchor="middle" font-size="{dw_fs}" font-weight="800" fill="#1E293B">RỬA BÁT</text>'
                    f'<text x="{cx:.1f}" y="{ly + lh * 0.74:.1f}" text-anchor="middle" class="lbl-num-green">{int(mw)}</text>'
                )
            else:
                short_lbl = (m.lower_detail or m.label).splitlines()[0]
                if pw < 78:
                    el_parts.append(
                        f'<text x="{cx:.1f}" y="{ly + lh * 0.34:.1f}" text-anchor="middle" font-size="8.6" font-weight="800" fill="#1E293B">{m.index}</text>'
                        f'<text x="{cx:.1f}" y="{ly + lh * 0.52:.1f}" text-anchor="middle" font-size="7.6" font-weight="800" fill="#1E293B">{_esc(short_lbl[:10])}</text>'
                        f'<text x="{cx:.1f}" y="{ly + lh * 0.70:.1f}" text-anchor="middle" font-size="8.8" font-weight="800" fill="#1F7A5A">{int(mw)}</text>'
                    )
                else:
                    el_parts.append(
                        f'<text x="{cx:.1f}" y="{ly + lh * 0.45:.1f}" text-anchor="middle" class="lbl-mod">{m.index} · {_esc(short_lbl)}</text>'
                        f'<text x="{cx:.1f}" y="{ly + lh * 0.64:.1f}" text-anchor="middle" class="lbl-num-green">{int(mw)}</text>'
                    )

            # 3) Countertop slab (Mặt đá 20mm)
            if spec.countertop_thickness_mm > 0 and m.module_type not in ("tv_center_wall", "bed_headboard"):
                ct_y = ey(base_top)
                ct_h = max(3.5, spec.countertop_thickness_mm * s_el)
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{ct_y:.1f}" width="{pw:.1f}" height="{ct_h:.1f}" '
                    'fill="#2F3E4E" stroke="#1E293B" stroke-width="0.8"/>'
                )

            # 4) Backsplash + Upper + Loft (skip for TV/Headboard full-wall modules which draw their own upper wall)
            if m.zone == "base_and_upper" and m.module_type not in ("tv_center_wall", "bed_headboard"):
                bs_y = ey(upper_bot)
                bs_h = spec.backsplash_height_mm * s_el
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{bs_y:.1f}" width="{pw:.1f}" height="{bs_h:.1f}" '
                    'fill="url(#glassGrad)" stroke="#CBD5E1" stroke-width="0.5"/>'
                )

                up_y = ey(upper_top)
                up_h = spec.upper_height_mm * s_el
                # Upper cabinet carcass
                el_parts.append(
                    f'<rect x="{px:.1f}" y="{up_y:.1f}" width="{pw:.1f}" height="{up_h:.1f}" '
                    'fill="#ECE1CD" stroke="#334155" stroke-width="1.15"/>'
                )

                # Loft cabinet (Tủ kho kịch trần)
                if spec.loft_height_mm > 0:
                    lf_y = ey(H)
                    lf_h = spec.loft_height_mm * s_el
                    el_parts.append(
                        f'<rect x="{px:.1f}" y="{lf_y:.1f}" width="{pw:.1f}" height="{lf_h:.1f}" '
                        'fill="#E2D1B7" stroke="#334155" stroke-width="1.15"/>'
                    )
                    if not m.has_hood:
                        loft_txt = f"KHO {int(spec.loft_height_mm)}" if pw >= 68 else f"{int(spec.loft_height_mm)}"
                        el_parts.append(
                            f'<text x="{cx:.1f}" y="{lf_y + lf_h * 0.56:.1f}" text-anchor="middle" class="lbl-sm-bold">{loft_txt}</text>'
                        )

                # Module-specific upper graphics
                if m.upper_flip_up or m.module_type == "sink":
                    # Flip-up horizontal split: top 308 + bottom 612 (proportional to upper_height_mm)
                    top_ratio = 308.0 / 920.0
                    split_y = up_y + up_h * top_ratio
                    el_parts.append(
                        f'<rect x="{px + 2:.1f}" y="{up_y + 2:.1f}" width="{pw - 4:.1f}" height="{up_h - 4:.1f}" '
                        'fill="#EDF6F5" stroke="#2A6F7B" stroke-width="1.0"/>'
                        f'<line x1="{px + 2:.1f}" y1="{split_y:.1f}" x2="{px + pw - 2:.1f}" y2="{split_y:.1f}" stroke="#2A6F7B" stroke-width="1.1"/>'
                        # Dashed flip-up chevron indicators
                        f'<polyline points="{px + 6:.1f},{split_y - 4:.1f} {cx:.1f},{up_y + 6:.1f} {px + pw - 6:.1f},{split_y - 4:.1f}" '
                        'fill="none" stroke="#64A6AD" stroke-width="0.9" stroke-dasharray="4,3"/>'
                        f'<polyline points="{px + 6:.1f},{up_y + up_h - 5:.1f} {cx:.1f},{split_y + 6:.1f} {px + pw - 6:.1f},{up_y + up_h - 5:.1f}" '
                        'fill="none" stroke="#64A6AD" stroke-width="0.9" stroke-dasharray="4,3"/>'
                        # Text labels
                        f'<text x="{cx:.1f}" y="{up_y + (split_y - up_y) * 0.56:.1f}" text-anchor="middle" class="lbl-teal">CÁNH LẬT ↑ 308</text>'
                        f'<text x="{cx:.1f}" y="{split_y + (up_y + up_h - split_y) * 0.42:.1f}" text-anchor="middle" class="lbl-teal">CÁNH LẬT ↑ 612</text>'
                        f'<text x="{cx:.1f}" y="{split_y + (up_y + up_h - split_y) * 0.62:.1f}" text-anchor="middle" class="lbl-sm-bold">GIÁ BÁT {_esc(m.hardware_code or "EPV9080")}</text>'
                        f'<text x="{cx:.1f}" y="{split_y + (up_y + up_h - split_y) * 0.80:.1f}" text-anchor="middle" class="lbl-xs">763×265×546 · pittong</text>'
                    )
                elif m.has_hood or m.module_type == "cooktop":
                    # Range hood chimney + trapezoidal canopy extending from loft down to hood_bottom_mm
                    hood_bot_y = ey(spec.hood_bottom_mm)
                    canopy_top_y = hood_bot_y - 260.0 * s_el
                    chimney_w = pw * 0.42
                    chimney_x = cx - chimney_w / 2.0
                    canopy_w = pw * 0.88
                    canopy_x = cx - canopy_w / 2.0
                    # Chimney shaft through loft & upper
                    el_parts.append(
                        f'<rect x="{chimney_x:.1f}" y="{ey(H):.1f}" width="{chimney_w:.1f}" height="{max(10.0, canopy_top_y - ey(H)):.1f}" '
                        'fill="url(#metalGrad)" stroke="#475569" stroke-width="1.0"/>'
                    )
                    # Trapezoid hood canopy
                    pts = (
                        f"{chimney_x:.1f},{canopy_top_y:.1f} "
                        f"{chimney_x + chimney_w:.1f},{canopy_top_y:.1f} "
                        f"{canopy_x + canopy_w:.1f},{hood_bot_y:.1f} "
                        f"{canopy_x:.1f},{hood_bot_y:.1f}"
                    )
                    el_parts.append(
                        f'<polygon points="{pts}" fill="url(#metalGrad)" stroke="#334155" stroke-width="1.2"/>'
                        f'<rect x="{canopy_x:.1f}" y="{hood_bot_y - 4:.1f}" width="{canopy_w:.1f}" height="4" fill="#64748B"/>'
                        f'<text x="{cx:.1f}" y="{ey(H) + (spec.loft_height_mm * s_el * 0.56 if spec.loft_height_mm > 0 else 18):.1f}" text-anchor="middle" class="lbl-xs-bold">ỐNG HÚT</text>'
                        f'<text x="{cx:.1f}" y="{hood_bot_y - 20:.1f}" text-anchor="middle" class="lbl-sm-bold">HÚT MÙI {int(mw)}</text>'
                        f'<text x="{cx:.1f}" y="{hood_bot_y - 8:.1f}" text-anchor="middle" class="lbl-xs">đáy {_fmt_mm(spec.hood_bottom_mm)}</text>'
                    )
                else:
                    # Standard upper cabinet door reveal
                    if pw > 70:
                        el_parts.append(
                            f'<line x1="{cx:.1f}" y1="{up_y:.1f}" x2="{cx:.1f}" y2="{up_y + up_h:.1f}" stroke="#94A3B8" stroke-width="0.7"/>'
                        )

        # Horizontal individual module dimension chain below elevation
        dim_y = y_floor + 24.0
        el_parts.append(
            f'<line x1="{px:.1f}" y1="{y_floor + 3:.1f}" x2="{px:.1f}" y2="{dim_y + 6:.1f}" stroke="#64748B" stroke-width="0.6"/>'
            f'<line x1="{px:.1f}" y1="{dim_y:.1f}" x2="{px + pw:.1f}" y2="{dim_y:.1f}" stroke="#334155" stroke-width="0.9"/>'
            f'<line x1="{px - 3:.1f}" y1="{dim_y + 3:.1f}" x2="{px + 3:.1f}" y2="{dim_y - 3:.1f}" stroke="#1E3A5F" stroke-width="1.0"/>'
            f'<text x="{cx:.1f}" y="{dim_y - 5:.1f}" text-anchor="middle" class="dim-txt">{int(mw)}</text>'
        )
        x_cur += mw

    # Closing right tick on horizontal dim chain
    x_end = ex(W)
    dim_y = y_floor + 24.0
    el_parts.append(
        f'<line x1="{x_end:.1f}" y1="{y_floor + 3:.1f}" x2="{x_end:.1f}" y2="{dim_y + 6:.1f}" stroke="#64748B" stroke-width="0.6"/>'
        f'<line x1="{x_end - 3:.1f}" y1="{dim_y + 3:.1f}" x2="{x_end + 3:.1f}" y2="{dim_y - 3:.1f}" stroke="#1E3A5F" stroke-width="1.0"/>'
    )
    # Countertop "ĐÁ 20" label at right edge (kitchen only)
    if spec.category == "kitchen_cabinet" and spec.countertop_thickness_mm > 0:
        el_parts.append(
            f'<text x="{x_end - 8:.1f}" y="{ey(base_top) - 5:.1f}" text-anchor="end" class="lbl-xs-bold">ĐÁ {int(spec.countertop_thickness_mm)}</text>'
        )

    # Total width dimension line
    tot_y = y_floor + 48.0
    el_parts.append(
        f'<line x1="{x0:.1f}" y1="{tot_y:.1f}" x2="{x_end:.1f}" y2="{tot_y:.1f}" stroke="#1E3A5F" stroke-width="1.3"/>'
        f'<line x1="{x0:.1f}" y1="{dim_y + 6:.1f}" x2="{x0:.1f}" y2="{tot_y + 5:.1f}" stroke="#64748B" stroke-width="0.6"/>'
        f'<line x1="{x_end:.1f}" y1="{dim_y + 6:.1f}" x2="{x_end:.1f}" y2="{tot_y + 5:.1f}" stroke="#64748B" stroke-width="0.6"/>'
        f'<line x1="{x0 - 3.5:.1f}" y1="{tot_y + 3.5:.1f}" x2="{x0 + 3.5:.1f}" y2="{tot_y - 3.5:.1f}" stroke="#1E3A5F" stroke-width="1.2"/>'
        f'<line x1="{x_end - 3.5:.1f}" y1="{tot_y + 3.5:.1f}" x2="{x_end + 3.5:.1f}" y2="{tot_y - 3.5:.1f}" stroke="#1E3A5F" stroke-width="1.2"/>'
        f'<rect x="{(x0 + x_end) / 2 - 48:.1f}" y="{tot_y - 10:.1f}" width="96" height="18" fill="#F4F1E8"/>'
        f'<text x="{(x0 + x_end) / 2:.1f}" y="{tot_y + 3:.1f}" text-anchor="middle" class="dim-tot">TỔNG {_fmt_mm(W)}</text>'
    )

    # Left vertical dimension chains (Outer: Total H; Inner: segments + level elevations)
    vx_outer = x0 - 56.0
    vx_inner = x0 - 26.0
    el_parts.append(
        f'<line x1="{vx_outer:.1f}" y1="{ey(0):.1f}" x2="{vx_outer:.1f}" y2="{ey(H):.1f}" stroke="#1E3A5F" stroke-width="1.3"/>'
        f'<line x1="{vx_outer - 3:.1f}" y1="{ey(0) + 3:.1f}" x2="{vx_outer + 3:.1f}" y2="{ey(0) - 3:.1f}" stroke="#1E3A5F" stroke-width="1.1"/>'
        f'<line x1="{vx_outer - 3:.1f}" y1="{ey(H) + 3:.1f}" x2="{vx_outer + 3:.1f}" y2="{ey(H) - 3:.1f}" stroke="#1E3A5F" stroke-width="1.1"/>'
        f'<rect x="{vx_outer - 10:.1f}" y="{ey(H / 2) - 24:.1f}" width="20" height="48" fill="#F4F1E8"/>'
        f'<text x="{vx_outer:.1f}" y="{ey(H / 2):.1f}" text-anchor="middle" dominant-baseline="middle" '
        f'transform="rotate(-90 {vx_outer:.1f} {ey(H / 2):.1f})" class="dim-tot">{_fmt_mm(H)}</text>'
    )
    levels = [
        (0.0, "0"),
        (spec.plinth_height_mm, f"{int(spec.plinth_height_mm)}"),
        (base_top, f"{int(base_top)}"),
        (upper_bot, _fmt_mm(upper_bot)),
        (upper_top, _fmt_mm(upper_top)),
        (H, _fmt_mm(H)),
    ]
    el_parts.append(
        f'<line x1="{vx_inner:.1f}" y1="{ey(0):.1f}" x2="{vx_inner:.1f}" y2="{ey(H):.1f}" stroke="#475569" stroke-width="0.9"/>'
    )
    for lv_val, lv_lbl in levels:
        yy = ey(lv_val)
        el_parts.append(
            f'<line x1="{vx_inner - 4:.1f}" y1="{yy:.1f}" x2="{x0 - 2:.1f}" y2="{yy:.1f}" stroke="#94A3B8" stroke-width="0.5" stroke-dasharray="2,2"/>'
            f'<line x1="{vx_inner - 3:.1f}" y1="{yy + 3:.1f}" x2="{vx_inner + 3:.1f}" y2="{yy - 3:.1f}" stroke="#334155" stroke-width="0.9"/>'
        )
    seg_labels = [
        (spec.plinth_height_mm / 2.0, spec.plinth_height_mm),
        (spec.plinth_height_mm + spec.lower_body_height_mm / 2.0, spec.lower_body_height_mm),
        (base_top + spec.backsplash_height_mm / 2.0, spec.backsplash_height_mm),
        (upper_bot + spec.upper_height_mm / 2.0, spec.upper_height_mm),
    ]
    if spec.loft_height_mm > 0:
        seg_labels.append((upper_top + spec.loft_height_mm / 2.0, spec.loft_height_mm))
    for z_mid, seg_h in seg_labels:
        if seg_h <= 0:
            continue
        ym = ey(z_mid)
        el_parts.append(
            f'<text x="{vx_inner - 6:.1f}" y="{ym:.1f}" text-anchor="end" dominant-baseline="middle" '
            f'transform="rotate(-90 {vx_inner - 6:.1f} {ym:.1f})" class="dim-txt-sm">{int(seg_h)}</text>'
        )

    # Projection guide lines down to Plan View
    for bx in boundary_xs:
        el_parts.append(
            f'<line x1="{bx:.1f}" y1="{tot_y + 10:.1f}" x2="{bx:.1f}" y2="555" stroke="#CBD5E1" stroke-width="0.7" stroke-dasharray="3,3"/>'
        )
    el_parts.append(
        f'<text x="{x_end - 4:.1f}" y="548" text-anchor="end" class="lbl-xs-muted">đường chiếu ↓</text>'
    )

    # --- Build Section A-A (Sink) & Section B-B (Cooktop) SVGs ---
    def _build_section_svg(kind: Literal["sink", "cooktop"]) -> str:
        # Viewport: 295 x 540
        s_sec = min(140.0 / max(spec.lower_depth_mm, 600.0), 420.0 / H)
        wx = 38.0  # wall front face x
        sf = 468.0  # floor y
        def sx(d_mm: float) -> float:
            return wx + d_mm * s_sec
        def sy(z_mm: float) -> float:
            return sf - z_mm * s_sec

        parts: list[str] = []
        # Structural hatched back wall (left side)
        parts.append(
            f'<rect x="{wx - 14:.1f}" y="{sy(H) - 10:.1f}" width="14" height="{H * s_sec + 16:.1f}" '
            'fill="url(#wallHatch)" stroke="#475569" stroke-width="1.0"/>'
            f'<line x1="{wx:.1f}" y1="{sy(H) - 10:.1f}" x2="{wx:.1f}" y2="{sf + 6:.1f}" stroke="#1E293B" stroke-width="1.8"/>'
        )
        # Floor line
        parts.append(
            f'<line x1="{wx - 14:.1f}" y1="{sf:.1f}" x2="{sx(spec.lower_depth_mm) + 45:.1f}" y2="{sf:.1f}" stroke="#334155" stroke-width="1.2"/>'
        )
        # Recessed Plinth
        plinth_d = max(100.0, spec.carcass_depth_mm - spec.plinth_recess_mm)
        parts.append(
            f'<rect x="{wx:.1f}" y="{sy(spec.plinth_height_mm):.1f}" width="{plinth_d * s_sec:.1f}" height="{spec.plinth_height_mm * s_sec:.1f}" '
            'fill="#3D4652" stroke="#1E293B" stroke-width="0.9"/>'
            f'<text x="{wx + plinth_d * s_sec / 2:.1f}" y="{sy(spec.plinth_height_mm / 2) + 3:.1f}" text-anchor="middle" fill="white" font-size="7.5" font-weight="600">CHÂN {int(spec.plinth_height_mm)} · thụt {int(spec.plinth_recess_mm)}</text>'
        )
        # Lower Carcass
        carc_w = spec.carcass_depth_mm * s_sec
        carc_y = sy(spec.plinth_height_mm + spec.lower_body_height_mm)
        carc_h = spec.lower_body_height_mm * s_sec
        parts.append(
            f'<rect x="{wx:.1f}" y="{carc_y:.1f}" width="{carc_w:.1f}" height="{carc_h:.1f}" '
            'fill="#EFE5D2" stroke="#334155" stroke-width="1.2"/>'
        )
        # Countertop
        ct_w = spec.lower_depth_mm * s_sec
        ct_y = sy(base_top)
        ct_h = max(4.0, spec.countertop_thickness_mm * s_sec)
        parts.append(
            f'<rect x="{wx:.1f}" y="{ct_y:.1f}" width="{ct_w:.1f}" height="{ct_h:.1f}" '
            'fill="#2F3E4E" stroke="#1E293B" stroke-width="0.9"/>'
            f'<text x="{wx + ct_w + 6:.1f}" y="{ct_y + 4:.1f}" class="lbl-xs-bold">ĐÁ {int(spec.countertop_thickness_mm)}</text>'
            f'<text x="{wx + ct_w + 6:.1f}" y="{ct_y + 14:.1f}" class="lbl-xs">sâu {int(spec.lower_depth_mm)}</text>'
        )

        if kind == "sink":
            # Loft + Upper Dish Rack Cabinet
            up_w = spec.upper_depth_mm * s_sec
            if spec.loft_height_mm > 0:
                parts.append(
                    f'<rect x="{wx:.1f}" y="{sy(H):.1f}" width="{up_w:.1f}" height="{spec.loft_height_mm * s_sec:.1f}" '
                    'fill="#E2D1B7" stroke="#334155" stroke-width="1.15"/>'
                    f'<text x="{wx + up_w / 2:.1f}" y="{sy(upper_top + spec.loft_height_mm * 0.58):.1f}" text-anchor="middle" class="lbl-xs-bold">KHO {int(spec.loft_height_mm)}</text>'
                    f'<text x="{wx + up_w / 2:.1f}" y="{sy(upper_top + spec.loft_height_mm * 0.34):.1f}" text-anchor="middle" class="lbl-xs">sâu {int(spec.upper_depth_mm)}</text>'
                )
            up_y = sy(upper_top)
            up_h = spec.upper_height_mm * s_sec
            parts.append(
                f'<rect x="{wx:.1f}" y="{up_y:.1f}" width="{up_w:.1f}" height="{up_h:.1f}" '
                'fill="#EBF5F3" stroke="#2A6F7B" stroke-width="1.2"/>'
                # 2 wire dish-rack shelves + angled plate ticks
                f'<line x1="{wx + 4:.1f}" y1="{up_y + up_h * 0.36:.1f}" x2="{wx + up_w - 4:.1f}" y2="{up_y + up_h * 0.36:.1f}" stroke="#2A6F7B" stroke-width="1.0"/>'
                f'<line x1="{wx + 4:.1f}" y1="{up_y + up_h * 0.64:.1f}" x2="{wx + up_w - 4:.1f}" y2="{up_y + up_h * 0.64:.1f}" stroke="#2A6F7B" stroke-width="1.0"/>'
                f'<line x1="{wx + 12:.1f}" y1="{up_y + up_h * 0.36:.1f}" x2="{wx + 17:.1f}" y2="{up_y + up_h * 0.24:.1f}" stroke="#4D8C96" stroke-width="0.9"/>'
                f'<line x1="{wx + 24:.1f}" y1="{up_y + up_h * 0.36:.1f}" x2="{wx + 29:.1f}" y2="{up_y + up_h * 0.24:.1f}" stroke="#4D8C96" stroke-width="0.9"/>'
                f'<line x1="{wx + 36:.1f}" y1="{up_y + up_h * 0.36:.1f}" x2="{wx + 41:.1f}" y2="{up_y + up_h * 0.24:.1f}" stroke="#4D8C96" stroke-width="0.9"/>'
                # Gold piston rod
                f'<line x1="{wx + up_w * 0.45:.1f}" y1="{up_y + up_h * 0.45:.1f}" x2="{wx + up_w - 4:.1f}" y2="{up_y + up_h * 0.88:.1f}" stroke="#C99A2E" stroke-width="1.6"/>'
                # Curved flip-up arrow outside door
                f'<path d="M {wx + up_w + 5:.1f} {up_y + up_h * 0.30:.1f} Q {wx + up_w + 34:.1f} {up_y + up_h * 0.16:.1f} {wx + up_w + 36:.1f} {up_y + up_h * 0.45:.1f}" '
                'fill="none" stroke="#C99A2E" stroke-width="1.1" stroke-dasharray="3,2"/>'
                f'<text x="{wx + up_w / 2:.1f}" y="{up_y + 15:.1f}" text-anchor="middle" class="lbl-teal">GIÁ BÁT</text>'
                f'<text x="{wx + up_w / 2:.1f}" y="{up_y + up_h - 6:.1f}" text-anchor="middle" class="lbl-xs">đáy tủ {_fmt_mm(upper_bot)}</text>'
                f'<text x="{wx + up_w + 14:.1f}" y="{up_y + up_h * 0.56:.1f}" class="lbl-teal">CÁNH LẬT ↑</text>'
                f'<text x="{wx + up_w + 14:.1f}" y="{up_y + up_h * 0.65:.1f}" class="lbl-xs">chia ngang 612+308</text>'
                f'<text x="{wx + up_w + 14:.1f}" y="{up_y + up_h * 0.74:.1f}" class="lbl-xs">pittong</text>'
            )
            # Gooseneck faucet + Sink bowl + Siphon + Water filter + Trash bin
            sink_x = wx + 18.0
            sink_w = carc_w - 30.0
            sink_d = 210.0 * s_sec
            parts.append(
                # Gooseneck faucet
                f'<path d="M {wx + 24:.1f} {ct_y:.1f} L {wx + 24:.1f} {ct_y - 34:.1f} C {wx + 24:.1f} {ct_y - 54:.1f}, {wx + 66:.1f} {ct_y - 54:.1f}, {wx + 66:.1f} {ct_y - 30:.1f}" '
                'fill="none" stroke="#334155" stroke-width="2.2" stroke-linecap="round"/>'
                # Sink basin cross-section
                f'<rect x="{sink_x:.1f}" y="{ct_y + 2:.1f}" width="{sink_w:.1f}" height="{sink_d:.1f}" rx="3" '
                'fill="#E2F1F8" stroke="#2D5A7B" stroke-width="1.3"/>'
                f'<text x="{sink_x + sink_w / 2:.1f}" y="{ct_y + sink_d * 0.62:.1f}" text-anchor="middle" class="lbl-xs-bold">CHẬU 2 HỐ</text>'
                # Siphon U-trap
                f'<path d="M {sink_x + sink_w * 0.5:.1f} {ct_y + 2 + sink_d:.1f} L {sink_x + sink_w * 0.5:.1f} {ct_y + sink_d + 24:.1f} '
                f'C {sink_x + sink_w * 0.5:.1f} {ct_y + sink_d + 36:.1f}, {wx + 22:.1f} {ct_y + sink_d + 36:.1f}, {wx + 22:.1f} {ct_y + sink_d + 22:.1f} L {wx:.1f} {ct_y + sink_d + 22:.1f}" '
                'fill="none" stroke="#2D8A6E" stroke-width="2.0"/>'
                f'<text x="{sink_x + sink_w * 0.52:.1f}" y="{ct_y + sink_d + 16:.1f}" class="lbl-xs-green">XI PHÔNG</text>'
                # Water filter & Trash bin boxes
                f'<rect x="{wx + 8:.1f}" y="{carc_y + carc_h - 42:.1f}" width="{carc_w * 0.36:.1f}" height="38" rx="2" fill="#D5ECEA" stroke="#2A6F7B" stroke-width="0.9"/>'
                f'<text x="{wx + 8 + carc_w * 0.18:.1f}" y="{carc_y + carc_h - 24:.1f}" text-anchor="middle" class="lbl-xs-bold">LỌC</text>'
                f'<text x="{wx + 8 + carc_w * 0.18:.1f}" y="{carc_y + carc_h - 14:.1f}" text-anchor="middle" class="lbl-xs-bold">NƯỚC</text>'
                f'<rect x="{wx + carc_w * 0.54:.1f}" y="{carc_y + carc_h - 42:.1f}" width="{carc_w * 0.38:.1f}" height="38" rx="2" fill="#E2E8F0" stroke="#475569" stroke-width="0.9"/>'
                f'<text x="{wx + carc_w * 0.73:.1f}" y="{carc_y + carc_h - 24:.1f}" text-anchor="middle" class="lbl-xs-bold">THÙNG</text>'
                f'<text x="{wx + carc_w * 0.73:.1f}" y="{carc_y + carc_h - 14:.1f}" text-anchor="middle" class="lbl-xs-bold">RÁC</text>'
            )
        else:
            # Section B-B: Range Hood + Chimney + Induction Cooktop + Ventilation Drawer
            duct_w = 220.0 * s_sec
            hood_d = 490.0 * s_sec
            hood_y = sy(spec.hood_bottom_mm)
            canopy_top = hood_y - 360.0 * s_sec
            parts.append(
                # Chimney duct
                f'<rect x="{wx + 12:.1f}" y="{sy(H):.1f}" width="{duct_w:.1f}" height="{max(10.0, canopy_top - sy(H)):.1f}" '
                'fill="url(#metalGrad)" stroke="#475569" stroke-width="1.1"/>'
                f'<text x="{wx + 12 + duct_w / 2:.1f}" y="{sy(H) + 26:.1f}" text-anchor="middle" class="lbl-xs-bold">ỐNG</text>'
                f'<text x="{wx + 12 + duct_w / 2:.1f}" y="{sy(H) + 37:.1f}" text-anchor="middle" class="lbl-xs-bold">HÚT</text>'
                # Canopy trapezoid
                f'<polygon points="{wx + 12:.1f},{canopy_top:.1f} {wx + 12 + duct_w:.1f},{canopy_top:.1f} '
                f'{wx + hood_d:.1f},{hood_y:.1f} {wx + 4:.1f},{hood_y:.1f}" '
                'fill="url(#metalGrad)" stroke="#334155" stroke-width="1.2"/>'
                f'<text x="{wx + hood_d * 0.52:.1f}" y="{hood_y - 23:.1f}" text-anchor="middle" class="lbl-sm-bold">HÚT MÙI</text>'
                f'<text x="{wx + hood_d * 0.52:.1f}" y="{hood_y - 12:.1f}" text-anchor="middle" font-size="7.2" fill="#334155">đáy {_fmt_mm(spec.hood_bottom_mm)}</text>'
                f'<text x="{wx + hood_d * 0.52:.1f}" y="{hood_y - 3:.1f}" text-anchor="middle" font-size="7.0" fill="#475569">cách bếp {int(spec.hood_bottom_mm - base_top)}</text>'
                # Flush induction cooktop on countertop
                f'<rect x="{wx + 14:.1f}" y="{ct_y - 3:.1f}" width="{carc_w - 24:.1f}" height="6" rx="1" fill="#1E293B"/>'
                f'<text x="{wx + carc_w * 0.56:.1f}" y="{ct_y - 9:.1f}" text-anchor="middle" font-size="7.6" font-weight="700" fill="#1E293B">BẾP TỪ · khoét theo hãng</text>'
                # Shallow ventilation drawer (Ngăn nông hở gió >=50)
                f'<rect x="{wx + 5:.1f}" y="{carc_y + 11:.1f}" width="{carc_w - 10:.1f}" height="24" fill="#FAF6EE" stroke="#64748B" stroke-width="0.9" stroke-dasharray="3,2"/>'
                f'<text x="{wx + carc_w * 0.5:.1f}" y="{carc_y + 26:.1f}" text-anchor="middle" font-size="7.2" font-weight="700" fill="#334155">NGĂN NÓNG · hở gió ≥50</text>'
                f'<text x="{wx + carc_w * 0.5:.1f}" y="{carc_y + carc_h * 0.65:.1f}" text-anchor="middle" class="lbl-xs-bold">KHOANG DƯỚI BẾP</text>'
                f'<text x="{wx + carc_w * 0.5:.1f}" y="{carc_y + carc_h * 0.77:.1f}" text-anchor="middle" class="lbl-xs">điện chờ trong khoang</text>'
            )

        # Bottom 3-tier depth dimension lines (350 / THÙNG 580 / ĐÁ 600)
        for row_idx, (d_mm, d_lbl) in enumerate(
            [
                (spec.upper_depth_mm, f"{int(spec.upper_depth_mm)}"),
                (spec.carcass_depth_mm, f"THÙNG {int(spec.carcass_depth_mm)}"),
                (spec.lower_depth_mm, f"ĐÁ {int(spec.lower_depth_mm)}"),
            ]
        ):
            dy = sf + 20.0 + row_idx * 18.0
            dx_end = sx(d_mm)
            parts.append(
                f'<line x1="{wx:.1f}" y1="{dy:.1f}" x2="{dx_end:.1f}" y2="{dy:.1f}" stroke="#334155" stroke-width="0.9"/>'
                f'<line x1="{wx - 2.5:.1f}" y1="{dy + 2.5:.1f}" x2="{wx + 2.5:.1f}" y2="{dy - 2.5:.1f}" stroke="#1E3A5F" stroke-width="1.0"/>'
                f'<line x1="{dx_end - 2.5:.1f}" y1="{dy + 2.5:.1f}" x2="{dx_end + 2.5:.1f}" y2="{dy - 2.5:.1f}" stroke="#1E3A5F" stroke-width="1.0"/>'
                f'<text x="{(wx + dx_end) / 2:.1f}" y="{dy - 3.5:.1f}" text-anchor="middle" class="dim-txt-sm">{d_lbl}</text>'
            )

        return "\n".join(parts)

    def _build_category_section_svg(panel_idx: int) -> str:
        """Render clean architectural Section A-A (panel_idx=1) or B-B (panel_idx=2) for non-kitchen categories."""
        if spec.category == "kitchen_cabinet":
            return _build_section_svg("sink" if panel_idx == 1 else "cooktop")
        s_sec = min(140.0 / max(spec.lower_depth_mm, 450.0), 420.0 / H)
        wx = 38.0
        sf = 468.0
        def sx(d_mm: float) -> float:
            return wx + d_mm * s_sec
        def sy(z_mm: float) -> float:
            return sf - z_mm * s_sec
        parts: list[str] = [
            f'<rect x="{wx - 14:.1f}" y="{sy(H) - 10:.1f}" width="14" height="{H * s_sec + 16:.1f}" fill="url(#wallHatch)" stroke="#475569" stroke-width="1.0"/>',
            f'<line x1="{wx:.1f}" y1="{sy(H) - 10:.1f}" x2="{wx:.1f}" y2="{sf + 6:.1f}" stroke="#1E293B" stroke-width="1.8"/>',
            f'<line x1="{wx - 14:.1f}" y1="{sf:.1f}" x2="{sx(spec.lower_depth_mm) + 45:.1f}" y2="{sf:.1f}" stroke="#334155" stroke-width="1.2"/>',
        ]
        d_low = spec.lower_depth_mm * s_sec
        d_up = spec.upper_depth_mm * s_sec
        if spec.category == "wardrobe":
            parts.append(
                f'<rect x="{wx:.1f}" y="{sy(spec.plinth_height_mm):.1f}" width="{d_low:.1f}" height="{spec.plinth_height_mm * s_sec:.1f}" fill="#3D4652" stroke="#1E293B"/>'
                f'<rect x="{wx:.1f}" y="{sy(H - spec.loft_height_mm):.1f}" width="{d_low:.1f}" height="{(H - spec.loft_height_mm - spec.plinth_height_mm) * s_sec:.1f}" fill="#EFE5D2" stroke="#334155" stroke-width="1.2"/>'
            )
            if spec.loft_height_mm > 0:
                parts.append(
                    f'<rect x="{wx:.1f}" y="{sy(H):.1f}" width="{d_low:.1f}" height="{spec.loft_height_mm * s_sec:.1f}" fill="#DFCEB4" stroke="#334155" stroke-width="1.1"/>'
                    f'<text x="{wx + d_low / 2:.1f}" y="{sy(H - spec.loft_height_mm / 2):.1f}" text-anchor="middle" class="lbl-xs-bold">KHO {int(spec.loft_height_mm)}</text>'
                )
            if panel_idx == 1:
                parts.append(
                    f'<circle cx="{wx + d_low * 0.5:.1f}" cy="{sy(2020):.1f}" r="4.5" fill="#2A6F7B"/>'
                    f'<path d="M {wx + d_low * 0.5:.1f} {sy(2020) + 5:.1f} L {wx + d_low * 0.22:.1f} {sy(1850):.1f} L {wx + d_low * 0.78:.1f} {sy(1850):.1f} Z" fill="none" stroke="#2A6F7B" stroke-width="1.2"/>'
                    f'<text x="{wx + d_low + 8:.1f}" y="{sy(2020):.1f}" class="lbl-teal">SUỐT OVAL</text>'
                    f'<text x="{wx + d_low + 8:.1f}" y="{sy(1500):.1f}" class="lbl-xs-bold">LỌT ≥ 550</text>'
                )
            else:
                for z_sh in (1750, 1400, 1050):
                    parts.append(f'<line x1="{wx + 4:.1f}" y1="{sy(z_sh):.1f}" x2="{wx + d_low - 4:.1f}" y2="{sy(z_sh):.1f}" stroke="#475569" stroke-width="1.2"/>')
                for z_dr in (680, 480, 280):
                    parts.append(f'<rect x="{wx + 8:.1f}" y="{sy(z_dr):.1f}" width="{d_low - 18:.1f}" height="{160 * s_sec:.1f}" fill="#FAF6EE" stroke="#334155" stroke-width="1.0"/>')
                parts.append(
                    f'<text x="{wx + d_low + 8:.1f}" y="{sy(1400):.1f}" class="lbl-xs-bold">3 ĐỢT GẤP</text>'
                    f'<text x="{wx + d_low + 8:.1f}" y="{sy(480):.1f}" class="lbl-xs-bold">3 NGĂN KÉO</text>'
                )
        elif spec.category in ("tv_console", "wall_panel"):
            parts.append(
                f'<rect x="{wx:.1f}" y="{sy(H):.1f}" width="{max(12.0, d_up):.1f}" height="{H * s_sec:.1f}" fill="#DFCEB4" stroke="#334155" stroke-width="1.0"/>'
                f'<rect x="{wx:.1f}" y="{sy(550):.1f}" width="{d_low:.1f}" height="{350 * s_sec:.1f}" fill="#EFE5D2" stroke="#1E293B" stroke-width="1.2"/>'
                f'<line x1="{wx:.1f}" y1="{sy(200):.1f}" x2="{wx + d_low:.1f}" y2="{sy(200):.1f}" stroke="#EAB308" stroke-width="2.2"/>'
            )
            if spec.category == "tv_console":
                parts.append(
                    f'<rect x="{wx + max(12.0, d_up) + 2:.1f}" y="{sy(1500):.1f}" width="10" height="{800 * s_sec:.1f}" fill="#1E293B"/>'
                    f'<text x="{wx + d_low * 0.6:.1f}" y="{sy(1100):.1f}" class="lbl-xs-bold">TV 65" (TÂM 1.100)</text>'
                    f'<text x="{wx + d_low + 6:.1f}" y="{sy(380):.1f}" class="lbl-xs-bold">KỆ TREO SÂU {int(spec.lower_depth_mm)}</text>'
                )
            else:
                parts.append(
                    f'<rect x="{wx + max(12.0, d_up):.1f}" y="{sy(1150):.1f}" width="12" height="{850 * s_sec:.1f}" fill="#CBD5E1" stroke="#475569"/>'
                    f'<text x="{wx + d_low * 0.5:.1f}" y="{sy(800):.1f}" class="lbl-xs-bold">BỌC NỈ / Ổ 650</text>'
                    f'<text x="{wx + d_low + 6:.1f}" y="{sy(380):.1f}" class="lbl-xs-bold">TAB SÂU {int(spec.lower_depth_mm)}</text>'
                )
        else:  # study_desk
            parts.append(
                f'<rect x="{wx:.1f}" y="{sy(750):.1f}" width="{d_low:.1f}" height="{max(5.0, 25 * s_sec):.1f}" fill="#2F3E4E"/>'
                f'<rect x="{wx:.1f}" y="{sy(upper_top):.1f}" width="{d_up:.1f}" height="{spec.upper_height_mm * s_sec:.1f}" fill="#EFE5D2" stroke="#334155" stroke-width="1.2"/>'
                f'<line x1="{wx:.1f}" y1="{sy(upper_bot):.1f}" x2="{wx + d_up:.1f}" y2="{sy(upper_bot):.1f}" stroke="#EAB308" stroke-width="2.2"/>'
                f'<text x="{wx + d_up + 8:.1f}" y="{sy(upper_bot + 300):.1f}" class="lbl-xs-bold">GIÁ SÁCH SÂU {int(spec.upper_depth_mm)}</text>'
                f'<text x="{wx + d_low + 6:.1f}" y="{sy(750):.1f}" class="lbl-xs-bold">MẶT BÀN 750</text>'
            )
            if panel_idx == 2:
                parts.append(f'<rect x="{wx:.1f}" y="{sy(725):.1f}" width="{d_low - 6:.1f}" height="{665 * s_sec:.1f}" fill="#EFE5D2" stroke="#334155" stroke-width="1.1"/>')
        # Depth dimension
        dy = sf + 24.0
        parts.append(
            f'<line x1="{wx:.1f}" y1="{dy:.1f}" x2="{wx + d_low:.1f}" y2="{dy:.1f}" stroke="#1E3A5F" stroke-width="1.0"/>'
            f'<text x="{wx + d_low / 2:.1f}" y="{dy - 4:.1f}" text-anchor="middle" class="dim-txt-sm">SÂU {int(spec.lower_depth_mm)}</text>'
        )
        return "\n".join(parts)

    sec_aa_svg = _build_category_section_svg(1)
    sec_bb_svg = _build_category_section_svg(2)

    # --- Build View 4: Plan View (MẶT BẰNG) — Multi-Wall L / U / Island OR 1:1 Straight Projection ---
    plan_parts: list[str] = []
    plan_top_y = 32.0
    if spec.wings and spec.layout_shape in ("L", "U", "L_island"):
        # True 90-degree architectural L / U / L+Island Plan View
        wa = spec.wings[0]
        wb = spec.wings[1] if len(spec.wings) > 1 else None
        wc = next((w for w in spec.wings if w.wing_id == "C"), None)
        isl = next((w for w in spec.wings if w.wing_id == "ISLAND"), None)
        max_plan_x = max(wa.length_mm, 2400.0)
        max_plan_y = max((wb.length_mm + 600.0) if wb else 1800.0, 2200.0)
        sp = min(640.0 / max_plan_x, 165.0 / max_plan_y)
        px0 = x0
        py0 = 26.0
        d_px = 600.0 * sp
        # Wing A (Horizontal Top Wall)
        wa_px = wa.length_mm * sp
        plan_parts.append(
            f'<line x1="{px0 - 6:.1f}" y1="{py0:.1f}" x2="{px0 + wa_px + 6:.1f}" y2="{py0:.1f}" stroke="#1E293B" stroke-width="2.4"/>'
            f'<rect x="{px0:.1f}" y="{py0:.1f}" width="{wa_px:.1f}" height="{d_px:.1f}" fill="#F6F1E7" stroke="#334155" stroke-width="1.2"/>'
            f'<text x="{px0 + wa_px / 2:.1f}" y="{py0 - 6:.1f}" text-anchor="middle" class="dim-txt-sm">{_esc(wa.label)}</text>'
        )
        cx_a = px0
        for m in wa.modules:
            mw_p = m.width_mm * sp
            plan_parts.append(
                f'<rect x="{cx_a:.1f}" y="{py0:.1f}" width="{mw_p:.1f}" height="{d_px:.1f}" fill="none" stroke="#64748B" stroke-width="0.8"/>'
                f'<text x="{cx_a + mw_p / 2:.1f}" y="{py0 + d_px / 2 + 3:.1f}" text-anchor="middle" class="lbl-xs-bold">{m.index}</text>'
            )
            cx_a += mw_p
        # Wing B (Vertical Right Wall, 90 deg return down from Wing A right end)
        if wb:
            wb_px = wb.length_mm * sp
            bx = px0 + wa_px - d_px
            by = py0 + d_px
            plan_parts.append(
                f'<line x1="{px0 + wa_px:.1f}" y1="{py0:.1f}" x2="{px0 + wa_px:.1f}" y2="{by + wb_px + 6:.1f}" stroke="#1E293B" stroke-width="2.4"/>'
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{d_px:.1f}" height="{wb_px:.1f}" fill="#EFE6D5" stroke="#334155" stroke-width="1.2"/>'
                f'<text x="{px0 + wa_px + 12:.1f}" y="{by + wb_px / 2:.1f}" class="dim-txt-sm">{_esc(wb.wing_id)} ({int(wb.length_mm + wb.corner_dead_mm)})</text>'
            )
            cy_b = by
            for m in wb.modules:
                mh_p = m.width_mm * sp
                plan_parts.append(
                    f'<rect x="{bx:.1f}" y="{cy_b:.1f}" width="{d_px:.1f}" height="{mh_p:.1f}" fill="none" stroke="#64748B" stroke-width="0.8"/>'
                    f'<text x="{bx + d_px / 2:.1f}" y="{cy_b + mh_p / 2 + 3:.1f}" text-anchor="middle" class="lbl-xs-bold">{m.index}</text>'
                )
                cy_b += mh_p
        # Wing C (Vertical Left Wall for U-shape)
        if wc:
            wc_px = wc.length_mm * sp
            by = py0 + d_px
            plan_parts.append(
                f'<line x1="{px0:.1f}" y1="{py0:.1f}" x2="{px0:.1f}" y2="{by + wc_px + 6:.1f}" stroke="#1E293B" stroke-width="2.4"/>'
                f'<rect x="{px0:.1f}" y="{by:.1f}" width="{d_px:.1f}" height="{wc_px:.1f}" fill="#EFE6D5" stroke="#334155" stroke-width="1.2"/>'
                f'<text x="{px0 - 8:.1f}" y="{by + wc_px / 2:.1f}" text-anchor="end" class="dim-txt-sm">{_esc(wc.wing_id)}</text>'
            )
        # Island block (spaced 1.000mm walkway from Wing A)
        if isl:
            isl_w = isl.length_mm * sp
            isl_d = isl.depth_mm * sp
            ix = px0 + (wa_px - d_px - isl_w) * 0.4
            iy = py0 + d_px + 1000.0 * sp * 0.55
            plan_parts.append(
                f'<rect x="{ix:.1f}" y="{iy:.1f}" width="{isl_w:.1f}" height="{isl_d:.1f}" rx="2" fill="#E6EEF5" stroke="#1E3A5F" stroke-width="1.3"/>'
                f'<text x="{ix + isl_w / 2:.1f}" y="{iy + isl_d / 2 + 3:.1f}" text-anchor="middle" class="lbl-xs-bold">ĐẢO BẾP {int(isl.length_mm)}×{int(isl.depth_mm)}</text>'
            )
    else:
        # Top wall line
        plan_parts.append(
            f'<line x1="{x0 - 8:.1f}" y1="{plan_top_y:.1f}" x2="{x_end + 8:.1f}" y2="{plan_top_y:.1f}" stroke="#1E293B" stroke-width="2.2"/>'
        )
        x_cur = 0.0
        for m in spec.modules:
            mw = m.width_mm
            px = ex(x_cur)
            pw = mw * s_el
            cx = px + pw / 2.0
            d_mm = spec.fridge_depth_mm if m.module_type == "fridge" else spec.lower_depth_mm
            ph = d_mm * s_el

            plan_parts.append(
                f'<rect x="{px:.1f}" y="{plan_top_y:.1f}" width="{pw:.1f}" height="{ph:.1f}" '
                'fill="#F6F1E7" stroke="#334155" stroke-width="1.2"/>'
            )
            # Upper cabinet dashed projection line
            if m.zone == "base_and_upper" and spec.upper_depth_mm > 0 and spec.upper_depth_mm < d_mm:
                up_d_px = spec.upper_depth_mm * s_el
                plan_parts.append(
                    f'<line x1="{px:.1f}" y1="{plan_top_y + up_d_px:.1f}" x2="{px + pw:.1f}" y2="{plan_top_y + up_d_px:.1f}" '
                    'stroke="#64748B" stroke-width="0.9" stroke-dasharray="4,3"/>'
                )

            # Module number at top
            plan_parts.append(
                f'<text x="{cx:.1f}" y="{plan_top_y + 13:.1f}" text-anchor="middle" class="lbl-sm-bold">{m.index}</text>'
            )

            # Top-down technical symbols
            if m.module_type == "fridge":
                plan_parts.append(
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph * 0.44:.1f}" text-anchor="middle" class="lbl-xs-bold">máy ≤714</text>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph * 0.58:.1f}" text-anchor="middle" class="lbl-xs">sâu cả tay nắm ≤670</text>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 12:.1f}" text-anchor="middle" class="lbl-xs-bold">TỦ LẠNH</text>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 3:.1f}" text-anchor="middle" class="lbl-num-green-sm">{int(mw)}</text>'
                )
            elif m.has_sink or m.module_type == "sink":
                # Double-bowl sink top-down symbol
                sw = pw * 0.84
                sh = ph * 0.50
                sx0 = cx - sw / 2.0
                sy0 = plan_top_y + ph * 0.25
                bw = (sw - 8) / 2.0
                plan_parts.append(
                    f'<rect x="{sx0:.1f}" y="{sy0:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="5" fill="#E3F2F8" stroke="#2D5A7B" stroke-width="1.2"/>'
                    f'<rect x="{sx0 + 3:.1f}" y="{sy0 + 4:.1f}" width="{bw:.1f}" height="{sh - 8:.1f}" rx="4" fill="#CBE7F2" stroke="#4A7E9C" stroke-width="0.9"/>'
                    f'<rect x="{sx0 + bw + 5:.1f}" y="{sy0 + 4:.1f}" width="{bw:.1f}" height="{sh - 8:.1f}" rx="4" fill="#CBE7F2" stroke="#4A7E9C" stroke-width="0.9"/>'
                    f'<circle cx="{sx0 + 3 + bw / 2:.1f}" cy="{sy0 + sh / 2:.1f}" r="3" fill="#FFFFFF" stroke="#475569" stroke-width="0.8"/>'
                    f'<circle cx="{sx0 + bw + 5 + bw / 2:.1f}" cy="{sy0 + sh / 2:.1f}" r="3" fill="#FFFFFF" stroke="#475569" stroke-width="0.8"/>'
                    f'<circle cx="{cx:.1f}" cy="{sy0 - 3:.1f}" r="2.6" fill="#334155"/>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 12:.1f}" text-anchor="middle" class="lbl-xs-bold">CHẬU 2 HỐ</text>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 3:.1f}" text-anchor="middle" class="lbl-num-green-sm">{int(mw)}</text>'
                )
            elif m.has_cooktop or m.module_type == "cooktop":
                # 4-zone induction cooktop top-down symbol
                hw = pw * 0.78
                hh = ph * 0.52
                hx0 = cx - hw / 2.0
                hy0 = plan_top_y + ph * 0.23
                plan_parts.append(
                    f'<rect x="{hx0:.1f}" y="{hy0:.1f}" width="{hw:.1f}" height="{hh:.1f}" rx="3" fill="#1F2937" stroke="#0F172A" stroke-width="1.1"/>'
                    f'<circle cx="{hx0 + hw * 0.28:.1f}" cy="{hy0 + hh * 0.33:.1f}" r="{min(hw, hh) * 0.21:.1f}" fill="none" stroke="#D97706" stroke-width="1.2"/>'
                    f'<circle cx="{hx0 + hw * 0.72:.1f}" cy="{hy0 + hh * 0.33:.1f}" r="{min(hw, hh) * 0.17:.1f}" fill="none" stroke="#D97706" stroke-width="1.2"/>'
                    f'<circle cx="{hx0 + hw * 0.28:.1f}" cy="{hy0 + hh * 0.69:.1f}" r="{min(hw, hh) * 0.15:.1f}" fill="none" stroke="#D97706" stroke-width="1.2"/>'
                    f'<circle cx="{hx0 + hw * 0.72:.1f}" cy="{hy0 + hh * 0.69:.1f}" r="{min(hw, hh) * 0.21:.1f}" fill="none" stroke="#D97706" stroke-width="1.2"/>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 12:.1f}" text-anchor="middle" class="lbl-xs-bold">BẾP TỪ</text>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 3:.1f}" text-anchor="middle" class="lbl-num-green-sm">{int(mw)}</text>'
                )
            else:
                plan_parts.append(
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 13:.1f}" text-anchor="middle" class="lbl-xs-bold">{_esc(m.label[:12])}</text>'
                    f'<text x="{cx:.1f}" y="{plan_top_y + ph - 3:.1f}" text-anchor="middle" class="lbl-num-green-sm">{int(mw)}</text>'
                )

            x_cur += mw

        # Right depth dimensions on Plan View
        d600_px = spec.lower_depth_mm * s_el
        plan_parts.append(
            f'<line x1="{x_end + 14:.1f}" y1="{plan_top_y:.1f}" x2="{x_end + 14:.1f}" y2="{plan_top_y + d600_px:.1f}" stroke="#334155" stroke-width="0.9"/>'
            f'<text x="{x_end + 22:.1f}" y="{plan_top_y + d600_px / 2:.1f}" text-anchor="middle" dominant-baseline="middle" '
            f'transform="rotate(-90 {x_end + 22:.1f} {plan_top_y + d600_px / 2:.1f})" class="dim-txt-sm">SÂU {int(spec.lower_depth_mm)}</text>'
        )
        if spec.category == "kitchen_cabinet" and any(m.module_type == "fridge" for m in spec.modules):
            d720_px = spec.fridge_depth_mm * s_el
            plan_parts.append(
                f'<line x1="{x_end + 34:.1f}" y1="{plan_top_y:.1f}" x2="{x_end + 34:.1f}" y2="{plan_top_y + d720_px:.1f}" stroke="#1E3A5F" stroke-width="0.9"/>'
                f'<text x="{x_end + 42:.1f}" y="{plan_top_y + d720_px / 2:.1f}" text-anchor="middle" dominant-baseline="middle" '
                f'transform="rotate(-90 {x_end + 42:.1f} {plan_top_y + d720_px / 2:.1f})" class="dim-txt-sm">LẠNH {int(spec.fridge_depth_mm)}</text>'
            )

    # --- Build Panel 5: Hardware & Open Decisions Table ---
    hw_rows: list[str] = []
    for m in spec.modules:
        if m.hardware_code or m.hardware_spec:
            key = f"{m.index} {m.label.upper()} {int(m.width_mm)}"
            val = f"{m.hardware_code} · {m.hardware_spec}" if (m.hardware_code and m.hardware_code not in m.hardware_spec) else (m.hardware_spec or m.hardware_code)
            hw_rows.append(
                f'<tr><td class="hw-key">{_esc(key)}</td><td class="hw-val">{_esc(val)}</td></tr>'
            )
    hw_rows.append(
        f'<tr><td class="hw-key">ĐIỆN</td><td class="hw-val">{_esc(spec.electrical_note)}</td></tr>'
    )
    if spec.open_decisions:
        hw_rows.append(
            f'<tr><td class="hw-key">CHỜ CHỐT</td><td class="hw-val">{_esc(" · ".join(spec.open_decisions))}</td></tr>'
        )
    prep_suffix = f" · sơ chế {_fmt_mm(prep_mm)}" if prep_mm is not None else ""
    math_badge = "" if math_check["ok"] else " (LỆCH!)"
    sum_line = f"{math_check['width_equation']}{prep_suffix}{math_badge}"

    today_str = datetime.now().strftime("%d/%m/%Y")

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>{_esc(spec.title)}</title>
<style>
  @page {{ size: 1600px 1120px; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1600px;
    height: 1120px;
    background: #F4F1E8;
    font-family: 'Segoe UI', 'Arial', 'DejaVu Sans', sans-serif;
    color: #1E293B;
    overflow: hidden;
  }}
  .sheet {{
    width: 1600px;
    height: 1120px;
    padding: 16px 22px 18px 22px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .header {{
    background: #1E3A5F;
    color: #FFFFFF;
    border-radius: 3px;
    padding: 12px 20px;
    position: relative;
    text-align: center;
  }}
  .header h1 {{
    font-size: 21px;
    font-weight: 800;
    letter-spacing: 0.4px;
    margin-bottom: 3px;
  }}
  .header .sub {{
    font-size: 12.5px;
    color: #D6E4F0;
    font-weight: 500;
  }}
  .header .meta {{
    position: absolute;
    right: 18px;
    top: 14px;
    font-size: 12px;
    color: #CBD5E1;
  }}
  .top-row {{
    display: flex;
    gap: 14px;
    height: 585px;
  }}
  .view-elev {{
    flex: 0 0 910px;
    display: flex;
    flex-direction: column;
  }}
  .view-sec {{
    flex: 1;
    display: flex;
    flex-direction: column;
  }}
  .view-title {{
    font-size: 15px;
    font-weight: 800;
    color: #1E3A5F;
    margin-bottom: 2px;
    letter-spacing: 0.2px;
  }}
  .view-sub {{
    font-size: 11.5px;
    font-weight: 400;
    color: #64748B;
    margin-left: 8px;
  }}
  .bottom-row {{
    display: flex;
    gap: 18px;
    flex: 1;
    align-items: stretch;
  }}
  .view-plan {{
    flex: 0 0 910px;
    display: flex;
    flex-direction: column;
  }}
  .plan-note {{
    font-size: 11.5px;
    color: #334155;
    margin-top: 4px;
    padding-left: 60px;
  }}
  .hw-box {{
    flex: 1;
    background: #FFFFFF;
    border: 1.6px solid #1E3A5F;
    border-radius: 2px;
    padding: 14px 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .hw-title {{
    font-size: 14.5px;
    font-weight: 800;
    color: #1E3A5F;
    border-bottom: 1px solid #CBD5E1;
    padding-bottom: 6px;
    margin-bottom: 8px;
  }}
  .hw-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
    line-height: 1.45;
  }}
  .hw-table td {{
    padding: 2.5px 4px;
    vertical-align: top;
  }}
  .hw-key {{
    width: 145px;
    font-weight: 800;
    color: #1E3A5F;
    white-space: nowrap;
  }}
  .hw-val {{
    color: #334155;
  }}
  .hw-sum {{
    margin-top: 8px;
    padding-top: 7px;
    border-top: 1px dashed #CBD5E1;
    font-size: 13px;
    font-weight: 800;
    color: #1E3A5F;
  }}
  /* SVG typography */
  .lbl-mod {{ font-size: 11px; font-weight: 800; fill: #1E293B; }}
  .lbl-sm-bold {{ font-size: 9.8px; font-weight: 700; fill: #1E293B; }}
  .lbl-xs-bold {{ font-size: 8.6px; font-weight: 700; fill: #334155; }}
  .lbl-xs {{ font-size: 8.2px; font-weight: 500; fill: #475569; }}
  .lbl-xs-muted {{ font-size: 8.5px; font-style: italic; fill: #64748B; }}
  .lbl-xs-green {{ font-size: 8.2px; font-weight: 700; fill: #1F7A5A; }}
  .lbl-teal {{ font-size: 9.2px; font-weight: 800; fill: #1D6E7A; }}
  .lbl-num-green {{ font-size: 10.5px; font-weight: 800; fill: #1F7A5A; }}
  .lbl-num-green-sm {{ font-size: 8.5px; font-weight: 800; fill: #1F7A5A; }}
  .dim-txt {{ font-size: 10.5px; font-weight: 700; fill: #1E293B; }}
  .dim-txt-sm {{ font-size: 9.2px; font-weight: 700; fill: #334155; }}
  .dim-tot {{ font-size: 12px; font-weight: 800; fill: #1E3A5F; }}
</style>
</head>
<body>
<div class="sheet">
  <div class="header">
    <h1>{_esc(spec.title)}</h1>
    <div class="sub">{_esc(spec.subtitle)}</div>
    <div class="meta">{today_str} · mm</div>
  </div>

  <div class="top-row">
    <div class="view-elev">
      <div class="view-title">1 · MẶT ĐỨNG</div>
      <svg width="910" height="560" viewBox="0 0 910 560" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="glassGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#F2F8FB"/>
            <stop offset="100%" stop-color="#E4EFF4"/>
          </linearGradient>
          <linearGradient id="metalGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#AEB8C2"/>
            <stop offset="50%" stop-color="#D2DAE2"/>
            <stop offset="100%" stop-color="#9BA7B4"/>
          </linearGradient>
        </defs>
        {"".join(el_parts)}
      </svg>
    </div>

    <div class="view-sec">
      <div class="view-title">{_esc(spec.section_aa_title)}</div>
      <svg width="310" height="545" viewBox="0 0 310 545" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <pattern id="wallHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="8" stroke="#94A3B8" stroke-width="1.2"/>
          </pattern>
        </defs>
        {sec_aa_svg}
      </svg>
    </div>

    <div class="view-sec">
      <div class="view-title">{_esc(spec.section_bb_title)}</div>
      <svg width="310" height="545" viewBox="0 0 310 545" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <pattern id="wallHatch2" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="8" stroke="#94A3B8" stroke-width="1.2"/>
          </pattern>
        </defs>
        {sec_bb_svg.replace('url(#wallHatch)', 'url(#wallHatch2)')}
      </svg>
    </div>
  </div>

  <div class="bottom-row">
    <div class="view-plan">
      <div class="view-title">
        4 · MẶT BẰNG
        <span class="view-sub">(cùng tỉ lệ &amp; thẳng hàng chiếu với mặt đứng · tường phía trên · nét đứt = tủ trên/kho sâu {int(spec.upper_depth_mm)})</span>
      </div>
      <svg width="910" height="225" viewBox="0 0 910 225" xmlns="http://www.w3.org/2000/svg">
        {"".join(plan_parts)}
      </svg>
      <div class="plan-note">{_esc(spec.construction_note)}</div>
    </div>

    <div class="hw-box">
      <div>
        <div class="hw-title">CHÚ THÍCH PHỤ KIỆN · MÃ EUROGOLD / HAFELE / BLUM</div>
        <table class="hw-table">
          {"".join(hw_rows)}
        </table>
      </div>
      <div class="hw-sum">{_esc(sum_line)}</div>
    </div>
  </div>
</div>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# MẪU 2 — Color-Coded Conceptual Zoning Diagram (HTML + SVG)
# ---------------------------------------------------------------------------

def build_concept_zoning_html(spec: ShopDrawingSpec) -> str:
    """Build crisp portrait color-coded zoning sheet matching Reference Image 2 (Mẫu 2)."""
    math_check = verify_shop_drawing_math(spec)
    prep_mm = math_check.get("prep_zone_mm")
    W = max(spec.overall_width_mm, 600.0)
    H = max(spec.overall_height_mm, 1200.0)
    base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
    upper_bot = base_top + spec.backsplash_height_mm
    upper_top = upper_bot + spec.upper_height_mm

    # Portrait SVG for color-coded elevation: 920 x 560
    x0 = 110.0
    avail_w = 770.0
    avail_h = 465.0
    s = min(avail_w / W, avail_h / H)
    draw_w = W * s
    draw_h = H * s
    x0 = 96.0 + (avail_w - draw_w) * 0.5
    y_floor = 32.0 + draw_h

    def cx_fn(mm_x: float) -> float:
        return x0 + mm_x * s

    def cy_fn(mm_z: float) -> float:
        return y_floor - mm_z * s

    svg_parts: list[str] = []
    # Left elevation level ticks (860, 1.460, 2.400/2.460, 2.800)
    tick_levels = [base_top, upper_bot, upper_top, H]
    for lv in tick_levels:
        yy = cy_fn(lv)
        svg_parts.append(
            f'<line x1="{x0 - 44:.1f}" y1="{yy:.1f}" x2="{x0:.1f}" y2="{yy:.1f}" stroke="#1E293B" stroke-width="1.3"/>'
            f'<rect x="{x0 - 52:.1f}" y="{yy - 11:.1f}" width="46" height="20" fill="#FFFFFF"/>'
            f'<text x="{x0 - 8:.1f}" y="{yy + 4:.1f}" text-anchor="end" class="lvl-txt">{_fmt_mm(lv)}</text>'
        )

    x_cur = 0.0
    for m in spec.modules:
        mw = m.width_mm
        px = cx_fn(x_cur)
        pw = mw * s
        mid_x = px + pw / 2.0
        col = m.color_hex or CONCEPT_PALETTE[(max(m.index, 1) - 1) % len(CONCEPT_PALETTE)]

        # Loft block (neutral gray) across all bays
        if spec.loft_height_mm > 0:
            lf_y = cy_fn(H)
            lf_h = spec.loft_height_mm * s
            svg_parts.append(
                f'<rect x="{px:.1f}" y="{lf_y:.1f}" width="{pw:.1f}" height="{lf_h:.1f}" '
                'fill="#E2E4E8" stroke="#1E293B" stroke-width="1.3"/>'
                f'<text x="{mid_x:.1f}" y="{lf_y + lf_h * 0.58:.1f}" text-anchor="middle" class="loft-txt">{int(spec.loft_height_mm)}</text>'
            )

        if m.zone == "full_height":
            body_y = cy_fn(upper_top)
            body_h = upper_top * s
            svg_parts.append(
                f'<rect x="{px:.1f}" y="{body_y:.1f}" width="{pw:.1f}" height="{body_h:.1f}" '
                f'fill="{col}" stroke="#1E293B" stroke-width="1.4"/>'
            )
            if m.module_type == "fridge":
                fh_mm = min(1850.0, upper_top - 420.0)
                pad_x = max(8.0, pw * 0.09)
                svg_parts.append(
                    f'<rect x="{px + pad_x:.1f}" y="{cy_fn(fh_mm):.1f}" width="{pw - 2 * pad_x:.1f}" height="{fh_mm * s:.1f}" '
                    'fill="#FFFFFF" stroke="#475569" stroke-width="1.1"/>'
                    f'<text x="{mid_x:.1f}" y="{body_y + (upper_top - fh_mm) * s * 0.56:.1f}" text-anchor="middle" class="big-num">{m.index}</text>'
                )
            else:
                svg_parts.append(
                    f'<text x="{mid_x:.1f}" y="{body_y + body_h * 0.52:.1f}" text-anchor="middle" class="big-num">{m.index}</text>'
                )
        else:
            # Plinth strip (dark gray)
            svg_parts.append(
                f'<rect x="{px:.1f}" y="{cy_fn(spec.plinth_height_mm):.1f}" width="{pw:.1f}" height="{spec.plinth_height_mm * s:.1f}" '
                'fill="#6B7280" stroke="#1E293B" stroke-width="1.2"/>'
            )
            # Lower colored block
            low_y = cy_fn(base_top)
            low_h = (base_top - spec.plinth_height_mm) * s
            svg_parts.append(
                f'<rect x="{px:.1f}" y="{low_y:.1f}" width="{pw:.1f}" height="{low_h:.1f}" '
                f'fill="{col}" stroke="#1E293B" stroke-width="1.4"/>'
                # Dark countertop top line
                f'<line x1="{px:.1f}" y1="{low_y + 1.5:.1f}" x2="{px + pw:.1f}" y2="{low_y + 1.5:.1f}" stroke="#1E293B" stroke-width="3.2"/>'
                f'<text x="{mid_x:.1f}" y="{low_y + low_h * 0.58:.1f}" text-anchor="middle" class="big-num">{m.index}</text>'
            )

            # Upper colored block
            if m.zone == "base_and_upper":
                up_y = cy_fn(upper_top)
                up_h = spec.upper_height_mm * s
                if m.has_hood or m.module_type == "cooktop":
                    # Chimney box + Hood box in clean grays matching Image 2
                    duct_h = up_h * 0.45
                    hood_h = up_h * 0.46
                    svg_parts.append(
                        f'<rect x="{px:.1f}" y="{up_y:.1f}" width="{pw:.1f}" height="{duct_h:.1f}" '
                        'fill="#DCE0E5" stroke="#1E293B" stroke-width="1.3"/>'
                        f'<text x="{mid_x:.1f}" y="{up_y + duct_h * 0.44:.1f}" text-anchor="middle" class="zone-lbl">ỐNG</text>'
                        f'<text x="{mid_x:.1f}" y="{up_y + duct_h * 0.72:.1f}" text-anchor="middle" class="zone-lbl">HÚT</text>'
                        f'<rect x="{px + 6:.1f}" y="{up_y + duct_h:.1f}" width="{pw - 12:.1f}" height="{hood_h:.1f}" '
                        'fill="#BCC2CA" stroke="#1E293B" stroke-width="1.3"/>'
                        f'<text x="{mid_x:.1f}" y="{up_y + duct_h + hood_h * 0.45:.1f}" text-anchor="middle" class="zone-lbl">HÚT</text>'
                        f'<text x="{mid_x:.1f}" y="{up_y + duct_h + hood_h * 0.72:.1f}" text-anchor="middle" class="zone-lbl">MÙI</text>'
                    )
                else:
                    svg_parts.append(
                        f'<rect x="{px:.1f}" y="{up_y:.1f}" width="{pw:.1f}" height="{up_h:.1f}" '
                        f'fill="{col}" stroke="#1E293B" stroke-width="1.4"/>'
                    )
                    if m.has_sink or m.upper_flip_up:
                        svg_parts.append(
                            f'<text x="{mid_x:.1f}" y="{up_y + up_h * 0.54:.1f}" text-anchor="middle" class="zone-lbl-lg">GIÁ BÁT</text>'
                        )

        # Width number below each module
        svg_parts.append(
            f'<text x="{mid_x:.1f}" y="{y_floor + 36:.1f}" text-anchor="middle" class="w-txt">{int(mw)}</text>'
        )
        x_cur += mw

    # Bottom baseline
    svg_parts.append(
        f'<line x1="{x0:.1f}" y1="{y_floor + 12:.1f}" x2="{x0 + draw_w:.1f}" y2="{y_floor + 12:.1f}" stroke="#1E293B" stroke-width="1.5"/>'
    )

    # Legend items
    legend_rows: list[str] = []
    for m in spec.modules:
        col = m.color_hex or CONCEPT_PALETTE[(max(m.index, 1) - 1) % len(CONCEPT_PALETTE)]
        title_line = f"{m.label.upper()} {int(m.width_mm)}"
        if m.appliance_note:
            detail_line = m.appliance_note
        elif m.hardware_code and m.hardware_spec:
            code_up = m.hardware_code.upper()
            if m.hardware_code in m.hardware_spec or code_up.startswith("BẾP"):
                detail_line = m.hardware_spec
            else:
                detail_line = f"phụ kiện {m.hardware_code} · {m.hardware_spec}"
        else:
            detail_line = m.hardware_spec or m.lower_detail or "khoang tiêu chuẩn"
        legend_rows.append(
            f"""<div class="leg-item">
              <div class="leg-badge" style="background:{col};">{m.index}</div>
              <div class="leg-body">
                <div class="leg-title">{_esc(title_line)}</div>
                <div class="leg-desc">{_esc(detail_line)}</div>
              </div>
            </div>"""
        )

    prep_text = f" · đoạn đá sơ chế chậu-bếp {_fmt_mm(prep_mm)}" if prep_mm is not None else ""
    sum_text = f"{math_check['width_equation']}{prep_text}"
    height_text = (
        f"Đỉnh {_fmt_mm(H)} = {int(base_top)} + {int(spec.backsplash_height_mm)} + "
        f"{int(spec.upper_height_mm)} + {int(spec.loft_height_mm)} kho · đo trần/dầm thật"
    )
    open_text = (
        "Chờ anh chốt: " + ", ".join(spec.open_decisions) + ". Chưa khóa cắt."
        if spec.open_decisions
        else "Chưa khóa cắt — nhắn chỉnh khoang trực tiếp hoặc bấm [Chốt phương án]."
    )

    # Dynamic height based on module count so there is never clipping or overflow
    est_height = max(1280, 720 + len(spec.modules) * 74 + 120)
    clean_title = f"TỦ BẾP DÀI {_fmt_mm(W)} — CAO {_fmt_mm(H)}" if spec.category == "kitchen_cabinet" else spec.title
    clean_sub = (
        f"Mặt đá {int(base_top)} · khoảng giữa {int(spec.backsplash_height_mm)} · "
        f"tủ trên {int(spec.upper_height_mm)} · kho {int(spec.loft_height_mm)} · Phương án v{spec.version}"
    )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<title>{_esc(clean_title)}</title>
<style>
  @page {{ size: 1000px {est_height}px; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1000px;
    min-height: {est_height}px;
    background: #FFFFFF;
    font-family: 'Segoe UI', 'Arial', 'DejaVu Sans', sans-serif;
    color: #111827;
  }}
  .page {{
    width: 1000px;
    padding: 34px 40px 32px 40px;
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .title {{
    font-size: 34px;
    font-weight: 900;
    letter-spacing: 0.4px;
    text-align: center;
    margin-bottom: 6px;
  }}
  .subtitle {{
    font-size: 18px;
    color: #374151;
    text-align: center;
    margin-bottom: 18px;
  }}
  .sec-heading {{
    font-size: 24px;
    font-weight: 900;
    letter-spacing: 0.3px;
    margin: 12px 0 18px 0;
    text-align: center;
  }}
  .legend {{
    width: 900px;
    display: flex;
    flex-direction: column;
    gap: 13px;
  }}
  .leg-item {{
    display: flex;
    align-items: flex-start;
    gap: 18px;
  }}
  .leg-badge {{
    flex: 0 0 46px;
    height: 46px;
    border: 1.6px solid #1E293B;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 22px;
    font-weight: 900;
    color: #111827;
  }}
  .leg-body {{
    flex: 1;
    padding-top: 1px;
  }}
  .leg-title {{
    font-size: 19px;
    font-weight: 800;
    color: #111827;
    line-height: 1.2;
  }}
  .leg-desc {{
    font-size: 15.5px;
    color: #374151;
    line-height: 1.38;
    margin-top: 2px;
  }}
  .footer {{
    width: 900px;
    margin-top: 22px;
    padding-top: 14px;
    border-top: 1.5px solid #E5E7EB;
    font-size: 16px;
    line-height: 1.55;
    color: #1F2937;
  }}
  .footer .open {{
    color: #B45309;
    font-weight: 700;
  }}
  /* SVG text */
  .lvl-txt {{ font-size: 15px; font-weight: 800; fill: #111827; }}
  .loft-txt {{ font-size: 15px; font-weight: 800; fill: #1F2937; }}
  .big-num {{ font-size: 24px; font-weight: 900; fill: #111827; }}
  .zone-lbl {{ font-size: 15px; font-weight: 800; fill: #111827; }}
  .zone-lbl-lg {{ font-size: 19px; font-weight: 900; fill: #111827; }}
  .w-txt {{ font-size: 18px; font-weight: 800; fill: #111827; }}
</style>
</head>
<body>
<div class="page">
  <div class="title">{_esc(clean_title)}</div>
  <div class="subtitle">{_esc(clean_sub)}</div>

  <svg width="920" height="545" viewBox="0 0 920 545" xmlns="http://www.w3.org/2000/svg">
    {"".join(svg_parts)}
  </svg>

  <div class="sec-heading">CHÚ THÍCH PHỤ KIỆN TỪNG KHOANG</div>

  <div class="legend">
    {"".join(legend_rows)}
  </div>

  <div class="footer">
    <div><strong>{_esc(sum_text)}</strong></div>
    <div>{_esc(height_text)}</div>
    <div class="open">{_esc(open_text)}</div>
  </div>
</div>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Matplotlib Fallback (for environments without Edge/Chrome)
# ---------------------------------------------------------------------------

def _render_matplotlib_fallback(
    spec: ShopDrawingSpec,
    png_out: Path,
    pdf_out: Optional[Path],
    mode: Literal["technical", "concept"] = "technical",
) -> dict[str, str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patches as patches
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["Arial", "DejaVu Sans"]
    fig = plt.figure(figsize=(14, 10) if mode == "technical" else (10, 13), dpi=150, facecolor="#F5F3EC")
    ax = fig.add_axes([0.06, 0.12, 0.88, 0.78])
    W, H = spec.overall_width_mm, spec.overall_height_mm
    ax.set_xlim(-200, W + 200)
    ax.set_ylim(-250, H + 250)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(spec.title, fontsize=13, fontweight="bold", color="#1E3A5F")
    x_cur = 0.0
    for m in spec.modules:
        col = m.color_hex if mode == "concept" else "#E8DBC8"
        ax.add_patch(patches.Rectangle((x_cur, 0), m.width_mm, H, facecolor=col, edgecolor="#334155", linewidth=1.1))
        ax.text(x_cur + m.width_mm / 2, H / 2, f"{m.index}\n{m.label}\n{int(m.width_mm)}", ha="center", va="center", fontsize=8)
        x_cur += m.width_mm
    fig.savefig(str(png_out), dpi=150)
    result = {"png_path": str(png_out), "engine": "matplotlib_fallback"}
    if pdf_out:
        fig.savefig(str(pdf_out))
        result["pdf_path"] = str(pdf_out)
    plt.close(fig)
    return result


# ---------------------------------------------------------------------------
# Public Render APIs
# ---------------------------------------------------------------------------

def render_shop_drawing_sheet(
    spec: ShopDrawingSpec,
    png_path: str | Path,
    pdf_path: Optional[str | Path] = None,
    save_html_path: Optional[str | Path] = None,
) -> dict[str, str]:
    """Render MẪU 1 — 4-view Architectural Technical Shop Drawing (2x PNG + Vector PDF)."""
    png_out = Path(png_path)
    png_out.parent.mkdir(parents=True, exist_ok=True)
    pdf_out = Path(pdf_path) if pdf_path else None

    html_doc = build_technical_4view_html(spec)
    if save_html_path:
        hp = Path(save_html_path)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(html_doc, encoding="utf-8")

    ok = _render_html_via_browser(
        html_doc,
        png_path=png_out,
        pdf_path=pdf_out,
        width_px=1600,
        height_px=1120,
        scale_factor=2.0,
    )
    if ok:
        result: dict[str, str] = {"png_path": str(png_out), "engine": "vector_svg_browser"}
        if pdf_out and pdf_out.exists():
            result["pdf_path"] = str(pdf_out)
        if save_html_path:
            result["html_path"] = str(save_html_path)
        return result

    return _render_matplotlib_fallback(spec, png_out, pdf_out, mode="technical")


def render_concept_zoning_sheet(
    spec: ShopDrawingSpec,
    png_path: str | Path,
    pdf_path: Optional[str | Path] = None,
    save_html_path: Optional[str | Path] = None,
) -> dict[str, str]:
    """Render MẪU 2 — Color-Coded Conceptual Zoning Sheet (2x PNG + optional Vector PDF)."""
    png_out = Path(png_path)
    png_out.parent.mkdir(parents=True, exist_ok=True)
    pdf_out = Path(pdf_path) if pdf_path else None

    html_doc = build_concept_zoning_html(spec)
    if save_html_path:
        hp = Path(save_html_path)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(html_doc, encoding="utf-8")

    est_height = max(1280, 720 + len(spec.modules) * 74 + 120)
    ok = _render_html_via_browser(
        html_doc,
        png_path=png_out,
        pdf_path=pdf_out,
        width_px=1000,
        height_px=est_height,
        scale_factor=2.0,
    )
    if ok:
        result: dict[str, str] = {"png_path": str(png_out), "engine": "vector_svg_browser"}
        if pdf_out and pdf_out.exists():
            result["pdf_path"] = str(pdf_out)
        if save_html_path:
            result["html_path"] = str(save_html_path)
        return result

    return _render_matplotlib_fallback(spec, png_out, pdf_out, mode="concept")


def shop_spec_to_sketchup_payload(spec: ShopDrawingSpec) -> dict[str, Any]:
    """Convert an approved 4-view ShopDrawingSpec into exact millimeter SketchUp 3D modules."""
    items = []
    x_cur = 0.0
    base_top = spec.plinth_height_mm + spec.lower_body_height_mm + spec.countertop_thickness_mm
    upper_bot = base_top + spec.backsplash_height_mm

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
