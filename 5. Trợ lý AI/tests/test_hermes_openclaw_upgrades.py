"""Tests for the 3 Hermes & OpenClaw upgrades:
1. Mid-task Interruption & Steering in DebateEngine
2. Zero-Cost Procedural Playbooks distillation & recall
3. Execution Policy Lane Routing (fast_ops vs heavy_cnc vs sandbox_skill)
"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from agents.debate_engine import DebateEngine, DualBotMessenger
from agents.llm_router import UnifiedLLMRouter
from agents.orchestrator import Orchestrator
from agents.playbook_distiller import infer_furniture_category
from agents.standard_critic import StandardCritic
from config.execution_policy import classify_execution_lane
from memory.db import MemoryStore


def _make_offline_engine(tmp_path: Path) -> tuple[DebateEngine, MemoryStore]:
    mem = MemoryStore(tmp_path / "test_upgrades.db")
    router = UnifiedLLMRouter()
    router.free_pool = []
    router.cloud_api_key = ""
    router.groq_api_key = ""

    std_copy = tmp_path / "furniture_standards.json"
    shutil.copy(Path(__file__).resolve().parent.parent / "config" / "furniture_standards.json", std_copy)
    critic = StandardCritic(standards_path=std_copy)

    messenger = DualBotMessenger()
    messenger.maker_token = ""
    messenger.critic_token = ""
    engine = DebateEngine(memory=mem, router=router, critic_standards=critic, messenger=messenger)
    return engine, mem


@pytest.mark.asyncio
async def test_mid_task_interrupt_cancels_and_checkpoints(tmp_path: Path):
    engine, mem = _make_offline_engine(tmp_path)
    sid = mem.enqueue_study_topic("Quy chuẩn tủ bếp chữ L chống ẩm")

    orig_maker = engine._maker_produce
    started_evt = asyncio.Event()

    async def slow_maker(*args, **kwargs):
        started_evt.set()
        await asyncio.sleep(5.0)
        return await orig_maker(*args, **kwargs)

    engine._maker_produce = slow_maker  # type: ignore[method-assign]

    started = engine.start_queue_background(chat_id="test_chat")
    assert started is True

    await asyncio.wait_for(started_evt.wait(), timeout=2.0)
    assert engine.is_running() is True

    res = engine.interrupt_now(reason="Test ngắt lệnh")
    assert res["ok"] is True
    assert res["was_running"] is True
    assert res["study_id"] == sid

    # Wait briefly for cancelled worker task to finish cleanup
    if engine._worker_task:
        try:
            await asyncio.wait_for(engine._worker_task, timeout=2.0)
        except asyncio.CancelledError:
            pass

    assert engine.is_running() is False
    items = mem.list_study_queue()
    assert items[0]["status"] == "paused"


@pytest.mark.asyncio
async def test_mid_task_steer_injects_into_maker_prompt(tmp_path: Path):
    engine, mem = _make_offline_engine(tmp_path)
    sid = mem.enqueue_study_topic("Quy chuẩn tủ áo cánh mở")

    steer_res = engine.steer_active_debate("Đổi sang ván 18mm và dùng ray âm Hafele")
    assert steer_res["ok"] is True
    assert steer_res["queued_count"] == 1

    out = await engine.run_study_debate(study_id=sid, topic="Quy chuẩn tủ áo cánh mở")
    assert out["status"] == "completed"
    assert out["score"] == 100
    # Verify steer instruction was applied in round 1 transcript
    maker_msgs = [m["text"] for m in engine.messenger.transcript_log if m["role"] == "maker"]
    assert any("Đổi sang ván 18mm và dùng ray âm Hafele" in txt for txt in maker_msgs)


@pytest.mark.asyncio
async def test_procedural_playbook_distilled_and_reused(tmp_path: Path):
    engine, mem = _make_offline_engine(tmp_path)
    assert infer_furniture_category("Thiết kế tủ áo cánh mở 2400mm") == "wardrobe"
    assert infer_furniture_category("Bổ kỹ thuật tủ bếp chữ L") == "kitchen_cabinet"

    # Run 1: reaches 100/100 -> automatically distills Procedural Playbook (0 LLM tokens)
    sid1 = mem.enqueue_study_topic("Quy trình vẽ tủ áo cánh mở SketchUp")
    res1 = await engine.run_study_debate(study_id=sid1, topic="Quy trình vẽ tủ áo cánh mở SketchUp")
    assert res1["status"] == "completed"
    pb_id = res1.get("playbook_id")
    assert pb_id and pb_id > 0

    pbs = mem.list_playbooks(active_only=True)
    assert len(pbs) == 1
    assert pbs[0]["category"] == "wardrobe"
    assert pbs[0]["default_params"].get("board_thickness_mm") == 17
    assert pbs[0]["usage_count"] == 0

    # Run 2: similar wardrobe topic -> automatically recalls Playbook and increments usage_count
    sid2 = mem.enqueue_study_topic("Thiết kế tủ áo cánh mở 4 buồng")
    res2 = await engine.run_study_debate(study_id=sid2, topic="Thiết kế tủ áo cánh mở 4 buồng")
    assert res2["status"] == "completed"
    assert pb_id in res2.get("reused_playbooks", [])

    pbs_after = mem.list_playbooks(active_only=True)
    recalled = [p for p in pbs_after if p["id"] == pb_id][0]
    assert recalled["usage_count"] >= 1


def test_execution_policy_lane_classification():
    # Personal / quick ops -> fast_ops
    d_fast = classify_execution_lane("nhắc anh 5h chiều gọi thợ điện", intent="general", mode_override="auto")
    assert d_fast.lane == "fast_ops"
    assert d_fast.agent_name == "fast_guardrail"
    assert d_fast.context_mode == "compact"

    # Technical CNC / interior -> heavy_cnc
    d_cnc = classify_execution_lane("tính cộng dồn tủ bếp 4000mm ván 17mm Hafele", intent="general", mode_override="auto")
    assert d_cnc.lane == "heavy_cnc"
    assert d_cnc.agent_name == "orchestrator"
    assert d_cnc.context_mode == "full"
    assert d_cnc.use_playbooks is True

    # Skill creation -> sandbox_skill
    d_skill = classify_execution_lane("tạo skill tính diện tích gỗ", intent="create_skill", mode_override="auto")
    assert d_skill.lane == "sandbox_skill"
    assert d_skill.agent_name == "skill_builder"

    # Manual overrides
    assert classify_execution_lane("chào em", intent="general", mode_override="cnc").lane == "heavy_cnc"
    assert classify_execution_lane("tính cộng dồn tủ bếp 4000mm", intent="general", mode_override="fast").lane == "fast_ops"


@pytest.mark.asyncio
async def test_orchestrator_fast_ops_vs_heavy_cnc_and_natural_interrupt(tmp_path: Path):
    mem = MemoryStore(tmp_path / "orch_lanes.db")
    router = UnifiedLLMRouter()
    router.free_pool = []
    router.cloud_api_key = ""
    router.groq_api_key = ""

    orch = Orchestrator(memory=mem, router=router)

    # Seed memory with a task and a playbook
    mem.add_task("Gọi xưởng giao mẫu An Cường")
    mem.upsert_playbook(
        slug="kitchen_4000",
        title="Chuẩn tủ bếp CNC 4000mm",
        category="kitchen_cabinet",
        trigger_keywords=["tủ bếp", "cnc", "4000mm"],
        checklist=["Ván 17mm, hậu 9mm lồng rãnh"],
        default_params={"board_thickness_mm": 17, "door_gap_mm": 3.0},
    )

    # Fast ops message uses compact context
    r_fast = await orch.handle_message("nhắc anh chiều nay gọi khách", chat_id="c1")
    assert r_fast["lane"] == "fast_ops"
    assert r_fast["agent_used"] == "fast_guardrail"
    assert r_fast["context_chars"] <= 900

    # Heavy CNC message uses full context + playbooks
    r_cnc = await orch.handle_message("tư vấn chia khoang tủ bếp 4000mm dùng phụ kiện Hafele", chat_id="c1")
    assert r_cnc["lane"] == "heavy_cnc"
    assert r_cnc["agent_used"] == "orchestrator"

    # Natural interrupt / steer intent detection when debate is active
    orch.debate._active_study_id = 99  # Simulate active debate
    assert orch.detect_autonomous_intent("dừng lại đi em") == "interrupt_debate"
    assert orch.detect_autonomous_intent("đổi sang: dùng ván 18mm An Cường") == "steer_debate"
    assert orch.extract_steer_instruction("đổi sang: dùng ván 18mm An Cường") == "dùng ván 18mm An Cường"
    # Normal message during active debate should NOT interrupt it
    assert orch.detect_autonomous_intent("nhắc anh 5h gọi thợ") == "general"
    orch.debate._active_study_id = None
