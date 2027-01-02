"""Space Planning Auto-Solver v2.0 — Atomic Equipment Blocks & Collision-Free Layouts (PA1, PA2, PA3).

Upgraded to v2.0 per T.K.B.V.T.C reference PDF & 8 newest Pho Ly Quoc Su projects (project_16..23):
- Every kitchen, counter, and dishwash item is an independent Atomic Equipment Block at real mm dimensions
  (NO percentage-squeezed mega-blocks -> zero text overlap, true-scale CAD editing & auto-dimensioning).
- Entrance door clearance zone is reserved BEFORE placing front counter/cashier -> zero door collisions.
- Supports Sliding Doors + Glass Partitions (AP_CUA) by default, optional Rice Cooker & Prep Table.
- Dining layouts follow newest 8 projects (SPACED_SINGLE / PAIRED_8_SEATS / TABLE_2).
"""

from __future__ import annotations

import math
from typing import Dict, List, Literal, Optional, Tuple

from shapely.geometry import Polygon, box

from core.collision_gate import (
    block_footprint_polygon,
    enclosure_segment_polygon,
    validate_layout,
)
from core.schemas import (
    BrandStandards,
    CombinedZonePosition,
    EnclosureSegment,
    LayoutPlan,
    PlacedBlock,
    SiteIR,
)


def _resolve_kitchen_mode(
    site: SiteIR,
) -> Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]:
    if site.kitchen_counter_mode in ("SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"):
        return site.kitchen_counter_mode
    if site.area_m2 < 45.0 or site.depth_mm < 8000.0:
        return "COMBINED_KITCHEN_COUNTER"
    return "SPLIT_COUNTER_KITCHEN"


def _resolve_dishwash_type(
    site: SiteIR,
) -> Literal["POSEIDON_FAST", "FLOOR_WASH", "ULTRASONIC_1M8_DRYER"]:
    """Resolve dishwash mode: AUTO prioritizes POSEIDON_FAST (>=50m2) or FLOOR_WASH (<50m2)."""
    raw = site.dishwash_type
    if raw == "SINK_WASH":
        return "FLOOR_WASH"
    if raw == "DISHWASHER_1M8":
        return "ULTRASONIC_1M8_DRYER"
    if raw in ("POSEIDON_FAST", "FLOOR_WASH", "ULTRASONIC_1M8_DRYER"):
        return raw
    if site.area_m2 >= 50.0 and site.frontage_w_mm >= 4800.0:
        return "POSEIDON_FAST"
    return "FLOOR_WASH"


def _resolve_counter_facing(
    site: SiteIR,
    kitchen_mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"],
    combined_pos: CombinedZonePosition,
) -> Literal["FACING_FRONT", "FACING_SIDE_AISLE"]:
    if site.counter_facing in ("FACING_FRONT", "FACING_SIDE_AISLE"):
        return site.counter_facing
    if kitchen_mode == "COMBINED_KITCHEN_COUNTER" and combined_pos == "REAR":
        return "FACING_FRONT"
    return "FACING_SIDE_AISLE"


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
    forbidden_polys: Optional[List[Polygon]] = None,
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
    for fb in (forbidden_polys or []):
        if fp.intersection(fb).area > 100.0:
            return False
    return True


def _build_single_plan(
    site: SiteIR,
    standards: BrandStandards,
    plan_id: str,
    label: str,
    kitchen_mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"],
    aisle_mm: float,
    seating_style: Literal["SPACED_SINGLE", "PAIRED_8_SEATS"] = "SPACED_SINGLE",
    mirror_side: bool = False,
    combined_pos: CombinedZonePosition = "FRONT",
) -> LayoutPlan:
    site_poly = Polygon(site.boundary_polygon)
    site_poly_tol = site_poly.buffer(5.0)
    min_x, min_y, max_x, max_y = site_poly.bounds
    W = max_x - min_x
    D = max_y - min_y
    obstacle_polys = [Polygon(o.polygon) for o in site.obstacles if len(o.polygon) >= 3]

    placed: List[PlacedBlock] = []
    placed_polys: List[Polygon] = []

    wall_pad = 100.0
    gap = 30.0
    dining_y_start = min_y + 500.0
    left_y_end = max_y - 250.0
    right_y_end = max_y - 250.0

    # --- 0. Determine Entrance Door X & Reserved Vestibule BEFORE placing front furniture ---
    ent_door_w = min(1500.0, max(1100.0, W * 0.24))
    than_tai_reserve = 560.0 if (site.floor_mode == "GROUND_FULL" and site.include_than_tai and W >= 5200.0) else 80.0
    if site.floor_mode == "GROUND_FULL":
        # Place entrance on the open side opposite the front counter/kitchen, leaving corner for Thần Tài
        if not mirror_side:
            entrance_cx = max_x - wall_pad - than_tai_reserve - ent_door_w * 0.5
            entrance_cx = max(min_x + W * 0.55, min(max_x - wall_pad - ent_door_w * 0.5 - 80.0, entrance_cx))
        else:
            entrance_cx = min_x + wall_pad + than_tai_reserve + ent_door_w * 0.5
            entrance_cx = min(min_x + W * 0.45, max(min_x + wall_pad + ent_door_w * 0.5 + 80.0, entrance_cx))
    else:
        entrance_cx = 0.5 * (min_x + max_x)

    door_vestibule = box(
        entrance_cx - ent_door_w * 0.45,
        min_y,
        entrance_cx + ent_door_w * 0.45,
        min_y + 920.0,
    )

    def try_add(blk: PlacedBlock, margin_mm: float = 0.0, allow_door_zone: bool = False) -> bool:
        forb = [] if allow_door_zone else [door_vestibule]
        if _can_place(blk, site_poly_tol, obstacle_polys, placed_polys, forbidden_polys=forb, margin_mm=margin_mm):
            placed.append(blk)
            placed_polys.append(block_footprint_polygon(blk))
            return True
        return False

    # --- 1. Utility (WC) at rear corner ---
    wc_w = min(1350.0, W * 0.28)
    wc_d = min(1550.0, D * 0.16)
    toilet_spec = standards.blocks_catalog.get("TOILET")
    wc_blk_name = toilet_spec.block_name if toilet_spec else "TOILET"
    wc_candidates = (
        [
            (max_x - wall_pad - wc_w / 2.0, max_y - wall_pad - wc_d / 2.0, "RIGHT"),
            (min_x + wall_pad + wc_w / 2.0, max_y - wall_pad - wc_d / 2.0, "LEFT"),
            (max_x - wall_pad - wc_w / 2.0, min_y + D * 0.5 - wc_d / 2.0, "RIGHT"),
        ]
        if not mirror_side
        else [
            (min_x + wall_pad + wc_w / 2.0, max_y - wall_pad - wc_d / 2.0, "LEFT"),
            (max_x - wall_pad - wc_w / 2.0, max_y - wall_pad - wc_d / 2.0, "RIGHT"),
            (min_x + wall_pad + wc_w / 2.0, min_y + D * 0.5 - wc_d / 2.0, "LEFT"),
        ]
    )
    wc_x, wc_y, wc_side = wc_candidates[0]
    wc_placed = False
    for cx_cand, cy_cand, side_cand in wc_candidates:
        if try_add(
            PlacedBlock(
                role="WC_ZONE",
                block_name=wc_blk_name,
                x=round(cx_cand, 1),
                y=round(cy_cand, 1),
                w_mm=round(wc_w, 1),
                d_mm=round(wc_d, 1),
                zone="UTILITY",
            )
        ):
            wc_x, wc_y, wc_side = cx_cand, cy_cand, side_cand
            wc_placed = True
            if wc_side == "RIGHT":
                right_y_end = min(right_y_end, wc_y - wc_d / 2.0 - 200.0)
            else:
                left_y_end = min(left_y_end, wc_y - wc_d / 2.0 - 200.0)
            break

    resolved_dishwash = _resolve_dishwash_type(site)
    resolved_facing = _resolve_counter_facing(site, kitchen_mode, combined_pos)

    def _place_atomic_kitchen_strip(
        kx1: float,
        kx2: float,
        ky_top: float,
        max_depth: float,
        kitchen_side: str,
    ) -> float:
        """Place atomic kitchen equipment at true mm dimensions along rear wall + lower prep/cold row.
        Returns the lowest Y coordinate occupied by kitchen equipment.
        """
        kw = kx2 - kx1
        if kw < 1600.0:
            return ky_top

        lowest_y = ky_top
        # Row 1 (Rear hot cooking strip along ky_top, depth 700mm): Gas Stove + Bone Pot (adjacent!) + Spice Rack / Rice Cooker
        stove_w = 1800.0 if kw >= 4600.0 else 1200.0
        stove_d = 700.0
        bone_w, bone_d = 750.0, 750.0
        cur_x = kx1

        # 1. Industrial Gas Stove (2 burners)
        if try_add(
            PlacedBlock(
                role="GAS_STOVE",
                block_name="GAS_STOVE",
                x=round(cur_x + stove_w / 2.0, 1),
                y=round(ky_top - stove_d / 2.0, 1),
                w_mm=stove_w,
                d_mm=stove_d,
                zone="KITCHEN",
            )
        ):
            cur_x += stove_w + gap
            lowest_y = min(lowest_y, ky_top - stove_d)

        # 2. Bone Simmering Pot (immediately adjacent to Gas Stove under shared exhaust hood!)
        if cur_x + bone_w <= kx2 + 10.0:
            if try_add(
                PlacedBlock(
                    role="BONE_POT",
                    block_name="BONE_POT",
                    x=round(cur_x + bone_w / 2.0, 1),
                    y=round(ky_top - bone_d / 2.0, 1),
                    w_mm=bone_w,
                    d_mm=bone_d,
                    zone="KITCHEN",
                )
            ):
                cur_x += bone_w + gap
                lowest_y = min(lowest_y, ky_top - bone_d)

        # 3. Spice Rack (700x700) if room permits
        if cur_x + 700.0 <= kx2 + 10.0:
            if try_add(
                PlacedBlock(
                    role="SPICE_RACK",
                    block_name="SPICE_RACK",
                    x=round(cur_x + 350.0, 1),
                    y=round(ky_top - 350.0, 1),
                    w_mm=700.0,
                    d_mm=700.0,
                    zone="KITCHEN",
                )
            ):
                cur_x += 700.0 + gap

        # 4. Optional Rice Cooker (1400x700) if YES or AUTO on wide kitchen
        want_rice = (site.include_rice_cooker == "YES") or (
            site.include_rice_cooker == "AUTO" and kw >= 4300.0
        )
        if want_rice and cur_x + 1400.0 <= kx2 + 10.0:
            if try_add(
                PlacedBlock(
                    role="RICE_COOKER",
                    block_name="RICE_COOKER",
                    x=round(cur_x + 700.0, 1),
                    y=round(ky_top - 350.0, 1),
                    w_mm=1400.0,
                    d_mm=700.0,
                    zone="KITCHEN",
                )
            ):
                cur_x += 1400.0 + gap

        # 5. Kitchen Fridge (650x650) on rear row if still room
        fridge_placed = False
        if cur_x + 650.0 <= kx2 + 10.0:
            if try_add(
                PlacedBlock(
                    role="FRIDGE_KITCHEN",
                    block_name="FRIDGE_KITCHEN",
                    x=round(cur_x + 325.0, 1),
                    y=round(ky_top - 325.0, 1),
                    w_mm=650.0,
                    d_mm=650.0,
                    zone="KITCHEN",
                )
            ):
                cur_x += 650.0 + gap
                fridge_placed = True

        # Row 2 (Prep & Cold Storage strip separated by 1000mm staff aisle + 250mm floor trench)
        row2_y_top = ky_top - max(stove_d, bone_d) - 1000.0
        if (ky_top - (row2_y_top - 650.0)) <= max_depth:
            rx = kx1
            # Chopping Table (1200x600)
            chop_w = 1200.0 if kw >= 2500.0 else 1000.0
            if rx + chop_w <= kx2 - 600.0:
                if try_add(
                    PlacedBlock(
                        role="CHOPPING_TABLE",
                        block_name="CHOPPING_TABLE",
                        x=round(rx + chop_w / 2.0, 1),
                        y=round(row2_y_top - 300.0, 1),
                        w_mm=chop_w,
                        d_mm=600.0,
                        zone="KITCHEN",
                    )
                ):
                    rx += chop_w + gap
                    lowest_y = min(lowest_y, row2_y_top - 600.0)

            # Freezer (1200x650)
            if rx + 1200.0 <= kx2 - 500.0:
                if try_add(
                    PlacedBlock(
                        role="FREEZER",
                        block_name="FREEZER",
                        x=round(rx + 600.0, 1),
                        y=round(row2_y_top - 325.0, 1),
                        w_mm=1200.0,
                        d_mm=650.0,
                        zone="KITCHEN",
                    )
                ):
                    rx += 1200.0 + gap
                    lowest_y = min(lowest_y, row2_y_top - 650.0)

            # Kitchen Fridge (650x650) if not placed on Row 1
            if not fridge_placed and rx + 650.0 <= kx2 - 350.0:
                if try_add(
                    PlacedBlock(
                        role="FRIDGE_KITCHEN",
                        block_name="FRIDGE_KITCHEN",
                        x=round(rx + 325.0, 1),
                        y=round(row2_y_top - 325.0, 1),
                        w_mm=650.0,
                        d_mm=650.0,
                        zone="KITCHEN",
                    )
                ):
                    rx += 650.0 + gap
                    lowest_y = min(lowest_y, row2_y_top - 650.0)

            # Optional Prep Table (1500x600) if wide/deep kitchen
            want_prep = (site.include_prep_island == "YES") or (
                site.include_prep_island == "AUTO" and kw >= 4200.0 and D >= 12000.0
            )
            if want_prep and rx + 1500.0 <= kx2 - 350.0:
                if try_add(
                    PlacedBlock(
                        role="PREP_TABLE",
                        block_name="PREP_TABLE",
                        x=round(rx + 750.0, 1),
                        y=round(row2_y_top - 300.0, 1),
                        w_mm=1500.0,
                        d_mm=600.0,
                        zone="KITCHEN",
                    )
                ):
                    lowest_y = min(lowest_y, row2_y_top - 600.0)

        if kitchen_side == "LEFT":
            nonlocal left_y_end
            left_y_end = min(left_y_end, lowest_y - 350.0)
        else:
            nonlocal right_y_end
            right_y_end = min(right_y_end, lowest_y - 350.0)
        return lowest_y

    # --- 2. Ground Floor: Serving Counter, Atomic Kitchen, Dishwash, Cashier ---
    if site.floor_mode == "GROUND_FULL":
        if kitchen_mode == "SPLIT_COUNTER_KITCHEN":
            # 2A-1. Front Serving Counter (Bàn ra đồ mặt đá + 2 nồi Chan/Chần) + Cashier clear of Entrance!
            counter_d = 900.0
            if W >= 5200.0:
                avail_front_w = (
                    (entrance_cx - ent_door_w * 0.5 - 120.0) - (min_x + wall_pad)
                    if not mirror_side
                    else (max_x - wall_pad) - (entrance_cx + ent_door_w * 0.5 + 120.0)
                )
                cash_w, cash_d = 900.0, 700.0
                counter_len = min(3200.0, max(2000.0, avail_front_w - cash_w - 60.0))
                if not mirror_side:
                    cx = min_x + wall_pad + counter_len / 2.0
                    cash_x = cx + counter_len / 2.0 + gap + cash_w / 2.0
                else:
                    cx = max_x - wall_pad - counter_len / 2.0
                    cash_x = cx - counter_len / 2.0 - gap - cash_w / 2.0
                cy = min_y + 200.0 + counter_d / 2.0

                if try_add(
                    PlacedBlock(
                        role="SERVE_COUNTER",
                        block_name="SERVE_COUNTER",
                        x=round(cx, 1),
                        y=round(cy, 1),
                        w_mm=round(counter_len, 1),
                        d_mm=counter_d,
                        zone="COUNTER",
                    )
                ):
                    try_add(
                        PlacedBlock(
                            role="CASHIER",
                            block_name="CASHIER",
                            x=round(cash_x, 1),
                            y=round(min_y + 200.0 + cash_d / 2.0, 1),
                            w_mm=cash_w,
                            d_mm=cash_d,
                            zone="COUNTER",
                        )
                    )
                    dining_y_start = max(dining_y_start, cy + counter_d / 2.0 + max(aisle_mm * 0.8, 900.0))
            else:
                # Narrow shop (<5.2m): vertical counter along side wall + cashier near entrance
                counter_len = min(2800.0, max(2000.0, D * 0.22))
                cx = (min_x + wall_pad + counter_d / 2.0) if not mirror_side else (max_x - wall_pad - counter_d / 2.0)
                cy = min_y + 1050.0 + counter_len / 2.0
                try_add(
                    PlacedBlock(
                        role="CASHIER",
                        block_name="CASHIER",
                        x=round(cx, 1),
                        y=round(min_y + 200.0 + 350.0, 1),
                        w_mm=counter_d,
                        d_mm=700.0,
                        zone="COUNTER",
                    )
                )
                try_add(
                    PlacedBlock(
                        role="SERVE_COUNTER",
                        block_name="SERVE_COUNTER",
                        x=round(cx, 1),
                        y=round(cy, 1),
                        w_mm=counter_d,
                        d_mm=round(counter_len, 1),
                        zone="COUNTER",
                    )
                )

            # 2A-2. Rear Atomic Back Kitchen (beside WC)
            if wc_side == "RIGHT":
                kx1 = min_x + wall_pad
                kx2 = (wc_x - wc_w / 2.0 - 200.0) if wc_placed else (max_x - wall_pad)
                _place_atomic_kitchen_strip(kx1, kx2, max_y - wall_pad, max_depth=min(2800.0, D * 0.26), kitchen_side="LEFT")
            else:
                kx1 = (wc_x + wc_w / 2.0 + 200.0) if wc_placed else (min_x + wall_pad)
                kx2 = max_x - wall_pad
                _place_atomic_kitchen_strip(kx1, kx2, max_y - wall_pad, max_depth=min(2800.0, D * 0.26), kitchen_side="RIGHT")

        else:
            # COMBINED_KITCHEN_COUNTER (FRONT or REAR) using Atomic Equipment Blocks!
            if combined_pos == "FRONT":
                avail_front_w = (
                    (entrance_cx - ent_door_w * 0.5 - 120.0) - (min_x + wall_pad)
                    if not mirror_side
                    else (max_x - wall_pad) - (entrance_cx + ent_door_w * 0.5 + 120.0)
                )
                comb_w = max(2200.0, min(3800.0, avail_front_w))
                comb_d = min(2600.0, max(2200.0, D * 0.23))
                fx1 = (min_x + wall_pad) if not mirror_side else (max_x - wall_pad - comb_w)
                fx2 = fx1 + comb_w

                if resolved_facing == "FACING_SIDE_AISLE":
                    # Vertical Serving Counter facing side walkway; Gas Stove + Bone Pot against side wall
                    s_w, s_d = 850.0, comb_d
                    sx = (fx2 - s_w / 2.0) if not mirror_side else (fx1 + s_w / 2.0)
                    sy = min_y + 200.0 + s_d / 2.0
                    try_add(
                        PlacedBlock(
                            role="SERVE_COUNTER",
                            block_name="SERVE_COUNTER",
                            x=round(sx, 1),
                            y=round(sy, 1),
                            w_mm=s_w,
                            d_mm=round(s_d, 1),
                            zone="KITCHEN_COUNTER",
                        )
                    )
                    # Cooking strip along outer wall inside combined zone (vertical 700x1200, rot=0!)
                    cook_x = (fx1 + 350.0) if not mirror_side else (fx2 - 350.0)
                    try_add(
                        PlacedBlock(
                            role="GAS_STOVE",
                            block_name="GAS_STOVE",
                            x=round(cook_x, 1),
                            y=round(min_y + 250.0 + 600.0, 1),
                            w_mm=700.0,
                            d_mm=1200.0,
                            rotation_deg=0.0,
                            zone="KITCHEN_COUNTER",
                        )
                    )
                    try_add(
                        PlacedBlock(
                            role="BONE_POT",
                            block_name="BONE_POT",
                            x=round(cook_x, 1),
                            y=round(min_y + 250.0 + 1200.0 + gap + 375.0, 1),
                            w_mm=700.0,
                            d_mm=750.0,
                            zone="KITCHEN_COUNTER",
                        )
                    )
                    dining_y_start = max(dining_y_start, min_y + 200.0 + comb_d + max(aisle_mm * 0.75, 850.0))
                else:
                    # FACING_FRONT: Horizontal Serving Counter + Cooking strip behind it
                    try_add(
                        PlacedBlock(
                            role="SERVE_COUNTER",
                            block_name="SERVE_COUNTER",
                            x=round(0.5 * (fx1 + fx2), 1),
                            y=round(min_y + 200.0 + 450.0, 1),
                            w_mm=round(comb_w, 1),
                            d_mm=900.0,
                            zone="KITCHEN_COUNTER",
                        )
                    )
                    cook_y = min_y + 200.0 + 900.0 + 850.0 + 350.0
                    try_add(
                        PlacedBlock(
                            role="GAS_STOVE",
                            block_name="GAS_STOVE",
                            x=round(fx1 + 600.0, 1),
                            y=round(cook_y, 1),
                            w_mm=1200.0,
                            d_mm=700.0,
                            zone="KITCHEN_COUNTER",
                        )
                    )
                    if fx1 + 1200.0 + gap + 750.0 <= fx2:
                        try_add(
                            PlacedBlock(
                                role="BONE_POT",
                                block_name="BONE_POT",
                                x=round(fx1 + 1200.0 + gap + 375.0, 1),
                                y=round(cook_y, 1),
                                w_mm=750.0,
                                d_mm=750.0,
                                zone="KITCHEN_COUNTER",
                            )
                        )
                    dining_y_start = max(dining_y_start, cook_y + 375.0 + max(aisle_mm * 0.75, 850.0))

                # Cashier on opposite side near entrance (clear of door vestibule!)
                cash_w, cash_d = 850.0, 700.0
                cash_x = (max_x - wall_pad - cash_w / 2.0) if not mirror_side else (min_x + wall_pad + cash_w / 2.0)
                cash_y = min_y + 1250.0 + cash_d / 2.0
                if W >= 5400.0:
                    try_add(
                        PlacedBlock(
                            role="CASHIER",
                            block_name="CASHIER",
                            x=round(cash_x, 1),
                            y=round(cash_y, 1),
                            w_mm=cash_w,
                            d_mm=cash_d,
                            zone="COUNTER",
                        )
                    )
            else:
                # REAR Combined Kitchen+Counter: Atomic kitchen along rear wall + Serving Counter in front facing entrance!
                if wc_side == "RIGHT":
                    kx1 = min_x + wall_pad
                    kx2 = (wc_x - wc_w / 2.0 - 200.0) if wc_placed else (max_x - wall_pad)
                    k_side = "LEFT"
                else:
                    kx1 = (wc_x + wc_w / 2.0 + 200.0) if wc_placed else (min_x + wall_pad)
                    kx2 = max_x - wall_pad
                    k_side = "RIGHT"

                # Rear hot strip
                _place_atomic_kitchen_strip(kx1, kx2, max_y - wall_pad, max_depth=900.0, kitchen_side=k_side)
                # Serving counter facing front entrance (separated by 950mm staff aisle)
                sc_w = min(3600.0, max(2000.0, (kx2 - kx1) - 200.0))
                sc_y = max_y - wall_pad - 750.0 - 950.0 - 450.0
                if try_add(
                    PlacedBlock(
                        role="SERVE_COUNTER",
                        block_name="SERVE_COUNTER",
                        x=round(kx1 + sc_w / 2.0, 1),
                        y=round(sc_y, 1),
                        w_mm=round(sc_w, 1),
                        d_mm=900.0,
                        zone="KITCHEN_COUNTER",
                    )
                ):
                    if k_side == "LEFT":
                        left_y_end = min(left_y_end, sc_y - 450.0 - 400.0)
                    else:
                        right_y_end = min(right_y_end, sc_y - 450.0 - 400.0)

                # Cashier near front entrance (clear of door vestibule!)
                cash_w, cash_d = 1000.0, 700.0
                cash_x = (min_x + wall_pad + cash_w / 2.0) if not mirror_side else (max_x - wall_pad - cash_w / 2.0)
                cash_y = min_y + 250.0 + cash_d / 2.0
                try_add(
                    PlacedBlock(
                        role="CASHIER",
                        block_name="CASHIER",
                        x=round(cash_x, 1),
                        y=round(cash_y, 1),
                        w_mm=cash_w,
                        d_mm=cash_d,
                        zone="COUNTER",
                    )
                )

        # 2B. Atomic Dishwash Zone (below WC on wet side): Machine/Floor-Wash + Dish Rack
        if D >= 9000.0:
            dw_top_y = (wc_y - wc_d / 2.0 - 120.0) if wc_placed else (max_y - wall_pad)
            dw_wall_x = (max_x - wall_pad) if wc_side == "RIGHT" else (min_x + wall_pad)
            dw_dir = -1.0 if wc_side == "RIGHT" else 1.0  # grow inward from side wall
            dw_lowest_y = dw_top_y

            if resolved_dishwash == "POSEIDON_FAST":
                # Máy rửa bát POSEIDON (650x700) + Kệ bát (1200x600 or 1500x600)
                p_w, p_d = 650.0, 700.0
                px = dw_wall_x + dw_dir * (p_w / 2.0)
                py = dw_top_y - p_d / 2.0
                if try_add(
                    PlacedBlock(
                        role="DISHWASHER_POSEIDON",
                        block_name="DISHWASHER_POSEIDON",
                        x=round(px, 1),
                        y=round(py, 1),
                        w_mm=p_w,
                        d_mm=p_d,
                        zone="KITCHEN",
                    )
                ):
                    dw_lowest_y = min(dw_lowest_y, py - p_d / 2.0)
                    # Place Dish Rack (600x1200 vertical along side wall below POSEIDON, or 1200x600 beside it)
                    rack_placed = False
                    for rw, rd, rx, ry in [
                        (1200.0, 600.0, dw_wall_x + dw_dir * (p_w + gap + 600.0), dw_top_y - 300.0),
                        (600.0, 1200.0, dw_wall_x + dw_dir * 300.0, py - p_d / 2.0 - gap - 600.0),
                    ]:
                        if try_add(
                            PlacedBlock(
                                role="DISH_RACK",
                                block_name="DISH_RACK",
                                x=round(rx, 1),
                                y=round(ry, 1),
                                w_mm=rw,
                                d_mm=rd,
                                zone="KITCHEN",
                            )
                        ):
                            dw_lowest_y = min(dw_lowest_y, ry - rd / 2.0)
                            rack_placed = True
                            break

            elif resolved_dishwash == "ULTRASONIC_1M8_DRYER":
                # Máy siêu âm 1m8 (1800x800) + Tủ sấy Newsun 1m2 (1270x600) + Kệ bát (1200x600)
                m_w, m_d = 1800.0, 800.0
                mx = dw_wall_x + dw_dir * (m_w / 2.0)
                my = dw_top_y - m_d / 2.0
                if try_add(
                    PlacedBlock(
                        role="DISHWASHER_ULTRA18",
                        block_name="DISHWASHER_ULTRA18",
                        x=round(mx, 1),
                        y=round(my, 1),
                        w_mm=m_w,
                        d_mm=m_d,
                        zone="KITCHEN",
                    )
                ):
                    dw_lowest_y = min(dw_lowest_y, my - m_d / 2.0)
                    # Tủ sấy Newsun 1m2 (1270x600) below it
                    dy_pos = my - m_d / 2.0 - gap - 300.0
                    if try_add(
                        PlacedBlock(
                            role="DRYER_CABINET",
                            block_name="DRYER_CABINET",
                            x=round(dw_wall_x + dw_dir * 635.0, 1),
                            y=round(dy_pos, 1),
                            w_mm=1270.0,
                            d_mm=600.0,
                            zone="KITCHEN",
                        )
                    ):
                        dw_lowest_y = min(dw_lowest_y, dy_pos - 300.0)
                    # Kệ bát (1200x600)
                    ry_pos = dw_lowest_y - gap - 300.0
                    if try_add(
                        PlacedBlock(
                            role="DISH_RACK",
                            block_name="DISH_RACK",
                            x=round(dw_wall_x + dw_dir * 600.0, 1),
                            y=round(ry_pos, 1),
                            w_mm=1200.0,
                            d_mm=600.0,
                            zone="KITCHEN",
                        )
                    ):
                        dw_lowest_y = min(dw_lowest_y, ry_pos - 300.0)
            else:
                # FLOOR_WASH: Rửa bệt (1200x600) + Kệ bát (1200x600)
                fw_w, fw_d = 1200.0, 600.0
                fx = dw_wall_x + dw_dir * (fw_w / 2.0)
                fy = dw_top_y - fw_d / 2.0
                if try_add(
                    PlacedBlock(
                        role="FLOOR_WASH_AREA",
                        block_name="FLOOR_WASH_AREA",
                        x=round(fx, 1),
                        y=round(fy, 1),
                        w_mm=fw_w,
                        d_mm=fw_d,
                        zone="KITCHEN",
                    )
                ):
                    dw_lowest_y = min(dw_lowest_y, fy - fw_d / 2.0)
                    ry = fy - fw_d / 2.0 - gap - 300.0
                    if try_add(
                        PlacedBlock(
                            role="DISH_RACK",
                            block_name="DISH_RACK",
                            x=round(dw_wall_x + dw_dir * 600.0, 1),
                            y=round(ry, 1),
                            w_mm=1200.0,
                            d_mm=600.0,
                            zone="KITCHEN",
                        )
                    ):
                        dw_lowest_y = min(dw_lowest_y, ry - 300.0)

            if dw_lowest_y < dw_top_y:
                if wc_side == "RIGHT":
                    right_y_end = min(right_y_end, dw_lowest_y - 280.0)
                else:
                    left_y_end = min(left_y_end, dw_lowest_y - 280.0)

        # 2C. Brand Logo Wall on wall opposite side entrance aisle
        if resolved_facing == "FACING_SIDE_AISLE":
            front_kitchen_on_left = not mirror_side
            lw_w = 130.0
            lw_d = min(1800.0, max(1200.0, D * 0.14))
            lw_x = (max_x - wall_pad - lw_w / 2.0) if front_kitchen_on_left else (min_x + wall_pad + lw_w / 2.0)
            lw_y = min_y + 850.0 + lw_d / 2.0
            try_add(
                PlacedBlock(
                    role="LOGO_WALL",
                    block_name="LOGO_WALL",
                    x=round(lw_x, 1),
                    y=round(lw_y, 1),
                    w_mm=lw_w,
                    d_mm=round(lw_d, 1),
                    zone="COUNTER",
                )
            )

    # --- 2D. Build 50x50 Steel + Glass Kitchen Enclosure Frame (L-shape / U-shape) ---
    enclosure_segments: List[EnclosureSegment] = []
    if site.floor_mode == "GROUND_FULL":
        frame_t = 50.0
        half_t = frame_t / 2.0
        pad_out = half_t + 10.0  # 35mm centerline offset -> 10mm clear of equipment footprint

        def _clamp_x(val: float) -> float:
            return round(max(min_x + half_t + 5.0, min(max_x - half_t - 5.0, val)), 1)

        def _clamp_y(val: float) -> float:
            return round(max(min_y + half_t + 5.0, min(max_y - half_t - 5.0, val)), 1)

        def _door_width_for_span(span_mm: float) -> float:
            if span_mm >= 2200.0:
                return 1200.0
            if span_mm >= 1400.0:
                return 900.0
            return round(max(750.0, span_mm * 0.55), 0)

        def _add_enclosure_seg(
            kind: Literal["MAIN_FACE", "SIDE_FACE", "BACK_PARTITION"],
            x1: float,
            y1: float,
            x2: float,
            y2: float,
            has_door: bool = False,
        ) -> None:
            cx1, cy1, cx2, cy2 = _clamp_x(x1), _clamp_y(y1), _clamp_x(x2), _clamp_y(y2)
            seg_len = math.hypot(cx2 - cx1, cy2 - cy1)
            if seg_len < 400.0:
                return
            dw = _door_width_for_span(seg_len) if has_door else 0.0
            doff = round(seg_len * 0.5, 1) if has_door else 0.0
            seg = EnclosureSegment(
                kind=kind,
                x1=cx1,
                y1=cy1,
                x2=cx2,
                y2=cy2,
                thickness_mm=frame_t,
                has_door=has_door,
                door_width_mm=dw,
                door_offset_mm=doff,
            )
            seg_poly = enclosure_segment_polygon(seg)
            # Check against placed equipment blocks only (allow L-corner join between MAIN_FACE and SIDE_FACE)
            for pp in equip_polys_snapshot:
                if seg_poly.intersection(pp).area > 100.0:
                    return
            enclosure_segments.append(seg)
            placed_polys.append(seg_poly)

        equip_polys_snapshot = list(placed_polys)

        serve_blocks = [b for b in placed if b.role in ("SERVE_COUNTER", "PHO_COUNTER")]
        if kitchen_mode == "COMBINED_KITCHEN_COUNTER":
            kc_blocks = [b for b in placed if b.zone in ("KITCHEN_COUNTER", "KITCHEN") and b.role not in ("DISHWASHER_POSEIDON", "DISHWASHER_ULTRA18", "DRYER_CABINET", "FLOOR_WASH_AREA", "DISH_RACK")]
            if serve_blocks and kc_blocks:
                sc = serve_blocks[0]
                bx1 = min(b.x - b.w_mm / 2.0 for b in kc_blocks)
                bx2 = max(b.x + b.w_mm / 2.0 for b in kc_blocks)
                by1 = min(b.y - b.d_mm / 2.0 for b in kc_blocks)
                by2 = max(b.y + b.d_mm / 2.0 for b in kc_blocks)
                if combined_pos == "FRONT":
                    if resolved_facing == "FACING_SIDE_AISLE":
                        # Main face vertical along aisle-side of serving counter
                        if not mirror_side:
                            mx = bx2 + pad_out
                            _add_enclosure_seg("MAIN_FACE", mx, by1, mx, by2 + pad_out, has_door=False)
                            _add_enclosure_seg("SIDE_FACE", min_x + half_t + 5.0, by2 + pad_out, mx, by2 + pad_out, has_door=True)
                        else:
                            mx = bx1 - pad_out
                            _add_enclosure_seg("MAIN_FACE", mx, by1, mx, by2 + pad_out, has_door=False)
                            _add_enclosure_seg("SIDE_FACE", mx, by2 + pad_out, max_x - half_t - 5.0, by2 + pad_out, has_door=True)
                        dining_y_start = max(dining_y_start, by2 + pad_out + half_t + 120.0)
                    else:
                        # FACING_FRONT: Main face horizontal at front of serving counter + Side face along aisle with door
                        my_front = by1 - pad_out
                        if not mirror_side:
                            sx = bx2 + pad_out
                            _add_enclosure_seg("MAIN_FACE", min_x + half_t + 5.0, my_front, sx, my_front, has_door=False)
                            _add_enclosure_seg("SIDE_FACE", sx, my_front, sx, by2 + pad_out, has_door=True)
                            _add_enclosure_seg("BACK_PARTITION", min_x + half_t + 5.0, by2 + pad_out, sx, by2 + pad_out, has_door=False)
                        else:
                            sx = bx1 - pad_out
                            _add_enclosure_seg("MAIN_FACE", sx, my_front, max_x - half_t - 5.0, my_front, has_door=False)
                            _add_enclosure_seg("SIDE_FACE", sx, my_front, sx, by2 + pad_out, has_door=True)
                            _add_enclosure_seg("BACK_PARTITION", sx, by2 + pad_out, max_x - half_t - 5.0, by2 + pad_out, has_door=False)
                        dining_y_start = max(dining_y_start, by2 + pad_out + half_t + 120.0)
                else:
                    # REAR combined: Main face horizontal along front of serving counter + Side face vertical to rear wall with door
                    my_front = sc.y - sc.d_mm / 2.0 - pad_out
                    if wc_side == "RIGHT":
                        sx = max(bx2, sc.x + sc.w_mm / 2.0) + pad_out
                        _add_enclosure_seg("MAIN_FACE", min_x + half_t + 5.0, my_front, sx, my_front, has_door=False)
                        _add_enclosure_seg("SIDE_FACE", sx, my_front, sx, max_y - half_t - 5.0, has_door=True)
                        left_y_end = min(left_y_end, my_front - half_t - 180.0)
                    else:
                        sx = min(bx1, sc.x - sc.w_mm / 2.0) - pad_out
                        _add_enclosure_seg("MAIN_FACE", sx, my_front, max_x - half_t - 5.0, my_front, has_door=False)
                        _add_enclosure_seg("SIDE_FACE", sx, my_front, sx, max_y - half_t - 5.0, has_door=True)
                        right_y_end = min(right_y_end, my_front - half_t - 180.0)
        else:
            # SPLIT_COUNTER_KITCHEN: Front Counter L-frame + Rear Kitchen partition with door
            if serve_blocks:
                sc = serve_blocks[0]
                sc_x1, sc_x2 = sc.x - sc.w_mm / 2.0, sc.x + sc.w_mm / 2.0
                sc_y1, sc_y2 = sc.y - sc.d_mm / 2.0, sc.y + sc.d_mm / 2.0
                if sc.w_mm >= sc.d_mm:
                    # Horizontal front counter
                    my_top = sc_y2 + pad_out
                    if not mirror_side:
                        _add_enclosure_seg("MAIN_FACE", min_x + half_t + 5.0, my_top, sc_x2 + pad_out, my_top, has_door=False)
                        _add_enclosure_seg("SIDE_FACE", sc_x2 + pad_out, sc_y1, sc_x2 + pad_out, my_top, has_door=False)
                    else:
                        _add_enclosure_seg("MAIN_FACE", sc_x1 - pad_out, my_top, max_x - half_t - 5.0, my_top, has_door=False)
                        _add_enclosure_seg("SIDE_FACE", sc_x1 - pad_out, sc_y1, sc_x1 - pad_out, my_top, has_door=False)
                    dining_y_start = max(dining_y_start, my_top + half_t + 120.0)
                else:
                    # Vertical front counter along side wall
                    if not mirror_side:
                        mx = sc_x2 + pad_out
                        _add_enclosure_seg("MAIN_FACE", mx, sc_y1, mx, sc_y2 + pad_out, has_door=False)
                        _add_enclosure_seg("SIDE_FACE", min_x + half_t + 5.0, sc_y2 + pad_out, mx, sc_y2 + pad_out, has_door=False)
                    else:
                        mx = sc_x1 - pad_out
                        _add_enclosure_seg("MAIN_FACE", mx, sc_y1, mx, sc_y2 + pad_out, has_door=False)
                        _add_enclosure_seg("SIDE_FACE", mx, sc_y2 + pad_out, max_x - half_t - 5.0, sc_y2 + pad_out, has_door=False)

            rear_kit = [
                b for b in placed
                if b.zone == "KITCHEN" and b.role in (
                    "GAS_STOVE", "BONE_POT", "SPICE_RACK", "RICE_COOKER",
                    "CHOPPING_TABLE", "PREP_TABLE", "FREEZER", "FRIDGE_KITCHEN",
                )
            ]
            if rear_kit:
                rk_x1 = min(b.x - b.w_mm / 2.0 for b in rear_kit)
                rk_x2 = max(b.x + b.w_mm / 2.0 for b in rear_kit)
                rk_ybot = min(b.y - b.d_mm / 2.0 for b in rear_kit) - 160.0
                if wc_side == "RIGHT":
                    _add_enclosure_seg("BACK_PARTITION", min_x + half_t + 5.0, rk_ybot, rk_x2 + pad_out, rk_ybot, has_door=True)
                    left_y_end = min(left_y_end, rk_ybot - half_t - 150.0)
                else:
                    _add_enclosure_seg("BACK_PARTITION", rk_x1 - pad_out, rk_ybot, max_x - half_t - 5.0, rk_ybot, has_door=True)
                    right_y_end = min(right_y_end, rk_ybot - half_t - 150.0)

    # --- 3. Reserve main vertical walkway aisle from entrance to rear ---
    if W >= 4800.0:
        aisle_x_center = min_x + W * (0.52 if not mirror_side else 0.48)
    else:
        aisle_x_center = (max_x - aisle_mm / 2.0 - wall_pad) if not mirror_side else (min_x + aisle_mm / 2.0 + wall_pad)

    aisle_corridor = box(
        aisle_x_center - aisle_mm / 2.0,
        min_y,
        aisle_x_center + aisle_mm / 2.0,
        max_y,
    )

    # --- 3B. Optional Bàn Thần Tài & Tủ Mát Bán Nước (clear of door vestibule & aisle) ---
    if site.floor_mode == "GROUND_FULL":
        if site.include_than_tai:
            tt_s = 500.0
            for cand_x, cand_y in [
                (max_x - wall_pad - tt_s / 2.0, min_y + wall_pad + tt_s / 2.0),
                (min_x + wall_pad + tt_s / 2.0, min_y + wall_pad + tt_s / 2.0),
                (max_x - wall_pad - tt_s / 2.0, min_y + 950.0),
            ]:
                cand_tt = PlacedBlock(
                    role="THAN_TAI",
                    block_name="THAN_TAI",
                    x=round(cand_x, 1),
                    y=round(cand_y, 1),
                    w_mm=tt_s,
                    d_mm=tt_s,
                    zone="FRONT_DECOR",
                )
                if block_footprint_polygon(cand_tt).intersection(aisle_corridor).area <= 10.0 and try_add(cand_tt):
                    break

        if site.include_drink_fridge:
            df_w, df_d = 700.0, 650.0
            # Priority 1: Tucked against the side wall immediately outside the kitchen/counter enclosure
            # (never blocking the front entrance corridor!)
            front_entry_corridor = box(
                entrance_cx - max(ent_door_w * 0.5, 550.0),
                min_y,
                entrance_cx + max(ent_door_w * 0.5, 550.0),
                dining_y_start + 200.0,
            )
            priority_candidates: List[Tuple[float, float]] = []
            sc_list = [b for b in placed if b.role in ("SERVE_COUNTER", "PHO_COUNTER")]
            if sc_list:
                sc0 = sc_list[0]
                wall_side_x = (min_x + wall_pad + df_w / 2.0) if sc0.x < 0.5 * (min_x + max_x) else (max_x - wall_pad - df_w / 2.0)
                if combined_pos == "REAR" and kitchen_mode == "COMBINED_KITCHEN_COUNTER":
                    priority_candidates.append((wall_side_x, sc0.y - sc0.d_mm / 2.0 - df_d / 2.0 - 120.0))
                else:
                    priority_candidates.append((wall_side_x, dining_y_start + df_d / 2.0 + 60.0))
            candidates = priority_candidates + [
                (min_x + wall_pad + df_w / 2.0, left_y_end - df_d / 2.0 - 60.0),
                (max_x - wall_pad - df_w / 2.0, dining_y_start + df_d / 2.0 + 60.0),
                (min_x + wall_pad + df_w / 2.0, dining_y_start + df_d / 2.0 + 60.0),
                (max_x - wall_pad - df_w / 2.0, right_y_end - df_d / 2.0 - 60.0),
            ]
            for cand_x, cand_y in candidates:
                cand_df = PlacedBlock(
                    role="DRINK_FRIDGE",
                    block_name="DRINK_FRIDGE",
                    x=round(cand_x, 1),
                    y=round(cand_y, 1),
                    w_mm=df_w,
                    d_mm=df_d,
                    zone="DINING_SERVICE",
                )
                fp_df = block_footprint_polygon(cand_df)
                if (
                    fp_df.intersection(aisle_corridor).area <= 10.0
                    and fp_df.intersection(front_entry_corridor).area <= 10.0
                    and try_add(cand_df)
                ):
                    break

    # --- 4. Pack Dining Zone per NEWEST 8 PROJECTS (project_16..23) ---
    t4_name, t4_raw_w, t4_raw_d = _get_table_dims(standards, "TABLE_4", 1200.0, 1487.0)
    t2_name, t2_raw_w, t2_raw_d = _get_table_dims(standards, "TABLE_2", 1487.0, 700.0)

    chair_aisle_gap = 480.0 if aisle_mm >= 1100.0 else 400.0
    left_band = (min_x + wall_pad, aisle_x_center - aisle_mm / 2.0 - 40.0, left_y_end)
    right_band = (aisle_x_center + aisle_mm / 2.0 + 40.0, max_x - wall_pad, right_y_end)
    bands = [left_band, right_band] if not mirror_side else [right_band, left_band]

    def pack_spaced_or_paired(
        x_start: float,
        x_end: float,
        y_start: float,
        y_end: float,
        role: str,
        bname: str,
        raw_w: float,
        raw_d: float,
        rot_deg: float,
        style: Literal["SPACED_SINGLE", "PAIRED_8_SEATS"],
        seats: int,
    ) -> None:
        fp_w, fp_d = (raw_d, raw_w) if (rot_deg % 180 == 90) else (raw_w, raw_d)
        if (x_end - x_start) < fp_w or (y_end - y_start) < fp_d:
            return

        step_x = fp_w + chair_aisle_gap
        cur_x = x_start + fp_w / 2.0
        while cur_x + fp_w / 2.0 <= x_end + 1.0:
            cur_y = y_start + fp_d / 2.0
            pair_idx = 0
            while cur_y + fp_d / 2.0 <= y_end + 1.0:
                cand = PlacedBlock(
                    role=role,
                    block_name=bname,
                    x=round(cur_x, 1),
                    y=round(cur_y, 1),
                    rotation_deg=rot_deg,
                    w_mm=round(raw_w, 1),
                    d_mm=round(raw_d, 1),
                    seats=seats,
                    zone="DINING",
                )
                fp = block_footprint_polygon(cand)
                placed_ok = False
                if fp.intersection(aisle_corridor).area <= 10.0:
                    placed_ok = try_add(cand, margin_mm=0.0)

                if style == "PAIRED_8_SEATS" and role == "TABLE_4":
                    if pair_idx % 2 == 0 and placed_ok:
                        cur_y += fp_d + 10.0
                    else:
                        cur_y += fp_d + 620.0
                    pair_idx += 1
                else:
                    gap_y = 520.0 if (aisle_mm >= 1100.0) else 420.0
                    cur_y += fp_d + gap_y
            cur_x += step_x

    # Pass 1: TABLE_4 rotated 90°
    for b_idx, (bx1, bx2, by_end) in enumerate(bands):
        wing_style = seating_style
        if W >= 7200.0 and seating_style == "PAIRED_8_SEATS" and b_idx == 1:
            wing_style = "SPACED_SINGLE"
        pack_spaced_or_paired(
            bx1, bx2, dining_y_start, by_end,
            role="TABLE_4", bname=t4_name,
            raw_w=t4_raw_w, raw_d=t4_raw_d, rot_deg=90.0,
            style=wing_style, seats=4,
        )

    # Pass 2: Fallback unrotated TABLE_4 (0°)
    for bx1, bx2, by_end in bands:
        pack_spaced_or_paired(
            bx1, bx2, dining_y_start, by_end,
            role="TABLE_4", bname=t4_name,
            raw_w=t4_raw_w, raw_d=t4_raw_d, rot_deg=0.0,
            style="SPACED_SINGLE", seats=4,
        )

    # Pass 3: TABLE_2 along remaining narrow strips
    for bx1, bx2, by_end in bands:
        pack_spaced_or_paired(
            bx1, bx2, dining_y_start, by_end,
            role="TABLE_2", bname=t2_name,
            raw_w=t2_raw_w, raw_d=t2_raw_d, rot_deg=0.0,
            style="SPACED_SINGLE", seats=2,
        )
        pack_spaced_or_paired(
            bx1, bx2, dining_y_start, by_end,
            role="TABLE_2", bname=t2_name,
            raw_w=t2_raw_w, raw_d=t2_raw_d, rot_deg=90.0,
            style="SPACED_SINGLE", seats=2,
        )

    table_counts: Dict[str, int] = {}
    total_seats = 0
    for b in placed:
        if b.seats > 0:
            table_counts[b.role] = table_counts.get(b.role, 0) + 1
            total_seats += b.seats

    # Refine entrance_cx to sit strictly centered in the unobstructed frontage gap (excluding corner Thần Tài)
    front_obs = [
        b for b in placed
        if (b.y - b.d_mm / 2.0) < (min_y + 1100.0) and b.role not in ("THAN_TAI", "LOGO_WALL")
    ]
    if front_obs:
        fb_min_x = min(b.x - b.w_mm / 2.0 for b in front_obs)
        fb_max_x = max(b.x + b.w_mm / 2.0 for b in front_obs)
        tt_blocks = [b for b in placed if b.role == "THAN_TAI"]
        right_limit = max_x - wall_pad
        left_limit = min_x + wall_pad
        for tt in tt_blocks:
            if tt.x > 0.5 * (min_x + max_x):
                right_limit = min(right_limit, tt.x - tt.w_mm / 2.0 - 40.0)
            else:
                left_limit = max(left_limit, tt.x + tt.w_mm / 2.0 + 40.0)
        left_gap = fb_min_x - left_limit
        right_gap = right_limit - fb_max_x
        if right_gap >= left_gap and right_gap >= 900.0:
            entrance_cx = fb_max_x + right_gap / 2.0
        elif left_gap >= 900.0:
            entrance_cx = left_limit + left_gap / 2.0

    plan = LayoutPlan(
        plan_id=plan_id,
        label=label,
        kitchen_counter_mode=kitchen_mode,
        combined_zone_position=combined_pos if kitchen_mode == "COMBINED_KITCHEN_COUNTER" else None,
        counter_facing_used=resolved_facing,
        seating_style_used=seating_style,
        dishwash_type=resolved_dishwash,
        front_door_type=site.front_door_type,
        entrance_center_x=round(entrance_cx, 1),
        floor_mode=site.floor_mode,
        ceiling_height_mm=site.ceiling_height_mm,
        placed_blocks=placed,
        kitchen_enclosure=enclosure_segments,
        total_seats=total_seats,
        table_counts=table_counts,
        min_aisle_mm=aisle_mm,
        collision_free=False,
    )
    report = validate_layout(site, plan, min_aisle_mm=aisle_mm)
    if not report.passed and aisle_mm > standards.ergonomics.main_aisle_min_mm:
        fallback_report = validate_layout(site, plan, min_aisle_mm=standards.ergonomics.main_aisle_min_mm)
        if fallback_report.passed:
            report = fallback_report
            plan.min_aisle_mm = standards.ergonomics.main_aisle_min_mm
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
    comb_pos = site.combined_zone_position

    if site.seating_style == "SPACED_SINGLE":
        s1, s2, s3 = "SPACED_SINGLE", "SPACED_SINGLE", "PAIRED_8_SEATS"
    elif site.seating_style == "PAIRED_8_SEATS":
        s1, s2, s3 = "PAIRED_8_SEATS", "PAIRED_8_SEATS", "SPACED_SINGLE"
    else:
        s1, s2, s3 = "SPACED_SINGLE", "PAIRED_8_SEATS", "SPACED_SINGLE"

    def _mode_vi(m: str, pos: str) -> str:
        if m == "COMBINED_KITCHEN_COUNTER":
            return f"Gộp Quầy+Bếp ({'Đầu nhà' if pos == 'FRONT' else 'Cuối nhà'})"
        return "Tách Quầy đầu + Bếp cuối"

    def _seat_vi(s: str) -> str:
        return "Cụm 2 bàn ghép" if s == "PAIRED_8_SEATS" else "Bàn rời thoáng"

    pa1 = _build_single_plan(
        site=site,
        standards=standards,
        plan_id="PA1_BALANCED",
        label=f"Cân bằng ({_seat_vi(s1)}) — {_mode_vi(primary_mode, comb_pos)}",
        kitchen_mode=primary_mode,
        aisle_mm=pref_aisle,
        seating_style=s1,
        mirror_side=False,
        combined_pos=comb_pos,
    )
    pa2 = _build_single_plan(
        site=site,
        standards=standards,
        plan_id="PA2_MAX_SEATS",
        label=f"Tối ưu chỗ ngồi ({_seat_vi(s2)}) — {_mode_vi(primary_mode, comb_pos)}",
        kitchen_mode=primary_mode,
        aisle_mm=min_aisle,
        seating_style=s2,
        mirror_side=False,
        combined_pos=comb_pos,
    )
    pa3 = _build_single_plan(
        site=site,
        standards=standards,
        plan_id="PA3_ALT_LAYOUT",
        label=(
            f"Đối chứng ({_seat_vi(s3)}) — {_mode_vi(alt_mode, comb_pos)}"
            if site.floor_mode == "GROUND_FULL"
            else f"Đảo hướng ({_seat_vi(s3)})"
        ),
        kitchen_mode=alt_mode if site.floor_mode == "GROUND_FULL" else primary_mode,
        aisle_mm=pref_aisle,
        seating_style=s3,
        mirror_side=True,
        combined_pos=comb_pos,
    )
    return [pa1, pa2, pa3]
