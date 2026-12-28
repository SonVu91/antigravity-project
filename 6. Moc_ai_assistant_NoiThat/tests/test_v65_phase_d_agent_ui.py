"""Bộ kiểm thử MỘC v6.5 — GĐ D: Cửa sổ nổi MỘC Agent (390×660) & Đồng bộ Callback Ruby <-> JS."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from main import app

BASE_DIR = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = BASE_DIR / "moc_sketchup_plugin"
STUDIO_DIR = PLUGIN_ROOT / "moc_studio"
AGENT_HTML = STUDIO_DIR / "ui" / "agent.html"
MAIN_RB = STUDIO_DIR / "main.rb"
EXT_RB = PLUGIN_ROOT / "moc_studio.rb"

client = TestClient(app)


def test_agent_floating_ui_structure_and_features() -> None:
    assert AGENT_HTML.exists(), "Thieu file ui/agent.html"
    html = AGENT_HTML.read_text(encoding="utf-8")

    # Đủ các thành phần UX cốt lõi đã chốt ở GĐ D
    for marker in (
        "MỘC Agent v6.5",
        'id="btnSkills"',
        'id="btnOpenStudio"',
        'id="bridgeDot"',
        'id="selChip"',
        'id="btnRefreshSel"',
        'id="skillsDrawer"',
        'id="chatFeed"',
        'id="tglBrain"',
        'id="tglRev"',
        'id="tglSkill"',
        'id="btnAttach"',
        'id="dropZone"',
        'id="saveModal"',
        'id="btnConfirmSave"',
        "⭐ Lưu thành Hàm Xưởng",
        "🏗 Dựng chuẩn ABF vào SketchUp",
    ):
        assert marker in html, f"Thieu thanh phan UI `{marker}` trong agent.html"

    # Đấu nối đúng các endpoint FastAPI của MỘC v6.5
    for api_path in (
        "/v6/bridge/status",
        "/v6/skills",
        "/v6/agent/chat",
    ):
        assert api_path in html, f"Thieu goi API `{api_path}` trong agent.html"


def test_ruby_and_js_agent_callback_parity() -> None:
    html = AGENT_HTML.read_text(encoding="utf-8")
    main_rb = MAIN_RB.read_text(encoding="utf-8")
    ext_rb = EXT_RB.read_text(encoding="utf-8")

    assert 'ext.version     = "6.5.0"' in ext_rb
    assert "def show_agent_dialog" in main_rb
    assert "width: 390" in main_rb
    assert "height: 660" in main_rb
    assert 'UI::Command.new("MOC Agent")' in main_rb
    assert "toolbar.add_item(cmd_agent)" in main_rb

    # Mọi callback JS -> Ruby mà agent.html gọi đều phải được đăng ký trong show_agent_dialog
    js_calls = sorted(set(re.findall(r"window\.sketchup\.([a-zA-Z0-9_]+)", html)))
    assert len(js_calls) >= 7
    for cb_name in js_calls:
        assert f'add_action_callback("{cb_name}")' in main_rb, f"Thieu Ruby callback `{cb_name}` trong main.rb"

    # Mọi hàm Ruby -> JS mà show_agent_dialog gọi đều tồn tại trong agent.html
    for js_hook in (
        "onSketchUpSelectionContext",
        "onMocBridgeStatus",
        "onSandboxExecResult",
        "onSketchUpBuildResult",
        "onSketchUpUndoResult",
    ):
        assert f"window.{js_hook}" in html, f"Thieu JS handler `window.{js_hook}` trong agent.html"


def test_all_endpoints_used_by_agent_ui_are_live() -> None:
    assert client.get("/v6/bridge/status").status_code == 200
    assert client.get("/v6/skills").status_code == 200
    assert client.get("/v6/moc_geo/catalog").status_code == 200
    r_route = client.post("/v6/agent/route", json={"prompt": "vách bo cong giật cấp rộng 3m6"})
    assert r_route.status_code == 200
    assert r_route.json()["route"] == "skill_library"
