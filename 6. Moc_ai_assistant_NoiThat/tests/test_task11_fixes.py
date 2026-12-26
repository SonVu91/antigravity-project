"""Kiểm thử Task 11: AI Planner 404 fallback, Kết cấu Tủ Áo Chuẩn Xưởng, Group 3ds Max & Smart Resize nâng cấp."""

from __future__ import annotations

import contextlib
import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import pytest

import agents.ai_planner as ai_planner
from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec
from max_plugin.max_builder import build_compiled_cabinet
from max_plugin.smart_resize import (
    SLICE_PREVIEW_PREFIX,
    clear_slice_preview_planes,
    create_slice_preview_planes,
    nudge_planes_away_from_thin_walls,
    smart_resize_nodes,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "golden_ir_wardrobe.json"


def _load_golden_spec_dict() -> Dict[str, Any]:
    return copy.deepcopy(json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["spec"])


# ---------------------------------------------------------------------------
# 1. AI Planner: model mặc định gemini-3.5-flash-lite & fallback khi HTTP 404
# ---------------------------------------------------------------------------
def test_ai_planner_default_model_and_404_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ai_planner.DEFAULT_GEMINI_MODEL == "gemini-3.5-flash-lite"
    assert ai_planner.FALLBACK_GEMINI_MODELS[0] == "gemini-3.5-flash-lite"

    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.delenv("GEMINI_PLANNER_MODEL", raising=False)
    monkeypatch.setattr(ai_planner, "load_dotenv", lambda: None)

    called_urls: List[str] = []

    def fake_post(url: str, json: Any, timeout: float) -> httpx.Response:
        called_urls.append(url)
        req = httpx.Request("POST", url)
        if len(called_urls) == 1:
            return httpx.Response(
                status_code=404,
                json={"error": {"message": "models/gemini-3.5-flash-lite is not found"}},
                request=req,
            )
        return httpx.Response(
            status_code=200,
            json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]},
            request=req,
        )

    monkeypatch.setattr(ai_planner.httpx, "post", fake_post)
    result = ai_planner._call_gemini_api("test prompt")
    assert result == '{"ok": true}'
    assert len(called_urls) == 2
    assert "gemini-3.5-flash-lite:generateContent" in called_urls[0]
    assert f"{ai_planner.FALLBACK_GEMINI_MODELS[1]}:generateContent" in called_urls[1]


# ---------------------------------------------------------------------------
# 2. Nẹp tường trái/phải kịch sàn - kịch đỉnh & Plinth/TopFiller lọt lòng
# ---------------------------------------------------------------------------
def test_wall_fillers_full_height_floor_to_top() -> None:
    spec_dict = _load_golden_spec_dict()
    spec_dict["overrides"]["left_wall_filler"] = 30.0
    spec_dict["overrides"]["right_wall_filler"] = 30.0
    spec_dict["overrides"]["plinth_height"] = 80.0
    spec_dict["overrides"]["top_filler"] = 50.0
    spec_dict["overrides"]["total_height"] = 2700.0
    spec_dict["overrides"]["upper_cabinet_height"] = 500.0

    spec = CabinetSpec.model_validate(spec_dict)
    compiled = compile_cabinet(spec)
    by_id = {p.id: p for p in compiled.parts}

    base_z = float(spec.placement.base_z)
    full_h = 2700.0  # plinth(80) + lower(2070) + upper(500) + top_filler(50)

    left_f = by_id["P_LEFT_FILLER"]
    right_f = by_id["P_RIGHT_FILLER"]
    assert left_f.origin.z == pytest.approx(base_z)
    assert left_f.size.h == pytest.approx(full_h)
    assert right_f.origin.z == pytest.approx(base_z)
    assert right_f.size.h == pytest.approx(full_h)

    plinth = by_id["P_PLINTH"]
    top_f = by_id["P_TOP_FILLER"]
    assert plinth.origin.x == pytest.approx(30.0 + 17.0)
    assert plinth.size.w == pytest.approx(800.0 - 34.0)
    assert "P_M2_PLINTH" in by_id and "P_M3_PLINTH" in by_id
    assert top_f.origin.x == pytest.approx(30.0)
    assert top_f.size.w == pytest.approx(2400.0 - 60.0)


# ---------------------------------------------------------------------------
# 3. Khe móc vát cánh khối trên Kiểu B 25mm + Tấm chặn kẹp 3 thân chống hở
# ---------------------------------------------------------------------------
def test_upper_beveled_door_25mm_gap_and_backing() -> None:
    spec = CabinetSpec.model_validate(_load_golden_spec_dict())
    compiled = compile_cabinet(spec)
    by_id = {p.id: p for p in compiled.parts}

    # base_z=0, plinth=80, lower_h=2070 => z_upper = 2150
    z_upper = 2150.0
    t = 17.0
    gap = 2.0
    carcass_d = 600.0 - t - gap  # 581.0

    upp_door = by_id["P_M1_UPP_DOOR_1"]
    assert upp_door.role == "DOOR_BEVELED_45"
    assert upp_door.origin.z == pytest.approx(z_upper + 25.0)
    assert upp_door.size.h == pytest.approx(500.0 - 25.0 - gap / 2.0)

    upp_bottom = by_id["P_M1_UPP_BOTTOM"]
    assert upp_bottom.origin.z == pytest.approx(z_upper + 25.0)

    upp_back = by_id["P_M1_UPP_BACK"]
    assert upp_back.origin.z == pytest.approx(z_upper + 25.0 + t)
    assert upp_back.size.h == pytest.approx(500.0 - 25.0 - 2.0 * t)

    backing = by_id["P_M1_UPP_FINGER_BACKING"]
    assert backing.role == "UPPER_FINGER_BACKING"
    assert backing.material_group == "MDF_CANH"
    assert backing.origin.z == pytest.approx(z_upper - 12.5)
    assert backing.size.h == pytest.approx(50.0)
    assert backing.size.d == pytest.approx(17.0)
    assert backing.origin.y + backing.size.d == pytest.approx(carcass_d)


# ---------------------------------------------------------------------------
# 4. Ngăn kéo trong & ngoài tách 6 tấm thực tế (ray bi 13mm, đáy 9mm)
# ---------------------------------------------------------------------------
def test_inner_and_outer_drawers_six_panels() -> None:
    spec_dict = _load_golden_spec_dict()
    spec_dict["modules"][0]["module_overrides"] = {"outer_drawers": 2}
    spec = CabinetSpec.model_validate(spec_dict)
    compiled = compile_cabinet(spec)
    by_id = {p.id: p for p in compiled.parts}

    t = 17.0
    # Ngăn kéo trong M2 (2 hộc)
    for idx in (1, 2):
        face = by_id[f"P_M2_DRW_{idx}"]
        side_l = by_id[f"P_M2_DRW_{idx}_SIDE_L"]
        side_r = by_id[f"P_M2_DRW_{idx}_SIDE_R"]
        back = by_id[f"P_M2_DRW_{idx}_BACK"]
        subfront = by_id[f"P_M2_DRW_{idx}_SUBFRONT"]
        bottom = by_id[f"P_M2_DRW_{idx}_BOTTOM"]

        assert face.role == "INNER_DRAWER_BOX"
        assert face.size.d == pytest.approx(t)
        assert side_l.role == "DRAWER_SIDE_L"
        assert side_r.role == "DRAWER_SIDE_R"
        assert back.role == "DRAWER_BACK"
        assert subfront.role == "DRAWER_SUBFRONT"
        assert bottom.role == "DRAWER_BOTTOM"
        assert bottom.size.h == pytest.approx(9.0)
        assert side_l.origin.x - face.origin.x == pytest.approx(13.0)
        assert (face.origin.x + face.size.w) - (side_r.origin.x + side_r.size.w) == pytest.approx(13.0)

    # Ngăn kéo ngoài M1 (2 hộc)
    for idx in (1, 2):
        face = by_id[f"P_M1_OUTER_DRW_{idx}"]
        side_l = by_id[f"P_M1_OUTER_DRW_{idx}_SIDE_L"]
        side_r = by_id[f"P_M1_OUTER_DRW_{idx}_SIDE_R"]
        back = by_id[f"P_M1_OUTER_DRW_{idx}_BACK"]
        subfront = by_id[f"P_M1_OUTER_DRW_{idx}_SUBFRONT"]
        bottom = by_id[f"P_M1_OUTER_DRW_{idx}_BOTTOM"]

        assert face.role == "OUTER_DRAWER_BOX"
        assert face.size.d == pytest.approx(t)
        assert face.origin.y == pytest.approx(600.0 - t)
        assert side_l.role == "DRAWER_SIDE_L"
        assert side_r.role == "DRAWER_SIDE_R"
        assert back.role == "DRAWER_BACK"
        assert subfront.role == "DRAWER_SUBFRONT"
        assert bottom.role == "DRAWER_BOTTOM"
        assert bottom.size.h == pytest.approx(9.0)


# ---------------------------------------------------------------------------
# 5. max_builder.py: Gom 3 Group ngữ nghĩa THUNG, CANH (+ tay nắm), NGAN_KEO
# ---------------------------------------------------------------------------
class _GrpPoint3:
    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        self.x, self.y, self.z = float(x), float(y), float(z)


class _GrpUnits:
    SystemType = "#millimeters"
    SystemScale = 1.0


class _GrpNode:
    def __init__(self, node_type: str, name: str = "", **kwargs: Any) -> None:
        self.node_type = node_type
        self.name = name
        self.pos = _GrpPoint3()
        self.scale = _GrpPoint3(1.0, 1.0, 1.0)
        self.rotation = None
        self._parent: Optional["_GrpNode"] = None
        self.children: List["_GrpNode"] = []
        self.modifiers: List[Any] = []
        self.material: Any = None
        self.deleted = False
        self.appdata: Dict[int, str] = {}
        self.user_props: Dict[str, Any] = {}
        for k, v in kwargs.items():
            setattr(self, k, v)

    @property
    def parent(self) -> Optional["_GrpNode"]:
        return self._parent

    @parent.setter
    def parent(self, new_parent: Optional["_GrpNode"]) -> None:
        if self._parent is not None and self in self._parent.children:
            self._parent.children.remove(self)
        self._parent = new_parent
        if new_parent is not None and self not in new_parent.children:
            new_parent.children.append(self)


class _GroupFakeRT:
    def __init__(self) -> None:
        self.units = _GrpUnits()
        self.objects: List[_GrpNode] = []
        self.sceneMaterials: List[Any] = []

    def Point3(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> _GrpPoint3:
        return _GrpPoint3(x, y, z)

    def Color(self, r: int, g: int, b: int) -> Tuple[int, int, int]:
        return (r, g, b)

    def EulerAngles(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        return (x, y, z)

    def Dummy(self, name: str = "") -> _GrpNode:
        node = _GrpNode("Dummy", name=name)
        self.objects.append(node)
        return node

    def Box(self, name: str = "", width: float = 0.0, length: float = 0.0, height: float = 0.0) -> _GrpNode:
        node = _GrpNode("Box", name=name, width=width, length=length, height=height)
        self.objects.append(node)
        return node

    def group(self, nodes: List[_GrpNode], name: str = "") -> _GrpNode:
        head = _GrpNode("GroupHead", name=name, is_group_head=True)
        for n in nodes:
            n.parent = head
        self.objects.append(head)
        return head

    def Chamfer(self, amount: float = 0.8, segments: int = 2, smooth: bool = False) -> Dict[str, Any]:
        return {"mod": "Chamfer", "amount": amount}

    def Smooth(self, autosmooth: bool = True, threshold: float = 30.0) -> Dict[str, Any]:
        return {"mod": "Smooth"}

    def addModifier(self, node: _GrpNode, mod: Any) -> None:
        node.modifiers.append(mod)

    def CoronaPhysicalMtl(self, name: str = "") -> _GrpNode:
        return _GrpNode("Material", name=name)

    def setAppData(self, node: _GrpNode, slot: int, value: str) -> None:
        node.appdata[slot] = value

    def setUserProp(self, node: _GrpNode, key: str, value: Any) -> None:
        node.user_props[key] = value

    def isValidNode(self, node: _GrpNode) -> bool:
        return not node.deleted

    def delete(self, node: _GrpNode) -> None:
        node.deleted = True
        if node in self.objects:
            self.objects.remove(node)

    def disableSceneRedraw(self) -> None:
        pass

    def enableSceneRedraw(self) -> None:
        pass

    def completeRedraw(self) -> None:
        pass


def test_max_builder_creates_three_semantic_groups() -> None:
    spec_dict = _load_golden_spec_dict()
    spec = CabinetSpec.model_validate(spec_dict)
    compiled_dict = compile_cabinet(spec).model_dump()

    rt = _GroupFakeRT()
    res = build_compiled_cabinet(
        rt,
        compiled_dict,
        spec=spec_dict,
        undo_ctx_factory=lambda _: contextlib.nullcontext(),
    )

    cid = compiled_dict["moc_cabinet_id"]
    expected_groups = [
        f"GRP_{cid}_THUNG",
        f"GRP_{cid}_CANH",
        f"GRP_{cid}_NGAN_KEO",
    ]
    assert res["groups"] == expected_groups

    moc_root = next(n for n in rt.objects if n.name == f"MOC_ROOT_{cid}")
    child_group_names = [c.name for c in moc_root.children]
    assert child_group_names == expected_groups

    grp_canh = next(c for c in moc_root.children if c.name == f"GRP_{cid}_CANH")
    canh_member_names = {c.name for c in grp_canh.children}
    assert "P_M1_LOW_DOOR_1" in canh_member_names
    assert "P_M1_LOWER_HANDLE_1" in canh_member_names
    assert "P_M2_LOW_DOOR_1_GLASS" in canh_member_names

    grp_drw = next(c for c in moc_root.children if c.name == f"GRP_{cid}_NGAN_KEO")
    drw_member_names = {c.name for c in grp_drw.children}
    assert "P_M2_DRW_1" in drw_member_names
    assert "P_M2_DRW_1_SIDE_L" in drw_member_names
    assert "P_M2_DRW_1_BOTTOM" in drw_member_names

    grp_thung = next(c for c in moc_root.children if c.name == f"GRP_{cid}_THUNG")
    thung_member_names = {c.name for c in grp_thung.children}
    assert "P_M1_LOW_SIDE_L" in thung_member_names
    assert "P_M1_UPP_FINGER_BACKING" in thung_member_names
    assert "P_PLINTH" in thung_member_names


# ---------------------------------------------------------------------------
# 6. smart_resize.py: Group đóng, Δ=0, Instance unique, né vách mỏng & Slice Preview
# ---------------------------------------------------------------------------
class _SRMeshNode:
    def __init__(
        self,
        name: str,
        verts: List[Tuple[float, float, float]],
        class_name: str = "Box",
        is_group_head: bool = False,
        children: Optional[List["_SRMeshNode"]] = None,
    ) -> None:
        self.name = name
        self.verts = [_GrpPoint3(*v) for v in verts]
        self.pos = _GrpPoint3(0.0, 0.0, 0.0)
        self.class_name = class_name
        self.is_editable_poly = class_name.lower() == "editable_poly"
        self.is_group_head = is_group_head
        self.is_dummy = class_name.lower() == "dummy"
        self.children: List[_SRMeshNode] = list(children or [])
        self.modifiers: List[Any] = []
        self.deleted = False
        self.xray = False
        self.wirecolor: Any = None

    @property
    def min(self) -> _GrpPoint3:
        if not self.verts:
            return _GrpPoint3(self.pos.x, self.pos.y, self.pos.z)
        return _GrpPoint3(
            min(v.x for v in self.verts),
            min(v.y for v in self.verts),
            min(v.z for v in self.verts),
        )

    @property
    def max(self) -> _GrpPoint3:
        if not self.verts:
            return _GrpPoint3(self.pos.x, self.pos.y, self.pos.z)
        return _GrpPoint3(
            max(v.x for v in self.verts),
            max(v.y for v in self.verts),
            max(v.z for v in self.verts),
        )


class _SRPolyOp:
    def getNumVerts(self, node: _SRMeshNode) -> int:
        return len(node.verts)

    def getVert(self, node: _SRMeshNode, vi: int) -> _GrpPoint3:
        return node.verts[vi - 1]

    def setVert(self, node: _SRMeshNode, vi: int, pt: _GrpPoint3) -> None:
        node.verts[vi - 1] = _GrpPoint3(pt.x, pt.y, pt.z)


class _SRInstanceMgr:
    def __init__(self) -> None:
        self.calls: List[Tuple[List[str], str]] = []

    def MakeObjectsUnique(self, nodes: List[_SRMeshNode], mode: str) -> None:
        self.calls.append(([n.name for n in nodes], str(mode)))


class _SRFakeRT:
    def __init__(self) -> None:
        self.units = _GrpUnits()
        self.polyop = _SRPolyOp()
        self.InstanceMgr = _SRInstanceMgr()
        self.objects: List[_SRMeshNode] = []
        self.converted_to_poly: List[str] = []

    def name(self, val: str) -> str:
        return f"#{val}"

    def Point3(self, x: float, y: float, z: float) -> _GrpPoint3:
        return _GrpPoint3(x, y, z)

    def Color(self, r: int, g: int, b: int) -> Tuple[int, int, int]:
        return (r, g, b)

    def EulerAngles(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        return (x, y, z)

    def classOf(self, node: _SRMeshNode) -> str:
        return node.class_name

    def isGroupHead(self, node: _SRMeshNode) -> bool:
        return node.is_group_head

    def convertToPoly(self, node: _SRMeshNode) -> None:
        node.class_name = "Editable_Poly"
        node.is_editable_poly = True
        self.converted_to_poly.append(node.name)

    def Plane(
        self,
        name: str = "",
        width: float = 100.0,
        length: float = 100.0,
        widthsegs: int = 1,
        lengthsegs: int = 1,
    ) -> _SRMeshNode:
        p = _SRMeshNode(name=name, verts=[], class_name="Plane")
        self.objects.append(p)
        return p

    def isValidNode(self, node: _SRMeshNode) -> bool:
        return not node.deleted

    def delete(self, node: _SRMeshNode) -> None:
        node.deleted = True
        if node in self.objects:
            self.objects.remove(node)

    def disableSceneRedraw(self) -> None:
        pass

    def enableSceneRedraw(self) -> None:
        pass

    def completeRedraw(self) -> None:
        pass


def test_smart_resize_closed_group_zero_delta_thin_wall_and_preview() -> None:
    # A. Né vách mỏng 17mm nằm đúng giữa X = 1200mm
    nudged = nudge_planes_away_from_thin_walls(
        planes=[1200.0],
        wall_intervals=[(0.0, 17.0), (1191.5, 1208.5), (2383.0, 2400.0)],
        min_bound=0.0,
        max_bound=2400.0,
        thin_threshold=30.0,
    )
    assert len(nudged) == 1
    assert not (1191.5 <= nudged[0] <= 1208.5)

    # B. Group đóng có children (gồm cả vách ngăn mỏng ở giữa X=[1191.5, 1208.5])
    rt = _SRFakeRT()
    carcass = _SRMeshNode(
        name="Thung_Tu",
        verts=[
            (0.0, 0.0, 0.0),
            (2400.0, 0.0, 0.0),
            (0.0, 600.0, 2600.0),
            (2400.0, 600.0, 2600.0),
        ],
    )
    mid_divider = _SRMeshNode(
        name="Vach_Ngan_Giua",
        verts=[
            (1191.5, 0.0, 0.0),
            (1208.5, 0.0, 0.0),
            (1191.5, 600.0, 2600.0),
            (1208.5, 600.0, 2600.0),
        ],
    )
    closed_group = _SRMeshNode(
        name="GRP_CLOSED_WARDROBE",
        verts=[],
        class_name="GroupHead",
        is_group_head=True,
        children=[carcass, mid_divider],
    )
    rt.objects.extend([closed_group, carcass, mid_divider])

    # C. Tạo và kiểm tra Slice Preview
    preview_names = create_slice_preview_planes(rt, [closed_group], slices_x=1, slices_y=1, slices_z=1)
    assert len(preview_names) == 3
    assert all(name.startswith(SLICE_PREVIEW_PREFIX) for name in preview_names)
    assert sum(1 for o in rt.objects if o.name.startswith(SLICE_PREVIEW_PREFIX)) == 3

    # D. Chặn sớm khi Δ = 0 (không gọi convertToPoly, tự dọn preview)
    res_zero = smart_resize_nodes(
        rt=rt,
        nodes=[closed_group],
        target_w=2400.0,
        target_d=600.0,
        target_h=2600.0,
    )
    assert res_zero["skipped_no_change"] is True
    assert res_zero["meshes_processed"] == 0
    assert res_zero["vertices_moved"] == 0
    assert rt.converted_to_poly == []
    assert sum(1 for o in rt.objects if o.name.startswith(SLICE_PREVIEW_PREFIX)) == 0

    # Tạo lại preview rồi kiểm tra xóa thủ công
    create_slice_preview_planes(rt, [closed_group], slices_x=1, slices_y=0, slices_z=0)
    assert clear_slice_preview_planes(rt) == 1

    # E. Giãn +400mm trên Group đóng -> tự bung đệ quy, MakeObjectsUnique, vách giữa giữ nguyên 17.0mm
    create_slice_preview_planes(rt, [closed_group], slices_x=1, slices_y=1, slices_z=1)
    res_grow = smart_resize_nodes(
        rt=rt,
        nodes=[closed_group],
        target_w=2800.0,
        target_d=600.0,
        target_h=2600.0,
        slices_x=1,
        auto_uvw=False,
    )
    assert res_grow["skipped_no_change"] is False
    assert res_grow["meshes_processed"] == 2
    assert len(rt.InstanceMgr.calls) == 1
    assert carcass.max.x - carcass.min.x == pytest.approx(2800.0)
    assert mid_divider.max.x - mid_divider.min.x == pytest.approx(17.0)
    # Preview planes được tự động dọn sạch sau khi resize
    assert sum(1 for o in rt.objects if o.name.startswith(SLICE_PREVIEW_PREFIX)) == 0


# ===========================================================================
# Task 14: Kiểm thử 6 hạng mục thực chiến 3ds Max 2023
# ===========================================================================
class _T14FakeRT(_GroupFakeRT):
    def __init__(self) -> None:
        super().__init__()
        self.splines_created: List[Any] = []

    def name(self, val: str) -> str:
        return f"#{val}"

    def SplineShape(self, name: str = "") -> _GrpNode:
        node = _GrpNode("SplineShape", name=name, splines=[], closed=[])
        self.objects.append(node)
        self.splines_created.append(node)
        return node

    def addNewSpline(self, shape: _GrpNode) -> int:
        shape.splines.append([])
        return len(shape.splines)

    def addKnot(self, shape: _GrpNode, sp_idx: int, kt: str, st: str, pt: _GrpPoint3) -> None:
        shape.splines[sp_idx - 1].append(pt)

    def close(self, shape: _GrpNode, sp_idx: int) -> None:
        shape.closed.append(sp_idx)

    def updateShape(self, shape: _GrpNode) -> None:
        pass

    def Extrude(self, amount: float = 0.0, capStart: bool = True, capEnd: bool = True) -> Dict[str, Any]:
        return {"mod": "Extrude", "amount": amount, "capStart": capStart, "capEnd": capEnd}


def _make_t14_showroom_spec_dict(total_width: float = 2650.0) -> Dict[str, Any]:
    from max_plugin import panel_ui

    tpl = panel_ui.build_preset_template_spec(
        template_key="SHOWROOM_4BAY",
        total_width=total_width,
        depth=600.0,
        height=2700.0,
    )
    return {
        "schema_version": "5.5.1",
        "moc_cabinet_id": "TA14_SHOWROOM_TEST",
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
        "ceiling_height": 2700.0,
        "placement": {
            "shape": "I_SHAPE",
            "base_z": 0.0,
            "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
            "wall_polyline": [[0.0, 0.0], [total_width, 0.0]],
            "segments": [
                {"id": "SEG_A", "length": total_width, "base_depth": 600.0, "upper_depth": 600.0}
            ],
        },
        "overrides": {
            "door_type": "HINGED",
            "total_height": 2700.0,
            "plinth_height": 80.0,
            "top_filler": 50.0,
            "upper_cabinet_height": 500.0,
            "left_wall_filler": 0.0,
            "right_wall_filler": 0.0,
        },
        "modules": tpl["modules"],
    }


def test_t14_max_builder_mirrors_x_left_to_right() -> None:
    from max_plugin.max_builder import _mirror_part_x_for_max

    spec_dict = _make_t14_showroom_spec_dict(total_width=2650.0)
    compiled_dict = compile_cabinet(CabinetSpec.model_validate(spec_dict)).model_dump()

    rt = _T14FakeRT()
    build_compiled_cabinet(
        rt,
        compiled_dict,
        spec=spec_dict,
        undo_ctx_factory=lambda _: contextlib.nullcontext(),
    )

    by_name = {o.name: o for o in rt.objects}
    # Trong 3ds Max nhìn từ +Y vào -Y: +X là bên TRÁI, 0 là bên PHẢI -> M1 phải có X lớn hơn M4
    m1_bot = by_name["P_M1_LOW_BOTTOM"]
    m4_bot = by_name["P_M4_LOW_BOTTOM"]
    assert m1_bot.pos.x > m4_bot.pos.x
    # M4 (origin gốc x=2400, w=250, total_w=2650) sau mirror đặt tại x=0.0
    assert m4_bot.pos.x == pytest.approx(0.0)

    # Kiểm tra _mirror_part_x_for_max lật điểm outer_2d theo w
    sample_poly = {
        "id": "P_TEST_POLY",
        "geom_type": "EXTRUDED_POLY",
        "extrude_plane": "XY",
        "origin": {"x": 2400.0, "y": 0.0, "z": 80.0},
        "size": {"w": 250.0, "d": 600.0, "h": 17.0},
        "outer_2d": [[0.0, 0.0], [250.0, 0.0], [200.0, 600.0], [0.0, 600.0]],
    }
    mirrored = _mirror_part_x_for_max(sample_poly, total_w=2650.0)
    assert mirrored["origin"]["x"] == pytest.approx(0.0)
    assert mirrored["outer_2d"][2] == [pytest.approx(50.0), pytest.approx(600.0)]


def test_t14_hanging_short_has_mid_shelf_above_lower_rod() -> None:
    spec_dict = _make_t14_showroom_spec_dict(total_width=2650.0)
    compiled = compile_cabinet(CabinetSpec.model_validate(spec_dict))
    by_id = {p.id: p for p in compiled.parts}

    # M2 là HANGING_SHORT (n_drw=0) -> phải có ROD_1, ROD_2 và đợt giằng P_M2_MID_SHELF
    assert "P_M2_ROD_1" in by_id
    assert "P_M2_ROD_2" in by_id
    assert "P_M2_MID_SHELF" in by_id

    rod_1 = by_id["P_M2_ROD_1"]
    rod_2 = by_id["P_M2_ROD_2"]
    mid_shelf = by_id["P_M2_MID_SHELF"]
    assert mid_shelf.role == "SHELF"
    assert mid_shelf.origin.z == pytest.approx(rod_2.origin.z + 70.0)
    assert mid_shelf.origin.z + mid_shelf.size.h < rod_1.origin.z - 50.0


def test_t14_plinth_flush_and_separate_rounded_module_3_zones() -> None:
    spec_dict = _make_t14_showroom_spec_dict(total_width=2650.0)
    compiled = compile_cabinet(CabinetSpec.model_validate(spec_dict))
    by_id = {p.id: p for p in compiled.parts}

    # 1. Chân tủ chính bằng mặt thùng carcass_d = 600 - 17 - 2 = 581mm và chỉ chạy trên phần tủ thẳng [0..2400]
    carcass_d = 600.0 - 17.0 - 2.0
    plinth = by_id["P_PLINTH"]
    top_filler = by_id["P_TOP_FILLER"]
    assert plinth.size.d == pytest.approx(17.0)
    assert plinth.origin.y + plinth.size.d == pytest.approx(carcass_d)
    assert "P_PLINTH_BACK" in by_id
    assert "P_PLINTH_BRACE_1" in by_id
    assert plinth.origin.x == pytest.approx(17.0)
    assert plinth.size.w == pytest.approx(400.0 - 34.0)
    assert "P_M2_PLINTH" in by_id and "P_M3_PLINTH" in by_id
    assert top_filler.origin.x == pytest.approx(0.0)
    assert top_filler.size.w == pytest.approx(2400.0)
    assert top_filler.size.d == pytest.approx(17.0)

    # 2. Khối bo cong M4 có chân & phào bo cong riêng (EXTRUDED_POLY)
    r_plinth = by_id["P_M4_ROUNDED_PLINTH"]
    r_top_f = by_id["P_M4_ROUNDED_TOP_FILLER"]
    assert r_plinth.geom_type == "EXTRUDED_POLY"
    assert r_plinth.role == "PLINTH"
    assert r_plinth.origin.x == pytest.approx(2400.0)
    assert r_plinth.size.d == pytest.approx(carcass_d)
    assert r_top_f.geom_type == "EXTRUDED_POLY"
    assert r_top_f.role == "TOP_FILLER"
    assert r_top_f.origin.x == pytest.approx(2400.0)

    # 3. Đủ 3 phân khu đứng: đáy kín (~500mm) + giữa hở (3 đợt + trụ bo mặt trước) + tầng đỉnh kín
    assert "P_M4_CLOSED_BOT_TOP" in by_id
    assert "P_M4_ROUNDED_BOT_COVER" in by_id
    assert by_id["P_M4_ROUNDED_BOT_COVER"].size.h == pytest.approx(500.0)
    assert "P_M4_ROUNDED_FRONT_POST" in by_id
    assert "P_M4_UPP_BOTTOM" in by_id
    assert "P_M4_ROUNDED_TOP_COVER" in by_id
    for idx in (1, 2, 3):
        assert f"P_M4_SHELF_{idx}" in by_id


def test_t14_open_shelf_closed_bottom_400mm_and_front_view_shows_shelves() -> None:
    from max_plugin import elevation_view

    spec_dict = _make_t14_showroom_spec_dict(total_width=2650.0)
    compiled = compile_cabinet(CabinetSpec.model_validate(spec_dict))
    by_id = {p.id: p for p in compiled.parts}

    # M1 (OPEN_SHELF): làm kín từ sàn lên 400mm có khe móc 25mm (81..375mm) + thanh chặn 50mm gọn dưới đợt
    bot_cover = by_id["P_M1_OPEN_BOT_COVER"]
    bot_shelf = by_id["P_M1_OPEN_BOT_SHELF"]
    bot_stop = by_id["P_M1_OPEN_BOT_STOP"]
    assert bot_cover.role == "OPEN_SHELF_LOWER_COVER"
    assert bot_cover.origin.z == pytest.approx(81.0)
    assert bot_cover.origin.z + bot_cover.size.h == pytest.approx(375.0)
    assert bot_shelf.origin.z + bot_shelf.size.h == pytest.approx(400.0)
    assert bot_stop.size.h == pytest.approx(50.0)
    assert bot_stop.origin.z + bot_stop.size.h == pytest.approx(bot_shelf.origin.z)

    # Mặt đứng cánh (FRONT) phải hiển thị đủ đợt của M1 (OPEN_SHELF), M4 (ROUNDED_END_SHELF) và nội thất sau cánh kính M3
    front_rects = elevation_view.compute_elevation_rects(
        compiled.model_dump(mode="json"), view_mode="FRONT"
    )
    m1_front_roles = {r["role"] for r in front_rects if r.get("module_id") == "M1"}
    assert "SHELF" in m1_front_roles
    assert "OPEN_SHELF_LOWER_COVER" in m1_front_roles

    m4_front_roles = {r["role"] for r in front_rects if r.get("module_id") == "M4"}
    assert "SHELF" in m4_front_roles
    assert "ROUNDED_LOWER_COVER" in m4_front_roles
    assert "ROUNDED_FRONT_POST" in m4_front_roles

    m3_front_rects = [r for r in front_rects if r.get("module_id") == "M3"]
    m3_glass_z = [r["z_order"] for r in m3_front_rects if r["role"] == "DOOR_GLASS_PANE"]
    m3_inner_z = [
        r["z_order"]
        for r in m3_front_rects
        if r["role"] in ("GLASS_INTERIOR_SHELF", "GLASS_INTERIOR_ROD", "INNER_DRAWER_BOX")
    ]
    assert m3_glass_z and m3_inner_z
    assert max(m3_inner_z) < min(m3_glass_z)


def test_t14_rebalance_widths_keeps_locked_ends_and_flip_left_right() -> None:
    from max_plugin import panel_ui

    rows = [
        {"id": "M1", "width": 400.0, "role": "OPEN_SHELF", "door_material": "WOOD", "door_count": 0, "locked": True},
        {"id": "M2", "width": 800.0, "role": "HANGING_SHORT", "door_material": "WOOD", "door_count": 2, "locked": False},
        {"id": "M3", "width": 800.0, "role": "HANGING_LONG", "door_material": "GLASS", "door_count": 2, "locked": False},
        {"id": "M4", "width": 250.0, "role": "ROUNDED_END_SHELF", "door_material": "WOOD", "door_count": 0, "locked": True},
    ]

    balanced = panel_ui.rebalance_module_widths(
        rows, total_width=2850.0, left_filler=50.0, right_filler=0.0
    )
    assert balanced[0]["width"] == pytest.approx(400.0)
    assert balanced[3]["width"] == pytest.approx(250.0)
    assert balanced[1]["width"] == pytest.approx(1075.0)
    assert balanced[2]["width"] == pytest.approx(1075.0)
    assert sum(r["width"] for r in balanced) == pytest.approx(2800.0)

    flipped, new_lf, new_rf = panel_ui.flip_wardrobe_left_right(balanced, 50.0, 20.0)
    assert [r["id"] for r in flipped] == ["M1", "M2", "M3", "M4"]
    assert [r["role"] for r in flipped] == [
        "ROUNDED_END_SHELF",
        "HANGING_LONG",
        "HANGING_SHORT",
        "OPEN_SHELF",
    ]
    assert flipped[0]["width"] == pytest.approx(250.0)
    assert flipped[3]["width"] == pytest.approx(400.0)
    assert new_lf == pytest.approx(20.0)
    assert new_rf == pytest.approx(50.0)


def test_t14_combinatorial_builder_all_cases() -> None:
    from max_plugin import panel_ui

    cases = [
        ("OPEN_SHELF", 400.0, 2, "AUTO", 1, "ROUNDED_END_SHELF", 250.0, 2650.0),
        ("NONE", 0.0, 3, "2_DOORS", 2, "NONE", 0.0, 2700.0),
        ("ROUNDED_END_SHELF", 280.0, 4, "1_DOOR", 0, "OPEN_SHELF", 380.0, 2460.0),
    ]
    for le, lw, mc, dm, gb, re, rw, total_w in cases:
        rows = panel_ui.build_combinatorial_wardrobe_rows(
            total_width=total_w,
            left_end=le,
            left_end_w=lw,
            mid_count=mc,
            mid_door_mode=dm,
            glass_bays=gb,
            right_end=re,
            right_end_w=rw,
            left_filler=30.0,
            right_filler=20.0,
        )
        assert sum(r["width"] for r in rows) == pytest.approx(total_w - 50.0)
        assert sum(1 for r in rows if r["door_material"] == "GLASS") == gb
        if le != "NONE":
            assert rows[0]["role"] == le and rows[0]["locked"] is True and rows[0]["door_count"] == 0
        if re != "NONE":
            assert rows[-1]["role"] == re and rows[-1]["locked"] is True and rows[-1]["door_count"] == 0
        mid_rows = [r for r in rows if not r["locked"]]
        assert len(mid_rows) == mc
        if dm == "1_DOOR":
            assert all(r["door_count"] == 1 for r in mid_rows)
        elif dm == "2_DOORS":
            assert all(r["door_count"] == 2 for r in mid_rows)
