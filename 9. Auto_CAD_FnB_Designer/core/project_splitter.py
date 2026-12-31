"""Split a multi-project master DXF (e.g., LQS.dxf) into per-project DXF files.

Each project in LQS.dwg is enclosed in a red rectangular frame on Layer `1`.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox
from ezdxf.addons import Importer
from ezdxf.document import Drawing
from ezdxf.entities import DXFGraphic


@dataclass
class ProjectFrame:
    """Bounding box of a detected red project frame."""

    index: int
    handle: str
    layer: str
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    width: float
    height: float
    entity_count: int = 0
    output_file: str = ""

    def contains_point(self, x: float, y: float, tol: float = 10.0) -> bool:
        return (
            self.min_x - tol <= x <= self.max_x + tol
            and self.min_y - tol <= y <= self.max_y + tol
        )

    def overlaps_box(
        self,
        bx_min: float,
        by_min: float,
        bx_max: float,
        by_max: float,
        tol: float = 10.0,
    ) -> bool:
        # Use center point or substantial overlap so entities strictly inside are captured
        cx = 0.5 * (bx_min + bx_max)
        cy = 0.5 * (by_min + by_max)
        if self.contains_point(cx, cy, tol=tol):
            return True
        return (
            bx_min >= self.min_x - tol
            and by_min >= self.min_y - tol
            and bx_max <= self.max_x + tol
            and by_max <= self.max_y + tol
        )


def _is_red_entity(entity: DXFGraphic, doc: Drawing, red_aci: int = 1) -> bool:
    """Check whether entity resolves to red (ACI 1) directly or via BYLAYER."""
    color = entity.dxf.get("color", 256)
    if color == red_aci:
        return True
    if color == 256:  # BYLAYER
        layer_name = entity.dxf.get("layer", "0")
        if layer_name in doc.layers:
            layer = doc.layers.get(layer_name)
            return abs(layer.color) == red_aci
    return False


def _lwpolyline_bbox(entity: DXFGraphic) -> Optional[Tuple[float, float, float, float]]:
    pts = list(entity.get_points("xy"))
    if len(pts) < 4:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _is_closed_rectangle_lwpoly(entity: DXFGraphic, tol: float = 5.0) -> bool:
    pts = list(entity.get_points("xy"))
    if len(pts) < 4:
        return False
    is_closed = bool(getattr(entity, "closed", False))
    if not is_closed:
        dx = abs(pts[0][0] - pts[-1][0])
        dy = abs(pts[0][1] - pts[-1][1])
        is_closed = dx <= tol and dy <= tol
    if not is_closed:
        return False
    # Check vertices lie near the 4 corners of its bounding box
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    for x, y in pts:
        on_x = abs(x - min_x) <= tol or abs(x - max_x) <= tol
        on_y = abs(y - min_y) <= tol or abs(y - max_y) <= tol
        if not (on_x and on_y):
            return False
    return True


def _detect_line_rectangles(
    lines: Sequence[DXFGraphic],
    min_width: float,
    min_height: float,
    tol: float = 50.0,
) -> List[Tuple[str, float, float, float, float]]:
    """Fallback: detect rectangles formed by 4 separate LINE segments."""
    if not lines:
        return []
    # Build connected components of endpoints using Union-Find
    n = len(lines)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    segs = []
    for ln in lines:
        s = ln.dxf.start
        e = ln.dxf.end
        segs.append((s.x, s.y, e.x, e.y))

    for i in range(n):
        x1, y1, x2, y2 = segs[i]
        for j in range(i + 1, n):
            u1, v1, u2, v2 = segs[j]
            if (
                (abs(x1 - u1) <= tol and abs(y1 - v1) <= tol)
                or (abs(x1 - u2) <= tol and abs(y1 - v2) <= tol)
                or (abs(x2 - u1) <= tol and abs(y2 - v1) <= tol)
                or (abs(x2 - u2) <= tol and abs(y2 - v2) <= tol)
            ):
                union(i, j)

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    rects = []
    for idxs in groups.values():
        if len(idxs) < 4:
            continue
        xs = []
        ys = []
        for idx in idxs:
            x1, y1, x2, y2 = segs[idx]
            xs.extend([x1, x2])
            ys.extend([y1, y2])
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        if (max_x - min_x) >= min_width and (max_y - min_y) >= min_height:
            handle = lines[idxs[0]].dxf.handle
            rects.append((handle, min_x, min_y, max_x, max_y))
    return rects


def detect_project_frames(
    doc: Drawing,
    frame_layer: str = "1 - TUONG",
    red_aci: int = 1,
    min_width: float = 2000.0,
    min_height: float = 2000.0,
    fallback_layers: Sequence[str] = ("1 - TUONG", "1"),
) -> List[ProjectFrame]:
    """Detect red rectangular project frames on `frame_layer` in Model Space.

    If `frame_layer` yields 0 frames, tries `fallback_layers` in order.
    """
    layers_to_try: List[str] = [frame_layer]
    for fl in fallback_layers:
        if fl not in layers_to_try:
            layers_to_try.append(fl)

    for active_layer in layers_to_try:
        frames = _detect_frames_on_layer(
            doc,
            frame_layer=active_layer,
            red_aci=red_aci,
            min_width=min_width,
            min_height=min_height,
        )
        if frames:
            return frames
    return []


def _detect_frames_on_layer(
    doc: Drawing,
    frame_layer: str,
    red_aci: int,
    min_width: float,
    min_height: float,
) -> List[ProjectFrame]:
    """Internal detector for a single layer."""
    msp = doc.modelspace()
    candidates: List[Tuple[str, float, float, float, float]] = []
    red_lines: List[DXFGraphic] = []

    for ent in msp:
        if ent.dxf.get("layer", "") != frame_layer:
            continue
        if not _is_red_entity(ent, doc, red_aci=red_aci):
            continue

        etype = ent.dxftype()
        if etype == "LWPOLYLINE" and _is_closed_rectangle_lwpoly(ent):
            box = _lwpolyline_bbox(ent)
            if box is not None:
                min_x, min_y, max_x, max_y = box
                if (max_x - min_x) >= min_width and (max_y - min_y) >= min_height:
                    candidates.append((ent.dxf.handle, min_x, min_y, max_x, max_y))
        elif etype == "POLYLINE":
            pts = [(v.dxf.location.x, v.dxf.location.y) for v in ent.vertices]
            if len(pts) >= 4:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                min_x, max_x = min(xs), max(xs)
                min_y, max_y = min(ys), max(ys)
                if (max_x - min_x) >= min_width and (max_y - min_y) >= min_height:
                    candidates.append((ent.dxf.handle, min_x, min_y, max_x, max_y))
        elif etype == "LINE":
            red_lines.append(ent)

    if red_lines:
        candidates.extend(_detect_line_rectangles(red_lines, min_width, min_height))

    # Deduplicate frames that are nearly identical (within 100 units)
    deduped: List[Tuple[str, float, float, float, float]] = []
    for cand in sorted(
        candidates, key=lambda c: (c[3] - c[1]) * (c[4] - c[2]), reverse=True
    ):
        _, x1, y1, x2, y2 = cand
        is_dup = False
        for _, dx1, dy1, dx2, dy2 in deduped:
            if (
                abs(x1 - dx1) < 100
                and abs(y1 - dy1) < 100
                and abs(x2 - dx2) < 100
                and abs(y2 - dy2) < 100
            ):
                is_dup = True
                break
        if not is_dup:
            deduped.append(cand)

    # Remove inner frames completely enclosed inside a larger red frame
    outer_only: List[Tuple[str, float, float, float, float]] = []
    for i, c in enumerate(deduped):
        _, x1, y1, x2, y2 = c
        enclosed = False
        for j, other in enumerate(deduped):
            if i == j:
                continue
            _, ox1, oy1, ox2, oy2 = other
            if ox1 <= x1 and oy1 <= y1 and ox2 >= x2 and oy2 >= y2:
                enclosed = True
                break
        if not enclosed:
            outer_only.append(c)

    # Sort top-to-bottom (descending Y), then left-to-right (ascending X)
    # Cluster rows by median height * 0.5
    if outer_only:
        avg_h = sum(c[4] - c[2] for c in outer_only) / len(outer_only)
        row_band = max(avg_h * 0.5, 1000.0)
        outer_only.sort(key=lambda c: (-round(c[4] / row_band), c[1]))

    frames = [
        ProjectFrame(
            index=idx + 1,
            handle=h,
            layer=frame_layer,
            min_x=round(x1, 2),
            min_y=round(y1, 2),
            max_x=round(x2, 2),
            max_y=round(y2, 2),
            width=round(x2 - x1, 2),
            height=round(y2 - y1, 2),
        )
        for idx, (h, x1, y1, x2, y2) in enumerate(outer_only)
    ]
    return frames


def _entity_anchor_or_box(
    entity: DXFGraphic, cache: ezdxf_bbox.Cache
) -> Optional[Tuple[float, float, float, float]]:
    """Fast bounding box for an entity; falls back to insertion/start point."""
    try:
        ext = ezdxf_bbox.extents([entity], cache=cache, fast=True)
        if ext.has_data:
            return ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y
    except Exception:
        pass

    for attr in ("insert", "center", "start", "location", "defpoint"):
        if entity.dxf.hasattr(attr):
            pt = entity.dxf.get(attr)
            if pt is not None:
                return pt.x, pt.y, pt.x, pt.y
    return None


def split_master_dxf(
    master_dxf_path: Path,
    output_dir: Path,
    frame_layer: str = "1 - TUONG",
    red_aci: int = 1,
    min_width: float = 2000.0,
    min_height: float = 2000.0,
    prefix: str = "project",
) -> List[ProjectFrame]:
    """Split all red-framed projects in `master_dxf_path` into individual DXF files."""
    master_dxf_path = Path(master_dxf_path).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.readfile(str(master_dxf_path))
    frames = detect_project_frames(
        doc,
        frame_layer=frame_layer,
        red_aci=red_aci,
        min_width=min_width,
        min_height=min_height,
    )
    if not frames:
        return []

    frame_handles = {f.handle for f in frames}
    frame_entities: dict[int, List[DXFGraphic]] = {f.index: [] for f in frames}

    cache = ezdxf_bbox.Cache()
    msp = doc.modelspace()
    for ent in msp:
        if ent.dxf.handle in frame_handles:
            continue
        box = _entity_anchor_or_box(ent, cache)
        if box is None:
            continue
        bx1, by1, bx2, by2 = box
        for f in frames:
            if f.overlaps_box(bx1, by1, bx2, by2):
                frame_entities[f.index].append(ent)
                break

    for f in frames:
        ents = frame_entities[f.index]
        f.entity_count = len(ents)
        out_name = f"{prefix}_{f.index:02d}.dxf"
        out_path = output_dir / out_name
        f.output_file = str(out_path)

        target_doc = ezdxf.new(dxfversion=doc.dxfversion)
        # Copy INSUNITS if present
        if "$INSUNITS" in doc.header:
            target_doc.header["$INSUNITS"] = doc.header["$INSUNITS"]

        importer = Importer(doc, target_doc)
        importer.import_entities(ents, target_doc.modelspace())
        importer.finalize()
        target_doc.saveas(str(out_path))

    manifest_path = output_dir / "split_manifest.json"
    manifest_path.write_text(
        json.dumps([asdict(f) for f in frames], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return frames
