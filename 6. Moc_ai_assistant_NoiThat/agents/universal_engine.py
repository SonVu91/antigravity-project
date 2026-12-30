"""Facade tương thích ngược cho lõi Universal Shell + Cell Engine MỘC v6.

Toàn bộ triển khai đã được tách gọn theo từng module trong `agents/engine/`:
- `agents/engine/core.py`: Primitives, Zero-Overlap AABB Gate, DividerPlanner, ShellBuilder, `_compile_tier`.
- `agents/engine/cell_populator.py`: `CellPopulator` (6 khối nội thất dùng chung).
- `agents/engine/kitchen.py`: Hệ Tủ Bếp (chữ I/L, hút mùi, tủ lạnh, tủ đồ khô, lò nướng dưới, MEP bếp).
- `agents/engine/wardrobe.py`: Hệ Tủ Áo & Phòng ngủ.
- `agents/engine/tv_unit.py`: Hệ Kệ TV & Vách TV.
- `agents/engine/vanity.py`: Hệ Tủ Lavabo chống nước.
"""

from agents.engine import (  # noqa: F401
    _NON_BOARD_MATERIAL_GROUPS,
    _NON_BOARD_ROLES,
    Cell,
    CellPopulator,
    CompileContext,
    DividerPlanner,
    ShellBuilder,
    _apply_flush_outer_end_panels,
    _apply_upper_l_corner_flush_join,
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
    compile_kitchen,
    compile_tv_unit,
    compile_universal,
    compile_vanity,
    compile_wardrobe,
)
