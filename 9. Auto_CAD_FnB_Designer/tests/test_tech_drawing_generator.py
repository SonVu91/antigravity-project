"""Stage 3 reverse-verification tests: BrandManager (rebranding), MB-01..MB-04 DXF, BOQ.xlsx & Phase 3 Scorecard."""

from __future__ import annotations

from pathlib import Path

import ezdxf
from openpyxl import load_workbook

from core.brand_manager import create_derived_brand_profile, list_brands, load_brand_standards
from core.dxf_exporter import export_layout_plan_dxf
from core.site_parser import create_site_template_dxf, parse_site_dxf
from core.space_planner import generate_layout_options
from core.tech_drawing_generator import generate_technical_drawings

ROOT = Path(__file__).resolve().parent.parent
BRANDS_ROOT = ROOT / "brands"


def test_end_to_end_rebrand_pho_bat_dan_mb01_mb04_and_boq(tmp_path: Path) -> None:
    """Full round-trip: site -> layout_chot (with manual wall & unknown block) -> MB-01..MB-04 + BOQ for Phở Bát Đàn."""
    if not (BRANDS_ROOT / "pho_ly_quoc_su" / "brand_standards.json").is_file():
        return

    # 1. Create derived brand profile "Phở Bát Đàn" in temp brands root inheriting real pho_ly_quoc_su
    temp_brands = tmp_path / "brands"
    # Copy real pho_ly_quoc_su standards pointer by creating a symlink-free lightweight copy of json + blocks
    base_dir = temp_brands / "pho_ly_quoc_su"
    (base_dir / "blocks").mkdir(parents=True)
    (base_dir / "brand_standards.json").write_text(
        (BRANDS_ROOT / "pho_ly_quoc_su" / "brand_standards.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (base_dir / "blocks" / "master_blocks.dxf").write_bytes(
        (BRANDS_ROOT / "pho_ly_quoc_su" / "blocks" / "master_blocks.dxf").read_bytes()
    )

    create_derived_brand_profile(
        brands_root=temp_brands,
        brand_id="pho_bat_dan",
        brand_name="Phở Bát Đàn",
        base_brand_id="pho_ly_quoc_su",
        file_prefix="PBD",
    )
    brands = list_brands(temp_brands)
    assert any(b.brand_id == "pho_bat_dan" for b in brands)

    standards, master_blocks, _ = load_brand_standards(temp_brands, "pho_bat_dan")
    assert standards.brand_overrides.title_block_brand_text == "PHỞ BÁT ĐÀN"
    assert standards.brand_overrides.file_prefix == "PBD"

    # 2. Generate Phase 2 layout (COMBINED_KITCHEN_COUNTER) and export layout_chot.dxf
    site_dxf = tmp_path / "site_pbd.dxf"
    create_site_template_dxf(site_dxf, width_mm=6000.0, depth_mm=14000.0)
    site = parse_site_dxf(site_dxf, floor_mode="GROUND_FULL", kitchen_counter_mode="COMBINED_KITCHEN_COUNTER")
    plan = generate_layout_options(site, standards)[0]

    approved_dxf = tmp_path / "layout_chot.dxf"
    export_layout_plan_dxf(site, plan, standards, approved_dxf, master_blocks_dxf=master_blocks)

    # Simulate architect manual edits in AutoCAD:
    # (a) add a new wall on WALL_NEW, (b) insert an unrecognized foreign block
    edit_doc = ezdxf.readfile(str(approved_dxf))
    edit_doc.modelspace().add_lwpolyline(
        [(0, 9500), (2500, 9500), (2500, 9700), (0, 9700)],
        close=True,
        dxfattribs={"layer": "WALL_NEW"},
    )
    unk = edit_doc.blocks.new(name="UNKNOWN_DECOR_XYZ")
    unk.add_circle((0, 0), radius=150)
    edit_doc.modelspace().add_blockref("UNKNOWN_DECOR_XYZ", (3000, 3000), dxfattribs={"layer": "NOITHAT"})
    edit_doc.saveas(str(approved_dxf))

    # 3. Generate Stage 3 Technical Drawing Set + BOQ + Phase 3 Scorecard (audited against real 23 projects)
    out_dir = tmp_path / "tech_out"
    result, scorecard = generate_technical_drawings(
        approved_layout_dxf=approved_dxf,
        standards=standards,
        output_dir=out_dir,
        project_name="co_so_1_ha_noi",
        master_blocks_dxf=master_blocks,
        reference_brand_dir=BRANDS_ROOT / "pho_ly_quoc_su",
    )

    out_dxf = Path(result.output_dxf_path)
    out_xlsx = Path(result.boq_xlsx_path)
    assert out_dxf.is_file()
    assert out_dxf.name.startswith("PBD_")
    assert out_xlsx.is_file()
    assert any("UNKNOWN_DECOR_XYZ" in w for w in result.warnings)

    # 4. Reverse-verify DXF contains all 12 sheets (KT-01..KT-12), standard TitleBlock + ATTDEFs & rebranded "PHỞ BÁT ĐÀN"
    reloaded = ezdxf.readfile(str(out_dxf))
    all_mtext = "\n".join(e.text for e in reloaded.modelspace().query("MTEXT"))
    expected_codes = [f"KT-{i:02d}" for i in range(1, 13)]
    for code in expected_codes:
        assert code in all_mtext, f"Missing sheet code {code} in combined Model Space DXF"
    assert "PHỞ BÁT ĐÀN" in all_mtext
    assert "VÁCH LOGO THƯƠNG HIỆU: PHỞ BÁT ĐÀN" in all_mtext
    assert "CHI TIẾT MÁNG THOÁT NƯỚC" in all_mtext
    assert "MẶT CHÍNH QUẦY BẾP" in all_mtext
    assert "MẶT BÊN QUẦY BẾP" in all_mtext
    assert "BÀN THU NGÂN" in all_mtext
    assert "BÀN RA ĐỒ" in all_mtext
    assert "BÀN CHẶT XƯƠNG" in all_mtext
    assert "KỆ BÁT" in all_mtext
    assert "MCCB 3P" in all_mtext

    tb_inserts = [
        ins for ins in reloaded.modelspace().query("INSERT") if ins.dxf.name == "Khung bản vẽ"
    ]
    assert len(tb_inserts) == 12, f"Expected 12 'Khung bản vẽ' INSERTs, got {len(tb_inserts)}"
    kihieu_vals = []
    for tb in tb_inserts:
        attribs = {a.dxf.tag: a.dxf.text for a in tb.attribs}
        kihieu_vals.append(attribs.get("KIHIEU"))
        assert attribs.get("HOSO") == "T.K.B.V.T.C"
        tile1 = attribs.get("TILE1", "")
        assert tile1.startswith("1:") and tile1[2:].isdigit() and int(tile1[2:]) >= 50, f"Invalid TILE1: {tile1}"
    assert kihieu_vals == expected_codes

    # 5. Reverse-verify Phase 3 Scorecard against real 23 projects
    assert scorecard.stage == "PHASE_3_TECH_DRAWING"
    assert scorecard.score >= 85
    assert scorecard.overall_flag == "GREEN"
    assert len(scorecard.nearest_references) == 3

    # 6. Reverse-verify BOQ.xlsx matches exact table & pendant light counts
    wb = load_workbook(str(out_xlsx))
    assert "THONG_KE_KHOI_LUONG" in wb.sheetnames
    assert "DOI_CHIEU_VA_CANH_BAO" in wb.sheetnames
    ws = wb["THONG_KE_KHOI_LUONG"]
    assert "PHỞ BÁT ĐÀN" in str(ws["A1"].value)

    boq_by_name = {}
    for row in ws.iter_rows(min_row=5, values_only=True):
        if row[2]:
            boq_by_name[str(row[2])] = row[5]

    expected_t4 = plan.table_counts.get("TABLE_4", 0)
    expected_t2 = plan.table_counts.get("TABLE_2", 0)
    assert boq_by_name["Bàn ăn 4 chỗ (kèm ghế)"] == expected_t4
    assert boq_by_name["Bàn ăn 2 chỗ (kèm ghế)"] == expected_t2
    assert boq_by_name["Đèn thả tâm bàn ăn"] == expected_t4 + expected_t2


def test_autopatch_real_dxf_and_boq_fans_and_grease_trap(tmp_path: Path) -> None:
    """Verify Auto-Patch inserts real FAN_WALL & GREASE_TRAP blockrefs into DXF and syncs BOQ.xlsx 100%."""
    if not (BRANDS_ROOT / "pho_ly_quoc_su" / "brand_standards.json").is_file():
        return

    standards, master_blocks, _ = load_brand_standards(BRANDS_ROOT, "pho_ly_quoc_su")

    # Build a wide-but-shallow approved layout (12000 x 3800 mm) with 12x TABLE_4 (48 seats -> min_fans=5)
    # and only BACK_KITCHEN (no PHO_COUNTER/DISHWASH_ZONE -> initial GREASE_TRAP=0).
    approved_dxf = tmp_path / "layout_autopatch.dxf"
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_lwpolyline(
        [(0, 0), (12000, 0), (12000, 3800), (0, 3800)],
        close=True,
        dxfattribs={"layer": "Tuong"},
    )

    t4_name = standards.blocks_catalog["TABLE_4"].block_name
    blk_t4 = doc.blocks.new(name=t4_name)
    blk_t4.add_lwpolyline([(-600, -400), (600, -400), (600, 400), (-600, 400)], close=True)
    for row_i in range(2):
        for col_i in range(6):
            msp.add_blockref(t4_name, (1200 + col_i * 1500, 1000 + row_i * 1400), dxfattribs={"layer": "NOITHAT"})

    blk_kit = doc.blocks.new(name="BACK_KITCHEN_TEST")
    blk_kit.add_lwpolyline([(-900, -800), (900, -800), (900, 800), (-900, 800)], close=True)
    msp.add_blockref("BACK_KITCHEN_TEST", (10800, 2600), dxfattribs={"layer": "NOITHAT"})
    doc.saveas(str(approved_dxf))

    out_dir = tmp_path / "tech_autopatch"
    result, scorecard = generate_technical_drawings(
        approved_layout_dxf=approved_dxf,
        standards=standards,
        output_dir=out_dir,
        project_name="test_autopatch",
        master_blocks_dxf=master_blocks,
        reference_brand_dir=BRANDS_ROOT / "pho_ly_quoc_su",
    )

    reloaded = ezdxf.readfile(result.output_dxf_path)
    fan_block_name = standards.blocks_catalog["FAN_WALL"].block_name
    fan_inserts = [e for e in reloaded.modelspace().query("INSERT") if e.dxf.name == fan_block_name]
    grease_inserts = [e for e in reloaded.modelspace().query("INSERT") if e.dxf.name == "SYM_GREASE_TRAP"]

    # 48 seats -> min_fans = round(48/10) = 5; BACK_KITCHEN -> 1 grease trap patched
    assert len(fan_inserts) == 5, f"Expected 5 patched fan INSERTs, got {len(fan_inserts)}"
    assert len(grease_inserts) == 1, f"Expected 1 patched grease trap INSERT, got {len(grease_inserts)}"

    # Scorecard preserves applied Auto-Patch history
    assert any("Auto-Patch KT-05" in p for p in scorecard.auto_patch_suggestions)
    assert any("Auto-Patch KT-03" in p for p in scorecard.auto_patch_suggestions)

    # BOQ.xlsx matches 100% with patched DXF blockref counts
    wb = load_workbook(result.boq_xlsx_path)
    ws = wb["THONG_KE_KHOI_LUONG"]
    boq_by_name = {}
    for row in ws.iter_rows(min_row=5, values_only=True):
        if row[2]:
            boq_by_name[str(row[2])] = row[5]
    assert boq_by_name["Quạt treo tường / trần"] == len(fan_inserts)
    assert boq_by_name["Hố ga tách mỡ (Grease Trap)"] == len(grease_inserts)

    # QA sheet displays Auto-Patch history
    ws_qa = wb["DOI_CHIEU_VA_CANH_BAO"]
    qa_text = "\n".join(str(cell.value or "") for row in ws_qa.iter_rows() for cell in row)
    assert "Auto-Patch KT-05" in qa_text
    assert "Auto-Patch KT-03" in qa_text


def test_dynamic_electrical_load_calculator_scales_mccb_by_equipment() -> None:
    """Verify main kitchen MCCB auto-scales from small shop (no rice cooker) to full PDF shop (125A)."""
    from core.electrical_calc import calculate_kitchen_electrical_load

    small_res = calculate_kitchen_electrical_load(
        {"NOI_CHAN": 1, "NOI_CHAN_NOI": 1, "BONE_POT": 1, "EXHAUST_FAN": 1, "FREEZER": 1}
    )
    full_pdf_res = calculate_kitchen_electrical_load(
        {
            "NOI_CHAN": 1,
            "NOI_CHAN_NOI": 1,
            "BONE_POT": 1,
            "RICE_COOKER": 1,
            "DISHWASHER_POSEIDON": 1,
            "EXHAUST_FAN": 2,
            "FREEZER": 1,
            "FRIDGE_KITCHEN": 1,
        }
    )
    assert small_res.mccb_rating_a < full_pdf_res.mccb_rating_a
    assert full_pdf_res.mccb_rating_a == 125
    assert "3x35+1x25" in full_pdf_res.feeder_cable_spec
