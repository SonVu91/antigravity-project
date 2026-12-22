"""Bộ biên dịch duy nhất (v5.5.1): CabinetSpec -> CompiledCabinet (PartList IR).

GĐ 1 triển khai hệ Tủ áo (`wardrobe`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.config_loader import resolve_cabinet_params
from agents.design_auditor import audit_wardrobe
from agents.schemas import (
    CabinetSpec,
    CompiledCabinet,
    MepPoint,
    OpeningSymbol,
    PartIR,
    Point3D,
    Size3D,
    Summary2D,
)


def _extract_prefix(moc_cabinet_id: str) -> str:
    if "_" in moc_cabinet_id:
        prefix = moc_cabinet_id.split("_", 1)[0].strip()
        if prefix:
            return prefix
    return moc_cabinet_id.strip() or "TA01"


def _build_opening_symbol(door_type: str, door_count: Optional[int], drawer_count: int) -> OpeningSymbol:
    count = door_count or 0
    if door_type == "SLIDING":
        return OpeningSymbol(
            swing_dir="SLIDING",
            hinge_side="NONE",
            door_count=count if count > 0 else 2,
            drawer_count=drawer_count,
        )
    if count == 1:
        return OpeningSymbol(
            swing_dir="LEFT",
            hinge_side="LEFT",
            door_count=1,
            drawer_count=drawer_count,
        )
    if count >= 2:
        return OpeningSymbol(
            swing_dir="DOUBLE",
            hinge_side="BOTH",
            door_count=count,
            drawer_count=drawer_count,
        )
    return OpeningSymbol(
        swing_dir=None,
        hinge_side="NONE",
        door_count=0,
        drawer_count=drawer_count,
    )


def compile_cabinet(spec: CabinetSpec, base_dir: Optional[Path] = None) -> CompiledCabinet:
    """Biên dịch `CabinetSpec` thành `CompiledCabinet` (PartList IR v5.5.1)."""
    if spec.cabinet_type != "wardrobe":
        raise NotImplementedError(f"GĐ 1 chỉ hỗ trợ cabinet_type='wardrobe', nhận: {spec.cabinet_type}")

    resolved = resolve_cabinet_params(spec, base_dir=base_dir)
    prefix = _extract_prefix(spec.moc_cabinet_id)

    group_thung = f"{prefix}_THUNG"
    group_canh_go = f"{prefix}_CANH_GO"
    group_ngan_keo = f"{prefix}_NGAN_KEO_TRONG"

    seg = spec.placement.segments[0]
    base_z = float(spec.placement.base_z)
    total_height = float(resolved["total_height"])
    plinth_height = float(resolved["plinth_height"])
    top_filler = float(resolved["top_filler"])
    upper_h = float(resolved.get("upper_cabinet_height", 0.0))
    lower_h = total_height - plinth_height - top_filler - upper_h
    if lower_h <= 0.0:
        raise ValueError(
            f"Chiều cao khoang dưới không dương ({lower_h:.1f}mm): "
            f"total={total_height}, plinth={plinth_height}, top_filler={top_filler}, upper={upper_h}."
        )

    board_thickness = float(resolved.get("board_thickness", 17.0))
    d_outer = float(seg.base_depth)
    door_type = str(resolved.get("door_type", "HINGED"))
    exposed_panel_mode = str(resolved.get("exposed_panel_mode", "REPLACE_SIDE"))
    left_exposed = bool(resolved.get("left_exposed", False))
    left_wall_filler = float(resolved.get("left_wall_filler", 0.0))
    right_wall_filler = float(resolved.get("right_wall_filler", 0.0))
    anti_warp_threshold = float(resolved.get("anti_warp_door_height_threshold", 2000.0))

    z_lower = base_z + plinth_height
    z_upper = z_lower + lower_h
    z_top = z_upper + upper_h

    parts: List[PartIR] = []
    cursor_x = 0.0

    # Vách ốp phủ ngoài trái (nếu ADD_CLAD_PANEL)
    if left_exposed and exposed_panel_mode == "ADD_CLAD_PANEL":
        parts.append(
            PartIR(
                id="P_LEFT_CLAD",
                module_id=None,
                group=group_canh_go,
                role="CLAD_PANEL_LEFT",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=0.0, y=0.0, z=z_lower),
                size=Size3D(w=board_thickness, d=d_outer, h=lower_h + upper_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += board_thickness

    # Nẹp tường trái
    if left_wall_filler > 0.0:
        parts.append(
            PartIR(
                id="P_LEFT_FILLER",
                module_id=None,
                group=group_thung,
                role="WALL_FILLER_LEFT",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=z_lower),
                size=Size3D(w=left_wall_filler, d=d_outer, h=lower_h + upper_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += left_wall_filler

    # Các khoang tủ dọc theo +X
    for mod in spec.modules:
        mod_door_type = str(mod.module_overrides.get("door_type") or door_type)
        inner_drawers = int(mod.inner_drawers or 0)

        parts.append(
            PartIR(
                id=f"P_{mod.id}_LOWER",
                module_id=mod.id,
                group=group_thung,
                role=mod.role,
                material_group="MDF_THUNG",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=z_lower),
                size=Size3D(w=float(mod.width), d=d_outer, h=lower_h),
                pivot_mode="MIN_CORNER",
                opening_symbol=_build_opening_symbol(mod_door_type, mod.door_count, inner_drawers),
            )
        )

        if upper_h > 0.0:
            parts.append(
                PartIR(
                    id=f"P_{mod.id}_UPPER",
                    module_id=mod.id,
                    group=group_thung,
                    role="UPPER_CABINET",
                    material_group="MDF_THUNG",
                    geom_type="BOX",
                    origin=Point3D(x=cursor_x, y=0.0, z=z_upper),
                    size=Size3D(w=float(mod.width), d=d_outer, h=upper_h),
                    pivot_mode="MIN_CORNER",
                    opening_symbol=_build_opening_symbol(mod_door_type, mod.door_count, 0),
                )
            )

        if inner_drawers > 0:
            parts.append(
                PartIR(
                    id=f"P_{mod.id}_DRAWERS",
                    module_id=mod.id,
                    group=group_ngan_keo,
                    role="INNER_DRAWERS",
                    material_group="MDF_THUNG",
                    geom_type="BOX",
                    origin=Point3D(
                        x=cursor_x + board_thickness,
                        y=20.0,
                        z=z_lower + board_thickness,
                    ),
                    size=Size3D(
                        w=max(10.0, float(mod.width) - 2.0 * board_thickness),
                        d=max(10.0, d_outer - 80.0),
                        h=max(10.0, min(lower_h - 100.0, inner_drawers * 180.0)),
                    ),
                    pivot_mode="MIN_CORNER",
                )
            )

        cursor_x += float(mod.width)

    # Khoang bù tự động
    remaining = seg.length - (cursor_x + right_wall_filler)
    if remaining > 1.0:
        parts.append(
            PartIR(
                id="P_AUTO_FILLER",
                module_id="AUTO_FILLER",
                group=group_thung,
                role="AUTO_FILLER",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=z_lower),
                size=Size3D(w=remaining, d=d_outer, h=lower_h + upper_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += remaining

    # Nẹp tường phải
    if right_wall_filler > 0.0:
        parts.append(
            PartIR(
                id="P_RIGHT_FILLER",
                module_id=None,
                group=group_thung,
                role="WALL_FILLER_RIGHT",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=cursor_x, y=0.0, z=z_lower),
                size=Size3D(w=right_wall_filler, d=d_outer, h=lower_h + upper_h),
                pivot_mode="MIN_CORNER",
            )
        )
        cursor_x += right_wall_filler

    # Chân tủ
    if plinth_height > 0.0:
        parts.append(
            PartIR(
                id="P_PLINTH",
                module_id=None,
                group=group_thung,
                role="PLINTH",
                material_group="MDF_THUNG",
                geom_type="BOX",
                origin=Point3D(x=0.0, y=0.0, z=base_z),
                size=Size3D(w=max(cursor_x, float(seg.length)), d=max(10.0, d_outer - 50.0), h=plinth_height),
                pivot_mode="MIN_CORNER",
            )
        )

    # Phào trần
    if top_filler > 0.0:
        parts.append(
            PartIR(
                id="P_TOP_FILLER",
                module_id=None,
                group=group_thung,
                role="TOP_FILLER",
                material_group="MDF_CANH",
                geom_type="BOX",
                origin=Point3D(x=0.0, y=0.0, z=z_top),
                size=Size3D(w=max(cursor_x, float(seg.length)), d=d_outer, h=top_filler),
                pivot_mode="MIN_CORNER",
            )
        )

    # Điểm MEP nguồn LED tủ áo
    mep_points = [
        MepPoint(
            type="DIEN",
            code=f"E_LED_{prefix}",
            x=float(seg.length) / 2.0,
            y=50.0,
            elevation_z=base_z + min(2400.0, total_height - 150.0),
            ref_z="FLOOR",
            label=f"Nguon LED tu ao {prefix}",
        )
    ]

    # Kiểm toán 3 cấp
    audit_report, pending_confirmations = audit_wardrobe(spec, resolved, parts)

    # Tính d_inner phục vụ summary_2d
    deduction_key = "sliding_depth_deduction" if door_type == "SLIDING" else "hinged_depth_deduction"
    default_deduction = 85.0 if door_type == "SLIDING" else 38.0
    d_inner = d_outer - float(resolved.get(deduction_key, default_deduction))

    # Tóm tắt 2D
    elevations: List[Dict[str, Any]] = []
    for s in spec.placement.segments:
        seg_mods = [m for m in spec.modules if m.segment_id == s.id]
        mod_summaries = [
            {
                "id": m.id,
                "w_outer": float(m.width),
                "w_inner": round(float(m.width) - 2.0 * board_thickness, 2),
                "door_material": m.door_material,
                "anti_warp_required": lower_h > anti_warp_threshold,
            }
            for m in seg_mods
        ]
        elevations.append(
            {
                "segment_id": s.id,
                "length": float(s.length),
                "w_outer_total": round(cursor_x, 2),
                "modules": mod_summaries,
            }
        )

    summary_2d = Summary2D(
        plan_2d={
            "shape": spec.placement.shape,
            "segments": [s.id for s in spec.placement.segments],
            "door_type": door_type,
            "d_outer": d_outer,
            "d_inner": d_inner,
        },
        elevations=elevations,
    )

    return CompiledCabinet(
        moc_cabinet_id=spec.moc_cabinet_id,
        schema_version=spec.schema_version,
        ceiling_height=spec.ceiling_height,
        drawing_status=spec.drawing_status,
        pending_confirmations=pending_confirmations,
        world_transform=spec.placement.world_transform,
        parts=parts,
        mep_points=mep_points,
        audit_report=audit_report,
        summary_2d=summary_2d,
    )
