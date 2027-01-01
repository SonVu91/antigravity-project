"""Parse standardized site survey DXF (or JSON) into normalized SiteIR."""

from __future__ import annotations

import io
import json
import math
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple

import ezdxf
from shapely.geometry import Polygon

from core.schemas import (
    FloorMode,
    KitchenCounterMode,
    ObstacleIR,
    OpeningIR,
    Point2D,
    SiteArchetype,
    SiteIR,
)

SITE_LAYERS = {
    "SITE_BOUNDARY": 1,   # Red: closed interior perimeter
    "SITE_WALL": 7,       # White: existing walls
    "SITE_OBSTACLE": 5,   # Blue: columns / stairs
    "SITE_FRONTAGE": 3,   # Green: frontage / main entrance edge
    "SITE_MEP_SHAFT": 6,  # Magenta: existing plumbing / electric shaft
}


def create_site_template_dxf(
    output_path: Path,
    width_mm: float = 5500.0,
    depth_mm: float = 12000.0,
) -> Path:
    """Create a clean DXF site template with the 5 standard convention layers."""
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm

    for lname, aci in SITE_LAYERS.items():
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    msp = doc.modelspace()
    # Sample rectangular boundary (5.5m x 12m) so architect sees the exact convention
    msp.add_lwpolyline(
        [(0, 0), (width_mm, 0), (width_mm, depth_mm), (0, depth_mm)],
        close=True,
        dxfattribs={"layer": "SITE_BOUNDARY"},
    )
    # Frontage line along bottom Y = 0
    msp.add_line(
        (0, 0),
        (width_mm, 0),
        dxfattribs={"layer": "SITE_FRONTAGE"},
    )
    # Sample structural column obstacle
    msp.add_lwpolyline(
        [(0, 5800), (300, 5800), (300, 6200), (0, 6200)],
        close=True,
        dxfattribs={"layer": "SITE_OBSTACLE"},
    )
    # Sample MEP shaft at rear-left
    msp.add_circle(
        (400, depth_mm - 400),
        radius=200,
        dxfattribs={"layer": "SITE_MEP_SHAFT"},
    )

    doc.saveas(str(output_path))
    return output_path


def _extract_closed_polygons(msp, layer_names: Tuple[str, ...]) -> List[List[Point2D]]:
    polys: List[List[Point2D]] = []
    targets = {ln.lower() for ln in layer_names}
    for ent in msp:
        if ent.dxf.get("layer", "").lower() not in targets:
            continue
        if ent.dxftype() == "LWPOLYLINE":
            pts = [(float(p[0]), float(p[1])) for p in ent.get_points("xy")]
            if len(pts) >= 3:
                if pts[0] == pts[-1] and len(pts) > 3:
                    pts = pts[:-1]
                polys.append(pts)
    return polys


def _rotate_translate_pts(
    pts: List[Point2D],
    origin: Point2D,
    angle_rad: float,
) -> List[Point2D]:
    ox, oy = origin
    ca = math.cos(-angle_rad)
    sa = math.sin(-angle_rad)
    out: List[Point2D] = []
    for x, y in pts:
        dx = x - ox
        dy = y - oy
        rx = dx * ca - dy * sa
        ry = dx * sa + dy * ca
        out.append((round(rx, 2), round(ry, 2)))
    return out


def _classify_archetype(frontage_w: float, depth: float, area_m2: float) -> SiteArchetype:
    bbox_area_m2 = (frontage_w * depth) / 1_000_000.0
    if bbox_area_m2 > 0 and (area_m2 / bbox_area_m2) < 0.80:
        return "IRREGULAR_L"
    if frontage_w < 4500.0:
        return "TUBE_NARROW"
    if frontage_w > 6500.0:
        return "WIDE_SHOP"
    return "MEDIUM_RECT"


def parse_site_dxf(
    dxf_path: Path,
    site_id: Optional[str] = None,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
) -> SiteIR:
    """Parse a site DXF into a normalized SiteIR (frontage aligned on Y=0, min_x=0)."""
    dxf_path = Path(dxf_path).resolve()
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    # 1. Extract boundary polygon
    boundary_candidates = _extract_closed_polygons(msp, ("SITE_BOUNDARY",))
    if not boundary_candidates:
        boundary_candidates = _extract_closed_polygons(msp, ("SITE_WALL", "Tuong", "WALL"))
    if not boundary_candidates:
        raise ValueError(
            f"No closed boundary polygon found on SITE_BOUNDARY or SITE_WALL in {dxf_path}"
        )

    # Pick largest polygon by area
    boundary_pts = max(boundary_candidates, key=lambda pts: Polygon(pts).area)

    # 2. Extract frontage edge (default: bottom-most horizontal span of boundary)
    frontage_seg: Optional[Tuple[Point2D, Point2D]] = None
    for ent in msp:
        if ent.dxf.get("layer", "").lower() == "site_frontage":
            if ent.dxftype() == "LINE":
                s = ent.dxf.start
                e = ent.dxf.end
                frontage_seg = ((float(s.x), float(s.y)), (float(e.x), float(e.y)))
                break
            if ent.dxftype() == "LWPOLYLINE":
                pts = list(ent.get_points("xy"))
                if len(pts) >= 2:
                    frontage_seg = ((float(pts[0][0]), float(pts[0][1])), (float(pts[-1][0]), float(pts[-1][1])))
                    break

    if frontage_seg is None:
        xs = [p[0] for p in boundary_pts]
        ys = [p[1] for p in boundary_pts]
        frontage_seg = ((min(xs), min(ys)), (max(xs), min(ys)))

    # 3. Extract obstacles & MEP shafts
    obstacle_polys = _extract_closed_polygons(msp, ("SITE_OBSTACLE",))
    mep_points: List[Point2D] = []
    for ent in msp:
        if ent.dxf.get("layer", "").lower() == "site_mep_shaft":
            if ent.dxftype() == "CIRCLE":
                c = ent.dxf.center
                mep_points.append((float(c.x), float(c.y)))
            elif ent.dxftype() == "POINT":
                loc = ent.dxf.location
                mep_points.append((float(loc.x), float(loc.y)))
            elif ent.dxftype() == "LWPOLYLINE":
                pts = [(float(p[0]), float(p[1])) for p in ent.get_points("xy")]
                if len(pts) >= 3:
                    c = Polygon(pts).centroid
                    mep_points.append((float(c.x), float(c.y)))

    # 4. Normalize coordinate frame so frontage lies on Y = 0 and interior is in Y > 0
    (fx1, fy1), (fx2, fy2) = frontage_seg
    angle = math.atan2(fy2 - fy1, fx2 - fx1)
    rot_boundary = _rotate_translate_pts(boundary_pts, (fx1, fy1), angle)
    # If polygon centroid has negative Y, flip by 180 degrees around frontage midpoint
    if Polygon(rot_boundary).centroid.y < 0:
        angle += math.pi
        rot_boundary = _rotate_translate_pts(boundary_pts, (fx2, fy2), angle)
        origin = (fx2, fy2)
    else:
        origin = (fx1, fy1)

    rot_frontage = _rotate_translate_pts([frontage_seg[0], frontage_seg[1]], origin, angle)
    rot_obstacles = [_rotate_translate_pts(op, origin, angle) for op in obstacle_polys]
    rot_mep = _rotate_translate_pts(mep_points, origin, angle)

    # Shift so min_x = 0, min_y = 0
    min_x = min(p[0] for p in rot_boundary)
    min_y = min(p[1] for p in rot_boundary)
    shift = lambda pts: [(round(x - min_x, 2), round(y - min_y, 2)) for x, y in pts]

    norm_boundary = shift(rot_boundary)
    norm_frontage_pts = shift(rot_frontage)
    if norm_frontage_pts[0][0] > norm_frontage_pts[1][0]:
        norm_frontage_pts = [norm_frontage_pts[1], norm_frontage_pts[0]]
    norm_frontage = (norm_frontage_pts[0], norm_frontage_pts[1])
    norm_obstacles = [
        ObstacleIR(kind="COLUMN", polygon=shift(op)) for op in rot_obstacles if len(op) >= 3
    ]
    norm_mep = shift(rot_mep)

    poly = Polygon(norm_boundary)
    bx1, by1, bx2, by2 = poly.bounds
    frontage_w = round(
        math.hypot(norm_frontage[1][0] - norm_frontage[0][0], norm_frontage[1][1] - norm_frontage[0][1]),
        1,
    )
    depth = round(by2 - by1, 1)
    area_m2 = round(poly.area / 1_000_000.0, 2)
    archetype = _classify_archetype(frontage_w, depth, area_m2)

    # Default main entrance opening (1400mm centered on frontage, or 40% of frontage)
    door_w = min(1600.0, max(1000.0, round(frontage_w * 0.3, 0)))
    mid_x = 0.5 * (norm_frontage[0][0] + norm_frontage[1][0])
    openings = [
        OpeningIR(
            kind="MAIN_DOOR",
            start=(round(mid_x - door_w / 2, 1), 0.0),
            end=(round(mid_x + door_w / 2, 1), 0.0),
            width_mm=door_w,
        )
    ]

    return SiteIR(
        site_id=site_id or dxf_path.stem,
        boundary_polygon=norm_boundary,
        frontage_edge=norm_frontage,
        frontage_w_mm=frontage_w,
        depth_mm=depth,
        area_m2=area_m2,
        openings=openings,
        obstacles=norm_obstacles,
        existing_mep=norm_mep,
        site_archetype=archetype,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
    )


def _is_v14_vertex_list(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) > 0
        and isinstance(value[0], dict)
        and "x" in value[0]
        and "y" in value[0]
    )


def _room_polygon_area(room: dict) -> float:
    raw_verts = room.get("vertices") or []
    if not _is_v14_vertex_list(raw_verts) or len(raw_verts) < 3:
        return 0.0
    pts = [(float(v["x"]), float(v["y"])) for v in raw_verts]
    return float(Polygon(pts).area)


def _make_column_polygon(item: dict) -> Tuple[List[Point2D], Point2D]:
    cx = float(item.get("x", 0.0))
    cy = float(item.get("y", 0.0))
    w = float(item.get("width", 0.0))
    d = float(item.get("depth", 0.0))
    rot = math.radians(float(item.get("rotationDeg") or 0.0))
    cr = math.cos(rot)
    sr = math.sin(rot)

    if str(item.get("shape", "rect")).lower() == "round":
        rx = w / 2.0
        ry = d / 2.0
        local_pts = [
            (rx * math.cos(2.0 * math.pi * i / 12.0), ry * math.sin(2.0 * math.pi * i / 12.0))
            for i in range(12)
        ]
    else:
        hw = w / 2.0
        hd = d / 2.0
        local_pts = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]

    poly = [
        (cx + lx * cr - ly * sr, cy + lx * sr + ly * cr)
        for lx, ly in local_pts
    ]
    return poly, (cx, cy)


def _parse_room_data_v14(
    room: dict,
    site_id: str,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
) -> SiteIR:
    raw_verts = room.get("vertices") or []
    if len(raw_verts) < 3:
        raise ValueError("RoomData v1.4 must contain at least 3 vertices")

    boundary_pts: List[Point2D] = [(float(v["x"]), float(v["y"])) for v in raw_verts]
    v_map = {
        v["id"]: (float(v["x"]), float(v["y"]))
        for v in raw_verts
        if isinstance(v, dict) and "id" in v
    }

    walls = room.get("walls") or []

    # 1. Pick frontage edge: (1) longest isFacade wall, (2) wall with widest door, (3) bottom bbox edge
    frontage_wall: Optional[dict] = None
    frontage_seg: Optional[Tuple[Point2D, Point2D]] = None

    def _wall_endpoints(wall: dict) -> Optional[Tuple[Point2D, Point2D]]:
        p1 = v_map.get(wall.get("startVertexId"))
        p2 = v_map.get(wall.get("endVertexId"))
        if p1 is None or p2 is None:
            return None
        return (p1, p2)

    facade_candidates: List[Tuple[float, dict, Tuple[Point2D, Point2D]]] = []
    for wall in walls:
        if not isinstance(wall, dict):
            continue
        if wall.get("isFacade") is True:
            ep = _wall_endpoints(wall)
            if ep is not None:
                length = math.hypot(ep[1][0] - ep[0][0], ep[1][1] - ep[0][1])
                if length > 1e-6:
                    facade_candidates.append((length, wall, ep))
    if facade_candidates:
        _, frontage_wall, frontage_seg = max(facade_candidates, key=lambda t: t[0])

    if frontage_seg is None:
        door_candidates: List[Tuple[float, dict, Tuple[Point2D, Point2D]]] = []
        for wall in walls:
            if not isinstance(wall, dict):
                continue
            ep = _wall_endpoints(wall)
            if ep is None:
                continue
            length = math.hypot(ep[1][0] - ep[0][0], ep[1][1] - ep[0][1])
            if length <= 1e-6:
                continue
            for op in wall.get("openings") or []:
                if isinstance(op, dict) and str(op.get("type", "")).lower() == "door":
                    door_candidates.append((float(op.get("width", 0.0)), wall, ep))
        if door_candidates:
            _, frontage_wall, frontage_seg = max(door_candidates, key=lambda t: t[0])

    if frontage_seg is None:
        xs = [p[0] for p in boundary_pts]
        ys = [p[1] for p in boundary_pts]
        frontage_seg = ((min(xs), min(ys)), (max(xs), min(ys)))

    # 2. Extract columns / shafts & MEP points
    raw_obstacles: List[Tuple[str, List[Point2D]]] = []
    mep_points: List[Point2D] = []
    for col in room.get("columns") or []:
        if not isinstance(col, dict):
            continue
        poly_pts, center = _make_column_polygon(col)
        if str(col.get("kind", "column")).lower() == "shaft":
            raw_obstacles.append(("MEP_SHAFT", poly_pts))
            mep_points.append(center)
        else:
            raw_obstacles.append(("COLUMN", poly_pts))

    # 3. Extract openings & wall-level MEP points
    raw_openings: List[Tuple[str, Point2D, Point2D, float]] = []
    for wall in walls:
        if not isinstance(wall, dict):
            continue
        ep = _wall_endpoints(wall)
        if ep is None:
            continue
        p1, p2 = ep
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        length = math.hypot(dx, dy)
        if length <= 1e-6:
            continue
        ux, uy = dx / length, dy / length
        is_front_wall = (wall is frontage_wall) or (wall.get("isFacade") is True)

        for op in wall.get("openings") or []:
            if not isinstance(op, dict):
                continue
            off = max(0.0, float(op.get("offsetFromStart", 0.0)))
            w = float(op.get("width", 1000.0))
            end_off = min(length, off + w)
            s = (p1[0] + ux * off, p1[1] + uy * off)
            e = (p1[0] + ux * end_off, p1[1] + uy * end_off)
            if str(op.get("type", "")).lower() == "window":
                op_kind = "WINDOW"
            elif is_front_wall:
                op_kind = "MAIN_DOOR"
            else:
                op_kind = "BACK_DOOR"
            raw_openings.append((op_kind, s, e, round(w, 1)))

        for mp in wall.get("mepPoints") or []:
            if not isinstance(mp, dict):
                continue
            off = float(mp.get("offsetFromStart", 0.0))
            mep_points.append((p1[0] + ux * off, p1[1] + uy * off))

    # Room-level MEP points
    for mp in room.get("mepPoints") or []:
        if isinstance(mp, dict) and "x" in mp and "y" in mp:
            mep_points.append((float(mp["x"]), float(mp["y"])))

    # 4. Normalize coordinate frame so frontage lies on Y=0 and interior is in Y>0
    (fx1, fy1), (fx2, fy2) = frontage_seg
    angle = math.atan2(fy2 - fy1, fx2 - fx1)
    rot_boundary = _rotate_translate_pts(boundary_pts, (fx1, fy1), angle)
    if Polygon(rot_boundary).centroid.y < 0:
        angle += math.pi
        origin = (fx2, fy2)
        rot_boundary = _rotate_translate_pts(boundary_pts, origin, angle)
    else:
        origin = (fx1, fy1)

    rot_frontage = _rotate_translate_pts([frontage_seg[0], frontage_seg[1]], origin, angle)
    rot_obstacles = [
        (kind, _rotate_translate_pts(op_pts, origin, angle))
        for kind, op_pts in raw_obstacles
    ]
    rot_openings = [
        (kind, _rotate_translate_pts([s, e], origin, angle), w)
        for kind, s, e, w in raw_openings
    ]
    rot_mep = _rotate_translate_pts(mep_points, origin, angle)

    min_x = min(p[0] for p in rot_boundary)
    min_y = min(p[1] for p in rot_boundary)
    shift = lambda pts: [(round(x - min_x, 2), round(y - min_y, 2)) for x, y in pts]

    norm_boundary = shift(rot_boundary)
    norm_frontage_pts = shift(rot_frontage)
    if norm_frontage_pts[0][0] > norm_frontage_pts[1][0]:
        norm_frontage_pts = [norm_frontage_pts[1], norm_frontage_pts[0]]
    norm_frontage = (norm_frontage_pts[0], norm_frontage_pts[1])

    norm_obstacles = [
        ObstacleIR(kind=kind, polygon=shift(op_pts))  # type: ignore[arg-type]
        for kind, op_pts in rot_obstacles
        if len(op_pts) >= 3
    ]
    norm_openings: List[OpeningIR] = []
    for kind, se, w in rot_openings:
        s_shift, e_shift = shift(se)
        norm_openings.append(
            OpeningIR(
                kind=kind,  # type: ignore[arg-type]
                start=s_shift,
                end=e_shift,
                width_mm=w,
            )
        )
    norm_mep = shift(rot_mep)

    poly = Polygon(norm_boundary)
    bx1, by1, bx2, by2 = poly.bounds
    frontage_w = round(
        math.hypot(norm_frontage[1][0] - norm_frontage[0][0], norm_frontage[1][1] - norm_frontage[0][1]),
        1,
    )
    depth = round(by2 - by1, 1)
    area_m2 = round(poly.area / 1_000_000.0, 2)
    archetype = _classify_archetype(frontage_w, depth, area_m2)

    if not any(op.kind == "MAIN_DOOR" for op in norm_openings):
        door_w = min(1600.0, max(1000.0, round(frontage_w * 0.3, 0)))
        mid_x = 0.5 * (norm_frontage[0][0] + norm_frontage[1][0])
        norm_openings.append(
            OpeningIR(
                kind="MAIN_DOOR",
                start=(round(mid_x - door_w / 2, 1), 0.0),
                end=(round(mid_x + door_w / 2, 1), 0.0),
                width_mm=door_w,
            )
        )

    return SiteIR(
        site_id=str(site_id),
        boundary_polygon=norm_boundary,
        frontage_edge=norm_frontage,
        frontage_w_mm=frontage_w,
        depth_mm=depth,
        area_m2=area_m2,
        openings=norm_openings,
        obstacles=norm_obstacles,
        existing_mep=norm_mep,
        site_archetype=archetype,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
    )


def parse_site_json(
    payload: dict,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteIR:
    """Parse site survey JSON (supports ProjectData/RoomData v1.4 and legacy flat JSON)."""
    # (a) ProjectData v1.4
    rooms = payload.get("rooms")
    if isinstance(rooms, list) and len(rooms) > 0:
        selected_room: Optional[dict] = None
        if room_id is not None:
            for r in rooms:
                if isinstance(r, dict) and (r.get("roomId") == room_id or r.get("id") == room_id):
                    selected_room = r
                    break
        if selected_room is None:
            dict_rooms = [r for r in rooms if isinstance(r, dict)]
            if not dict_rooms:
                raise ValueError("ProjectData v1.4 'rooms' does not contain valid room objects")
            selected_room = max(dict_rooms, key=_room_polygon_area)
        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        site_id = str(
            meta.get("name")
            or selected_room.get("name")
            or payload.get("projectId")
            or "site_survey"
        )
        return _parse_room_data_v14(
            selected_room,
            site_id=site_id,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
        )

    # (b) Single RoomData v1.4
    if _is_v14_vertex_list(payload.get("vertices")):
        site_id = str(payload.get("name") or payload.get("roomId") or "site_room")
        return _parse_room_data_v14(
            payload,
            site_id=site_id,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
        )

    # (c) Legacy flat JSON (100% backward compatible)
    site_id = str(payload.get("site_id") or payload.get("name") or "site_json")
    raw_poly = payload.get("boundary_polygon") or payload.get("polygon")
    if raw_poly and len(raw_poly) >= 3:
        pts: List[Point2D] = [(float(p[0]), float(p[1])) for p in raw_poly]
    else:
        w = float(payload.get("width_mm") or payload.get("frontage_w_mm") or 5500.0)
        d = float(payload.get("depth_mm") or 12000.0)
        pts = [(0.0, 0.0), (w, 0.0), (w, d), (0.0, d)]

    # Shift to min_x=0, min_y=0
    min_x = min(p[0] for p in pts)
    min_y = min(p[1] for p in pts)
    norm_boundary = [(round(x - min_x, 2), round(y - min_y, 2)) for x, y in pts]

    poly = Polygon(norm_boundary)
    bx1, by1, bx2, by2 = poly.bounds
    frontage_w = round(bx2 - bx1, 1)
    depth = round(by2 - by1, 1)
    area_m2 = round(poly.area / 1_000_000.0, 2)
    archetype = _classify_archetype(frontage_w, depth, area_m2)

    obstacles: List[ObstacleIR] = []
    for obs in payload.get("obstacles", []):
        o_pts = obs.get("polygon") if isinstance(obs, dict) else obs
        if o_pts and len(o_pts) >= 3:
            obstacles.append(
                ObstacleIR(
                    kind=obs.get("kind", "COLUMN") if isinstance(obs, dict) else "COLUMN",
                    polygon=[(round(float(p[0]) - min_x, 2), round(float(p[1]) - min_y, 2)) for p in o_pts],
                )
            )

    door_w = min(1600.0, max(1000.0, round(frontage_w * 0.3, 0)))
    mid_x = frontage_w / 2.0
    openings = [
        OpeningIR(
            kind="MAIN_DOOR",
            start=(round(mid_x - door_w / 2, 1), 0.0),
            end=(round(mid_x + door_w / 2, 1), 0.0),
            width_mm=door_w,
        )
    ]

    return SiteIR(
        site_id=site_id,
        boundary_polygon=norm_boundary,
        frontage_edge=((0.0, 0.0), (frontage_w, 0.0)),
        frontage_w_mm=frontage_w,
        depth_mm=depth,
        area_m2=area_m2,
        openings=openings,
        obstacles=obstacles,
        existing_mep=[],
        site_archetype=archetype,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
    )


def parse_site_survey_zip(
    raw_bytes: bytes,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteIR:
    """Read `project.json` from a `.survey.zip` archive in memory and parse it into SiteIR."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid .survey.zip archive: {exc}") from exc

    with zf:
        project_entry: Optional[str] = None
        for name in zf.namelist():
            norm_name = name.replace("\\", "/")
            if norm_name == "project.json" or norm_name.endswith("/project.json"):
                project_entry = name
                break
        if project_entry is None:
            raise ValueError("Missing project.json inside .survey.zip archive")
        try:
            payload = json.loads(zf.read(project_entry).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid UTF-8 JSON in {project_entry}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("project.json root must be a JSON object")

    return parse_site_json(
        payload,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
        room_id=room_id,
    )
