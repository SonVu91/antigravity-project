"""Bộ kiểm toán thiết kế 3 cấp (v5.5.1) cho hệ Tủ áo (`wardrobe`).

Thứ tự ưu tiên mức độ: `BLOCK > CONFIRM_REQUIRED > WARN > OK`.
Mã cảnh báo chuẩn hóa: `"<RULE_CODE>:<MODULE_ID>"`.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from shapely.geometry import box as shapely_box

from agents.schemas import AuditItem, AuditReport, CabinetSpec, PartIR

LEVEL_PRIORITY: Dict[str, int] = {
    "OK": 0,
    "WARN": 1,
    "CONFIRM_REQUIRED": 2,
    "BLOCK": 3,
}

_NON_CARCASS_ROLES = {
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "AUTO_FILLER",
    "CLAD_PANEL_LEFT",
    "CLAD_PANEL_RIGHT",
    "PLINTH",
    "TOP_FILLER",
    "INNER_DRAWERS",
    "DOOR",
    "SLIDING_DOOR",
}


def _is_carcass_part(part: PartIR) -> bool:
    if part.role in _NON_CARCASS_ROLES:
        return False
    group_upper = part.group.upper()
    if "CANH" in group_upper or "NGAN_KEO" in group_upper or "LED" in group_upper:
        return False
    return True


def audit_wardrobe(
    spec: CabinetSpec,
    resolved: Dict[str, Any],
    parts: List[PartIR],
) -> Tuple[AuditReport, List[str]]:
    """Kiểm toán thiết kế tủ áo và trả về `(AuditReport, pending_confirmations)`."""
    items: List[AuditItem] = []

    left_wall_filler = float(resolved.get("left_wall_filler", spec.overrides.left_wall_filler))
    right_wall_filler = float(resolved.get("right_wall_filler", spec.overrides.right_wall_filler))
    auto_filler_width = sum(p.size.w for p in parts if p.role == "AUTO_FILLER")
    door_type = str(resolved.get("door_type") or spec.overrides.door_type or "HINGED")
    total_height = float(resolved.get("total_height", spec.ceiling_height))

    # 1. Kiểm tra tổng chiều dài từng cạnh (BLOCK)
    for segment in spec.placement.segments:
        seg_modules = [m for m in spec.modules if m.segment_id == segment.id]
        expected_sum = sum(m.width for m in seg_modules) + left_wall_filler + right_wall_filler + auto_filler_width
        if abs(expected_sum - segment.length) > 1.0 or expected_sum > segment.length + 1.0:
            items.append(
                AuditItem(
                    code=f"LENGTH_MISMATCH:{segment.id}",
                    level="BLOCK",
                    message=(
                        f"Tổng chiều rộng khoang + nẹp ({expected_sum:.1f}mm) không khớp "
                        f"chiều dài cạnh {segment.id} ({segment.length:.1f}mm)."
                    ),
                    module_id=segment.id,
                )
            )

    # 2. Kiểm tra cấn trần (BLOCK)
    if spec.placement.base_z + total_height > spec.ceiling_height + 0.5:
        items.append(
            AuditItem(
                code="CEILING_OVERFLOW:CABINET",
                level="BLOCK",
                message=(
                    f"Chiều cao tủ ({spec.placement.base_z + total_height:.1f}mm) "
                    f"vượt quá trần ({spec.ceiling_height:.1f}mm)."
                ),
                module_id="CABINET",
            )
        )

    # 3. Kiểm tra chiều sâu tủ áo theo loại cánh
    hinged_deduction = float(resolved.get("hinged_depth_deduction", 38.0))
    sliding_deduction = float(resolved.get("sliding_depth_deduction", 85.0))
    for segment in spec.placement.segments:
        d_outer = segment.base_depth
        if door_type == "HINGED":
            d_inner = d_outer - hinged_deduction
            if d_inner < 480.0:
                items.append(
                    AuditItem(
                        code=f"WARDROBE_D_INNER_LOW:{segment.id}",
                        level="CONFIRM_REQUIRED",
                        message=(
                            f"Chiều sâu lọt lòng cánh mở quá nông ({d_inner:.1f}mm < 480.0mm) "
                            f"tại cạnh {segment.id}."
                        ),
                        module_id=segment.id,
                    )
                )
            elif d_inner < 520.0:
                items.append(
                    AuditItem(
                        code=f"WARDROBE_D_INNER_TIGHT:{segment.id}",
                        level="WARN",
                        message=(
                            f"Chiều sâu lọt lòng cánh mở hơi chật ({d_inner:.1f}mm, nằm trong 480–519mm) "
                            f"tại cạnh {segment.id}."
                        ),
                        module_id=segment.id,
                    )
                )
        elif door_type == "SLIDING":
            d_inner = d_outer - sliding_deduction
            if d_outer < 640.0 or d_inner < 480.0:
                items.append(
                    AuditItem(
                        code=f"SLIDING_DEPTH_LOW:{segment.id}",
                        level="CONFIRM_REQUIRED",
                        message=(
                            f"Chiều sâu tủ cánh lùa không đạt chuẩn (D_outer={d_outer:.1f}mm, "
                            f"D_inner={d_inner:.1f}mm) tại cạnh {segment.id}."
                        ),
                        module_id=segment.id,
                    )
                )

    # 4. Kiểm tra chiều rộng cánh mở (HINGED)
    for module in spec.modules:
        mod_door_type = str(module.module_overrides.get("door_type") or door_type)
        if mod_door_type == "HINGED" and module.door_count is not None and module.door_count >= 1:
            door_width = module.width / module.door_count
            if door_width > 650.0:
                items.append(
                    AuditItem(
                        code=f"DOOR_WIDTH_OVER_650:{module.id}",
                        level="BLOCK",
                        message=(
                            f"Bản rộng cánh mở khoang {module.id} ({door_width:.1f}mm) vượt quá 650mm."
                        ),
                        module_id=module.id,
                    )
                )
            elif door_width > 600.0:
                items.append(
                    AuditItem(
                        code=f"DOOR_WIDTH_OVER_600:{module.id}",
                        level="CONFIRM_REQUIRED",
                        message=(
                            f"Bản rộng cánh mở khoang {module.id} ({door_width:.1f}mm) lớn hơn 600mm, "
                            "cần xác nhận."
                        ),
                        module_id=module.id,
                    )
                )

    # 5. Kiểm tra va chạm thông minh giữa các khoang thùng (shapely)
    carcass_parts = [p for p in parts if _is_carcass_part(p)]
    reported_overlaps = set()
    for i in range(len(carcass_parts)):
        part_a = carcass_parts[i]
        box_a = shapely_box(
            part_a.origin.x,
            part_a.origin.y,
            part_a.origin.x + part_a.size.w,
            part_a.origin.y + part_a.size.d,
        )
        z_a0, z_a1 = part_a.origin.z, part_a.origin.z + part_a.size.h
        for j in range(i + 1, len(carcass_parts)):
            part_b = carcass_parts[j]
            z_b0, z_b1 = part_b.origin.z, part_b.origin.z + part_b.size.h
            z_overlap = min(z_a1, z_b1) - max(z_a0, z_b0)
            if z_overlap <= 0.5:
                continue
            box_b = shapely_box(
                part_b.origin.x,
                part_b.origin.y,
                part_b.origin.x + part_b.size.w,
                part_b.origin.y + part_b.size.d,
            )
            if box_a.intersection(box_b).area > 1.0:
                target_id = part_b.module_id or part_b.id
                code = f"MODULE_OVERLAP:{target_id}"
                if code not in reported_overlaps:
                    reported_overlaps.add(code)
                    items.append(
                        AuditItem(
                            code=code,
                            level="BLOCK",
                            message=f"Phát hiện va chạm hình học giữa {part_a.id} và {part_b.id}.",
                            module_id=target_id,
                        )
                    )

    # 6. Tổng hợp mức độ cao nhất & pending_confirmations
    status = "OK"
    for item in items:
        if LEVEL_PRIORITY[item.level] > LEVEL_PRIORITY[status]:
            status = item.level

    confirmed_set = set(spec.confirmed_warnings)
    pending_confirmations = [
        item.code
        for item in items
        if item.level == "CONFIRM_REQUIRED" and item.code not in confirmed_set
    ]

    return AuditReport(status=status, items=items), pending_confirmations
