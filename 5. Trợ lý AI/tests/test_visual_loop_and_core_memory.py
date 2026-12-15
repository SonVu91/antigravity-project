"""Tests for Hermes/Mem0-style CoreMarkdownMemory (USER.md & MEMORY.md) and 5-loop 2-view 3D Visual QA."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents.orchestrator import Orchestrator
from agents.vision_qa import run_visual_self_correction_loop
from config.schemas.models import BridgeResponse
from memory.core_markdown import CoreMarkdownMemory
from memory.db import MemoryStore


class _FakeBridge:
    def __init__(self) -> None:
        self.build_calls: list[dict[str, Any]] = []
        self.capture_views: list[str] = []
        self.undo_count: int = 0

    async def build_sketchup_layout(self, payload: dict[str, Any]) -> BridgeResponse:
        self.build_calls.append(payload)
        return BridgeResponse(ok=True, bridge="sketchup", action="build_layout", data={"created": ["ok"]})

    async def capture_viewport(
        self, bridge: str, output_path: str, camera_view: str = "current", width: int = 1280, height: int = 720
    ) -> BridgeResponse:
        self.capture_views.append(camera_view)
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\x89PNG\r\n\x1a\n")
        return BridgeResponse(ok=True, bridge=bridge, action="capture_viewport", data={"output_path": output_path})

    async def undo_sketchup(self) -> BridgeResponse:
        self.undo_count += 1
        return BridgeResponse(ok=True, bridge="sketchup", action="undo")


class _OfflineRouter:
    def has_valid_cloud_key(self) -> bool:
        return False

    async def is_ollama_online(self) -> bool:
        return False


def test_core_markdown_memory_soft_vs_hard_cnc_rules(tmp_path: Path) -> None:
    mem = MemoryStore(db_path=tmp_path / "sqlite" / "ops.db")
    cm = CoreMarkdownMemory(root_dir=tmp_path)
    assert cm.user_md_path.exists()
    assert cm.memory_md_path.exists()

    # Soft preference -> saved directly without pending approval
    r1 = cm.extract_from_chat_turn("Từ sau nhớ ưu tiên gửi báo cáo gọn gàng dễ đọc trên điện thoại", memory_store=mem)
    assert r1["captured"] is True
    assert r1["kind"] == "soft_preference"
    assert r1["approval_id"] is None
    assert "ưu tiên gửi báo cáo" in cm.read_user_md()

    # Hard CNC rule -> marked [CHỜ DUYỆT] + creates pending approval
    r2 = cm.extract_from_chat_turn("Từ nay luôn dùng ván 18mm cho toàn bộ tủ bếp", memory_store=mem)
    assert r2["captured"] is True
    assert r2["kind"] == "cnc_rule_pending"
    assert r2["approval_id"] is not None
    assert "[CHỜ DUYỆT]" in cm.read_user_md()

    # Approving locks it as [ĐÃ CHỐT]
    assert cm.approve_cnc_rule(r2["entry"]) is True
    assert "[ĐÃ CHỐT]" in cm.read_user_md()


@pytest.mark.asyncio
async def test_visual_self_correction_loop_dual_view_and_auto_fix(tmp_path: Path) -> None:
    bridge = _FakeBridge()
    router = _OfflineRouter()

    # Intentionally broken layout: item 1 floats at z=120mm, item 2 collides with item 1 at x=100mm
    broken_layout = {
        "operation_name": "Test Kitchen QA Loop",
        "items": [
            {
                "name": "tu_bep_duoi_1",
                "dimensions_mm": {"width": 800, "depth": 600, "height": 820},
                "position_mm": {"x": 0, "y": 0, "z": 120},
            },
            {
                "name": "tu_bep_duoi_2",
                "dimensions_mm": {"width": 800, "depth": 600, "height": 820},
                "position_mm": {"x": 100, "y": 0, "z": 0},
            },
        ],
    }

    res = await run_visual_self_correction_loop(
        bridges=bridge,
        router=router,  # type: ignore[arg-type]
        layout_payload=broken_layout,
        output_dir=tmp_path / "qa_imgs",
        max_iterations=5,
    )

    assert res["ok"] is True
    assert res["passed"] is True
    assert res["iterations_used"] == 2
    assert bridge.undo_count == 1
    # Both views captured on every iteration (2 iterations * 2 views = 4 captures)
    assert bridge.capture_views == ["perspective", "front_elevation", "perspective", "front_elevation"]
    # Final patched items are grounded & separated
    items = res["final_payload"]["items"]
    assert items[0]["position_mm"]["z"] == 0.0
    assert items[1]["position_mm"]["x"] >= 820.0


@pytest.mark.asyncio
async def test_visual_loop_works_on_real_flat_payload_schema(tmp_path: Path) -> None:
    """Regression: real coder_3d payload uses flat x_mm/z_mm/width_mm keys (not nested position_mm)."""
    bridge = _FakeBridge()
    flat_layout = {
        "operation_name": "Flat schema",
        "items": [
            {"name": "kitchen_a", "category": "kitchen_cabinet", "width_mm": 800, "depth_mm": 600, "height_mm": 820,
             "x_mm": 0, "y_mm": 0, "z_mm": 150},
            {"name": "kitchen_b", "category": "kitchen_cabinet", "width_mm": 800, "depth_mm": 600, "height_mm": 820,
             "x_mm": 300, "y_mm": 0, "z_mm": 0},
            {"name": "upper_c", "category": "kitchen_cabinet", "width_mm": 800, "depth_mm": 350, "height_mm": 700,
             "x_mm": 2000, "y_mm": 0, "z_mm": 1400},
        ],
    }
    res = await run_visual_self_correction_loop(
        bridges=bridge, router=_OfflineRouter(), layout_payload=flat_layout,  # type: ignore[arg-type]
        output_dir=tmp_path / "qa", max_iterations=5,
    )
    assert res["passed"] is True
    items = res["final_payload"]["items"]
    assert items[0]["z_mm"] == 0.0            # grounded
    assert items[1]["x_mm"] >= 820.0          # separated
    assert items[2]["z_mm"] == 1400           # wall-mounted upper cabinet untouched
    assert "position_mm" not in items[0]      # no conflicting second schema invented


@pytest.mark.asyncio
async def test_orchestrator_records_visual_qa_lesson_to_memory_md(tmp_path: Path) -> None:
    mem = MemoryStore(db_path=tmp_path / "sqlite" / "ops.db")
    bridge = _FakeBridge()
    orch = Orchestrator(memory=mem, router=_OfflineRouter(), bridges=bridge)  # type: ignore[arg-type]

    layout = {
        "operation_name": "Wardrobe 4-bay",
        "items": [
            {
                "name": "tu_ao_trai",
                "dimensions_mm": {"width": 1000, "depth": 600, "height": 2650},
                "position_mm": {"x": 0, "y": 0, "z": 80},
            }
        ],
    }
    res = await orch.build_layout_with_visual_qa(layout, max_iterations=5)
    assert res["passed"] is True
    assert res["iterations_used"] == 2
    assert "Wardrobe 4-bay" in orch.core_md.read_memory_md()


@pytest.mark.asyncio
async def test_all_three_bots_receive_core_md_and_normalized_vietnamese(tmp_path: Path) -> None:
    """Verify MỘC, MAI, and LAN all inject USER.md/MEMORY.md, expand interior slang, and capture CNC rules."""
    captured_calls: list[tuple[str, str, str]] = []

    class _SpyRouter:
        def has_valid_cloud_key(self) -> bool:
            return True

        async def is_ollama_online(self) -> bool:
            return False

        async def chat_text(self, agent_name: str, system_prompt: str, user_prompt: str, **kwargs) -> str:
            captured_calls.append((agent_name, system_prompt, user_prompt))
            return "Dạ em đã tiếp nhận ạ."

        async def chat_structured(self, **kwargs):
            raise RuntimeError("offline")

    mem = MemoryStore(db_path=tmp_path / "sqlite" / "ops.db")
    orch = Orchestrator(memory=mem, router=_SpyRouter(), bridges=_FakeBridge())  # type: ignore[arg-type]

    # 1. LAN (Supervisor) general chat + CNC rule capture
    r_lan = await orch.handle_supervisor_query("Từ nay luôn dùng ván 18mm cho tb chữ L", chat_id="u1")
    assert r_lan.get("rule_proposal") is not None
    assert "USER.md" in captured_calls[-1][1]
    assert "tủ bếp" in captured_calls[-1][2].lower()

    # 2. MAI (Critic) group message
    await orch.handle_critic_message("Mai ơi kiểm tra giùm anh bộ ta 4 buồng kt", chat_id="g1")
    assert "USER.md" in captured_calls[-1][1]
    assert "tủ áo" in captured_calls[-1][2].lower()
    assert "kịch trần" in captured_calls[-1][2].lower()

    # 3. MỘC (Main) message
    await orch.handle_message("Xem giùm anh kích thước tb tiêu chuẩn", chat_id="g1")
    assert "tủ bếp" in captured_calls[-1][2].lower()


@pytest.mark.asyncio
async def test_execute_approved_blueprint_runs_2view_visual_qa_loop(tmp_path: Path) -> None:
    mem = MemoryStore(db_path=tmp_path / "sqlite" / "ops.db")
    bridge = _FakeBridge()
    orch = Orchestrator(memory=mem, router=_OfflineRouter(), bridges=bridge)  # type: ignore[arg-type]
    aid = "bp_test_01"
    mem.save_approval(
        aid,
        "cad_blueprint",
        {
            "layout": {
                "project_id": "TEST_PRJ",
                "walls": [],
                "items": [
                    {
                        "item_id": "k1",
                        "category": "kitchen_cabinet",
                        "build_type": "parametric_ruby",
                        "dimensions_mm": {"width": 1200, "depth": 600, "height": 820},
                        "position_mm": {"x": 0, "y": 0, "z": 100},
                    }
                ],
            }
        },
    )
    res = await orch.execute_approved_blueprint(aid, use_visual_qa=True, max_iterations=5)
    assert res["ok"] is True
    assert res["passed"] is True
    assert res["iterations_used"] == 2
    assert res["perspective_image"] and Path(res["perspective_image"]).exists()
    assert res["elevation_image"] and Path(res["elevation_image"]).exists()
    assert bridge.capture_views == ["perspective", "front_elevation", "perspective", "front_elevation"]
