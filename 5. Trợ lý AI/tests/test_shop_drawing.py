"""Tests for 4-View Architectural Shop Drawing Engine & SketchUp 3D Payload."""
from __future__ import annotations

from pathlib import Path

from agents.shop_drawing import (
    build_default_kitchen_4000_spec,
    render_shop_drawing_sheet,
    shop_spec_to_sketchup_payload,
    verify_shop_drawing_math,
)


def test_kitchen_4000_shop_drawing_math_render_and_sketchup_payload(tmp_path: Path):
    spec = build_default_kitchen_4000_spec(width_mm=4000.0, height_mm=2800.0)
    math_res = verify_shop_drawing_math(spec)
    assert math_res["ok"] is True
    assert math_res["sum_width_mm"] == 4000.0
    assert "850+300+800+350+700+700+300 = 4000" == math_res["width_equation"]

    png_out = tmp_path / "kitchen_4000.png"
    pdf_out = tmp_path / "kitchen_4000.pdf"
    files = render_shop_drawing_sheet(spec, png_path=png_out, pdf_path=pdf_out)
    assert Path(files["png_path"]).exists()
    assert Path(files["png_path"]).stat().st_size > 20_000
    assert Path(files["pdf_path"]).exists()
    assert Path(files["pdf_path"]).stat().st_size > 10_000

    payload = shop_spec_to_sketchup_payload(spec)
    # 1 full_height (fridge) + 6 base + 6 upper = 13 exact parametric 3D modules
    assert len(payload["items"]) == 13
    assert payload["items"][0]["x_mm"] == 0.0
    assert payload["items"][0]["width_mm"] == 850.0
    assert payload["items"][1]["x_mm"] == 850.0
