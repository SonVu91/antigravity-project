"""Kiểm thử Task 08: Chuẩn kỹ thuật Tủ Áo thực chiến & xử lý lỗi AI /ai/plan HTTP 502."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

import agents.ai_planner as ai_planner
from agents.ai_planner import AIProviderError
from agents.cabinet_compiler import compile_cabinet
from agents.config_loader import load_standards
from agents.schemas import CabinetSpec
from main import app

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "golden_ir_wardrobe.json"
client = TestClient(app)


def _load_golden_spec_dict() -> Dict[str, Any]:
    return copy.deepcopy(json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["spec"])


def test_standards_contain_carpentry_rules() -> None:
    standards = load_standards()
    wardrobe = standards["wardrobe"]

    expected = {
        "lower_height_min": 2200.0,
        "lower_height_max": 2300.0,
        "upper_door_style": "BEVELED_45",
        "lower_door_style": "HANDLE",
        "drawer_finger_gap": 25.0,
        "drawer_face_height": 165.0,
        "inner_drawer_hinge_spacer": 60.0,
        "hinge_projection_clearance": 30.0,
    }
    for key, expected_val in expected.items():
        assert key in wardrobe, f"Thiếu khóa chuẩn '{key}' trong wardrobe"
        assert wardrobe[key] == expected_val


def test_hinged_inner_drawers_have_60mm_spacers_and_narrowed_width() -> None:
    spec_dict = _load_golden_spec_dict()
    spec = CabinetSpec.model_validate(spec_dict)
    compiled = compile_cabinet(spec)

    t = 17.0
    gap = 2.0
    spacer_w = 60.0
    by_id = {p.id: p for p in compiled.parts}
    mods_by_id = {m.id: m for m in spec.modules}

    for mod_id in ("M2", "M3"):
        mod = mods_by_id[mod_id]
        # M2, M3 dùng chung hồi phải của khoang bên trái -> lọt lòng w_in = width - t
        w_in = float(mod.width) - t

        sp_l = by_id[f"P_{mod_id}_DRW_SPACER_L"]
        sp_r = by_id[f"P_{mod_id}_DRW_SPACER_R"]
        for sp in (sp_l, sp_r):
            assert sp.role == "DRAWER_HINGE_SPACER"
            assert sp.material_group == "MDF_THUNG"
            assert sp.max_only is True
            assert sp.skp_export is False
            assert sp.size.w == pytest.approx(spacer_w)

        assert sp_r.origin.x - sp_l.origin.x == pytest.approx(w_in - spacer_w)

        drawers = sorted(
            [p for p in compiled.parts if p.module_id == mod_id and p.role == "INNER_DRAWER_BOX"],
            key=lambda p: p.origin.z,
        )
        assert len(drawers) == mod.inner_drawers
        expected_drw_w = w_in - 2.0 * spacer_w - 2.0 * gap
        for drw in drawers:
            assert drw.size.w == pytest.approx(expected_drw_w)
            assert drw.origin.x == pytest.approx(sp_l.origin.x + spacer_w + gap)

        # Khe móc tay 25.0mm giữa các ngăn kéo và tới đợt nắp đậy ngăn kéo
        for i in range(len(drawers) - 1):
            z_gap = drawers[i + 1].origin.z - (drawers[i].origin.z + drawers[i].size.h)
            assert z_gap == pytest.approx(25.0, abs=0.1)
        cap = by_id[f"P_{mod_id}_DRW_TOP_SHELF"]
        assert cap.origin.z - (drawers[-1].origin.z + drawers[-1].size.h) == pytest.approx(25.0, abs=0.1)


def test_sliding_inner_drawers_skip_60mm_spacers() -> None:
    spec_dict = _load_golden_spec_dict()
    spec_dict["overrides"] = dict(spec_dict.get("overrides") or {})
    spec_dict["overrides"]["door_type"] = "SLIDING"
    for m in spec_dict["modules"]:
        overrides = dict(m.get("module_overrides") or {})
        overrides["door_type"] = "SLIDING"
        m["module_overrides"] = overrides

    spec = CabinetSpec.model_validate(spec_dict)
    compiled = compile_cabinet(spec)

    spacers = [p for p in compiled.parts if p.role == "DRAWER_HINGE_SPACER"]
    assert spacers == []

    # Ngăn kéo trong cửa lùa không bị trừ 120mm nẹp chặn (M2 dùng chung hồi trái -> w_in = width - t)
    t = 17.0
    gap = 2.0
    m2_width = float(next(m.width for m in spec.modules if m.id == "M2"))
    m2_drw_1 = next(p for p in compiled.parts if p.id == "P_M2_DRW_1")
    assert m2_drw_1.size.w == pytest.approx((m2_width - t) - 2.0 * gap)


def test_upper_doors_beveled_45_have_no_handles_lower_doors_keep_handles() -> None:
    spec = CabinetSpec.model_validate(_load_golden_spec_dict())
    compiled = compile_cabinet(spec)

    upper_doors = [
        p for p in compiled.parts if p.max_only and "_UPP_DOOR_" in p.id
    ]
    assert len(upper_doors) > 0
    assert all(p.role == "DOOR_BEVELED_45" for p in upper_doors)

    upper_handles = [p for p in compiled.parts if "_UPPER_HANDLE_" in p.id]
    assert upper_handles == []

    lower_handles = [p for p in compiled.parts if "_LOWER_HANDLE_" in p.id]
    assert len(lower_handles) > 0
    assert all(p.role == "DOOR_HANDLE" for p in lower_handles)


def test_outer_drawers_via_module_overrides() -> None:
    spec_dict = _load_golden_spec_dict()
    # M1 không có inner_drawers, thêm 4 ngăn kéo ngoài qua module_overrides
    spec_dict["modules"][0]["module_overrides"] = {"outer_drawers": 4}

    spec = CabinetSpec.model_validate(spec_dict)
    compiled = compile_cabinet(spec)

    outer_drws = sorted(
        [p for p in compiled.parts if p.module_id == "M1" and p.role == "OUTER_DRAWER_BOX"],
        key=lambda p: p.origin.z,
    )
    assert len(outer_drws) == 4
    for i in range(len(outer_drws) - 1):
        z_gap = outer_drws[i + 1].origin.z - (outer_drws[i].origin.z + outer_drws[i].size.h)
        assert z_gap == pytest.approx(25.0, abs=0.1)

    # Cánh mở tầng dưới của M1 phải ngắn hơn cánh mở tầng dưới của M3 (không có ngăn kéo ngoài)
    m1_low_door = next(p for p in compiled.parts if p.id == "P_M1_LOW_DOOR_1")
    m3_low_door = next(p for p in compiled.parts if p.id == "P_M3_LOW_DOOR_1")
    expected_outer_zone = 4 * (165.0 + 25.0)
    assert m1_low_door.size.h == pytest.approx(m3_low_door.size.h - expected_outer_zone, abs=0.5)
    # Đáy cánh mở nằm trên đỉnh ngăn kéo ngoài cuối cùng đúng khe móc 25mm
    assert m1_low_door.origin.z - (outer_drws[-1].origin.z + outer_drws[-1].size.h) == pytest.approx(25.0, abs=0.1)


def test_ai_plan_returns_502_on_provider_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_llm(prompt_text: str, image_base64: Optional[str], image_mime_type: str) -> str:
        raise AIProviderError("Gemini API lỗi HTTP 400: Key không hợp lệ")

    monkeypatch.setattr(ai_planner, "_call_gemini_api", failing_llm)

    resp = client.post(
        "/ai/plan",
        json={
            "prompt": "Thiết kế tủ áo 3 khoang cánh mở có 4 ngăn kéo ngoài",
            "box": {
                "width": 2400.0,
                "depth": 600.0,
                "height": 2700.0,
                "base_z": 0.0,
            },
            "cabinet_type": "wardrobe",
            "room_name": "PN_MASTER",
            "factory_profile": "xuong_mac_dinh",
        },
    )
    assert resp.status_code == 502
    assert "Key không hợp lệ" in resp.json()["detail"]

    # Xác minh _call_gemini_api tự bắt httpx.HTTPStatusError -> AIProviderError
    monkeypatch.undo()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setattr(ai_planner, "load_dotenv", lambda: None)

    def fake_post(url: str, json: Any, timeout: float) -> httpx.Response:
        req = httpx.Request("POST", url)
        return httpx.Response(
            status_code=403,
            json={"error": {"message": "API key expired"}},
            request=req,
        )

    monkeypatch.setattr(ai_planner.httpx, "post", fake_post)
    with pytest.raises(AIProviderError, match=r"HTTP 403.*API key expired"):
        ai_planner._call_gemini_api("test prompt")
