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
