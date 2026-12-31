"""Tests for Vietnamese CAD font decoder (TCVN3, VNI, MTEXT, Unicode)."""

from __future__ import annotations

from core.vietnamese_font_decoder import (
    decode_cad_text,
    decode_tcvn3,
    decode_vni,
    strip_mtext_codes,
)


def test_strip_mtext_formatting_codes() -> None:
    raw = r"{\fArial|b0|i0|c0|p34;MẶT BẰNG BỐ TRÍ\P\H0.8x;TỶ LỆ 1:50 %%c110 %%d90}"
    cleaned, font_hint = strip_mtext_codes(raw)
    assert font_hint == "Arial"
    assert "MẶT BẰNG BỐ TRÍ" in cleaned
    assert "TỶ LỆ 1:50 Ø110 °90" in cleaned
    assert "\\f" not in cleaned
    assert "{" not in cleaned


def test_decode_tcvn3_explicit_font() -> None:
    # "mặt bằng" in TCVN3: m + \u00c6 (ặ) + t + space + b + \u00bb (ằ) + n + g
    raw_tcvn3 = "m\u00c6t b\u00bbng"
    assert decode_tcvn3(raw_tcvn3) == "mặt bằng"
    assert decode_cad_text(raw_tcvn3, font_name=".VnArial") == "mặt bằng"
    assert decode_cad_text(raw_tcvn3, font_name="vntimeh.shx") == "MẶT BẰNG"


def test_decode_vni_explicit_font() -> None:
    raw_vni = "Maët baèng ñieän nöôùc"
    decoded = decode_vni(raw_vni)
    assert decoded == "Mặt bằng điện nước"
    assert decode_cad_text(raw_vni, font_name="VNI-Helve") == "Mặt bằng điện nước"


def test_decode_unicode_passthrough() -> None:
    raw = r"{\fArial|b1|i0;QUẦY PHỞ LÝ QUỐC SƯ}"
    assert decode_cad_text(raw, font_name="arial.ttf") == "QUẦY PHỞ LÝ QUỐC SƯ"
