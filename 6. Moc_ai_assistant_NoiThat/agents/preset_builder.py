"""Sinh CabinetSpec chuẩn v5.5.1 cho các mẫu tủ áo [0-Token]."""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from agents.schemas import (
    CabinetOverrides,
    CabinetSpec,
    ModuleSpec,
    PlacementSpec,
    SegmentSpec,
    WorldTransform,
)

_DEFAULT_ROLES = ("HANGING_LONG", "HANGING_SHORT", "SHELVES")
_DEFAULT_INNER_DRAWERS = (0, 2, 3)


class PresetCompileRequest(BaseModel):
    cabinet_type: Literal["wardrobe", "kitchen"] = "wardrobe"
    width: float = Field(..., gt=0.0)
    depth: float = Field(default=600.0, gt=0.0)
    height: float = Field(default=2700.0, gt=0.0)
    base_z: float = 0.0
    world_transform: WorldTransform = Field(default_factory=WorldTransform)
    room_name: str = "PN_MASTER"
    factory_profile: str = "xuong_mac_dinh"
    ceiling_height: Optional[float] = None
    door_type: Literal["HINGED", "SLIDING"] = "HINGED"
    left_wall_filler: float = Field(default=0.0, ge=0.0)
    right_wall_filler: float = Field(default=0.0, ge=0.0)
    left_exposed: bool = False
    right_exposed: bool = False
    exposed_panel_mode: Literal["REPLACE_SIDE", "ADD_CLAD_PANEL"] = "REPLACE_SIDE"
    moc_cabinet_id: Optional[str] = None


def _clean_room_name(room_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", room_name.strip()).strip("_").upper()
    return cleaned or "ROOM"


def _compute_bay_count(available_w: float, door_type: Literal["HINGED", "SLIDING"]) -> int:
    if door_type == "SLIDING":
        if available_w <= 2200.0:
            return 2
        if available_w <= 3300.0:
            return 3
        return max(3, int(math.ceil(available_w / 1100.0)))

    # HINGED: ưu tiên khoang 2 cánh 700-1000mm (mỗi cánh <= 500mm, luôn <= 600mm).
    if available_w <= 1100.0:
        return 1
    return max(2, int(math.ceil(available_w / 1000.0)))


def build_wardrobe_preset(req: PresetCompileRequest) -> CabinetSpec:
    """Sinh `CabinetSpec` tủ áo hợp lệ từ thông số Preset [0-Token]."""
    available_w = float(req.width) - float(req.left_wall_filler) - float(req.right_wall_filler)
    if available_w <= 0.0:
        raise ValueError(
            f"Chiều rộng khả dụng không dương ({available_w:.2f}mm): "
            f"width={req.width}, left_wall_filler={req.left_wall_filler}, right_wall_filler={req.right_wall_filler}."
        )

    num_bays = _compute_bay_count(available_w, req.door_type)
    base_bay_w = round(available_w / num_bays, 2)

    modules: List[ModuleSpec] = []
    allocated_w = 0.0
    for idx in range(num_bays):
        if idx < num_bays - 1:
            bay_w = base_bay_w
            allocated_w += bay_w
        else:
            bay_w = round(available_w - allocated_w, 2)

        if req.door_type == "SLIDING":
            door_count = 2
        else:
            door_count = 1 if bay_w <= 550.0 else 2

        role = _DEFAULT_ROLES[idx % len(_DEFAULT_ROLES)]
        inner_drawers = _DEFAULT_INNER_DRAWERS[idx % len(_DEFAULT_INNER_DRAWERS)]

        modules.append(
            ModuleSpec(
                id=f"M{idx + 1}",
                segment_id="SEG_A",
                tier="FULL",
                role=role,
                width=bay_w,
                door_count=door_count,
                door_material="WOOD",
                inner_drawers=inner_drawers,
            )
        )

    upper_cabinet_height = 500.0 if req.height >= 2400.0 else 0.0
    ceiling_height = (
        float(req.ceiling_height)
        if req.ceiling_height is not None
        else max(2700.0, float(req.base_z) + float(req.height))
    )
    moc_cabinet_id = req.moc_cabinet_id or (
        f"TA01_{_clean_room_name(req.room_name)}_{datetime.now().strftime('%Y%m%d')}"
    )

    placement = PlacementSpec(
        shape="I_SHAPE",
        base_z=float(req.base_z),
        world_transform=req.world_transform,
        wall_polyline=[(0.0, 0.0), (float(req.width), 0.0)],
        segments=[
            SegmentSpec(
                id="SEG_A",
                length=float(req.width),
                base_depth=float(req.depth),
                upper_depth=float(req.depth),
            )
        ],
    )

    overrides = CabinetOverrides(
        door_type=req.door_type,
        total_height=float(req.height),
        upper_cabinet_height=upper_cabinet_height,
        left_exposed=req.left_exposed,
        right_exposed=req.right_exposed,
        exposed_panel_mode=req.exposed_panel_mode,
        left_wall_filler=float(req.left_wall_filler),
        right_wall_filler=float(req.right_wall_filler),
    )

    return CabinetSpec(
        schema_version="5.5.1",
        moc_cabinet_id=moc_cabinet_id,
        cabinet_type="wardrobe",
        room_name=req.room_name,
        factory_profile=req.factory_profile,
        ceiling_height=ceiling_height,
        placement=placement,
        overrides=overrides,
        modules=modules,
    )


def build_kitchen_preset(req: PresetCompileRequest) -> CabinetSpec:
    """Sinh `CabinetSpec` tủ bếp chữ I hợp lệ từ thông số Preset [0-Token]."""
    available_w = round(float(req.width) - float(req.left_wall_filler) - float(req.right_wall_filler), 2)
    if available_w <= 0.0:
        raise ValueError(
            f"Chiều rộng khả dụng không dương ({available_w:.2f}mm): "
            f"width={req.width}, left_wall_filler={req.left_wall_filler}, right_wall_filler={req.right_wall_filler}."
        )

    # Phân bổ khoang bếp dưới (BASE) từ trái sang phải sao cho tổng == available_w
    # tuple: (role, width, drawer_count)
    base_layout: List[tuple[str, float, Optional[int]]] = []
    if available_w >= 2600.0:
        sink_w = 800.0
        cooktop_w = 800.0
        rem = round(available_w - sink_w - cooktop_w, 2)
        prep_w = min(900.0, round(rem * 0.55, 2))
        right_rem = round(rem - prep_w, 2)

        base_layout.append(("SINK", sink_w, 0))
        base_layout.append(("STORAGE", prep_w, 0))
        base_layout.append(("COOKTOP", cooktop_w, 2))

        if right_rem > 900.0:
            drawer_w = 600.0
            extra_storage_w = round(right_rem - drawer_w, 2)
            base_layout.append(("STORAGE", extra_storage_w, 0))
            base_layout.append(("DRAWER_BANK", drawer_w, 3))
        elif right_rem <= 450.0:
            base_layout.append(("SPICE_RACK", right_rem, 0))
        else:
            base_layout.append(("DRAWER_BANK", right_rem, 3))
    elif available_w >= 1800.0:
        sink_w = round(min(800.0, available_w * 0.34), 2)
        cooktop_w = round(min(800.0, available_w * 0.36), 2)
        prep_w = round(available_w - sink_w - cooktop_w, 2)
        base_layout.append(("SINK", sink_w, 0))
        base_layout.append(("STORAGE", prep_w, 0))
        base_layout.append(("COOKTOP", cooktop_w, 2))
    else:
        sink_w = round(available_w / 2.0, 2)
        cooktop_w = round(available_w - sink_w, 2)
        base_layout.append(("SINK", sink_w, 0))
        base_layout.append(("COOKTOP", cooktop_w, 2))

    # Căn chỉnh khoang cuối để đảm bảo tổng chính xác tuyệt đối đến 0.01mm
    allocated = round(sum(item[1] for item in base_layout[:-1]), 2)
    last_role, _, last_drawers = base_layout[-1]
    base_layout[-1] = (last_role, round(available_w - allocated, 2), last_drawers)

    modules: List[ModuleSpec] = []
    for idx, (role, bay_w, drawer_count) in enumerate(base_layout, start=1):
        door_count = 0 if (drawer_count and drawer_count > 0) else (1 if bay_w <= 550.0 else 2)
        modules.append(
            ModuleSpec(
                id=f"B{idx}",
                segment_id="SEG_A",
                tier="BASE",
                role=role,
                width=bay_w,
                door_count=door_count,
                drawer_count=drawer_count,
                door_material="WOOD",
            )
        )

    # Tầng bếp trên (UPPER) căn thẳng trục đứng với từng khoang bếp dưới
    for idx, (base_role, bay_w, _) in enumerate(base_layout, start=1):
        if base_role == "SINK":
            upper_role = "DISH_RACK"
        elif base_role == "COOKTOP":
            upper_role = "HOOD"
        else:
            upper_role = "STORAGE"

        door_count = 1 if bay_w <= 550.0 else 2
        modules.append(
            ModuleSpec(
                id=f"U{idx}",
                segment_id="SEG_A",
                tier="UPPER",
                role=upper_role,
                width=bay_w,
                door_count=door_count,
                door_material="WOOD",
                align_to_module_id=f"B{idx}",
            )
        )

    ceiling_height = (
        float(req.ceiling_height)
        if req.ceiling_height is not None
        else max(2700.0, float(req.base_z) + float(req.height))
    )
    moc_cabinet_id = req.moc_cabinet_id or (
        f"TB01_{_clean_room_name(req.room_name)}_{datetime.now().strftime('%Y%m%d')}"
    )

    placement = PlacementSpec(
        shape="I_SHAPE",
        base_z=float(req.base_z),
        world_transform=req.world_transform,
        wall_polyline=[(0.0, 0.0), (float(req.width), 0.0)],
        segments=[
            SegmentSpec(
                id="SEG_A",
                length=float(req.width),
                base_depth=float(req.depth),
                upper_depth=350.0,
            )
        ],
    )

    overrides = CabinetOverrides(
        left_exposed=req.left_exposed,
        right_exposed=req.right_exposed,
        exposed_panel_mode=req.exposed_panel_mode,
        left_wall_filler=float(req.left_wall_filler),
        right_wall_filler=float(req.right_wall_filler),
    )

    return CabinetSpec(
        schema_version="5.5.1",
        moc_cabinet_id=moc_cabinet_id,
        cabinet_type="kitchen",
        room_name=req.room_name,
        factory_profile=req.factory_profile,
        ceiling_height=ceiling_height,
        placement=placement,
        overrides=overrides,
        modules=modules,
    )


def build_preset(req: PresetCompileRequest) -> CabinetSpec:
    """Hàm điều phối sinh CabinetSpec theo `req.cabinet_type`."""
    if req.cabinet_type == "kitchen":
        return build_kitchen_preset(req)
    return build_wardrobe_preset(req)
