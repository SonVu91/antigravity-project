"""Default Golden Specs for All 5 Interior Furniture Categories & Multi-Wall Kitchens (I / L / U / Island).

Categories supported out of the box (extensible via Category Registry):
  1. kitchen_cabinet  — Tủ bếp (Chữ I, Chữ L, Chữ U, Chữ L + Đảo bếp)
  2. wardrobe         — Tủ quần áo kịch trần
  3. tv_console       — Kệ TV & Vách trang trí phòng khách
  4. wall_panel       — Vách ốp đầu giường & Tab đầu giường
  5. study_desk       — Bàn làm việc / Bàn học & Hệ giá sách kịch trần
"""
from __future__ import annotations

from typing import Optional

from agents.shop_drawing import ShopDrawingSpec, ShopModule, ShopWing, _fmt_mm

CORE_TEMPLATE_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("kitchen_cabinet", "Tủ bếp kịch trần"),
    ("wardrobe", "Tủ quần áo kịch trần"),
    ("tv_console", "Kệ TV & Vách phòng khách"),
    ("wall_panel", "Vách ốp đầu giường & Tab"),
    ("study_desk", "Bàn làm việc & Giá sách kịch trần"),
)


def build_default_wardrobe_2400_spec(width_mm: float = 2400.0, height_mm: float = 2700.0) -> ShopDrawingSpec:
    """Golden Reference Wardrobe 2.400 × 2.700 (3 modules × 800mm, 6 swing doors × 400mm <= 600mm)."""
    scale = width_mm / 2400.0
    widths = [round(w * scale / 10.0) * 10.0 for w in (800, 800, 800)]
    widths[-1] += round(width_mm - sum(widths), 1)
    loft_h = max(0.0, round(height_mm - (80 + 2170), 1))
    main_h = height_mm - 80 - loft_h

    return ShopDrawingSpec(
        title=f"BẢN VẼ BỔ KỸ THUẬT TỦ ÁO KỊCH TRẦN DÀI {_fmt_mm(width_mm)} × CAO {_fmt_mm(height_mm)}",
        subtitle=(
            f"Sâu phủ bì 600 (lọt 564) · chân 80 · khoang chính {int(main_h)} · tủ kho {int(loft_h)} · "
            "cánh mở ≤ 450mm chống xệ bản lề · chưa khóa cắt"
        ),
        category="wardrobe",
        template_id="golden_wardrobe_2400_v1",
        overall_width_mm=width_mm,
        overall_height_mm=height_mm,
        lower_depth_mm=600.0,
        carcass_depth_mm=580.0,
        upper_depth_mm=600.0,
        plinth_height_mm=80.0,
        plinth_recess_mm=0.0,
        lower_body_height_mm=main_h,
        countertop_thickness_mm=0.0,
        backsplash_height_mm=0.0,
        upper_height_mm=0.0,
        loft_height_mm=loft_h,
        board_thickness_mm=17.0,
        door_gap_mm=2.0,
        modules=[
            ShopModule(
                index=1,
                label="TREO DÀI",
                width_mm=widths[0],
                zone="full_height",
                module_type="wardrobe_hang_long",
                lower_detail="TREO ĐỒ DÀI\n1.450 + HỘC GẤP",
                upper_detail=f"KHO {int(loft_h)}",
                hardware_code="SUỐT OVAL + HAFELE",
                hardware_spec="thanh suốt treo inox oval + bản lề giảm chấn Hafele (2 cánh mở 400mm)",
            ),
            ShopModule(
                index=2,
                label="TREO NGẮN 2 TẦNG",
                width_mm=widths[1],
                zone="full_height",
                module_type="wardrobe_hang_double",
                lower_detail="TREO ÁO 950\nTREO QUẦN 950",
                upper_detail=f"KHO {int(loft_h)}",
                hardware_code="2 SUỐT + ĐÈN LED",
                hardware_spec="2 thanh suốt treo ngắn + đèn LED cảm biến mở cánh 12V (2 cánh 400mm)",
            ),
            ShopModule(
                index=3,
                label="NGĂN KÉO & GẤP",
                width_mm=widths[2],
                zone="full_height",
                module_type="wardrobe_drawers",
                lower_detail="3 HỘC GẤP\n3 NGĂN KÉO ÂM",
                upper_detail=f"KHO {int(loft_h)}",
                hardware_code="RAY BI 3 TẦNG 450",
                hardware_spec="3 ngăn kéo âm (cao 180/ngăn, ray giảm chấn 450mm) + 3 đợt gấp đồ trên",
                lower_drawers=3,
            ),
        ],
        section_aa_title="2 · MẶT CẮT A-A QUA BUỒNG TREO",
        section_aa_notes=[
            f"KHO {int(loft_h)} sâu 600 (chăn màn)",
            "SUỐT TREO OVAL cách nóc 80",
            "SÂU LỌT ≥ 550 (không vướng vai áo)",
            "HẬU 9MM LỒNG RÃNH",
            "CHÂN ĐẾ 80MM",
        ],
        section_bb_title="3 · MẶT CẮT B-B QUA NGĂN KÉO",
        section_bb_notes=[
            f"KHO {int(loft_h)} sâu 600",
            "3 ĐỢT GẤP cách nhau 350mm",
            "3 NGĂN KÉO ÂM ray giảm chấn 450",
            "CÁNH PHỦ NGOÀI khe 2-3mm",
            "CHÂN ĐẾ 80MM",
        ],
        construction_note=(
            "Ván MDF lõi xanh 18mm · hậu 9mm lồng rãnh · 6 cánh mở rộng 400mm (≤600mm chống xệ) · "
            "bản lề giảm chấn 4 cái/cánh cao"
        ),
        electrical_note="nguồn chờ LED tủ áo 12V trên nóc kho + công tắc cảm biến mở cánh",
        open_decisions=[
            "cánh gỗ kín hay cánh kính khung nhôm",
            "tay nắm dài hay vát cạnh",
            "chiều cao trần thạch cao thực tế",
        ],
    )


def build_default_tv_console_3200_spec(width_mm: float = 3200.0, height_mm: float = 2700.0) -> ShopDrawingSpec:
    """Golden Reference TV Console & Living Room Feature Wall 3.200 × 2.700."""
    scale = width_mm / 3200.0
    w_side = round(700 * scale / 10.0) * 10.0
    w_mid = round(width_mm - 2 * w_side, 1)

    return ShopDrawingSpec(
        title=f"BẢN VẼ BỔ KỸ THUẬT KỆ TV & VÁCH PHÒNG KHÁCH DÀI {_fmt_mm(width_mm)} × CAO {_fmt_mm(height_mm)}",
        subtitle=(
            "Kệ TV treo cao 350 (cách sàn 200) sâu 400 · mảng đá PVC trung tâm + 2 bên lam sóng · "
            "LED hắt khe âm · chưa khóa cắt"
        ),
        category="tv_console",
        template_id="golden_tv_console_3200_v1",
        overall_width_mm=width_mm,
        overall_height_mm=height_mm,
        lower_depth_mm=400.0,
        carcass_depth_mm=380.0,
        upper_depth_mm=60.0,
        plinth_height_mm=200.0,
        plinth_recess_mm=0.0,
        lower_body_height_mm=350.0,
        countertop_thickness_mm=18.0,
        backsplash_height_mm=1450.0,
        upper_height_mm=max(200.0, height_mm - 2018.0),
        loft_height_mm=0.0,
        board_thickness_mm=17.0,
        door_gap_mm=2.0,
        modules=[
            ShopModule(
                index=1,
                label="LAM SÓNG TRÁI",
                width_mm=w_side,
                zone="full_height",
                module_type="tv_fluted_panel",
                lower_detail="KỆ TREO\nNGĂN KÉO",
                upper_detail="VÁCH LAM SÓNG\n+ LED KHE",
                hardware_code="LAM SÓNG + LED",
                hardware_spec="lam sóng gỗ nhựa/MDF vân gỗ + khe hắt LED nhôm định hình 3000K",
            ),
            ShopModule(
                index=2,
                label="MẢNG ĐÁ & TV 65\"",
                width_mm=w_mid,
                zone="base_and_upper",
                module_type="tv_center_wall",
                lower_detail="KỆ TV TREO 3 KHOANG\nHỘC THIẾT BỊ + GEN DÂY",
                upper_detail="ỐP ĐÁ PVC VÂN MÂY\nTV 65\" (TÂM 1.100)",
                hardware_code="RAY GIẢM CHẤN + GEN Ø60",
                hardware_spec="kệ treo sâu 400 (chịu lực bằng ke chữ L âm tường) · ống gen luồn dây HDMI Ø60",
            ),
            ShopModule(
                index=3,
                label="LAM SÓNG PHẢI",
                width_mm=w_side,
                zone="full_height",
                module_type="tv_fluted_panel",
                lower_detail="KỆ TREO\nNGĂN KÉO",
                upper_detail="VÁCH LAM SÓNG\n+ NẸP INOX",
                hardware_code="LAM SÓNG + NẸP T",
                hardware_spec="lam sóng đồng bộ bên trái + nẹp inox T10 vàng xước ngăn mảng đá",
            ),
        ],
        section_aa_title="2 · MẶT CẮT A-A QUA LAM SÓNG",
        section_aa_notes=[
            "KHUNG XƯƠNG 20mm + LAM SÓNG 25mm",
            "KHE HẮT LED NHÔM 3000K",
            "KỆ TV TREO cao 350 sâu 400",
            "CÁCH SÀN 200 (robot hút bụi)",
        ],
        section_bb_title="3 · MẶT CẮT B-B QUA TV & KỆ",
        section_bb_notes=[
            "TÂM TV cao ~1.100 (ngang tầm mắt)",
            "ỐNG GEN Ø60 luồn dây âm tường",
            "KỆ TREO ke chịu lực + cánh vát 45°",
            "Ổ CẮM + MẠNG LAN sau kệ cao 350",
        ],
        construction_note=(
            "Kệ TV treo cao 350 cách sàn 200 (robot hút bụi đi lọt) · ván 18mm chống ẩm · "
            "cánh vát 45° không tay nắm · chừa ống gen Ø60 sau TV"
        ),
        electrical_note="ổ cắm 4 chấu + mạng LAN trong khoang kệ cao 350; ổ chờ sau TV cao 1.100; nguồn LED 12V",
        open_decisions=[
            "kích thước TV thực tế (55 / 65 / 75 inch)",
            "chất liệu mảng giữa (PVC vân đá hay gỗ Melamine)",
            "kệ treo hay kệ đặt bệt sàn",
        ],
    )


def build_default_wall_panel_3000_spec(width_mm: float = 3000.0, height_mm: float = 2700.0) -> ShopDrawingSpec:
    """Golden Reference Bedroom Headboard Wall Panel & Nightstands 3.000 × 2.700."""
    scale = width_mm / 3000.0
    w_tab = round(600 * scale / 10.0) * 10.0
    w_bed = round(width_mm - 2 * w_tab, 1)

    return ShopDrawingSpec(
        title=f"BẢN VẼ BỔ KỸ THUẬT VÁCH ĐẦU GIƯỜNG & TAB DÀI {_fmt_mm(width_mm)} × CAO {_fmt_mm(height_mm)}",
        subtitle=(
            "Mảng bọc nỉ/da trung tâm 1.800 (cao 1.100) · 2 bên nan gỗ + nẹp inox + LED hắt · "
            "2 tab treo 500×400 · chưa khóa cắt"
        ),
        category="wall_panel",
        template_id="golden_wall_panel_3000_v1",
        overall_width_mm=width_mm,
        overall_height_mm=height_mm,
        lower_depth_mm=400.0,
        carcass_depth_mm=380.0,
        upper_depth_mm=50.0,
        plinth_height_mm=200.0,
        plinth_recess_mm=0.0,
        lower_body_height_mm=300.0,
        countertop_thickness_mm=18.0,
        backsplash_height_mm=600.0,
        upper_height_mm=max(400.0, height_mm - 1118.0),
        loft_height_mm=0.0,
        board_thickness_mm=17.0,
        door_gap_mm=2.0,
        modules=[
            ShopModule(
                index=1,
                label="TAB TRÁI & NAN GỖ",
                width_mm=w_tab,
                zone="full_height",
                module_type="bed_side_tab",
                lower_detail="TAB TREO 1 NGĂN\nỔ CẮM + CT 650",
                upper_detail="NAN GỖ + LED\nĐÈN THẢ TAB",
                hardware_code="RAY GIẢM CHẤN 350",
                hardware_spec="tab treo sâu 400 (mặt cao 500) + ổ cắm & công tắc 2 chiều cao 650mm",
            ),
            ShopModule(
                index=2,
                label="VÁCH BỌC NỈ GIƯỜNG",
                width_mm=w_bed,
                zone="base_and_upper",
                module_type="bed_headboard",
                lower_detail="ĐẦU GIƯỜNG 1.800\nBỌC NỈ CHIA MÚI",
                upper_detail="VÁCH MELAMINE + NẸP INOX\nKHE LED HẮT 3000K",
                hardware_code="NỈ/DA + NẸP T10",
                hardware_spec="vách bọc nỉ/da dày 45mm (cao tới 1.150) + nẹp inox T10 + LED thanh nhôm 3000K",
            ),
            ShopModule(
                index=3,
                label="TAB PHẢI & NAN GỖ",
                width_mm=w_tab,
                zone="full_height",
                module_type="bed_side_tab",
                lower_detail="TAB TREO 1 NGĂN\nỔ CẮM + CT 650",
                upper_detail="NAN GỖ + LED\nĐÈN THẢ TAB",
                hardware_code="RAY GIẢM CHẤN 350",
                hardware_spec="tab treo đối xứng bên trái + ổ cắm sạc điện thoại & công tắc đèn ngủ cao 650mm",
            ),
        ],
        section_aa_title="2 · MẶT CẮT A-A QUA ĐẦU GIƯỜNG",
        section_aa_notes=[
            "VÁCH MELAMINE trên + KHE LED 3000K",
            "MẢNG BỌC NỈ/DA dày 45mm (cao 1.150)",
            "CỐT NỆM GIƯỜNG cao ~500mm",
            "KHUNG XƯƠNG BẮT TƯỜNG chắc chắn",
        ],
        section_bb_title="3 · MẶT CẮT B-B QUA TAB ĐẦU GIƯỜNG",
        section_bb_notes=[
            "NAN GỖ 25mm + LED hắt viền",
            "Ổ CẮM & CÔNG TẮC 2 CHIỀU cao 650",
            "TAB TREO cao 300 sâu 400 (mặt 500)",
            "CÁCH SÀN 200 dễ vệ sinh",
        ],
        construction_note=(
            "Vách ốp cốt MDF 18mm + khung xương chống ẩm · mảng bọc nỉ/da rời bắt ke móc dễ tháo vệ sinh · "
            "chừa chính xác đế âm ổ cắm 2 bên tab cao 650mm"
        ),
        electrical_note="2 cụm ổ cắm + công tắc 2 chiều hai bên tab cao 650; dây chờ LED hắt khe đầu giường 12V",
        open_decisions=[
            "khổ giường (1m6×2m hay 1m8×2m)",
            "màu vải nỉ / da bọc đầu giường",
            "có đèn thả 2 bên tab hay đèn tường gắn vách",
        ],
    )


def build_default_study_desk_2000_spec(width_mm: float = 2000.0, height_mm: float = 2700.0) -> ShopDrawingSpec:
    """Golden Reference Study Desk & Overhead Bookshelf 2.000 × 2.700."""
    scale = width_mm / 2000.0
    w_ped = round(450 * scale / 10.0) * 10.0
    w_tall = round(450 * scale / 10.0) * 10.0
    w_desk = round(width_mm - w_ped - w_tall, 1)
    loft_h = max(0.0, round(height_mm - (750 + 600 + 950), 1))

    return ShopDrawingSpec(
        title=f"BẢN VẼ BỔ KỸ THUẬT BÀN LÀM VIỆC & GIÁ SÁCH DÀI {_fmt_mm(width_mm)} × CAO {_fmt_mm(height_mm)}",
        subtitle=(
            f"Mặt bàn cao 750 sâu 600 · khoảng giữa 600 · giá sách trên 950 (sâu 300) · kho {int(loft_h)} · "
            "LED gầm tủ học bài · chưa khóa cắt"
        ),
        category="study_desk",
        template_id="golden_study_desk_2000_v1",
        overall_width_mm=width_mm,
        overall_height_mm=height_mm,
        lower_depth_mm=600.0,
        carcass_depth_mm=580.0,
        upper_depth_mm=300.0,
        plinth_height_mm=60.0,
        plinth_recess_mm=0.0,
        lower_body_height_mm=665.0,
        countertop_thickness_mm=25.0,
        backsplash_height_mm=600.0,
        upper_height_mm=950.0,
        loft_height_mm=loft_h,
        board_thickness_mm=17.0,
        door_gap_mm=2.0,
        modules=[
            ShopModule(
                index=1,
                label="HỘC NGĂN KÉO",
                width_mm=w_ped,
                zone="base_and_upper",
                module_type="desk_pedestal",
                lower_detail="3 NGĂN KÉO\nHỒ SƠ",
                upper_detail="ĐỢT SÁCH 3 TẦNG\nH=310/Ô",
                hardware_code="3 RAY GIẢM CHẤN 450",
                hardware_spec="3 ngăn kéo hồ sơ ray bi giảm chấn 450mm + khoang sách trên sâu 300mm",
                lower_drawers=3,
            ),
            ShopModule(
                index=2,
                label="BÀN & GIÁ SÁCH",
                width_mm=w_desk,
                zone="base_and_upper",
                module_type="desk_kneehole",
                lower_detail="GẦM BÀN NGỒI\nRỘNG ≥ 900 · CAO 750",
                upper_detail="GIÁ SÁCH MỞ 3 TẦNG\n+ LED GẦM TỦ 4000K",
                hardware_code="NẮP LUỒN DÂY Ø60 + LED",
                hardware_spec="mặt bàn ván 25mm (cao 750) + nắp luồn dây Ø60 + đèn LED thanh nhôm 4000K gầm giá sách",
            ),
            ShopModule(
                index=3,
                label="TỦ HỒ SƠ ĐỨNG",
                width_mm=w_tall,
                zone="full_height",
                module_type="tall_pantry",
                lower_detail="TỦ CÁNH KÍNH\nĐỂ SÁCH/HỒ SƠ",
                upper_detail=f"KHO {int(loft_h)}",
                hardware_code="BẢN LỀ GIẢM CHẤN",
                hardware_spec="tủ hồ sơ đứng 5 đợt chia đều (lọt cao 330mm vừa bìa còng A4)",
            ),
        ],
        section_aa_title="2 · MẶT CẮT A-A QUA BÀN & GIÁ SÁCH",
        section_aa_notes=[
            f"KHO {int(loft_h)} sâu 300",
            "GIÁ SÁCH 3 TẦNG (ô cao 310 vừa A4)",
            "LED THANH NHÔM 4000K gầm tủ",
            "MẶT BÀN CAO 750 · DÀY 25 · SÂU 600",
            "GẦM THOÁNG ĐỂ CHÂN + Ổ ĐIỆN GẦM",
        ],
        section_bb_title="3 · MẶT CẮT B-B QUA HỘC NGĂN KÉO",
        section_bb_notes=[
            f"KHO {int(loft_h)} sâu 300",
            "ĐỢT SÁCH TRÊN sâu 300",
            "3 NGĂN KÉO ray bi giảm chấn 450",
            "NẮP LUỒN DÂY Ø60 góc mặt bàn",
        ],
        construction_note=(
            "Mặt bàn ván 25mm (hoặc chập đôi 36mm chống võng nhịp >1.100mm) · giá sách sâu 300mm bắt tắc kê chịu lực · "
            "khe cánh 2-3mm, chỉ dán cạnh 2mm mặt bàn"
        ),
        electrical_note="ổ cắm 4 chấu + mạng LAN dưới gầm bàn cao 500; ổ chờ đèn LED gầm giá sách cao 1.350",
        open_decisions=[
            "hộc ngăn kéo đặt bên trái hay bên phải",
            "giá sách trên để mở hoàn toàn hay làm cánh kính chống bụi",
            "có cần hộc đặt cây máy tính PC không",
        ],
    )


def build_default_kitchen_L_spec(
    wing_a_mm: float = 3600.0,
    wing_b_mm: float = 2400.0,
    height_mm: float = 2800.0,
    with_island: bool = False,
    island_mm: float = 1800.0,
) -> ShopDrawingSpec:
    """Golden Multi-Wall L-Shaped (or L + Island) Kitchen Spec with corner dead-zone 600mm."""
    base_spec = build_default_kitchen_4000_spec_scaled(wing_a_mm, height_mm)
    # Wing A: Fridge (800) + Rice (300) + Sink (800) + Knife (350) + Pots (750) + Corner (600) = 3600
    wa_scale = wing_a_mm / 3600.0
    wa_w = [round(x * wa_scale / 10.0) * 10.0 for x in (800, 300, 800, 350, 750, 600)]
    wa_w[-1] = 600.0  # Keep corner return exact 600mm
    wa_w[4] += round(wing_a_mm - sum(wa_w), 1)

    wing_a_mods = [
        ShopModule(index=1, label="TỦ LẠNH", width_mm=wa_w[0], zone="full_height", module_type="fridge", lower_detail="TỦ LẠNH", upper_detail="KHO TRÊN TỦ LẠNH\nsâu 650 · hở ≥100", appliance_note="máy rộng ≤714, sâu ≤670"),
        ShopModule(index=2, label="GẠO", width_mm=wa_w[1], zone="base_and_upper", module_type="rice", lower_detail="GẠO", hardware_code="EGA300", hardware_spec="260×390×480"),
        ShopModule(index=3, label="CHẬU 2 HỐ", width_mm=wa_w[2], zone="base_and_upper", module_type="sink", lower_detail="CHẬU 2 HỐ", upper_detail="CÁNH LẬT ↑\nGIÁ BÁT EPV9080", hardware_code="EPV9080", hardware_spec="763×265×546 · pittong; dưới: lọc nước + thùng rác", upper_flip_up=True, has_sink=True),
        ShopModule(index=4, label="DAO THỚT", width_mm=wa_w[3], zone="base_and_upper", module_type="prep_knife", lower_detail="THỚT", hardware_code="EP35", hardware_spec="310×475×455 — sát chậu"),
        ShopModule(index=5, label="SƠ CHẾ / MRB", width_mm=wa_w[4], zone="base_and_upper", module_type="dishwasher", lower_detail="MÁY RỬA BÁT", hardware_code="MRB 600", hardware_spec="máy rửa bát 600 + khoang phụ nối góc"),
        ShopModule(index=6, label="GÓC CHẾT", width_mm=wa_w[5], zone="base_and_upper", module_type="corner_dead", lower_detail="GÓC L 600", hardware_code="MÂM XOAY / GÓC", hardware_spec="góc giao nhánh B sâu 600 (chừa nẹp góc 50mm chống cấn cánh)"),
    ]

    # Wing B (excluding 600mm shared corner already counted on Wing A): Cooktop + Spice + Pots + Tall Oven
    wb_net = max(1200.0, wing_b_mm - 600.0)
    wb_w = [round(wb_net * r / 10.0) * 10.0 for r in (0.39, 0.22, 0.39)]
    wb_w[-1] += round(wb_net - sum(wb_w), 1)
    wing_b_mods = [
        ShopModule(index=7, label="XOONG NỒI", width_mm=wb_w[0], zone="base_and_upper", module_type="pots_drawers", lower_detail="NGĂN ĐŨA 150\nXOONG\nXOONG", hardware_code="EPV6070", hardware_spec="giá xoong nồi 2 tầng + ngăn đũa", lower_drawers=3),
        ShopModule(index=8, label="BẾP TỪ", width_mm=wb_w[1] + 200 if wb_w[1] < 650 else wb_w[1], zone="base_and_upper", module_type="cooktop", lower_detail="NGĂN NÓNG\nBẾP TỪ", upper_detail="HÚT MÙI 700\nđáy 1.510", hardware_code="BẾP 700", hardware_spec="mặt bếp 680-730 · hút 700 đáy 1.510", has_cooktop=True, has_hood=True),
        ShopModule(index=9, label="GIA VỊ", width_mm=max(250.0, wb_w[2] - (200 if wb_w[1] < 650 else 0)), zone="base_and_upper", module_type="spice", lower_detail="VỊ", hardware_code="EP30B", hardware_spec="260×475×465 — cạnh bếp"),
    ]
    # Re-balance Wing B exact sum == wb_net
    drift_b = round(wb_net - sum(m.width_mm for m in wing_b_mods), 1)
    wing_b_mods[0].width_mm = round(wing_b_mods[0].width_mm + drift_b, 1)

    wings = [
        ShopWing(wing_id="A", label=f"NHÁNH A — TƯỜNG CHẬU ({_fmt_mm(wing_a_mm)})", length_mm=wing_a_mm, depth_mm=600.0, modules=wing_a_mods),
        ShopWing(wing_id="B", label=f"NHÁNH B — TƯỜNG BẾP ({_fmt_mm(wing_b_mm)} phủ bì / {_fmt_mm(wb_net)} nối góc)", length_mm=wb_net, depth_mm=600.0, corner_dead_mm=600.0, modules=wing_b_mods),
    ]

    if with_island:
        isl_w = [round(island_mm / 3.0 / 10.0) * 10.0] * 3
        isl_w[-1] += round(island_mm - sum(isl_w), 1)
        wings.append(
            ShopWing(
                wing_id="ISLAND",
                label=f"ĐẢO BẾP / QUẦY BAR ({_fmt_mm(island_mm)} × SÂU 800)",
                length_mm=island_mm,
                depth_mm=800.0,
                modules=[
                    ShopModule(index=10, label="NGĂN KÉO ĐẢO", width_mm=isl_w[0], zone="base_only", module_type="pots_drawers", lower_detail="NGĂN KÉO\nĐẢO", hardware_code="RAY 500", hardware_spec="ngăn kéo đồ khô/bát đĩa", lower_drawers=3),
                    ShopModule(index=11, label="SOẠN ĐỒ ĐẢO", width_mm=isl_w[1], zone="base_only", module_type="generic", lower_detail="KHOANG ĐẢO", hardware_code="CÁNH MỞ", hardware_spec="khoang lưu trữ + ổ điện âm mặt đá"),
                    ShopModule(index=12, label="BAR / RƯỢU", width_mm=isl_w[2], zone="base_only", module_type="generic", lower_detail="QUẦY BAR", hardware_code="ĐỢT RƯỢU", hardware_spec="mặt đá đua ra 250mm ngồi ghế bar"),
                ],
            )
        )

    shape = "L_island" if with_island else "L"
    shape_lbl = "CHỮ L + ĐẢO BẾP" if with_island else "CHỮ L"
    base_spec.layout_shape = shape
    base_spec.wings = wings
    base_spec.modules = [m for w in wings for m in w.modules]
    base_spec.overall_width_mm = sum(w.length_mm for w in wings)
    base_spec.title = f"BẢN VẼ BỔ KỸ THUẬT TỦ BẾP {shape_lbl} ({_fmt_mm(wing_a_mm)} × {_fmt_mm(wing_b_mm)}) · CAO {_fmt_mm(height_mm)}"
    base_spec.subtitle = (
        f"Mặt đá 860 · khoảng giữa 600 · tủ trên {int(base_spec.upper_height_mm)} · tủ kho {int(base_spec.loft_height_mm)} · "
        f"góc L chừa nẹp 50mm · chưa khóa cắt"
    )
    return base_spec


def build_default_kitchen_U_spec(
    wing_a_mm: float = 3400.0,
    wing_b_mm: float = 2400.0,
    wing_c_mm: float = 2200.0,
    height_mm: float = 2800.0,
) -> ShopDrawingSpec:
    """Golden Multi-Wall U-Shaped Kitchen Spec (3 wings A + B + C)."""
    spec = build_default_kitchen_L_spec(wing_a_mm=wing_a_mm, wing_b_mm=wing_b_mm, height_mm=height_mm, with_island=False)
    wc_net = max(1000.0, wing_c_mm - 600.0)
    w1 = round(wc_net * 0.5 / 10.0) * 10.0
    w2 = round(wc_net - w1, 1)
    wing_c = ShopWing(
        wing_id="C",
        label=f"NHÁNH C — QUẦY SOẠN / TỦ KHÔ ({_fmt_mm(wing_c_mm)} phủ bì / {_fmt_mm(wc_net)} nối góc)",
        length_mm=wc_net,
        depth_mm=600.0,
        corner_dead_mm=600.0,
        modules=[
            ShopModule(index=10, label="SOẠN ĐỒ", width_mm=w1, zone="base_only", module_type="pots_drawers", lower_detail="NGĂN KÉO\nSOẠN ĐỒ", hardware_code="RAY 500", hardware_spec="khoang soạn đồ + ổ cắm máy pha cafe", lower_drawers=3),
            ShopModule(index=11, label="TỦ LÒ / KHÔ", width_mm=w2, zone="full_height", module_type="oven_tower", lower_detail="TỦ LÒ NƯỚNG\nVI SÓNG", hardware_code="KHOANG LÒ 600", hardware_spec="khoang lò nướng + lò vi sóng âm tủ + ngăn kéo dưới"),
        ],
    )
    spec.layout_shape = "U"
    spec.wings.append(wing_c)
    spec.modules = [m for w in spec.wings for m in w.modules]
    spec.overall_width_mm = sum(w.length_mm for w in spec.wings)
    spec.title = f"BẢN VẼ BỔ KỸ THUẬT TỦ BẾP CHỮ U ({_fmt_mm(wing_a_mm)} × {_fmt_mm(wing_b_mm)} × {_fmt_mm(wing_c_mm)}) · CAO {_fmt_mm(height_mm)}"
    return spec


def build_default_kitchen_4000_spec_scaled(width_mm: float = 4000.0, height_mm: float = 2800.0) -> ShopDrawingSpec:
    from agents.shop_drawing import build_default_kitchen_4000_spec

    return build_default_kitchen_4000_spec(width_mm=width_mm, height_mm=height_mm)


def build_default_spec_for_category(
    category: str,
    width_mm: Optional[float] = None,
    height_mm: Optional[float] = None,
    layout_shape: str = "I",
) -> ShopDrawingSpec:
    """Unified factory returning the Golden Reference spec for any of the 5 core furniture categories."""
    cat = (category or "kitchen_cabinet").lower()
    if cat == "kitchen_cabinet":
        if layout_shape == "L":
            return build_default_kitchen_L_spec(width_mm or 3600.0, 2400.0, height_mm or 2800.0, with_island=False)
        if layout_shape == "L_island":
            return build_default_kitchen_L_spec(width_mm or 3600.0, 2400.0, height_mm or 2800.0, with_island=True)
        if layout_shape == "U":
            return build_default_kitchen_U_spec(width_mm or 3400.0, 2400.0, 2200.0, height_mm or 2800.0)
        return build_default_kitchen_4000_spec_scaled(width_mm or 4000.0, height_mm or 2800.0)
    if cat == "wardrobe":
        return build_default_wardrobe_2400_spec(width_mm or 2400.0, height_mm or 2700.0)
    if cat == "tv_console":
        return build_default_tv_console_3200_spec(width_mm or 3200.0, height_mm or 2700.0)
    if cat == "wall_panel":
        return build_default_wall_panel_3000_spec(width_mm or 3000.0, height_mm or 2700.0)
    if cat == "study_desk":
        return build_default_study_desk_2000_spec(width_mm or 2000.0, height_mm or 2700.0)
    return build_default_kitchen_4000_spec_scaled(width_mm or 4000.0, height_mm or 2800.0)
