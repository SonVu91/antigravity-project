"""Bộ kiểm thử MỘC v6.5 — GĐ C: Kho Skill (library/ruby_skills/), Smart Router bảo vệ ABF, Dual-Brain & REV.02."""

from __future__ import annotations

import base64
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

from agents.agentic_router import classify_route, handle_agent_chat
from agents.bridge_hub import bridge_hub
from agents.ruby_skill_store import (
    SaveSkillRequest,
    SkillParameter,
    delete_skill,
    get_skill,
    list_skills,
    render_skill_ruby,
    save_skill,
)
from main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_bridge() -> None:
    bridge_hub.reset()
    yield
    bridge_hub.reset()


def test_builtin_skills_seeded_and_renderable() -> None:
    res = client.get("/v6/skills")
    assert res.status_code == 200
    body = res.json()
    ids = {it["skill_id"] for it in body["items"]}
    expected = {
        "vach_bo_cong_3_lop_lam_led",
        "tran_giat_cap_bo_goc_led",
        "tuong_vach_cua_vom",
        "cau_thang_chu_l_kinh",
    }
    assert expected.issubset(ids)

    # Render thử từng built-in skill với tham số tùy chỉnh -> 100% hợp lệ Sandbox
    render_res = client.post(
        "/v6/skills/vach_bo_cong_3_lop_lam_led/render",
        json={"params": {"width_mm": 4200, "height_mm": 2800, "radius_mm": 200}, "execute_in_sketchup": False},
    )
    assert render_res.status_code == 200
    rendered = render_res.json()["rendered"]
    assert rendered["resolved_params"]["width_mm"] == 4200.0
    assert rendered["resolved_params"]["radius_mm"] == 200.0
    assert "geo.curved_wall_layers" in rendered["ruby_code"]
    assert "4200.0" in rendered["ruby_code"]

    # Không được xóa nhầm builtin skill khi force=false
    del_res = client.delete("/v6/skills/vach_bo_cong_3_lop_lam_led")
    assert del_res.status_code == 403


def test_skill_store_crud_preview_and_sandbox_block(tmp_path: Path) -> None:
    fake_png = base64.b64encode(b"\x89PNG\r\n\x1a\nTHUMB").decode("ascii")
    saved = save_skill(
        SaveSkillRequest(
            name_vi="Bàn đảo bo cong đá vân mây",
            category="decor",
            description="Bàn đảo bếp bo 4 góc đứng",
            keywords=["ban dao bo cong", "dao bep bo cong"],
            parameters=[
                SkillParameter(name="width_mm", type="float", default=2200.0, unit="mm"),
                SkillParameter(name="depth_mm", type="float", default=900.0, unit="mm"),
            ],
            ruby_code='geo.rounded_box(entities, w_mm: params["width_mm"], d_mm: params["depth_mm"], h_mm: 850, radius_mm: 120)',
            preview_base64=fake_png,
        ),
        skills_dir=tmp_path,
    )
    sid = saved["skill_id"]
    assert sid == "ban_dao_bo_cong_da_van_may"
    assert saved["has_preview"] is True

    detail = get_skill(sid, include_preview=True, skills_dir=tmp_path)
    assert detail is not None
    assert detail["preview_base64"] == fake_png

    rendered = render_skill_ruby(sid, overrides={"width_mm": "2600"}, skills_dir=tmp_path)
    assert rendered["resolved_params"]["width_mm"] == 2600.0
    assert rendered["resolved_params"]["depth_mm"] == 900.0

    # Chặn lưu mã Ruby nguy hiểm
    with pytest.raises(ValueError, match="SANDBOX_VIOLATION"):
        save_skill(
            SaveSkillRequest(
                name_vi="Skill doc hai",
                ruby_code='system("calc.exe")',
            ),
            skills_dir=tmp_path,
        )

    assert delete_skill(sid, skills_dir=tmp_path) is True
    assert list_skills(skills_dir=tmp_path) == []


def test_smart_router_three_branches_and_abf_protection() -> None:
    # 1A. Đang chọn tủ MỘC Tầng 1 trong SketchUp -> Bắt buộc bảo vệ ABF
    tier1_sel = {
        "selection_kind": "moc_tier1_cabinet",
        "moc_tier1": {
            "tier": 1,
            "cabinet_id": "MOC_KITCHEN_01",
            "cabinet_type": "kitchen",
            "is_abf_protected": True,
        },
    }
    r1 = client.post(
        "/v6/agent/route",
        json={"prompt": "đổi chiều dài sang 3m6 và mặt đá cao 860", "selection_context": tier1_sel},
    ).json()
    assert r1["route"] == "tier1_abf_protected"
    assert r1["tier1_protected"] is True

    # 1B. Dựng mới tủ áo chuẩn xưởng -> Tầng 1 ABF
    r1b = client.post(
        "/v6/agent/route",
        json={"prompt": "dựng tủ áo rộng 2m4 cao 2m7 hãng Eurogold"},
    ).json()
    assert r1b["route"] == "tier1_abf_protected"

    # 2. Vách bo cong giật cấp kèm Face Selection -> Khớp kho Skill + tự trích kích thước
    face_sel = {
        "selection_kind": "face",
        "faces": [{"width_mm": 3800.0, "height_mm": 2700.0, "plane_orientation": "vertical_wall"}],
    }
    r2 = client.post(
        "/v6/agent/route",
        json={"prompt": "làm vách bo cong giật cấp rộng 4m2 bán kính 200", "selection_context": face_sel},
    ).json()
    assert r2["route"] == "skill_library"
    assert r2["matched_skill"]["skill_id"] == "vach_bo_cong_3_lop_lam_led"
    assert r2["extracted_params"]["width_mm"] == 4200.0  # Prompt ưu tiên hơn Selection
    assert r2["extracted_params"]["height_mm"] == 2700.0  # Kế thừa từ Face đang chọn
    assert r2["extracted_params"]["radius_mm"] == 200.0

    # 2B. Cầu thang chữ U rẽ phải -> Khớp kho Skill + trích stair_type & turn
    r2b = classify_route("dựng cầu thang chữ U thông tầng 3m6 rẽ phải")
    assert r2b["route"] == "skill_library"
    assert r2b["matched_skill"]["skill_id"] == "cau_thang_chu_l_kinh"
    assert r2b["extracted_params"]["stair_type"] == "u_shape"
    assert r2b["extracted_params"]["total_height_mm"] == 3600.0
    assert r2b["extracted_params"]["turn"] == "right"

    # 3. Yêu cầu trang trí độc bản chưa có trong kho Skill -> Tầng 2 Agentic
    r3 = client.post(
        "/v6/agent/route",
        json={"prompt": "dựng hệ vòm gỗ tân cổ điển kèm cột tròn có phào đầu cột"},
    ).json()
    assert r3["route"] == "tier2_agentic_ruby"


def test_agent_chat_tier1_abf_end_to_end() -> None:
    res = client.post(
        "/v6/agent/chat",
        json={"prompt": "dựng tủ bếp chữ I dài 3m4 cao 2m7 có máy rửa bát hãng Eurogold", "execute_in_sketchup": False},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["route"] == "tier1_abf_protected"
    assert data["tier1_protected"] is True
    assert data["aabb_overlaps"] == []
    assert data["abf_errors"] == []
    assert data["build_payload"]["board_count"] > 0
    assert "moc_v6_spec" in data["build_payload"]


def test_agent_chat_dual_brain_antigravity_handoff() -> None:
    res = client.post(
        "/v6/agent/chat",
        json={
            "prompt": "dựng bàn đảo bo cong có khung nẹp inox mạ vàng độc bản",
            "brain_mode": "antigravity_bridge",
            "execute_in_sketchup": False,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["route"] == "tier2_agentic_ruby"
    assert data["brain_mode"] == "antigravity_bridge"
    assert "MocGeo.curved_wall_layers" in data["handoff_brief"]["sdk_reference"]
    assert "su_bridge.py" in data["handoff_brief"]["recommended_cli"]


def test_agent_chat_self_heal_and_visual_rev02_loop() -> None:
    # Bật phiên SketchUp giả lập qua Live Bridge
    client.post("/v6/bridge/heartbeat", json={"session_id": "su_phase_c"})
    vp_rev1 = base64.b64encode(b"\x89PNG\r\n\x1a\nREV1").decode("ascii")
    vp_rev2 = base64.b64encode(b"\x89PNG\r\n\x1a\nREV2").decode("ascii")

    actions_seen: List[str] = []
    stop_flag = threading.Event()

    def _mock_sketchup_loop() -> None:
        exec_count = 0
        while not stop_flag.is_set():
            hb = client.post("/v6/bridge/heartbeat", json={"session_id": "su_phase_c"}).json()
            for cmd in hb["commands"]:
                act = cmd["action"]
                actions_seen.append(act)
                if act == "get_selection_context":
                    client.post(
                        f"/v6/bridge/commands/{cmd['command_id']}/result",
                        json={"ok": True, "result": {"selection_kind": "empty", "faces": [], "paths": [], "groups": []}},
                    )
                elif act == "undo_last":
                    client.post(
                        f"/v6/bridge/commands/{cmd['command_id']}/result",
                        json={"ok": True, "result": {"undone": True}},
                    )
                elif act == "exec_ruby":
                    exec_count += 1
                    if exec_count == 1:
                        # Lần chạy 1 giả lập lỗi Ruby runtime để kiểm tra Self-Heal
                        client.post(
                            f"/v6/bridge/commands/{cmd['command_id']}/result",
                            json={
                                "ok": False,
                                "error": "NoMethodError: undefined method `bad_fn'",
                                "traceback": ["(moc_sandbox):1:in `execute'"],
                            },
                        )
                    elif exec_count == 2:
                        # Lần chạy 2 (REV.01_FIX1) thành công, trả ảnh viewport REV1
                        client.post(
                            f"/v6/bridge/commands/{cmd['command_id']}/result",
                            json={
                                "ok": True,
                                "result": {"entities_delta": 1},
                                "viewport_base64": vp_rev1,
                            },
                        )
                    else:
                        # Lần chạy 3 (REV.02 sau khi tự soi ảnh & undo) thành công, trả ảnh REV2
                        client.post(
                            f"/v6/bridge/commands/{cmd['command_id']}/result",
                            json={
                                "ok": True,
                                "result": {"entities_delta": 2},
                                "viewport_base64": vp_rev2,
                            },
                        )
            time.sleep(0.05)

    worker = threading.Thread(target=_mock_sketchup_loop, daemon=True)
    worker.start()

    gen_calls: List[Optional[str]] = []

    def _fake_gemini_gen(
        prompt: str,
        sel: Optional[Dict[str, Any]],
        ref_img: Optional[str],
        err_fb: Optional[str],
    ) -> Dict[str, Any]:
        gen_calls.append(err_fb)
        if err_fb is None:
            return {
                "explanation_vi": "Thử dựng REV.01",
                "operation_name": "MOC Rev1",
                "ruby_code": "bad_fn()",
            }
        return {
            "explanation_vi": "Đã vá lỗi và dựng bàn đảo bo cong REV.01",
            "operation_name": "MOC Rev1 Fixed",
            "ruby_code": "geo.rounded_box(entities, w_mm: 2200, d_mm: 900, h_mm: 850, radius_mm: 120)",
        }

    def _fake_vision_review(
        prompt: str,
        viewport_b64: str,
        cur_code: str,
        ref_img: Optional[str],
    ) -> Dict[str, Any]:
        assert viewport_b64 == vp_rev1
        return {
            "approved": False,
            "critique_vi": "Tăng bán kính bo cong lên 180mm và thêm viền phào chân cho cân đối.",
            "operation_name": "MOC Island REV.02",
            "ruby_code": "geo.rounded_box(entities, w_mm: 2200, d_mm: 900, h_mm: 850, radius_mm: 180)",
        }

    try:
        out = handle_agent_chat(
            prompt="dựng bàn đảo bo cong độc bản kèm nẹp trang trí",
            brain_mode="gemini_api",
            prefer_skill=False,
            visual_review=True,
            execute_in_sketchup=True,
            max_code_retries=2,
            bridge_timeout_s=5.0,
            ruby_gen_fn=_fake_gemini_gen,
            visual_review_fn=_fake_vision_review,
        )
    finally:
        stop_flag.set()
        worker.join(timeout=2.0)

    assert out["ok"] is True
    assert out["can_save_as_skill"] is True
    assert len(gen_calls) == 2
    assert "NoMethodError" in (gen_calls[1] or "")
    assert "undo_last" in actions_seen
    assert out["viewport_base64"] == vp_rev2
    assert "radius_mm: 180" in out["ruby_code"]
    rev_names = [r["rev"] for r in out["revisions"]]
    assert rev_names == ["REV.01", "REV.01_FIX1", "REV.02"]


def test_agent_chat_circuit_breaker_stops_after_max_retries() -> None:
    calls = 0

    def _always_unsafe_gen(
        prompt: str,
        sel: Optional[Dict[str, Any]],
        ref_img: Optional[str],
        err_fb: Optional[str],
    ) -> Dict[str, Any]:
        nonlocal calls
        calls += 1
        return {
            "explanation_vi": "Thử sinh mã nguy hiểm",
            "operation_name": "Bad",
            "ruby_code": 'system("whoami")',
        }

    out = handle_agent_chat(
        prompt="dựng khối độc bản",
        prefer_skill=False,
        execute_in_sketchup=False,
        max_code_retries=2,
        ruby_gen_fn=_always_unsafe_gen,
    )
    assert out["ok"] is False
    assert calls == 3  # 1 lần đầu + tối đa 2 lần tự vá
    assert len(out["revisions"]) == 3
    assert all("SANDBOX_VIOLATION" in (r.get("error") or "") for r in out["revisions"])
