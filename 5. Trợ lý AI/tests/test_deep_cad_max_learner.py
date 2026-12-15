"""Tests for Full Chunked CAD & 3ds Max Deep Learning + Intent Routing."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from agents.llm_router import UnifiedLLMRouter
from agents.orchestrator import Orchestrator
from agents.portfolio_learner import PortfolioLearner
from memory.db import MemoryStore


def test_cad_max_natural_intent_detection(tmp_path: Path):
    mem = MemoryStore(tmp_path / "intent.db")
    router = UnifiedLLMRouter()
    router.free_pool = []
    router.supervisor_slot = None
    orch = Orchestrator(memory=mem, router=router)

    assert orch.detect_autonomous_intent("Cho mộc học tiếp và học sâu cả file cad và 3dsmax em nhé") == "deep_learn_cad_max"
    assert orch.detect_autonomous_intent("Đốc thúc các em học chuyên sâu cả file autocad và 3dsmax trong thư mục 2026") == "deep_learn_cad_max"
    assert orch.detect_autonomous_intent("chạy học tất cả file .max giúp anh") == "deep_learn_cad_max"


@pytest.mark.asyncio
async def test_run_deep_cad_max_full_batches_reports_and_stops_cleanly(tmp_path: Path, monkeypatch):
    mem = MemoryStore(tmp_path / "cad_max.db")
    learner = PortfolioLearner(mem, dna_path=tmp_path / "dna.json")

    # Redirect standards_docs to tmp_path so test doesn't pollute Google Drive
    docs_dir = tmp_path / "standards_docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("agents.portfolio_learner.get_standards_docs_dir", lambda: docs_dir)

    # Seed 4 real project folders with dummy .dwg and .max files
    for idx in range(1, 5):
        pdir = tmp_path / f"PRJ_{idx}"
        pdir.mkdir()
        dwg = pdir / f"mb_{idx}.dwg"
        dwg.write_bytes(b"AC1027 dummy dwg")
        mx = pdir / f"scene_{idx}.max"
        mx.write_bytes(b"dummy max")
        mem.upsert_portfolio_case(
            {
                "project_name": f"PRJ_{idx}",
                "folder_path": str(pdir),
                "cad_files": [str(dwg)],
                "skp_files": [],
                "max_files": [str(mx)],
                "render_images": [],
                "tier1_status": "done",
                "tier2_skp_status": "skipped",
                "tier2_max_status": "pending",
                "extracted_summary": {},
            }
        )

    # Mock 3dsmaxbatch execution so test runs in <1s deterministically
    def fake_max_batch(case, output_dir):
        case["tier2_max_status"] = "done"
        case.setdefault("extracted_summary", {})["max_batch"] = {
            "object_count": 42,
            "materials": ["CoronaMtl_Oak", "CoronaMtl_White"],
        }
        mem.upsert_portfolio_case(case)
        return {"ok": True, "output_json": str(output_dir / f"{case['project_name']}_max.json")}

    learner.run_tier2_max_batch_one = fake_max_batch  # type: ignore[method-assign]

    # Run full learning with batch_report_size=3 over 4 projects -> expects 2 reports (3 + 1)
    stop_evt = asyncio.Event()
    res = await learner.run_deep_cad_max_full(batch_report_size=3, stop_event=stop_evt)
    assert res["ok"] is True
    assert res["processed"] == 4
    assert res["stopped"] is False
    assert len(res["reports_created"]) == 2

    # Reports registered in DB as pending_review with both PDF and .md
    reports = mem.list_reports()
    assert len(reports) == 2
    for r in reports:
        assert r["status"] == "pending_review"
        assert Path(r["pdf_path"]).exists()
        assert Path(r["md_path"]).exists()

    # Running again finds 0 pending (all checkpointed done!)
    res2 = await learner.run_deep_cad_max_full(batch_report_size=3)
    assert res2["processed"] == 0
