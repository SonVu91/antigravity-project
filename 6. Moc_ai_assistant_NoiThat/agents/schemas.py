"""Hợp đồng dữ liệu chuẩn v5.5.1: CabinetSpec, CompiledCabinet (PartList IR) & FactoryProfile.

Tuân thủ Coordinate Contract v5.5.1:
- Đơn vị: 100% mm (float), không dùng Literal khóa cứng kích thước hình học.
- Chỉ 2 dạng hình học: BOX và EXTRUDED_POLY (cấm ProBoolean).
- pivot_mode cố định "MIN_CORNER"; bắt buộc có extrude_plane cho EXTRUDED_POLY.
- Đặt chỗ sẵn trường tùy chọn cho GĐ 2-3 (hardware_code, pending_confirmations, drawing_status)
  và GĐ 4 (is_client_custom) nhưng chưa triển khai logic của các giai đoạn đó.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------------------------------------------------------------------------
# 1. Shared Geometry & Transform Primitives
# ---------------------------------------------------------------------------

class WorldTransform(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    rotation_z: float = 0.0


class Point3D(BaseModel):
    x: float
    y: float
    z: float


class Size3D(BaseModel):
    w: float
    d: float
    h: float


class CutoutSpec(BaseModel):
    w: float = Field(..., gt=0.0)
    d: float = Field(..., gt=0.0)


# ---------------------------------------------------------------------------
# 2. Input Spec: CabinetSpec (v5.5.1)
# ---------------------------------------------------------------------------

class SegmentSpec(BaseModel):
    id: str
    length: float = Field(..., gt=0.0)
    base_depth: float = Field(..., gt=0.0)
    upper_depth: float = Field(..., gt=0.0)


class PlacementSpec(BaseModel):
    shape: Literal["I_SHAPE", "L_SHAPE", "U_SHAPE"] = "I_SHAPE"
    base_z: float = 0.0
    world_transform: WorldTransform = Field(default_factory=WorldTransform)
    wall_polyline: List[Tuple[float, float]] = Field(..., min_length=2)
    flip_wall_side: bool = False
    segments: List[SegmentSpec] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_segments_match_polyline(self) -> "PlacementSpec":
        expected_seg_count = len(self.wall_polyline) - 1
        if len(self.segments) != expected_seg_count:
            raise ValueError(
                f"Số segments ({len(self.segments)}) phải bằng len(wall_polyline) - 1 ({expected_seg_count})."
            )
        for idx, seg in enumerate(self.segments):
            p0 = self.wall_polyline[idx]
            p1 = self.wall_polyline[idx + 1]
            euclid = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if abs(seg.length - euclid) > 0.5:
                raise ValueError(
                    f"Segment {seg.id} length={seg.length}mm lệch quá 0.5mm so với wall_polyline ({euclid:.2f}mm)."
                )
        return self


class CabinetOverrides(BaseModel):
    model_config = ConfigDict(extra="allow")

    counter_height: Optional[float] = None
    total_height: Optional[float] = None
    upper_cabinet_height: Optional[float] = None
    plinth_height: Optional[float] = None
    top_filler: Optional[float] = None
    stone_thickness: Optional[float] = None
    stone_apron_height: Optional[float] = None
    stone_front_overhang: Optional[float] = None
    corner_filler_base: Optional[float] = None
    corner_filler_upper: Optional[float] = None
    upper_ceiling_depth: Optional[float] = None
    kitchen_handle_mode: Literal["HANDLELESS", "HANDLES"] = "HANDLELESS"
    include_3d_appliances: bool = True
    l_direction: Literal["RIGHT", "LEFT"] = "RIGHT"
    door_type: Optional[Literal["HINGED", "SLIDING"]] = None
    wardrobe_door_style: Literal["WOOD_HINGED", "GLASS_ALUMINUM_20", "GLASS_FRAME_80"] = "WOOD_HINGED"
    wardrobe_led_mode: Literal["NONE", "HORIZONTAL", "VERTICAL", "BOTH"] = "HORIZONTAL"
    wardrobe_end_shelf_side: Literal["NONE", "LEFT", "RIGHT", "BOTH"] = "NONE"
    wardrobe_end_shelf_width: float = Field(default=350.0, ge=200.0, le=500.0)
    wardrobe_end_shelf_levels: int = Field(default=5, ge=3, le=7)
    wardrobe_lower_handle_mode: Literal["HANDLE", "BEVELED_45"] = "HANDLE"
    wardrobe_full_height: bool = True
    wardrobe_upper_door_style: Literal["BEVELED_45", "HANDLE"] = "BEVELED_45"
    wardrobe_upper_door_mode: Literal["AUTO", "FLIP_UP", "HINGED"] = "AUTO"
    wardrobe_rounded_style: Literal["OPEN_CURVED", "SOLID_FULL", "CUTOUT_MID"] = "OPEN_CURVED"
    wardrobe_rounded_radius: float = Field(default=120.0, ge=30.0, le=300.0)
    wardrobe_rounded_lower_height: float = Field(default=850.0, ge=400.0, le=1400.0)
    wardrobe_rounded_lower_mode: Literal["HINGED_BEVELED", "DRAWERS_3"] = "HINGED_BEVELED"
    left_exposed: bool = False
    right_exposed: bool = False
    exposed_panel_mode: Literal["REPLACE_SIDE", "ADD_CLAD_PANEL"] = "REPLACE_SIDE"
    left_wall_filler: float = Field(default=0.0, ge=0.0)
    right_wall_filler: float = Field(default=0.0, ge=0.0)
    is_client_custom: bool = False


class ModuleSpec(BaseModel):
    id: str
    segment_id: str
    tier: Literal["BASE", "UPPER", "TALL", "FULL"]
    role: str
    width: float = Field(..., gt=0.0)
    door_count: Optional[int] = Field(default=None, ge=0)
    drawer_count: Optional[int] = Field(default=None, ge=0)
    door_material: Optional[str] = None
    inner_drawers: Optional[int] = Field(default=None, ge=0)
    cutout: Optional[CutoutSpec] = None
    align_to_module_id: Optional[str] = None
    module_overrides: Dict[str, Any] = Field(default_factory=dict)
    # Trường đặt chỗ cho GĐ 2-3 (không triển khai tra cứu catalog ở GĐ 0-1)
    hardware_code: Optional[str] = None


class CabinetSpec(BaseModel):
    schema_version: str = "5.5.1"
    moc_cabinet_id: str
    cabinet_type: Literal["kitchen", "wardrobe", "vanity", "tv_unit"]
    room_name: str
    factory_profile: str = "xuong_mac_dinh"
    ceiling_height: float = Field(default=2700.0, gt=0.0)
    placement: PlacementSpec
    overrides: CabinetOverrides = Field(default_factory=CabinetOverrides)
    modules: List[ModuleSpec] = Field(..., min_length=1)
    confirmed_warnings: List[str] = Field(default_factory=list)
    # Đặt chỗ GĐ 4
    is_client_custom: bool = False
    # Đặt chỗ GĐ 2-3
    drawing_status: Optional[Literal["UNCONFIRMED_NO_CUT", "LOCKED_FOR_CUT"]] = None
    pending_confirmations: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def sync_client_custom_flag(self) -> "CabinetSpec":
        if self.overrides.is_client_custom and not self.is_client_custom:
            self.is_client_custom = True
        elif self.is_client_custom and not self.overrides.is_client_custom:
            self.overrides.is_client_custom = True
        return self


# ---------------------------------------------------------------------------
# 3. Output IR: CompiledCabinet (PartList IR v5.5.1)
# ---------------------------------------------------------------------------

class OpeningSymbol(BaseModel):
    swing_dir: Optional[Literal["LEFT", "RIGHT", "DOUBLE", "SLIDING", "DRAWER", "UP", "DOWN"]] = None
    hinge_side: Optional[Literal["LEFT", "RIGHT", "BOTH", "TOP", "NONE"]] = None
    door_count: int = Field(default=0, ge=0)
    drawer_count: int = Field(default=0, ge=0)


class PartIR(BaseModel):
    id: str
    module_id: Optional[str] = None
    group: str
    role: str
    material_group: str
    geom_type: Literal["BOX", "EXTRUDED_POLY"]
    origin: Point3D
    size: Size3D
    pivot_mode: Literal["MIN_CORNER"] = "MIN_CORNER"
    rotation_z: float = 0.0
    extrude_plane: Optional[Literal["XY", "XZ", "YZ"]] = None
    outer_2d: Optional[List[Tuple[float, float]]] = None
    holes_2d: List[List[Tuple[float, float]]] = Field(default_factory=list)
    thickness: Optional[float] = None
    opening_symbol: Optional[OpeningSymbol] = None
    skp_export: bool = True
    max_only: bool = False

    @model_validator(mode="after")
    def validate_geometry_contract(self) -> "PartIR":
        if self.size.w <= 0.0 or self.size.d <= 0.0 or self.size.h <= 0.0:
            raise ValueError(f"Part {self.id} có kích thước không dương: {self.size}")
        if self.geom_type == "EXTRUDED_POLY":
            if self.extrude_plane is None:
                raise ValueError(f"EXTRUDED_POLY {self.id} bắt buộc có extrude_plane ('XY' | 'XZ' | 'YZ').")
            if not self.outer_2d or len(self.outer_2d) < 3:
                raise ValueError(f"EXTRUDED_POLY {self.id} bắt buộc có outer_2d tối thiểu 3 đỉnh.")
            if self.thickness is None or self.thickness <= 0.0:
                raise ValueError(f"EXTRUDED_POLY {self.id} bắt buộc có thickness > 0.")
        return self


class MepPoint(BaseModel):
    type: Literal["DIEN", "NUOC"]
    code: str
    x: float
    y: float
    elevation_z: float
    ref_z: Literal["FLOOR", "BASE"]
    label: str


class AuditItem(BaseModel):
    code: str  # Dạng "<RULE_CODE>:<MODULE_ID>"
    level: Literal["WARN", "CONFIRM_REQUIRED", "BLOCK"]
    message: str
    module_id: Optional[str] = None


class AuditReport(BaseModel):
    status: Literal["OK", "WARN", "CONFIRM_REQUIRED", "BLOCK"] = "OK"
    items: List[AuditItem] = Field(default_factory=list)


class Summary2D(BaseModel):
    plan_2d: Dict[str, Any] = Field(default_factory=dict)
    elevations: List[Dict[str, Any]] = Field(default_factory=list)


class CompiledCabinet(BaseModel):
    moc_cabinet_id: str
    schema_version: str = "5.5.1"
    ceiling_height: float = Field(default=2700.0, gt=0.0)
    drawing_status: Optional[Literal["UNCONFIRMED_NO_CUT", "LOCKED_FOR_CUT"]] = None
    pending_confirmations: List[str] = Field(default_factory=list)
    world_transform: WorldTransform = Field(default_factory=WorldTransform)
    parts: List[PartIR] = Field(default_factory=list)
    mep_points: List[MepPoint] = Field(default_factory=list)
    audit_report: AuditReport = Field(default_factory=AuditReport)
    summary_2d: Summary2D = Field(default_factory=Summary2D)


# ---------------------------------------------------------------------------
# 4. Factory Profile Schema (Tầng 2 trong Tháp Kế Thừa)
# ---------------------------------------------------------------------------

class FactoryProfile(BaseModel):
    profile_id: str
    display_name: str
    schema_version: str = "5.5.1"
    board_thickness: float = Field(default=17.0, gt=0.0)
    back_panel_thickness: float = Field(default=9.0, gt=0.0)
    default_base_depth: float = Field(default=600.0, gt=0.0)
    default_upper_depth: float = Field(default=350.0, gt=0.0)
    default_plinth_height: float = Field(default=100.0, ge=0.0)
    default_top_filler: float = Field(default=50.0, ge=0.0)
    kitchen_l_meter_formula: Literal["DEDUCT_CORNER_ONCE", "WALL_CENTERLINE"] = "DEDUCT_CORNER_ONCE"
    stone_front_overhang: float = Field(default=15.0, ge=0.0)
    corner_filler_base: float = Field(default=50.0, ge=0.0)
    corner_filler_upper: float = Field(default=50.0, ge=0.0)
    exposed_panel_mode: Literal["REPLACE_SIDE", "ADD_CLAD_PANEL"] = "REPLACE_SIDE"
