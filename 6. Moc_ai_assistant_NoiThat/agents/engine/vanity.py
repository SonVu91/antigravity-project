"""Biên dịch hệ Tủ Lavabo chống nước (MỘC v6)."""

from __future__ import annotations

from agents.catalog_loader import get_item_by_code
from agents.engine.core import (
    CompileContext,
    _build_countertop_and_backsplash,
    _compile_tier,
    _make_box,
)
from agents.schemas import MepPoint


def compile_vanity(ctx: CompileContext) -> None:
    """Biên dịch toàn bộ hệ Tủ Lavabo vào ctx."""
    spec = ctx.spec
    params = ctx.params
    base_dir = ctx.base_dir
    board_t = ctx.board_t
    back_t = ctx.back_t
    back_recess = ctx.back_recess
    door_gap = ctx.door_gap
    finger_gap = ctx.finger_gap
    base_door_top_drop = ctx.base_door_top_drop
    shell_builder = ctx.shell_builder
    populator = ctx.populator
    parts = ctx.parts
    mep_points = ctx.mep_points
    audit_items = ctx.audit_items
    elevation_cells = ctx.elevation_cells
    seg0 = ctx.seg0
    total_w = ctx.total_w
    ceiling_h = ctx.ceiling_h
    base_mods = ctx.base_mods
    upper_mods = ctx.upper_mods

    base_z = float(spec.placement.base_z if spec.placement.base_z > 0 else 280.0)
    vanity_d = float(seg0.base_depth or 500.0)
    stone_t = float(params.get("stone_thickness", 20.0))
    stone_overhang = float(params.get("stone_front_overhang", 15.0))
    counter_h = float(spec.overrides.counter_height or (base_z + 520.0 + stone_t))
    vanity_z0 = base_z
    vanity_z1 = counter_h - stone_t

    # Bắt buộc 100% thùng tủ Lavabo bằng nhựa chống ẩm WPB_THUNG (Nhua WPB 17mm)
    base_parts, base_cells = _compile_tier(
        tier_name="BASE",
        group_name="VANITY_BASE",
        modules=base_mods,
        depth=vanity_d,
        z0=vanity_z0,
        z1=vanity_z1,
        cabinet_type="vanity",
        use_top_rails=True,
        plinth_h=0.0,
        plinth_recess=0.0,
        top_filler_h=0.0,
        counter_height=counter_h,
        shell_builder=shell_builder,
        populator=populator,
        audit_items=audit_items,
        base_dir=base_dir,
        force_material_group="WPB_THUNG",
    )
    parts.extend(base_parts)

    # Thanh đèn LED hắt gầm tủ Lavabo treo (layer ABF_LED7, is_board=False)
    if spec.overrides.include_3d_appliances and total_w > 200.0:
        parts.append(
            _make_box(
                part_id="VANITY_LED_UNDER",
                module_id=None,
                group="VANITY_BASE",
                role="LED_STRIP_UNDER",
                material_group="LED_GAM_TU",
                x=30.0,
                y=max(30.0, vanity_d * 0.45),
                z=vanity_z0 - 7.0,
                w=total_w - 60.0,
                d=14.0,
                h=7.0,
            )
        )

    stone_parts, stone_mep = _build_countertop_and_backsplash(
        total_w=total_w,
        base_depth=vanity_d,
        counter_h=counter_h,
        stone_t=stone_t,
        stone_overhang=stone_overhang,
        backsplash_h=0.0,
        base_cells=base_cells,
        id_prefix="VANITY",
        include_backsplash=False,
    )
    parts.extend(stone_parts)
    mep_points.extend(stone_mep)

    # Tìm tâm khoang chậu rửa để khóa trùng tim gương LED
    basin_cell = next((c for c in base_cells if c.role == "VANITY_BASIN"), None)
    basin_cx = basin_cell.center_x if basin_cell is not None else total_w * 0.5

    for umod in upper_mods:
        role_u = str(umod.role or "").strip().upper()
        if role_u == "LED_MIRROR":
            cat_item = get_item_by_code(umod.hardware_code, base_dir=base_dir) if umod.hardware_code else None
            rules = cat_item.carcass_rules if cat_item is not None else {}
            mw = float(rules.get("outer_w", umod.width or 800.0))
            mh = float(rules.get("outer_h", 700.0))
            mz0 = counter_h + 230.0
            parts.append(
                _make_box(
                    part_id=f"{umod.id}_MIRROR",
                    module_id=umod.id,
                    group="VANITY_UPPER",
                    role="LED_MIRROR",
                    material_group="CANH_KINH",
                    x=basin_cx - 0.5 * mw,
                    y=0.0,
                    z=mz0,
                    w=mw,
                    d=35.0,
                    h=mh,
                )
            )
            mep_points.append(
                MepPoint(
                    type="DIEN",
                    code="NGUON_GUONG_LED",
                    x=round(basin_cx, 2),
                    y=0.0,
                    elevation_z=round(mz0 + 0.5 * mh, 2),
                    ref_z="FLOOR",
                    label=f"Nguồn điện gương LED ({umod.id})",
                )
            )
            elevation_cells.append(
                {
                    "module_id": umod.id,
                    "tier": "UPPER",
                    "role": "LED_MIRROR",
                    "x0": round(basin_cx - 0.5 * mw, 2),
                    "x1": round(basin_cx + 0.5 * mw, 2),
                    "center_x": round(basin_cx, 2),
                    "inner_w": round(mw, 2),
                    "hardware_code": umod.hardware_code,
                }
            )

    for c in base_cells:
        elevation_cells.append(
            {
                "module_id": c.module_id,
                "tier": c.tier,
                "role": c.role,
                "x0": round(c.module_x0, 2),
                "x1": round(c.module_x1, 2),
                "center_x": round(c.center_x, 2),
                "inner_w": round(c.inner_w, 2),
                "hardware_code": c.module.hardware_code if c.module else None,
            }
        )
