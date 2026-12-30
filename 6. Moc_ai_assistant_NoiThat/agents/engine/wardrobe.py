"""Biên dịch hệ Tủ Áo & Phòng ngủ (MỘC v6)."""

from __future__ import annotations

from agents.engine.core import (
    CompileContext,
    _apply_flush_outer_end_panels,
    _compile_tier,
)
from agents.schemas import MepPoint


def compile_wardrobe(ctx: CompileContext) -> None:
    """Biên dịch toàn bộ hệ Tủ Áo vào ctx."""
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

    plinth_h = float(params.get("plinth_height", 80.0))
    top_filler_h = float(params.get("top_filler", 60.0))
    max_run_len = float(params.get("max_run_length_mm", 2400.0))
    upper_h = float(params.get("upper_cabinet_height", 500.0)) if upper_mods else 0.0
    total_h = float(spec.overrides.total_height or ceiling_h)
    lower_z0 = plinth_h
    lower_z1 = total_h - top_filler_h - upper_h

    base_parts, base_cells = _compile_tier(
        tier_name="BASE",
        group_name="WARDROBE_LOWER",
        modules=base_mods,
        depth=float(seg0.base_depth),
        z0=lower_z0,
        z1=lower_z1,
        cabinet_type="wardrobe",
        use_top_rails=False,
        plinth_h=plinth_h,
        plinth_recess=0.0,
        top_filler_h=0.0 if upper_mods else top_filler_h,
        counter_height=None,
        shell_builder=shell_builder,
        populator=populator,
        audit_items=audit_items,
        base_dir=base_dir,
        max_run_length_mm=max_run_len,
    )
    parts.extend(base_parts)

    upper_cells = []
    if upper_mods:
        upper_z0 = lower_z1
        upper_z1 = total_h - top_filler_h
        upper_parts, upper_cells = _compile_tier(
            tier_name="UPPER",
            group_name="WARDROBE_UPPER",
            modules=upper_mods,
            depth=float(seg0.upper_depth),
            z0=upper_z0,
            z1=upper_z1,
            cabinet_type="wardrobe",
            use_top_rails=False,
            plinth_h=0.0,
            plinth_recess=0.0,
            top_filler_h=top_filler_h,
            counter_height=None,
            shell_builder=shell_builder,
            populator=populator,
            audit_items=audit_items,
            base_dir=base_dir,
            omit_bottom_with_60mm_rails=True,
            max_run_length_mm=max_run_len,
        )
        parts.extend(upper_parts)

    # Hồi phủ ngoài cùng nguyên tấm kéo kịch sàn Z=0 lên trần cho Tủ Áo
    # Nếu đầu trái/phải là kệ bo cong hở (END_CURVED_SHELF) thì giữ hở đầu đó, không đóng hồi kín che kệ
    flush_sides = []
    left_role = str(base_mods[0].role).strip().upper() if base_mods else ""
    right_role = str(base_mods[-1].role).strip().upper() if base_mods else ""
    if left_role != "END_CURVED_SHELF":
        flush_sides.append("LEFT")
    if right_role != "END_CURVED_SHELF":
        flush_sides.append("RIGHT")
    if flush_sides:
        _apply_flush_outer_end_panels(
            parts,
            groups=["WARDROBE_LOWER", "WARDROBE_UPPER"],
            end_sides=flush_sides,
            board_t=board_t,
            door_gap=door_gap,
            z_bottom_override=0.0,
            z_top_override=total_h,
        )

    # Điểm chờ nguồn Driver LED 12V trên nóc tủ áo (tích hợp ô 4 Tờ chốt A3)
    led_mode = str(getattr(spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL").strip().upper()
    if led_mode != "NONE":
        mep_points.append(
            MepPoint(
                type="DIEN",
                code="NGUON_LED_TU_AO_12V",
                x=round(total_w * 0.5, 2),
                y=0.0,
                elevation_z=round(total_h - max(top_filler_h * 0.5, 30.0), 2),
                ref_z="FLOOR",
                label="Dây chờ nguồn Driver LED 12V (2x1.5mm², giấu trên nóc tủ áo)",
            )
        )

    for c in base_cells + upper_cells:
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

