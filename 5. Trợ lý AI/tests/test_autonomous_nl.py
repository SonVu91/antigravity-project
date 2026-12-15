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
    assert orch.detect_addressed_persona("Em Mai cũng học đi để kiểm tra chéo lại với Mộc") == "critic"
    assert orch.detect_addressed_persona("Các em kiểm tra lại phương án này nhé") == "both"
    assert orch.detect_addressed_persona("Mộc ơi dựng giúp anh kệ TV") == "maker"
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


def test_unified_recall_and_chat_memory(tmp_path: Path):
    mem = MemoryStore(tmp_path / "test.db")
    orch = Orchestrator(memory=mem, registry=SkillRegistry(tmp_path / "skills"))

    mem.add_user_rule("Hậu tủ bếp", "Tủ bếp An Cường luôn trừ 18mm hậu tủ", scope="sketchup")
    mem.add_knowledge("Quy chuẩn tủ áo cánh mở", "Thông thủy váy dài = dài đồ + móc + khoảng nhấc móc", source_type="study_100")
    mem.add_note("Mã gỗ An Cường MS 388 EV cho phòng khách", material_codes=["MS 388 EV"])
    mem.add_chat_message("-5569205159", "user", "Dựng tủ áo 2400x600x2600")
    mem.add_chat_message("-5569205159", "assistant", "Em đã tạo sơ đồ tủ áo 2400x600x2600")

    ctx = orch.build_unified_context("tủ áo cánh mở An Cường", chat_id="-5569205159")
    assert "QUY TẮC CÁ NHÂN ĐÃ LƯU" in ctx
    assert "KIẾN THỨC ĐÃ TỰ HỌC (100/100)" in ctx
    assert "Thông thủy váy dài" in ctx
    assert "LỊCH SỬ HỘI THOẠI GẦN NHẤT" in ctx
    assert "2400x600x2600" in ctx
