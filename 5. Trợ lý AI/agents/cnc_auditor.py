"""Deterministic CNC Furniture Production Auditor (Vietnam ABF / Nesting Workshop Standard).

Verifies exact millimeter tolerance stack-ups (<= 1.0 mm) and ensures technical
standards documents include all mandatory manufacturing details before MAI can
ever award 100/100.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class CabinetStackupInput:
    overall_width_mm: float
    overall_depth_mm: float
    overall_height_mm: float
    board_thickness_mm: float = 17.0
    door_thickness_mm: float = 17.0
    back_thickness_mm: float = 9.0
    back_recess_mm: float = 10.0
    door_count: int = 2
    door_width_mm: float | None = None
    door_gap_mm: float = 2.0
    edge_band_mm: float = 1.0
    category: str = "kitchen_cabinet"


def audit_cabinet_stackup(spec: CabinetStackupInput, max_tolerance_mm: float = 1.0) -> dict[str, Any]:
    """Mathematical tolerance stack-up check for CNC cabinetry production."""
    errors: list[str] = []
    warnings: list[str] = []

    internal_width = spec.overall_width_mm - 2.0 * spec.board_thickness_mm
    internal_depth = spec.overall_depth_mm - spec.door_thickness_mm - spec.back_thickness_mm - spec.back_recess_mm

    if internal_width <= 100:
        errors.append(f"Lọt lòng chiều rộng ({internal_width:.1f}mm) quá nhỏ hoặc âm sau khi trừ 2 hồi {spec.board_thickness_mm}mm.")

    # Door width stack-up check
    if spec.door_count > 0:
        expected_door_w = (spec.overall_width_mm - (spec.door_count + 1) * spec.door_gap_mm) / spec.door_count
        actual_door_w = spec.door_width_mm if spec.door_width_mm is not None else expected_door_w
        total_door_span = spec.door_count * actual_door_w + (spec.door_count + 1) * spec.door_gap_mm
        diff = abs(total_door_span - spec.overall_width_mm)
        if diff > max_tolerance_mm:
            errors.append(
                f"Sai lệch cộng dồn chiều rộng cánh ({diff:.2f}mm > {max_tolerance_mm}mm): "
                f"{spec.door_count} cánh x {actual_door_w:.1f}mm + {spec.door_count + 1} khe {spec.door_gap_mm}mm = {total_door_span:.1f}mm != phủ bì {spec.overall_width_mm:.1f}mm."
            )
        if actual_door_w > 600.0:
            errors.append(f"Chiều rộng 1 cánh mở ({actual_door_w:.1f}mm) vượt quá 600mm — nguy cơ xệ bản lề khi sản xuất.")
        cut_door_w = actual_door_w - 2.0 * spec.edge_band_mm
    else:
        actual_door_w = 0.0
        cut_door_w = 0.0

    # Depth clearance check for hardware / wardrobe hangers
    if spec.category == "wardrobe" and internal_depth < 520.0:
        errors.append(
            f"Sâu lọt lòng tủ áo = {internal_depth:.1f}mm (< 520mm sau khi trừ cánh {spec.door_thickness_mm}mm + hậu {spec.back_thickness_mm}mm + lùi hậu {spec.back_recess_mm}mm) — kẹt móc treo quần áo!"
        )
    elif spec.category == "kitchen_cabinet" and internal_depth < 500.0:
        warnings.append(
            f"Sâu lọt lòng tủ bếp = {internal_depth:.1f}mm — cần kiểm tra kích thước ray trượt 450/500mm và phụ kiện Hafele/Eurogold."
        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "computed": {
            "internal_width_mm": round(internal_width, 2),
            "internal_depth_mm": round(internal_depth, 2),
            "door_finished_width_mm": round(actual_door_w, 2),
            "door_cnc_cut_width_mm": round(cut_door_w, 2),
        },
    }


def audit_production_document(title: str, summary: str, sections: list[Any], open_decisions: list[str]) -> list[str]:
    """Strict production-grade document gate before MAI is allowed to award 100/100."""
    problems: list[str] = []
    if len(sections) < 3:
        problems.append(f"Tài liệu sản xuất phải có ít nhất 3 mục kỹ thuật chi tiết (hiện có {len(sections)}).")

    full_parts = [title, summary]
    total_body_chars = 0
    for idx, sec in enumerate(sections, start=1):
        h = (getattr(sec, "heading", None) or (sec.get("heading") if isinstance(sec, dict) else "") or "").strip()
        b = (getattr(sec, "body", None) or (sec.get("body") if isinstance(sec, dict) else "") or "").strip()
        if not h or h.lower() == "mục kỹ thuật":
            problems.append(f"Mục #{idx} thiếu tiêu đề kỹ thuật rõ ràng.")
        if len(b) < 40:
            problems.append(f"Mục #{idx} ('{h}') nội dung quá ngắn ({len(b)} ký tự, yêu cầu >= 40).")
        total_body_chars += len(b)
        full_parts.extend([h, b])

    if total_body_chars < 250:
        problems.append(f"Tổng nội dung kỹ thuật quá mỏng ({total_body_chars} ký tự, yêu cầu >= 250).")

    blob = "\n".join(full_parts)
    blob_low = blob.lower()

    # Check millimeter unit discipline
    if "mm" not in blob_low:
        problems.append("Thiếu đơn vị chuẩn sản xuất `mm` trong tài liệu kỹ thuật.")

    # Check provenance tags ([ĐÃ CHỐT] / [NGUỒN] / [MỤC MỞ])
    has_provenance = any(tag in blob.upper() for tag in ("[ĐÃ CHỐT]", "[NGUỒN]", "[MỤC MỞ]"))
    if not has_provenance:
        problems.append("Thiếu nhãn nguồn gốc thông số bắt buộc: [ĐÃ CHỐT], [NGUỒN], hoặc [MỤC MỞ].")

    # For cabinetry/CNC topics, require manufacturing parameters
    is_cabinet_topic = any(k in blob_low for k in ("tủ", "cnc", "bếp", "áo", "kệ", "abf", "nesting", "sketchup"))
    if is_cabinet_topic:
        if not any(k in blob_low for k in ("17", "18", "ván", "mdf", "hdf")):
            problems.append("Chủ đề tủ/CNC nhưng chưa nêu rõ độ dày ván tiêu chuẩn (17/18mm).")
        if not any(k in blob_low for k in ("hở", "khe", "chỉ", "dán cạnh", "hậu", "rãnh")):
            problems.append("Thiếu thông số gia công CNC bắt buộc (khe hở cánh, chỉ dán cạnh, hoặc rãnh hậu).")

    if not open_decisions:
        problems.append("Phải tách rõ ít nhất 1 mục trong `open_decisions` (Mục mở chờ anh chốt theo xưởng), không được tự ý khóa toàn bộ.")

    return problems
