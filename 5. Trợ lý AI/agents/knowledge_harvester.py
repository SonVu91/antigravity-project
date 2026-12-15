"""Zero-cost YouTube Transcript Harvester & Vietnamese Unicode PDF Generator."""
from __future__ import annotations

import re
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx
from fpdf import FPDF

try:
    from youtube_transcript_api import YouTubeTranscriptApi
except ImportError:
    YouTubeTranscriptApi = None

_YT_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})")


def extract_youtube_id(url_or_id: str) -> Optional[str]:
    s = url_or_id.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s
    m = _YT_ID_RE.search(s)
    return m.group(1) if m else None


def search_youtube_videos(query: str, limit: int = 3) -> list[str]:
    """Zero-cost YouTube search returning up to `limit` unique watch URLs (no paid API key)."""
    q = urllib.parse.quote_plus(query.strip())
    url = f"https://www.youtube.com/results?search_query={q}"
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "vi,en;q=0.9"},
            timeout=12.0,
            follow_redirects=True,
        )
        ids = re.findall(r'"videoId":"([A-Za-z0-9_-]{11})"', resp.text)
        unique_ids = list(dict.fromkeys(ids))[:limit]
        return [f"https://www.youtube.com/watch?v={vid}" for vid in unique_ids]
    except Exception:
        return []


def fetch_youtube_transcript(url_or_id: str, max_chars: int = 8000) -> dict[str, Any]:
    """Fetch Vietnamese or English transcript from YouTube without any paid API key."""
    vid = extract_youtube_id(url_or_id)
    if not vid:
        return {"ok": False, "error": f"Không nhận diện được YouTube video ID từ: {url_or_id}"}
    if YouTubeTranscriptApi is None:
        return {"ok": False, "error": "Chưa cài thư viện youtube-transcript-api"}

    try:
        api = YouTubeTranscriptApi()
        fetched = api.fetch(vid, languages=["vi", "en"])
        text = " ".join(getattr(seg, "text", "") for seg in fetched).strip()
        return {
            "ok": True,
            "video_id": vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "transcript": text[:max_chars],
        }
    except Exception as exc:
        return {"ok": False, "video_id": vid, "error": str(exc)}


def _normalize_pdf_text(text: str) -> str:
    """Normalize Unicode punctuation that Arial TTF drops silently (e.g. U+2011 turning '2-3 mm' into '23 mm')."""
    if not text:
        return ""
    replacements = {
        "\u2010": "-",   # hyphen
        "\u2011": "-",   # non-breaking hyphen (commonly dropped by Arial TTF!)
        "\u2012": "-",   # figure dash
        "\u2013": "-",   # en dash
        "\u2014": " - ", # em dash
        "\u2212": "-",   # minus sign
        "\u00a0": " ",   # nbsp
        "\u202f": " ",   # narrow nbsp
        "\u200b": "",    # zero-width space
    }
    out = text
    for k, v in replacements.items():
        out = out.replace(k, v)
    return out


def generate_vietnamese_pdf(
    title: str,
    summary: str,
    sections: list[dict[str, str]],
    open_decisions: list[str],
    score: int,
    output_path: str | Path,
) -> Path:
    """Generate a clean UTF-8 Vietnamese technical standard PDF (zero-cost local fpdf2)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Use Windows Arial TTF for crisp Vietnamese Unicode rendering
    arial_reg = Path(r"C:\Windows\Fonts\arial.ttf")
    arial_bold = Path(r"C:\Windows\Fonts\arialbd.ttf")
    use_unicode = arial_reg.exists()
    if use_unicode:
        pdf.add_font("VNFont", "", str(arial_reg))
        pdf.add_font("VNFont", "B", str(arial_bold if arial_bold.exists() else arial_reg))
        font_family = "VNFont"
    else:
        font_family = "Helvetica"

    def _safe(text: str) -> str:
        norm = _normalize_pdf_text(str(text))
        return norm if use_unicode else norm.encode("latin-1", "replace").decode("latin-1")

    pdf.set_font(font_family, "B", 15)
    pdf.multi_cell(pdf.epw, 9, _safe(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font_family, "", 9)
    pdf.cell(
        pdf.epw,
        6,
        _safe(f"Ngày xuất: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Điểm chấm chéo: {score}/100"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)

    if summary:
        pdf.set_font(font_family, "", 10)
        pdf.multi_cell(pdf.epw, 6, _safe(summary), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    for idx, sec in enumerate(sections, start=1):
        if hasattr(sec, "heading") and hasattr(sec, "body"):
            heading = str(sec.heading).strip()
            body = str(sec.body).strip()
        elif isinstance(sec, dict):
            heading = str(sec.get("heading") or sec.get("title") or sec.get("name") or f"Mục {idx}").strip()
            raw_body = sec.get("body") or sec.get("content") or sec.get("details") or sec.get("text") or ""
            body = "\n".join(f"- {x}" for x in raw_body) if isinstance(raw_body, list) else str(raw_body).strip()
        else:
            heading = f"Mục {idx}"
            body = str(sec).strip()

        if not body:
            raise ValueError(f"Từ chối xuất PDF rỗng: mục '{heading}' không có nội dung kỹ thuật.")

        pdf.set_font(font_family, "B", 11)
        pdf.multi_cell(pdf.epw, 7, _safe(f"{idx}. {heading}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(font_family, "", 10)
        pdf.multi_cell(pdf.epw, 6, _safe(body), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    if open_decisions:
        pdf.ln(2)
        pdf.set_font(font_family, "B", 11)
        pdf.multi_cell(pdf.epw, 7, _safe("CÁC MỤC MỞ CHỜ SẾP CHỐT (CHƯA TỰ KHÓA):"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(font_family, "", 10)
        for item in open_decisions:
            pdf.multi_cell(pdf.epw, 6, _safe(f"- {item}"), new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(out))
    return out
