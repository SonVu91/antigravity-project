"""Real-Data Workspace Grounding Tools & Anti-Hallucination Guard.

Ensures the Supervisor Bot (and MỘC/MAI) ALWAYS query real SQLite records
(portfolio_cases, skp_catalog, zalo_archived_files, knowledge_base) sorted by
newest mtime/updated_at before answering project/room questions, with Vietnamese
diacritic-insensitive matching (e.g. 'bếp' matches 'Bep_Anh_Kien.skp').
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from memory.db import MemoryStore

_TOPIC_SYNONYMS: dict[str, tuple[str, ...]] = {
    "bep": ("bep", "tu bep", "kitchen", "phong bep", "nha bep"),
    "ngu": ("ngu", "phong ngu", "master", "bedroom", "pn", "giuong", "tu ao"),
    "khach": ("khach", "phong khach", "living", "pk", "ke tivi", "ke tv", "sofa"),
    "tho": ("tho", "phong tho", "ban tho", "altar"),
    "ao": ("tu ao", "quan ao", "wardrobe", "thay do"),
    "tivi": ("tivi", "tv", "ke tv", "vach tv"),
    "lam viec": ("lam viec", "ban hoc", "study", "office"),
}

_STOPWORDS = frozenset(
    {
        "anh",
        "em",
        "cho",
        "vao",
        "tap",
        "trung",
        "loc",
        "xem",
        "cac",
        "du",
        "an",
        "cong",
        "trinh",
        "moi",
        "nhat",
        "trong",
        "thu",
        "muc",
        "file",
        "phan",
        "tich",
        "tong",
        "hop",
        "giup",
        "hay",
        "cua",
        "nhung",
        "nay",
        "kia",
        "di",
        "nhe",
        "voi",
        "ve",
        "la",
        "co",
        "khong",
    }
)

# Classic LLM placeholder hallucinations that must NEVER appear unless present in real evidence
_HALLUCINATION_MARKERS: tuple[str, ...] = (
    "căn hộ a",
    "nhà phố b",
    "dự án a",
    "dự án b",
    "vinhomes",
    "quận 7",
    "d:\\2026\\anh_",
    "d:\\2026\\du_an_a",
)


def strip_accents(text: str) -> str:
    """Normalize Vietnamese text to lowercase ASCII for reliable filename matching."""
    if not text:
        return ""
    s = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def extract_search_terms(query: str) -> list[str]:
    """Extract accent-stripped meaningful keywords + domain synonyms."""
    norm = strip_accents(query)
    raw_tokens = re.findall(r"[a-z0-9]+", norm)
    terms: list[str] = []
    for tok in raw_tokens:
        if len(tok) < 2 or tok in _STOPWORDS:
            continue
        terms.append(tok)
        if tok in _TOPIC_SYNONYMS:
            terms.extend(_TOPIC_SYNONYMS[tok])
    # Also check two-word synonym keys
    for key, syns in _TOPIC_SYNONYMS.items():
        if " " in key and key in norm:
            terms.extend(syns)
    return list(dict.fromkeys(terms))


def _matches_terms(blob: str, terms: list[str]) -> bool:
    if not terms:
        return True
    norm_blob = strip_accents(blob)
    for t in terms:
        if " " in t:
            if t in norm_blob:
                return True
        else:
            if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", norm_blob) or t in norm_blob:
                return True
    return False


def _fmt_mtime(ts: float) -> str:
    if not ts or ts <= 0:
        return "không rõ ngày"
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "không rõ ngày"


def inspect_real_folder_light(folder_path: str, max_images: int = 3, max_cad: int = 3) -> dict[str, list[str]]:
    """Safely list real render images & DXF/DWG files inside an indexed project folder (no 3D app launch)."""
    p = Path(folder_path)
    if not p.exists() or not p.is_dir():
        return {"images": [], "cad_files": []}
    images: list[tuple[float, str]] = []
    cads: list[tuple[float, str]] = []
    try:
        for child in p.rglob("*"):
            if not child.is_file():
                continue
            ext = child.suffix.lower()
            if ext in (".jpg", ".jpeg", ".png", ".webp"):
                images.append((child.stat().st_mtime, str(child)))
            elif ext in (".dxf", ".dwg"):
                cads.append((child.stat().st_mtime, str(child)))
    except Exception:
        pass
    images.sort(key=lambda x: x[0], reverse=True)
    cads.sort(key=lambda x: x[0], reverse=True)
    return {
        "images": [path for _, path in images[:max_images]],
        "cad_files": [path for _, path in cads[:max_cad]],
    }


def query_real_projects(
    memory: MemoryStore,
    query: str,
    limit: int = 10,
) -> dict[str, Any]:
    """Query all real indexed workspace sources, filtered by query & sorted newest-first."""
    terms = extract_search_terms(query)

    # 1. SKP Catalog (sorted by mtime DESC)
    all_skp = memory.list_skp_catalog(limit=500)
    all_skp.sort(key=lambda x: float(x.get("mtime") or 0.0), reverse=True)
    matched_skp = [
        s
        for s in all_skp
        if _matches_terms(f"{s.get('project_name', '')} {s.get('file_name', '')} {s.get('file_path', '')}", terms)
    ][:limit]

    # 2. Portfolio Cases (sorted by updated_at DESC)
    all_cases = memory.list_portfolio_cases()
    all_cases.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    matched_cases: list[dict[str, Any]] = []
    for c in all_cases:
        blob = " ".join(
            [
                str(c.get("project_name", "")),
                str(c.get("folder_path", "")),
                " ".join(c.get("skp_files", [])[:20]),
                " ".join(c.get("cad_files", [])[:20]),
                " ".join(c.get("render_images", [])[:20]),
            ]
        )
        if _matches_terms(blob, terms):
            enriched = dict(c)
            # Also inspect live folder lightly for newest images/CAD if folder exists locally
            light = inspect_real_folder_light(str(c.get("folder_path", "")), max_images=2, max_cad=2)
            enriched["live_images"] = light["images"] or list(c.get("render_images", []))[:2]
            enriched["live_cad_files"] = light["cad_files"] or list(c.get("cad_files", []))[:2]
            matched_cases.append(enriched)
            if len(matched_cases) >= limit:
                break

    # 3. Zalo Archived Files (already ordered newest-first)
    all_zalo = memory.list_zalo_archived_files(limit=200)
    matched_zalo = [
        z
        for z in all_zalo
        if _matches_terms(f"{z.get('file_name', '')} {z.get('category', '')} {z.get('archived_path', '')}", terms)
    ][:limit]

    # 4. Learned Knowledge Base (100/100 + SKP deep-learned)
    matched_kb = memory.search_knowledge(query, limit=4)

    # Collect real render images for optional Vision inspection (max 2)
    real_images: list[str] = []
    for c in matched_cases:
        for img in c.get("live_images", []):
            if Path(img).exists() and img not in real_images:
                real_images.append(img)
            if len(real_images) >= 2:
                break
        if len(real_images) >= 2:
            break

    unlearned_skp = [s for s in matched_skp if not s.get("learned")]
    has_matches = bool(matched_skp or matched_cases or matched_zalo or matched_kb)

    return {
        "query": query,
        "terms": terms,
        "has_matches": has_matches,
        "totals": {
            "portfolio_cases": len(all_cases),
            "skp_files": len(all_skp),
            "zalo_files": len(all_zalo),
        },
        "matched_cases": matched_cases,
        "matched_skp": matched_skp,
        "unlearned_skp": unlearned_skp,
        "matched_zalo": matched_zalo,
        "matched_kb": matched_kb,
        "sample_recent_cases": all_cases[:5],
        "sample_recent_skp": all_skp[:5],
        "real_images": real_images,
    }


def format_grounded_evidence(evidence: dict[str, Any]) -> str:
    """Format strictly verified workspace records for the Supervisor LLM prompt."""
    totals = evidence["totals"]
    lines: list[str] = [
        f"=== DỮ LIỆU THẬT ĐÃ TRUY VẤN TỪ SQLITE/Ổ ĐĨA (Tổng kho: {totals['portfolio_cases']} công trình, {totals['skp_files']} file .skp, {totals['zalo_files']} file Zalo) ===",
        f"Từ khóa lọc (không dấu): {', '.join(evidence['terms']) or '(toàn bộ)'}",
    ]

    if evidence["matched_cases"]:
        lines.append("\n1. CÔNG TRÌNH THẬT KHỚP TỪ KHÓA (sắp mới nhất trước):")
        for c in evidence["matched_cases"][:8]:
            imgs = len(c.get("live_images", []))
            cads = len(c.get("live_cad_files", []))
            skps = len(c.get("skp_files", []))
            lines.append(
                f"- {c['project_name']} | Thư mục thật: {c['folder_path']} | "
                f"Cập nhật: {str(c.get('updated_at', ''))[:16]} | SKP:{skps}, CAD:{cads}, Ảnh:{imgs} | Trạng thái T1: {c.get('tier1_status')}"
            )

    if evidence["matched_skp"]:
        lines.append("\n2. FILE SKETCHUP (.SKP) THẬT KHỚP TỪ KHÓA (sắp mới nhất trước):")
        for s in evidence["matched_skp"][:8]:
            size_mb = round(float(s.get("size_bytes", 0)) / (1024 * 1024), 1)
            status = "ĐÃ HỌC SÂU" if s.get("learned") else "CHƯA MỞ ĐỌC BÊN TRONG (.skp)"
            lines.append(
                f"- [ID:{s['id']}] {s['project_name']} / {s['file_name']} ({size_mb}MB, sửa lúc {_fmt_mtime(float(s.get('mtime') or 0))}, {status}) -> {s['file_path']}"
            )

    if evidence["matched_zalo"]:
        lines.append("\n3. FILE ZALO ĐÃ LƯU KHỚP TỪ KHÓA:")
        for z in evidence["matched_zalo"][:6]:
            lines.append(f"- [{z['category']}] {z['file_name']} -> {z['archived_path']}")

    if evidence["matched_kb"]:
        lines.append("\n4. TRI THỨC ĐÃ HỌC SÂU LIÊN QUAN:")
        for k in evidence["matched_kb"][:3]:
            lines.append(f"- [{k.get('source_type')}] {k['topic']}: {k['content'][:350]}")

    if not evidence["has_matches"]:
        lines.append("\n⚠️ KẾT QUẢ LỌC: KHÔNG TÌM THẤY công trình hay file nào khớp trực tiếp từ khóa trên trong DB hiện tại.")
        if evidence["sample_recent_cases"]:
            lines.append("Danh sách công trình thật gần nhất hiện có trong kho:")
            for c in evidence["sample_recent_cases"]:
                lines.append(f"- {c['project_name']} -> {c['folder_path']}")
        if evidence["sample_recent_skp"]:
            lines.append("Danh sách file .skp thật gần nhất hiện có trong kho:")
            for s in evidence["sample_recent_skp"]:
                lines.append(f"- [ID:{s['id']}] {s['project_name']} / {s['file_name']} ({_fmt_mtime(float(s.get('mtime') or 0))})")

    return "\n".join(lines)


def build_deterministic_grounded_report(evidence: dict[str, Any]) -> str:
    """Zero-hallucination fallback report built 100% from real DB records."""
    totals = evidence["totals"]
    if not evidence["has_matches"]:
        lines = [
            f"📌 Báo cáo kiểm tra dữ liệu thật cho yêu cầu \"{evidence['query']}\":",
            f"• Hiện trong kho dữ liệu có {totals['portfolio_cases']} công trình, {totals['skp_files']} file `.skp`, {totals['zalo_files']} file Zalo — nhưng **chưa tìm thấy mục nào khớp từ khóa** `{', '.join(evidence['terms'])}`.",
        ]
        if evidence["sample_recent_cases"]:
            lines.append("\n📂 Các công trình thật gần nhất hiện có:")
            for c in evidence["sample_recent_cases"][:5]:
                lines.append(f"• {c['project_name']} (`{c['folder_path']}`)")
        elif evidence["sample_recent_skp"]:
            lines.append("\n📦 Các file `.skp` thật mới nhất hiện có:")
            for s in evidence["sample_recent_skp"][:5]:
                lines.append(f"• {s['project_name']} / `{s['file_name']}` ({_fmt_mtime(float(s.get('mtime') or 0))})")
        lines.append("\n💡 Nếu thư mục mới chưa được quét, anh gửi đường dẫn (VD: `D:\\2026`) hoặc chạy `/learn_portfolio` để em lập chỉ mục thật.")
        return "\n".join(lines)

    lines = [f"📌 Kết quả lọc dữ liệu thật cho \"{evidence['query']}\" (mới nhất trước):"]
    if evidence["matched_cases"]:
        lines.append("\n📂 Công trình thật tìm thấy:")
        for c in evidence["matched_cases"][:5]:
            lines.append(
                f"• **{c['project_name']}** — `{c['folder_path']}` "
                f"(SKP: {len(c.get('skp_files', []))}, CAD: {len(c.get('live_cad_files', []))}, Ảnh: {len(c.get('live_images', []))})"
            )
    if evidence["matched_skp"]:
        lines.append("\n📦 File `.skp` thật mới nhất:")
        for s in evidence["matched_skp"][:5]:
            st = "✅ Đã học sâu" if s.get("learned") else "⏳ Chưa mở đọc bên trong"
            lines.append(
                f"• `{s['file_name']}` ({s['project_name']}, {_fmt_mtime(float(s.get('mtime') or 0))}) — {st}"
            )
    if evidence["unlearned_skp"]:
        lines.append(
            f"\n⚠️ Lưu ý trung thực: Có {len(evidence['unlearned_skp'])} file `.skp` khớp từ khóa nhưng **chưa mở đọc bên trong SketchUp**, "
            "nên em không tự đoán vật liệu/kích thước. Anh bấm nút bên dưới hoặc dùng `/learn_skp` để học sâu file thật."
        )
    return "\n".join(lines)


def detect_ungrounded_claims(reply: str, evidence: dict[str, Any]) -> list[str]:
    """Post-generation guard: flag classic fabricated project placeholders not in real evidence."""
    if not reply:
        return ["Phản hồi trống."]
    evidence_blob = strip_accents(format_grounded_evidence(evidence)) + " " + strip_accents(evidence.get("query", ""))
    reply_norm = strip_accents(reply)
    violations: list[str] = []
    for marker in _HALLUCINATION_MARKERS:
        m_norm = strip_accents(marker)
        if m_norm in reply_norm and m_norm not in evidence_blob:
            violations.append(f"Phát hiện cụm dự án giả không có trong dữ liệu thật: '{marker}'")
    return violations
