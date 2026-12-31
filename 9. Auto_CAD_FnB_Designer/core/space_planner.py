"""Space Planning Auto-Solver generating 3 collision-free layouts (PA1, PA2, PA3).

Supports:
- Kitchen/Counter modes: SPLIT_COUNTER_KITCHEN & COMBINED_KITCHEN_COUNTER
- Floor modes: GROUND_FULL & UPPER_DINING_ONLY
"""

from __future__ import annotations

from typing import Dict, List, Literal, Tuple

from shapely.geometry import Polygon, box

from core.collision_gate import block_footprint_polygon, validate_layout
from core.schemas import BrandStandards, LayoutPlan, PlacedBlock, SiteIR


def _resolve_kitchen_mode(
    site: SiteIR,
) -> Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]:
    if site.kitchen_counter_mode in ("SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"):
        return site.kitchen_counter_mode
    # AUTO heuristic: compact sites (< 45 m2 or shallow depth < 8m) favor COMBINED
    if site.area_m2 < 45.0 or site.depth_mm < 8000.0:
        return "COMBINED_KITCHEN_COUNTER"
    return "SPLIT_COUNTER_KITCHEN"


def _get_table_dims(standards: BrandStandards, role: str, default_w: float, default_d: float) -> Tuple[str, float, float]:
    spec = standards.blocks_catalog.get(role)
    if spec and spec.w_mm > 200 and spec.d_mm > 200:
        return spec.block_name, spec.w_mm, spec.d_mm
    return role, default_w, default_d


def _can_place(
    cand: PlacedBlock,
    site_poly_tol: Polygon,
    obstacle_polys: List[Polygon],
    placed_polys: List[Polygon],
    margin_mm: float = 0.0,
) -> bool:
    fp = block_footprint_polygon(cand)
    if not site_poly_tol.contains(fp):
        return False
    check_fp = fp.buffer(margin_mm) if margin_mm > 0 else fp
    for op in obstacle_polys:
        if check_fp.intersection(op).area > 100.0:
            return False
    for pp in placed_polys:
        if check_fp.intersection(pp).area > 100.0:
            return False
    return True


def _build_single_plan(
    site: SiteIR,
    standards: BrandStandards,
    plan_id: str,
    label: str,
    kitchen_mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"],
    aisle_mm: float,
    mirror_side: bool = False,
    rotate_tables: bool = False,
) -> LayoutPlan:
    site_poly = Polygon(site.boundary_polygon)
    site_poly_tol = site_poly.buffer(5.0)
    min_x, min_y, max_x, max_y = site_poly.bounds
    W = max_x - min_x
    D = max_y - min_y
    obstacle_polys = [Polygon(o.polygon) for o in site.obstacles if len(o.polygon) >= 3]

    placed: List[PlacedBlock] = []
    placed_polys: List[Polygon] = []

    def try_add(blk: PlacedBlock, margin_mm: float = 0.0) -> bool:
        if _can_place(blk, site_poly_tol, obstacle_polys, placed_polys, margin_mm=margin_mm):
            placed.append(blk)
            placed_polys.append(block_footprint_polygon(blk))
            return True
        return False

    wall_pad = 150.0
    dining_y_start = min_y + 400.0
    dining_y_end = max_y - 300.0

    # --- 1. Place Utility (WC) at rear corner ---
    wc_w = min(1400.0, W * 0.32)
    wc_d = min(1600.0, D * 0.20)
    wc_x = (max_x - wall_pad - wc_w / 2.0) if not mirror_side else (min_x + wall_pad + wc_w / 2.0)
    wc_y = max_y - wall_pad - wc_d / 2.0
    toilet_spec = standards.blocks_catalog.get("TOILET")
    wc_blk_name = toilet_spec.block_name if toilet_spec else "TOILET"
    if try_add(
        PlacedBlock(
            role="WC_ZONE",
            block_name=wc_blk_name,
            x=round(wc_x, 1),
            y=round(wc_y, 1),
            w_mm=round(wc_w, 1),
            d_mm=round(wc_d, 1),
            zone="UTILITY",
        )
    ):
        dining_y_end = min(dining_y_end, wc_y - wc_d / 2.0 - 200.0)

    # --- 2. Place Counter & Kitchen (GROUND_FULL only) ---
    if site.floor_mode == "GROUND_FULL":
        if kitchen_mode == "SPLIT_COUNTER_KITCHEN":
            # Zone A: Front Pho Counter + Cashier along one side near frontage
            preset = standards.kitchen_counter_presets["SPLIT_COUNTER_KITCHEN"]
            counter_d = min(preset.counter_d_mm, max(750.0, W * 0.22))
            counter_len = min(preset.counter_w_mm, max(2000.0, D * 0.28))

            # If frontage is wide (>= 5.2m), place counter along front wall; else along side wall
            if W >= 5200.0:
                cx = (min_x + wall_pad + counter_len / 2.0) if not mirror_side else (max_x - wall_pad - counter_len / 2.0)
                cy = min_y + 400.0 + counter_d / 2.0
                cw, cd = counter_len, counter_d
                # Leave staff aisle behind counter
                if try_add(
                    PlacedBlock(
                        role="PHO_COUNTER",
                        block_name="PHO_COUNTER",
                        x=round(cx, 1),
                        y=round(cy, 1),
                        w_mm=round(cw, 1),
                        d_mm=round(cd, 1),
                        zone="COUNTER",
                    )
                ):
                    # Cashier adjacent to counter
                    cash_w, cash_d = 900.0, counter_d
                    cash_x = (cx + cw / 2.0 + cash_w / 2.0 + 50.0) if not mirror_side else (cx - cw / 2.0 - cash_w / 2.0 - 50.0)
                    try_add(
                        PlacedBlock(
                            role="CASHIER",
                            block_name="CASHIER",
                            x=round(cash_x, 1),
                            y=round(cy, 1),
                            w_mm=cash_w,
                            d_mm=cash_d,
                            zone="COUNTER",
                        )
                    )
                    dining_y_start = max(dining_y_start, cy + cd / 2.0 + aisle_mm)
            else:
                # Narrow tube shop: counter along left/right side wall
                cx = (min_x + wall_pad + counter_d / 2.0) if not mirror_side else (max_x - wall_pad - counter_d / 2.0)
                cy = min_y + 500.0 + counter_len / 2.0
                try_add(
                    PlacedBlock(
                        role="PHO_COUNTER",
                        block_name="PHO_COUNTER",
                        x=round(cx, 1),
                        y=round(cy, 1),
                        w_mm=round(counter_d, 1),
                        d_mm=round(counter_len, 1),
                        zone="COUNTER",
                    )
                )

            # Zone C: Separate Back Kitchen / Prep / Wash at rear
            bk_w = min(max(preset.back_kitchen_min_w_mm, W - wc_w - 600.0), W - wc_w - 400.0)
            bk_d = min(preset.back_kitchen_min_d_mm, max(1600.0, D * 0.22))
            if bk_w >= 1400.0:
                bk_x = (min_x + wall_pad + bk_w / 2.0) if not mirror_side else (max_x - wall_pad - bk_w / 2.0)
                bk_y = max_y - wall_pad - bk_d / 2.0
                if try_add(
                    PlacedBlock(
                        role="BACK_KITCHEN",
                        block_name="BACK_KITCHEN",
                        x=round(bk_x, 1),
                        y=round(bk_y, 1),
                        w_mm=round(bk_w, 1),
                        d_mm=round(bk_d, 1),
                        zone="KITCHEN",
                    )
                ):
                    dining_y_end = min(dining_y_end, bk_y - bk_d / 2.0 - 400.0)

        else:
            # COMBINED_KITCHEN_COUNTER: single unified kitchen + counter + cashier block at rear
            preset = standards.kitchen_counter_presets["COMBINED_KITCHEN_COUNTER"]
            comb_w = min(preset.counter_w_mm, max(2000.0, W - wc_w - 500.0))
            comb_d = min(preset.counter_d_mm, max(1800.0, D * 0.26))
            comb_x = (min_x + wall_pad + comb_w / 2.0) if not mirror_side else (max_x - wall_pad - comb_w / 2.0)
            comb_y = max_y - wall_pad - comb_d / 2.0
            if try_add(
                PlacedBlock(
                    role="COMBINED_KITCHEN_COUNTER",
                    block_name="COMBINED_KITCHEN_COUNTER",
                    x=round(comb_x, 1),
                    y=round(comb_y, 1),
                    w_mm=round(comb_w, 1),
                    d_mm=round(comb_d, 1),
                    zone="KITCHEN_COUNTER",
                )
            ):
                dining_y_end = min(dining_y_end, comb_y - comb_d / 2.0 - 500.0)

    # --- 3. Reserve main vertical walkway aisle from entrance to rear ---
    # Place aisle along right or left-center depending on mirror_side & frontage
    if not mirror_side:
        aisle_x_center = min_x + W * 0.55 if W >= 5000 else max_x - aisle_mm / 2.0 - wall_pad
    else:
        aisle_x_center = min_x + W * 0.45 if W >= 5000 else min_x + aisle_mm / 2.0 + wall_pad

    aisle_corridor = box(
        aisle_x_center - aisle_mm / 2.0,
        min_y,
        aisle_x_center + aisle_mm / 2.0,
        max_y,
    )

    # --- 4. Pack Dining Zone (TABLE_4 primary, TABLE_2 filler) ---
    t4_name, t4_w, t4_d = _get_table_dims(standards, "TABLE_4", 1200.0, 1487.0)
    t2_name, t2_w, t2_d = _get_table_dims(standards, "TABLE_2", 1487.0, 700.0)
    # Normalize TABLE_4 / TABLE_2 orientation
    if rotate_tables:
        t4_w, t4_d = t4_d, t4_w
        t2_w, t2_d = t2_d, t2_w
    rot_deg = 90.0 if rotate_tables else 0.0

    table_gap_x = 250.0 if aisle_mm >= 1100 else 150.0
    table_gap_y = 300.0 if aisle_mm >= 1100 else 180.0

    # Candidate bands on left and right of the main walkway aisle
    left_band = (min_x + wall_pad, aisle_x_center - aisle_mm / 2.0 - 50.0)
    right_band = (aisle_x_center + aisle_mm / 2.0 + 50.0, max_x - wall_pad)
    bands = [left_band, right_band] if not mirror_side else [right_band, left_band]

    def pack_band(
        x_start: float,
        x_end: float,
        y_start: float,
        y_end: float,
        role: str,
        bname: str,
        bw: float,
        bd: float,
        seats: int,
    ) -> None:
        if (x_end - x_start) < bw or (y_end - y_start) < bd:
            return
        cur_y = y_start + bd / 2.0
        while cur_y + bd / 2.0 <= y_end + 1.0:
            cur_x = x_start + bw / 2.0
            while cur_x + bw / 2.0 <= x_end + 1.0:
                cand = PlacedBlock(
                    role=role,
                    block_name=bname,
                    x=round(cur_x, 1),
                    y=round(cur_y, 1),
                    rotation_deg=rot_deg,
                    w_mm=round(bw, 1),
                    d_mm=round(bd, 1),
                    seats=seats,
                    zone="DINING",
                )
                fp = block_footprint_polygon(cand)
                if fp.intersection(aisle_corridor).area <= 10.0:
                    try_add(cand, margin_mm=20.0)
                cur_x += bw + table_gap_x
            cur_y += bd + table_gap_y

    # First pass: TABLE_4 in each band
    for bx1, bx2 in bands:
        pack_band(bx1, bx2, dining_y_start, dining_y_end, "TABLE_4", t4_name, t4_w, t4_d, 4)

    # Second pass: TABLE_2 to fill narrower leftover bands or remaining strips
    for bx1, bx2 in bands:
        pack_band(bx1, bx2, dining_y_start, dining_y_end, "TABLE_2", t2_name, t2_w, t2_d, 2)
        # Also try rotated TABLE_2 (700mm wide along narrow wall strip)
        pack_band(bx1, bx2, dining_y_start, dining_y_end, "TABLE_2", t2_name, t2_d, t2_w, 2)

    table_counts: Dict[str, int] = {}
    total_seats = 0
    for b in placed:
        if b.seats > 0:
            table_counts[b.role] = table_counts.get(b.role, 0) + 1
            total_seats += b.seats

    plan = LayoutPlan(
        plan_id=plan_id,
        label=label,
        kitchen_counter_mode=kitchen_mode,
        floor_mode=site.floor_mode,
        placed_blocks=placed,
        total_seats=total_seats,
        table_counts=table_counts,
        min_aisle_mm=aisle_mm,
        collision_free=False,
    )
    report = validate_layout(site, plan, min_aisle_mm=aisle_mm)
    plan.collision_free = report.passed
    return plan


def generate_layout_options(
    site: SiteIR,
    standards: BrandStandards,
) -> List[LayoutPlan]:
    """Generate 3 layout options (PA1_BALANCED, PA2_MAX_SEATS, PA3_ALT_LAYOUT)."""
    primary_mode = _resolve_kitchen_mode(site)
    alt_mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"] = (
        "COMBINED_KITCHEN_COUNTER"
        if primary_mode == "SPLIT_COUNTER_KITCHEN"
        else "SPLIT_COUNTER_KITCHEN"
    )

    pref_aisle = standards.ergonomics.main_aisle_preferred_mm
    min_aisle = standards.ergonomics.main_aisle_min_mm

    pa1 = _build_single_plan(
        site=site,
        standards=standards,
        plan_id="PA1_BALANCED",
        label=f"Cân bằng ({primary_mode})",
        kitchen_mode=primary_mode,
        aisle_mm=pref_aisle,
        mirror_side=False,
        rotate_tables=False,
    )
    pa2 = _build_single_plan(
        site=site,
        standards=standards,
        plan_id="PA2_MAX_SEATS",
        label=f"Tối đa chỗ ngồi ({primary_mode})",
        kitchen_mode=primary_mode,
        aisle_mm=min_aisle,
        mirror_side=False,
        rotate_tables=False,
    )
    pa3 = _build_single_plan(
        site=site,
        standards=standards,
        plan_id="PA3_ALT_LAYOUT",
        label=(
            f"Phương án đối chứng ({alt_mode})"
            if site.floor_mode == "GROUND_FULL"
            else "Đảo hướng bàn & lối đi"
        ),
        kitchen_mode=alt_mode if site.floor_mode == "GROUND_FULL" else primary_mode,
        aisle_mm=pref_aisle,
        mirror_side=True,
        rotate_tables=(site.floor_mode == "UPPER_DINING_ONLY"),
    )
    return [pa1, pa2, pa3]
