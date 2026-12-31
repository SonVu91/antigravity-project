"""Tests for core/dxf_ingestor.py."""

from __future__ import annotations

from pathlib import Path

import ezdxf

from core.dxf_ingestor import classify_block_role, ingest_project_dxf


def test_classify_block_role_real_names() -> None:
    assert classify_block_role("bàn 4") == "TABLE_4"
    assert classify_block_role("Bàn 2") == "TABLE_2"
    assert classify_block_role("ghe an 2") == "CHAIR"
    assert classify_block_role("Ổ CẮM") == "OUTLET"
    assert classify_block_role("Khung bản vẽ") == "TITLE_BLOCK"
    assert classify_block_role("Quạt") == "FAN_WALL"
    assert classify_block_role("QUAT TRAN") == "FAN_CEILING"
    assert classify_block_role("ĐÈN LON NỔI") == "LIGHT_DOWNLIGHT"
    assert classify_block_role("Thoát sàn") == "FLOOR_DRAIN"
    assert classify_block_role("bonc") == "TOILET"
    assert classify_block_role("A$C1786550F") is None


def test_ingest_project_dxf_synthetic(tmp_path: Path) -> None:
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4
    doc.layers.add("NOITHAT", color=21)
    doc.layers.add("TEXT", color=7)

    blk = doc.blocks.new(name="bàn 4")
    blk.add_lwpolyline([(0, 0), (1200, 0), (1200, 750), (0, 750)], close=True)

    msp = doc.modelspace()
    msp.add_blockref("bàn 4", (1000, 2000), dxfattribs={"layer": "NOITHAT"})
    msp.add_mtext(
        r"{\fArial|b0;QUẦY PHỞ VÀ KHU RỬA BÁT}",
        dxfattribs={"layer": "TEXT"},
    )

    p = tmp_path / "sample.dxf"
    doc.saveas(str(p))

    dump = ingest_project_dxf(p)
    assert dump["insunits"] == 4
    assert len(dump["inserts"]) == 1
    ins = dump["inserts"][0]
    assert ins["role"] == "TABLE_4"
    assert ins["seats"] == 4
    assert ins["w_mm"] == 1200.0
    assert ins["d_mm"] == 750.0
    assert dump["detected_kitchen_mode"] == "SPLIT_COUNTER_KITCHEN"
    assert any("QUẦY PHỞ" in t["text"] for t in dump["texts"])
