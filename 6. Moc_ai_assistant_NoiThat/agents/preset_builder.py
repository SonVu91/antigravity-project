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
    cabinet_type: Literal["wardrobe"] = "wardrobe"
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
