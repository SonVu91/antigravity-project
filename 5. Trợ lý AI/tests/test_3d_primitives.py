"""Tests for 3D Bridges, Standard Critic, Coder 3D, Geometric QA, and State Diff."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.bridge_client import BridgeClient
from agents.coder_3d import build_sketchup_layout_payload, wrap_safe_ruby
from agents.standard_critic import StandardCritic
from agents.vision_qa import compute_state_diff, run_geometric_qa
from config.schemas.models import BriefItem, DimensionsMM, Point3DMM, ProjectBrief, SpatialLayout


@pytest.mark.asyncio
async def test_bridge_client_handles_offline_gracefully():
    client = BridgeClient(sketchup_url="http://127.0.0.1:59981", max_url="http://127.0.0.1:59982", timeout=0.5)
    res = await client.ping("sketchup")
    assert res.ok is False
    assert "SketchUp 2023" in (res.error or "")


def test_standard_critic_flags_ergonomic_violations():
    critic = StandardCritic()
    brief = ProjectBrief(
        project_id="PRJ_TEST",
        items=[
            BriefItem(
                item_id="DESK_01",
                category="study_desk",
                dimensions_mm=DimensionsMM(width=1400, depth=600, height=620),  # Too low (< 720mm)
            ),
            BriefItem(
                item_id="WARD_01",
                category="wardrobe",
                custom_requirements="Tủ 1 cánh mở đơn",
                dimensions_mm=DimensionsMM(width=700, depth=600, height=2600),  # Width < 800 & swing door > 600
            ),
        ],
    )
    audit = critic.audit_brief(brief)
    assert audit.passed is False
    assert audit.requires_approval is True
    assert len(audit.issues) >= 2
    assert audit.suggested_brief is not None
    assert audit.suggested_brief.items[0].dimensions_mm.height == 750.0


def test_coder_3d_safe_ruby_and_layout_payload():
    layout = SpatialLayout(
        project_id="PRJ_01",
        items=[
            BriefItem(
                item_id="SOFA_01",
                category="sofa",
                build_type="smart_proxy",
                dimensions_mm=DimensionsMM(width=2400, depth=900, height=800),
                position_mm=Point3DMM(x=500, y=500, z=0),
                style_tags=["modern", "curved"],
            )
        ],
    )
    payload = build_sketchup_layout_payload(layout)
    assert payload["items"][0]["build_type"] == "smart_proxy"
    assert payload["items"][0]["tag"] == "04_Proxy_LooseFurniture"

    wrapped = wrap_safe_ruby("puts 'hello'", "Test Op")
    assert "model.start_operation('Test Op', true)" in wrapped
    assert "rescue StandardError" in wrapped
    assert "model.abort_operation" in wrapped


def test_geometric_qa_detects_collision_and_floating():
    nodes = [
        {"name": "Cabinet_A", "bbox": {"min_pt": {"x": 0, "y": 0, "z": 0}, "max_pt": {"x": 1000, "y": 600, "z": 820}}},
        {"name": "Cabinet_B", "bbox": {"min_pt": {"x": 900, "y": 0, "z": 50}, "max_pt": {"x": 1900, "y": 600, "z": 870}}},
    ]
    qa = run_geometric_qa(nodes)
    assert qa.passed is False
    assert len(qa.collisions) == 1
    assert len(qa.floating_items) == 1


def test_state_diff_extracts_moves_resizes_and_materials(tmp_path: Path):
    before = {
        "nodes": [
            {
                "name": "Kitchen_Base",
                "material": "MAT_Wood_A",
                "bbox": {"min_pt": {"x": 0, "y": 0, "z": 0}, "max_pt": {"x": 2400, "y": 600, "z": 820}},
            }
        ]
    }
    after = {
        "nodes": [
            {
                "name": "Kitchen_Base",
                "material": "MAT_Wood_AnCuong_MS388",
                "bbox": {"min_pt": {"x": 200, "y": 0, "z": 0}, "max_pt": {"x": 2800, "y": 600, "z": 860}},
            }
        ]
    }
    b_path = tmp_path / "before.json"
    a_path = tmp_path / "after.json"
    b_path.write_text(json.dumps(before), encoding="utf-8")
    a_path.write_text(json.dumps(after), encoding="utf-8")

    diff = compute_state_diff(b_path, a_path, "PRJ_DIFF")
    assert len(diff.moved_items) == 1
    assert len(diff.resized_items) == 1
    assert len(diff.material_changes) == 1
    assert len(diff.learned_rules) == 3
