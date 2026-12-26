"""Bộ kiểm thử E2E cho MỘC v6 — Giai đoạn 3 (Bếp chữ L, Kệ TV, Tủ Lavabo & Tab 2 MỘC Render)."""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agents import ai_renderer
from agents.auto_solver import solve_layout
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from agents.universal_engine import check_aabb_overlaps, compile_universal
from main import app

BASE_DIR = Path(__file__).resolve().parent.parent

# Ảnh PNG 1x1 hợp lệ tối giản để test không cần tạo ảnh lớn hay gọi mạng
TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
TINY_PNG_B64 = base64.b64encode(TINY_PNG_BYTES).decode("ascii")


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


# ---------------------------------------------------------------------------
# 1. Tủ Bếp chữ L (L1=3000mm, L2=2200mm, SINK + COOKTOP + DISHWASHER + FRIDGE)
# ---------------------------------------------------------------------------

def test_kitchen_l_shape_engine_and_api_e2e(client: TestClient, tmp_path: Path) -> None:
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3000.0,
        segment2_width=2200.0,
        height=2700.0,
        brand="Eurogold",
        required_features=["SINK", "COOKTOP", "DISHWASHER", "FRIDGE", "CORNER_LAZY_SUSAN"],
        base_dir=BASE_DIR,
    )
    assert set(plans.keys()) == {"PA1_BALANCED", "PA2_WIDE_BAYS"}

    for variant, spec in plans.items():
        assert spec.placement.shape == "L_SHAPE"
        assert len(spec.placement.segments) == 2
        compiled = compile_universal(spec, base_dir=BASE_DIR)
        overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
        assert overlaps == [], f"{variant} bị giao cắt AABB: {overlaps[:3]}"

        # Có nẹp góc chữ L và 2 nhánh mặt đá khít cạnh không chồng lấn
        roles = {p.role for p in compiled.parts}
        assert "CORNER_FILLER" in roles
        countertops = [p for p in compiled.parts if p.role == "COUNTERTOP"]
        assert len(countertops) == 2

        payload = build_abf_export_payload(compiled, spec)
        assert payload["board_count"] > 0
        assert validate_abf_payload(payload) == []

    # Kiểm thử E2E qua FastAPI: /v6/solve -> /v6/build_payload -> /v6/export_bom
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "kitchen",
            "shape": "L_SHAPE",
            "total_width": 3000,
            "segment2_width": 2200,
            "height": 2700,
            "brand": "Eurogold",
            "required_features": ["SINK", "COOKTOP", "DISHWASHER", "FRIDGE", "CORNER_LAZY_SUSAN"],
        },
    )
    assert solve_res.status_code == 200
    spec_json = solve_res.json()["plans"]["PA1_BALANCED"]["spec"]

    build_res = client.post("/v6/build_payload", json={"spec": spec_json})
    assert build_res.status_code == 200
    bdata = build_res.json()
    assert bdata["board_count"] > 0
    assert bdata["aabb_overlaps"] == []
    assert bdata["abf_errors"] == []

    bom_res = client.post(
        "/v6/export_bom",
        json={"spec": spec_json, "output_dir": str(tmp_path / "bom_l")},
    )
    assert bom_res.status_code == 200
    assert Path(bom_res.json()["csv_path"]).is_file()


# ---------------------------------------------------------------------------
# 2. Kệ TV / Vách TV (W=3200mm, TV-65, 6 khoang đối xứng cân tim TV)
# ---------------------------------------------------------------------------

def test_tv_unit_6_bays_symmetric_and_api_e2e(client: TestClient, tmp_path: Path) -> None:
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "tv_unit",
            "total_width": 3200,
            "depth": 380,
            "height": 2700,
            "tv_code": "TV-65",
            "include_soundbar": True,
        },
    )
    assert solve_res.status_code == 200
    pa1 = solve_res.json()["plans"]["PA1_BALANCED"]
    spec_json = pa1["spec"]

    base_mods = [m for m in spec_json["modules"] if m["tier"] == "BASE"]
    assert len(base_mods) == 6
    # Đối xứng hoàn toàn qua trục W/2
    assert abs(sum(m["width"] for m in base_mods) - 3200.0) <= 0.1
    assert abs(base_mods[0]["width"] - base_mods[-1]["width"]) <= 0.1

    tv_elev = next(e for e in pa1["elevations"] if e["role"] == "TV")
    assert abs(tv_elev["center_x"] - 1600.0) <= 0.1
    assert tv_elev["hardware_code"] == "TV-65"

    build_res = client.post("/v6/build_payload", json={"spec": spec_json})
    assert build_res.status_code == 200
    bdata = build_res.json()
    assert bdata["board_count"] > 0
    assert bdata["aabb_overlaps"] == []
    assert bdata["abf_errors"] == []

    tv_parts = [p for p in bdata["parts"] if p["role"] in ("TV", "SOUNDBAR")]
    assert len(tv_parts) == 2
    for tp in tv_parts:
        assert tp["is_board"] is False
        assert tp["layer_tag"] == "9. Phu kien"

    bom_res = client.post(
        "/v6/export_bom",
        json={"spec": spec_json, "output_dir": str(tmp_path / "bom_tv")},
    )
    assert bom_res.status_code == 200
    assert Path(bom_res.json()["csv_path"]).is_file()


# ---------------------------------------------------------------------------
# 3. Tủ Lavabo (W=1200mm, TOTO-LT548 + LED-MIRROR-800, 100% thùng WPB)
# ---------------------------------------------------------------------------

def test_vanity_wpb_basin_mirror_aligned_and_api_e2e(client: TestClient, tmp_path: Path) -> None:
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "vanity",
            "total_width": 1200,
            "depth": 500,
            "height": 2700,
            "basin_code": "TOTO-LT548",
            "include_mirror": True,
        },
    )
    assert solve_res.status_code == 200
    pa1 = solve_res.json()["plans"]["PA1_BALANCED"]
    spec_json = pa1["spec"]

    # Chậu rửa cân tim tuyệt đối với gương LED
    basin_elev = next(e for e in pa1["elevations"] if e["role"] == "VANITY_BASIN")
    mirror_elev = next(e for e in pa1["elevations"] if e["role"] == "LED_MIRROR")
    assert abs(basin_elev["center_x"] - mirror_elev["center_x"]) <= 0.1

    basin_mod = next(m for m in spec_json["modules"] if m["role"] == "VANITY_BASIN")
    assert basin_mod["door_count"] == 2

    build_res = client.post("/v6/build_payload", json={"spec": spec_json})
    assert build_res.status_code == 200
    bdata = build_res.json()
    assert bdata["board_count"] > 0
    assert bdata["aabb_overlaps"] == []
    assert bdata["abf_errors"] == []

    # 100% ván thùng tủ Lavabo phải là Nhua WPB 17mm
    carcass_roles = {"SIDE_LEFT", "SIDE_RIGHT", "BOTTOM_PANEL", "TOP_PANEL", "TOP_RAIL_FRONT", "TOP_RAIL_BACK", "DIVIDER"}
    carcass_parts = [p for p in bdata["parts"] if p["role"] in carcass_roles]
    assert len(carcass_parts) > 0
    assert all(p["material_name"] == "Nhua WPB 17mm" for p in carcass_parts)

    mirror_parts = [p for p in bdata["parts"] if p["role"] == "LED_MIRROR"]
    assert len(mirror_parts) == 1
    assert mirror_parts[0]["is_board"] is False
    assert mirror_parts[0]["layer_tag"] == "9. Phu kien"

    bom_res = client.post(
        "/v6/export_bom",
        json={"spec": spec_json, "output_dir": str(tmp_path / "bom_vanity")},
    )
    assert bom_res.status_code == 200
    assert Path(bom_res.json()["csv_path"]).is_file()


# ---------------------------------------------------------------------------
# 4. AI Render API: /v6/render/presets & /v6/render (3 tình huống)
# ---------------------------------------------------------------------------

def test_render_presets_endpoint(client: TestClient) -> None:
    res = client.get("/v6/render/presets")
    assert res.status_code == 200
    data = res.json()
    style_ids = {s["id"] for s in data["style_presets"]}
    light_ids = {l["id"] for l in data["lighting_presets"]}
    assert {"modern_warm", "japandi_minimal", "luxury_marble", "neo_classic_light"} <= style_ids
    assert {"daylight_natural", "warm_led_evening", "studio_soft"} <= light_ids


def test_render_flow_handoff_creates_png_and_prompt(client: TestClient, tmp_path: Path) -> None:
    res = client.post(
        "/v6/render",
        json={
            "viewport_base64": TINY_PNG_B64,
            "style_id": "japandi_minimal",
            "lighting_id": "warm_led_evening",
            "mode": "flow_handoff",
            "cabinet_summary": "Tủ bếp chữ L 3000x2200",
            "user_notes": "Mặt đá trắng vân mây",
            "output_dir": str(tmp_path / "renders_flow"),
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["mode"] == "flow_handoff"
    assert Path(data["viewport_path"]).is_file()
    assert "STRICT GEOMETRY LOCK" in data["prompt_used"]
    assert "Japandi" in data["prompt_used"]


def test_render_gemini_api_mocked_success(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-123")
    with patch.object(ai_renderer, "_call_gemini_image_api", return_value=TINY_PNG_BYTES) as mock_call:
        res = client.post(
            "/v6/render",
            json={
                "viewport_base64": TINY_PNG_B64,
                "reference_base64": TINY_PNG_B64,
                "style_id": "modern_warm",
                "lighting_id": "daylight_natural",
                "mode": "gemini_api",
                "output_dir": str(tmp_path / "renders_gemini"),
            },
        )
    assert res.status_code == 200
    mock_call.assert_called_once()
    data = res.json()
    assert data["ok"] is True
    assert data["mode"] == "gemini_api"
    assert Path(data["render_path"]).is_file()
    assert data["image_base64"] == TINY_PNG_B64


def test_render_gemini_api_missing_key_graceful(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with patch.object(ai_renderer, "_resolve_gemini_api_key", return_value=""):
        res = client.post(
            "/v6/render",
            json={
                "viewport_base64": TINY_PNG_B64,
                "style_id": "luxury_marble",
                "lighting_id": "studio_soft",
                "mode": "gemini_api",
                "output_dir": str(tmp_path / "renders_missing"),
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is False
    assert data["error_code"] == "MISSING_API_KEY"
    assert len(data["prompt_used"]) > 40


# ---------------------------------------------------------------------------
# 5. Kiểm tra tĩnh Plugin SketchUp 2023 (main.rb & ui/index.html)
# ---------------------------------------------------------------------------

def test_sketchup_plugin_phase3_static_checks() -> None:
    main_rb = (BASE_DIR / "moc_sketchup_plugin" / "moc_studio" / "main.rb").read_text(encoding="utf-8")
    for token in ("require \"base64\"", "require \"tmpdir\"", "capture_viewport", "write_image", "save_render_image", "onViewportCaptured", "onRenderSaved"):
        assert token in main_rb, f"main.rb thiếu token bắt buộc: {token}"

    ui_html = (BASE_DIR / "moc_sketchup_plugin" / "moc_studio" / "ui" / "index.html").read_text(encoding="utf-8")
    for token in (
        "Tủ Bếp chữ I",
        "Tủ Bếp chữ L",
        "Tủ Áo",
        "Kệ TV / Vách TV",
        "Tủ Lavabo",
        "Sync Viewport",
        "compareSlider",
        'type="range"',
        "Google Flow (AI Pro)",
        "Gemini API",
        "save_render_image",
        "capture_viewport",
    ):
        assert token in ui_html, f"ui/index.html thiếu thành phần bắt buộc: {token}"
    # Đảm bảo 100% offline, không nhúng CDN ngoài
    assert "cdn.jsdelivr" not in ui_html and "unpkg.com" not in ui_html and "fonts.googleapis.com" not in ui_html
