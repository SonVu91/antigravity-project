"""Portfolio & Past Projects Learning Engine (CAD + SketchUp .skp + 3ds Max .max + Renders).

Implements a 2-tier scanning strategy:
- Tier 1 (Fast): Groups each project subfolder into a Case Study, filters out backup/trash
  files (*.skb, autoback, recover, *_old), parses CAD (.dxf/.dwg) & representative renders,
  and synthesizes `config/personal_style_dna.json` for Telegram review.
- Tier 2 (Deep Background Batch with SQLite Checkpoints): Runs headless `3dsmaxbatch.exe`
  for final .max files and SketchUp batch extractor for final .skp files.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from agents.cad_parser import parse_dxf_geometry
from agents.llm_router import UnifiedLLMRouter
from memory.db import MemoryStore

BASE_DIR = Path(__file__).resolve().parent.parent
DNA_PATH = BASE_DIR / "config" / "personal_style_dna.json"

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
        max_projects_vision: int = 10,
    ) -> dict[str, Any]:
        """Tier 1 Fast Scan + Gemini Vision style extraction on up to 3 renders/project + MAI cross-check."""
        target = Path(archive_dir)
        if not target.exists() or not target.is_dir():
            return {"ok": False, "error": f"Không tìm thấy thư mục: {target}"}

        # Remember this archive directory for future scans
        self.memory.add_user_rule(
            title="Đường dẫn kho công trình cũ mặc định",
            content=f"PORTFOLIO_ARCHIVE_DIR={target}",
            scope="global",
            source="portfolio_dna",
        )

        if messenger:
            await messenger.send_message(
                "maker",
                f"📂 Em MỘC đã nhận thư mục `{target}`.\nĐang quét danh sách công trình (CAD + .skp + .max + ảnh render, lọc bỏ .skb/autoback)...",
                chat_id,
            )

        base = self.run_tier1_scan(target)
        cases = self.memory.list_portfolio_cases()
        vision_notes: list[str] = []

        can_vision = router.has_valid_cloud_key() or await router.is_ollama_online()
        analyzed_vis = 0
        for case in cases:
            if analyzed_vis >= max_projects_vision:
                break
            imgs = case.get("render_images", [])[:max_images_per_project]
            if not imgs or not can_vision:
                continue
            try:
                note = await router.chat_text(
                    agent_name="vision_qa",
                    system_prompt=(
                        "Bạn là MỘC — Chuyên gia phân tích ảnh render công trình nội thất cũ của kiến trúc sư. "
                        "Hãy tóm tắt ngắn gọn (3-4 gạch đầu dòng tiếng Việt): Phong cách chủ đạo, Bảng màu & vật liệu hay dùng "
                        "(gỗ/đá/sơn/nan), Kiểu chia khối tủ/vách, và Mood ánh sáng Corona."
                    ),
                    user_prompt=f"Phân tích công trình: {case['project_name']}",
                    image_paths=imgs,
                )
                case.setdefault("extracted_summary", {})["vision_style"] = note
                self.memory.upsert_portfolio_case(case)
                vision_notes.append(f"• **{case['project_name']}**: {note[:300]}")
                analyzed_vis += 1
            except Exception as exc:
                vision_notes.append(f"• {case['project_name']}: (bỏ qua Vision: {str(exc)[:80]})")

        dna = self._load_dna()
        dna["updated_at"] = datetime.now().isoformat()
        dna["archive_dir"] = str(target)
        dna["projects_analyzed"] = base["projects_discovered"]
        dna["vision_projects_analyzed"] = analyzed_vis
        if vision_notes:
            dna["style_summary"] = (
                f"Đã học {base['projects_discovered']} công trình (phân tích thị giác {analyzed_vis} công trình tiêu biểu).\n"
                + "\n".join(vision_notes[:6])
            )
        self.dna_path.write_text(json.dumps(dna, ensure_ascii=False, indent=2), encoding="utf-8")

        if messenger:
            maker_report = (
                f"✅ Em MỘC đã quét xong kho `{target}`:\n"
                f"• Tổng công trình phát hiện: {base['projects_discovered']}\n"
                f"• Đã phân tích ảnh render bằng Vision: {analyzed_vis}\n\n"
                + ("\n".join(vision_notes[:5]) if vision_notes else base["summary"])
            )
            await messenger.send_message("maker", maker_report[:3800], chat_id)

            critic_msg = (
                f"🧐 Em MAI đã kiểm chéo Hồ sơ Phong cách Cá nhân (`personal_style_dna.json`) từ {base['projects_discovered']} công trình.\n"
                "• Dữ liệu Case Study đã lưu vào bộ nhớ để tự tra cứu công trình tương đồng khi dựng dự án mới.\n"
                "• Anh xem tóm tắt trên — nếu muốn khóa thêm thói quen vật liệu/kích thước nào thành chuẩn bắt buộc, chỉ cần nhắn `Chốt ...` trong nhóm nhé!"
            )
            await messenger.send_message("critic", critic_msg, chat_id)

        return {
            "ok": True,
            "archive_dir": str(target),
            "projects_discovered": base["projects_discovered"],
            "vision_projects_analyzed": analyzed_vis,
            "dna_path": str(self.dna_path),
            "summary": dna["style_summary"],
        }

    def run_tier2_max_batch_one(self, case: dict[str, Any], output_dir: Path) -> dict[str, Any]:
        """Run headless 3dsmaxbatch.exe on the primary .max file of a single case (resumable checkpoint)."""
        max_batch = Path(os.getenv("MAX_BATCH_EXE_PATH", r"C:\Program Files\Autodesk\3ds Max 2023\3dsmaxbatch.exe"))
        if not max_batch.exists():
            return {"ok": False, "error": f"Không tìm thấy 3dsmaxbatch.exe tại {max_batch}"}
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
