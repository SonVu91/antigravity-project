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


def test_tier1_inplace_replace_preserves_spec_and_origin() -> None:
    sel_ctx = {
        "ok": True,
        "selection_kind": "moc_tier1_cabinet",
        "bounds": {"w": 3200.0, "d": 610.0, "h": 2700.0, "x": 1500.0, "y": 400.0, "z": 0.0},
        "moc_tier1": {
            "tier": 1,
            "cabinet_id": "TB01_OLD",
            "cabinet_type": "KITCHEN",
            "is_abf_protected": True,
            "spec": {
                "cabinet_type": "KITCHEN",
                "total_height": 2750.0,
                "hardware_brand": "Hafele",
                "placement": {"shape": "I_SHAPE", "segments": [{"length": 3400.0}]},
                "required_features": ["dishwasher"],
            },
        },
    }
    resp = client.post(
        "/v6/agent/chat",
        json={
            "prompt": "đổi chiều cao lên 2m85",
            "selection_context": sel_ctx,
            "execute_in_sketchup": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["route"] == "tier1_abf_protected"
    assert data["replace_in_place"] is True
    assert data["replace_origin"] == {"x": 1500.0, "y": 400.0, "z": 0.0}
    assert data["spec"]["cabinet_type"].lower() == "kitchen"
    assert data["spec"]["placement"]["segments"][0]["length"] == 3400.0


def test_save_skill_auto_parameterize_and_preview(tmp_path: Path) -> None:
    import base64
    from agents.ruby_skill_store import SaveSkillRequest, get_skill_preview_path, render_skill_ruby, save_skill

    tiny_png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16).decode("ascii")
    saved = save_skill(
        SaveSkillRequest(
            name_vi="Vách đầu giường thử nghiệm",
            category="curved_walls",
            ruby_code="geo.rounded_box(entities, width_mm: 2400.0, depth_mm: 120.0, height_mm: 2600.0, radius_mm: 150.0)",
            preview_base64=tiny_png_b64,
            auto_extract_params=True,
        ),
        skills_dir=tmp_path,
    )
    param_names = {p["name"] for p in saved["parameters"]}
    assert {"width_mm", "depth_mm", "height_mm", "radius_mm"}.issubset(param_names)
    assert get_skill_preview_path(saved["skill_id"], skills_dir=tmp_path) is not None

    rendered = render_skill_ruby(saved["skill_id"], overrides={"width_mm": 3000.0}, skills_dir=tmp_path)
    assert 'params["width_mm"]' in rendered["ruby_code"]
    assert rendered["resolved_params"]["width_mm"] == 3000.0


def test_agent_html_async_selection_and_skill_thumb() -> None:
    html = AGENT_HTML.read_text(encoding="utf-8")
    assert "requestSelectionContextAsync" in html
    assert "skill-thumb" in html
    assert "preview.png" in html
    assert "Thay thế tủ ABF tại chỗ" in html
    assert "open_studio_dialog(handoff)" in html
    assert "auto_extract_params: true" in html


def test_studio_index_run_solve_defines_is_kitchen_and_agent_handoff() -> None:
    studio_html = (BASE_DIR / "moc_sketchup_plugin" / "moc_studio" / "ui" / "index.html").read_text(encoding="utf-8")
    run_solve_start = studio_html.index("async function runSolve()")
    run_solve_end = studio_html.index("function getModuleSeverity(", run_solve_start)
    run_solve_body = studio_html[run_solve_start:run_solve_end]
    assert "const isKitchen" in run_solve_body, "runSolve() phai khai bao `const isKitchen` truoc khi dung!"
    assert "window.loadFromAgent" in studio_html
    assert "studio_ready" in studio_html


def test_gemini_error_sanitization_redacts_api_key() -> None:
    from agents.agentic_router import _sanitize_error_text as sanitize_router
    from agents.ai_renderer import _sanitize_error_text as sanitize_renderer

    sample = "Client error '404' for url 'https://generativelanguage.googleapis.com/v1beta/models/x?key=AQ.SecretKey999&alt=json'"
    for fn in (sanitize_router, sanitize_renderer):
        cleaned = fn(sample)
        assert "AQ.SecretKey999" not in cleaned
        assert "key=***" in cleaned
