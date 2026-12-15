"""Tests for SketchUp (.skp) Auto-Learner & Safe Zalo Received Files Watcher."""
from __future__ import annotations

from pathlib import Path

import pytest

from agents.bridge_client import BridgeClient
from agents.debate_engine import DualBotMessenger
from agents.llm_router import UnifiedLLMRouter
from agents.skp_learner import ZaloFolderWatcher, learn_from_skp
from memory.db import MemoryStore


@pytest.mark.asyncio
async def test_skp_auto_learner_fallback_and_knowledge_indexing(tmp_path: Path):
    skp = tmp_path / "tu_bep_chu_L.skp"
    skp.write_bytes(b"SKP_HEADER MAT_Wood_AnCuong_MS388 Cabinet_Door_450mm Wall_Layer")

    mem = MemoryStore(tmp_path / "test.db")
    router = UnifiedLLMRouter()
    router.free_pool = []
    bridges = BridgeClient(sketchup_url="http://127.0.0.1:59981", timeout=0.3)
    messenger = DualBotMessenger()
    messenger.maker_token = ""
    messenger.critic_token = ""

    res = await learn_from_skp(skp, bridges, router, mem, messenger=messenger, source_label="Zalo")
    assert res["ok"] is True
    assert res["mode"] == "fallback_header"
    assert len(mem.search_knowledge("tu_bep_chu_L")) == 1
    assert len(messenger.transcript_log) == 3  # MỘC start + MỘC summary + MAI cross-check


def test_zalo_folder_watcher_detects_only_newly_arrived_skp(tmp_path: Path):
    zalo_dir = tmp_path / "Zalo Received Files"
    zalo_dir.mkdir()
    (zalo_dir / "old_file.skp").write_bytes(b"old")

    mem = MemoryStore(tmp_path / "test.db")
    watcher = ZaloFolderWatcher(
        bridges=BridgeClient(),
        router=UnifiedLLMRouter(),
        memory=mem,
        messenger=DualBotMessenger(),
        watch_dir=zalo_dir,
    )
    # First scan establishes baseline -> returns empty
    assert watcher.scan_new_skp_files() == []

    # New .skp arrives (and a .skb backup which must be ignored)
    new_skp = zalo_dir / "khach_gui_tu_ao.skp"
    new_skp.write_bytes(b"new_skp")
    (zalo_dir / "khach_gui_tu_ao.skb").write_bytes(b"backup")

    detected = watcher.scan_new_skp_files()
    assert len(detected) == 1
    assert detected[0].name == "khach_gui_tu_ao.skp"


@pytest.mark.asyncio
async def test_zalo_all_files_auto_archiver_and_dedup(tmp_path: Path):
    zalo_in = tmp_path / "Zalo_Received"
    zalo_archive = tmp_path / "Zalo_Archive"
    zalo_in.mkdir()
    (zalo_in / "tu_bep.skp").write_bytes(b"SKP_CONTENT_1")
    (zalo_in / "mat_bang.dwg").write_bytes(b"DWG_CONTENT_1")
    (zalo_in / "mau_go.jpg").write_bytes(b"JPG_CONTENT_1")
    (zalo_in / "bao_gia.xlsx").write_bytes(b"XLSX_CONTENT_1")
    # Internal/temp cache files must be ignored
    (zalo_in / "ignored.rescache").write_bytes(b"cache")
    (zalo_in / "ignored.jxl").write_bytes(b"jxl")
    (zalo_in / "ignored.tmp").write_bytes(b"tmp")

    mem = MemoryStore(tmp_path / "test.db")
    messenger = DualBotMessenger()
    messenger.maker_token = ""
    messenger.critic_token = ""

    watcher = ZaloFolderWatcher(
        bridges=BridgeClient(),
        router=UnifiedLLMRouter(),
        memory=mem,
        messenger=messenger,
        watch_dir=zalo_in,
        archive_dir=zalo_archive,
    )
    archived = watcher.archive_new_files()
    assert len(archived) == 4
    cats = {a["category"] for a in archived}
    assert cats == {"skp", "cad", "images", "office"}
    for a in archived:
        assert Path(a["archived_path"]).exists()

    # Second run must not duplicate already-archived files
    assert watcher.archive_new_files() == []

    # Same content under a different filename must also be deduplicated by SHA-256
    (zalo_in / "tu_bep_copy.skp").write_bytes(b"SKP_CONTENT_1")
    assert watcher.archive_new_files() == []

    # Priority design files (skp, cad) get immediate alerts; images+office get 1 digest
    await watcher.notify_archived_batch(archived)
    assert len(messenger.transcript_log) == 3  # 2 immediate + 1 compact digest

    # .skp file was also registered in skp_catalog
    skp_stats = mem.get_skp_catalog_stats()
    assert skp_stats["total"] == 1
    assert skp_stats["by_group"].get("zalo") == 1


def test_index_skp_directory_and_orchestrator_grounding(tmp_path: Path):
    from agents.orchestrator import Orchestrator
    from agents.skp_learner import index_skp_directory

    p1 = tmp_path / "13. CHI TRANG (KIEN)"
    p1.mkdir()
    (p1 / "tang 1.skp").write_bytes(b"skp_data_1")
    (p1 / "tang 1.skb").write_bytes(b"backup_ignored")

    mem = MemoryStore(tmp_path / "test.db")
    res = index_skp_directory(tmp_path, mem, source_group="portfolio")
    assert res["ok"] is True
    assert res["indexed"] == 1

    orch = Orchestrator(memory=mem)
    ctx = orch.build_unified_context("công trình Kiên có file sketchup nào?")
    assert "tang 1.skp" in ctx
    assert "13. CHI TRANG (KIEN)" in ctx
