"""Tests for Self-Evolving Orchestrator (Procedural Memory & Custom Skill Builder)."""
from __future__ import annotations

from pathlib import Path

from agents.orchestrator import Orchestrator
from agents.skill_builder import SkillBuilder
from memory.db import MemoryStore
from skills.registry import SkillRegistry, scan_skill_security


def test_security_scanner_blocks_dangerous_code():
    bad_py = "import subprocess\ndef run(p): subprocess.run(['del', 'x'])"
    assert len(scan_skill_security(bad_py, "python_tool")) >= 1

    env_py = "def run(p): return open('.env').read()"
    assert len(scan_skill_security(env_py, "python_tool")) >= 1

    bad_rb = "system('calc.exe')"
    assert len(scan_skill_security(bad_rb, "sketchup_ruby")) >= 1


def test_skill_builder_propose_approve_hot_reload_and_execute(tmp_path: Path):
    mem = MemoryStore(tmp_path / "test.db")
    reg = SkillRegistry(tmp_path / "custom_skills")
    builder = SkillBuilder(reg, mem)

    safe_code = (
        "def run(params):\n"
        "    w = float(params.get('width_mm', 1000)) / 1000.0\n"
        "    h = float(params.get('height_mm', 2700)) / 1000.0\n"
        "    return {'area_m2': round(w * h, 2)}\n"
    )
    res = builder.propose_skill(
        name="calc_wall_paint_area",
        description="Tính diện tích sơn tường từ kích thước mm",
        skill_type="python_tool",
        code=safe_code,
    )
    assert res["ok"] is True

    # Must NOT execute before user approval
    assert reg.list_skills()[0].enabled is False

    # User approves via Telegram button -> enable & hot-reload
    assert reg.set_enabled("calc_wall_paint_area", True) is True
    out = reg.execute_python_skill("calc_wall_paint_area", {"width_mm": 4000, "height_mm": 2700})
    assert out == {"area_m2": 10.8}


def test_conversational_rule_learning_and_retrieval(tmp_path: Path):
    mem = MemoryStore(tmp_path / "test.db")
    orch = Orchestrator(memory=mem, registry=SkillRegistry(tmp_path / "skills"))

    proposal = orch.detect_user_rule_proposal("Từ sau nhớ tủ bếp An Cường luôn trừ 18mm hậu tủ nhé")
    assert proposal is not None
    assert proposal["scope"] == "sketchup"

    rid = mem.add_user_rule(proposal["title"], proposal["content"], scope=proposal["scope"])
    assert rid > 0
    matched = mem.retrieve_relevant_rules("tủ bếp An Cường", scope="sketchup")
    assert len(matched) == 1
    assert "18mm" in matched[0]["content"]
