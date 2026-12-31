"""Decode Vietnamese CAD text (TCVN3 / VNI / MTEXT formatting) into clean Unicode NFC."""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

# Standard TCVN3 (ABC) single-byte mapping to Unicode
_TCVN3_MAP = {
    "\u00a1": "Ă",
    "\u00a2": "Â",
    "\u00a3": "Ê",
    "\u00a4": "Ô",
    "\u00a5": "Ơ",
    "\u00a6": "Ư",
    "\u00a7": "Đ",
    "\u00a8": "ă",
    "\u00a9": "â",
    "\u00aa": "ê",
    "\u00ab": "ô",
    "\u00ac": "ơ",
    "\u00ad": "ư",
    "\u00ae": "đ",
    "\u00b5": "à",
    "\u00b6": "ả",
    "\u00b7": "ã",
    "\u00b8": "á",
    "\u00b9": "ạ",
    "\u00bb": "ằ",
    "\u00bc": "ẳ",
    "\u00bd": "ẵ",
    "\u00be": "ắ",
    "\u00bf": "ặ",
    "\u00c6": "ặ",
    "\u00c7": "ầ",
    "\u00c8": "ẩ",
    "\u00c9": "ẫ",
    "\u00ca": "ấ",
    "\u00cb": "ậ",
    "\u00cc": "è",
    "\u00ce": "ẻ",
    "\u00cf": "ẽ",
    "\u00d0": "é",
    "\u00d1": "ẹ",
    "\u00d2": "ề",
    "\u00d3": "ể",
    "\u00d4": "ễ",
    "\u00d5": "ế",
    "\u00d6": "ệ",
    "\u00d7": "ì",
    "\u00d8": "ỉ",
    "\u00dc": "ĩ",
    "\u00dd": "í",
    "\u00de": "ị",
    "\u00df": "ò",
    "\u00e1": "ỏ",
    "\u00e2": "õ",
    "\u00e3": "ó",
    "\u00e4": "ọ",
    "\u00e5": "ồ",
    "\u00e6": "ổ",
    "\u00e7": "ỗ",
    "\u00e8": "ố",
    "\u00e9": "ộ",
    "\u00ea": "ờ",
    "\u00eb": "ở",
    "\u00ec": "ỡ",
    "\u00ed": "ớ",
    "\u00ee": "ợ",
    "\u00ef": "ù",
    "\u00f1": "ủ",
    "\u00f2": "ũ",
    "\u00f3": "ú",
    "\u00f4": "ụ",
    "\u00f5": "ừ",
    "\u00f6": "ử",
    "\u00f7": "ữ",
    "\u00f8": "ứ",
    "\u00f9": "ự",
    "\u00fa": "ỳ",
    "\u00fb": "ỷ",
    "\u00fc": "ỹ",
    "\u00fd": "ý",
    "\u00fe": "ỵ",
}
_TCVN3_TRANS = str.maketrans(_TCVN3_MAP)

# Standard VNI-Windows 2-char and 1-char sequences (longest first)
_VNI_PAIRS = [
    ("aù", "á"), ("aø", "à"), ("aû", "ả"), ("aõ", "ã"), ("aï", "ạ"),
    ("AÙ", "Á"), ("AØ", "À"), ("AÛ", "Ả"), ("AÕ", "Ã"), ("AÏ", "Ạ"),
    ("aê", "ă"), ("aé", "ắ"), ("aè", "ằ"), ("aú", "ẳ"), ("aü", "ẵ"), ("aë", "ặ"),
    ("AÊ", "Ă"), ("AÉ", "Ắ"), ("AÈ", "Ằ"), ("AÚ", "Ẳ"), ("AÜ", "Ẵ"), ("AË", "Ặ"),
    ("aâ", "â"), ("aá", "ấ"), ("aà", "ầ"), ("aå", "ẩ"), ("aã", "ẫ"), ("aä", "ậ"),
    ("AÂ", "Â"), ("AÁ", "Ấ"), ("AÀ", "Ầ"), ("AÅ", "Ẩ"), ("AÃ", "Ẫ"), ("AÄ", "Ậ"),
    ("eù", "é"), ("eø", "è"), ("eû", "ẻ"), ("eõ", "ẽ"), ("eï", "ẹ"),
    ("EÙ", "É"), ("EØ", "È"), ("EÛ", "Ẻ"), ("EÕ", "Ẽ"), ("EÏ", "Ẹ"),
    ("eâ", "ê"), ("eá", "ế"), ("eà", "ề"), ("eå", "ể"), ("eã", "ễ"), ("eä", "ệ"),
    ("EÂ", "Ê"), ("EÁ", "Ế"), ("EÀ", "Ề"), ("EÅ", "Ể"), ("EÃ", "Ễ"), ("EÄ", "Ệ"),
    ("où", "ó"), ("oø", "ò"), ("oû", "ỏ"), ("oõ", "õ"), ("oï", "ọ"),
    ("OÙ", "Ó"), ("OØ", "Ò"), ("OÛ", "Ỏ"), ("OÕ", "Õ"), ("OÏ", "Ọ"),
    ("oâ", "ô"), ("oá", "ố"), ("oà", "ồ"), ("oå", "ổ"), ("oã", "ỗ"), ("oä", "ộ"),
    ("OÂ", "Ô"), ("OÁ", "Ố"), ("OÀ", "Ồ"), ("OÅ", "Ổ"), ("OÃ", "Ỗ"), ("OÄ", "Ộ"),
    ("ôù", "ớ"), ("ôø", "ờ"), ("ôû", "ở"), ("ôõ", "ỡ"), ("ôï", "ợ"),
    ("ÔÙ", "Ớ"), ("ÔØ", "Ờ"), ("ÔÛ", "Ở"), ("ÔÕ", "Ỡ"), ("ÔÏ", "Ợ"),
    ("uù", "ú"), ("uø", "ù"), ("uû", "ủ"), ("uõ", "ũ"), ("uï", "ụ"),
    ("UÙ", "Ú"), ("UØ", "Ù"), ("UÛ", "Ủ"), ("UÕ", "Ũ"), ("UÏ", "Ụ"),
    ("öù", "ứ"), ("öø", "ừ"), ("öû", "ử"), ("öõ", "ữ"), ("öï", "ự"),
    ("ÖÙ", "Ứ"), ("ÖØ", "Ừ"), ("ÖÛ", "Ử"), ("ÖÕ", "Ữ"), ("ÖÏ", "Ự"),
    ("yù", "ý"), ("yø", "ỳ"), ("yû", "ỷ"), ("yõ", "ỹ"), ("î", "ỵ"),
    ("YÙ", "Ý"), ("YØ", "Ỳ"), ("YÛ", "Ỷ"), ("YÕ", "Ỹ"), ("Î", "Ỵ"),
    ("í", "í"), ("ì", "ì"), ("æ", "ỉ"), ("ó", "ĩ"), ("ò", "ị"),
    ("Í", "Í"), ("Ì", "Ì"), ("Æ", "Ỉ"), ("Ó", "Ĩ"), ("Ò", "Ị"),
    ("ñ", "đ"), ("Ñ", "Đ"),
    ("ô", "ơ"), ("Ô", "Ơ"),
    ("ö", "ư"), ("Ö", "Ư"),
]

_MTEXT_FONT_RE = re.compile(r"\\[fF]([^;|]+)(?:\|[^;]*)?;")
_MTEXT_CTRL_WITH_ARG_RE = re.compile(r"\\[ACHQTWfFp]\s*[^;]*;")
_MTEXT_STACK_RE = re.compile(r"\\S([^;^#]*)[\^/#]([^;]*);")
_UNICODE_ESCAPE_RE = re.compile(r"\\[Uu]\+([0-9A-Fa-f]{4})")


def _detect_encoding_from_font(font_name: str) -> Optional[str]:
    f = font_name.strip().lower()
    if not f:
        return None
    if f.startswith(".vn") or "vntime" in f or "vnarial" in f or "vntimes" in f or "vharial" in f:
        return "tcvn3"
    if f.startswith("vni") or "vni-" in f or "vni_" in f:
        return "vni"
    if any(k in f for k in ("arial", "times", "tahoma", "calibri", "segoe", "roboto", "simplex")):
        return "unicode"
    return None


def decode_tcvn3(text: str) -> str:
    return unicodedata.normalize("NFC", text.translate(_TCVN3_TRANS))


def decode_vni(text: str) -> str:
    out = text
    for src, dst in _VNI_PAIRS:
        if src in out:
            out = out.replace(src, dst)
    return unicodedata.normalize("NFC", out)


def strip_mtext_codes(raw: str) -> tuple[str, Optional[str]]:
    """Strip AutoCAD MTEXT formatting codes and return (clean_text, inline_font_hint)."""
    if not raw:
        return "", None

    inline_font: Optional[str] = None
    m = _MTEXT_FONT_RE.search(raw)
    if m:
        inline_font = m.group(1).strip()

    s = _UNICODE_ESCAPE_RE.sub(lambda mm: chr(int(mm.group(1), 16)), raw)
    s = s.replace("\\P", "\n").replace("\\p", "\n")
    s = s.replace("\\~", " ")
    s = s.replace("%%d", "°").replace("%%D", "°")
    s = s.replace("%%c", "Ø").replace("%%C", "Ø")
    s = s.replace("%%p", "±").replace("%%P", "±")
    s = _MTEXT_STACK_RE.sub(r"\1/\2", s)
    s = _MTEXT_CTRL_WITH_ARG_RE.sub("", s)
    s = re.sub(r"\\[LlOoKk]", "", s)
    s = s.replace("{", "").replace("}", "")
    # Collapse excessive spaces per line while preserving newlines
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    cleaned = "\n".join(ln for ln in lines if ln)
    return cleaned, inline_font


def _looks_like_tcvn3(text: str) -> bool:
    """Heuristic: string contains TCVN3-only high bytes and no standard Vietnamese Unicode."""
    has_vn_unicode = any("\u0102" <= ch <= "\u1ef9" for ch in text)
    if has_vn_unicode:
        return False
    tcvn_hits = sum(1 for ch in text if ch in _TCVN3_MAP)
    return tcvn_hits >= 1


def decode_cad_text(raw: str, font_name: str = "") -> str:
    """Decode AutoCAD TEXT/MTEXT string into clean Vietnamese Unicode NFC."""
    cleaned, inline_font = strip_mtext_codes(raw)
    if not cleaned:
        return ""

    enc = _detect_encoding_from_font(inline_font or "") or _detect_encoding_from_font(font_name)
    if enc == "tcvn3":
        # Some TCVN3 fonts in Vietnamese CAD are ALL-CAPS (.VnTimeH, vntimeh.shx)
        decoded = decode_tcvn3(cleaned)
        if (inline_font or font_name).lower().endswith("h.shx") or "timeh" in (inline_font or font_name).lower():
            decoded = decoded.upper()
        return decoded
    if enc == "vni":
        return decode_vni(cleaned)
    if enc == "unicode":
        return unicodedata.normalize("NFC", cleaned)

    # Fallback heuristic when font is unknown
    if _looks_like_tcvn3(cleaned):
        return decode_tcvn3(cleaned)
    return unicodedata.normalize("NFC", cleaned)
