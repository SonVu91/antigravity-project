"""Core Pydantic v2 Intermediate Representation (IR) schemas for Auto_CAD_FnB_Designer."""

from __future__ import annotations

from typing import Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, Field

FloorMode = Literal["GROUND_FULL", "UPPER_DINING_ONLY"]
KitchenCounterMode = Literal["AUTO", "SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]
CombinedZonePosition = Literal["FRONT", "REAR"]
CounterFacing = Literal["AUTO", "FACING_FRONT", "FACING_SIDE_AISLE"]
SeatingStyle = Literal["AUTO", "SPACED_SINGLE", "PAIRED_8_SEATS"]
DishwashType = Literal[
    "AUTO",
    "POSEIDON_FAST",
    "FLOOR_WASH",
    "ULTRASONIC_1M8_DRYER",
    "SINK_WASH",
    "DISHWASHER_1M8",
]
FrontDoorType = Literal["SLIDING", "SWING_OUT"]
TriStateOption = Literal["AUTO", "YES", "NO"]
SiteArchetype = Literal[
    "TUBE_NARROW",
    "MEDIUM_RECT",
    "WIDE_SHOP",
    "CORNER_2_SIDES",
    "IRREGULAR_L",
]


class BrandOverrides(BaseModel):
    """Per-brand display overrides for rebranding without re-mining CAD standards."""

    title_block_brand_text: str = "PHỞ LÝ QUỐC SƯ"
    logo_wall_text: str = "PHỞ LÝ QUỐC SƯ"
    file_prefix: str = "PLQS"
    project_subtitle: str = "THIẾT KẾ NỘI THẤT NHÀ HÀNG PHỞ"


class BrandProfile(BaseModel):
    """Defines a brand that can optionally inherit standards from `base_brand_id`."""

    brand_id: str
    base_brand_id: Optional[str] = None
    brand_name: str
    overrides: BrandOverrides = Field(default_factory=BrandOverrides)


class BlockSpec(BaseModel):
    """Metadata of a standardized block stored in master_blocks.dxf."""

    role: str
    block_name: str
    w_mm: float = 0.0
    d_mm: float = 0.0
    seats: int = 0
    occurrences: int = 0
    layer_hint: str = "NOITHAT"
    source_blocks: List[str] = Field(default_factory=list)


class ErgonomicsSpec(BaseModel):
    """Standard spatial clearances (mm)."""

    main_aisle_min_mm: float = 1000.0
    main_aisle_preferred_mm: float = 1200.0
    chair_pullback_mm: float = 500.0
    table_to_table_back_to_back_mm: float = 900.0
    counter_staff_aisle_min_mm: float = 900.0


class KitchenCounterPreset(BaseModel):
    """Dimensional presets for SPLIT vs COMBINED kitchen/counter layouts."""

    mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]
    counter_w_mm: float
    counter_d_mm: float
    back_kitchen_min_w_mm: float = 0.0
    back_kitchen_min_d_mm: float = 0.0
    staff_aisle_min_mm: float = 900.0


class MepRulesSpec(BaseModel):
    """Electrical, plumbing, and ceiling/lighting rules."""

    pho_pot_power: str = "3-phase"
    pho_pot_cable_spec: str = "Nồi Chan/Chần: AT 3P-32A, dây 4x6mm2 | Nồi Xương: AT 3P-40A, dây 4x8mm2 | Tủ bếp: AT 3P-60A, dây 4x10mm2"
    pho_pot_elevation_z_mm: float = 600.0
    outlet_elevation_z_mm: float = 400.0
    grease_trap_required: bool = True
    lighting_pendant_over_table_center: bool = True
    downlight_grid_spacing_mm: float = 1800.0


class BrandStandards(BaseModel):
    """Quantitative single source of truth for a brand."""

    schema_version: str = "1.1"
    brand_id: str
    base_brand_id: Optional[str] = None
    brand_name: str
    brand_overrides: BrandOverrides = Field(default_factory=BrandOverrides)
    supported_kitchen_modes: List[
        Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]
    ] = Field(
        default_factory=lambda: ["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]
    )
    source_project_count: int = 0
    unit: str = "mm"
    layers: Dict[str, str] = Field(default_factory=dict)
    ergonomics: ErgonomicsSpec = Field(default_factory=ErgonomicsSpec)
    kitchen_counter_presets: Dict[str, KitchenCounterPreset] = Field(
        default_factory=lambda: {
            "SPLIT_COUNTER_KITCHEN": KitchenCounterPreset(
                mode="SPLIT_COUNTER_KITCHEN",
                counter_w_mm=3200.0,
                counter_d_mm=900.0,
                back_kitchen_min_w_mm=2400.0,
                back_kitchen_min_d_mm=2200.0,
                staff_aisle_min_mm=900.0,
            ),
            "COMBINED_KITCHEN_COUNTER": KitchenCounterPreset(
                mode="COMBINED_KITCHEN_COUNTER",
                counter_w_mm=4200.0,
                counter_d_mm=2200.0,
                back_kitchen_min_w_mm=0.0,
                back_kitchen_min_d_mm=0.0,
                staff_aisle_min_mm=1000.0,
            ),
        }
    )
    blocks_catalog: Dict[str, BlockSpec] = Field(default_factory=dict)
    mep_rules: MepRulesSpec = Field(default_factory=MepRulesSpec)
    standard_notes: List[str] = Field(default_factory=list)

    def apply_profile(self, profile: BrandProfile) -> "BrandStandards":
        """Return a derived BrandStandards with rebranding overrides applied."""
        updated = self.model_copy(deep=True)
        updated.brand_id = profile.brand_id
        updated.base_brand_id = profile.base_brand_id or self.brand_id
        updated.brand_name = profile.brand_name
        updated.brand_overrides = profile.overrides.model_copy(deep=True)
        return updated


# --- Stage 2 & Stage 3 IR models ---

Point2D = Tuple[float, float]


class OpeningIR(BaseModel):
    kind: Literal["MAIN_DOOR", "WINDOW", "BACK_DOOR"] = "MAIN_DOOR"
    start: Point2D
    end: Point2D
    width_mm: float


class ObstacleIR(BaseModel):
    kind: Literal["COLUMN", "STAIR", "MEP_SHAFT", "OTHER"] = "COLUMN"
    polygon: List[Point2D]


class SiteIR(BaseModel):
    site_id: str = "site_01"
    boundary_polygon: List[Point2D]
    frontage_edge: Tuple[Point2D, Point2D]
    frontage_w_mm: float
    depth_mm: float
    area_m2: float
    openings: List[OpeningIR] = Field(default_factory=list)
    obstacles: List[ObstacleIR] = Field(default_factory=list)
    existing_mep: List[Point2D] = Field(default_factory=list)
    site_archetype: SiteArchetype = "MEDIUM_RECT"
    floor_mode: FloorMode = "GROUND_FULL"
    kitchen_counter_mode: KitchenCounterMode = "AUTO"
    combined_zone_position: CombinedZonePosition = "FRONT"
    counter_facing: CounterFacing = "AUTO"
    seating_style: SeatingStyle = "AUTO"
    include_than_tai: bool = True
    include_drink_fridge: bool = True
    include_rice_cooker: TriStateOption = "AUTO"
    include_prep_island: TriStateOption = "AUTO"
    front_door_type: FrontDoorType = "SLIDING"
    dishwash_type: DishwashType = "AUTO"
    ceiling_height_mm: float = 3100.0


class EnclosureSegment(BaseModel):
    """50x50 steel + glass + orange decal kitchen enclosure segment on floorplan."""
    kind: Literal["MAIN_FACE", "SIDE_FACE", "BACK_PARTITION"] = "MAIN_FACE"
    x1: float
    y1: float
    x2: float
    y2: float
    thickness_mm: float = 50.0
    has_door: bool = False
    door_width_mm: float = 0.0
    door_offset_mm: float = 0.0


class PlacedBlock(BaseModel):
    role: str
    block_name: str
    x: float
    y: float
    rotation_deg: float = 0.0
    w_mm: float = 0.0
    d_mm: float = 0.0
    seats: int = 0
    zone: str = "DINING"


class LayoutPlan(BaseModel):
    plan_id: str
    label: str
    kitchen_counter_mode: Literal["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"]
    combined_zone_position: Optional[CombinedZonePosition] = None
    counter_facing_used: Literal["FACING_FRONT", "FACING_SIDE_AISLE"] = "FACING_SIDE_AISLE"
    seating_style_used: str = "SPACED_SINGLE"
    dishwash_type: DishwashType = "POSEIDON_FAST"
    front_door_type: FrontDoorType = "SLIDING"
    entrance_center_x: Optional[float] = None
    floor_mode: FloorMode = "GROUND_FULL"
    ceiling_height_mm: float = 3100.0
    placed_blocks: List[PlacedBlock] = Field(default_factory=list)
    kitchen_enclosure: List[EnclosureSegment] = Field(default_factory=list)
    total_seats: int = 0
    table_counts: Dict[str, int] = Field(default_factory=dict)
    min_aisle_mm: float = 0.0
    collision_free: bool = False


class TechDrawingSet(BaseModel):
    brand_id: str
    brand_name: str
    output_dxf_path: str
    boq_xlsx_path: str
    sheets: List[str] = Field(
        default_factory=lambda: [f"KT-{i:02d}" for i in range(1, 13)]
    )
    warnings: List[str] = Field(default_factory=list)
