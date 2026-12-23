"""Công cụ Smart Resize (Dời Vertex Thông Minh / 9-Slice & Multi-Slice) cho 3ds Max 2023.

Thuần Python 3.9 stdlib (0 thư viện ngoài), bảo toàn 100% tiết diện phào chỉ, ván hồi,
bo cong khi co giãn mẫu thư viện Corona 9, tự khóa cứng phụ kiện nhỏ và gắn Box UVW Map.
"""

from __future__ import annotations

import contextlib
from typing import Any, Callable, Dict, List, Optional, Tuple

from max_plugin.max_builder import validate_system_units

SLICE_PREVIEW_PREFIX = "MOC_SLICE_PREVIEW_"

_RIGID_DETAIL_KEYWORDS: Tuple[str, ...] = (
    "handle",
    "tay_nam",
    "taynam",
    "carving",
    "ornament",
    "hoa_van",
    "hoavan",
    "hinge",
    "ban_le",
    "knob",
    "light",
    "spot",
)


def compute_slice_planes(
    min_val: float,
    max_val: float,
    slice_count: int = 1,
    margin_ratio: float = 0.15,
) -> List[float]:
    """Tính danh sách tọa độ mặt phẳng cắt an toàn trong vùng giữa [start, end]."""
    min_f = float(min_val)
    max_f = float(max_val)
    span = max_f - min_f
    if span <= 1e-6 or int(slice_count) <= 0:
        return []

    clamped_margin = max(0.0, min(0.45, float(margin_ratio)))
    start = min_f + span * clamped_margin
    end = max_f - span * clamped_margin

    count = int(slice_count)
    if count == 1:
        return [(start + end) / 2.0]

    return [
        start + (end - start) * float(i + 1) / float(count + 1)
        for i in range(count)
    ]


def shift_coord_by_slices(
    val: float,
    delta: float,
    cut_planes: List[float],
) -> float:
    """Dịch tọa độ theo số mặt cắt nằm bên dưới/trái giá trị val."""
    val_f = float(val)
    delta_f = float(delta)
    if not cut_planes or abs(delta_f) <= 1e-9:
        return val_f

    step = delta_f / float(len(cut_planes))
    passed_count = sum(1 for plane in cut_planes if val_f > float(plane))
    return val_f + float(passed_count) * step


def is_rigid_detail_node(
    name: str,
    node_size: Tuple[float, float, float],
    group_size: Tuple[float, float, float],
) -> bool:
    """Nhận diện phụ kiện/hoa văn cần giữ cứng nguyên khối (không kéo giãn vertex)."""
    lowered = str(name or "").lower()
    for kw in _RIGID_DETAIL_KEYWORDS:
        if kw in lowered:
            return True

    gw, gd, gh = float(group_size[0]), float(group_size[1]), float(group_size[2])
    if gw > 1e-6 and gd > 1e-6 and gh > 1e-6:
        nw, nd, nh = float(node_size[0]), float(node_size[1]), float(node_size[2])
        if nw < 0.12 * gw and nd < 0.12 * gd and nh < 0.12 * gh:
            return True

    return False


def nudge_planes_away_from_thin_walls(
    planes: List[float],
    wall_intervals: List[Tuple[float, float]],
    min_bound: float,
    max_bound: float,
    thin_threshold: float = 30.0,
) -> List[float]:
    """Dịch các mặt cắt rơi vào bên trong vách mỏng (<= thin_threshold mm) ra ngay ngoài mép gần nhất."""
    if not planes:
        return []

    thin_walls: List[Tuple[float, float]] = []
    for a_raw, b_raw in wall_intervals:
        a = min(float(a_raw), float(b_raw))
        b = max(float(a_raw), float(b_raw))
        thickness = b - a
        if 1e-6 < thickness <= float(thin_threshold):
            thin_walls.append((a, b))

    if not thin_walls:
        return [float(p) for p in planes]

    lo = float(min_bound) + 1.0
    hi = float(max_bound) - 1.0

    def _clamp(val: float) -> float:
        if hi > lo:
            return max(lo, min(hi, val))
        return val

    def _inside_any(val: float) -> Optional[Tuple[float, float]]:
        for a, b in thin_walls:
            if a - 1e-6 <= val <= b + 1e-6:
                return (a, b)
        return None

    nudged: List[float] = []
    for raw_p in planes:
        p = float(raw_p)
        hit = _inside_any(p)
        if hit is None:
            nudged.append(p)
            continue
        a, b = hit
        if (p - a) <= (b - p):
            primary = _clamp(a - 5.0)
            alternate = _clamp(b + 5.0)
        else:
            primary = _clamp(b + 5.0)
            alternate = _clamp(a - 5.0)
        if _inside_any(primary) is None:
            nudged.append(primary)
        elif _inside_any(alternate) is None:
            nudged.append(alternate)
        else:
            nudged.append(primary)

    return nudged


def _is_preview_node(node: Any) -> bool:
    return str(getattr(node, "name", "") or "").startswith(SLICE_PREVIEW_PREFIX)


def expand_target_nodes(rt: Any, nodes: List[Any]) -> List[Any]:
    """Duyệt đệ quy Group đóng, Dummy và MOC_ROOT để thu thập toàn bộ node hình học thực."""
    result: List[Any] = []
    seen_ids: Dict[int, bool] = {}
    queue: List[Any] = list(nodes or [])

    while queue:
        node = queue.pop(0)
        if node is None:
            continue
        nid = id(node)
        if nid in seen_ids:
            continue
        seen_ids[nid] = True

        if _is_preview_node(node):
            continue

        children = getattr(node, "children", None)
        if children:
            try:
                for child in list(children):
                    if child is not None and id(child) not in seen_ids:
                        queue.append(child)
            except Exception:
                pass

        if _is_dummy_or_group_head(rt, node):
            continue

        result.append(node)

    return result


def _extract_axis_intervals(
    nodes: List[Any],
) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]], List[Tuple[float, float]]]:
    xs: List[Tuple[float, float]] = []
    ys: List[Tuple[float, float]] = []
    zs: List[Tuple[float, float]] = []
    for node in nodes:
        n_min = getattr(node, "min", None)
        n_max = getattr(node, "max", None)
        if n_min is None or n_max is None:
            continue
        xs.append((float(n_min.x), float(n_max.x)))
        ys.append((float(n_min.y), float(n_max.y)))
        zs.append((float(n_min.z), float(n_max.z)))
    return xs, ys, zs


def measure_nodes_bbox(nodes: List[Any], rt: Any = None) -> Dict[str, Any]:
    """Đo bounding box tổng hợp (min, max, width, depth, height) của cụm node (hỗ trợ Group đóng/MOC_ROOT)."""
    if not nodes:
        raise ValueError("Danh sách node rỗng, không thể đo kích thước cụm đối tượng.")

    expanded = expand_target_nodes(rt, nodes)
    measure_targets = expanded if expanded else [n for n in nodes if not _is_preview_node(n)]

    min_x: Optional[float] = None
    min_y: Optional[float] = None
    min_z: Optional[float] = None
    max_x: Optional[float] = None
    max_y: Optional[float] = None
    max_z: Optional[float] = None

    for node in measure_targets:
        n_min = getattr(node, "min", None)
        n_max = getattr(node, "max", None)
        if n_min is None or n_max is None:
            continue
        nx0, ny0, nz0 = float(n_min.x), float(n_min.y), float(n_min.z)
        nx1, ny1, nz1 = float(n_max.x), float(n_max.y), float(n_max.z)
        min_x = nx0 if min_x is None else min(min_x, nx0)
        min_y = ny0 if min_y is None else min(min_y, ny0)
        min_z = nz0 if min_z is None else min(min_z, nz0)
        max_x = nx1 if max_x is None else max(max_x, nx1)
        max_y = ny1 if max_y is None else max(max_y, ny1)
        max_z = nz1 if max_z is None else max(max_z, nz1)

    if (
        min_x is None
        or min_y is None
        or min_z is None
        or max_x is None
        or max_y is None
        or max_z is None
    ):
        raise ValueError("Các node được chọn không có thuộc tính bounding box (min/max).")

    return {
        "min": (min_x, min_y, min_z),
        "max": (max_x, max_y, max_z),
        "min_x": min_x,
        "min_y": min_y,
        "min_z": min_z,
        "max_x": max_x,
        "max_y": max_y,
        "max_z": max_z,
        "width": max_x - min_x,
        "depth": max_y - min_y,
        "height": max_z - min_z,
    }


def _resolve_undo_ctx(
    undo_ctx_factory: Optional[Callable[[str], Any]],
    label: str = "MOC_SmartResize",
) -> Any:
    if undo_ctx_factory is not None:
        return undo_ctx_factory(label)
    try:
        import pymxs  # type: ignore

        return pymxs.undo(True, label)
    except ImportError:
        return contextlib.nullcontext()


def _is_dummy_or_group_head(rt: Any, node: Any) -> bool:
    if bool(getattr(node, "is_group_head", False)) or bool(getattr(node, "is_dummy", False)):
        return True

    if rt is not None and hasattr(rt, "isGroupHead"):
        try:
            if bool(rt.isGroupHead(node)):
                return True
        except Exception:
            pass

    if rt is not None and hasattr(rt, "classOf"):
        try:
            cls_name = str(rt.classOf(node)).strip().lower()
            if cls_name in ("dummy", "grouphead", "helper"):
                return True
        except Exception:
            pass

    node_cls = str(getattr(node, "class_name", "")).strip().lower()
    if node_cls in ("dummy", "grouphead", "helper"):
        return True

    return False


def clear_slice_preview_planes(rt: Any) -> int:
    """Xóa toàn bộ mặt cắt xem trước mang tiền tố MOC_SLICE_PREVIEW_ khỏi scene."""
    if rt is None or not hasattr(rt, "objects"):
        return 0
    try:
        scene_objects = list(rt.objects)
    except Exception:
        return 0

    is_valid = getattr(rt, "isValidNode", None)
    deleted_count = 0
    for node in scene_objects:
        if not _is_preview_node(node):
            continue
        try:
            if is_valid is not None and not is_valid(node):
                continue
            if hasattr(rt, "delete"):
                rt.delete(node)
                deleted_count += 1
        except Exception:
            continue
    return deleted_count


def create_slice_preview_planes(
    rt: Any,
    nodes: List[Any],
    slices_x: int = 1,
    slices_y: int = 1,
    slices_z: int = 1,
    margin_ratio: float = 0.15,
) -> List[str]:
    """Dựng các mặt phẳng xem trước vị trí cắt 9-Slice/Multi-Slice trên Viewport 3ds Max."""
    clear_slice_preview_planes(rt)
    geom_nodes = expand_target_nodes(rt, nodes)
    if not geom_nodes:
        return []

    bbox = measure_nodes_bbox(geom_nodes, rt=rt)
    xs, ys, zs = _extract_axis_intervals(geom_nodes)

    planes_x = nudge_planes_away_from_thin_walls(
        compute_slice_planes(bbox["min_x"], bbox["max_x"], slices_x, margin_ratio),
        xs,
        bbox["min_x"],
        bbox["max_x"],
    )
    planes_y = nudge_planes_away_from_thin_walls(
        compute_slice_planes(bbox["min_y"], bbox["max_y"], slices_y, margin_ratio),
        ys,
        bbox["min_y"],
        bbox["max_y"],
    )
    planes_z = nudge_planes_away_from_thin_walls(
        compute_slice_planes(bbox["min_z"], bbox["max_z"], slices_z, margin_ratio),
        zs,
        bbox["min_z"],
        bbox["max_z"],
    )

    if not hasattr(rt, "Plane"):
        return []

    cx = (bbox["min_x"] + bbox["max_x"]) / 2.0
    cy = (bbox["min_y"] + bbox["max_y"]) / 2.0
    cz = (bbox["min_z"] + bbox["max_z"]) / 2.0
    w_pad = float(bbox["width"]) + 40.0
    d_pad = float(bbox["depth"]) + 40.0
    h_pad = float(bbox["height"]) + 40.0

    created_names: List[str] = []

    def _spawn_plane(
        plane_name: str,
        width: float,
        length: float,
        pos_xyz: Tuple[float, float, float],
        rot_xyz: Tuple[float, float, float],
        color_rgb: Tuple[int, int, int],
    ) -> None:
        plane = rt.Plane(
            name=plane_name,
            width=max(10.0, float(width)),
            length=max(10.0, float(length)),
            widthsegs=1,
            lengthsegs=1,
        )
        if hasattr(rt, "EulerAngles") and hasattr(plane, "rotation"):
            try:
                plane.rotation = rt.EulerAngles(rot_xyz[0], rot_xyz[1], rot_xyz[2])
            except Exception:
                pass
        if hasattr(rt, "Point3"):
            try:
                plane.pos = rt.Point3(pos_xyz[0], pos_xyz[1], pos_xyz[2])
            except Exception:
                pass
        try:
            setattr(plane, "xray", True)
        except Exception:
            pass
        if hasattr(rt, "Color"):
            try:
                setattr(plane, "wirecolor", rt.Color(color_rgb[0], color_rgb[1], color_rgb[2]))
            except Exception:
                pass
        created_names.append(getattr(plane, "name", plane_name))

    for idx, px in enumerate(planes_x, start=1):
        _spawn_plane(
            f"{SLICE_PREVIEW_PREFIX}X_{idx}",
            h_pad,
            d_pad,
            (px, cy, cz),
            (0.0, 90.0, 0.0),
            (255, 80, 80),
        )
    for idx, py in enumerate(planes_y, start=1):
        _spawn_plane(
            f"{SLICE_PREVIEW_PREFIX}Y_{idx}",
            w_pad,
            h_pad,
            (cx, py, cz),
            (90.0, 0.0, 0.0),
            (80, 220, 120),
        )
    for idx, pz in enumerate(planes_z, start=1):
        _spawn_plane(
            f"{SLICE_PREVIEW_PREFIX}Z_{idx}",
            w_pad,
            d_pad,
            (cx, cy, pz),
            (0.0, 0.0, 0.0),
            (80, 160, 255),
        )

    return created_names


def _is_editable_poly(rt: Any, node: Any) -> bool:
    if bool(getattr(node, "is_editable_poly", False)):
        return True
    if hasattr(rt, "classOf"):
        try:
            cls_name = str(rt.classOf(node)).strip().lower()
            if cls_name in ("editable_poly", "editable poly"):
                return True
        except Exception:
            pass
    return False


def smart_resize_nodes(
    rt: Any,
    nodes: List[Any],
    target_w: Optional[float] = None,
    target_d: Optional[float] = None,
    target_h: Optional[float] = None,
    slices_x: int = 1,
    slices_y: int = 1,
    slices_z: int = 1,
    margin_ratio: float = 0.15,
    protect_rigid: bool = True,
    auto_uvw: bool = True,
    uvw_tile_mm: float = 1000.0,
    undo_ctx_factory: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """Co giãn thông minh cụm đối tượng 3ds Max bằng dời vertex theo mặt cắt (9-Slice / Multi-Slice)."""
    validate_system_units(rt)

    geom_nodes = expand_target_nodes(rt, nodes)
    bbox = measure_nodes_bbox(geom_nodes if geom_nodes else nodes, rt=rt)
    cur_w = float(bbox["width"])
    cur_d = float(bbox["depth"])
    cur_h = float(bbox["height"])

    if target_w is not None and float(target_w) <= 0.0:
        raise ValueError(f"Kích thước đích W phải > 0 (nhận {target_w}).")
    if target_d is not None and float(target_d) <= 0.0:
        raise ValueError(f"Kích thước đích D phải > 0 (nhận {target_d}).")
    if target_h is not None and float(target_h) <= 0.0:
        raise ValueError(f"Kích thước đích H phải > 0 (nhận {target_h}).")

    dx = (float(target_w) - cur_w) if target_w is not None else 0.0
    dy = (float(target_d) - cur_d) if target_d is not None else 0.0
    dz = (float(target_h) - cur_h) if target_h is not None else 0.0

    if abs(dx) <= 1e-6 and abs(dy) <= 1e-6 and abs(dz) <= 1e-6:
        clear_slice_preview_planes(rt)
        return {
            "old_size": (cur_w, cur_d, cur_h),
            "new_size": (cur_w, cur_d, cur_h),
            "meshes_processed": 0,
            "rigid_nodes_moved": 0,
            "vertices_moved": 0,
            "skipped_no_change": True,
        }

    xs, ys, zs = _extract_axis_intervals(geom_nodes)
    planes_x = nudge_planes_away_from_thin_walls(
        compute_slice_planes(bbox["min_x"], bbox["max_x"], slices_x, margin_ratio),
        xs,
        bbox["min_x"],
        bbox["max_x"],
    )
    planes_y = nudge_planes_away_from_thin_walls(
        compute_slice_planes(bbox["min_y"], bbox["max_y"], slices_y, margin_ratio),
        ys,
        bbox["min_y"],
        bbox["max_y"],
    )
    planes_z = nudge_planes_away_from_thin_walls(
        compute_slice_planes(bbox["min_z"], bbox["max_z"], slices_z, margin_ratio),
        zs,
        bbox["min_z"],
        bbox["max_z"],
    )

    group_size = (cur_w, cur_d, cur_h)
    meshes_processed = 0
    rigid_nodes_moved = 0
    vertices_moved = 0

    undo_ctx = _resolve_undo_ctx(undo_ctx_factory, "MOC_SmartResize")
    if hasattr(rt, "disableSceneRedraw"):
        rt.disableSceneRedraw()

    try:
        with undo_ctx:
            rigid_targets: List[Tuple[Any, float, float, float]] = []
            mesh_targets: List[Any] = []

            for node in geom_nodes:
                n_min = getattr(node, "min", None)
                n_max = getattr(node, "max", None)
                if n_min is None or n_max is None:
                    continue

                n_min_x, n_min_y, n_min_z = float(n_min.x), float(n_min.y), float(n_min.z)
                n_max_x, n_max_y, n_max_z = float(n_max.x), float(n_max.y), float(n_max.z)
                node_size = (n_max_x - n_min_x, n_max_y - n_min_y, n_max_z - n_min_z)
                node_name = str(getattr(node, "name", ""))

                if protect_rigid and is_rigid_detail_node(node_name, node_size, group_size):
                    cx = (n_min_x + n_max_x) / 2.0
                    cy = (n_min_y + n_max_y) / 2.0
                    cz = (n_min_z + n_max_z) / 2.0
                    rigid_targets.append((node, cx, cy, cz))
                else:
                    mesh_targets.append(node)

            if (
                mesh_targets
                and hasattr(rt, "InstanceMgr")
                and hasattr(rt.InstanceMgr, "MakeObjectsUnique")
            ):
                try:
                    unique_mode = rt.name("individual") if hasattr(rt, "name") else "individual"
                    rt.InstanceMgr.MakeObjectsUnique(list(mesh_targets), unique_mode)
                except Exception:
                    pass

            for node, cx, cy, cz in rigid_targets:
                nx = shift_coord_by_slices(cx, dx, planes_x)
                ny = shift_coord_by_slices(cy, dy, planes_y)
                nz = shift_coord_by_slices(cz, dz, planes_z)
                pos = node.pos
                node.pos = rt.Point3(
                    float(pos.x) + (nx - cx),
                    float(pos.y) + (ny - cy),
                    float(pos.z) + (nz - cz),
                )
                rigid_nodes_moved += 1

            for node in mesh_targets:
                if not _is_editable_poly(rt, node) and hasattr(rt, "convertToPoly"):
                    rt.convertToPoly(node)

                num_verts = int(rt.polyop.getNumVerts(node))
                node_verts_changed = 0
                for vi in range(1, num_verts + 1):
                    v = rt.polyop.getVert(node, vi)
                    vx, vy, vz = float(v.x), float(v.y), float(v.z)
                    nx = shift_coord_by_slices(vx, dx, planes_x)
                    ny = shift_coord_by_slices(vy, dy, planes_y)
                    nz = shift_coord_by_slices(vz, dz, planes_z)
                    if abs(nx - vx) > 1e-9 or abs(ny - vy) > 1e-9 or abs(nz - vz) > 1e-9:
                        rt.polyop.setVert(node, vi, rt.Point3(nx, ny, nz))
                        node_verts_changed += 1

                vertices_moved += node_verts_changed
                meshes_processed += 1

                if (
                    auto_uvw
                    and node_verts_changed > 0
                    and hasattr(rt, "Uvwmap")
                    and hasattr(rt, "addModifier")
                ):
                    uvw_mod = rt.Uvwmap(
                        maptype=4,
                        length=float(uvw_tile_mm),
                        width=float(uvw_tile_mm),
                        height=float(uvw_tile_mm),
                    )
                    rt.addModifier(node, uvw_mod)
    finally:
        clear_slice_preview_planes(rt)
        if hasattr(rt, "enableSceneRedraw"):
            rt.enableSceneRedraw()
        if hasattr(rt, "completeRedraw"):
            rt.completeRedraw()

    return {
        "old_size": (cur_w, cur_d, cur_h),
        "new_size": (cur_w + dx, cur_d + dy, cur_h + dz),
        "meshes_processed": meshes_processed,
        "rigid_nodes_moved": rigid_nodes_moved,
        "vertices_moved": vertices_moved,
        "skipped_no_change": False,
    }
