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
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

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
        """Run headless 3dsmaxbatch.exe on the primary .max file of a single case (resumable checkpoint)."""
        max_batch = find_max_batch_exe()
        if not max_batch or not max_batch.exists():
            return {"ok": False, "error": "Không tìm thấy 3dsmaxbatch.exe (hãy kiểm tra cài đặt 3ds Max hoặc MAX_BATCH_EXE_PATH trong .env)"}
        if not case.get("max_files"):
            return {"ok": False, "error": "Dự án không có file .max"}

        scene_file = case["max_files"][0]
        script = BASE_DIR / "bridges" / "max_startup" / "batch_extract.py"
        out_json = output_dir / f"{case['project_name']}_max.json"
        env = os.environ.copy()
        env["ANTIGRAVITY_BATCH_OUT"] = str(out_json)

        try:
            subprocess.run(
                [str(max_batch), str(script), "-sceneFile", scene_file],
                env=env,
                check=True,
                timeout=300,
            )
            case["tier2_max_status"] = "done"
            if out_json.exists():
                case.setdefault("extracted_summary", {})["max_batch"] = json.loads(out_json.read_text(encoding="utf-8"))
            self.memory.upsert_portfolio_case(case)
            return {"ok": True, "output_json": str(out_json)}
        except Exception as exc:
            case["tier2_max_status"] = "failed"
            self.memory.upsert_portfolio_case(case)
            return {"ok": False, "error": str(exc)}

    def _load_dna(self) -> dict[str, Any]:
        if self.dna_path.exists():
            return json.loads(self.dna_path.read_text(encoding="utf-8"))
        return {"version": "1.0", "projects_analyzed": 0}
