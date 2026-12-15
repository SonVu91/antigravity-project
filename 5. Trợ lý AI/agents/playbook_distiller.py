"""Zero-Cost Procedural Playbook Distiller (Hermes-inspired Self-Improving Memory).

Deterministically distills verified 100/100 Maker-Critic outputs (and Boss lock-ins)
into compact reusable playbooks stored in SQLite (`procedural_playbooks`), consuming
0 extra LLM tokens so the Free-Tier Cloud Pool quota is preserved.
"""
from __future__ import annotations

import re
from typing import Any, Optional

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("kitchen_cabinet", ("tủ bếp", "bếp trên", "bếp dưới", "chậu rửa", "bếp từ", "hút mùi", "kitchen")),
    ("wardrobe", ("tủ áo", "tủ quần áo", "cánh mở", "cánh lùa", "wardrobe", "buồng treo")),
    ("tv_console", ("kệ tivi", "kệ tv", "tủ tivi", "vách tivi", "tv_console")),
    ("wall_panel", ("vách ốp", "lam sóng", "ốp tường", "vách đầu giường", "wall_panel")),
    ("study_desk", ("bàn làm việc", "bàn học", "bàn trang điểm", "study_desk")),
)

_HARDWARE_BRANDS = ("hafele", "eurogold", "blum", "hettich", "cariny", "gariss", "an cường")


def infer_furniture_category(text: str) -> str:
    """Infer standardized interior furniture category from Vietnamese/English text."""
    low = (text or "").lower()
    for cat, kws in _CATEGORY_KEYWORDS:
        if any(k in low for k in kws):
            return cat
    return "general"


def _make_slug(text: str, fallback: str = "playbook") -> str:
    slug = re.sub(r"[^a-zA-Z0-9\u00C0-\u1EF9]+", "_", (text or "").lower()).strip("_")
    slug = re.sub(r"_+", "_", slug)[:48].strip("_")
    return slug or fallback


def _extract_default_params(full_text: str) -> dict[str, Any]:
    """Extract key Vietnamese CNC woodworking parameters via deterministic regex."""
    low = full_text.lower()
    params: dict[str, Any] = {}

    m_board = re.search(r"ván[^0-9\n]{0,45}(17|18|25)(?:\s*/\s*(18|17))?\s*mm", low)
    if m_board:
        params["board_thickness_mm"] = int(m_board.group(1))

    m_edge = re.search(r"(?:chỉ|nẹp)\s*dán\s*cạnh[^0-9]{0,12}(0\.8|1|2)(?:\s*/\s*2)?\s*mm", low)
    if m_edge:
        params["edge_band_mm"] = float(m_edge.group(1))

    m_back = re.search(r"hậu[^0-9]{0,16}(6|9|12|17|18)\s*mm", low)
    if m_back:
        params["back_panel_mm"] = int(m_back.group(1))

    m_gap = re.search(r"(?:khe\s*hở|hở\s*cánh)[^0-9]{0,12}(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?\s*mm", low)
    if m_gap:
        params["door_gap_mm"] = float(m_gap.group(1))

    m_plinth = re.search(r"(?:chân\s*đế|chân\s*tủ|len\s*chân)[^0-9]{0,18}(\d{2,3})(?:\s*-\s*(\d{2,3}))?\s*mm", low)
    if m_plinth:
        params["plinth_height_mm"] = int(m_plinth.group(1))

    brands = [b.title() for b in _HARDWARE_BRANDS if b in low]
    if brands:
        params["hardware_brands"] = brands

    return params


def _extract_checklist(sections: list[Any], max_items: int = 8) -> list[str]:
    """Distill concise, high-signal engineering rules from MakerDraft sections."""
    items: list[str] = []
    for sec in sections:
        heading = (getattr(sec, "heading", None) or (sec.get("heading") if isinstance(sec, dict) else "") or "").strip()
        body = (getattr(sec, "body", None) or (sec.get("body") if isinstance(sec, dict) else "") or "").strip()
        if not body:
            continue
        # Take first meaningful sentence / bullet per section (up to 180 chars)
        clean_lines = [ln.strip(" -•*\t") for ln in body.splitlines() if ln.strip()]
        snippet = " | ".join(clean_lines[:2])[:180]
        entry = f"{heading}: {snippet}" if heading else snippet
        if entry not in items:
            items.append(entry)
        if len(items) >= max_items:
            break
    return items


def distill_playbook_from_debate(
    topic: str,
    draft: Any,
    review: Optional[Any] = None,
    study_id: Optional[int] = None,
) -> dict[str, Any]:
    """Deterministically distill a 100/100 Maker-Critic outcome into a reusable Playbook dict."""
    title = (getattr(draft, "title", None) or topic).strip()
    summary = (getattr(draft, "summary", None) or "").strip()
    sections = list(getattr(draft, "sections", None) or [])
    open_decisions = list(
        (getattr(review, "open_decisions_verified", None) if review is not None else None)
        or getattr(draft, "open_decisions", None)
        or []
    )

    body_blob = "\n".join(
        [title, summary]
        + [
            f"{getattr(s, 'heading', '')} {getattr(s, 'body', '')}"
            for s in sections
        ]
    )
    category = infer_furniture_category(f"{topic} {title}")
    slug = _make_slug(f"{category}_{topic}", fallback=f"playbook_{study_id or 'auto'}")
    default_params = _extract_default_params(body_blob)
    checklist = _extract_checklist(sections, max_items=8)

    # Trigger keywords: topic tokens + category + detected brands
    raw_tokens = re.findall(r"[a-zA-Z0-9\u00C0-\u1EF9]{2,}", f"{topic} {title}".lower())
    trigger_keywords = list(dict.fromkeys([category] + raw_tokens[:12]))

    return {
        "slug": slug,
        "category": category,
        "title": title,
        "trigger_keywords": trigger_keywords,
        "checklist": checklist,
        "default_params": default_params,
        "open_decisions": open_decisions,
        "source_study_id": study_id,
    }


def format_playbooks_for_prompt(playbooks: list[dict[str, Any]], max_chars: int = 1200) -> str:
    """Format matched procedural playbooks into a compact prompt block."""
    if not playbooks:
        return ""
    blocks: list[str] = []
    for pb in playbooks:
        params = pb.get("default_params") or {}
        param_str = ", ".join(f"{k}={v}" for k, v in params.items()) if params else "theo chuẩn VN"
        chk = pb.get("checklist") or []
        chk_lines = "\n".join(f"  • {c}" for c in chk[:4])
        od = pb.get("open_decisions") or []
        od_str = "; ".join(od[:3]) if od else "không có"
        blocks.append(
            f"[Playbook #{pb.get('id', '?')} — {pb.get('title')} | dùng {pb.get('usage_count', 0)} lần]\n"
            f"  Thông số mặc định: {param_str}\n"
            f"{chk_lines}\n"
            f"  Mục mở cần giữ chờ Sếp chốt: {od_str}"
        )
    text = "\n\n".join(blocks)
    return text[:max_chars]
