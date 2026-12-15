"""Tests for Natural-Language Autonomous Intent Routing, 3D NL Blueprint & NL Skill Synthesis."""
from __future__ import annotations

from pathlib import Path

import pytest

from agents.llm_router import UnifiedLLMRouter
from agents.orchestrator import Orchestrator
from memory.db import MemoryStore
from skills.registry import SkillRegistry


def test_detect_autonomous_intents():
    orch = Orchestrator()
    assert orch.detect_autonomous_intent("Học kho công trình cũ ở D:\\CongTrinhDaLam đi các em") == "learn_portfolio"
    assert orch.extract_windows_path("Quét C:\\Windows\\System32") is None
    assert orch.detect_autonomous_intent("Lên học tiếp các kênh vẽ tủ bếp SketchUp đi các em") == "study_debate"
    assert orch.detect_autonomous_intent("Dựng tủ bếp chữ I dài 2400 sâu 600 cao 820") == "build_3d"
    assert orch.detect_autonomous_intent("Tạo chức năng tính diện tích sơn tường giúp anh") == "create_skill"
    assert orch.detect_autonomous_intent("Chốt ván 17, hở cánh 2mm, phào 60mm") == "boss_lock"
    assert orch.detect_autonomous_intent("Chào Mộc hôm nay có việc gì không?") == "general"


@pytest.mark.asyncio
async def test_nl_3d_blueprint_and_skill_synthesis_offline(tmp_path: Path):
    mem = MemoryStore(tmp_path / "test.db")
    reg = SkillRegistry(tmp_path / "custom_skills")
    router = UnifiedLLMRouter()
    router.free_pool = []  # Offline deterministic fallback
    orch = Orchestrator(memory=mem, router=router, registry=reg)

    bp = await orch.prepare_nl_3d_blueprint("Dựng tủ bếp dài 2400 sâu 600 cao 820")
    assert bp["ok"] is True
    assert Path(bp["blueprint_image_path"]).exists()
    assert bp["layout"]["items"][0]["category"] == "kitchen_cabinet"

    sk = await orch.synthesize_skill_from_nl("Thêm chức năng tính diện tích vách gỗ")
    assert sk["ok"] is True
    assert len(reg.list_skills()) == 1
    assert reg.list_skills()[0].enabled is False
