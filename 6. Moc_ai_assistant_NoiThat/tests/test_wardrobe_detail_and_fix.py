"""Kiểm thử Task 05: Kết cấu ván tủ áo chi tiết 3ds Max, khử loang bóng Chamfer, Layer & xoay."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec
from max_plugin.corona_materials import apply_chamfer_for_box, get_or_create_material
from max_plugin.max_builder import build_compiled_cabinet, read_box_input

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class _Point3:
    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)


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
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)


class _Quat:
    def __init__(self, euler_z: float) -> None:
        self.euler_z = float(euler_z)


class _Modifier:
    def __init__(self, mod_type: str, **kwargs: Any) -> None:
        self.mod_type = mod_type
        for k, v in kwargs.items():
            setattr(self, k, v)


class _CoronaMaterial:
    def __init__(self, name: str) -> None:
        self.name = name
        self.baseColor = None
        self.baseRoughness = None
        self.baseMetalness = None
        self.refractionLevel = None
        self.refractionIor = None
        self.baseBumpTexmap = None


class _StandardMaterial:
    def __init__(self, name: str) -> None:
        self.name = name
        self.diffuse = None
        self.roughness = None
        self.metalness = None
        self.opacity = None


class _Layer:
    def __init__(self, name: str) -> None:
        self.name = name
        self.nodes: List[Any] = []

    def addNode(self, node: Any) -> None:
        if node not in self.nodes:
            self.nodes.append(node)


class _LayerManager:
    def __init__(self) -> None:
        self.layers: Dict[str, _Layer] = {}

    def getLayerFromName(self, name: str) -> Optional[_Layer]:
        return self.layers.get(name)

    def newLayerFromName(self, name: str) -> _Layer:
        layer = _Layer(name)
        self.layers[name] = layer
        return layer


class _TrackedNode:
    def __init__(self, node_type: str, name: str = "", **kwargs: Any) -> None:
        self.node_type = node_type
        self.name = name
        self.set_order: List[str] = []
        self._pos = _Point3(0.0, 0.0, 0.0)
        self._rotation: Any = _EulerAngles(0.0, 0.0, 0.0)
        self.scale = _Point3(1.0, 1.0, 1.0)
        self.rotation_x = 0.0
        self.rotation_y = 0.0
        self.rotation_z = 0.0
        self._parent: Optional["_TrackedNode"] = None
        self.children: List["_TrackedNode"] = []
        self.modifiers: List[_Modifier] = []
        self.material: Any = None
        self.deleted = False
        self.appdata: Dict[int, str] = {}
        self.user_props: Dict[str, Any] = {}
        for k, v in kwargs.items():
            setattr(self, k, v)

    @property
    def pos(self) -> _Point3:
        return self._pos

    @pos.setter
    def pos(self, value: _Point3) -> None:
        self.set_order.append("pos")
        self._pos = value

    @property
    def rotation(self) -> Any:
        return self._rotation

    @rotation.setter
    def rotation(self, value: Any) -> None:
        self.set_order.append("rotation")
        self._rotation = value

    @property
    def parent(self) -> Optional["_TrackedNode"]:
        return self._parent

    @parent.setter
    def parent(self, new_parent: Optional["_TrackedNode"]) -> None:
        if self._parent is not None and self in self._parent.children:
            self._parent.children.remove(self)
        self._parent = new_parent
        if new_parent is not None and self not in new_parent.children:
            new_parent.children.append(self)


class _DetailedFakeRT:
    def __init__(self, use_standard_mat: bool = False) -> None:
        self.units = _Units()
        self.objects: List[_TrackedNode] = []
        self.sceneMaterials: List[Any] = []
        self.deleted_nodes: List[_TrackedNode] = []
        self.LayerManager = _LayerManager()
        self._use_standard_mat = use_standard_mat
        if not use_standard_mat:
            self.CoronaPhysicalMtl = self._create_corona_mtl
        else:
            self.Standardmaterial = self._create_standard_mtl

    def _create_corona_mtl(self, name: str = "") -> _CoronaMaterial:
        return _CoronaMaterial(name=name)

    def _create_standard_mtl(self, name: str = "") -> _StandardMaterial:
        return _StandardMaterial(name=name)

    def Point3(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> _Point3:
        return _Point3(x, y, z)

    def Color(self, r: int, g: int, b: int) -> _Color:
        return _Color(r, g, b)

    def EulerAngles(self, x: float, y: float, z: float) -> _EulerAngles:
        return _EulerAngles(x, y, z)

    def quatToEuler(self, q: Any) -> _EulerAngles:
        if isinstance(q, _Quat):
            return _EulerAngles(0.0, 0.0, q.euler_z)
        return _EulerAngles(0.0, 0.0, getattr(q, "z", 0.0))

    def Dummy(self, name: str = "") -> _TrackedNode:
        node = _TrackedNode("Dummy", name=name)
        self.objects.append(node)
        return node

    def Box(self, name: str = "", width: float = 0.0, length: float = 0.0, height: float = 0.0) -> _TrackedNode:
        node = _TrackedNode("Box", name=name, width=width, length=length, height=height)
        self.objects.append(node)
        return node

    def Chamfer(self, amount: float = 0.8, segments: int = 2, smooth: bool = False) -> _Modifier:
        return _Modifier("Chamfer", amount=amount, segments=segments, smooth=smooth)

    def Smooth(self, autosmooth: bool = True, threshold: float = 30.0) -> _Modifier:
        return _Modifier("Smooth", autosmooth=autosmooth, threshold=threshold)

    def addModifier(self, node: _TrackedNode, mod: _Modifier) -> None:
        node.modifiers.append(mod)

    def setAppData(self, node: _TrackedNode, slot: int, value: str) -> None:
        node.appdata[slot] = value

    def getAppData(self, node: _TrackedNode, slot: int) -> Optional[str]:
        return node.appdata.get(slot)

    def setUserProp(self, node: _TrackedNode, key: str, value: Any) -> None:
        node.user_props[key] = value

    def isValidNode(self, node: _TrackedNode) -> bool:
        return not node.deleted

    def delete(self, node: _TrackedNode) -> None:
        node.deleted = True
        self.deleted_nodes.append(node)
        if node in self.objects:
            self.objects.remove(node)

    def disableSceneRedraw(self) -> None:
        pass

    def enableSceneRedraw(self) -> None:
        pass

    def completeRedraw(self) -> None:
        pass


def _load_golden() -> Dict[str, Any]:
    return json.loads((FIXTURES_DIR / "golden_ir_wardrobe.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 1. Kết cấu ván tủ áo chi tiết (compile_cabinet)
# ---------------------------------------------------------------------------
def test_wardrobe_detail_parts_from_golden_spec() -> None:
    raw = _load_golden()
    spec = CabinetSpec.model_validate(raw["spec"])
    compiled = compile_cabinet(spec)

    assert compiled.audit_report.status == "OK"

    detail_parts = [p for p in compiled.parts if p.max_only]
    assert len(detail_parts) > 30

    # Toàn bộ part chi tiết có max_only=True, skp_export=False, kích thước dương, MIN_CORNER
    for p in detail_parts:
        assert p.max_only is True
        assert p.skp_export is False
        assert p.pivot_mode == "MIN_CORNER"
        assert p.size.w > 0.0 and p.size.d > 0.0 and p.size.h > 0.0

    by_id = {p.id: p for p in detail_parts}

    # Ván thùng 17mm (hồi trái/phải, đáy, nóc) & hậu 9mm lùi 10mm cho M1 khoang dưới
    assert by_id["P_M1_LOW_SIDE_L"].size.w == pytest.approx(17.0)
    assert by_id["P_M1_LOW_SIDE_R"].size.w == pytest.approx(17.0)
    assert by_id["P_M1_LOW_BOTTOM"].size.h == pytest.approx(17.0)
    assert by_id["P_M1_LOW_TOP"].size.h == pytest.approx(17.0)
    back_m1 = by_id["P_M1_LOW_BACK"]
    assert back_m1.size.d == pytest.approx(9.0)
    assert back_m1.origin.y == pytest.approx(10.0)

    # Cánh mở gỗ M1 dày 17mm, khe hở đúng 2.0mm
    d1 = by_id["P_M1_LOW_DOOR_1"]
    d2 = by_id["P_M1_LOW_DOOR_2"]
    assert d1.size.d == pytest.approx(17.0)
    assert d2.size.d == pytest.approx(17.0)
    assert d2.origin.x - (d1.origin.x + d1.size.w) == pytest.approx(2.0)

    # Ngăn kéo rời từng hộc: M2 có 2 hộc, M3 có 3 hộc
    m2_drws = [p for p in detail_parts if p.module_id == "M2" and p.role == "INNER_DRAWER_BOX"]
    m3_drws = [p for p in detail_parts if p.module_id == "M3" and p.role == "INNER_DRAWER_BOX"]
    assert len(m2_drws) == 2
    assert len(m3_drws) == 3

    # Suốt treo INOX_PHU_KIEN
    rods = [p for p in detail_parts if p.role == "HANGING_ROD"]
    assert len(rods) >= 2
    assert all(r.material_group == "INOX_PHU_KIEN" for r in rods)

    # Cánh kính M2: mỗi cánh có 4 thanh NHOM_KHUNG + 1 tấm CANH_KINH dày 5.0mm (2 cánh = 8 + 2)
    m2_frames = [
        p
        for p in detail_parts
        if p.module_id == "M2" and p.role == "DOOR_GLASS_FRAME" and p.material_group == "NHOM_KHUNG"
    ]
    m2_panes = [p for p in detail_parts if p.module_id == "M2" and p.material_group == "CANH_KINH"]
    assert len(m2_frames) == 8
    assert len(m2_panes) == 2
    assert all(p.size.d == pytest.approx(5.0) for p in m2_panes)


# ---------------------------------------------------------------------------
# 2. Dựng chi tiết trong max_builder.py & Layer & replace_root
# ---------------------------------------------------------------------------
def test_max_builder_selects_detail_parts_assigns_layer_and_replaces_root() -> None:
    raw = _load_golden()
    spec = CabinetSpec.model_validate(raw["spec"])
    compiled_dict = compile_cabinet(spec).model_dump()

    rt = _DetailedFakeRT()
    res1 = build_compiled_cabinet(
        rt,
        compiled_dict,
        spec=raw["spec"],
        undo_ctx_factory=lambda _: contextlib.nullcontext(),
    )

    moc_root = next(n for n in rt.objects if n.name == res1["root_name"])
    child_names = {n.name for n in moc_root.children}

    # Không dựng khối đặc bao ngoài P_M1_LOWER / P_M2_DRAWERS
    assert "P_M1_LOWER" not in child_names
    assert "P_M2_LOWER" not in child_names
    assert "P_M2_DRAWERS" not in child_names

    # Dựng đúng các tấm ván chi tiết + chân + phào + nẹp
    assert "P_M1_LOW_SIDE_L" in child_names
    assert "P_M2_DRW_1" in child_names
    assert "P_M2_LOW_DOOR_1_GLASS" in child_names
    assert "P_PLINTH" in child_names
    assert "P_TOP_FILLER" in child_names
    assert "P_LEFT_FILLER" in child_names

    # Gán Layer MOC_TA01_PN_MASTER cho root và toàn bộ node con
    layer = rt.LayerManager.getLayerFromName("MOC_TA01_PN_MASTER")
    assert layer is not None
    assert moc_root in layer.nodes
    assert len(layer.nodes) == len(moc_root.children) + 1

    # Dựng lại với replace_root -> xóa sạch tủ cũ
    res2 = build_compiled_cabinet(
        rt,
        compiled_dict,
        spec=raw["spec"],
        undo_ctx_factory=lambda _: contextlib.nullcontext(),
        replace_root=moc_root,
    )
    assert moc_root.deleted is True
    assert res2["part_count"] == res1["part_count"]
    active_roots = [n for n in rt.objects if n.node_type == "Dummy"]
    assert len(active_roots) == 1


def test_max_builder_backward_compat_golden_without_max_only() -> None:
    raw = _load_golden()
    rt = _DetailedFakeRT()
    res = build_compiled_cabinet(
        rt,
        raw["compiled"],
        spec=raw["spec"],
        undo_ctx_factory=lambda _: contextlib.nullcontext(),
    )
    assert res["part_count"] == 8


# ---------------------------------------------------------------------------
# 3. Đọc góc xoay quatToEuler & thứ tự rotation trước pos
# ---------------------------------------------------------------------------
def test_read_box_input_quat_to_euler_and_rotation_before_pos() -> None:
    rt = _DetailedFakeRT()
    box = _TrackedNode(
        "Box",
        name="ROTATED_BOX",
        width=2000.0,
        length=600.0,
        height=2700.0,
        scale=_Point3(1.0, 1.0, 1.0),
        min=_Point3(500.0, 300.0, 0.0),
        rotation=_Quat(90.0),
    )
    info = read_box_input(rt, box)
    assert info["world_transform"]["rotation_z"] == pytest.approx(90.0)

    raw = _load_golden()
    compiled = json.loads(json.dumps(raw["compiled"]))
    compiled["world_transform"] = {"x": 500.0, "y": 300.0, "z": 0.0, "rotation_z": 90.0}

    build_compiled_cabinet(
        rt,
        compiled,
        spec=raw["spec"],
        undo_ctx_factory=lambda _: contextlib.nullcontext(),
    )
    moc_root = next(n for n in rt.objects if n.node_type == "Dummy")
    assert "rotation" in moc_root.set_order
    assert "pos" in moc_root.set_order
    assert moc_root.set_order.index("rotation") < moc_root.set_order.index("pos")


# ---------------------------------------------------------------------------
# 4. Khử loang bóng Chamfer & vật liệu mới (corona_materials.py)
# ---------------------------------------------------------------------------
def test_chamfer_smooth_fix_and_new_materials() -> None:
    rt = _DetailedFakeRT()
    box = rt.Box(name="TEST_BOARD", width=800.0, length=600.0, height=17.0)
    ok = apply_chamfer_for_box(rt, box, amount_mm=0.8)
    assert ok is True
    assert len(box.modifiers) == 2

    chamfer_mod, smooth_mod = box.modifiers
    assert chamfer_mod.mod_type == "Chamfer"
    assert chamfer_mod.smooth is False
    assert chamfer_mod.segments == 2
    assert chamfer_mod.amount == pytest.approx(0.8)

    assert smooth_mod.mod_type == "Smooth"
    assert smooth_mod.autosmooth is True
    assert smooth_mod.threshold == pytest.approx(30.0)

    mat_nhom = get_or_create_material(rt, "NHOM_KHUNG")
    mat_inox = get_or_create_material(rt, "INOX_PHU_KIEN")
    mat_kinh = get_or_create_material(rt, "CANH_KINH")
    assert mat_nhom.name == "MOC_MAT_NHOM_KHUNG"
    assert mat_nhom.baseMetalness == pytest.approx(0.85)
    assert mat_inox.name == "MOC_MAT_INOX_PHU_KIEN"
    assert mat_inox.baseMetalness == pytest.approx(0.90)
    assert mat_kinh.name == "MOC_MAT_CANH_KINH"
    assert mat_kinh.refractionLevel == pytest.approx(0.85)
    assert mat_kinh.refractionIor == pytest.approx(1.52)

    # Kiểm tra Standardmaterial fallback cho kính trong suốt
    rt_std = _DetailedFakeRT(use_standard_mat=True)
    mat_kinh_std = get_or_create_material(rt_std, "CANH_KINH")
    assert mat_kinh_std.opacity == pytest.approx(35.0)


# ---------------------------------------------------------------------------
# 5. Task 07: Khe móc ngăn kéo 25mm, tay nắm cánh tủ mở & hot-reload launcher
# ---------------------------------------------------------------------------
def test_inner_drawers_have_25mm_finger_pull_gap() -> None:
    raw = _load_golden()
    spec = CabinetSpec.model_validate(raw["spec"])
    compiled = compile_cabinet(spec)

    m3_drawers = sorted(
        [p for p in compiled.parts if p.module_id == "M3" and p.role == "INNER_DRAWER_BOX"],
        key=lambda p: p.origin.z,
    )
    assert len(m3_drawers) == 3

    for i in range(len(m3_drawers) - 1):
        gap = m3_drawers[i + 1].origin.z - (m3_drawers[i].origin.z + m3_drawers[i].size.h)
        assert gap == pytest.approx(25.0, abs=0.1)

    m3_cap = next(p for p in compiled.parts if p.id == "P_M3_DRW_TOP_SHELF")
    top_gap = m3_cap.origin.z - (m3_drawers[-1].origin.z + m3_drawers[-1].size.h)
    assert top_gap == pytest.approx(25.0, abs=0.1)


def test_hinged_doors_have_symmetric_handles() -> None:
    raw = _load_golden()
    spec = CabinetSpec.model_validate(raw["spec"])
    compiled = compile_cabinet(spec)

    d_outer = float(spec.placement.segments[0].base_depth)
    handles = [p for p in compiled.parts if p.role == "DOOR_HANDLE"]
    assert len(handles) > 0

    for h in handles:
        assert h.max_only is True
        assert h.skp_export is False
        assert h.material_group == "NHOM_KHUNG"
        assert h.origin.y == pytest.approx(d_outer)

    by_id = {p.id: p for p in compiled.parts}
    # M1 có 2 cánh mở: tay nắm đối xứng gần khe giữa 2 cánh
    h_l = by_id["P_M1_LOWER_HANDLE_1"]
    h_r = by_id["P_M1_LOWER_HANDLE_2"]
    d_l = by_id["P_M1_LOW_DOOR_1"]
    d_r = by_id["P_M1_LOW_DOOR_2"]
    assert (d_l.origin.x + d_l.size.w) - (h_l.origin.x + h_l.size.w) == pytest.approx(35.0)
    assert h_r.origin.x - d_r.origin.x == pytest.approx(35.0)

    # Cánh lùa SLIDING không gắn tay nắm nổi
    sliding_raw = json.loads(json.dumps(raw["spec"]))
    sliding_raw["style_preset"] = dict(sliding_raw.get("style_preset") or {})
    sliding_raw["style_preset"]["door_type"] = "SLIDING"
    for m in sliding_raw["modules"]:
        overrides = dict(m.get("module_overrides") or {})
        overrides["door_type"] = "SLIDING"
        m["module_overrides"] = overrides
    sliding_spec = CabinetSpec.model_validate(sliding_raw)
    sliding_compiled = compile_cabinet(sliding_spec)
    assert [p for p in sliding_compiled.parts if p.role == "DOOR_HANDLE"] == []


def test_launcher_supports_hot_reload() -> None:
    import max_plugin.launcher as launcher

    assert hasattr(launcher, "_reload_plugin_modules")
    # Gọi sạch không lỗi ngoài môi trường 3ds Max
    launcher._reload_plugin_modules()
