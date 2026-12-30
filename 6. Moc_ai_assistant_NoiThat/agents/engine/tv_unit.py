"""Biên dịch hệ Kệ TV & Vách TV (MỘC v6)."""

from __future__ import annotations

from agents.catalog_loader import get_item_by_code
from agents.engine.core import (
    CompileContext,
    _compile_tier,
    _make_box,
    _transform_part_to_segment,
)
from agents.schemas import MepPoint


def compile_tv_unit(ctx: CompileContext) -> None:
    """Biên dịch toàn bộ hệ Kệ TV / Vách TV vào ctx."""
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

    base_z = float(spec.placement.base_z if spec.placement.base_z > 0 else 220.0)
    tv_unit_h = float(spec.overrides.counter_height or 320.0)
    tv_unit_d = float(seg0.base_depth or 380.0)
    extra_ov = spec.overrides.model_extra or {}
    include_wall_panel = bool(extra_ov.get("include_wall_panel", True))

    y_offset = 0.0
    if include_wall_panel:
        # Tấm vách ốp MDF 17mm phía sau TV (y in [0, 17]), toàn bộ kệ & TV dịch ra +17mm -> 0 va chạm
        parts.append(
            _make_box(
                part_id="TV_WALL_PANEL",
                module_id=None,
                group="TV_WALL",
                role="WALL_PANEL",
                material_group="MDF_CANH",
                x=0.0,
                y=0.0,
                z=0.0,
                w=total_w,
                d=board_t,
                h=ceiling_h,
            )
        )
        y_offset = board_t

    base_parts, base_cells = _compile_tier(
        tier_name="BASE",
        group_name="TV_CONSOLE",
        modules=base_mods,
        depth=tv_unit_d,
        z0=base_z,
        z1=base_z + tv_unit_h,
        cabinet_type="tv_unit",
        use_top_rails=False,
        plinth_h=0.0,
        plinth_recess=0.0,
        top_filler_h=0.0,
        counter_height=None,
        shell_builder=shell_builder,
        populator=populator,
        audit_items=audit_items,
        base_dir=base_dir,
    )
    if y_offset > 0.0:
        for pt in base_parts:
            _transform_part_to_segment(pt, (0.0, 0.0), 0.0, y_offset=y_offset)
    parts.extend(base_parts)

    # Thanh đèn LED hắt gầm kệ TV treo (layer ABF_LED7, is_board=False)
    if spec.overrides.include_3d_appliances and total_w > 200.0:
        parts.append(
            _make_box(
                part_id="TV_LED_UNDER_CONSOLE",
                module_id=None,
                group="TV_CONSOLE",
                role="LED_STRIP_UNDER",
                material_group="LED_GAM_TU",
                x=40.0,
                y=y_offset + max(30.0, tv_unit_d * 0.45),
                z=base_z - 7.0,
                w=total_w - 80.0,
                d=14.0,
                h=7.0,
            )
        )

    # Khối TV & Soundbar gắn tag 9. Phu kien & is_board=False
    for umod in upper_mods:
        role_u = str(umod.role or "").strip().upper()
        cat_item = get_item_by_code(umod.hardware_code, base_dir=base_dir) if umod.hardware_code else None
        rules = cat_item.carcass_rules if cat_item is not None else {}
        cx = float(umod.module_overrides.get("center_x", total_w * 0.5))

        if role_u == "TV":
            ow = float(rules.get("outer_w", umod.width or 1450.0))
            oh = float(rules.get("outer_h", 835.0))
            od = float(rules.get("outer_d", 65.0))
            cz = float(umod.module_overrides.get("center_z", 1100.0))
            tv_z0 = max(base_z + tv_unit_h + 120.0, cz - 0.5 * oh)
            parts.append(
                _make_box(
                    part_id=f"{umod.id}_TV_FRAME",
                    module_id=umod.id,
                    group="TV_WALL",
                    role="TV",
                    material_group="NHOM_KHUNG",
                    x=cx - 0.5 * ow,
                    y=y_offset + 20.0,
                    z=tv_z0,
                    w=ow,
                    d=od,
                    h=oh,
                )
            )
            elevation_cells.append(
                {
                    "module_id": umod.id,
                    "tier": "UPPER",
                    "role": "TV",
                    "x0": round(cx - 0.5 * ow, 2),
                    "x1": round(cx + 0.5 * ow, 2),
                    "center_x": round(cx, 2),
                    "inner_w": round(ow, 2),
                    "hardware_code": umod.hardware_code,
                }
            )
        elif role_u == "SOUNDBAR":
            ow = float(rules.get("outer_w", umod.width or 1000.0))
            od = float(rules.get("outer_d", 100.0))
            oh = float(rules.get("outer_h", 70.0))
            parts.append(
                _make_box(
                    part_id=f"{umod.id}_SOUNDBAR",
                    module_id=umod.id,
                    group="TV_WALL",
                    role="SOUNDBAR",
                    material_group="INOX_PHU_KIEN",
                    x=cx - 0.5 * ow,
                    y=y_offset + max(40.0, tv_unit_d * 0.4),
                    z=base_z + tv_unit_h + 2.0,
                    w=ow,
                    d=od,
                    h=oh,
                )
            )
            elevation_cells.append(
                {
                    "module_id": umod.id,
                    "tier": "UPPER",
                    "role": "SOUNDBAR",
                    "x0": round(cx - 0.5 * ow, 2),
                    "x1": round(cx + 0.5 * ow, 2),
                    "center_x": round(cx, 2),
                    "inner_w": round(ow, 2),
                    "hardware_code": umod.hardware_code,
                }
            )

    mep_points.append(
        MepPoint(
            type="DIEN",
            code="O_CAM_TV_HDMI",
            x=round(total_w * 0.5, 2),
            y=0.0,
            elevation_z=1050.0,
            ref_z="FLOOR",
            label="Ổ cắm nguồn TV & ống luồn dây HDMI",
        )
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

