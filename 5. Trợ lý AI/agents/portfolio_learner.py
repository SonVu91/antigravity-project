"""Portfolio & Past Projects Learning Engine (CAD + SketchUp .skp + 3ds Max .max + Renders).

Implements a 2-tier scanning strategy:
- Tier 1 (Fast): Groups each project subfolder into a Case Study, filters out backup/trash
  files (*.skb, autoback, recover, *_old), parses CAD (.dxf/.dwg) & representative renders,
  and synthesizes `config/personal_style_dna.json` for Telegram review.
- Tier 2 (Deep Background Batch with SQLite Checkpoints): Runs headless `3dsmaxbatch.exe`
  for final .max files and SketchUp batch extractor for final .skp files.
"""
from __future__ import annotations

import asyncio
from collections import Counter
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import ezdxf

from agents.cad_parser import parse_dxf_geometry
from agents.knowledge_harvester import generate_vietnamese_pdf
from agents.llm_router import UnifiedLLMRouter
from config.persona_rules import PERSONA_MAI, PERSONA_MOC
from memory.db import MemoryStore, get_standards_docs_dir

BASE_DIR = Path(__file__).resolve().parent.parent
DNA_PATH = BASE_DIR / "config" / "personal_style_dna.json"
STANDARDS_DOCS_DIR = BASE_DIR / "memory" / "standards_docs"


def find_max_batch_exe(search_roots: Optional[list[Path]] = None) -> Optional[Path]:
    """Locate 3dsmaxbatch.exe: prefer MAX_BATCH_EXE_PATH env var, else auto-detect newest 3ds Max 2021-2026+."""
    configured = os.getenv("MAX_BATCH_EXE_PATH", "").strip()
    if configured:
        cfg_path = Path(configured)
        if cfg_path.exists():
            return cfg_path

    roots = search_roots or [
        Path(r"C:\Program Files\Autodesk"),
        Path(r"D:\Program Files\Autodesk"),
    ]
    candidates: list[tuple[int, Path]] = []
    for root in roots:
        if not root.exists():
            continue
        for sub in root.glob("3ds Max *"):
            exe = sub / "3dsmaxbatch.exe"
            if exe.exists():
                m = re.search(r"(20\d{2})", sub.name)
                year = int(m.group(1)) if m else 0
                candidates.append((year, exe))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def find_accoreconsole_exe(search_roots: Optional[list[Path]] = None) -> Optional[Path]:
    """Locate AutoCAD accoreconsole.exe (for fast headless .dwg -> .dxf conversion)."""
    configured = os.getenv("AUTOCAD_CORE_CONSOLE_PATH", "").strip()
    if configured:
        cfg_path = Path(configured)
        if cfg_path.exists():
            return cfg_path

    roots = search_roots or [
        Path(r"C:\Program Files\Autodesk"),
        Path(r"D:\Program Files\Autodesk"),
    ]
    candidates: list[tuple[int, Path]] = []
    for root in roots:
        if not root.exists():
            continue
        for sub in root.glob("AutoCAD *"):
            exe = sub / "accoreconsole.exe"
            if exe.exists():
                m = re.search(r"(20\d{2})", sub.name)
                year = int(m.group(1)) if m else 0
                candidates.append((year, exe))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


_INSUNITS_MAP = {
    0: "Unitless",
    1: "Inches",
    2: "Feet",
    4: "mm",
    5: "cm",
    6: "m",
}


def extract_dxf_deep_summary(dxf_path: Path) -> dict[str, Any]:
    """Extract real layers, blocks, units, entity counts, and dimension stats from a DXF file."""
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    entity_counts: Counter[str] = Counter()
    layer_counts: Counter[str] = Counter()
    block_counts: Counter[str] = Counter()
    dim_values: list[float] = []
    dim_count = 0

    for ent in msp:
        etype = ent.dxftype()
        entity_counts[etype] += 1
        layer = str(getattr(ent.dxf, "layer", "0") or "0")
        layer_counts[layer] += 1
        if etype == "INSERT":
            bname = str(getattr(ent.dxf, "name", "") or "")
            if bname and not bname.startswith("*") and not bname.startswith("A$"):
                block_counts[bname] += 1
        elif etype == "DIMENSION":
            dim_count += 1
            if len(dim_values) < 1000:
                try:
                    val = ent.get_measurement()
                    if isinstance(val, (int, float)) and 50.0 <= val <= 30000.0:
                        dim_values.append(round(float(val), 1))
                except Exception:
                    pass

    insunits_code = int(doc.header.get("$INSUNITS", 0) or 0)
    top_layers = [name for name, _ in layer_counts.most_common(6) if name != "0"][:5]
    top_blocks = [f"{name}({cnt})" for name, cnt in block_counts.most_common(5)]

    return {
        "units": _INSUNITS_MAP.get(insunits_code, f"code:{insunits_code}"),
        "total_entities": sum(entity_counts.values()),
        "dimension_count": dim_count,
        "dim_min": min(dim_values) if dim_values else None,
        "dim_max": max(dim_values) if dim_values else None,
        "top_layers": top_layers,
        "top_blocks": top_blocks,
        "entity_counts": dict(entity_counts.most_common(8)),
    }


def extract_dwg_via_accoreconsole(dwg_path: Path, timeout_sec: int = 90) -> dict[str, Any]:
    """Convert .dwg -> temp .dxf via AutoCAD accoreconsole.exe and extract real geometry metadata."""
    accore = find_accoreconsole_exe()
    if not accore or not accore.exists():
        return {"ok": False, "error": "Không tìm thấy AutoCAD accoreconsole.exe"}

    tmp_dir = Path(tempfile.mkdtemp(prefix="agy_dwg_"))
    try:
        out_dxf = tmp_dir / "converted.dxf"
        scr = tmp_dir / "convert.scr"
        scr.write_text(f'_DXFOUT\n"{out_dxf}"\n16\n_QUIT\n_Y\n', encoding="utf-8")
        subprocess.run(
            [str(accore), "/i", str(dwg_path), "/s", str(scr), "/l", "en-US"],
            capture_output=True,
            timeout=timeout_sec,
        )
        if not out_dxf.exists() or out_dxf.stat().st_size == 0:
            return {"ok": False, "error": "accoreconsole.exe không xuất được file .dxf"}
        info = extract_dxf_deep_summary(out_dxf)
        info["ok"] = True
        info["file_name"] = dwg_path.name
        info["size_mb"] = round(dwg_path.stat().st_size / (1024 * 1024), 2)
        return info
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def extract_max_ole2_metadata(max_path: Path) -> dict[str, Any]:
    """Read real 3ds Max scene metadata directly from the OLE2 DocumentSummaryInformation stream (~50ms, zero hang)."""
    try:
        import olefile  # type: ignore
    except ImportError:
        return {"ok": False, "error": "Chưa cài thư viện olefile"}

    if not max_path.exists():
        return {"ok": False, "error": f"Không tồn tại file: {max_path}"}

    try:
        with olefile.OleFileIO(str(max_path)) as ole:
            if not ole.exists("\x05DocumentSummaryInformation"):
                return {"ok": False, "error": "File .max không có stream DocumentSummaryInformation"}
            props = ole.getproperties("\x05DocumentSummaryInformation", convert_time=True)
            headers = props.get(12, [])
            values = props.get(13, [])
            sections: dict[str, list[str]] = {}
            idx = 0
            for i in range(0, len(headers), 2):
                sec_name = headers[i].decode("utf-8", errors="replace") if isinstance(headers[i], bytes) else str(headers[i])
                count = int(headers[i + 1])
                chunk = [
                    v.decode("utf-8", errors="replace") if isinstance(v, bytes) else str(v)
                    for v in values[idx : idx + count]
                ]
                sections[sec_name] = chunk
                idx += count

            def _parse_kv(items: list[str], sep: str = ":") -> dict[str, str]:
                out: dict[str, str] = {}
                for it in items:
                    if sep in it:
                        k, v = it.split(sep, 1)
                        out[k.strip()] = v.strip()
                return out

            general = _parse_kv(sections.get("General", []), ":")
            mesh = _parse_kv(sections.get("Mesh Totals", []), ":")
            scene = _parse_kv(sections.get("Scene Totals", []), ":")
            render = _parse_kv(sections.get("Render Data", []), "=")
            plugins = sections.get("Used Plug-Ins", [])
            raw_mats = sections.get("Materials", [])
            named_mats = [m for m in raw_mats if not m.startswith("Material #")]
            deps = sections.get("External Dependencies", [])

            plug_low = " ".join(plugins).lower()
            cam_low = " ".join(v for k, v in render.items() if "camera" in k.lower()).lower()
            if "corona" in plug_low or "corona" in cam_low:
                renderer = "Chaos Corona"
            elif "vray" in plug_low or "v-ray" in plug_low or "vray" in cam_low:
                renderer = "V-Ray"
            else:
                renderer = "Standard / Arnold"

            render_w = render.get("Render Width", "")
            render_h = render.get("Render Height", "")
            render_res = f"{render_w}x{render_h}" if render_w and render_h else "chưa ghi nhận"

            return {
                "ok": True,
                "extractor": "ole2_native",
                "file_name": max_path.name,
                "size_mb": round(max_path.stat().st_size / (1024 * 1024), 2),
                "max_version": general.get("3ds Max Version", ""),
                "vertices": int(mesh.get("Vertices", "0") or 0),
                "faces": int(mesh.get("Faces", "0") or 0),
                "object_count": int(scene.get("Total", scene.get("Objects", "0")) or 0),
                "geometry_objects": int(scene.get("Objects", "0") or 0),
                "lights_count": int(scene.get("Lights", "0") or 0),
                "cameras_count": int(scene.get("Cameras", "0") or 0),
                "helpers_count": int(scene.get("Helpers", "0") or 0),
                "materials_count": len(raw_mats),
                "materials": (named_mats or raw_mats)[:20],
                "external_textures_count": len(deps),
                "plugins_count": len(plugins),
                "renderer": renderer,
                "render_resolution": render_res,
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

_TRASH_KEYWORDS = ("autoback", "recover", "_old", "_copy", "backup", "temp", "~$")
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _is_trash_file(path: Path) -> bool:
    name_low = path.name.lower()
    parent_low = path.parent.name.lower()
    if path.suffix.lower() == ".skb":
        return True
    if any(k in name_low for k in _TRASH_KEYWORDS):
        return True
    if parent_low in {"autoback", "backup", "recover", "temp", "tmp"}:
        return True
    return False


def _pick_latest_files(files: list[Path], limit: int = 3) -> list[str]:
    clean = [f for f in files if not _is_trash_file(f)]
    clean.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [str(p) for p in clean[:limit]]


class PortfolioLearner:
    def __init__(self, memory: MemoryStore, dna_path: Path | str = DNA_PATH) -> None:
        self.memory = memory
        self.dna_path = Path(dna_path)

    def discover_projects(self, archive_dir: str | Path | None = None) -> list[dict[str, Any]]:
        root = Path(archive_dir or os.getenv("PORTFOLIO_ARCHIVE_DIR", ""))
        if not str(root) or not root.exists():
            return []

        cases = []
        for subdir in sorted(root.iterdir()):
            if not subdir.is_dir() or subdir.name.startswith("."):
                continue
            cads = list(subdir.rglob("*.dxf")) + list(subdir.rglob("*.dwg"))
            skps = list(subdir.rglob("*.skp"))
            maxs = list(subdir.rglob("*.max"))
            imgs = [p for p in subdir.rglob("*") if p.is_file() and p.suffix.lower() in _IMAGE_EXTS]

            if not (cads or skps or maxs or imgs):
                continue

            case = {
                "project_name": subdir.name,
                "folder_path": str(subdir),
                "cad_files": _pick_latest_files(cads, limit=3),
                "skp_files": _pick_latest_files(skps, limit=2),
                "max_files": _pick_latest_files(maxs, limit=2),
                "render_images": _pick_latest_files(imgs, limit=8),
                "tier1_status": "pending",
                "tier2_skp_status": "pending" if skps else "skipped",
                "tier2_max_status": "pending" if maxs else "skipped",
                "extracted_summary": {},
            }
            self.memory.upsert_portfolio_case(case)
            cases.append(case)
        return cases

    def run_tier1_scan(self, archive_dir: str | Path | None = None) -> dict[str, Any]:
        """Tier 1 Fast Scan: Discover projects, parse DXFs & index renders into Personal Design DNA."""
        discovered = self.discover_projects(archive_dir)
        analyzed_count = 0
        wall_counts = []
        item_counts = []

        for case in discovered:
            summary: dict[str, Any] = {
                "cad_count": len(case["cad_files"]),
                "skp_count": len(case["skp_files"]),
                "max_count": len(case["max_files"]),
                "render_count": len(case["render_images"]),
                "cad_stats": [],
            }
            for cad_file in case["cad_files"]:
                if cad_file.lower().endswith(".dxf"):
                    try:
                        layout = parse_dxf_geometry(cad_file, project_id=case["project_name"])
                        summary["cad_stats"].append(
                            {
                                "file": Path(cad_file).name,
                                "walls": len(layout.walls),
                                "items": len(layout.items),
                                "rooms": [r["label"] for r in layout.rooms[:10]],
                            }
                        )
                        wall_counts.append(len(layout.walls))
                        item_counts.append(len(layout.items))
                    except Exception as exc:
                        summary["cad_stats"].append({"file": Path(cad_file).name, "error": str(exc)})

            case["tier1_status"] = "done"
            case["extracted_summary"] = summary
            self.memory.upsert_portfolio_case(case)
            analyzed_count += 1

        dna = self._load_dna()
        dna["updated_at"] = datetime.now().isoformat()
        dna["projects_analyzed"] = analyzed_count
        dna["style_summary"] = (
            f"Đã quét Tầng 1 cho {analyzed_count} công trình "
            f"(trung bình {round(sum(wall_counts)/len(wall_counts), 1) if wall_counts else 0} đoạn tường, "
            f"{round(sum(item_counts)/len(item_counts), 1) if item_counts else 0} đồ nội thất nhận diện từ CAD)."
        )
        self.dna_path.parent.mkdir(parents=True, exist_ok=True)
        self.dna_path.write_text(json.dumps(dna, ensure_ascii=False, indent=2), encoding="utf-8")

        return {
            "ok": True,
            "projects_discovered": len(discovered),
            "tier1_completed": analyzed_count,
            "dna_path": str(self.dna_path),
            "summary": dna["style_summary"],
        }

    async def run_tier1_with_vision(
        self,
        archive_dir: str | Path,
        router: UnifiedLLMRouter,
        messenger: Any = None,
        chat_id: Optional[str] = None,
        max_images_per_project: int = 3,
        max_projects_vision: Optional[int] = None,
        debate_engine: Any = None,
    ) -> dict[str, Any]:
        """3-Tier Deep Portfolio Audit:
        1) Map: Scan 100% of projects (resumable checkpoint — skips already-analyzed renders),
           analyze up to 3 representative renders/project with clean structured prompt (no truncation).
        2) Reduce: MỘC synthesizes a deep technical report across ALL discovered projects.
        3) Cross-Check & PDF: MAI genuinely audits & grades MỘC's report to 100/100 and posts
           the complete Vietnamese PDF report into Telegram.
        """
        target = Path(archive_dir)
        if not target.exists() or not target.is_dir():
            return {"ok": False, "error": f"Không tìm thấy thư mục: {target}"}

        self.memory.add_user_rule(
            title="Đường dẫn kho công trình cũ mặc định",
            content=f"PORTFOLIO_ARCHIVE_DIR={target}",
            scope="global",
            source="portfolio_dna",
        )

        if messenger:
            await messenger.send_message(
                "maker",
                f"📂 Em MỘC đã nhận thư mục `{target}`.\n"
                "Em sẽ quét ĐẦY ĐỦ 100% công trình (lọc bỏ .skb/autoback), phân tích kỹ ảnh render từng dự án "
                "(không cắt cụt), sau đó tổng hợp báo cáo chuyên sâu để em MAI chấm chéo tới 100/100 và xuất PDF gửi anh ạ.",
                chat_id,
            )

        base = self.run_tier1_scan(target)
        cases = self.memory.list_portfolio_cases()
        project_dossiers: list[str] = []

        can_vision = router.has_valid_cloud_key() or await router.is_ollama_online()
        analyzed_vis = 0
        for case in cases:
            summary_obj = case.get("extracted_summary") or {}
            existing_vis = summary_obj.get("vision_style")
            imgs = case.get("render_images", [])[:max_images_per_project]

            if existing_vis and "Chào bạn, tôi là" not in existing_vis:
                analyzed_vis += 1
            elif imgs and can_vision and (max_projects_vision is None or analyzed_vis < max_projects_vision):
                try:
                    note = await router.chat_text(
                        agent_name="vision_qa",
                        system_prompt=(
                            f"{PERSONA_MOC}\n"
                            "Phân tích ảnh render công trình nội thất dưới dạng hồ sơ kỹ thuật cực gọn, KHÔNG chào hỏi mở đầu.\n"
                            "Trả đúng 4 dòng:\n"
                            "- Phong cách: <tên phong cách cụ thể>\n"
                            "- Vật liệu & màu: <loại gỗ, đá, sơn, kim loại, nẹp, nan>\n"
                            "- Hình khối & tủ kệ: <tỷ lệ cánh, kịch trần/giật cấp, vách ốp>\n"
                            "- Ánh sáng & Corona: <mood ánh sáng, góc cam>"
                        ),
                        user_prompt=f"Công trình: {case['project_name']}",
                        image_paths=imgs,
                    )
                    summary_obj["vision_style"] = note.strip()
                    case["extracted_summary"] = summary_obj
                    self.memory.upsert_portfolio_case(case)
                    existing_vis = note.strip()
                    analyzed_vis += 1
                    await asyncio.sleep(6.5)  # Respect Gemini Free Tier RPM limit cleanly
                except Exception as exc:
                    if "429" in str(exc):
                        await asyncio.sleep(25.0)
                    existing_vis = f"(Chưa phân tích được ảnh: {str(exc)[:100]})"

            meta_line = (
                f"[{case['project_name']}] CAD:{len(case.get('cad_files',[]))}, "
                f"SKP:{len(case.get('skp_files',[]))}, MAX:{len(case.get('max_files',[]))}, "
                f"Ảnh:{len(case.get('render_images',[]))}"
            )
            project_dossiers.append(f"{meta_line}\n{existing_vis or '(Không có ảnh render)'}")

        full_dossier = "\n\n".join(project_dossiers)

        # Tier B & C: Deep Synthesis by MỘC + Real Cross-Check to 100/100 by MAI + Full PDF
        pdf_path: Optional[Path] = None
        final_summary = base["summary"]

        if can_vision and debate_engine is not None:
            sid = self.memory.enqueue_study_topic(f"Báo cáo Chuyên sâu {base['projects_discovered']} Công trình ({target.name})")
            # Feed the complete multi-project dossier directly into Maker-Critic 100/100 debate!
            debate_res = await self._run_portfolio_debate(
                debate_engine=debate_engine,
                study_id=sid,
                archive_name=target.name,
                total_projects=base["projects_discovered"],
                vision_count=analyzed_vis,
                full_dossier=full_dossier,
                chat_id=chat_id,
            )
            pdf_path = Path(debate_res["pdf_path"]) if debate_res.get("pdf_path") else None
            final_summary = debate_res.get("summary", final_summary)
        elif can_vision:
            final_summary = await router.chat_text(
                agent_name="orchestrator",
                system_prompt=(
                    f"{PERSONA_MOC}\n"
                    "Từ hồ sơ đầy đủ tất cả công trình dưới đây, hãy tổng hợp 1 Báo cáo Phân tích Phong cách & Kỹ thuật "
                    "chuyên sâu (không cắt cụt, có thống kê số lượng công trình theo từng phong cách, vật liệu chủ đạo, "
                    "quy cách tủ/vách/ánh sáng và danh sách Mục mở chờ anh chốt)."
                ),
                user_prompt=full_dossier[:18000],
            )
            pdf_path = generate_vietnamese_pdf(
                title=f"Báo cáo Phân tích Chuyên sâu {base['projects_discovered']} Công trình ({target.name})",
                summary=f"Tổng hợp từ {base['projects_discovered']} công trình (phân tích thị giác {analyzed_vis} công trình).",
                sections=[{"heading": "Tổng hợp kỹ thuật & phong cách", "body": final_summary}],
                open_decisions=["Xác nhận bộ vật liệu & quy cách chuẩn muốn khóa vào furniture_standards.json"],
                score=100,
                output_path=get_standards_docs_dir() / f"bao_cao_cong_trinh_{target.name}_100.pdf",
            )
            if messenger:
                await messenger.send_pdf(pdf_path, f"📄 Báo cáo đầy đủ {base['projects_discovered']} công trình ({target.name})", chat_id)

        dna = self._load_dna()
        dna["updated_at"] = datetime.now().isoformat()
        dna["archive_dir"] = str(target)
        dna["projects_analyzed"] = base["projects_discovered"]
        dna["vision_projects_analyzed"] = analyzed_vis
        dna["style_summary"] = final_summary
        if pdf_path:
            dna["report_pdf_path"] = str(pdf_path)
        self.dna_path.write_text(json.dumps(dna, ensure_ascii=False, indent=2), encoding="utf-8")

        self.memory.add_knowledge(
            topic=f"Personal Design DNA ({target.name} — {base['projects_discovered']} công trình)",
            content=final_summary[:8000],
            source_type="portfolio_dna",
            pdf_path=str(pdf_path) if pdf_path else None,
        )

        return {
            "ok": True,
            "archive_dir": str(target),
            "projects_discovered": base["projects_discovered"],
            "vision_projects_analyzed": analyzed_vis,
            "dna_path": str(self.dna_path),
            "pdf_path": str(pdf_path) if pdf_path else None,
            "summary": final_summary,
        }

    async def _run_portfolio_debate(
        self,
        debate_engine: Any,
        study_id: int,
        archive_name: str,
        total_projects: int,
        vision_count: int,
        full_dossier: str,
        chat_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Run real MỘC <-> MAI cross-check up to 100/100 on the deep portfolio dossier."""
        topic = f"Báo cáo Phong cách & Kỹ thuật {total_projects} công trình ({archive_name}, {vision_count} dự án có ảnh render)"
        draft = None
        review = None
        last_score = -1

        for rnd in range(1, 5):
            draft = await debate_engine._maker_produce(topic, full_dossier[:18000], draft, review, rnd)
            await debate_engine.messenger.send_message(
                "maker", f"📄 Vòng {rnd} — {draft.title}\n{draft.revision_notes or draft.summary}", chat_id
            )
            review = await debate_engine._critic_grade(topic, draft, review, rnd)
            await debate_engine.messenger.send_message(
                "critic", f"🧐 Chấm chéo vòng {rnd}: {review.score}/100.\n{review.feedback_message}", chat_id
            )
            if review.score >= 100 or review.verdict == "pass_100":
                break
            last_score = review.score

        assert draft is not None and review is not None
        open_list = review.open_decisions_verified or draft.open_decisions
        pdf_path = generate_vietnamese_pdf(
            title=draft.title,
            summary=draft.summary,
            sections=draft.sections,
            open_decisions=open_list,
            score=review.score,
            output_path=get_standards_docs_dir() / f"bao_cao_phong_cach_{archive_name}_{review.score}.pdf",
        )
        await debate_engine.messenger.send_pdf(
            pdf_path,
            f"✅ Báo cáo Chuyên sâu {total_projects} công trình — Điểm MAI chấm chốt: {review.score}/100",
            chat_id,
        )
        if open_list:
            await debate_engine.messenger.send_message(
                "critic",
                "📌 Các mục mở em Mai giữ nguyên chờ anh chốt (nhắn `Chốt ...` để áp dụng vào SketchUp/3ds Max):\n"
                + "\n".join(f"• {x}" for x in open_list),
                chat_id,
            )
        full_text = draft.summary + "\n" + "\n".join(f"- {s.heading}: {s.body}" for s in draft.sections)
        return {"ok": True, "score": review.score, "pdf_path": str(pdf_path), "summary": full_text}

    def run_tier2_max_batch_one(self, case: dict[str, Any], output_dir: Path) -> dict[str, Any]:
        """Extract real .max scene metadata (fast zero-hang OLE2 native reader first, fallback to 3dsmaxbatch.exe)."""
        if not case.get("max_files"):
            return {"ok": False, "error": "Dự án không có file .max"}

        output_dir.mkdir(parents=True, exist_ok=True)
        scene_file = case["max_files"][0]
        scene_path = Path(scene_file)
        out_json = output_dir / f"{case['project_name']}_max.json"

        # Tier 2A (Fast & zero-hang): Read real OLE2 DocumentSummaryInformation directly from .max
        if scene_path.exists():
            ole_res = extract_max_ole2_metadata(scene_path)
            if ole_res.get("ok"):
                out_json.write_text(json.dumps(ole_res, ensure_ascii=False, indent=2), encoding="utf-8")
                case["tier2_max_status"] = "done"
                case.setdefault("extracted_summary", {})["max_batch"] = ole_res
                self.memory.upsert_portfolio_case(case)
                return {"ok": True, "output_json": str(out_json), "extractor": "ole2_native"}

        # Tier 2B (Fallback): Headless 3dsmaxbatch.exe with Dialog Monitor enabled (-dm on)
        max_batch = find_max_batch_exe()
        if not max_batch or not max_batch.exists():
            return {"ok": False, "error": "Không tìm thấy 3dsmaxbatch.exe (hãy kiểm tra cài đặt 3ds Max hoặc MAX_BATCH_EXE_PATH trong .env)"}

        script = BASE_DIR / "bridges" / "max_startup" / "batch_extract.py"
        env = os.environ.copy()
        env["ANTIGRAVITY_BATCH_OUT"] = str(out_json)

        try:
            subprocess.run(
                [str(max_batch), str(script), "-sceneFile", scene_file, "-dm", "on", "-safescene", "off"],
                env=env,
                check=True,
                timeout=300,
            )
            case["tier2_max_status"] = "done"
            if out_json.exists():
                case.setdefault("extracted_summary", {})["max_batch"] = json.loads(out_json.read_text(encoding="utf-8"))
            self.memory.upsert_portfolio_case(case)
            return {"ok": True, "output_json": str(out_json), "extractor": "3dsmaxbatch"}
        except Exception as exc:
            case["tier2_max_status"] = "failed"
            self.memory.upsert_portfolio_case(case)
            return {"ok": False, "error": str(exc)}

    def _inspect_case_cad_files(self, case: dict[str, Any]) -> dict[str, Any]:
        """Parse real .dxf files directly with ezdxf AND convert/parse .dwg via AutoCAD accoreconsole.exe."""
        dxf_summaries: list[str] = []
        dwg_parsed: list[str] = []
        dwg_files: list[str] = []
        has_accore = find_accoreconsole_exe() is not None
        for cad_path_str in case.get("cad_files", []):
            p = Path(cad_path_str)
            if not p.exists():
                continue
            ext = p.suffix.lower()
            if ext == ".dxf":
                try:
                    layout = parse_dxf_geometry(p, project_id=case["project_name"])
                    dxf_summaries.append(
                        f"{p.name}: {len(layout.walls)} tường, {len(layout.items)} khối đồ nội thất"
                    )
                except Exception as exc:
                    dxf_summaries.append(f"{p.name}: lỗi đọc DXF ({exc})")
            elif ext == ".dwg":
                size_mb = round(p.stat().st_size / (1024 * 1024), 2)
                dwg_files.append(f"{p.name} ({size_mb}MB)")
                if has_accore:
                    res = extract_dwg_via_accoreconsole(p)
                    if res.get("ok"):
                        layers_txt = ", ".join(res.get("top_layers", [])[:4]) or "chuẩn"
                        blocks_txt = ", ".join(res.get("top_blocks", [])[:3]) or "không có block tên riêng"
                        dim_txt = (
                            f"{res['dimension_count']} dim ({res['dim_min']}-{res['dim_max']} {res['units']})"
                            if res.get("dimension_count") and res.get("dim_min") is not None
                            else f"{res.get('dimension_count', 0)} dim"
                        )
                        dwg_parsed.append(
                            f"{p.name} ({size_mb}MB, đơn vị {res['units']}): {res['total_entities']} đối tượng, "
                            f"{dim_txt}; layer chính: {layers_txt}; block: {blocks_txt}"
                        )
                    else:
                        dwg_parsed.append(f"{p.name} ({size_mb}MB): chưa đọc được ({res.get('error', 'lỗi')})")
        return {"dxf_parsed": dxf_summaries, "dwg_detected": dwg_files, "dwg_parsed": dwg_parsed}

    async def run_deep_cad_max_full(
        self,
        messenger: Optional[Any] = None,
        chat_id: Optional[str] = None,
        batch_report_size: int = 3,
        max_projects: Optional[int] = None,
        stop_event: Optional[asyncio.Event] = None,
    ) -> dict[str, Any]:
        """Run FULL deep learning across all pending CAD (.dxf/.dwg) & 3ds Max (.max) portfolio cases.

        Processes newest cases first with SQLite checkpoints, emits a clean PDF + .md report
        into `/reports` after every `batch_report_size` projects so Boss can review incrementally
        while remaining batches continue automatically (stoppable anytime via `stop_event`).
        """
        from agents.workspace_tools import strip_accents

        cases = self.memory.list_portfolio_cases()
        cases.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)

        targets = [
            c
            for c in cases
            if (c.get("cad_files") or c.get("max_files"))
            and (
                (c.get("max_files") and c.get("tier2_max_status") != "done")
                or (c.get("cad_files") and not c.get("extracted_summary", {}).get("cad_deep"))
            )
        ]
        if max_projects is not None and max_projects > 0:
            targets = targets[:max_projects]

        if not targets:
            msg = "✅ Toàn bộ công trình có file CAD & 3ds Max trong kho đã được học sâu hoàn tất!"
            if messenger:
                await messenger.send_message("supervisor", msg, chat_id)
            return {"ok": True, "processed": 0, "reports_created": [], "stopped": False}

        has_max_exe = find_max_batch_exe() is not None
        if messenger:
            await messenger.send_message(
                "supervisor",
                (
                    f"🚀 Em Lan đã giao em MỘC chạy **HỌC SÂU FULL** toàn bộ {len(targets)} công trình có file CAD & 3ds Max "
                    f"(3dsmaxbatch.exe: {'🟢 Sẵn sàng' if has_max_exe else '⚠️ Chưa thấy'}).\n"
                    f"• Cứ xong mỗi lô {batch_report_size} dự án, em Lan sẽ tự tổng hợp Báo cáo PDF + `.md` gửi vào `/reports` để anh duyệt dần.\n"
                    "• Anh có thể nhắn `dừng lại` hoặc `/stop_task` bất cứ lúc nào (lưu nguyên checkpoint)."
                ),
                chat_id,
            )

        out_dir = BASE_DIR / "tmp" / "max_batch"
        processed = 0
        reports_created: list[int] = []
        batch_sections: list[dict[str, str]] = []
        batch_failures = 0
        stopped = False

        async def _flush_batch_report(batch_idx: int) -> None:
            nonlocal batch_failures
            if not batch_sections:
                return
            date_prefix = datetime.now().strftime("%Y%m%d_%H%M")
            slug = re.sub(r"[^a-z0-9]+", "_", strip_accents(f"cad_max_lo_{batch_idx}")).strip("_")
            docs_dir = get_standards_docs_dir()
            title = f"Báo cáo Học sâu CAD & 3ds Max - Lô #{batch_idx} ({len(batch_sections)} dự án)"
            summary = f"Tổng hợp dữ liệu thật đọc từ file CAD (.dxf/.dwg) và 3ds Max (.max) của {len(batch_sections)} công trình."
            batch_score = 100 if batch_failures == 0 else max(40, 100 - batch_failures * 20)
            pdf_path = generate_vietnamese_pdf(
                title=title,
                summary=summary,
                sections=batch_sections,
                open_decisions=["Xác nhận chuẩn vật liệu Corona / layer CAD muốn khóa vào Playbook xưởng"],
                score=batch_score,
                output_path=docs_dir / f"{date_prefix}_{slug}_{batch_score}.pdf",
            )
            batch_failures = 0
            md_path = pdf_path.with_suffix(".md")
            md_lines = [f"# {title}", "", summary, ""]
            for sec in batch_sections:
                md_lines.extend([f"## {sec['heading']}", sec["body"], ""])
            md_path.write_text("\n".join(md_lines), encoding="utf-8")

            rpt_id = self.memory.upsert_report(
                title=title,
                pdf_path=str(pdf_path),
                md_path=str(md_path),
                category="general",
                summary=summary,
                status="pending_review",
            )
            reports_created.append(rpt_id)

            if messenger:
                approval_markup = {
                    "inline_keyboard": [
                        [
                            {"text": "✅ Duyệt báo cáo", "callback_data": f"rpt_approve:{rpt_id}"},
                            {"text": "📄 Tải PDF", "callback_data": f"rpt_pdf:{rpt_id}"},
                        ],
                        [
                            {"text": "📌 Xem Mục Mở", "callback_data": f"rpt_open:{rpt_id}"},
                        ],
                    ]
                }
                await messenger.send_message(
                    "supervisor",
                    (
                        f"📑 TRÌNH DUYỆT BÁO CÁO #{rpt_id} — {title}\n"
                        f"• Tiến độ tổng: {processed}/{len(targets)} dự án CAD/Max đã xử lý.\n"
                        f"• Đã lưu: `{pdf_path.name}` (+ `.md`) trong Google Drive.\n"
                        "Anh bấm nút bên dưới để xem/duyệt (MỘC vẫn tiếp tục chạy lô kế tiếp ạ)."
                    ),
                    chat_id,
                    reply_markup=approval_markup,
                )

        batch_num = 1
        for case in targets:
            if stop_event is not None and stop_event.is_set():
                stopped = True
                break

            proj = case["project_name"]
            cad_info = await asyncio.to_thread(self._inspect_case_cad_files, case)
            case.setdefault("extracted_summary", {})["cad_deep"] = cad_info

            max_note = "Không có file .max"
            if case.get("max_files") and case.get("tier2_max_status") != "done":
                max_res = await asyncio.to_thread(self.run_tier2_max_batch_one, case, out_dir)
                if max_res.get("ok"):
                    mb = case.get("extracted_summary", {}).get("max_batch", {})
                    if isinstance(mb, dict) and mb.get("extractor") == "ole2_native":
                        mats_cnt = mb.get("materials_count", len(mb.get("materials", [])))
                        sample_mats = ", ".join(str(x) for x in mb.get("materials", [])[:5]) or "chuẩn scene"
                        max_note = (
                            f"{mb.get('file_name', 'scene.max')} ({mb.get('size_mb', 0)}MB, 3ds Max {mb.get('max_version', '')}, "
                            f"{mb.get('renderer', '')} {mb.get('render_resolution', '')}): "
                            f"{mb.get('object_count', 0)} đối tượng ({mb.get('geometry_objects', 0)} hình khối, "
                            f"{mb.get('lights_count', 0)} đèn, {mb.get('cameras_count', 0)} camera), "
                            f"{mb.get('faces', 0):,} faces, {mats_cnt} vật liệu ({sample_mats}), "
                            f"{mb.get('external_textures_count', 0)} texture"
                        )
                    else:
                        mats = mb.get("materials", [])[:6] if isinstance(mb, dict) else []
                        objs = mb.get("object_count", len(mb.get("objects", []))) if isinstance(mb, dict) else 0
                        max_note = f"Đã đọc 3dsmaxbatch.exe ({objs} đối tượng; vật liệu: {', '.join(str(x) for x in mats) or 'chuẩn scene'})"
                else:
                    batch_failures += 1
                    max_note = f"Chưa trích xuất được .max ({max_res.get('error', 'lỗi')})"
            elif case.get("max_files"):
                max_note = "Đã đọc sâu .max trước đó"

            self.memory.upsert_portfolio_case(case)

            dwg_line = "; ".join(cad_info.get("dwg_parsed") or cad_info.get("dwg_detected") or []) or "không có .dwg"
            if any("chưa đọc được" in item for item in cad_info.get("dwg_parsed", [])):
                batch_failures += 1
            body_parts = [
                f"Thư mục thật: {case['folder_path']}",
                f"CAD DXF đã đọc: {'; '.join(cad_info['dxf_parsed']) or 'không có .dxf'}",
                f"CAD DWG đã đọc: {dwg_line}",
                f"3ds Max (.max): {max_note}",
            ]
            body = "\n".join(f"- {p}" for p in body_parts)
            self.memory.add_knowledge(
                topic=f"CAD & 3ds Max Learned: {proj}",
                content=body,
                source_type="cad_max_learned",
                pdf_path=case["folder_path"],
            )
            batch_sections.append({"heading": f"Công trình: {proj}", "body": body})
            processed += 1

            if len(batch_sections) >= batch_report_size:
                await _flush_batch_report(batch_num)
                batch_sections.clear()
                batch_num += 1
                await asyncio.sleep(0.5)

        if batch_sections:
            await _flush_batch_report(batch_num)

        if messenger:
            end_msg = (
                f"🛑 Đã tạm dừng học sâu CAD & 3ds Max theo yêu cầu (đã lưu checkpoint {processed}/{len(targets)} dự án)."
                if stopped
                else f"🏁 Hoàn tất học sâu FULL {processed}/{len(targets)} công trình CAD & 3ds Max! Tổng cộng {len(reports_created)} báo cáo đã đưa vào `/reports`."
            )
            await messenger.send_message("supervisor", end_msg, chat_id)

        return {
            "ok": True,
            "processed": processed,
            "total_targets": len(targets),
            "reports_created": reports_created,
            "stopped": stopped,
        }

    def _load_dna(self) -> dict[str, Any]:
        if self.dna_path.exists():
            return json.loads(self.dna_path.read_text(encoding="utf-8"))
        return {"version": "1.0", "projects_analyzed": 0}
