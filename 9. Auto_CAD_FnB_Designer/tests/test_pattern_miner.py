"""Tests for core/pattern_miner.py and reverse verification of real mined brand data."""

from __future__ import annotations

from pathlib import Path

import ezdxf

from core.pattern_miner import mine_brand_standards
from core.schemas import BrandOverrides, BrandProfile, BrandStandards


def test_mine_brand_standards_synthetic_and_inheritance(tmp_path: Path) -> None:
    brand_dir = tmp_path / "pho_test"
    raw_dir = brand_dir / "raw_dxf"
    raw_dir.mkdir(parents=True)

    for idx in range(1, 4):
        doc = ezdxf.new("R2018")
        doc.header["$INSUNITS"] = 4
        doc.layers.add("NOITHAT", color=21)
        doc.layers.add("DIM", color=8)
        doc.layers.add("TEXT", color=7)
        blk = doc.blocks.new(name="bàn 4")
        blk.add_lwpolyline([(0, 0), (1200, 0), (1200, 750), (0, 750)], close=True)

        msp = doc.modelspace()
        msp.add_blockref("bàn 4", (1000 * idx, 1000), dxfattribs={"layer": "NOITHAT"})
        msp.add_mtext("GHI CHÚ ĐIỆN 3 PHA NỒI PHỞ CHUẨN", dxfattribs={"layer": "TEXT"})
        doc.saveas(str(raw_dir / f"project_{idx:02d}.dxf"))

    standards, exported_blocks = mine_brand_standards(brand_dir, brand_id="pho_test", brand_name="Phở Test")
    assert standards.source_project_count == 3
    assert "TABLE_4" in standards.blocks_catalog
    assert standards.blocks_catalog["TABLE_4"].w_mm == 1200.0
    assert "bàn 4" in exported_blocks
    assert (brand_dir / "brand_standards.json").is_file()
    assert (brand_dir / "blocks" / "master_blocks.dxf").is_file()
    assert (brand_dir / "brand_specs" / "01_mat_bang_cong_nang.md").is_file()

    # Verify BrandProfile inheritance (e.g., rebranding to Phở Bát Đàn)
    profile = BrandProfile(
        brand_id="pho_bat_dan",
        base_brand_id="pho_test",
        brand_name="Phở Bát Đàn",
        overrides=BrandOverrides(
            title_block_brand_text="PHỞ BÁT ĐÀN",
            logo_wall_text="PHỞ BÁT ĐÀN",
            file_prefix="PBD",
        ),
    )
    derived = standards.apply_profile(profile)
    assert derived.brand_id == "pho_bat_dan"
    assert derived.base_brand_id == "pho_test"
    assert derived.brand_overrides.title_block_brand_text == "PHỞ BÁT ĐÀN"
    assert derived.brand_overrides.file_prefix == "PBD"
    assert "TABLE_4" in derived.blocks_catalog


def test_reverse_verify_real_pho_ly_quoc_su_mined_artifacts() -> None:
    """Reverse-verify that mined brand_standards.json, master_blocks.dxf, and specs are 100% consistent."""
    brand_dir = Path(__file__).resolve().parent.parent / "brands" / "pho_ly_quoc_su"
    standards_path = brand_dir / "brand_standards.json"
    master_blocks_path = brand_dir / "blocks" / "master_blocks.dxf"
    specs_dir = brand_dir / "brand_specs"

    if not standards_path.is_file():
        return

    # 1. Validate JSON against Pydantic schema
    standards = BrandStandards.model_validate_json(standards_path.read_text(encoding="utf-8"))
    assert standards.source_project_count >= 20
    assert "TABLE_4" in standards.blocks_catalog
    assert "TITLE_BLOCK" in standards.blocks_catalog

    # 2. Reverse-check master_blocks.dxf contains EVERY canonical block referenced in brand_standards.json
    master_doc = ezdxf.readfile(str(master_blocks_path))
    for role, bspec in standards.blocks_catalog.items():
        assert bspec.block_name in master_doc.blocks, (
            f"Block '{bspec.block_name}' for role '{role}' missing in master_blocks.dxf"
        )
        blk = master_doc.blocks.get(bspec.block_name)
        assert len(list(blk)) > 0, f"Block '{bspec.block_name}' in master_blocks.dxf is empty"

    # 3. Verify all 6 Markdown brand_specs files exist and are non-empty
    expected_specs = [
        "README.md",
        "01_mat_bang_cong_nang.md",
        "02_quay_pho_va_bep.md",
        "03_dien_nuoc_mep.md",
        "04_tran_den_hvac.md",
        "05_ghi_chu_ky_thuat.md",
    ]
    for fname in expected_specs:
        fpath = specs_dir / fname
        assert fpath.is_file(), f"Missing brand spec: {fpath}"
        assert len(fpath.read_text(encoding="utf-8").strip()) > 50

    # 4. Verify rebranding inheritance to Phở Bát Đàn works cleanly on real standards
    pbd = standards.apply_profile(
        BrandProfile(
            brand_id="pho_bat_dan",
            base_brand_id="pho_ly_quoc_su",
            brand_name="Phở Bát Đàn",
            overrides=BrandOverrides(
                title_block_brand_text="PHỞ BÁT ĐÀN",
                logo_wall_text="PHỞ BÁT ĐÀN",
                file_prefix="PBD",
            ),
        )
    )
    assert pbd.brand_overrides.logo_wall_text == "PHỞ BÁT ĐÀN"
    assert pbd.blocks_catalog["TABLE_4"].block_name == standards.blocks_catalog["TABLE_4"].block_name
