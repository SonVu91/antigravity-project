"""Bộ kiểm thử MỘC v6.5 — GĐ A: Live Bridge Hub, Ruby Sandbox 2 lớp, Deep Selection Reader & Spec Tầng 1."""

from __future__ import annotations

import base64
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents.bridge_hub import bridge_hub, validate_ruby_code_safety
from main import app
from scripts.su_bridge import _save_base64_png, build_arg_parser

BASE_DIR = Path(__file__).resolve().parent.parent
PLUGIN_DIR = BASE_DIR / "moc_sketchup_plugin" / "moc_studio"
client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_bridge_hub() -> None:
    bridge_hub.reset()
    yield
    bridge_hub.reset()


def test_ruby_sandbox_validator_allows_safe_geometry_code() -> None:
    safe_code = """
    # Ghi chu nhac nho: khong duoc goi system() hay File.delete()
    grp = create_decor_group("Vach_Bo_Cong_01")
    pts = [pt(0, 0, 0), pt(1200, 0, 0), pt(1200, 18, 0), pt(0, 18, 0)]
    face = grp.entities.add_face(pts)
    face.pushpull(2700.mm)
    result["panel_name"] = grp.name
    log("Da dung xong vach trang tri")
    """
    assert validate_ruby_code_safety(safe_code) == []

    res = client.post("/v6/bridge/validate_ruby", json={"code": safe_code})
    assert res.status_code == 200
    assert res.json() == {"safe": True, "violations": []}


@pytest.mark.parametrize(
    "dangerous_code",
    [
        'system("calc.exe")',
        "`whoami`",
        "%x(dir C:\\)",
        'exec("cmd /c echo hi")',
        'spawn("notepad")',
        'IO.popen("dir")',
        'Open3.capture2("dir")',
        'Kernel.eval("1+1")',
        'File.delete("C:/important.skp")',
        'FileUtils.rm_rf("C:/temp")',
        'Dir.rmdir("C:/temp")',
        'Net::HTTP.get(URI("http://example.com"))',
        'UI.openURL("https://evil.example")',
        'model.save("C:/hack.skp")',
        "model.entities.clear!",
        "exit!",
        'WIN32OLE.new("WScript.Shell")',
    ],
)
def test_ruby_sandbox_validator_blocks_dangerous_code(dangerous_code: str) -> None:
    violations = validate_ruby_code_safety(dangerous_code)
    assert len(violations) >= 1

    res = client.post(
        "/v6/bridge/commands",
        json={"action": "exec_ruby", "params": {"code": dangerous_code}},
    )
    assert res.status_code == 422
    assert "SANDBOX_VIOLATION" in str(res.json()["detail"])


def test_bridge_heartbeat_dispatch_and_result_flow() -> None:
    # 1. Ban đầu chưa có SketchUp kết nối
    st0 = client.get("/v6/bridge/status").json()
    assert st0["connected"] is False
    assert st0["active_session_count"] == 0

    # 2. SketchUp gửi heartbeat đầu tiên
    hb1 = client.post(
        "/v6/bridge/heartbeat",
        json={
            "session_id": "su_pc_cty",
            "sketchup_version": "23.0.419",
            "plugin_version": "6.5.0-alpha",
            "model_title": "BietThu_VachCong.skp",
            "model_path": "D:/Projects/BietThu_VachCong.skp",
        },
    )
    assert hb1.status_code == 200
    assert hb1.json()["commands"] == []

    st1 = client.get("/v6/bridge/status").json()
    assert st1["connected"] is True
    assert st1["active_session_count"] == 1
    assert st1["sessions"][0]["model_title"] == "BietThu_VachCong.skp"

    # 3. Antigravity đẩy lệnh đọc sâu Selection (async)
    enq = client.post(
        "/v6/bridge/commands",
        json={"action": "get_selection_context", "source": "antigravity", "wait_timeout_s": 0},
    )
    assert enq.status_code == 200
    cmd_id = enq.json()["command_id"]
    assert enq.json()["session_id"] == "su_pc_cty"
    assert enq.json()["status"] == "pending"

    # 4. SketchUp heartbeat lần 2 nhận được lệnh
    hb2 = client.post("/v6/bridge/heartbeat", json={"session_id": "su_pc_cty"})
    assert hb2.status_code == 200
    dispatched = hb2.json()["commands"]
    assert len(dispatched) == 1
    assert dispatched[0]["command_id"] == cmd_id
    assert dispatched[0]["action"] == "get_selection_context"

    # 5. SketchUp trả kết quả Deep Selection Context
    mock_selection = {
        "ok": True,
        "selection_count": 1,
        "selection_kind": "face",
        "bounds": {"w": 3600.0, "d": 0.0, "h": 2800.0, "x": 0.0, "y": 0.0, "z": 0.0},
        "moc_tier1": None,
        "faces": [
            {
                "plane_orientation": "vertical_wall",
                "normal": [0.0, 1.0, 0.0],
                "width_mm": 3600.0,
                "height_mm": 2800.0,
            }
        ],
        "paths": [],
        "groups": [],
    }
    res_post = client.post(
        f"/v6/bridge/commands/{cmd_id}/result",
        json={"ok": True, "result": mock_selection},
    )
    assert res_post.status_code == 200
    assert res_post.json()["status"] == "completed"

    # 6. Tra cứu lệnh và lịch sử
    got = client.get(f"/v6/bridge/commands/{cmd_id}").json()
    assert got["ok"] is True
    assert got["result"]["selection_kind"] == "face"
    assert got["result"]["faces"][0]["width_mm"] == 3600.0

    hist = client.get("/v6/bridge/history?limit=10").json()
    assert len(hist["items"]) == 1
    assert hist["items"][0]["command_id"] == cmd_id


def test_bridge_sync_wait_and_viewport_roundtrip() -> None:
    # Đăng ký session sống
    client.post("/v6/bridge/heartbeat", json={"session_id": "su_sync"})
    fake_png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nFAKEPNG").decode("ascii")

    def _mock_sketchup_worker() -> None:
        time.sleep(0.12)
        hb = client.post("/v6/bridge/heartbeat", json={"session_id": "su_sync"}).json()
        for cmd in hb["commands"]:
            client.post(
                f"/v6/bridge/commands/{cmd['command_id']}/result",
                json={
                    "ok": True,
                    "result": {"operation_name": "MOC Curved Wall", "entities_delta": 1},
                    "viewport_base64": fake_png_b64,
                },
            )

    worker = threading.Thread(target=_mock_sketchup_worker, daemon=True)
    worker.start()

    t0 = time.monotonic()
    res = client.post(
        "/v6/bridge/commands",
        json={
            "action": "exec_ruby",
            "params": {
                "code": 'g = create_decor_group("TestWall"); result["ok"] = true',
                "operation_name": "MOC Curved Wall",
                "capture_after": True,
            },
            "wait_timeout_s": 4.0,
        },
    )
    elapsed = time.monotonic() - t0
    worker.join(timeout=2.0)

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert body["ok"] is True
    assert body["viewport_base64"] == fake_png_b64
    assert body["result"]["entities_delta"] == 1
    assert elapsed < 3.0


def test_bridge_sync_wait_timeout_when_offline() -> None:
    res = client.post(
        "/v6/bridge/commands",
        json={"action": "ping", "wait_timeout_s": 0.15},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "timeout"
    assert body["ok"] is False
    assert "SketchUp" in body["error"]


def test_tier1_build_payload_embeds_moc_v6_spec_metadata() -> None:
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "wardrobe",
            "total_width": 2400.0,
            "depth": 600.0,
            "height": 2700.0,
            "brand": "Eurogold",
        },
    )
    assert solve_res.status_code == 200
    spec = solve_res.json()["plans"]["PA1_BALANCED"]["spec"]

    build_res = client.post("/v6/build_payload", json={"spec": spec})
    assert build_res.status_code == 200
    payload = build_res.json()
    assert "moc_v6_spec" in payload
    assert payload["moc_v6_spec"]["cabinet_type"] == "wardrobe"
    assert payload["moc_v6_spec"]["moc_cabinet_id"] == spec["moc_cabinet_id"]
    assert len(payload["moc_v6_spec"]["modules"]) == len(spec["modules"])


def test_ruby_plugin_phase_a_files_and_contracts() -> None:
    main_rb = (PLUGIN_DIR / "main.rb").read_text(encoding="utf-8")
    reader_rb = (PLUGIN_DIR / "selection_reader.rb").read_text(encoding="utf-8")
    sandbox_rb = (PLUGIN_DIR / "ruby_sandbox.rb").read_text(encoding="utf-8")
    bridge_rb = (PLUGIN_DIR / "live_bridge.rb").read_text(encoding="utf-8")

    # main.rb đấu nối đủ 3 module + lưu metadata ẩn Tầng 1 + layer trang trí
    assert 'require_relative "selection_reader"' in main_rb
    assert 'require_relative "ruby_sandbox"' in main_rb
    assert 'require_relative "live_bridge"' in main_rb
    assert '"8. Trang tri / Phao chi"' in main_rb
    assert 'root_grp.set_attribute("MOC_V6", "tier", 1)' in main_rb
    assert 'root_grp.set_attribute("MOC_V6", "is_abf_protected", true)' in main_rb
    assert 'root_grp.set_attribute("MOC_V6", "spec_json"' in main_rb
    assert "MocStudioV6::LiveBridge.start" in main_rb

    # selection_reader.rb hỗ trợ đọc sâu Face, ArcCurve/Edge, CAD 2D & MOC_V6 tag
    for marker in (
        "module SelectionReader",
        "moc_tier1_cabinet",
        "cad_2d_group",
        "plane_orientation",
        "Sketchup::ArcCurve",
        "chain_loose_edges",
        "read_scene_summary",
    ):
        assert marker in reader_rb

    # ruby_sandbox.rb có phòng thủ lớp 2 + bọc start_operation / abort_operation
    for marker in (
        "module RubySandbox",
        "SANDBOX_VIOLATION",
        "model.start_operation(op_name, true)",
        "model.commit_operation",
        "model.abort_operation",
        "rescue ScriptError, StandardError",
        "create_decor_group",
    ):
        assert marker in sandbox_rb

    # live_bridge.rb dùng Sketchup::Http::Request bất đồng bộ + đủ 6 actions
    for marker in (
        "module LiveBridge",
        "Sketchup::Http::Request",
        "UI.start_timer",
        "/v6/bridge/heartbeat",
        "get_selection_context",
        "get_scene_summary",
        "capture_viewport",
        "exec_ruby",
        "undo_last",
    ):
        assert marker in bridge_rb


def test_su_bridge_cli_parser_and_png_save(tmp_path: Path) -> None:
    parser = build_arg_parser()

    args_status = parser.parse_args(["status"])
    assert args_status.cmd == "status"

    args_exec = parser.parse_args(
        ["exec", "--code", 'log("hi")', "--op", "TestOp", "--capture", str(tmp_path / "v.png")]
    )
    assert args_exec.cmd == "exec"
    assert args_exec.op == "TestOp"
    assert args_exec.capture.endswith("v.png")

    sample_bytes = b"\x89PNG\r\n\x1a\nTESTBYTES"
    out_file = _save_base64_png(base64.b64encode(sample_bytes).decode("ascii"), tmp_path / "out.png")
    assert out_file.exists()
    assert out_file.read_bytes() == sample_bytes
