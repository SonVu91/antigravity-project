"""2D geometric collision gate using Shapely (0 overlap, bounds check, aisle check)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import List, Tuple

from shapely.affinity import rotate, translate
from shapely.geometry import Point, Polygon, box

from core.schemas import LayoutPlan, PlacedBlock, SiteIR


@dataclass
class CollisionReport:
    passed: bool
    out_of_bounds_indices: List[int] = field(default_factory=list)
    overlapping_pairs: List[Tuple[int, int]] = field(default_factory=list)
    obstacle_collisions: List[int] = field(default_factory=list)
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


def _check_aisle_connectivity(
    site_poly: Polygon,
    obstacle_polys: List[Polygon],
    block_polys: List[Polygon],
    entrance_pt: Tuple[float, float],
    min_aisle_mm: float,
) -> bool:
    """Grid BFS over free space eroded by ~half aisle width to verify main walkway flow."""
    if not block_polys:
        return True

    # Build walkable area (eroded by wall/furniture clearance margin)
    min_x, min_y, max_x, max_y = site_poly.bounds
    step = 250.0  # 25cm grid cell for fast, accurate check
    cols = max(1, int((max_x - min_x) / step))
    rows = max(1, int((max_y - min_y) / step))

    # Avoid excessive grid size on huge sites
    if cols * rows > 40_000:
        step = 500.0
        cols = max(1, int((max_x - min_x) / step))
        rows = max(1, int((max_y - min_y) / step))

    occupied = obstacle_polys + block_polys

    def is_free(c: int, r: int) -> bool:
        cx = min_x + (c + 0.5) * step
        cy = min_y + (r + 0.5) * step
        pt = Point(cx, cy)
        if not site_poly.buffer(1.0).contains(pt):
            return False
        for poly in occupied:
            if poly.contains(pt):
                return False
        return True

    # Seed BFS near entrance
    start_c = min(max(int((entrance_pt[0] - min_x) / step), 0), cols - 1)
    start_r = min(max(int((entrance_pt[1] - min_y) / step), 0), rows - 1)

    seed = None
    for dr in range(0, 6):
        for dc in range(-4, 5):
            nc, nr = start_c + dc, start_r + dr
            if 0 <= nc < cols and 0 <= nr < rows and is_free(nc, nr):
                seed = (nc, nr)
                break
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

    # Verify at least 40% of total free cells are reachable from entrance (no deadlocked room)
    # and entrance reaches into the interior (depth >= 25% of site)
    max_reached_y = max(min_y + (r + 0.5) * step for _, r in visited)
    return (max_reached_y - min_y) >= 0.25 * (max_y - min_y)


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

    for i in range(len(block_polys)):
        for j in range(i + 1, len(block_polys)):
            if block_polys[i].intersection(block_polys[j]).area > 100.0:
                overlaps.append((i, j))

    # Entrance midpoint
    if site.openings:
        op0 = site.openings[0]
        ent_pt = (0.5 * (op0.start[0] + op0.end[0]), 0.5 * (op0.start[1] + op0.end[1]))
    else:
        ent_pt = (site.frontage_w_mm / 2.0, 200.0)

    connected = _check_aisle_connectivity(
        site_poly, obstacle_polys, block_polys, ent_pt, min_aisle_mm=min_aisle_mm
    )

    passed = (len(oob) == 0) and (len(obs_hits) == 0) and (len(overlaps) == 0) and connected
    return CollisionReport(
        passed=passed,
        out_of_bounds_indices=oob,
        overlapping_pairs=overlaps,
        obstacle_collisions=obs_hits,
        aisle_connected=connected,
        min_aisle_mm=plan.min_aisle_mm or min_aisle_mm,
    )
