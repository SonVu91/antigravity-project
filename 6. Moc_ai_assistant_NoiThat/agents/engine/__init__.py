"""Package `agents.engine` — Lõi dựng tủ dùng chung MỘC v6 (tách module theo hệ tủ)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.config_loader import resolve_cabinet_params
from agents.engine.cell_populator import CellPopulator
from agents.engine.core import (
    _NON_BOARD_MATERIAL_GROUPS,
    _NON_BOARD_ROLES,
    Cell,
    CompileContext,
    DividerPlanner,
    ShellBuilder,
    _apply_flush_outer_end_panels,
    _build_countertop_and_backsplash,
    _check_group_overlaps,
    _compile_tier,
    _group_into_runs,
    _make_beveled_door_45,
    _make_box,
    _ModulePlacement,
    _part_world_aabb,
    _transform_part_to_segment,
    _transform_point_to_segment,
    check_aabb_overlaps,
)
from agents.engine.kitchen import _apply_upper_l_corner_flush_join, compile_kitchen
from agents.engine.tv_unit import compile_tv_unit
from agents.engine.vanity import compile_vanity
from agents.engine.wardrobe import compile_wardrobe
from agents.schemas import (
    AuditItem,
    AuditReport,
    CabinetSpec,
    CompiledCabinet,
    MepPoint,
    Summary2D,
)


def compile_universal(
    spec: CabinetSpec,
    base_dir: Optional[Path] = None,
) -> CompiledCabinet:
    """Biên dịch `CabinetSpec` qua lõi Universal Shell + Cell Engine + Zero-Overlap AABB Gate."""
    params = resolve_cabinet_params(spec, base_dir=base_dir)
    board_t = float(params.get("board_thickness", 17.0))
    back_t = float(params.get("back_panel_thickness", 8.0))
    back_recess = float(params.get("back_panel_recess", 10.0))
    # Chuẩn xưởng Tủ Áo (sx T2 aTruong): tất cả khe cánh mặc định 2.5mm, khe móc tay 26mm
    if spec.cabinet_type == "wardrobe":
        door_gap = 2.5
        finger_gap = 26.0
    else:
        door_gap = float(params.get("door_gap", 2.0))
        finger_gap = float(params.get("drawer_finger_gap", 25.0))
    stone_t_cfg = float(params.get("stone_thickness", 20.0))
    stone_apron_cfg = float(params.get("stone_apron_height", 0.0))
    door_drop_below_apron_cfg = float(params.get("door_drop_below_apron", 0.0))
    if spec.cabinet_type == "kitchen" and stone_apron_cfg > stone_t_cfg and door_drop_below_apron_cfg > 0.0:
        base_door_top_drop = (stone_apron_cfg - stone_t_cfg) + door_drop_below_apron_cfg
    else:
        base_door_top_drop = finger_gap
    plinth_step = float(params.get("plinth_brace_max_step_mm", 500.0))

    shell_builder = ShellBuilder(
        board_t=board_t,
        back_t=back_t,
        back_recess=back_recess,
        plinth_brace_step=plinth_step,
        door_gap=door_gap,
    )
    populator = CellPopulator(
        board_t=board_t,
        back_t=back_t,
        door_gap=door_gap,
        finger_gap=finger_gap,
        base_door_top_drop=base_door_top_drop,
        door_stop=float(params.get("inner_drawer_hinge_spacer", 60.0)),
        anti_warp_h=float(params.get("anti_warp_door_height_threshold", 2000.0)),
        kitchen_handle_mode=str(spec.overrides.kitchen_handle_mode or "HANDLELESS"),
        include_3d_appliances=bool(spec.overrides.include_3d_appliances),
        wardrobe_door_style=str(getattr(spec.overrides, "wardrobe_door_style", "WOOD_HINGED") or "WOOD_HINGED"),
        wardrobe_led_mode=str(getattr(spec.overrides, "wardrobe_led_mode", "HORIZONTAL") or "HORIZONTAL"),
        wardrobe_lower_handle_mode=str(getattr(spec.overrides, "wardrobe_lower_handle_mode", "HANDLE") or "HANDLE"),
        wardrobe_upper_door_style=str(getattr(spec.overrides, "wardrobe_upper_door_style", "BEVELED_45") or "BEVELED_45"),
        wardrobe_upper_door_mode=str(getattr(spec.overrides, "wardrobe_upper_door_mode", "AUTO") or "AUTO"),
        wardrobe_door_type=str(getattr(spec.overrides, "door_type", "HINGED") or "HINGED"),
        wardrobe_end_shelf_levels=int(getattr(spec.overrides, "wardrobe_end_shelf_levels", 5) or 5),
    )

    parts: List[Any] = []
    mep_points: List[MepPoint] = []
    audit_items: List[AuditItem] = []
    elevation_cells: List[Dict[str, Any]] = []

    seg0 = spec.placement.segments[0]
    total_w = float(seg0.length)
    ceiling_h = float(spec.ceiling_height)

    base_mods = [m for m in spec.modules if m.tier in ("BASE", "FULL")]
    upper_mods = [m for m in spec.modules if m.tier == "UPPER"]

    ctx = CompileContext(
        spec=spec,
        params=params,
        base_dir=base_dir,
        board_t=board_t,
        back_t=back_t,
        back_recess=back_recess,
        door_gap=door_gap,
        finger_gap=finger_gap,
        stone_t_cfg=stone_t_cfg,
        stone_apron_cfg=stone_apron_cfg,
        door_drop_below_apron_cfg=door_drop_below_apron_cfg,
        base_door_top_drop=base_door_top_drop,
        shell_builder=shell_builder,
        populator=populator,
        parts=parts,
        mep_points=mep_points,
        audit_items=audit_items,
        elevation_cells=elevation_cells,
        seg0=seg0,
        total_w=total_w,
        ceiling_h=ceiling_h,
        base_mods=base_mods,
        upper_mods=upper_mods,
    )

    if spec.cabinet_type == "kitchen":
        compile_kitchen(ctx)
    elif spec.cabinet_type == "wardrobe":
        compile_wardrobe(ctx)
    elif spec.cabinet_type == "tv_unit":
        compile_tv_unit(ctx)
    elif spec.cabinet_type == "vanity":
        compile_vanity(ctx)
    else:
        raise ValueError(
            f"Hệ tủ không hỗ trợ: {spec.cabinet_type!r} (chỉ hỗ trợ 'kitchen', 'wardrobe', 'tv_unit', 'vanity')."
        )

    # Cổng chống va chạm 3D Zero-Overlap AABB Gate
    overlaps = check_aabb_overlaps(parts, eps=0.1)
    for ov in overlaps:
        audit_items.append(
            AuditItem(
                code="AABB_OVERLAP:ENGINE",
                level="BLOCK",
                module_id=None,
                message=ov,
            )
        )

    # Tổng hợp trạng thái AuditReport
    if any(it.level == "BLOCK" for it in audit_items):
        status = "BLOCK"
    elif any(it.level == "CONFIRM_REQUIRED" for it in audit_items):
        status = "CONFIRM_REQUIRED"
    elif any(it.level == "WARN" for it in audit_items):
        status = "WARN"
    else:
        status = "OK"

    return CompiledCabinet(
        moc_cabinet_id=spec.moc_cabinet_id,
        schema_version=spec.schema_version,
        ceiling_height=ceiling_h,
        world_transform=spec.placement.world_transform,
        parts=parts,
        mep_points=mep_points,
        audit_report=AuditReport(status=status, items=audit_items),
        summary_2d=Summary2D(
            plan_2d={"total_width": total_w, "cabinet_type": spec.cabinet_type},
            elevations=elevation_cells,
        ),
    )


__all__ = [
    "_NON_BOARD_MATERIAL_GROUPS",
    "_NON_BOARD_ROLES",
    "Cell",
    "CompileContext",
    "DividerPlanner",
    "ShellBuilder",
    "CellPopulator",
    "_ModulePlacement",
    "_make_box",
    "_make_beveled_door_45",
    "_part_world_aabb",
    "_transform_part_to_segment",
    "_transform_point_to_segment",
    "_check_group_overlaps",
    "check_aabb_overlaps",
    "_group_into_runs",
    "_build_countertop_and_backsplash",
    "_compile_tier",
    "_apply_flush_outer_end_panels",
    "_apply_upper_l_corner_flush_join",
    "compile_kitchen",
    "compile_wardrobe",
    "compile_tv_unit",
    "compile_vanity",
    "compile_universal",
]
