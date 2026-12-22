"""Kiểm thử tự động tầng UI/HTTP của max_plugin (không cần mở 3ds Max 2023)."""

from __future__ import annotations

import ast
import importlib
import io
import json
import urllib.error
from pathlib import Path
from typing import Any, Dict

import pytest

from max_plugin import api_client, elevation_view, launcher, panel_ui

ROOT_DIR = Path(__file__).resolve().parent.parent
MAX_PLUGIN_DIR = ROOT_DIR / "max_plugin"
GOLDEN_WARDROBE_PATH = ROOT_DIR / "tests" / "fixtures" / "golden_ir_wardrobe.json"


# ---------------------------------------------------------------------------
# 1. Kiểm tra tách luồng QThread / pymxs bằng AST
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("filename", ["api_client.py", "elevation_view.py"])
def test_no_pymxs_import_in_worker_and_elevation(filename: str) -> None:
    target = MAX_PLUGIN_DIR / filename
    source = target.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(target))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] != "pymxs", (
                    f"{filename} tuyệt đối không được import pymxs."
                )
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] == "pymxs":
                pytest.fail(f"{filename} tuyệt đối không được from pymxs import ...")


# ---------------------------------------------------------------------------
# 2. Test http_get_json & http_post_json
# ---------------------------------------------------------------------------
class _FakeHTTPResponse:
    def __init__(self, payload: Dict[str, Any]) -> None:
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return False


def test_http_get_and_post_json_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: Dict[str, Any] = {}

    def fake_urlopen(req: Any, timeout: float = 0.0) -> _FakeHTTPResponse:
        captured["method"] = req.get_method()
        captured["url"] = req.full_url
        captured["timeout"] = timeout
        captured["content_type"] = req.get_header("Content-type")
        captured["body"] = req.data
        return _FakeHTTPResponse({"status": "ok", "method": req.get_method()})

    monkeypatch.setattr(api_client.urllib.request, "urlopen", fake_urlopen)

    res_get = api_client.http_get_json("http://127.0.0.1:8000/health", timeout=5.0)
    assert res_get == {"status": "ok", "method": "GET"}
    assert captured["method"] == "GET"
    assert captured["timeout"] == 5.0

    res_post = api_client.http_post_json(
        "http://127.0.0.1:8000/preset/compile",
        payload={"width": 2400.0},
        timeout=15.0,
    )
    assert res_post == {"status": "ok", "method": "POST"}
    assert captured["method"] == "POST"
    assert json.loads(captured["body"].decode("utf-8")) == {"width": 2400.0}
    assert "application/json" in str(captured["content_type"])


def test_http_post_json_422_extracts_detail(monkeypatch: pytest.MonkeyPatch) -> None:
    err_body = io.BytesIO(json.dumps({"detail": "Lỗi test"}, ensure_ascii=False).encode("utf-8"))

    def fake_urlopen(req: Any, timeout: float = 0.0) -> Any:
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=422,
            msg="Unprocessable Entity",
            hdrs=None,
            fp=err_body,
        )

    monkeypatch.setattr(api_client.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError) as exc_info:
        api_client.http_post_json("http://127.0.0.1:8000/preset/compile", payload={})

    assert "HTTP 422: Lỗi test" in str(exc_info.value)


def test_http_get_json_url_error_vietnamese_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(req: Any, timeout: float = 0.0) -> Any:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(api_client.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError) as exc_info:
        api_client.http_get_json("http://127.0.0.1:8000/health")

    msg = str(exc_info.value)
    assert "start_builder.bat" in msg
    assert ":8000" in msg


# ---------------------------------------------------------------------------
# 3. Test compute_elevation_rects trên golden_ir_wardrobe.json
# ---------------------------------------------------------------------------
def test_compute_elevation_rects_golden_wardrobe() -> None:
    fixture = json.loads(GOLDEN_WARDROBE_PATH.read_text(encoding="utf-8"))
    compiled = fixture["compiled"]

    rects = elevation_view.compute_elevation_rects(compiled)
    assert len(rects) == 8

    by_id = {r["id"]: r for r in rects}
    assert "P_M1_LOWER" in by_id
    m1 = by_id["P_M1_LOWER"]
    assert m1["x"] == pytest.approx(30.0)
    assert m1["z"] == pytest.approx(80.0)
    assert m1["w"] == pytest.approx(800.0)
    assert m1["h"] == pytest.approx(2070.0)


def test_compute_elevation_rects_attaches_module_summary() -> None:
    compiled = {
        "parts": [
            {
                "id": "P_M1_LOWER",
                "module_id": "M1",
                "group": "TA01_THUNG",
                "role": "HANGING_LONG",
                "material_group": "MDF_THUNG",
                "origin": {"x": 0.0, "y": 0.0, "z": 80.0},
                "size": {"w": 800.0, "d": 600.0, "h": 2100.0},
            }
        ],
        "summary_2d": {
            "elevations": [
                {
                    "segment_id": "SEG_A",
                    "modules": [
                        {"id": "M1", "w_inner": 766.0, "anti_warp_required": True}
                    ],
                }
            ]
        },
    }
    rects = elevation_view.compute_elevation_rects(compiled, segment_id="SEG_A")
    assert len(rects) == 1
    assert rects[0]["w_inner"] == pytest.approx(766.0)
    assert rects[0]["anti_warp_required"] is True
    assert "766" in rects[0]["label"]
    assert "Chong cong" in rects[0]["label"]


# ---------------------------------------------------------------------------
# 4. Test can_build_compiled
# ---------------------------------------------------------------------------
def test_can_build_compiled_all_states() -> None:
    ok_none, _ = panel_ui.can_build_compiled(None)
    assert ok_none is False

    ok_ok, _ = panel_ui.can_build_compiled(
        {"audit_report": {"status": "OK", "items": []}, "pending_confirmations": []}
    )
    assert ok_ok is True

    ok_warn, _ = panel_ui.can_build_compiled(
        {"audit_report": {"status": "WARN", "items": []}, "pending_confirmations": []}
    )
    assert ok_warn is True

    ok_block, _ = panel_ui.can_build_compiled(
        {"audit_report": {"status": "BLOCK", "items": []}, "pending_confirmations": []}
    )
    assert ok_block is False

    confirm_compiled = {
        "audit_report": {"status": "CONFIRM_REQUIRED", "items": []},
        "pending_confirmations": ["DOOR_WIDTH_OVER_600:M1"],
    }
    ok_unconfirmed, _ = panel_ui.can_build_compiled(confirm_compiled, confirmed_codes=[])
    assert ok_unconfirmed is False

    ok_confirmed, _ = panel_ui.can_build_compiled(
        confirm_compiled,
        confirmed_codes=["DOOR_WIDTH_OVER_600:M1"],
    )
    assert ok_confirmed is True


# ---------------------------------------------------------------------------
# 5. Test import sạch ngoài 3ds Max
# ---------------------------------------------------------------------------
def test_clean_imports_outside_3ds_max() -> None:
    for mod_name in (
        "max_plugin.api_client",
        "max_plugin.elevation_view",
        "max_plugin.panel_ui",
        "max_plugin.launcher",
    ):
        mod = importlib.import_module(mod_name)
        assert mod is not None
    assert callable(launcher.launch)
    assert callable(panel_ui.show_moc_panel)


# ---------------------------------------------------------------------------
# 6. Test bộ cài MacroScript kéo-thả cho 3ds Max 2023
# ---------------------------------------------------------------------------
def test_install_moc_macro_script_exists_and_is_portable() -> None:
    macro_installer = MAX_PLUGIN_DIR / "install_moc_macro.ms"
    assert macro_installer.is_file(), f"Thiếu file {macro_installer}"

    content = macro_installer.read_text(encoding="utf-8")
    assert content.isascii(), "install_moc_macro.ms phải dùng 100% ký tự ASCII sạch"

    for token in (
        "getSourceFileName()",
        "launcher.py",
        "macroScript MOC_Builder_Panel",
        'category:"MOC Builder"',
        "getDir #userMacros",
    ):
        assert token in content, f"Thiếu token bắt buộc: {token}"

    lowered = content.lower()
    assert r"e:\antigravity" not in lowered
    assert "c:\\" not in lowered


# ---------------------------------------------------------------------------
# 7. Kiểm chứng Task 09: 2 chế độ FRONT / SECTION, ảnh mẫu AI & cấm pymxs
# ---------------------------------------------------------------------------
def test_elevation_front_and_section_modes() -> None:
    from agents.cabinet_compiler import compile_cabinet
    from agents.schemas import CabinetSpec

    fixture = json.loads(GOLDEN_WARDROBE_PATH.read_text(encoding="utf-8"))
    spec = CabinetSpec(**fixture["spec"])
    compiled = compile_cabinet(spec).model_dump(mode="json")

    front_rects = elevation_view.compute_elevation_rects(compiled, view_mode="FRONT")
    assert len(front_rects) > 0
    front_roles = {r["role"] for r in front_rects}
    assert any(role in front_roles for role in ("DOOR_WOOD", "DOOR_BEVELED_45", "DOOR_GLASS_PANE"))
    assert "DOOR_HANDLE" in front_roles
    assert "PLINTH" in front_roles
    assert "TOP_FILLER" in front_roles
    assert "SHELF" not in front_roles
    assert "HANGING_ROD" not in front_roles

    # Tay nắm phải có z_order lớn hơn cánh để vẽ trên cùng
    door_orders = [r["z_order"] for r in front_rects if r["role"] in ("DOOR_WOOD", "DOOR_BEVELED_45")]
    handle_orders = [r["z_order"] for r in front_rects if r["role"] == "DOOR_HANDLE"]
    assert door_orders and handle_orders
    assert min(handle_orders) > max(door_orders)

    section_rects = elevation_view.compute_elevation_rects(compiled, view_mode="SECTION")
    assert len(section_rects) > 0
    section_roles = {r["role"] for r in section_rects}
    for required_role in (
        "SIDE_LEFT",
        "SIDE_RIGHT",
        "BOTTOM_PANEL",
        "TOP_PANEL",
        "BACK_PANEL",
        "INNER_DRAWER_BOX",
        "DRAWER_HINGE_SPACER",
        "HANGING_ROD",
    ):
        assert required_role in section_roles, f"Mặt cắt SECTION thiếu {required_role}"
    assert "DOOR_HANDLE" not in section_roles
    assert "DOOR_BEVELED_45" not in section_roles
    assert "DOOR_WOOD" not in section_roles


def test_encode_reference_image_roundtrip(tmp_path: Path) -> None:
    import base64

    sample_bytes = b"\x89PNG\r\n\x1a\nfake-png-content-1234"
    img_path = tmp_path / "mau_tu_ao.png"
    img_path.write_bytes(sample_bytes)

    encoded, mime_type = panel_ui.encode_reference_image(str(img_path))
    assert mime_type == "image/png"
    assert encoded.isascii()
    assert base64.b64decode(encoded) == sample_bytes

    bad_path = tmp_path / "notes.txt"
    bad_path.write_text("not an image", encoding="utf-8")
    with pytest.raises(ValueError):
        panel_ui.encode_reference_image(str(bad_path))


def test_elevation_view_still_forbids_pymxs() -> None:
    target = MAX_PLUGIN_DIR / "elevation_view.py"
    source = target.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(target))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] != "pymxs"
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                assert node.module.split(".")[0] != "pymxs"
