"""Space Planning Auto-Solver generating 3 collision-free layouts (PA1, PA2, PA3).

Learned directly from the 8 newest high-finish Pho Ly Quoc Su projects (project_16..23):
- Optional Bàn Thần Tài (500x500) at front entrance corner facing doorway.
- Optional Tủ Mát Bán Nước (700x650) separated in customer zone near counter/entrance.
- Dedicated Khu Rửa Bát (SINK_WASH or DISHWASHER_1M8) at rear wet zone beside WC.
- Bàn Thu Ngân ALWAYS near main entrance (even when Combined Kitchen+Counter is at rear).
- Dining layouts follow newest 8 projects (NEVER an unbroken 6-table wall!):
  * SPACED_SINGLE: spaced single TABLE_4 (comfortable gap between every table, project_20/21).
  * PAIRED_8_SEATS: paired 2×TABLE_4 clusters (8 seats) with walkthrough gaps between pairs (project_17/18/21).
  * TABLE_2 fills narrower strips.
"""

from __future__ import annotations

from typing import Dict, List, Literal, Tuple

from shapely.geometry import Polygon, box

from core.collision_gate import block_footprint_polygon, validate_layout
from core.schemas import (
    BrandStandards,
    CombinedZonePosition,
    LayoutPlan,
    PlacedBlock,
    SeatingStyle,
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
    # AUTO priority: PA3 POSEIDON for medium/large shops, PA1 Rửa bệt for small/narrow shops
    if site.area_m2 >= 50.0 and site.frontage_w_mm >= 4800.0:
        return "POSEIDON_FAST"
    return "FLOOR_WASH"


def _resolve_counter_facing(
    site: SiteIR,
    kitchen_mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"],
    combined_pos: CombinedZonePosition,
) -> Literal["FACING_FRONT", "FACING_SIDE_AISLE"]:
    """Resolve serving counter & menu facing direction:
    - Rear kitchen/counter -> FACING_FRONT (Image 2: faces main entrance directly).
    - Front kitchen/counter -> FACING_SIDE_AISLE (Image 3: faces side walkway with Logo Wall opposite).
    """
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

    def try_add(blk: PlacedBlock, margin_mm: float = 0.0) -> bool:
        if _can_place(blk, site_poly_tol, obstacle_polys, placed_polys, margin_mm=margin_mm):
            placed.append(blk)
            placed_polys.append(block_footprint_polygon(blk))
            return True
        return False

    wall_pad = 120.0
    dining_y_start = min_y + 500.0
    left_y_end = max_y - 250.0
    right_y_end = max_y - 250.0

    # --- 1. Utility (WC) at rear corner (with fallback for L-shaped / irregular polygons) ---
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

    # --- 2. Ground Floor: Kitchen, Counter, Dishwash, Cashier, Thần Tài, Drink Fridge ---
    if site.floor_mode == "GROUND_FULL":
        # 2A. Counter & Kitchen (SPLIT vs COMBINED) — ALWAYS placed before Dishwash so Back Kitchen is never evicted!
        if kitchen_mode == "SPLIT_COUNTER_KITCHEN":
            preset = standards.kitchen_counter_presets["SPLIT_COUNTER_KITCHEN"]
            counter_d = min(1150.0, max(950.0, W * 0.19))  # 2-layer Ra Đồ + Chan/Chần counter
            if W >= 5200.0:
                counter_len = min(preset.counter_w_mm, max(2200.0, W - 2850.0))
                cx = (min_x + wall_pad + counter_len / 2.0) if not mirror_side else (max_x - wall_pad - counter_len / 2.0)
                cy = min_y + 380.0 + counter_d / 2.0
                if try_add(
                    PlacedBlock(
                        role="PHO_COUNTER",
                        block_name="PHO_COUNTER",
                        x=round(cx, 1),
                        y=round(cy, 1),
                        w_mm=round(counter_len, 1),
                        d_mm=round(counter_d, 1),
                        zone="COUNTER",
                    )
                ):
                    cash_w, cash_d = 850.0, min(counter_d, 850.0)
                    cash_x = (
                        (cx + counter_len / 2.0 + cash_w / 2.0 + 40.0)
                        if not mirror_side
                        else (cx - counter_len / 2.0 - cash_w / 2.0 - 40.0)
                    )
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
                    dining_y_start = max(dining_y_start, cy + counter_d / 2.0 + max(aisle_mm * 0.8, 900.0))
            else:
                counter_len = min(preset.counter_w_mm, max(2200.0, D * 0.25))
                cx = (min_x + wall_pad + counter_d / 2.0) if not mirror_side else (max_x - wall_pad - counter_d / 2.0)
                cy = min_y + 1150.0 + counter_len / 2.0
                try_add(
                    PlacedBlock(
                        role="CASHIER",
                        block_name="CASHIER",
                        x=round(cx, 1),
                        y=round(min_y + 300.0 + 400.0, 1),
                        w_mm=round(counter_d, 1),
                        d_mm=800.0,
                        zone="COUNTER",
                    )
                )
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

            # Back Kitchen (project_21 style: Gas+Bone hood + L-drain + Center Chopping Island + Kệ bát + Tủ đông/mát)
            bk_w = min(max(preset.back_kitchen_min_w_mm, W - wc_w - 500.0), W - wc_w - 320.0)
            bk_d = min(max(preset.back_kitchen_min_d_mm, 2500.0), max(2100.0, D * 0.24))
            if bk_w >= 1600.0:
                bk_candidates = (
                    [
                        (min_x + wall_pad + bk_w / 2.0, max_y - wall_pad - bk_d / 2.0, "LEFT"),
                        (max_x - wall_pad - bk_w / 2.0, max_y - wall_pad - bk_d / 2.0, "RIGHT"),
                    ]
                    if not mirror_side
                    else [
                        (max_x - wall_pad - bk_w / 2.0, max_y - wall_pad - bk_d / 2.0, "RIGHT"),
                        (min_x + wall_pad + bk_w / 2.0, max_y - wall_pad - bk_d / 2.0, "LEFT"),
                    ]
                )
                for bk_x, bk_y, bk_side in bk_candidates:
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
                        if bk_side == "LEFT":
                            left_y_end = min(left_y_end, bk_y - bk_d / 2.0 - 350.0)
                        else:
                            right_y_end = min(right_y_end, bk_y - bk_d / 2.0 - 350.0)
                        break

        else:
            # COMBINED_KITCHEN_COUNTER (FRONT or REAR) + Cashier ALWAYS near entrance!
            preset = standards.kitchen_counter_presets["COMBINED_KITCHEN_COUNTER"]
            if combined_pos == "FRONT":
                cash_w, cash_d = 850.0, 700.0
                reserve_opposite = (cash_w + aisle_mm + 80.0) if W >= 5600.0 else max(aisle_mm + 450.0, 1650.0)
                max_front_w = max(2400.0, W - reserve_opposite - wall_pad * 2)
                comb_w = min(preset.counter_w_mm, max_front_w)
                comb_d = min(max(preset.counter_d_mm, 2400.0), max(2100.0, D * 0.25))
                comb_x = (min_x + wall_pad + comb_w / 2.0) if not mirror_side else (max_x - wall_pad - comb_w / 2.0)
                comb_y = min_y + 350.0 + comb_d / 2.0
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
                    dining_y_start = max(dining_y_start, comb_y + comb_d / 2.0 + max(aisle_mm * 0.75, 850.0))
                cash_x = (max_x - wall_pad - cash_w / 2.0) if not mirror_side else (min_x + wall_pad + cash_w / 2.0)
                cash_y = min_y + 1450.0 + cash_d / 2.0
                if W >= 5600.0:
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
                # REAR: Unified Kitchen+Counter (project_21) at rear beside WC; Cashier right at front door!
                comb_w = min(preset.counter_w_mm, max(2400.0, W - wc_w - 400.0))
                comb_d = min(max(preset.counter_d_mm, 2500.0), max(2200.0, D * 0.25))
                comb_candidates = (
                    [
                        (min_x + wall_pad + comb_w / 2.0, max_y - wall_pad - comb_d / 2.0, "LEFT"),
                        (max_x - wall_pad - comb_w / 2.0, max_y - wall_pad - comb_d / 2.0, "RIGHT"),
                    ]
                    if not mirror_side
                    else [
                        (max_x - wall_pad - comb_w / 2.0, max_y - wall_pad - comb_d / 2.0, "RIGHT"),
                        (min_x + wall_pad + comb_w / 2.0, max_y - wall_pad - comb_d / 2.0, "LEFT"),
                    ]
                )
                for comb_x, comb_y, comb_side in comb_candidates:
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
                        if comb_side == "LEFT":
                            left_y_end = min(left_y_end, comb_y - comb_d / 2.0 - 400.0)
                        else:
                            right_y_end = min(right_y_end, comb_y - comb_d / 2.0 - 400.0)
                        break

                cash_w, cash_d = 1050.0, 720.0
                cash_x = (min_x + wall_pad + cash_w / 2.0) if not mirror_side else (max_x - wall_pad - cash_w / 2.0)
                cash_y = min_y + 380.0 + cash_d / 2.0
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

        # 2B. Dedicated Dishwash Zone (PA1 Rửa bệt / PA2 Siêu âm 1m8 + Tủ sấy 1m2 / PA3 POSEIDON) + Kệ úp bát (1200-1800x600)
        if resolved_dishwash == "POSEIDON_FAST":
            dw_candidates = [
                (min(2100.0, max(1850.0, W * 0.34)), 750.0),
                (min(1350.0, wc_w), 1300.0),
                (min(1350.0, wc_w), 800.0),
            ]
        elif resolved_dishwash == "ULTRASONIC_1M8_DRYER":
            dw_candidates = [
                (min(3070.0, max(2400.0, W * 0.44)), 1400.0),
                (min(2200.0, max(1800.0, W * 0.38)), 1400.0),
                (min(1350.0, wc_w), 1400.0),
            ]
        else:
            # FLOOR_WASH: Ô rửa bệt (1200-1500x600) + Kệ úp bát (1200-1800x600)
            dw_candidates = [
                (min(1900.0, max(1350.0, wc_w + 450.0)), 1250.0),
                (min(1350.0, wc_w), 1250.0),
                (min(1350.0, wc_w), 900.0),
            ]

        if D >= 9000.0:
            for cand_w, cand_d in dw_candidates:
                dw_x = (max_x - wall_pad - cand_w / 2.0) if wc_side == "RIGHT" else (min_x + wall_pad + cand_w / 2.0)
                dw_y = (wc_y - wc_d / 2.0 - 100.0 - cand_d / 2.0) if wc_placed else (max_y - wall_pad - cand_d / 2.0)
                if try_add(
                    PlacedBlock(
                        role="DISHWASH_ZONE",
                        block_name="DISHWASH_ZONE",
                        x=round(dw_x, 1),
                        y=round(dw_y, 1),
                        w_mm=round(cand_w, 1),
                        d_mm=round(cand_d, 1),
                        zone="KITCHEN",
                    )
                ):
                    if wc_side == "RIGHT":
                        right_y_end = min(right_y_end, dw_y - cand_d / 2.0 - 250.0)
                    else:
                        left_y_end = min(left_y_end, dw_y - cand_d / 2.0 - 250.0)
                    break

        # 2C. Brand Logo Wall (Vách Logo gỗ nan + bảng hộp đèn) on wall opposite side entrance aisle (Image 3)
        if resolved_facing == "FACING_SIDE_AISLE":
            front_kitchen_on_left = not mirror_side
            lw_w = 130.0
            lw_d = min(2000.0, max(1400.0, D * 0.16))
            lw_x = (max_x - wall_pad - lw_w / 2.0) if front_kitchen_on_left else (min_x + wall_pad + lw_w / 2.0)
            lw_y = min_y + 650.0 + lw_d / 2.0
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

    # --- 3B. Optional Bàn Thần Tài & Tủ Mát Bán Nước (placed clear of main aisle_corridor) ---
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
            candidates = [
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
                if block_footprint_polygon(cand_df).intersection(aisle_corridor).area <= 10.0 and try_add(cand_df):
                    break

    # --- 4. Pack Dining Zone per NEWEST 8 PROJECTS (project_16..23) ---
    # NEVER glue 6 tables into a continuous wall!
    # - SPACED_SINGLE: comfortable spacing between every table (gap ~480-550mm, pitch ~1700-1900mm)
    # - PAIRED_8_SEATS: clusters of 2 joined tables (8 seats) separated by 600mm walkthrough aisles!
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

        # For rot=90 (table length 1200 along Y, chairs 1487 along X):
        # - SPACED_SINGLE: gap_y = 500mm between tables (comfortable walkway between every table!)
        # - PAIRED_8_SEATS: 2 tables joined along Y (gap 10mm), then 620mm walkthrough gap before next pair!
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
                        cur_y += fp_d + 10.0  # Join 2nd table of the 8-seat pair
                    else:
                        cur_y += fp_d + 620.0  # Wide walkthrough gap after each pair
                    pair_idx += 1
                else:
                    # SPACED_SINGLE: clean uniform gap between every single table
                    gap_y = 520.0 if (aisle_mm >= 1100.0) else 420.0
                    cur_y += fp_d + gap_y
            cur_x += step_x

    # Pass 1: TABLE_4 rotated 90° (chairs facing main aisle)
    for b_idx, (bx1, bx2, by_end) in enumerate(bands):
        # On wide shops (W >= 7.2m) in AUTO/PAIRED, mix 1 wing PAIRED_8_SEATS + 1 wing SPACED_SINGLE (like project_18/21!)
        wing_style = seating_style
        if W >= 7200.0 and seating_style == "PAIRED_8_SEATS" and b_idx == 1:
            wing_style = "SPACED_SINGLE"
        pack_spaced_or_paired(
            bx1, bx2, dining_y_start, by_end,
            role="TABLE_4", bname=t4_name,
            raw_w=t4_raw_w, raw_d=t4_raw_d, rot_deg=90.0,
            style=wing_style, seats=4,
        )

    # Pass 2: Fallback unrotated TABLE_4 (0°) in narrower bands (width 1200..1480mm)
    for bx1, bx2, by_end in bands:
        pack_spaced_or_paired(
            bx1, bx2, dining_y_start, by_end,
            role="TABLE_4", bname=t4_name,
            raw_w=t4_raw_w, raw_d=t4_raw_d, rot_deg=0.0,
            style="SPACED_SINGLE", seats=4,
        )

    # Pass 3: TABLE_2 spaced cleanly along remaining narrow wall strips (like project_20)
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

    plan = LayoutPlan(
        plan_id=plan_id,
        label=label,
        kitchen_counter_mode=kitchen_mode,
        combined_zone_position=combined_pos if kitchen_mode == "COMBINED_KITCHEN_COUNTER" else None,
        counter_facing_used=resolved_facing,
        seating_style_used=seating_style,
        dishwash_type=resolved_dishwash,
        floor_mode=site.floor_mode,
        placed_blocks=placed,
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

    # Resolve seating styles for PA1, PA2, PA3
    if site.seating_style == "SPACED_SINGLE":
        s1, s2, s3 = "SPACED_SINGLE", "SPACED_SINGLE", "PAIRED_8_SEATS"
    elif site.seating_style == "PAIRED_8_SEATS":
        s1, s2, s3 = "PAIRED_8_SEATS", "PAIRED_8_SEATS", "SPACED_SINGLE"
    else:
        # AUTO: PA1 = Spaced Single (clean & airy like project_20/21), PA2 = Paired 8-seat clusters (project_17/18/21)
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
