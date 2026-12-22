"""Kiểm thử tự động thuật toán Smart Resize (9-Slice / Multi-Slice) & tích hợp plugin 3ds Max."""

from __future__ import annotations

import contextlib
from typing import Any, Dict, List, Tuple

import pytest

from max_plugin import launcher
from max_plugin.smart_resize import (
    compute_slice_planes,
    is_rigid_detail_node,
    measure_nodes_bbox,
    shift_coord_by_slices,
    smart_resize_nodes,
)


# ---------------------------------------------------------------------------
# Fake 3ds Max Runtime & PolyOp cho kiểm thử không cần mở 3ds Max
# ---------------------------------------------------------------------------
class _FakePoint3:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)


class _FakeUnits:
    SystemType = "#millimeters"
    SystemScale = 1.0


class _FakeUvwMap:
    def __init__(self, maptype: int, length: float, width: float, height: float) -> None:
        self.maptype = maptype
        self.length = float(length)
        self.width = float(width)
        self.height = float(height)


class _FakeMeshNode:
    def __init__(
        self,
        name: str,
        verts: List[Tuple[float, float, float]],
        pos: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        class_name: str = "Box",
        is_dummy: bool = False,
        is_group_head: bool = False,
    ) -> None:
        self.name = name
        self.verts: List[_FakePoint3] = [_FakePoint3(*v) for v in verts]
        self.pos = _FakePoint3(*pos)
        self.class_name = class_name
        self.is_editable_poly = class_name.lower() == "editable_poly"
        self.is_dummy = is_dummy
        self.is_group_head = is_group_head
        self.modifiers: List[Any] = []

    @property
    def min(self) -> _FakePoint3:
        if not self.verts:
            return _FakePoint3(self.pos.x, self.pos.y, self.pos.z)
        return _FakePoint3(
            min(v.x for v in self.verts),
            min(v.y for v in self.verts),
            min(v.z for v in self.verts),
        )

    @property
    def max(self) -> _FakePoint3:
        if not self.verts:
            return _FakePoint3(self.pos.x, self.pos.y, self.pos.z)
        return _FakePoint3(
            max(v.x for v in self.verts),
            max(v.y for v in self.verts),
            max(v.z for v in self.verts),
        )


class _FakePolyOp:
    def __init__(self) -> None:
        self.set_vert_calls: List[Tuple[str, int, Tuple[float, float, float]]] = []

    def getNumVerts(self, node: _FakeMeshNode) -> int:
        return len(node.verts)

    def getVert(self, node: _FakeMeshNode, vi: int) -> _FakePoint3:
        return node.verts[vi - 1]

    def setVert(self, node: _FakeMeshNode, vi: int, pt: _FakePoint3) -> None:
        node.verts[vi - 1] = _FakePoint3(pt.x, pt.y, pt.z)
        self.set_vert_calls.append((node.name, vi, (pt.x, pt.y, pt.z)))


class _FakeRT:
    def __init__(self) -> None:
        self.units = _FakeUnits()
        self.polyop = _FakePolyOp()
        self.disable_redraw_count = 0
        self.enable_redraw_count = 0
        self.complete_redraw_count = 0
        self.converted_to_poly: List[str] = []

    def Point3(self, x: float, y: float, z: float) -> _FakePoint3:
        return _FakePoint3(x, y, z)

    def Uvwmap(self, maptype: int = 4, length: float = 1000.0, width: float = 1000.0, height: float = 1000.0) -> _FakeUvwMap:
        return _FakeUvwMap(maptype=maptype, length=length, width=width, height=height)

    def addModifier(self, node: _FakeMeshNode, modifier: Any) -> None:
        node.modifiers.append(modifier)

    def classOf(self, node: _FakeMeshNode) -> str:
        return node.class_name

    def isGroupHead(self, node: _FakeMeshNode) -> bool:
        return node.is_group_head

    def convertToPoly(self, node: _FakeMeshNode) -> None:
        node.class_name = "Editable_Poly"
        node.is_editable_poly = True
        self.converted_to_poly.append(node.name)

    def disableSceneRedraw(self) -> None:
        self.disable_redraw_count += 1

    def enableSceneRedraw(self) -> None:
        self.enable_redraw_count += 1

    def completeRedraw(self) -> None:
        self.complete_redraw_count += 1


# ---------------------------------------------------------------------------
# 1. Bảo toàn 100% tiết diện phào chỉ biên khi giãn vách
# ---------------------------------------------------------------------------
def test_slice_planes_and_molding_preservation() -> None:
    planes = compute_slice_planes(0.0, 2400.0, slice_count=1, margin_ratio=0.15)
    assert planes == [pytest.approx(1200.0)]

    delta = 700.0  # 2400mm -> 3100mm
    left_molding_xs = [0.0, 20.0, 45.0, 60.0]
    right_molding_xs = [2340.0, 2360.0, 2385.0, 2400.0]

    new_left = [shift_coord_by_slices(x, delta, planes) for x in left_molding_xs]
    new_right = [shift_coord_by_slices(x, delta, planes) for x in right_molding_xs]

    assert new_right[-1] - new_left[0] == pytest.approx(3100.0)
    assert new_left[-1] - new_left[0] == pytest.approx(60.0)
    assert new_right[-1] - new_right[0] == pytest.approx(60.0)


# ---------------------------------------------------------------------------
# 2. Giãn đều 3 khoang tủ áo (slices_x=3) và giữ nguyên vách hồi 17mm
# ---------------------------------------------------------------------------
def test_multi_slice_wardrobe_3_bays() -> None:
    planes = compute_slice_planes(0.0, 2400.0, slice_count=3, margin_ratio=0.15)
    assert len(planes) == 3

    delta = 600.0  # 2400mm -> 3000mm (mỗi khoang +200mm)
    left_side = (0.0, 17.0)
    divider_1 = (791.5, 808.5)
    divider_2 = (1591.5, 1608.5)
    right_side = (2383.0, 2400.0)

    def shift_pair(pair: Tuple[float, float]) -> Tuple[float, float]:
        return (
            shift_coord_by_slices(pair[0], delta, planes),
            shift_coord_by_slices(pair[1], delta, planes),
        )

    n_left = shift_pair(left_side)
    n_div1 = shift_pair(divider_1)
    n_div2 = shift_pair(divider_2)
    n_right = shift_pair(right_side)

    # Tổng rộng mới = 3000mm
    assert n_right[1] - n_left[0] == pytest.approx(3000.0)

    # Vách hồi biên và vách ngăn giữa giữ nguyên 17.0mm
    assert n_left[1] - n_left[0] == pytest.approx(17.0)
    assert n_div1[1] - n_div1[0] == pytest.approx(17.0)
    assert n_div2[1] - n_div2[0] == pytest.approx(17.0)
    assert n_right[1] - n_right[0] == pytest.approx(17.0)

    # Mỗi khoang giãn đều đúng +200mm
    old_bay1 = divider_1[0] - left_side[1]
    old_bay2 = divider_2[0] - divider_1[1]
    old_bay3 = right_side[0] - divider_2[1]

    new_bay1 = n_div1[0] - n_left[1]
    new_bay2 = n_div2[0] - n_div1[1]
    new_bay3 = n_right[0] - n_div2[1]

    assert new_bay1 - old_bay1 == pytest.approx(200.0)
    assert new_bay2 - old_bay2 == pytest.approx(200.0)
    assert new_bay3 - old_bay3 == pytest.approx(200.0)


# ---------------------------------------------------------------------------
# 3. Nhận diện phụ kiện/hoa văn nhỏ và chỉ dịch chuyển nguyên khối (không setVert)
# ---------------------------------------------------------------------------
def test_rigid_node_detection_and_translation_only() -> None:
    group_size = (2400.0, 600.0, 2600.0)
    assert is_rigid_detail_node("TayNam_01", (20.0, 30.0, 180.0), group_size) is True
    assert is_rigid_detail_node("HoaVan_Goc", (120.0, 20.0, 120.0), group_size) is True
    assert is_rigid_detail_node("Door_Handle", (18.0, 35.0, 220.0), group_size) is True
    assert is_rigid_detail_node("Small_Accent_01", (50.0, 40.0, 50.0), group_size) is True
    assert is_rigid_detail_node("Panel_Canh_Trai", (600.0, 18.0, 2400.0), group_size) is False

    rt = _FakeRT()
    body = _FakeMeshNode(
        name="Wardrobe_Body",
        verts=[
            (0.0, 0.0, 0.0),
            (2400.0, 0.0, 0.0),
            (0.0, 600.0, 2600.0),
            (2400.0, 600.0, 2600.0),
        ],
    )
    # Tay nắm nằm bên phải mặt cắt giữa (X=1200) -> phải dịch +400mm theo X
    handle = _FakeMeshNode(
        name="TayNam_01",
        verts=[
            (2200.0, 580.0, 1000.0),
            (2220.0, 600.0, 1180.0),
        ],
        pos=(2210.0, 590.0, 1090.0),
    )

    result = smart_resize_nodes(
        rt=rt,
        nodes=[body, handle],
        target_w=2800.0,
        target_d=600.0,
        target_h=2600.0,
        protect_rigid=True,
        auto_uvw=False,
    )

    assert result["rigid_nodes_moved"] == 1
    assert result["meshes_processed"] == 1
    assert handle.pos.x == pytest.approx(2610.0)
    assert handle.pos.y == pytest.approx(590.0)
    assert handle.pos.z == pytest.approx(1090.0)
    # Không được gọi polyop.setVert trên node tay nắm cứng
    assert all(call[0] != "TayNam_01" for call in rt.polyop.set_vert_calls)


# ---------------------------------------------------------------------------
# 4. Kiểm tra đầy đủ polyop.setVert, Box UVW Map, undo và enableSceneRedraw
# ---------------------------------------------------------------------------
def test_smart_resize_nodes_polyop_uvw_and_redraw() -> None:
    rt = _FakeRT()
    undo_labels: List[str] = []

    @contextlib.contextmanager
    def fake_undo(label: str) -> Any:
        undo_labels.append(label)
        yield

    dummy_root = _FakeMeshNode(
        name="Group_Root",
        verts=[(0.0, 0.0, 0.0), (2000.0, 600.0, 2400.0)],
        class_name="Dummy",
        is_dummy=True,
    )
    panel = _FakeMeshNode(
        name="Vach_Phao_Chi",
        verts=[
            (0.0, 0.0, 0.0),
            (60.0, 0.0, 0.0),
            (1940.0, 600.0, 2400.0),
            (2000.0, 600.0, 2400.0),
        ],
        class_name="Box",
    )
    ornament = _FakeMeshNode(
        name="HoaVan_Goc",
        verts=[(1900.0, 580.0, 2300.0), (1960.0, 600.0, 2360.0)],
        pos=(1930.0, 590.0, 2330.0),
    )

    bbox_before = measure_nodes_bbox([dummy_root, panel, ornament])
    assert bbox_before["width"] == pytest.approx(2000.0)

    res = smart_resize_nodes(
        rt=rt,
        nodes=[dummy_root, panel, ornament],
        target_w=2500.0,
        target_d=650.0,
        target_h=2700.0,
        slices_x=1,
        slices_y=1,
        slices_z=1,
        protect_rigid=True,
        auto_uvw=True,
        uvw_tile_mm=1000.0,
        undo_ctx_factory=fake_undo,
    )

    assert undo_labels == ["MOC_SmartResize"]
    assert rt.disable_redraw_count == 1
    assert rt.enable_redraw_count == 1
    assert rt.complete_redraw_count == 1
    assert "Vach_Phao_Chi" in rt.converted_to_poly

    assert res["old_size"] == (pytest.approx(2000.0), pytest.approx(600.0), pytest.approx(2400.0))
    assert res["new_size"] == (pytest.approx(2500.0), pytest.approx(650.0), pytest.approx(2700.0))
    assert res["meshes_processed"] == 1
    assert res["rigid_nodes_moved"] == 1
    assert res["vertices_moved"] == 2

    # Kiểm tra tọa độ đỉnh sau khi dời: phào trái giữ nguyên, phào phải dịch (+500, +50, +300)
    assert panel.verts[0].x == pytest.approx(0.0)
    assert panel.verts[1].x == pytest.approx(60.0)
    assert panel.verts[2].x == pytest.approx(2440.0)
    assert panel.verts[3].x == pytest.approx(2500.0)
    assert panel.verts[3].y == pytest.approx(650.0)
    assert panel.verts[3].z == pytest.approx(2700.0)

    # Kiểm tra tự gắn Box UVW Map (maptype=4, 1000mm)
    assert len(panel.modifiers) == 1
    uvw = panel.modifiers[0]
    assert uvw.maptype == 4
    assert uvw.length == pytest.approx(1000.0)
    assert uvw.width == pytest.approx(1000.0)
    assert uvw.height == pytest.approx(1000.0)


# ---------------------------------------------------------------------------
# 5. Kiểm tra Hot-Reload trong launcher.py
# ---------------------------------------------------------------------------
def test_launcher_reloads_smart_resize() -> None:
    order = launcher._RELOAD_ORDER
    assert "max_plugin.smart_resize" in order
    assert "max_plugin.max_builder" in order
    assert "max_plugin.panel_ui" in order
    assert order.index("max_plugin.max_builder") < order.index("max_plugin.smart_resize")
    assert order.index("max_plugin.smart_resize") < order.index("max_plugin.panel_ui")
