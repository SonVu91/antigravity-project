"""Kiểm thử Task 19 (GĐ 2): Bộ xuất SketchUp .skp (v2020) chuẩn ABF + POST /export/skp + Panel UI."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fastapi.testclient import TestClient

import main as main_module
from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec
from agents.skp_exporter import TEMPLATE_RB, build_abf_export_payload
from max_plugin.panel_ui import apply_module_rows_to_spec, build_preset_template_spec

ROOT_DIR = Path(__file__).resolve().parent.parent
PANEL_UI_PATH = ROOT_DIR / "max_plugin" / "panel_ui.py"
client = TestClient(main_module.app)


def _build_showroom_spec(
    cabinet_id: str = "CAB_SHOWROOM_TEST",
    rounded_style: str = "SOLID_FULL",
    rounded_lower_mode: str = "HINGED_BEVELED",
) -> CabinetSpec:
    tpl = build_preset_template_spec(
        template_key="SHOWROOM_4BAY",
        total_width=2800.0,
        depth=600.0,
        height=2700.0,
        left_filler=30.0,
        right_filler=30.0,
        has_upper=True,
        upper_door_style="BEVELED_45",
    )
    base_spec: Dict[str, Any] = {
        "schema_version": "5.5.1",
        "moc_cabinet_id": cabinet_id,
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
        "ceiling_height": 2700.0,
        "placement": {
            "shape": "I_SHAPE",
            "base_z": 0.0,
            "wall_polyline": [[0.0, 0.0], [2800.0, 0.0]],
            "segments": [
                {
                    "id": "SEG_A",
                    "length": 2800.0,
                    "base_depth": 600.0,
                    "upper_depth": 600.0,
                }
            ],
        },
        "overrides": {
            "door_type": "HINGED",
            "total_height": 2700.0,
            "left_wall_filler": 30.0,
            "right_wall_filler": 30.0,
            "upper_door_style": "BEVELED_45",
        },
        "modules": [],
        "confirmed_warnings": [],
    }
    spec_dict = apply_module_rows_to_spec(
        spec=base_spec,
        rows=tpl["modules"],
        door_type="HINGED",
        left_filler=30.0,
        right_filler=30.0,
        has_upper=True,
        upper_door_style="BEVELED_45",
        rounded_radius=120.0,
        rounded_style=rounded_style,
        rounded_lower_height=850.0,
        rounded_lower_mode=rounded_lower_mode,
    )
    return CabinetSpec.model_validate(spec_dict)


def test_build_abf_export_payload_tags_materials_and_8mm_back() -> None:
    spec = _build_showroom_spec(rounded_style="SOLID_FULL", rounded_lower_mode="HINGED_BEVELED")
    compiled = compile_cabinet(spec)
    payload = build_abf_export_payload(compiled, spec, back_thickness_mm=8.0)

    parts = payload["parts"]
    assert len(parts) > 30
    assert payload["back_thickness_mm"] == 8.0

    # Kiểm tra đủ 6 Tag chuẩn xưởng (gồm cả 9. Phu kien)
    layer_tags = {p["layer_tag"] for p in parts}
    for expected_tag in ("Layer0", "2. Canh", "3. ngan keo", "TAM BO CONG", "phao", "9. Phu kien"):
        assert expected_tag in layer_tags, f"Thiếu Tag chuẩn xưởng: {expected_tag}"

    # Hậu tủ & đáy ngăn kéo đều quy đổi 8.0mm + Material "Mdf Hau 6mm" + edge_band_profile == "NONE"
    back_panels = [p for p in parts if p["role"] == "BACK_PANEL"]
    drawer_bottoms = [p for p in parts if p["role"] == "DRAWER_BOTTOM"]
    assert len(back_panels) >= 4
    assert len(drawer_bottoms) >= 2
    for bp in back_panels:
        assert bp["size"]["d"] == 8.0
        assert bp["material_name"] == "Mdf Hau 6mm"
        assert bp["layer_tag"] == "Layer0"
        assert bp["edge_band_profile"] == "NONE"
        assert bp["is_board"] is True
    for db in drawer_bottoms:
        assert db["size"]["h"] == 8.0
        assert db["material_name"] == "Mdf Hau 6mm"
        assert db["layer_tag"] == "3. ngan keo"
        assert db["edge_band_profile"] == "NONE"
        assert db["is_board"] is True

    # Cánh vát 45° có edge_band_profile == "BEVELED_45" và Tag "2. Canh"
    beveled_doors = [p for p in parts if p["role"] == "DOOR_BEVELED_45"]
    assert len(beveled_doors) >= 2
    for bd in beveled_doors:
        assert bd["edge_band_profile"] == "BEVELED_45"
        assert bd["layer_tag"] == "2. Canh"
        assert bd["material_name"] == "Mdf Canh 17mm"
        assert bd["is_board"] is True

    # Kính & nhôm & phụ kiện không đánh dấu is_board
    non_boards = [p for p in parts if p["role"] in ("DOOR_GLASS_PANE", "DOOR_GLASS_FRAME", "HANGING_ROD", "DOOR_HANDLE")]
    assert len(non_boards) >= 2
    for nb in non_boards:
        assert nb["is_board"] is False
        assert nb["board_index"] is None
        assert nb["edge_band_profile"] == "NONE"

    # Phụ kiện tách sang tag "9. Phu kien", suốt treo dùng vật liệu "Inox Phu Kien"
    accessories = [p for p in parts if p["role"] in ("HANGING_ROD", "DOOR_HANDLE")]
    assert len(accessories) >= 2
    for acc in accessories:
        assert acc["layer_tag"] == "9. Phu kien"
        if acc["role"] == "HANGING_ROD":
            assert acc["material_name"] == "Inox Phu Kien"

    # board_index tăng liên tục 1..board_count
    board_indices = [p["board_index"] for p in parts if p["is_board"]]
    assert board_indices == list(range(1, payload["board_count"] + 1))


def test_build_abf_export_payload_handles_cutout_mid_xz() -> None:
    spec = _build_showroom_spec(
        cabinet_id="CAB_CUTOUT_XZ",
        rounded_style="CUTOUT_MID",
        rounded_lower_mode="DRAWERS_3",
    )
    compiled = compile_cabinet(spec)
    payload = build_abf_export_payload(compiled, spec, back_thickness_mm=8.0)

    front_posts = [p for p in payload["parts"] if p["role"] == "ROUNDED_FRONT_POST"]
    assert len(front_posts) == 1
    post = front_posts[0]
    assert post["geom_type"] == "EXTRUDED_POLY"
    assert post["extrude_plane"] == "XZ"
    assert post["layer_tag"] == "TAM BO CONG"
    assert post["is_board"] is True
    assert isinstance(post["outer_2d"], list) and len(post["outer_2d"]) >= 6
    assert post["thickness"] is not None and post["thickness"] > 0.0


def test_ruby_export_script_contains_abf_and_v2020_contract() -> None:
    assert TEMPLATE_RB.exists(), f"Không tìm thấy {TEMPLATE_RB}"
    content = TEMPLATE_RB.read_text(encoding="utf-8")

    required_tokens = [
        'JOB_DIR = "__JOB_DIR__"',
        '("__" + "JOB_DIR__")',
        "VERSION_2020",
        "STARTED.log",
        "SUCCESS.flag.tmp",
        "SUCCESS.flag",
        '"Layer0"',
        '"2. Canh"',
        '"3. ngan keo"',
        '"TAM BO CONG"',
        '"phao"',
        '"9. Phu kien"',
        '"Inox Phu Kien"',
        '"is-board"',
        '"is-user-nesting-obj"',
        '"board-index"',
        '"label-rotation"',
        '"edge-band-types"',
        "VÁT CẠNH",
        '"edge-band-id"',
        '"is-labeled-face"',
        '"is-cnced-face"',
        'when "XY"',
        'when "XZ"',
    ]
    for token in required_tokens:
        assert token in content, f"Script Ruby thiếu token bắt buộc: {token}"


def test_api_export_skp_endpoint_with_mock(monkeypatch) -> None:
    spec = _build_showroom_spec(cabinet_id="CAB_API_MOCK")

    def fake_export_skp_abf(compiled, spec, out_dir=None, back_thickness_mm=8.0, **kwargs):
        return {
            "status": "PASS",
            "cabinet_id": "CAB_API_MOCK",
            "skp_path": "memory/exports/CAB_API_MOCK/CAB_API_MOCK_ABF_v2020.skp",
            "spec_path": "memory/exports/CAB_API_MOCK/final_spec.json",
            "payload_path": "memory/exports/CAB_API_MOCK/export_payload.json",
            "size_bytes": 123456,
            "board_count": 72,
            "total_parts": 85,
            "back_thickness_mm": float(back_thickness_mm),
            "skp_version_header": "SketchUp Model {20.0.373}",
            "elapsed_sec": 3.45,
        }

    monkeypatch.setattr(main_module, "export_skp_abf", fake_export_skp_abf)

    resp = client.post(
        "/export/skp",
        json={
            "spec": spec.model_dump(mode="json"),
            "back_thickness_mm": 8.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "PASS"
    assert data["skp_path"].endswith("_ABF_v2020.skp")
    assert data["board_count"] == 72
    assert data["back_thickness_mm"] == 8.0


def test_panel_ui_has_export_skp_button_and_py39_compat() -> None:
    source = PANEL_UI_PATH.read_text(encoding="utf-8")
    assert "btn_export_skp" in source
    assert "Xuất SketchUp ABF" in source
    assert "def _on_export_skp_abf" in source
    assert "/export/skp" in source
