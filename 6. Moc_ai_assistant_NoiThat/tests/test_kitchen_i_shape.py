"""Bộ kiểm thử hệ Tủ Bếp chữ I (Task 23): Preset, Compiler, Hồi chung, ABF & Pre-Flight Validator."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents.cabinet_compiler import compile_cabinet
from agents.preset_builder import PresetCompileRequest, build_kitchen_preset, build_preset
from agents.schemas import CabinetSpec, ModuleSpec, PlacementSpec, SegmentSpec
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from main import app


def _aabb_overlap_3d(a, b, eps: float = 0.05) -> bool:
    ax0, ay0, az0 = a.origin.x, a.origin.y, a.origin.z
    ax1, ay1, az1 = ax0 + a.size.w, ay0 + a.size.d, az0 + a.size.h
    bx0, by0, bz0 = b.origin.x, b.origin.y, b.origin.z
    bx1, by1, bz1 = bx0 + b.size.w, by0 + b.size.d, bz0 + b.size.h
    return (
        (ax0 < bx1 - eps and ax1 > bx0 + eps)
        and (ay0 < by1 - eps and ay1 > by0 + eps)
        and (az0 < bz1 - eps and az1 > bz0 + eps)
    )


# ---------------------------------------------------------------------------
# Test 1: build_kitchen_preset (3000mm & 2200mm) & build_preset dispatcher
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("width", [3000.0, 2200.0])
def test_build_kitchen_preset_dimensions_and_roles(width: float) -> None:
    req = PresetCompileRequest(
        cabinet_type="kitchen",
        width=width,
        depth=600.0,
        room_name="Bep",
    )
    spec = build_preset(req)
    assert spec.cabinet_type == "kitchen"
    assert spec.placement.shape == "I_SHAPE"
    assert spec.moc_cabinet_id.startswith("TB01_BEP_")

    base_mods = [m for m in spec.modules if m.tier == "BASE"]
    upper_mods = [m for m in spec.modules if m.tier == "UPPER"]
    assert len(base_mods) >= 3
    assert len(upper_mods) == len(base_mods)

    assert abs(sum(m.width for m in base_mods) - width) < 0.01
    assert abs(sum(m.width for m in upper_mods) - width) < 0.01

    base_roles = {m.role for m in base_mods}
    upper_roles = {m.role for m in upper_mods}
    assert {"SINK", "COOKTOP"}.issubset(base_roles)
    assert {"DISH_RACK", "HOOD"}.issubset(upper_roles)

    # Kiểm tra căn thẳng trục đứng: DISH_RACK trên SINK, HOOD trên COOKTOP
    base_by_id = {m.id: m for m in base_mods}
    for u in upper_mods:
        assert u.align_to_module_id in base_by_id
        b = base_by_id[u.align_to_module_id]
        assert abs(u.width - b.width) < 0.01
        if b.role == "SINK":
            assert u.role == "DISH_RACK"
        if b.role == "COOKTOP":
            assert u.role == "HOOD"


# ---------------------------------------------------------------------------
# Test 2: compile_cabinet(spec) cho bếp chữ I — cấu trúc 4 tầng & phào rỗng
# ---------------------------------------------------------------------------
def test_compile_kitchen_i_shape_structure_and_elevations() -> None:
    req = PresetCompileRequest(cabinet_type="kitchen", width=3000.0, depth=600.0, room_name="BEP")
    spec = build_kitchen_preset(req)
    compiled = compile_cabinet(spec)

    assert compiled.moc_cabinet_id == spec.moc_cabinet_id
    assert compiled.audit_report.status == "OK"
    assert all(p.max_only is False for p in compiled.parts)

    # Mặt đá COUNTERTOP: dày 20mm, nhô 15mm (600 + 15 = 615mm), z = 840..860 (chuẩn xưởng mới)
    countertops = [p for p in compiled.parts if p.role == "COUNTERTOP"]
    assert len(countertops) == 1
    ct = countertops[0]
    assert ct.material_group == "DA_MAT_BEP"
    assert ct.origin.z == pytest.approx(840.0)
    assert ct.size.w == pytest.approx(3000.0)
    assert ct.size.d == pytest.approx(615.0)
    assert ct.size.h == pytest.approx(20.0)

    # Kính ốp BACKSPLASH: dày 8mm, cao 600mm, z = 860..1460
    backsplashes = [p for p in compiled.parts if p.role == "BACKSPLASH"]
    assert len(backsplashes) == 1
    bs = backsplashes[0]
    assert bs.material_group == "KINH_OP_BEP"
    assert bs.origin.z == pytest.approx(860.0)
    assert bs.size.w == pytest.approx(3000.0)
    assert bs.size.d == pytest.approx(8.0)
    assert bs.size.h == pytest.approx(600.0)

    # Bếp trên: sâu tổng 350mm (thùng 333 + cánh 17), cao 800mm (z = 1460..2260)
    upper_sides = [
        p for p in compiled.parts
        if p.role in {"SIDE_LEFT", "SIDE_RIGHT"} and p.origin.z >= 1400.0
    ]
    assert len(upper_sides) > 0
    for s in upper_sides:
        assert s.origin.z == pytest.approx(1460.0)
        assert s.size.d == pytest.approx(333.0)
        assert s.size.h == pytest.approx(800.0)

    # Phào nóc rỗng TOP_FILLER: 2 tấm 17mm (trước + hậu), không dựng khối đặc
    fillers = [p for p in compiled.parts if p.role == "TOP_FILLER"]
    assert len(fillers) == 2
    for f in fillers:
        assert f.origin.z == pytest.approx(2260.0)
        assert f.size.d == pytest.approx(17.0)
        assert f.size.h == pytest.approx(60.0)

    # Thanh giằng đỉnh bếp dưới thay cho tấm nóc đặc
    stretchers = [p for p in compiled.parts if p.role in {"TOP_STRETCHER_FRONT", "TOP_STRETCHER_BACK"}]
    assert len(stretchers) >= 6

    # Summary2D có đủ thông tin tổng hợp
    assert compiled.summary_2d.plan_2d["total_width"] == pytest.approx(3000.0)
    assert compiled.summary_2d.plan_2d["max_depth"] == pytest.approx(615.0)
    assert compiled.summary_2d.plan_2d["total_height"] == pytest.approx(2320.0)
    assert compiled.summary_2d.plan_2d["module_count"] == len(spec.modules)


# ---------------------------------------------------------------------------
# Test 3: Hồi chung 17mm, chân đế rỗng không xuyên hồi, độ dày ván & WPB khoang SINK
# ---------------------------------------------------------------------------
def test_kitchen_shared_partitions_hollow_plinth_and_wpb_sink() -> None:
    req = PresetCompileRequest(cabinet_type="kitchen", width=3000.0, depth=600.0, room_name="BEP")
    spec = build_kitchen_preset(req)
    compiled = compile_cabinet(spec)

    # 3a. ZERO cặp hồi đứng áp sát nhau (vách đôi 34mm) ở cả BASE và UPPER
    for tier_name, z_cond in [("BASE", lambda z: z < 1000.0), ("UPPER", lambda z: z >= 1000.0)]:
        sides = sorted(
            [
                p for p in compiled.parts
                if p.role in {"SIDE_LEFT", "SIDE_RIGHT"} and z_cond(p.origin.z)
            ],
            key=lambda p: p.origin.x,
        )
        assert len(sides) >= 4, f"Thiếu tấm hồi ở tầng {tier_name}"
        for i in range(len(sides) - 1):
            a = sides[i]
            b = sides[i + 1]
            # Khoảng cách từ mép phải tấm a đến mép trái tấm b phải > 100mm (không có cặp áp sát 0mm / vách đôi 34mm)
            gap_x = b.origin.x - (a.origin.x + a.size.w)
            assert gap_x > 100.0, (
                f"Phát hiện vách đôi ở tầng {tier_name}: {a.id} (x={a.origin.x}, w={a.size.w}) "
                f"áp sát {b.id} (x={b.origin.x}), gap={gap_x:.2f}mm"
            )

    # 3b. Mọi thanh PLINTH / PLINTH_BRACE không giao cắt bất kỳ tấm hồi nào
    base_sides = [
        p for p in compiled.parts
        if p.role in {"SIDE_LEFT", "SIDE_RIGHT"} and p.origin.z < 1000.0
    ]
    plinth_parts = [p for p in compiled.parts if p.role == "PLINTH"]
    assert any("PLINTH_BRACE" in p.id for p in plinth_parts)
    for pl in plinth_parts:
        for side in base_sides:
            assert not _aabb_overlap_3d(pl, side), f"{pl.id} xuyên qua tấm hồi {side.id}"

    # 3c. Khoang SINK dùng WPB_THUNG -> xuất ABF là 'Nhua WPB 17mm'
    sink_mod = next(m for m in spec.modules if m.tier == "BASE" and m.role == "SINK")
    sink_carcass_parts = [
        p for p in compiled.parts
        if p.module_id == sink_mod.id
        and p.role in {"SIDE_LEFT", "SIDE_RIGHT", "BOTTOM_PANEL", "TOP_STRETCHER_FRONT", "TOP_STRETCHER_BACK", "BACK_STRETCHER"}
    ]
    assert len(sink_carcass_parts) >= 5
    assert all(p.material_group == "WPB_THUNG" for p in sink_carcass_parts)

    payload = build_abf_export_payload(compiled, spec)
    sink_payload_boards = [
        p for p in payload["parts"]
        if p["module_id"] == sink_mod.id and p["material_group"] == "WPB_THUNG"
    ]
    assert len(sink_payload_boards) >= 5
    assert all(p["material_name"] == "Nhua WPB 17mm" and p["is_board"] is True for p in sink_payload_boards)

    # 3d. Mọi tấm is_board=True có độ dày min(w, d, h) thuộc {8.0, 17.0} (±0.15mm)
    for p in payload["parts"]:
        if p["is_board"]:
            sz = p["size"]
            min_dim = min(sz["w"], sz["d"], sz["h"])
            assert abs(min_dim - 8.0) <= 0.15 or abs(min_dim - 17.0) <= 0.15, (
                f"Tấm ván {p['id']} ({p['role']}) có min_dim={min_dim:.2f}mm không thuộc {{8.0, 17.0}}"
            )


# ---------------------------------------------------------------------------
# Test 4: ABF Export Payload & Pre-Flight Validator (0 lỗi)
# ---------------------------------------------------------------------------
def test_kitchen_abf_export_and_preflight_validator() -> None:
    req = PresetCompileRequest(cabinet_type="kitchen", width=3000.0, depth=600.0, room_name="BEP")
    spec = build_kitchen_preset(req)
    compiled = compile_cabinet(spec)

    payload = build_abf_export_payload(compiled, spec)
    errors = validate_abf_payload(payload)
    assert errors == [], f"ABF Pre-Flight Validator báo lỗi: {errors}"

    by_role = {p["role"]: p for p in payload["parts"]}
    assert by_role["COUNTERTOP"]["is_board"] is False
    assert by_role["COUNTERTOP"]["board_index"] is None
    assert by_role["COUNTERTOP"]["layer_tag"] == "6. Da mat bep"
    assert by_role["COUNTERTOP"]["material_name"] == "Da Mat Bep"

    assert by_role["BACKSPLASH"]["is_board"] is False
    assert by_role["BACKSPLASH"]["board_index"] is None
    assert by_role["BACKSPLASH"]["layer_tag"] == "6. Kinh op bep"
    assert by_role["BACKSPLASH"]["material_name"] == "Kinh Op Bep"

    handles = [p for p in payload["parts"] if p["role"] == "DOOR_HANDLE"]
    assert len(handles) > 0
    for h in handles:
        assert h["is_board"] is False
        assert h["board_index"] is None
        assert h["layer_tag"] == "9. Phu kien"
        assert h["material_name"] == "Inox Phu Kien"


# ---------------------------------------------------------------------------
# Test 5: L_SHAPE ném NotImplementedError & cảnh báo chiều cao máy rửa bát
# ---------------------------------------------------------------------------
def test_kitchen_l_shape_raises_not_implemented() -> None:
    l_spec = CabinetSpec(
        moc_cabinet_id="TB02_BEP_20261226",
        cabinet_type="kitchen",
        room_name="BEP",
        placement=PlacementSpec(
            shape="L_SHAPE",
            wall_polyline=[(0.0, 0.0), (2000.0, 0.0), (2000.0, 1800.0)],
            segments=[
                SegmentSpec(id="SEG_A", length=2000.0, base_depth=600.0, upper_depth=350.0),
                SegmentSpec(id="SEG_B", length=1800.0, base_depth=600.0, upper_depth=350.0),
            ],
        ),
        modules=[
            ModuleSpec(id="B1", segment_id="SEG_A", tier="BASE", role="SINK", width=800.0),
        ],
    )
    with pytest.raises(NotImplementedError):
        compile_cabinet(l_spec)


def test_kitchen_dishwasher_cavity_and_height_warning() -> None:
    spec = CabinetSpec(
        moc_cabinet_id="TB03_BEP_20261226",
        cabinet_type="kitchen",
        room_name="BEP",
        placement=PlacementSpec(
            shape="I_SHAPE",
            wall_polyline=[(0.0, 0.0), (2200.0, 0.0)],
            segments=[SegmentSpec(id="SEG_A", length=2200.0, base_depth=600.0, upper_depth=350.0)],
        ),
        modules=[
            ModuleSpec(id="B1", segment_id="SEG_A", tier="BASE", role="SINK", width=800.0),
            ModuleSpec(id="B2", segment_id="SEG_A", tier="BASE", role="DISHWASHER", width=600.0),
            ModuleSpec(id="B3", segment_id="SEG_A", tier="BASE", role="COOKTOP", width=800.0, drawer_count=2),
        ],
        overrides={"counter_height": 820.0},
    )
    compiled = compile_cabinet(spec)
    # Với counter_height=820, stone=20 -> clear_h = 800 < 815 -> phải có WARN
    assert compiled.audit_report.status == "WARN"
    assert any(it.code == "DISHWASHER_CLEAR_HEIGHT:B2" and it.level == "WARN" for it in compiled.audit_report.items)
    # Khoang DISHWASHER không tự sinh đáy/hậu/cánh/chân đế
    assert [p for p in compiled.parts if p.module_id == "B2"] == []
    # Khoang B3 sau DISHWASHER phải tự sinh SIDE_LEFT và không có vách đôi
    b3_sides = [p for p in compiled.parts if p.module_id == "B3" and p.role in {"SIDE_LEFT", "SIDE_RIGHT"}]
    assert len(b3_sides) == 2
    payload = build_abf_export_payload(compiled, spec)
    assert validate_abf_payload(payload) == []


# ---------------------------------------------------------------------------
# Test 6 (Task 24): API POST /preset/compile hỗ trợ kitchen & tương thích ngược wardrobe
# ---------------------------------------------------------------------------
def test_api_preset_compile_kitchen_and_wardrobe_backward_compat() -> None:
    client = TestClient(app)

    # 6a. Tủ bếp chữ I 3000mm
    resp_kitchen = client.post(
        "/preset/compile",
        json={
            "cabinet_type": "kitchen",
            "width": 3000,
            "depth": 600,
            "height": 2240,
            "room_name": "BEP",
        },
    )
    assert resp_kitchen.status_code == 200
    body_k = resp_kitchen.json()
    assert body_k["spec"]["cabinet_type"] == "kitchen"
    parts_k = body_k["compiled"]["parts"]
    roles_k = {p["role"] for p in parts_k}
    mats_k = {p["material_group"] for p in parts_k}
    assert {"COUNTERTOP", "BACKSPLASH", "TOP_FILLER", "PLINTH"}.issubset(roles_k)
    assert "WPB_THUNG" in mats_k

    # 6b. Mặc định (không truyền cabinet_type) vẫn trả wardrobe bình thường
    resp_wardrobe = client.post(
        "/preset/compile",
        json={
            "width": 2000,
            "depth": 600,
            "height": 2700,
            "room_name": "PN_MASTER",
        },
    )
    assert resp_wardrobe.status_code == 200
    body_w = resp_wardrobe.json()
    assert body_w["spec"]["cabinet_type"] == "wardrobe"
    assert len(body_w["compiled"]["parts"]) > 0


# ---------------------------------------------------------------------------
# Test 7 (Task 24): Đồng bộ tag & material bếp trong bridges/skp_export_script.rb
# ---------------------------------------------------------------------------
def test_ruby_skp_export_script_has_kitchen_tags_and_materials() -> None:
    rb_path = Path(__file__).resolve().parent.parent / "bridges" / "skp_export_script.rb"
    content = rb_path.read_text(encoding="utf-8")
    for token in (
        '"6. Da mat bep"',
        '"6. Kinh op bep"',
        '"Nhua WPB 17mm"',
        '"Da Mat Bep"',
        '"Kinh Op Bep"',
    ):
        assert token in content, f"Thiếu cấu hình {token} trong bridges/skp_export_script.rb"
