"""Parse standardized site survey DXF, App 8 DXF, DWG, JSON, or .survey.zip into normalized SiteIR."""

from __future__ import annotations

import io
import json
import math
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
from ezdxf import recover as ezdxf_recover
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from core.autocad_bridge import convert_dwg_to_dxf, find_accoreconsole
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

_APP8_WALL_LAYERS = {"01_tuong", "00_khung_vuong_90"}
_COMMON_WALL_LAYERS = (
    "SITE_BOUNDARY",
    "SITE_WALL",
    "Tuong",
    "WALL",
    "WALLS",
    "A-WALL",
    "A_WALL",
    "TUONG_BAO",
    "NET_TUONG",
    "BOUNDARY",
    "0",
)

_SUBCLASS_MAP = {
    "LINE": "AcDbLine",
    "LWPOLYLINE": "AcDbPolyline",
    "CIRCLE": "AcDbCircle",
    "ARC": "AcDbArc",
    "TEXT": "AcDbText",
    "MTEXT": "AcDbMText",
    "POINT": "AcDbPoint",
}


@dataclass
class RoomChoice:
    room_id: str
    name: str
    area_m2: float


@dataclass
class SiteInspectResult:
    site: SiteIR
    source_format: str
    rooms: List[RoomChoice] = field(default_factory=list)
    selected_room_id: Optional[str] = None
    warnings: List[str] = field(default_factory=list)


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
    msp.add_lwpolyline(
        [(0, 0), (width_mm, 0), (width_mm, depth_mm), (0, depth_mm)],
        close=True,
        dxfattribs={"layer": "SITE_BOUNDARY"},
    )
    msp.add_line(
        (0, 0),
        (width_mm, 0),
        dxfattribs={"layer": "SITE_FRONTAGE"},
    )
    msp.add_lwpolyline(
        [(0, 5800), (300, 5800), (300, 6200), (0, 6200)],
        close=True,
        dxfattribs={"layer": "SITE_OBSTACLE"},
    )
    msp.add_circle(
        (400, depth_mm - 400),
        radius=200,
        dxfattribs={"layer": "SITE_MEP_SHAFT"},
    )

    doc.saveas(str(output_path))
    return output_path


def _fix_utf8_mojibake(text: str) -> str:
    """Fix double-encoded UTF-8 read as Latin-1/CP1252 (common in AC1015 R2000 DXFs)."""
    if not text:
        return text
    try:
        fixed = text.encode("latin-1").decode("utf-8")
        return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _sanitize_minimal_dxf_text(raw_text: str) -> str:
    """Inject missing AcDbEntity/AcDb* subclass markers for minimal R2000 DXFs (e.g. App 8 SimpleDxfBuilder)."""
    lines = raw_text.splitlines()
    if len(lines) < 4:
        return raw_text

    pairs: List[Tuple[str, str]] = []
    i = 0
    while i + 1 < len(lines):
        pairs.append((lines[i].strip(), lines[i + 1].rstrip("\r\n")))
        i += 2

    # If the minimal DXF declares UTF-8 codepage with AC1015 (R2000), bump to AC1021 (R2007)
    # so ezdxf decodes UTF-8 Vietnamese TEXT entities properly instead of CP1252.
    has_utf8 = any(c == "3" and v.strip().upper() in ("UTF-8", "UTF8") for c, v in pairs[:40])
    if has_utf8:
        for k in range(min(20, len(pairs) - 1)):
            if pairs[k] == ("9", "$ACADVER") and pairs[k + 1][0] == "1" and pairs[k + 1][1].strip() == "AC1015":
                pairs[k + 1] = ("1", "AC1021")
                break

    out: List[str] = []
    in_entities = False
    idx = 0
    n = len(pairs)

    while idx < n:
        code, val = pairs[idx]
        if code == "0" and val.strip() == "SECTION" and idx + 1 < n and pairs[idx + 1][0] == "2":
            sec_name = pairs[idx + 1][1].strip()
            out.extend([code, val, pairs[idx + 1][0], pairs[idx + 1][1]])
            in_entities = sec_name == "ENTITIES"
            idx += 2
            continue
        if code == "0" and val.strip() == "ENDSEC":
            in_entities = False
            out.extend([code, val])
            idx += 1
            continue

        if in_entities and code == "0":
            etype = val.strip().upper()
            ent_tags: List[Tuple[str, str]] = []
            idx += 1
            while idx < n and pairs[idx][0] != "0":
                ent_tags.append(pairs[idx])
                idx += 1

            has_subclass = any(c == "100" for c, _ in ent_tags)
            subclass = _SUBCLASS_MAP.get(etype)
            out.extend(["0", etype])
            if not has_subclass and subclass:
                entity_common: List[Tuple[str, str]] = []
                entity_specific: List[Tuple[str, str]] = []
                for tc, tv in ent_tags:
                    if tc in ("5", "8", "6", "62", "48", "370"):
                        entity_common.append((tc, tv))
                    else:
                        entity_specific.append((tc, tv))
                out.extend(["100", "AcDbEntity"])
                for tc, tv in entity_common:
                    out.extend([tc, tv])
                out.extend(["100", subclass])
                for tc, tv in entity_specific:
                    out.extend([tc, tv])
            else:
                for tc, tv in ent_tags:
                    out.extend([tc, tv])
            continue

        out.extend([code, val])
        idx += 1

    return "\r\n".join(out) + "\r\n"


def read_dxf_lenient(dxf_path: Path) -> Tuple[ezdxf.document.Drawing, List[str]]:
    """Read a DXF file robustly, falling back to recovery and minimal-DXF sanitization."""
    dxf_path = Path(dxf_path).resolve()
    warnings: List[str] = []
    try:
        return ezdxf.readfile(str(dxf_path)), warnings
    except Exception as first_err:
        try:
            doc, _ = ezdxf_recover.readfile(str(dxf_path))
            warnings.append("File DXF có sai chuẩn nhẹ, hệ thống đã tự khôi phục khi đọc.")
            return doc, warnings
        except Exception:
            try:
                raw_text = dxf_path.read_text(encoding="utf-8", errors="replace")
                sanitized = _sanitize_minimal_dxf_text(raw_text)
                doc, _ = ezdxf_recover.read(io.BytesIO(sanitized.encode("utf-8")))
                warnings.append("Đã tự chuẩn hóa cấu trúc DXF (tương thích file xuất từ App Đo Hiện Trạng).")
                return doc, warnings
            except Exception as final_err:
                raise ValueError(
                    f"Không thể đọc file DXF '{dxf_path.name}'. File có thể bị hỏng hoặc không phải định dạng DXF hợp lệ ({first_err})."
                ) from final_err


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
        elif ent.dxftype() == "POLYLINE":
            try:
                pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in ent.vertices]
                if len(pts) >= 3:
                    if pts[0] == pts[-1] and len(pts) > 3:
                        pts = pts[:-1]
                    polys.append(pts)
            except Exception:
                continue
    return polys


def _extract_polygonized_lines(msp, layer_names: Optional[Tuple[str, ...]] = None) -> List[List[Point2D]]:
    targets = {ln.lower() for ln in layer_names} if layer_names else None
    lines: List[LineString] = []
    for ent in msp:
        if targets is not None and ent.dxf.get("layer", "").lower() not in targets:
            continue
        etype = ent.dxftype()
        if etype == "LINE":
            s = ent.dxf.start
            e = ent.dxf.end
            p1 = (round(float(s.x), 1), round(float(s.y), 1))
            p2 = (round(float(e.x), 1), round(float(e.y), 1))
            if p1 != p2:
                lines.append(LineString([p1, p2]))
        elif etype == "LWPOLYLINE":
            pts = [(round(float(p[0]), 1), round(float(p[1]), 1)) for p in ent.get_points("xy")]
            for i in range(len(pts) - 1):
                if pts[i] != pts[i + 1]:
                    lines.append(LineString([pts[i], pts[i + 1]]))
            if ent.closed and len(pts) >= 3 and pts[-1] != pts[0]:
                lines.append(LineString([pts[-1], pts[0]]))
    if not lines:
        return []
    merged = unary_union(lines)
    out: List[List[Point2D]] = []
    for poly in polygonize(merged):
        if poly.area > 1e-3:
            coords = list(poly.exterior.coords)[:-1]
            if len(coords) >= 3:
                out.append([(float(x), float(y)) for x, y in coords])
    return out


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


def _detect_unit_scale(doc: ezdxf.document.Drawing, boundary_pts: List[Point2D]) -> Tuple[float, Optional[str]]:
    """Detect whether DXF coordinates are in mm, cm, or m and return scale factor to mm."""
    poly = Polygon(boundary_pts)
    bx1, by1, bx2, by2 = poly.bounds
    max_span = max(bx2 - bx1, by2 - by1)
    insunits = int(doc.header.get("$INSUNITS", 0) or 0)

    if max_span <= 0:
        return 1.0, None
    if max_span < 80.0:
        return 1000.0, "Phát hiện bản vẽ theo đơn vị mét (m) — đã tự quy đổi sang mm."
    if max_span < 250.0 and insunits == 5:
        return 10.0, "Phát hiện bản vẽ theo đơn vị cm — đã tự quy đổi sang mm."
    if insunits == 6 and max_span < 500.0:
        return 1000.0, "Phát hiện $INSUNITS = mét — đã tự quy đổi sang mm."
    return 1.0, None


def _project_quad_to_boundary_edge(
    quad_pts: List[Point2D],
    boundary_pts: List[Point2D],
) -> Optional[Tuple[int, Point2D, Point2D, float]]:
    """Project an opening rectangle onto the nearest boundary edge -> (edge_idx, start, end, width_mm)."""
    if len(quad_pts) < 3 or len(boundary_pts) < 3:
        return None
    q_poly = Polygon(quad_pts)
    if not q_poly.is_valid or q_poly.area <= 0:
        return None
    q_centroid = q_poly.centroid

    n = len(boundary_pts)
    best: Optional[Tuple[float, int, Point2D, Point2D, float]] = None
    for idx in range(n):
        p1 = boundary_pts[idx]
        p2 = boundary_pts[(idx + 1) % n]
        seg = LineString([p1, p2])
        edge_len = seg.length
        if edge_len < 100.0:
            continue
        dist = seg.distance(q_centroid)
        if dist > 450.0:
            continue
        ux = (p2[0] - p1[0]) / edge_len
        uy = (p2[1] - p1[1]) / edge_len
        ts = [((x - p1[0]) * ux + (y - p1[1]) * uy) for x, y in quad_pts]
        t_min = max(0.0, min(ts))
        t_max = min(edge_len, max(ts))
        w = t_max - t_min
        if w < 300.0:
            continue
        s_pt = (round(p1[0] + ux * t_min, 2), round(p1[1] + uy * t_min, 2))
        e_pt = (round(p1[0] + ux * t_max, 2), round(p1[1] + uy * t_max, 2))
        cand = (dist, idx, s_pt, e_pt, round(w, 1))
        if best is None or cand[0] < best[0]:
            best = cand

    if best is None:
        return None
    return best[1], best[2], best[3], best[4]


def _normalize_site_geometry(
    site_id: str,
    boundary_pts: List[Point2D],
    frontage_seg: Tuple[Point2D, Point2D],
    raw_obstacles: List[Tuple[str, List[Point2D]]],
    raw_openings: List[Tuple[str, Point2D, Point2D, float]],
    mep_points: List[Point2D],
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
) -> SiteIR:
    """Rotate & translate geometry so frontage lies on Y=0 and interior lies in Y>0, min_x=0."""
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
    rot_obstacles = [(kind, _rotate_translate_pts(op_pts, origin, angle)) for kind, op_pts in raw_obstacles]
    rot_openings = [(kind, _rotate_translate_pts([s, e], origin, angle), w) for kind, s, e, w in raw_openings]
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
                width_mm=round(w, 1),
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


def rotate_site_frontage(site: SiteIR, rotation_deg: int) -> SiteIR:
    """Rotate a normalized SiteIR by 0/90/180/270 deg so the user can pick which edge is frontage (Y=0)."""
    deg = int(rotation_deg) % 360
    if deg == 0:
        return site

    rad = math.radians(deg)
    ca = math.cos(rad)
    sa = math.sin(rad)

    def _rot(pts: List[Point2D]) -> List[Point2D]:
        return [(round(x * ca - y * sa, 2), round(x * sa + y * ca, 2)) for x, y in pts]

    rot_boundary = _rot(site.boundary_polygon)
    min_x = min(p[0] for p in rot_boundary)
    min_y = min(p[1] for p in rot_boundary)
    shift = lambda pts: [(round(x - min_x, 2), round(y - min_y, 2)) for x, y in pts]

    norm_boundary = shift(rot_boundary)
    poly = Polygon(norm_boundary)
    bx1, by1, bx2, by2 = poly.bounds
    frontage_w = round(bx2 - bx1, 1)
    depth = round(by2 - by1, 1)
    area_m2 = round(poly.area / 1_000_000.0, 2)
    archetype = _classify_archetype(frontage_w, depth, area_m2)

    # Compute frontage edge along bottom Y ~ 0
    bottom_pts = [p for p in norm_boundary if abs(p[1] - by1) <= 150.0]
    if len(bottom_pts) >= 2:
        fx1 = min(p[0] for p in bottom_pts)
        fx2 = max(p[0] for p in bottom_pts)
    else:
        fx1, fx2 = bx1, bx2
    norm_frontage = ((round(fx1, 2), round(by1, 2)), (round(fx2, 2), round(by1, 2)))
    frontage_w = round(abs(fx2 - fx1), 1) or round(bx2 - bx1, 1)

    norm_obstacles = [
        ObstacleIR(kind=obs.kind, polygon=shift(_rot(obs.polygon)))
        for obs in site.obstacles
    ]
    norm_mep = shift(_rot(site.existing_mep))

    norm_openings: List[OpeningIR] = []
    for op in site.openings:
        s_new, e_new = shift(_rot([op.start, op.end]))
        on_frontage = abs(s_new[1] - by1) <= 180.0 and abs(e_new[1] - by1) <= 180.0
        if op.kind == "WINDOW":
            new_kind = "WINDOW"
        elif on_frontage:
            new_kind = "MAIN_DOOR"
        else:
            new_kind = "BACK_DOOR"
        norm_openings.append(
            OpeningIR(kind=new_kind, start=s_new, end=e_new, width_mm=op.width_mm)  # type: ignore[arg-type]
        )

    return site.model_copy(
        update={
            "boundary_polygon": norm_boundary,
            "frontage_edge": norm_frontage,
            "frontage_w_mm": frontage_w,
            "depth_mm": depth,
            "area_m2": area_m2,
            "openings": norm_openings,
            "obstacles": norm_obstacles,
            "existing_mep": norm_mep,
            "site_archetype": archetype,
        }
    )


def _is_app8_dxf(doc: ezdxf.document.Drawing, msp) -> bool:
    layer_names = {l.dxf.name.lower() for l in doc.layers}
    if layer_names & _APP8_WALL_LAYERS:
        return True
    for ent in msp:
        if ent.dxf.get("layer", "").lower() in _APP8_WALL_LAYERS:
            return True
    return False


def _parse_app8_dxf_rooms(
    msp,
    default_site_id: str,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> Tuple[SiteIR, List[RoomChoice], str, List[str]]:
    """Parse DXF exported by Project 8 (`8. Web app do hien trang`), supporting single or multi-room files."""
    warnings: List[str] = []

    # 1. Collect unfolded elevation bounding boxes (09_MAT_DUNG) so we NEVER mix elevation doors/columns into floor plan
    elev_polys: List[Polygon] = []
    for pts in _extract_closed_polygons(msp, ("09_MAT_DUNG",)):
        p = Polygon(pts)
        if p.is_valid and p.area > 1000.0:
            elev_polys.append(p.buffer(150.0))

    def _in_elevation(geom) -> bool:
        return any(ep.intersects(geom) for ep in elev_polys)

    # 2. Extract room interior polygons from 01_TUONG wall quads (inner holes of unary_union) + fallback 00_KHUNG_VUONG_90
    wall_polys: List[Polygon] = []
    for pts in _extract_closed_polygons(msp, ("01_TUONG",)):
        p = Polygon(pts)
        if not p.is_valid:
            p = p.buffer(0)
        if p.is_valid and p.area > 100.0 and not _in_elevation(p):
            wall_polys.append(p)

    room_polygons: List[Polygon] = []
    if wall_polys:
        merged_walls = unary_union(wall_polys)
        components = list(merged_walls.geoms) if merged_walls.geom_type == "MultiPolygon" else [merged_walls]
        for comp in components:
            if comp.geom_type != "Polygon":
                continue
            for interior in comp.interiors:
                hole = Polygon(interior)
                if hole.is_valid and hole.area > 500_000.0:  # > 0.5 m2
                    room_polygons.append(hole)

    # Fallback / supplement from 00_KHUNG_VUONG_90 (e.g. curved walls where ARC walls don't close as LWPOLYLINE)
    for pts in _extract_closed_polygons(msp, ("00_KHUNG_VUONG_90",)):
        p = Polygon(pts)
        if not p.is_valid or p.area <= 500_000.0 or _in_elevation(p):
            continue
        if not any(rp.intersects(p) and rp.intersection(p).area > 0.5 * p.area for rp in room_polygons):
            room_polygons.append(p)

    if not room_polygons:
        raise ValueError(
            "File DXF từ App Đo Hiện Trạng chưa có phòng khép kín hợp lệ trên layer 01_TUONG hoặc 00_KHUNG_VUONG_90."
        )

    # Sort rooms top-to-bottom (higher Y first, matching App 8 layout order)
    room_polygons.sort(key=lambda p: -p.centroid.y)

    # 3. Extract room title texts from 08_TEXT
    title_texts: List[Tuple[str, Point]] = []
    for ent in msp:
        if ent.dxf.get("layer", "").lower() != "08_text":
            continue
        if ent.dxftype() in ("TEXT", "MTEXT"):
            txt = ent.dxf.text if ent.dxftype() == "TEXT" else ent.plain_text()
            txt = _fix_utf8_mojibake(str(txt or "").strip())
            if not txt or txt.upper().startswith("MAT DUNG"):
                continue
            if "S=" in txt or "m2" in txt.lower() or "Tran:" in txt:
                ins = ent.dxf.insert
                clean_name = re.split(r"\s*[—–-]\s*S=", txt, maxsplit=1)[0].strip() or txt
                title_texts.append((clean_name, Point(float(ins.x), float(ins.y))))

    # 4. Collect floor-plan doors, windows, obstacles, MEP points (excluding 09_MAT_DUNG elevations!)
    door_quads: List[List[Point2D]] = []
    window_quads: List[List[Point2D]] = []
    obstacle_items: List[Tuple[str, List[Point2D]]] = []
    mep_pts_all: List[Point2D] = []

    for pts in _extract_closed_polygons(msp, ("03_CUA_DI",)):
        p = Polygon(pts)
        if p.is_valid and p.area > 100.0 and not _in_elevation(p):
            door_quads.append(pts)

    for pts in _extract_closed_polygons(msp, ("04_CUA_SO",)):
        p = Polygon(pts)
        if p.is_valid and p.area > 100.0 and not _in_elevation(p):
            window_quads.append(pts)

    for pts in _extract_closed_polygons(msp, ("02_COT_HOPKT",)):
        p = Polygon(pts)
        if p.is_valid and p.area > 100.0 and not _in_elevation(p):
            obstacle_items.append(("COLUMN", pts))

    for ent in msp:
        layer_low = ent.dxf.get("layer", "").lower()
        if layer_low == "02_cot_hopkt" and ent.dxftype() == "CIRCLE":
            c = ent.dxf.center
            r = float(ent.dxf.radius)
            pt = Point(float(c.x), float(c.y))
            if r > 30.0 and not _in_elevation(pt):
                c_pts = [
                    (float(c.x) + r * math.cos(2 * math.pi * k / 12.0), float(c.y) + r * math.sin(2 * math.pi * k / 12.0))
                    for k in range(12)
                ]
                obstacle_items.append(("COLUMN", c_pts))
        elif layer_low == "06_mep_dien_nuoc" and ent.dxftype() == "CIRCLE":
            c = ent.dxf.center
            pt = Point(float(c.x), float(c.y))
            if not _in_elevation(pt):
                # Deduplicate concentric MEP rings (App 8 draws r=65 & r=95 for interior points)
                if not any(math.hypot(float(c.x) - mx, float(c.y) - my) < 25.0 for mx, my in mep_pts_all):
                    mep_pts_all.append((float(c.x), float(c.y)))

    # 5. Build RoomChoice list & pick target room
    room_entries: List[Tuple[str, str, Polygon]] = []
    for idx, rp in enumerate(room_polygons):
        rid = f"room_{idx + 1}"
        bx1, by1, bx2, by2 = rp.bounds
        matched_name: Optional[str] = None
        best_dist = 1e9
        for tname, tpt in title_texts:
            if (bx1 - 1000.0) <= tpt.x <= (bx2 + 1000.0) and (by2 - 500.0) <= tpt.y <= (by2 + 2500.0):
                d = tpt.distance(Point(bx1, by2))
                if d < best_dist:
                    best_dist = d
                    matched_name = tname
        rname = matched_name or (default_site_id if len(room_polygons) == 1 else f"Phòng {idx + 1}")
        room_entries.append((rid, rname, rp))

    choices = [
        RoomChoice(room_id=rid, name=rname, area_m2=round(rp.area / 1_000_000.0, 2))
        for rid, rname, rp in room_entries
    ]

    selected_entry = None
    if room_id:
        for entry in room_entries:
            if entry[0] == room_id:
                selected_entry = entry
                break
    if selected_entry is None:
        selected_entry = max(room_entries, key=lambda e: e[2].area)

    sel_id, sel_name, sel_poly = selected_entry
    boundary_pts = [(float(x), float(y)) for x, y in list(sel_poly.exterior.coords)[:-1]]

    # 6. Project doors & windows onto boundary edges of selected room
    n_edges = len(boundary_pts)
    door_projections: List[Tuple[int, Point2D, Point2D, float]] = []
    for dq in door_quads:
        proj = _project_quad_to_boundary_edge(dq, boundary_pts)
        if proj is not None:
            door_projections.append(proj)

    window_projections: List[Tuple[int, Point2D, Point2D, float]] = []
    for wq in window_quads:
        proj = _project_quad_to_boundary_edge(wq, boundary_pts)
        if proj is not None:
            window_projections.append(proj)

    # Pick frontage edge: edge containing the widest door; fallback to bottom edge
    frontage_edge_idx: Optional[int] = None
    if door_projections:
        frontage_edge_idx = max(door_projections, key=lambda t: t[3])[0]
        frontage_seg = (boundary_pts[frontage_edge_idx], boundary_pts[(frontage_edge_idx + 1) % n_edges])
    else:
        xs = [p[0] for p in boundary_pts]
        ys = [p[1] for p in boundary_pts]
        frontage_seg = ((min(xs), min(ys)), (max(xs), min(ys)))
        warnings.append("Không tìm thấy cửa đi (03_CUA_DI) trên phòng — tạm chọn cạnh đáy làm Mặt tiền (có thể bấm Xoay mặt tiền).")

    raw_openings: List[Tuple[str, Point2D, Point2D, float]] = []
    for e_idx, s_pt, e_pt, w in door_projections:
        kind = "MAIN_DOOR" if e_idx == frontage_edge_idx else "BACK_DOOR"
        raw_openings.append((kind, s_pt, e_pt, w))
    for _, s_pt, e_pt, w in window_projections:
        raw_openings.append(("WINDOW", s_pt, e_pt, w))

    # Filter obstacles & MEP belonging to selected room
    room_buf = sel_poly.buffer(350.0)
    room_obstacles = [
        (k, pts)
        for k, pts in obstacle_items
        if room_buf.intersects(Polygon(pts))
    ]
    room_mep = [
        pt for pt in mep_pts_all
        if room_buf.contains(Point(pt[0], pt[1]))
    ]

    site = _normalize_site_geometry(
        site_id=sel_name or default_site_id,
        boundary_pts=boundary_pts,
        frontage_seg=frontage_seg,
        raw_obstacles=room_obstacles,
        raw_openings=raw_openings,
        mep_points=room_mep,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
    )
    return site, choices, sel_id, warnings


def parse_site_dxf_detailed(
    dxf_path: Path,
    site_id: Optional[str] = None,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteInspectResult:
    """Parse any supported DXF (App 8, Template, or Freeform AutoCAD) with full diagnostics."""
    dxf_path = Path(dxf_path).resolve()
    doc, warnings = read_dxf_lenient(dxf_path)
    msp = doc.modelspace()

    # Branch A: App 8 DXF (`8. Web app do hien trang`)
    if _is_app8_dxf(doc, msp):
        site, choices, sel_id, app8_warns = _parse_app8_dxf_rooms(
            msp,
            default_site_id=site_id or dxf_path.stem,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
            room_id=room_id,
        )
        return SiteInspectResult(
            site=site,
            source_format="DXF từ App Đo Hiện Trạng",
            rooms=choices,
            selected_room_id=sel_id,
            warnings=warnings + app8_warns,
        )

    # Branch B: Standard Template DXF or Freeform AutoCAD DXF
    source_format = "Template DXF chuẩn"
    boundary_candidates = _extract_closed_polygons(msp, ("SITE_BOUNDARY",))
    if not boundary_candidates:
        boundary_candidates = _extract_closed_polygons(msp, ("SITE_WALL", "Tuong", "WALL"))
        if boundary_candidates:
            source_format = "AutoCAD DXF (layer tường)"
    if not boundary_candidates:
        boundary_candidates = _extract_closed_polygons(msp, _COMMON_WALL_LAYERS)
        if boundary_candidates:
            source_format = "AutoCAD DXF (tự nhận diện)"
    if not boundary_candidates:
        boundary_candidates = _extract_polygonized_lines(msp, _COMMON_WALL_LAYERS)
        if boundary_candidates:
            source_format = "AutoCAD DXF (ghép nét LINE)"
            warnings.append("Đã tự ghép các đoạn LINE tường thành đa giác khép kín.")
    if not boundary_candidates:
        # Final fallback: any closed polyline in modelspace with area > 0
        all_closed: List[List[Point2D]] = []
        for ent in msp:
            if ent.dxftype() == "LWPOLYLINE":
                pts = [(float(p[0]), float(p[1])) for p in ent.get_points("xy")]
                if len(pts) >= 3:
                    if pts[0] == pts[-1] and len(pts) > 3:
                        pts = pts[:-1]
                    if Polygon(pts).area > 1e-3:
                        all_closed.append(pts)
        if all_closed:
            boundary_candidates = all_closed
            source_format = "AutoCAD DXF (đa giác lớn nhất)"
            warnings.append("Không thấy layer SITE_BOUNDARY — đã tự lấy đa giác lớn nhất làm ranh giới mặt bằng.")
    if not boundary_candidates:
        boundary_candidates = _extract_polygonized_lines(msp, None)
        if boundary_candidates:
            source_format = "AutoCAD DXF (ghép nét tự do)"
            warnings.append("Đã tự ghép các nét vẽ khép kín lớn nhất làm ranh giới mặt bằng.")

    if not boundary_candidates:
        raise ValueError(
            "Không tìm thấy đường bao mặt bằng khép kín trong file DXF. "
            "Hãy kiểm tra bản vẽ có đa giác tường khép kín (layer SITE_BOUNDARY / 01_TUONG / WALL) hoặc dùng nút 'Tải Template Hiện Trạng (.dxf)'."
        )

    boundary_pts = max(boundary_candidates, key=lambda pts: Polygon(pts).area)

    # Unit auto-scaling (meters / cm -> mm)
    scale, scale_warn = _detect_unit_scale(doc, boundary_pts)
    if scale_warn:
        warnings.append(scale_warn)

    def _sc_pts(pts: List[Point2D]) -> List[Point2D]:
        return pts if scale == 1.0 else [(x * scale, y * scale) for x, y in pts]

    boundary_pts = _sc_pts(boundary_pts)

    # 2. Extract frontage edge
    frontage_seg: Optional[Tuple[Point2D, Point2D]] = None
    for ent in msp:
        if ent.dxf.get("layer", "").lower() == "site_frontage":
            if ent.dxftype() == "LINE":
                s = ent.dxf.start
                e = ent.dxf.end
                frontage_seg = ((float(s.x) * scale, float(s.y) * scale), (float(e.x) * scale, float(e.y) * scale))
                break
            if ent.dxftype() == "LWPOLYLINE":
                pts = list(ent.get_points("xy"))
                if len(pts) >= 2:
                    frontage_seg = (
                        (float(pts[0][0]) * scale, float(pts[0][1]) * scale),
                        (float(pts[-1][0]) * scale, float(pts[-1][1]) * scale),
                    )
                    break

    if frontage_seg is None:
        xs = [p[0] for p in boundary_pts]
        ys = [p[1] for p in boundary_pts]
        frontage_seg = ((min(xs), min(ys)), (max(xs), min(ys)))

    # 3. Extract obstacles & MEP shafts
    obstacle_polys = [_sc_pts(op) for op in _extract_closed_polygons(msp, ("SITE_OBSTACLE", "COT", "COLUMN"))]
    mep_points: List[Point2D] = []
    for ent in msp:
        if ent.dxf.get("layer", "").lower() == "site_mep_shaft":
            if ent.dxftype() == "CIRCLE":
                c = ent.dxf.center
                mep_points.append((float(c.x) * scale, float(c.y) * scale))
            elif ent.dxftype() == "POINT":
                loc = ent.dxf.location
                mep_points.append((float(loc.x) * scale, float(loc.y) * scale))
            elif ent.dxftype() == "LWPOLYLINE":
                pts = [(float(p[0]) * scale, float(p[1]) * scale) for p in ent.get_points("xy")]
                if len(pts) >= 3:
                    c = Polygon(pts).centroid
                    mep_points.append((float(c.x), float(c.y)))

    site = _normalize_site_geometry(
        site_id=site_id or dxf_path.stem,
        boundary_pts=boundary_pts,
        frontage_seg=frontage_seg,
        raw_obstacles=[("COLUMN", op) for op in obstacle_polys if len(op) >= 3],
        raw_openings=[],
        mep_points=mep_points,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
    )
    return SiteInspectResult(
        site=site,
        source_format=source_format,
        rooms=[RoomChoice(room_id="room_1", name=site.site_id, area_m2=site.area_m2)],
        selected_room_id="room_1",
        warnings=warnings,
    )


def parse_site_dxf(
    dxf_path: Path,
    site_id: Optional[str] = None,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteIR:
    """Parse a site DXF into a normalized SiteIR (frontage aligned on Y=0, min_x=0)."""
    return parse_site_dxf_detailed(
        dxf_path=dxf_path,
        site_id=site_id,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
        room_id=room_id,
    ).site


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
        raise ValueError("RoomData v1.4 phải có ít nhất 3 đỉnh (vertices).")

    boundary_pts: List[Point2D] = [(float(v["x"]), float(v["y"])) for v in raw_verts]
    v_map = {
        v["id"]: (float(v["x"]), float(v["y"]))
        for v in raw_verts
        if isinstance(v, dict) and "id" in v
    }

    walls = room.get("walls") or []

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

    for mp in room.get("mepPoints") or []:
        if isinstance(mp, dict) and "x" in mp and "y" in mp:
            mep_points.append((float(mp["x"]), float(mp["y"])))

    return _normalize_site_geometry(
        site_id=str(site_id),
        boundary_pts=boundary_pts,
        frontage_seg=frontage_seg,
        raw_obstacles=raw_obstacles,
        raw_openings=raw_openings,
        mep_points=mep_points,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
    )


def parse_site_json_detailed(
    payload: dict,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
    source_label: str = "JSON từ App Đo Hiện Trạng",
) -> SiteInspectResult:
    """Parse site survey JSON (ProjectData/RoomData v1.4 or legacy flat JSON) with room list."""
    rooms = payload.get("rooms")
    if isinstance(rooms, list) and len(rooms) > 0:
        dict_rooms = [r for r in rooms if isinstance(r, dict)]
        if not dict_rooms:
            raise ValueError("File ProjectData v1.4 không chứa đối tượng phòng hợp lệ.")

        choices: List[RoomChoice] = []
        for idx, r in enumerate(dict_rooms):
            rid = str(r.get("roomId") or r.get("id") or f"room_{idx + 1}")
            rname = str(r.get("name") or f"Phòng {idx + 1}")
            area_m2 = round(_room_polygon_area(r) / 1_000_000.0, 2)
            choices.append(RoomChoice(room_id=rid, name=rname, area_m2=area_m2))

        selected_room: Optional[dict] = None
        selected_id: Optional[str] = None
        if room_id is not None:
            for idx, r in enumerate(dict_rooms):
                rid = choices[idx].room_id
                if rid == room_id or r.get("roomId") == room_id or r.get("id") == room_id:
                    selected_room = r
                    selected_id = rid
                    break
        if selected_room is None:
            best_idx = max(range(len(dict_rooms)), key=lambda i: _room_polygon_area(dict_rooms[i]))
            selected_room = dict_rooms[best_idx]
            selected_id = choices[best_idx].room_id

        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        site_id = str(
            meta.get("name")
            or selected_room.get("name")
            or payload.get("projectId")
            or "site_survey"
        )
        site = _parse_room_data_v14(
            selected_room,
            site_id=site_id,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
        )
        return SiteInspectResult(
            site=site,
            source_format=source_label,
            rooms=choices,
            selected_room_id=selected_id,
        )

    if _is_v14_vertex_list(payload.get("vertices")):
        site_id = str(payload.get("name") or payload.get("roomId") or "site_room")
        site = _parse_room_data_v14(
            payload,
            site_id=site_id,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
        )
        rid = str(payload.get("roomId") or "room_1")
        return SiteInspectResult(
            site=site,
            source_format=source_label,
            rooms=[RoomChoice(room_id=rid, name=site_id, area_m2=site.area_m2)],
            selected_room_id=rid,
        )

    # Legacy flat JSON
    site_id = str(payload.get("site_id") or payload.get("name") or "site_json")
    raw_poly = payload.get("boundary_polygon") or payload.get("polygon")
    if raw_poly and len(raw_poly) >= 3:
        pts: List[Point2D] = [(float(p[0]), float(p[1])) for p in raw_poly]
    else:
        w = float(payload.get("width_mm") or payload.get("frontage_w_mm") or 5500.0)
        d = float(payload.get("depth_mm") or 12000.0)
        pts = [(0.0, 0.0), (w, 0.0), (w, d), (0.0, d)]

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

    site = SiteIR(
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
    return SiteInspectResult(
        site=site,
        source_format="JSON mặt bằng",
        rooms=[RoomChoice(room_id="room_1", name=site_id, area_m2=site.area_m2)],
        selected_room_id="room_1",
    )


def parse_site_json(
    payload: dict,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteIR:
    """Parse site survey JSON (supports ProjectData/RoomData v1.4 and legacy flat JSON)."""
    return parse_site_json_detailed(
        payload=payload,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
        room_id=room_id,
    ).site


def parse_site_survey_zip_detailed(
    raw_bytes: bytes,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteInspectResult:
    """Read `project.json` from a `.survey.zip` archive in memory and return SiteInspectResult."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError(f"File .survey.zip không hợp lệ hoặc bị hỏng: {exc}") from exc

    with zf:
        project_entry: Optional[str] = None
        for name in zf.namelist():
            norm_name = name.replace("\\", "/")
            if norm_name == "project.json" or norm_name.endswith("/project.json"):
                project_entry = name
                break
        if project_entry is None:
            raise ValueError("Không tìm thấy project.json bên trong file .survey.zip.")
        try:
            payload = json.loads(zf.read(project_entry).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Lỗi đọc JSON UTF-8 trong {project_entry}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("Nội dung project.json phải là đối tượng JSON.")

    return parse_site_json_detailed(
        payload,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
        room_id=room_id,
        source_label="Gói .survey.zip (App Đo Hiện Trạng)",
    )


def parse_site_survey_zip(
    raw_bytes: bytes,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
) -> SiteIR:
    """Read `project.json` from a `.survey.zip` archive in memory and parse it into SiteIR."""
    return parse_site_survey_zip_detailed(
        raw_bytes=raw_bytes,
        floor_mode=floor_mode,
        kitchen_counter_mode=kitchen_counter_mode,
        room_id=room_id,
    ).site


def inspect_site_upload(
    filename: str,
    raw_bytes: bytes,
    site_id: Optional[str] = None,
    floor_mode: FloorMode = "GROUND_FULL",
    kitchen_counter_mode: KitchenCounterMode = "AUTO",
    room_id: Optional[str] = None,
    frontage_rotation_deg: int = 0,
    work_dir: Optional[Path] = None,
) -> SiteInspectResult:
    """Unified parser for uploaded .dxf, .dwg, .json, or .survey.zip files."""
    if not raw_bytes:
        raise ValueError("File tải lên bị rỗng (0 byte).")

    fname = (filename or "").strip()
    lower = fname.lower()
    stem = Path(fname).stem or "site_input"

    if lower.endswith(".json"):
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"File JSON không đúng định dạng UTF-8/JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ValueError("File JSON hiện trạng phải có cấu trúc đối tượng {...}.")
        res = parse_site_json_detailed(
            payload,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
            room_id=room_id,
        )
    elif lower.endswith(".zip"):
        res = parse_site_survey_zip_detailed(
            raw_bytes,
            floor_mode=floor_mode,
            kitchen_counter_mode=kitchen_counter_mode,
            room_id=room_id,
        )
    elif lower.endswith(".dwg"):
        console = find_accoreconsole()
        if console is None:
            raise ValueError(
                "Không tìm thấy AutoCAD (accoreconsole.exe) trên máy để tự chuyển đổi file .dwg. "
                "Vui lòng lưu file sang .dxf (AutoCAD 2018) hoặc nạp file .survey.zip / .dxf từ App Đo Hiện Trạng."
            )
        with tempfile.TemporaryDirectory(prefix="fnb_dwg_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            dwg_file = tmp_path / "input.dwg"
            dxf_file = tmp_path / "converted.dxf"
            dwg_file.write_bytes(raw_bytes)
            try:
                convert_dwg_to_dxf(dwg_file, dxf_file, accoreconsole_path=console)
            except Exception as exc:
                raise ValueError(f"Lỗi chuyển đổi .dwg sang .dxf qua AutoCAD: {exc}") from exc
            res = parse_site_dxf_detailed(
                dxf_file,
                site_id=site_id or stem,
                floor_mode=floor_mode,
                kitchen_counter_mode=kitchen_counter_mode,
                room_id=room_id,
            )
            res.source_format = f"AutoCAD .dwg → {res.source_format}"
    elif lower.endswith(".dxf"):
        if work_dir is not None:
            work_dir.mkdir(parents=True, exist_ok=True)
            dxf_file = work_dir / "site_input.dxf"
            dxf_file.write_bytes(raw_bytes)
            res = parse_site_dxf_detailed(
                dxf_file,
                site_id=site_id or stem,
                floor_mode=floor_mode,
                kitchen_counter_mode=kitchen_counter_mode,
                room_id=room_id,
            )
        else:
            with tempfile.TemporaryDirectory(prefix="fnb_dxf_") as tmp_dir:
                dxf_file = Path(tmp_dir) / "site_input.dxf"
                dxf_file.write_bytes(raw_bytes)
                res = parse_site_dxf_detailed(
                    dxf_file,
                    site_id=site_id or stem,
                    floor_mode=floor_mode,
                    kitchen_counter_mode=kitchen_counter_mode,
                    room_id=room_id,
                )
    else:
        raise ValueError(
            f"Định dạng file '{fname}' chưa được hỗ trợ. Vui lòng chọn file .dxf, .survey.zip, .json hoặc .dwg."
        )

    if int(frontage_rotation_deg) % 360 != 0:
        res.site = rotate_site_frontage(res.site, int(frontage_rotation_deg))
    return res
