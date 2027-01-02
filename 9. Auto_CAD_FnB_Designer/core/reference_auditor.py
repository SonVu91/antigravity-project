"""Module 5: Reference Benchmark Auditor & Continuous Learning feedback loop.

Cross-checks newly generated Phase 2 layouts and Phase 3 technical drawing sets
against the Top 3 nearest real historical projects in `brands/<brand>/extracted/`.
"""

from __future__ import annotations

import json
import shutil
import statistics
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from core.dxf_ingestor import ingest_project_dxf
from core.schemas import LayoutPlan, SiteIR

FlagLevel = Literal["GREEN", "YELLOW", "RED"]


class AuditCheckItem(BaseModel):
    metric: str
    actual: str
    reference_range: str
    flag: FlagLevel
    message: str


class ReferenceProjectSummary(BaseModel):
    project_file: str
    total_seats: int
    table_4: int
    table_2: int
    outlets: int
    fans: int
    lights: int
    drains: int
    kitchen_mode: str


class BenchmarkScorecard(BaseModel):
    stage: Literal["PHASE_2_LAYOUT", "PHASE_3_TECH_DRAWING"]
    score: int
    overall_flag: FlagLevel
    nearest_references: List[ReferenceProjectSummary] = Field(default_factory=list)
    checks: List[AuditCheckItem] = Field(default_factory=list)
    auto_patch_suggestions: List[str] = Field(default_factory=list)


def load_reference_summaries(brand_dir: Path) -> List[ReferenceProjectSummary]:
    """Load all mined project JSON dumps from `brands/<brand>/extracted/`."""
    extracted_dir = Path(brand_dir) / "extracted"
    if not extracted_dir.is_dir():
        return []

    summaries: List[ReferenceProjectSummary] = []
    for jp in sorted(extracted_dir.glob("*.json")):
        if jp.name.startswith("stage0_"):
            continue
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if "inserts" not in data:
            continue

        t4 = t2 = outlets = fans = lights = drains = 0
        for ins in data.get("inserts", []):
            role = ins.get("role")
            if role == "TABLE_4":
                t4 += 1
            elif role == "TABLE_2":
                t2 += 1
            elif role == "OUTLET":
                outlets += 1
            elif role in ("FAN_WALL", "FAN_CEILING"):
                fans += 1
            elif role in ("LIGHT_DOWNLIGHT", "LIGHT_PENDANT"):
                lights += 1
            elif role == "FLOOR_DRAIN":
                drains += 1

        # Note: a multi-sheet project DXF may repeat tables across MB-01..MB-04;
        # normalize roughly by number of title blocks if > 1 so seat count is per-floor comparable.
        tb_count = sum(1 for ins in data.get("inserts", []) if ins.get("role") == "TITLE_BLOCK")
        sheet_div = max(1, min(tb_count, 4)) if tb_count >= 2 else 1
        norm_t4 = max(1, round(t4 / sheet_div)) if t4 > 0 else 0
        norm_t2 = max(1, round(t2 / sheet_div)) if t2 > 0 else 0
        total_seats = norm_t4 * 4 + norm_t2 * 2

        summaries.append(
            ReferenceProjectSummary(
                project_file=data.get("project_file", jp.stem + ".dxf"),
                total_seats=total_seats,
                table_4=norm_t4,
                table_2=norm_t2,
                outlets=outlets,
                fans=fans,
                lights=lights,
                drains=drains,
                kitchen_mode=data.get("detected_kitchen_mode", "SPLIT_COUNTER_KITCHEN"),
            )
        )
    return summaries


def find_nearest_references(
    target_seats: int,
    kitchen_mode: str,
    references: List[ReferenceProjectSummary],
    top_k: int = 3,
) -> List[ReferenceProjectSummary]:
    """Find Top-K historical reference projects closest in seat count & kitchen mode."""
    valid = [r for r in references if r.total_seats > 0]
    if not valid:
        return references[:top_k]

    def dist(ref: ReferenceProjectSummary) -> float:
        seat_diff = abs(ref.total_seats - target_seats)
        mode_penalty = 0.0 if ref.kitchen_mode == kitchen_mode else 8.0
        # Prioritize the 8 newest high-finish projects (project_16..23) as gold standard
        is_newest = any(f"project_{n}" in ref.project_file for n in range(16, 24))
        recency_penalty = 0.0 if is_newest else 12.0
        return seat_diff + mode_penalty + recency_penalty

    return sorted(valid, key=dist)[:top_k]


def audit_layout_against_references(
    site: SiteIR,
    plan: LayoutPlan,
    brand_dir: Path,
) -> BenchmarkScorecard:
    """Phase 2 Benchmark Audit: compare a generated LayoutPlan against Top 3 real references."""
    refs = load_reference_summaries(brand_dir)
    nearest = find_nearest_references(plan.total_seats, plan.kitchen_counter_mode, refs, top_k=3)

    checks: List[AuditCheckItem] = []
    score = 100

    # Check 1: Collision Gate
    if plan.collision_free:
        checks.append(
            AuditCheckItem(
                metric="Va chạm hình học 2D & lối đi",
                actual="0 va chạm",
                reference_range="0 va chạm",
                flag="GREEN",
                message="Đạt chuẩn hình học 2D và liên thông lối đi.",
            )
        )
    else:
        score -= 40
        checks.append(
            AuditCheckItem(
                metric="Va chạm hình học 2D & lối đi",
                actual="Có lỗi va chạm / bít lối",
                reference_range="0 va chạm",
                flag="RED",
                message="Phương án có đối tượng va chạm hoặc chưa liên thông lối đi chính.",
            )
        )

    # Check 2: Seat density (m2 per seat)
    if plan.total_seats > 0:
        m2_per_seat = round(site.area_m2 / plan.total_seats, 2)
        if 1.1 <= m2_per_seat <= 3.0:
            flag: FlagLevel = "GREEN"
            msg = "Mật độ chỗ ngồi phù hợp thực tế chuỗi quán phở."
        elif 0.8 <= m2_per_seat < 1.1 or 3.0 < m2_per_seat <= 4.5:
            flag = "YELLOW"
            score -= 10
            msg = "Mật độ chỗ ngồi hơi sát ngưỡng (quá dày hoặc hơi thưa), KTS nên xem lại."
        else:
            flag = "RED"
            score -= 25
            msg = "Mật độ chỗ ngồi lệch xa chuẩn chuỗi F&B."
        checks.append(
            AuditCheckItem(
                metric="Mật độ chỗ ngồi (m²/ghế)",
                actual=f"{m2_per_seat} m²/ghế ({plan.total_seats} ghế / {site.area_m2} m²)",
                reference_range="1.1 – 3.0 m²/ghế",
                flag=flag,
                message=msg,
            )
        )
    else:
        score -= 35
        checks.append(
            AuditCheckItem(
                metric="Tổng số ghế",
                actual="0 ghế",
                reference_range=">= 8 ghế",
                flag="RED",
                message="Chưa bố trí được bàn ăn nào trên mặt bằng.",
            )
        )

    # Check 3: Table 4 share vs Top 3 real reference projects
    if nearest and plan.total_seats > 0:
        ref_t4_ratios = [
            (r.table_4 / max(1, r.table_4 + r.table_2)) for r in nearest
        ]
        avg_ref_ratio = round(statistics.mean(ref_t4_ratios) * 100, 0)
        p_t4 = plan.table_counts.get("TABLE_4", 0)
        p_t2 = plan.table_counts.get("TABLE_2", 0)
        actual_ratio = round((p_t4 / max(1, p_t4 + p_t2)) * 100, 0)
        diff = abs(actual_ratio - avg_ref_ratio)
        if diff <= 30:
            r_flag: FlagLevel = "GREEN"
            r_msg = "Tỷ lệ bàn 4 chỗ tương đồng với Top 3 công trình mẫu."
        else:
            r_flag = "YELLOW"
            score -= 10
            r_msg = "Tỷ lệ bàn 4 chỗ chênh lệch >30% so với công trình mẫu cùng cỡ."
        checks.append(
            AuditCheckItem(
                metric="Tỷ lệ bàn 4 chỗ / tổng số bàn",
                actual=f"{actual_ratio:.0f}% ({p_t4} bàn 4, {p_t2} bàn 2)",
                reference_range=f"~{avg_ref_ratio:.0f}% (Top 3 mẫu)",
                flag=r_flag,
                message=r_msg,
            )
        )

    # Check 4: Required functional zones for GROUND_FULL
    if site.floor_mode == "GROUND_FULL":
        roles_present = {b.role for b in plan.placed_blocks}
        has_kitchen_or_counter = bool(
            roles_present
            & {
                "SERVE_COUNTER",
                "GAS_STOVE",
                "BONE_POT",
                "PHO_COUNTER",
                "COMBINED_KITCHEN_COUNTER",
                "BACK_KITCHEN",
            }
        )
        if has_kitchen_or_counter:
            checks.append(
                AuditCheckItem(
                    metric="Phân khu Bếp & Quầy",
                    actual=plan.kitchen_counter_mode,
                    reference_range="Có đủ Quầy/Bếp",
                    flag="GREEN",
                    message=f"Đã bố trí khu Bếp–Quầy theo chế độ {plan.kitchen_counter_mode}.",
                )
            )
        else:
            score -= 25
            checks.append(
                AuditCheckItem(
                    metric="Phân khu Bếp & Quầy",
                    actual="Thiếu Quầy/Bếp",
                    reference_range="Bắt buộc ở tầng trệt",
                    flag="RED",
                    message="Tầng trệt chưa bố trí được Quầy phở / Bếp.",
                )
            )

    score = max(0, min(100, score))
    if any(c.flag == "RED" for c in checks) or score < 65:
        overall: FlagLevel = "RED"
    elif any(c.flag == "YELLOW" for c in checks) or score < 85:
        overall = "YELLOW"
    else:
        overall = "GREEN"

    return BenchmarkScorecard(
        stage="PHASE_2_LAYOUT",
        score=score,
        overall_flag=overall,
        nearest_references=nearest,
        checks=checks,
    )


def audit_tech_drawing_against_references(
    total_seats: int,
    kitchen_mode: str,
    mep_counts: Dict[str, int],
    has_grease_trap: bool,
    has_mandatory_notes: bool,
    brand_dir: Path,
    applied_patches: Optional[List[str]] = None,
) -> BenchmarkScorecard:
    """Phase 3 Benchmark Audit: compare generated MB-01..MB-04 MEP/Lighting/BOQ vs Top 3 references."""
    refs = load_reference_summaries(brand_dir)
    nearest = find_nearest_references(total_seats, kitchen_mode, refs, top_k=3)

    checks: List[AuditCheckItem] = []
    auto_patches: List[str] = []
    for p in applied_patches or []:
        if p and p not in auto_patches:
            auto_patches.append(p)
    score = 100

    # 1. Outlets check
    actual_outlets = mep_counts.get("OUTLET", 0)
    min_outlets = max(4, round(total_seats / 6))
    if actual_outlets >= min_outlets:
        checks.append(
            AuditCheckItem(
                metric="Số lượng Ổ cắm điện (MB-03)",
                actual=f"{actual_outlets} bộ",
                reference_range=f">= {min_outlets} bộ",
                flag="GREEN",
                message="Đủ ổ cắm cho quầy thu ngân, thiết bị lạnh và khu khách.",
            )
        )
    else:
        score -= 15
        checks.append(
            AuditCheckItem(
                metric="Số lượng Ổ cắm điện (MB-03)",
                actual=f"{actual_outlets} bộ",
                reference_range=f">= {min_outlets} bộ",
                flag="YELLOW",
                message="Số lượng ổ cắm hơi ít so với quy mô chỗ ngồi.",
            )
        )

    # 2. Fans check (wall + ceiling)
    actual_fans = mep_counts.get("FAN_WALL", 0) + mep_counts.get("FAN_CEILING", 0)
    min_fans = max(2, round(total_seats / 10))
    if actual_fans >= min_fans:
        checks.append(
            AuditCheckItem(
                metric="Số lượng Quạt treo / Quạt trần (MB-04)",
                actual=f"{actual_fans} cái",
                reference_range=f">= {min_fans} cái",
                flag="GREEN",
                message="Đạt mật độ quạt làm mát tiêu chuẩn chuỗi quán phở.",
            )
        )
    else:
        score -= 15
        auto_patches.append(f"Tự động bổ sung quạt đạt tối thiểu {min_fans} cái cho {total_seats} ghế.")
        checks.append(
            AuditCheckItem(
                metric="Số lượng Quạt treo / Quạt trần (MB-04)",
                actual=f"{actual_fans} cái",
                reference_range=f">= {min_fans} cái",
                flag="YELLOW",
                message="Thiếu quạt so với quy mô chỗ ngồi thực tế của chuỗi.",
            )
        )

    # 3. Lighting check (pendants + downlights)
    actual_pendants = mep_counts.get("LIGHT_PENDANT", 0)
    actual_downlights = mep_counts.get("LIGHT_DOWNLIGHT", 0)
    if actual_pendants >= 1 and actual_downlights >= 2:
        checks.append(
            AuditCheckItem(
                metric="Hệ thống chiếu sáng (Đèn thả + Downlight)",
                actual=f"{actual_pendants} đèn thả, {actual_downlights} downlight",
                reference_range="1 đèn thả/bàn + lưới downlight",
                flag="GREEN",
                message="Đủ đèn thả tâm bàn ăn và lưới đèn downlight lối đi/bếp.",
            )
        )
    else:
        score -= 20
        checks.append(
            AuditCheckItem(
                metric="Hệ thống chiếu sáng (Đèn thả + Downlight)",
                actual=f"{actual_pendants} đèn thả, {actual_downlights} downlight",
                reference_range="1 đèn thả/bàn + lưới downlight",
                flag="RED",
                message="Thiếu đèn thả bàn ăn hoặc lưới downlight trên MB-04.",
            )
        )

    # 4. Grease trap & floor drains
    actual_drains = mep_counts.get("FLOOR_DRAIN", 0)
    if has_grease_trap and actual_drains >= 2:
        checks.append(
            AuditCheckItem(
                metric="Thoát sàn & Hố ga tách mỡ (MB-03)",
                actual=f"{actual_drains} thoát sàn + Bẫy mỡ",
                reference_range=">= 2 thoát sàn + Bẫy mỡ bắt buộc",
                flag="GREEN",
                message="Đầy đủ thoát sàn khu bếp/quầy/WC và hố ga tách mỡ.",
            )
        )
    else:
        score -= 20
        if not has_grease_trap:
            auto_patches.append("Tự động bổ sung ký hiệu Hố ga tách mỡ (GREASE_TRAP) trên MB-03.")
        checks.append(
            AuditCheckItem(
                metric="Thoát sàn & Hố ga tách mỡ (MB-03)",
                actual=f"{actual_drains} thoát sàn, bẫy mỡ={has_grease_trap}",
                reference_range=">= 2 thoát sàn + Bẫy mỡ bắt buộc",
                flag="YELLOW",
                message="Cần kiểm tra bổ sung thoát sàn hoặc hố ga tách mỡ.",
            )
        )

    # 5. Mandatory construction notes
    if has_mandatory_notes:
        checks.append(
            AuditCheckItem(
                metric="Ghi chú kỹ thuật thi công chuẩn",
                actual="Đầy đủ",
                reference_range="Có bộ ghi chú chuẩn chuỗi",
                flag="GREEN",
                message="Đã chèn bộ ghi chú thi công chuẩn của chuỗi lên hồ sơ.",
            )
        )
    else:
        score -= 15
        auto_patches.append("Tự động bổ sung khung Ghi chú kỹ thuật thi công chuẩn.")
        checks.append(
            AuditCheckItem(
                metric="Ghi chú kỹ thuật thi công chuẩn",
                actual="Thiếu",
                reference_range="Bắt buộc",
                flag="YELLOW",
                message="Thiếu ghi chú kỹ thuật thi công chuẩn.",
            )
        )

    score = max(0, min(100, score))
    if any(c.flag == "RED" for c in checks) or score < 65:
        overall: FlagLevel = "RED"
    elif any(c.flag == "YELLOW" for c in checks) or score < 85:
        overall = "YELLOW"
    else:
        overall = "GREEN"

    return BenchmarkScorecard(
        stage="PHASE_3_TECH_DRAWING",
        score=score,
        overall_flag=overall,
        nearest_references=nearest,
        checks=checks,
        auto_patch_suggestions=auto_patches,
    )


def promote_project_to_reference(
    finalized_dxf: Path,
    brand_dir: Path,
    project_name: Optional[str] = None,
) -> Path:
    """Continuous Learning: archive a finalized DXF into raw_dxf/ and ingest into extracted/."""
    finalized_dxf = Path(finalized_dxf).resolve()
    brand_dir = Path(brand_dir).resolve()
    if not finalized_dxf.is_file():
        raise FileNotFoundError(f"Finalized DXF not found: {finalized_dxf}")

    raw_dir = brand_dir / "raw_dxf"
    extracted_dir = brand_dir / "extracted"
    raw_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir.mkdir(parents=True, exist_ok=True)

    stem = project_name or finalized_dxf.stem
    dest_dxf = raw_dir / f"ref_{stem}.dxf"
    counter = 1
    while dest_dxf.exists():
        dest_dxf = raw_dir / f"ref_{stem}_{counter:02d}.dxf"
        counter += 1

    shutil.copy2(str(finalized_dxf), str(dest_dxf))
    dump = ingest_project_dxf(dest_dxf)
    dest_json = extracted_dir / f"{dest_dxf.stem}.json"
    dest_json.write_text(json.dumps(dump, indent=2, ensure_ascii=False), encoding="utf-8")
    return dest_dxf
