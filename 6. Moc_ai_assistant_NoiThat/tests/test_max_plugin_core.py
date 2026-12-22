"""Unit tests mock pymxs cho lõi max_plugin (appdata_codec, corona_materials, max_builder)."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from max_plugin.appdata_codec import (
    MOC_APPDATA_SLOT,
    check_sync_drift,
    decode_appdata,
    encode_appdata,
    ensure_unique_cabinet_root,
    load_node_appdata,
    save_node_appdata,
)
from max_plugin.max_builder import build_compiled_cabinet, read_box_input, validate_system_units

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class _Point3:
    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)

    def __repr__(self) -> str:
        return f"Point3({self.x}, {self.y}, {self.z})"


class _Units:
    def __init__(self, system_type: str = "#millimeters", system_scale: float = 1.0) -> None:
        self.SystemType = system_type
        self.SystemScale = system_scale


class _Color:
    def __init__(self, r: int, g: int, b: int) -> None:
        self.r = r
        self.g = g
        self.b = b


class _EulerAngles:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.x = x
        self.y = y
        self.z = z


class _Modifier:
    def __init__(self, mod_type: str, **kwargs: Any) -> None:
        self.mod_type = mod_type
        for k, v in kwargs.items():
            setattr(self, k, v)


class _Material:
    def __init__(self, mat_type: str, name: str) -> None:
        self.mat_type = mat_type
        self.name = name
        self.baseColor = None
        self.baseRoughness = None
        self.refractionAmount = None
        self.baseBumpTexmap = None


class _Node:
    def __init__(self, node_type: str, name: str = "", **kwargs: Any) -> None:
        self.node_type = node_type
        self.name = name
        self.pos = _Point3(0.0, 0.0, 0.0)
        self.scale = _Point3(1.0, 1.0, 1.0)
        self.rotation = _EulerAngles(0.0, 0.0, 0.0)
        self.rotation_x = 0.0
        self.rotation_y = 0.0
        self.rotation_z = 0.0
        self._parent: Optional[_Node] = None
        self.children: List[_Node] = []
        self.modifiers: List[_Modifier] = []
        self.material: Optional[_Material] = None
        self.splines: List[List[_Point3]] = []
        self.closed_splines: List[int] = []
        self.updated = False
        self.deleted = False
        self.appdata: Dict[int, str] = {}
        self.user_props: Dict[str, Any] = {}
        for k, v in kwargs.items():
            setattr(self, k, v)

    @property
    def parent(self) -> Optional[_Node]:
        return self._parent

    @parent.setter
    def parent(self, new_parent: Optional[_Node]) -> None:
        if self._parent is not None and self in self._parent.children:
            self._parent.children.remove(self)
        self._parent = new_parent
        if new_parent is not None and self not in new_parent.children:
            new_parent.children.append(self)


class _FakeInstanceMgr:
    def __init__(self) -> None:
        self.make_unique_calls: List[List[_Node]] = []

    def CanMakeObjectsUnique(self, nodes: List[_Node]) -> bool:
        return True

    def MakeObjectsUnique(self, nodes: List[_Node], mode: str = "individual") -> None:
        self.make_unique_calls.append(list(nodes))


class FakeRT:
    def __init__(self, fail_box_on_call: Optional[int] = None) -> None:
        self.units = _Units()
        self.objects: List[_Node] = []
        self.sceneMaterials: List[_Material] = []
        self.deleted_nodes: List[_Node] = []
        self.redraw_disabled_count = 0
        self.redraw_enabled_count = 0
        self.complete_redraw_count = 0
        self.proboolean_called = False
        self.fail_box_on_call = fail_box_on_call
        self._box_call_count = 0
        self.InstanceMgr = _FakeInstanceMgr()

    def name(self, value: str) -> str:
        return f"#{value}"

    def Point3(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> _Point3:
        return _Point3(x, y, z)

    def Color(self, r: int, g: int, b: int) -> _Color:
        return _Color(r, g, b)

    def EulerAngles(self, x: float, y: float, z: float) -> _EulerAngles:
        return _EulerAngles(x, y, z)

    def Dummy(self, name: str = "") -> _Node:
        node = _Node("Dummy", name=name)
        self.objects.append(node)
        return node

    def Box(self, name: str = "", width: float = 0.0, length: float = 0.0, height: float = 0.0) -> _Node:
        self._box_call_count += 1
        if self.fail_box_on_call is not None and self._box_call_count == self.fail_box_on_call:
            raise RuntimeError(f"Simulated Box crash on call #{self._box_call_count}")
        node = _Node("Box", name=name, width=width, length=length, height=height)
        self.objects.append(node)
        return node

    def SplineShape(self, name: str = "") -> _Node:
        node = _Node("SplineShape", name=name)
        self.objects.append(node)
        return node

    def addNewSpline(self, shape: _Node) -> int:
        shape.splines.append([])
        return len(shape.splines)

    def addKnot(self, shape: _Node, sp_idx: int, knot_type: str, seg_type: str, pt: _Point3) -> None:
        shape.splines[sp_idx - 1].append(pt)

    def close(self, shape: _Node, sp_idx: int) -> None:
        shape.closed_splines.append(sp_idx)

    def updateShape(self, shape: _Node) -> None:
        shape.updated = True

    def Extrude(self, amount: float = 0.0, capStart: bool = True, capEnd: bool = True) -> _Modifier:
        return _Modifier("Extrude", amount=amount, capStart=capStart, capEnd=capEnd)

    def Chamfer(self, amount: float = 0.8, smooth: bool = True, smoothThreshold: float = 30.0) -> _Modifier:
        return _Modifier("Chamfer", amount=amount, smooth=smooth, smoothThreshold=smoothThreshold)

    def ProBoolean(self, *args: Any, **kwargs: Any) -> Any:
        self.proboolean_called = True
        raise AssertionError("Cấm sử dụng ProBoolean!")

    def addModifier(self, node: _Node, mod: _Modifier) -> None:
        node.modifiers.append(mod)

    def CoronaPhysicalMtl(self, name: str = "") -> _Material:
        return _Material("CoronaPhysicalMtl", name=name)

    def CoronaRoundEdgesTex(self, radius: float = 1.5) -> Dict[str, Any]:
        return {"type": "CoronaRoundEdgesTex", "radius": radius}

    def setAppData(self, node: _Node, slot: int, value: str) -> None:
        node.appdata[slot] = value

    def getAppData(self, node: _Node, slot: int) -> Optional[str]:
        return node.appdata.get(slot)

    def setUserProp(self, node: _Node, key: str, value: Any) -> None:
        node.user_props[key] = value

    def getUserProp(self, node: _Node, key: str) -> Any:
        return node.user_props.get(key)

    def isValidNode(self, node: _Node) -> bool:
        return not node.deleted

    def delete(self, node: _Node) -> None:
        node.deleted = True
        self.deleted_nodes.append(node)
        if node in self.objects:
            self.objects.remove(node)

    def disableSceneRedraw(self) -> None:
        self.redraw_disabled_count += 1

    def enableSceneRedraw(self) -> None:
        self.redraw_enabled_count += 1

    def completeRedraw(self) -> None:
        self.complete_redraw_count += 1


def _load_golden_wardrobe() -> Dict[str, Any]:
    return json.loads((FIXTURES_DIR / "golden_ir_wardrobe.json").read_text(encoding="utf-8"))


# 1. AppData Codec
def test_appdata_codec_roundtrip_and_errors() -> None:
    payload = {
        "moc_cabinet_id": "TA01_PN_MASTER_20261217",
        "note": "Tủ áo kịch trần gỗ MDF chống ẩm — bo góc mềm",
        "dims": [800.125, 600.5, 2070.75],
    }
    encoded = encode_appdata(payload)
    assert isinstance(encoded, str) and len(encoded) > 0
    assert encoded.isascii()

    decoded = decode_appdata(encoded)
    assert decoded == payload

    for bad in ("", "   ", "not-valid-base64!!!", "AAAA"):
        with pytest.raises(ValueError):
            decode_appdata(bad)


# 2. Chống trùng ID & Sync Drift Guard
def test_ensure_unique_cabinet_root_and_sync_drift() -> None:
    rt = FakeRT()
    golden = _load_golden_wardrobe()
    build_compiled_cabinet(rt, golden["compiled"], spec=golden["spec"], undo_ctx_factory=lambda _: contextlib.nullcontext())

    moc_root = next(n for n in rt.objects if n.name.startswith("MOC_ROOT_"))
    original_id = golden["compiled"]["moc_cabinet_id"]

    # Trước khi trùng ID -> Drift Guard OK
    drift_ok = check_sync_drift(rt, moc_root, golden["compiled"]["parts"])
    assert drift_ok["ok"] is True
    assert drift_ok["scale_ok"] is True
    assert drift_ok["drifted_parts"] == []

    # Phát hiện trùng ID -> cấp _COPY1 và cập nhật AppData + InstanceMgr
    final_id, changed = ensure_unique_cabinet_root(rt, moc_root, existing_ids={original_id})
    assert changed is True
    assert final_id == f"{original_id}_COPY1"
    assert moc_root.name == f"MOC_ROOT_{final_id}"
    reloaded = load_node_appdata(rt, moc_root)
    assert reloaded is not None
    assert reloaded["compiled"]["moc_cabinet_id"] == final_id
    assert len(rt.InstanceMgr.make_unique_calls) >= 1

    # Sync Drift Guard phát hiện node con lệch > 1.0mm
    part_node = next(n for n in moc_root.children if n.name == "P_M1_LOWER")
    part_node.pos.x += 5.0
    drift_pos = check_sync_drift(rt, moc_root, golden["compiled"]["parts"])
    assert drift_pos["ok"] is False
    assert drift_pos["scale_ok"] is True
    assert len(drift_pos["drifted_parts"]) == 1
    assert drift_pos["drifted_parts"][0]["part_id"] == "P_M1_LOWER"
    assert drift_pos["drifted_parts"][0]["delta_mm"] == pytest.approx(5.0, abs=1e-3)

    # Sync Drift Guard phát hiện scale != [1,1,1]
    moc_root.scale = _Point3(1.0, 1.05, 1.0)
    drift_scale = check_sync_drift(rt, moc_root, golden["compiled"]["parts"])
    assert drift_scale["ok"] is False
    assert drift_scale["scale_ok"] is False


# 3. read_box_input & System Units
def test_read_box_input_and_system_units_guards() -> None:
    rt = FakeRT()
    box = _Node(
        "Box",
        name="INPUT_BOX",
        width=2400.0,
        length=600.0,
        height=2700.0,
        scale=_Point3(1.0, 1.0, 1.0),
        min=_Point3(100.0, 200.0, 50.0),
        rotation_z=0.0,
    )
    info = read_box_input(rt, box)
    assert info["width"] == pytest.approx(2400.0)
    assert info["depth"] == pytest.approx(600.0)
    assert info["height"] == pytest.approx(2700.0)
    assert info["base_z"] == pytest.approx(50.0)
    assert info["world_transform"] == {"x": 100.0, "y": 200.0, "z": 50.0, "rotation_z": 0.0}

    # Chặn negative scale (mirror)
    box.scale = _Point3(-1.0, 1.0, 1.0)
    with pytest.raises(ValueError, match="negative scale"):
        read_box_input(rt, box)

    # Chặn SystemType sai
    box.scale = _Point3(1.0, 1.0, 1.0)
    rt.units = _Units(system_type="#centimeters", system_scale=1.0)
    with pytest.raises(ValueError, match="System Unit"):
        validate_system_units(rt)

    # Chặn SystemScale sai
    rt.units = _Units(system_type="#millimeters", system_scale=2.0)
    with pytest.raises(ValueError, match="System Unit"):
        validate_system_units(rt)


# 4. Build từ golden_ir_wardrobe.json
def test_build_compiled_cabinet_golden_wardrobe() -> None:
    rt = FakeRT()
    golden = _load_golden_wardrobe()
    undo_labels: List[str] = []

    def fake_undo(label: str) -> Any:
        undo_labels.append(label)
        return contextlib.nullcontext()

    result = build_compiled_cabinet(rt, golden["compiled"], spec=golden["spec"], undo_ctx_factory=fake_undo)
    assert result["moc_cabinet_id"] == "TA01_PN_MASTER_20261217"
    assert result["root_name"] == "MOC_ROOT_TA01_PN_MASTER_20261217"
    assert result["part_count"] == 8
    assert undo_labels == ["MOC_Build"]
    assert rt.redraw_disabled_count == 1
    assert rt.redraw_enabled_count == 1

    moc_root = next(n for n in rt.objects if n.name == "MOC_ROOT_TA01_PN_MASTER_20261217")
    assert moc_root.node_type == "Dummy"
    assert len(moc_root.children) == 8

    # Kiểm tra quy đổi MIN_CORNER cho P_M1_LOWER: origin=(30,0,80), size=(800,600,2070) -> (430, 300, 80)
    p_m1 = next(n for n in moc_root.children if n.name == "P_M1_LOWER")
    assert p_m1.parent is moc_root
    assert p_m1.pos.x == pytest.approx(430.0)
    assert p_m1.pos.y == pytest.approx(300.0)
    assert p_m1.pos.z == pytest.approx(80.0)
    assert any(m.mod_type == "Chamfer" and m.smooth is True for m in p_m1.modifiers)

    # Vật liệu Corona được cache tái sử dụng
    mat_names = [m.name for m in rt.sceneMaterials]
    assert mat_names.count("MOC_MAT_MDF_THUNG") == 1
    assert mat_names.count("MOC_MAT_MDF_CANH") == 1

    # AppData slot 73001 đọc lại khớp compiled
    assert MOC_APPDATA_SLOT in moc_root.appdata
    reloaded = load_node_appdata(rt, moc_root)
    assert reloaded is not None
    assert reloaded["compiled"] == golden["compiled"]


# 5. Build EXTRUDED_POLY (có holes_2d)
def test_build_extruded_poly_with_holes_no_chamfer_no_proboolean() -> None:
    rt = FakeRT()
    compiled = {
        "moc_cabinet_id": "TB01_STONE_TEST",
        "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
        "parts": [
            {
                "id": "P_STONE_TOP",
                "module_id": None,
                "group": "TB01_DA_OP",
                "role": "COUNTERTOP",
                "material_group": "DA_OP",
                "geom_type": "EXTRUDED_POLY",
                "origin": {"x": 0.0, "y": 0.0, "z": 800.0},
                "size": {"w": 1800.0, "d": 615.0, "h": 20.0},
                "extrude_plane": "XY",
                "outer_2d": [[0.0, 0.0], [1800.0, 0.0], [1800.0, 615.0], [0.0, 615.0]],
                "holes_2d": [[[300.0, 70.0], [800.0, 70.0], [800.0, 470.0], [300.0, 470.0]]],
                "thickness": 20.0,
                "rotation_z": 0.0,
            }
        ],
    }

    result = build_compiled_cabinet(rt, compiled, undo_ctx_factory=lambda _: contextlib.nullcontext())
    assert result["part_count"] == 1
    assert rt.proboolean_called is False

    moc_root = next(n for n in rt.objects if n.name == "MOC_ROOT_TB01_STONE_TEST")
    stone = moc_root.children[0]
    assert stone.node_type == "SplineShape"
    assert len(stone.splines) == 2
    assert stone.updated is True
    assert any(m.mod_type == "Extrude" and m.amount == pytest.approx(20.0) for m in stone.modifiers)
    assert not any(m.mod_type == "Chamfer" for m in stone.modifiers)
    assert stone.material is not None
    assert stone.material.name == "MOC_MAT_DA_OP"
    assert stone.material.baseBumpTexmap is not None


# 6. An toàn Rollback khi crash giữa chừng
def test_build_compiled_cabinet_rollback_on_crash() -> None:
    rt = FakeRT(fail_box_on_call=3)
    golden = _load_golden_wardrobe()

    with pytest.raises(RuntimeError, match="Simulated Box crash on call #3"):
        build_compiled_cabinet(
            rt,
            golden["compiled"],
            spec=golden["spec"],
            undo_ctx_factory=lambda _: contextlib.nullcontext(),
        )

    assert len(rt.objects) == 0
    assert len(rt.deleted_nodes) == 3  # MOC_ROOT + 2 part đầu
    deleted_names = {n.name for n in rt.deleted_nodes}
    assert "MOC_ROOT_TA01_PN_MASTER_20261217" in deleted_names
    assert "P_LEFT_FILLER" in deleted_names
    assert "P_M1_LOWER" in deleted_names
    assert rt.redraw_disabled_count == 1
    assert rt.redraw_enabled_count == 1
