"""Lõi dựng hình 3ds Max 2023 cho CompiledCabinet (PartList IR v5.5.1).

Thuần Python 3.9 stdlib (0 thư viện ngoài). Tuân thủ Coordinate Contract MIN_CORNER,
Dummy MOC_ROOT, AppData slot 73001, pymxs.undo + rollback an toàn khi lỗi.
"""

from __future__ import annotations

import contextlib
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from max_plugin.appdata_codec import save_node_appdata
from max_plugin.corona_materials import apply_chamfer_for_box, get_or_create_material


def validate_system_units(rt: Any) -> None:
    """Chặn cứng nếu System Unit không phải millimeters hoặc SystemScale != 1.0."""
    units = getattr(rt, "units", None)
    if units is None:
        raise ValueError("Không thể đọc thiết lập units từ runtime 3ds Max.")
    sys_type_raw = getattr(units, "SystemType", "")
    sys_type = str(sys_type_raw).lstrip("#").strip().lower()
    sys_scale = float(getattr(units, "SystemScale", 0.0))
    if sys_type != "millimeters" or abs(sys_scale - 1.0) > 1e-6:
        raise ValueError(
            f"System Unit không hợp lệ: SystemType='{sys_type_raw}', "
            f"SystemScale={sys_scale}. Yêu cầu millimeters và SystemScale=1.0."
        )


def read_box_input(rt: Any, node: Any) -> Dict[str, Any]:
    """Đọc Box đầu vào theo Coordinate Contract v5.5.1."""
    validate_system_units(rt)

    scale = getattr(node, "scale", None)
    if scale is None:
        raise ValueError("Box đầu vào thiếu thuộc tính scale.")
    sx, sy, sz = float(scale.x), float(scale.y), float(scale.z)
    if sx <= 0.0 or sy <= 0.0 or sz <= 0.0:
        raise ValueError("Phát hiện negative scale / mirror trên Box đầu vào.")

    width = float(node.width) * abs(sx)
    depth = float(node.length) * abs(sy)
    height = float(node.height) * abs(sz)
    min_pt = getattr(node, "min", None)
    if min_pt is None:
        raise ValueError("Box đầu vào thiếu thuộc tính min.")
    base_z = float(min_pt.z)
    rotation_z = float(getattr(node, "rotation_z", 0.0))
    if hasattr(rt, "quatToEuler") and getattr(node, "rotation", None) is not None:
        try:
            euler = rt.quatToEuler(node.rotation)
            if euler is not None and hasattr(euler, "z"):
                rotation_z = float(euler.z)
        except Exception:
            pass

    pos_pt = getattr(node, "pos", None)
    if pos_pt is not None and abs(rotation_z) > 1e-6:
        rad = math.radians(rotation_z)
        origin_x = float(pos_pt.x) - (width / 2.0) * math.cos(rad) + (depth / 2.0) * math.sin(rad)
        origin_y = float(pos_pt.y) - (width / 2.0) * math.sin(rad) - (depth / 2.0) * math.cos(rad)
    else:
        origin_x = float(min_pt.x)
        origin_y = float(min_pt.y)
    origin_z = base_z

    return {
        "width": width,
        "depth": depth,
        "height": height,
        "base_z": base_z,
        "world_transform": {
            "x": origin_x,
            "y": origin_y,
            "z": origin_z,
            "rotation_z": rotation_z,
        },
    }


def _compute_box_max_position(
    origin: Dict[str, float],
    size: Dict[str, float],
    rotation_z_deg: float = 0.0,
) -> Tuple[float, float, float]:
    """Quy đổi origin (MIN_CORNER) sang pivot tâm đáy của Box 3ds Max."""
    dx = float(size["w"]) / 2.0
    dy = float(size["d"]) / 2.0
    rad = math.radians(float(rotation_z_deg))
    px = float(origin["x"]) + dx * math.cos(rad) - dy * math.sin(rad)
    py = float(origin["y"]) + dx * math.sin(rad) + dy * math.cos(rad)
    pz = float(origin["z"])
    return px, py, pz


def _transform_local_to_world(
    local_xyz: Tuple[float, float, float],
    root_wt: Dict[str, float],
) -> Tuple[float, float, float]:
    root_x = float(root_wt.get("x", 0.0))
    root_y = float(root_wt.get("y", 0.0))
    root_z = float(root_wt.get("z", 0.0))
    root_rot = float(root_wt.get("rotation_z", 0.0))
    if abs(root_rot) <= 1e-9:
        return root_x + local_xyz[0], root_y + local_xyz[1], root_z + local_xyz[2]
    rad = math.radians(root_rot)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    return (
        root_x + local_xyz[0] * cos_a - local_xyz[1] * sin_a,
        root_y + local_xyz[0] * sin_a + local_xyz[1] * cos_a,
        root_z + local_xyz[2],
    )


def _set_node_euler_angles(rt: Any, node: Any, rx: float, ry: float, rz: float) -> None:
    if hasattr(rt, "EulerAngles") and hasattr(node, "rotation"):
        node.rotation = rt.EulerAngles(rx, ry, rz)
    if hasattr(node, "rotation_x"):
        setattr(node, "rotation_x", rx)
    if hasattr(node, "rotation_y"):
        setattr(node, "rotation_y", ry)
    if hasattr(node, "rotation_z"):
        setattr(node, "rotation_z", rz)


def _build_extruded_poly(rt: Any, part: Dict[str, Any]) -> Any:
    """Dựng EXTRUDED_POLY bằng SplineShape + Extrude (tuyệt đối không dùng ProBoolean)."""
    part_id = str(part["id"])
    outer_2d = part.get("outer_2d") or []
    holes_2d = part.get("holes_2d") or []
    thickness = float(part.get("thickness", 0.0))
    extrude_plane = str(part.get("extrude_plane", "XY")).upper()

    shape = rt.SplineShape(name=part_id)
    knot_type = rt.name("corner") if hasattr(rt, "name") else "corner"
    seg_type = rt.name("line") if hasattr(rt, "name") else "line"

    loops: List[Any] = [outer_2d] + list(holes_2d)
    for loop in loops:
        if not loop:
            continue
        sp_idx = rt.addNewSpline(shape)
        for pt in loop:
            rt.addKnot(shape, sp_idx, knot_type, seg_type, rt.Point3(float(pt[0]), float(pt[1]), 0.0))
        rt.close(shape, sp_idx)
    rt.updateShape(shape)

    extrude_mod = rt.Extrude(amount=thickness, capStart=True, capEnd=True)
    if hasattr(extrude_mod, "capStart"):
        setattr(extrude_mod, "capStart", True)
    if hasattr(extrude_mod, "capEnd"):
        setattr(extrude_mod, "capEnd", True)
    rt.addModifier(shape, extrude_mod)

    if hasattr(rt, "Smooth"):
        try:
            smooth_mod = rt.Smooth(autosmooth=True, threshold=35.0)
            rt.addModifier(shape, smooth_mod)
        except Exception:
            pass

    rot_z = float(part.get("rotation_z", 0.0))
    if extrude_plane == "XZ":
        _set_node_euler_angles(rt, shape, -90.0, 0.0, rot_z)
    elif extrude_plane == "YZ":
        _set_node_euler_angles(rt, shape, 0.0, 90.0, rot_z)
    else:
        _set_node_euler_angles(rt, shape, 0.0, 0.0, rot_z)

    return shape


def _build_box(rt: Any, part: Dict[str, Any]) -> Any:
    part_id = str(part["id"])
    size = part["size"]
    node = rt.Box(
        name=part_id,
        width=float(size["w"]),
        length=float(size["d"]),
        height=float(size["h"]),
    )
    rot_z = float(part.get("rotation_z", 0.0))
    if abs(rot_z) > 1e-9:
        _set_node_euler_angles(rt, node, 0.0, 0.0, rot_z)
    apply_chamfer_for_box(rt, node, amount_mm=0.8)
    return node


def _resolve_undo_ctx(undo_ctx_factory: Optional[Callable[[str], Any]]) -> Any:
    if undo_ctx_factory is not None:
        return undo_ctx_factory("MOC_Build")
    try:
        import pymxs  # type: ignore

        return pymxs.undo(True, "MOC_Build")
    except Exception:
        return contextlib.nullcontext()


def _safe_delete_nodes(rt: Any, nodes: List[Any]) -> None:
    is_valid = getattr(rt, "isValidNode", None)
    for node in reversed(nodes):
        try:
            if is_valid is not None and not is_valid(node):
                continue
            rt.delete(node)
        except Exception:
            continue


_SHARED_STRUCTURAL_ROLES = {
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "AUTO_FILLER",
    "CLAD_PANEL_LEFT",
    "CLAD_PANEL_RIGHT",
    "PLINTH",
    "TOP_FILLER",
}

_CANH_GROUP_ROLES = {
    "DOOR_WOOD",
    "DOOR_BEVELED_45",
    "DOOR_GLASS_FRAME",
    "DOOR_GLASS_PANE",
    "SLIDING_DOOR",
    "DOOR_HANDLE",
}

_NGAN_KEO_GROUP_ROLES = {
    "INNER_DRAWER_BOX",
    "OUTER_DRAWER_BOX",
    "DRAWER_SIDE_L",
    "DRAWER_SIDE_R",
    "DRAWER_BACK",
    "DRAWER_SUBFRONT",
    "DRAWER_BOTTOM",
    "DRAWER_HINGE_SPACER",
    "DRAWER_FACE_STOP",
    "INNER_DRAWERS",
}


def _create_sub_group(
    rt: Any,
    nodes: List[Any],
    group_name: str,
    parent_root: Any,
) -> Optional[Any]:
    """Gom nhóm các node con theo ngữ nghĩa 3ds Max (fallback gắn trực tiếp vào parent_root nếu mock không có rt.group)."""
    if not nodes:
        return None
    if hasattr(rt, "group"):
        try:
            grp = rt.group(list(nodes), name=group_name)
        except TypeError:
            if hasattr(rt, "Array"):
                grp = rt.group(rt.Array(*nodes), name=group_name)
            else:
                raise
        grp.parent = parent_root
        return grp
    for node in nodes:
        node.parent = parent_root
    return None


def _select_parts_for_max(parts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nếu có part max_only=True thì dựng kết cấu chi tiết + nẹp/chân/phào; ngược lại dựng toàn bộ."""
    has_max_only = any(p.get("max_only") is True for p in parts)
    if not has_max_only:
        return list(parts)
    return [
        p
        for p in parts
        if p.get("max_only") is True
        or p.get("module_id") is None
        or p.get("role") in _SHARED_STRUCTURAL_ROLES
    ]


def _build_layer_name(moc_cabinet_id: str, spec: Optional[Dict[str, Any]]) -> str:
    cid = str(moc_cabinet_id or "TA01").strip()
    prefix = cid.split("_", 1)[0].strip() if "_" in cid else cid
    prefix = prefix or "TA01"
    room = ""
    if isinstance(spec, dict) and spec.get("room_name"):
        room = str(spec["room_name"]).strip()
    if not room:
        tokens = cid.split("_")
        if len(tokens) >= 3 and tokens[-1].isdigit():
            room = "_".join(tokens[1:-1])
        elif len(tokens) >= 2:
            room = "_".join(tokens[1:])
        else:
            room = "DEFAULT"
    return f"MOC_{prefix}_{room}"


def _assign_to_cabinet_layer(
    rt: Any,
    moc_cabinet_id: str,
    spec: Optional[Dict[str, Any]],
    nodes: List[Any],
) -> Optional[str]:
    layer_name = _build_layer_name(moc_cabinet_id, spec)
    layer_mgr = getattr(rt, "LayerManager", None)
    if layer_mgr is None:
        return None
    layer = layer_mgr.getLayerFromName(layer_name)
    if layer is None:
        layer = layer_mgr.newLayerFromName(layer_name)
    if layer is not None and hasattr(layer, "addNode"):
        for node in nodes:
            layer.addNode(node)
    return layer_name


def _collect_subtree_nodes(root_node: Any) -> List[Any]:
    result: List[Any] = []
    stack: List[Any] = [root_node]
    while stack:
        current = stack.pop(0)
        if current is None or current in result:
            continue
        result.append(current)
        children = getattr(current, "children", None)
        if children:
            stack.extend(list(children))
    return result


def _mirror_part_x_for_max(part: Dict[str, Any], total_w: float) -> Dict[str, Any]:
    """Lật tọa độ X cục bộ để M1 nằm bên TRÁI (+X) và Mn nằm bên PHẢI (0) khi nhìn từ +Y."""
    mirrored = dict(part)
    origin = dict(part["origin"])
    size = part["size"]
    w = float(size["w"])
    origin["x"] = total_w - float(origin["x"]) - w
    mirrored["origin"] = origin

    geom_type = str(part.get("geom_type", "BOX")).upper()
    extrude_plane = str(part.get("extrude_plane", "XY")).upper()
    if geom_type == "EXTRUDED_POLY" and extrude_plane in ("XY", "XZ"):
        outer_2d = part.get("outer_2d")
        if outer_2d:
            mirrored["outer_2d"] = [
                [round(w - float(pt[0]), 4), float(pt[1])] for pt in outer_2d
            ]
        holes_2d = part.get("holes_2d")
        if holes_2d:
            mirrored["holes_2d"] = [
                [[round(w - float(pt[0]), 4), float(pt[1])] for pt in hole]
                for hole in holes_2d
            ]
    return mirrored


def build_compiled_cabinet(
    rt: Any,
    compiled: Dict[str, Any],
    spec: Optional[Dict[str, Any]] = None,
    undo_ctx_factory: Optional[Callable[[str], Any]] = None,
    replace_root: Any = None,
    mirror_x: Optional[bool] = None,
) -> Dict[str, Any]:
    """Dựng toàn bộ CompiledCabinet dưới Dummy MOC_ROOT trong undo block an toàn."""
    validate_system_units(rt)

    moc_cabinet_id = str(compiled["moc_cabinet_id"])
    root_wt = compiled.get("world_transform") or {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0}
    raw_parts = compiled.get("parts") or []
    has_max_only = any(p.get("max_only") is True for p in raw_parts)
    should_mirror = has_max_only if mirror_x is None else bool(mirror_x)
    parts = _select_parts_for_max(raw_parts)
    total_w = max(
        (
            float(p["origin"]["x"]) + float(p["size"]["w"])
            for p in parts
            if isinstance(p.get("origin"), dict) and isinstance(p.get("size"), dict)
        ),
        default=0.0,
    )
    created_nodes: List[Any] = []

    undo_ctx = _resolve_undo_ctx(undo_ctx_factory)
    if hasattr(rt, "disableSceneRedraw"):
        rt.disableSceneRedraw()

    try:
        with undo_ctx:
            moc_root = rt.Dummy(name=f"MOC_ROOT_{moc_cabinet_id}")
            root_rot_z = float(root_wt.get("rotation_z", 0.0))
            if abs(root_rot_z) > 1e-9:
                _set_node_euler_angles(rt, moc_root, 0.0, 0.0, root_rot_z)
            moc_root.pos = rt.Point3(
                float(root_wt.get("x", 0.0)),
                float(root_wt.get("y", 0.0)),
                float(root_wt.get("z", 0.0)),
            )
            created_nodes.append(moc_root)

            thung_nodes: List[Any] = []
            canh_nodes: List[Any] = []
            ngan_keo_nodes: List[Any] = []

            for part in parts:
                build_part = (
                    _mirror_part_x_for_max(part, total_w)
                    if (should_mirror and total_w > 0.0)
                    else part
                )
                geom_type = str(build_part.get("geom_type", "BOX")).upper()
                part_rot_z = float(build_part.get("rotation_z", 0.0))
                if geom_type == "BOX":
                    node = _build_box(rt, build_part)
                    local_xyz = _compute_box_max_position(
                        build_part["origin"], build_part["size"], part_rot_z
                    )
                elif geom_type == "EXTRUDED_POLY":
                    node = _build_extruded_poly(rt, build_part)
                    origin = build_part["origin"]
                    extrude_plane = str(build_part.get("extrude_plane", "XY")).upper()
                    y_pos = float(origin["y"])
                    if extrude_plane == "XZ":
                        y_pos += float(build_part.get("thickness", 0.0))
                    local_xyz = (float(origin["x"]), y_pos, float(origin["z"]))
                else:
                    raise ValueError(f"geom_type không được hỗ trợ: '{geom_type}'.")

                world_xyz = _transform_local_to_world(local_xyz, root_wt)
                node.pos = rt.Point3(world_xyz[0], world_xyz[1], world_xyz[2])

                mat = get_or_create_material(rt, str(build_part.get("material_group", "MDF_THUNG")))
                node.material = mat

                if hasattr(rt, "setUserProp"):
                    rt.setUserProp(node, "moc_part_id", str(build_part["id"]))

                role = str(build_part.get("role", "")).upper()
                if role in _CANH_GROUP_ROLES:
                    canh_nodes.append(node)
                elif role in _NGAN_KEO_GROUP_ROLES:
                    ngan_keo_nodes.append(node)
                else:
                    thung_nodes.append(node)

                created_nodes.append(node)

            group_names: List[str] = []
            for suffix, bucket in (
                ("THUNG", thung_nodes),
                ("CANH", canh_nodes),
                ("NGAN_KEO", ngan_keo_nodes),
            ):
                grp_name = f"GRP_{moc_cabinet_id}_{suffix}"
                grp = _create_sub_group(rt, bucket, grp_name, moc_root)
                if grp is not None:
                    created_nodes.append(grp)
                    group_names.append(getattr(grp, "name", grp_name))

            _assign_to_cabinet_layer(rt, moc_cabinet_id, spec, created_nodes)
            save_node_appdata(rt, moc_root, {"spec": spec, "compiled": compiled})

            if replace_root is not None:
                old_nodes = _collect_subtree_nodes(replace_root)
                _safe_delete_nodes(rt, old_nodes)

        return {
            "moc_cabinet_id": moc_cabinet_id,
            "root_name": moc_root.name,
            "part_count": len(parts),
            "created_names": [n.name for n in created_nodes],
            "groups": group_names,
        }
    except Exception:
        _safe_delete_nodes(rt, created_nodes)
        raise
    finally:
        if hasattr(rt, "enableSceneRedraw"):
            rt.enableSceneRedraw()
        if hasattr(rt, "completeRedraw"):
            rt.completeRedraw()
