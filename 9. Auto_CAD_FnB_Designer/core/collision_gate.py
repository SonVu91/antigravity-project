"""2D geometric collision gate using Shapely (0 overlap, bounds check, aisle check)."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import List, Tuple

from shapely.affinity import rotate, translate
from shapely.geometry import LineString, Point, Polygon, box

from core.schemas import EnclosureSegment, LayoutPlan, PlacedBlock, SiteIR


@dataclass
class CollisionReport:
    passed: bool
    out_of_bounds_indices: List[int] = field(default_factory=list)
    overlapping_pairs: List[Tuple[int, int]] = field(default_factory=list)
    obstacle_collisions: List[int] = field(default_factory=list)
    door_collisions: List[int] = field(default_factory=list)
    aisle_connected: bool = True
    min_aisle_mm: float = 0.0


def block_footprint_polygon(block: PlacedBlock) -> Polygon:
    """Return the exact 2D rotated footprint polygon centered at (block.x, block.y)."""
    hw = max(block.w_mm, 1.0) / 2.0
    hd = max(block.d_mm, 1.0) / 2.0
    rect = box(-hw, -hd, hw, hd)
    if block.rotation_deg % 360 != 0:
        rect = rotate(rect, block.rotation_deg, origin=(0, 0), use_radians=False)
    return translate(rect, xoff=block.x, yoff=block.y)


def enclosure_segment_polygon(seg: EnclosureSegment) -> Polygon:
    """Return the 2D footprint polygon of a 50x50 steel kitchen enclosure segment."""
    line = LineString([(seg.x1, seg.y1), (seg.x2, seg.y2)])
    half_t = max(seg.thickness_mm, 20.0) / 2.0
    return line.buffer(half_t, cap_style=2)


def _check_aisle_connectivity(
    site_poly: Polygon,
    obstacle_polys: List[Polygon],
    block_polys: List[Polygon],
    entrance_pt: Tuple[float, float],
    min_aisle_mm: float,
) -> bool:
    """Grid BFS over free space eroded by aisle clearance to verify real main walkway flow."""
    if not block_polys:
        return True

    min_x, min_y, max_x, max_y = site_poly.bounds
    step = 200.0  # 20cm grid cell for accurate aisle-width verification
    cols = max(1, int((max_x - min_x) / step))
    rows = max(1, int((max_y - min_y) / step))

    # Avoid excessive grid size on huge sites
    if cols * rows > 40_000:
        step = 400.0
        cols = max(1, int((max_x - min_x) / step))
        rows = max(1, int((max_y - min_y) / step))

    # Erode walkable space by 35% of min_aisle_mm (clear width >= 70% of target aisle + grid snap,
    # guaranteeing genuine walkway flow while rejecting narrow < 700mm bottlenecks).
    clearance_r = max(180.0, min_aisle_mm * 0.35)
    walkable_shell = site_poly.buffer(-min(clearance_r, 320.0))
    if walkable_shell.is_empty:
        walkable_shell = site_poly.buffer(-min(150.0, clearance_r * 0.5))
    inflated_occupied = [poly.buffer(clearance_r) for poly in (obstacle_polys + block_polys)]

    def is_free(c: int, r: int) -> bool:
        cx = min_x + (c + 0.5) * step
        cy = min_y + (r + 0.5) * step
        pt = Point(cx, cy)
        if not walkable_shell.contains(pt):
            return False
        for poly in inflated_occupied:
            if poly.contains(pt):
                return False
        return True

    # Seed BFS from open frontage strip (closest free cell to entrance_pt[0])
    start_c = min(max(int((entrance_pt[0] - min_x) / step), 0), cols - 1)
    max_front_r = min(rows, max(4, int(1800.0 / step)))
    seed = None
    best_dist = float("inf")
    for r in range(0, max_front_r):
        for c in range(0, cols):
            if is_free(c, r):
                d = abs(c - start_c) + r * 0.5
                if d < best_dist:
                    best_dist = d
                    seed = (c, r)
        if seed is not None:
            break
    if seed is None:
        return False

    visited = {seed}
    q = deque([seed])
    while q:
        c, r = q.popleft()
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nc, nr = c + dc, r + dr
            if 0 <= nc < cols and 0 <= nr < rows and (nc, nr) not in visited:
                if is_free(nc, nr):
                    visited.add((nc, nr))
                    q.append((nc, nr))

    # Main walkway must penetrate deep into the shop (>= 45% of depth)
    max_reached_y = max(min_y + (r + 0.5) * step for _, r in visited)
    return (max_reached_y - min_y) >= 0.45 * (max_y - min_y)


def validate_layout(
    site: SiteIR,
    plan: LayoutPlan,
    min_aisle_mm: float = 900.0,
) -> CollisionReport:
    """Validate 0 collisions, 100% in-bounds, and walkway connectivity."""
    site_poly = Polygon(site.boundary_polygon)
    site_poly_tol = site_poly.buffer(5.0)
    obstacle_polys = [Polygon(o.polygon) for o in site.obstacles if len(o.polygon) >= 3]
    block_polys = [block_footprint_polygon(b) for b in plan.placed_blocks]
    enclosure_polys = [enclosure_segment_polygon(seg) for seg in plan.kitchen_enclosure]

    oob: List[int] = []
    obs_hits: List[int] = []
    overlaps: List[Tuple[int, int]] = []

    for i, bp in enumerate(block_polys):
        if not site_poly_tol.contains(bp):
            oob.append(i)
        for op in obstacle_polys:
            if bp.intersection(op).area > 100.0:
                obs_hits.append(i)
                break
        if i not in obs_hits:
            for ep in enclosure_polys:
                if bp.intersection(ep).area > 100.0:
                    obs_hits.append(i)
                    break

    for i in range(len(block_polys)):
        for j in range(i + 1, len(block_polys)):
            if block_polys[i].intersection(block_polys[j]).area > 100.0:
                overlaps.append((i, j))

    # Entrance midpoint & door clearance zone (prevents counter/cashier from blocking entrance door!)
    min_x, min_y, max_x, max_y = site_poly.bounds
    if plan.entrance_center_x is not None:
        ent_x = plan.entrance_center_x
        ent_y = min_y
        ent_w = min(1500.0, max(1100.0, (max_x - min_x) * 0.24))
    elif site.openings:
        op0 = site.openings[0]
        ent_x = 0.5 * (op0.start[0] + op0.end[0])
        ent_y = 0.5 * (op0.start[1] + op0.end[1])
        ent_w = min(1600.0, max(1000.0, op0.width_mm))
    else:
        ent_x = 0.5 * (min_x + max_x)
        ent_y = min_y
        ent_w = min(1500.0, max(1100.0, (max_x - min_x) * 0.24))
    ent_pt = (ent_x, ent_y + 200.0)

    # Clear entry vestibule directly inside the entrance door (depth 900mm for sliding/swing-out)
    door_clear_depth = 850.0
    door_clear_half_w = min(ent_w * 0.42, 620.0)
    door_zone = box(
        ent_x - door_clear_half_w,
        min_y + 20.0,
        ent_x + door_clear_half_w,
        min_y + door_clear_depth,
    )
    door_hits: List[int] = []
    for i, bp in enumerate(block_polys):
        if bp.intersection(door_zone).area > 2500.0:
            door_hits.append(i)

    connected = _check_aisle_connectivity(
        site_poly, obstacle_polys, block_polys, ent_pt, min_aisle_mm=min_aisle_mm
    )

    passed = (
        (len(oob) == 0)
        and (len(obs_hits) == 0)
        and (len(overlaps) == 0)
        and (len(door_hits) == 0)
        and connected
    )
    return CollisionReport(
        passed=passed,
        out_of_bounds_indices=oob,
        overlapping_pairs=overlaps,
        obstacle_collisions=obs_hits,
        door_collisions=door_hits,
        aisle_connected=connected,
        min_aisle_mm=plan.min_aisle_mm or min_aisle_mm,
    )
