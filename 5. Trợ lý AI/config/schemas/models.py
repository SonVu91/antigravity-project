"""Strict Pydantic v2 schemas shared across all Agents and 3D Bridges.

All spatial dimensions use millimeters (mm) internally.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


# ==============================================================================
# 1. Geometry & 3D Bridge Schemas
# ==============================================================================

class Point3DMM(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


class DimensionsMM(BaseModel):
    width: float = Field(..., gt=0, description="Chiều rộng (X) tính bằng mm")
    depth: float = Field(..., gt=0, description="Chiều sâu (Y) tính bằng mm")
    height: float = Field(..., gt=0, description="Chiều cao (Z) tính bằng mm")


class BoundingBox3D(BaseModel):
    min_pt: Point3DMM
    max_pt: Point3DMM

    @property
    def width_mm(self) -> float:
        return round(self.max_pt.x - self.min_pt.x, 2)

    @property
    def depth_mm(self) -> float:
        return round(self.max_pt.y - self.min_pt.y, 2)

    @property
    def height_mm(self) -> float:
        return round(self.max_pt.z - self.min_pt.z, 2)


class SelectionItem(BaseModel):
    name: str
    entity_type: str = "Group"
    tag: str = "Untagged"
    bbox: BoundingBox3D
    front_vector: tuple[float, float, float] = (0.0, -1.0, 0.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class BridgeResponse(BaseModel):
    ok: bool
    bridge: Literal["sketchup", "3dsmax"]
    action: str
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None


# ==============================================================================
# 2. Project Brief & CAD Spatial Layout Schemas
# ==============================================================================

class RoomDimensionsMM(BaseModel):
    length: float = Field(..., gt=0)
    width: float = Field(..., gt=0)
    height: float = Field(2700.0, gt=0)


class BriefItem(BaseModel):
    item_id: str
    category: str = Field(..., description="VD: kitchen_cabinet, wardrobe, tv_console, sofa, bed")
    build_type: Literal["parametric_ruby", "smart_proxy"] = "parametric_ruby"
    custom_requirements: str = ""
    dimensions_mm: DimensionsMM
    position_mm: Point3DMM = Field(default_factory=Point3DMM)
    rotation_deg: float = 0.0
    material_specs: list[str] = Field(default_factory=list)
    style_tags: list[str] = Field(default_factory=list)
    reference_images: list[str] = Field(default_factory=list)


class ProjectBrief(BaseModel):
    project_id: str
    source: Literal["telegram", "zalo", "manual_input", "voice_note"] = "telegram"
    room_type: str = "Living_Room"
    cad_file_path: Optional[str] = None
    input_mode: Literal["cad_2d", "sketchup_massing", "brief_only"] = "brief_only"
    room_dimensions_mm: Optional[RoomDimensionsMM] = None
    items: list[BriefItem] = Field(default_factory=list)
    notes: str = ""


class WallSegment2D(BaseModel):
    wall_id: str
    start_mm: tuple[float, float]
    end_mm: tuple[float, float]
    thickness_mm: float = 110.0
    height_mm: float = 2700.0
    layer: str = "01_Architecture_Wall"


class Opening2D(BaseModel):
    opening_id: str
    opening_type: Literal["door", "window"] = "door"
    position_mm: tuple[float, float]
    width_mm: float = 900.0
    height_mm: float = 2200.0
    sill_height_mm: float = 0.0


class SpatialLayout(BaseModel):
    project_id: str
    source_file: Optional[str] = None
    input_mode: Literal["cad_2d", "sketchup_massing", "brief_only"] = "cad_2d"
    ceiling_height_mm: float = 2700.0
    rooms: list[dict[str, Any]] = Field(default_factory=list)
    walls: list[WallSegment2D] = Field(default_factory=list)
    openings: list[Opening2D] = Field(default_factory=list)
    items: list[BriefItem] = Field(default_factory=list)
    style_summary: str = ""
    blueprint_image_path: Optional[str] = None


# ==============================================================================
# 3. Standard Critic & Vision QA Schemas
# ==============================================================================

class StandardIssue(BaseModel):
    item_id: str
    category: str
    field: str
    severity: Literal["warning", "error"] = "warning"
    current_value_mm: float
    recommended_value_mm: float
    message: str


class StandardAuditResult(BaseModel):
    passed: bool
    requires_approval: bool
    issues: list[StandardIssue] = Field(default_factory=list)
    suggested_brief: Optional[ProjectBrief] = None
    summary: str = ""


class VisionQAReport(BaseModel):
    passed: bool
    iteration: int = 1
    collisions: list[str] = Field(default_factory=list)
    floating_items: list[str] = Field(default_factory=list)
    visual_notes: list[str] = Field(default_factory=list)
    fix_instructions: str = ""


class SceneStateDiff(BaseModel):
    project_id: str
    before_path: str
    after_path: str
    moved_items: list[dict[str, Any]] = Field(default_factory=list)
    resized_items: list[dict[str, Any]] = Field(default_factory=list)
    material_changes: list[dict[str, Any]] = Field(default_factory=list)
    learned_rules: list[str] = Field(default_factory=list)


# ==============================================================================
# 4. Personal & Work Ops (Zalo / Telegram 3-Way Triage)
# ==============================================================================

class TriageResult(BaseModel):
    category: Literal["TASK", "NOTE", "DESIGN_BRIEF", "CHAT"]
    project_id: Optional[str] = None
    summary: str
    due_at: Optional[str] = None
    material_codes: list[str] = Field(default_factory=list)
    brief: Optional[ProjectBrief] = None
    confidence: float = 0.85


# ==============================================================================
# 5. Self-Evolving Orchestrator (Procedural Memory & Custom Skills)
# ==============================================================================

class UserRule(BaseModel):
    rule_id: Optional[int] = None
    scope: Literal["global", "sketchup", "3dsmax", "zalo", "reporting"] = "global"
    title: str
    content: str
    source: Literal["conversation", "state_diff", "portfolio_dna"] = "conversation"
    active: bool = True
    created_at: Optional[str] = Field(default_factory=lambda: datetime.now().isoformat())


class SkillManifest(BaseModel):
    name: str = Field(..., pattern=r"^[a-z][a-z0-9_]{2,40}$")
    description: str
    skill_type: Literal["python_tool", "sketchup_ruby", "max_pymxs"]
    entrypoint: str
    risk_level: Literal["low", "medium", "high"] = "low"
    parameters_schema: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


# ==============================================================================
# 6. Portfolio Learning Engine (Past Projects Archive)
# ==============================================================================

class PortfolioCase(BaseModel):
    project_name: str
    folder_path: str
    cad_files: list[str] = Field(default_factory=list)
    skp_files: list[str] = Field(default_factory=list)
    max_files: list[str] = Field(default_factory=list)
    render_images: list[str] = Field(default_factory=list)
    tier1_status: Literal["pending", "done", "failed"] = "pending"
    tier2_skp_status: Literal["pending", "done", "skipped", "failed"] = "pending"
    tier2_max_status: Literal["pending", "done", "skipped", "failed"] = "pending"
    extracted_summary: dict[str, Any] = Field(default_factory=dict)
