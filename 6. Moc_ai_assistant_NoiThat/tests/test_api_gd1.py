"""Kiểm thử API Backend GĐ 1: /preset/compile, /audit/compile, /ai/plan."""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import List, Optional

from fastapi.testclient import TestClient

import agents.ai_planner as ai_planner
from main import app

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "golden_ir_wardrobe.json"
client = TestClient(app)


def _load_golden_spec() -> dict:
    return copy.deepcopy(json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["spec"])


def _base_ai_request() -> dict:
    return {
        "prompt": "Thiết kế tủ áo 3 khoang cánh mở màu gỗ cho phòng ngủ master",
        "box": {
            "width": 2400.0,
            "depth": 600.0,
            "height": 2700.0,
            "base_z": 0.0,
        },
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
    }


def test_preset_compile_hinged_ok() -> None:
    resp = client.post(
        "/preset/compile",
        json={
            "cabinet_type": "wardrobe",
            "width": 2400.0,
            "depth": 600.0,
            "height": 2700.0,
            "door_type": "HINGED",
            "left_wall_filler": 30.0,
            "right_wall_filler": 30.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    spec = data["spec"]
    compiled = data["compiled"]
    assert spec["schema_version"] == "5.5.1"
    assert compiled["audit_report"]["status"] == "OK"
    total_w = (
        sum(m["width"] for m in spec["modules"])
        + spec["overrides"]["left_wall_filler"]
        + spec["overrides"]["right_wall_filler"]
    )
    assert abs(total_w - 2400.0) <= 0.5


def test_preset_compile_sliding_ok() -> None:
    resp = client.post(
        "/preset/compile",
        json={
            "cabinet_type": "wardrobe",
            "width": 2000.0,
            "depth": 650.0,
            "height": 2400.0,
            "door_type": "SLIDING",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["compiled"]["audit_report"]["status"] == "OK"


def test_audit_compile_golden_under_50ms() -> None:
    spec = _load_golden_spec()
    # Warm-up
    warm_resp = client.post("/audit/compile", json=spec)
    assert warm_resp.status_code == 200

    t0 = time.perf_counter()
    resp = client.post("/audit/compile", json=spec)
    elapsed = time.perf_counter() - t0

    assert resp.status_code == 200
    assert resp.json()["audit_report"]["status"] == "OK"
    assert elapsed < 0.05, f"/audit/compile mất {elapsed * 1000:.2f}ms (>= 50ms)"


def test_audit_compile_block_door_over_650() -> None:
    spec = _load_golden_spec()
    spec["modules"][0]["width"] = 680.0
    spec["modules"][0]["door_count"] = 1

    resp = client.post("/audit/compile", json=spec)
    assert resp.status_code == 200
    report = resp.json()["audit_report"]
    assert report["status"] == "BLOCK"
    assert any(item["code"] == "DOOR_WIDTH_OVER_650:M1" for item in report["items"])


def test_ai_plan_success_first_attempt(monkeypatch) -> None:
    valid_spec = _load_golden_spec()

    def fake_llm(prompt_text: str, image_base64: Optional[str], image_mime_type: str) -> str:
        return json.dumps(valid_spec, ensure_ascii=False)

    monkeypatch.setattr(ai_planner, "_call_gemini_api", fake_llm)

    resp = client.post("/ai/plan", json=_base_ai_request())
    assert resp.status_code == 200
    data = resp.json()
    assert data["retries_used"] == 0
    assert data["compiled"]["audit_report"]["status"] == "OK"


def test_ai_plan_self_repair_on_retry(monkeypatch) -> None:
    valid_spec = _load_golden_spec()
    bad_spec = _load_golden_spec()
    bad_spec["modules"][0]["width"] = 700.0
    bad_spec["modules"][0]["door_count"] = 1

    prompts_seen: List[str] = []

    def fake_llm(prompt_text: str, image_base64: Optional[str], image_mime_type: str) -> str:
        prompts_seen.append(prompt_text)
        if len(prompts_seen) == 1:
            return f"```json\n{json.dumps(bad_spec, ensure_ascii=False)}\n```"
        return json.dumps(valid_spec, ensure_ascii=False)

    monkeypatch.setattr(ai_planner, "_call_gemini_api", fake_llm)

    resp = client.post("/ai/plan", json=_base_ai_request())
    assert resp.status_code == 200
    data = resp.json()
    assert data["retries_used"] == 1
    assert data["compiled"]["audit_report"]["status"] == "OK"
    assert len(prompts_seen) == 2
    assert "DOOR_WIDTH_OVER_650:M1" in prompts_seen[1]


def test_ai_plan_exhausts_retries_returns_422(monkeypatch) -> None:
    calls = {"count": 0}

    def fake_llm(prompt_text: str, image_base64: Optional[str], image_mime_type: str) -> str:
        calls["count"] += 1
        return "{not-valid-json"

    monkeypatch.setattr(ai_planner, "_call_gemini_api", fake_llm)

    resp = client.post("/ai/plan", json=_base_ai_request())
    assert resp.status_code == 422
    assert calls["count"] == 3


def test_ai_plan_missing_api_key_returns_503(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ai_planner, "load_dotenv", lambda: None)

    resp = client.post("/ai/plan", json=_base_ai_request())
    assert resp.status_code == 503
