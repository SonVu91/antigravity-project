"""Standard Critic Agent — Vietnamese Interior Ergonomics & Structural Auditor.

Audits furniture dimensions against `config/furniture_standards.json`.
Per spec v1.3: whenever an anomaly is detected, ALWAYS pauses execution
(`requires_approval=True`) and produces a recommended fix for Telegram approval.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from config.schemas.models import (
    ProjectBrief,
    StandardAuditResult,
    StandardIssue,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STANDARDS_PATH = BASE_DIR / "config" / "furniture_standards.json"


class StandardCritic:
    def __init__(self, standards_path: Path | str = DEFAULT_STANDARDS_PATH) -> None:
        self.standards_path = Path(standards_path)
        self.standards: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        with open(self.standards_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def audit_brief(self, brief: ProjectBrief) -> StandardAuditResult:
        categories = self.standards.get("categories", {})
        issues: list[StandardIssue] = []
        suggested = copy.deepcopy(brief)

        for idx, item in enumerate(brief.items):
            cat_key = item.category.lower()
            spec = categories.get(cat_key)
            if not spec:
                continue

            dims = item.dimensions_mm
            sug_dims = suggested.items[idx].dimensions_mm

            for field in ("width", "depth", "height"):
                rule = spec.get(field)
                if not isinstance(rule, dict):
                    continue
                val = getattr(dims, field)
                min_v = rule.get("min")
                max_v = rule.get("max")
                rec_v = rule.get("recommended", val)

                if min_v is not None and val < min_v:
                    issues.append(
                        StandardIssue(
                            item_id=item.item_id,
                            category=cat_key,
                            field=field,
                            severity="warning",
                            current_value_mm=val,
                            recommended_value_mm=float(rec_v),
                            message=(
                                f"{spec.get('label', cat_key)} ({item.item_id}): {field}={int(val)}mm "
                                f"nhỏ hơn chuẩn tối thiểu {int(min_v)}mm (khuyến nghị {int(rec_v)}mm)."
                            ),
                        )
                    )
                    setattr(sug_dims, field, float(rec_v))
                elif max_v is not None and val > max_v:
                    issues.append(
                        StandardIssue(
                            item_id=item.item_id,
                            category=cat_key,
                            field=field,
                            severity="warning",
                            current_value_mm=val,
                            recommended_value_mm=float(rec_v),
                            message=(
                                f"{spec.get('label', cat_key)} ({item.item_id}): {field}={int(val)}mm "
                                f"vượt quá chuẩn tối đa {int(max_v)}mm (khuyến nghị {int(rec_v)}mm)."
                            ),
                        )
                    )
                    setattr(sug_dims, field, float(rec_v))

            # Structural check: wardrobe single swing door width > 600mm
            if cat_key == "wardrobe" and "cánh mở" in item.custom_requirements.lower():
                if dims.width > 600 and dims.width < 800:
                    issues.append(
                        StandardIssue(
                            item_id=item.item_id,
                            category=cat_key,
                            field="door_width",
                            severity="error",
                            current_value_mm=dims.width,
                            recommended_value_mm=480.0,
                            message=(
                                f"Tủ áo ({item.item_id}): cánh mở rộng {int(dims.width)}mm (>600mm) dễ xệ bản lề; "
                                "khuyến nghị chia 2 cánh ~400-480mm."
                            ),
                        )
                    )

        passed = len(issues) == 0
        summary = (
            "Tất cả thông số đều đạt tiêu chuẩn nội thất Việt Nam."
            if passed
            else f"Phát hiện {len(issues)} thông số lệch chuẩn — tạm dừng chờ bạn xác nhận qua Telegram."
        )
        return StandardAuditResult(
            passed=passed,
            requires_approval=not passed,
            issues=issues,
            suggested_brief=suggested if not passed else brief,
            summary=summary,
        )

    def apply_approved_update(self, category: str, field: str, new_recommended_mm: float) -> bool:
        """Persist an explicitly approved dynamic standard update."""
        cats = self.standards.setdefault("categories", {})
        if category not in cats or field not in cats[category]:
            return False
        if isinstance(cats[category][field], dict):
            cats[category][field]["recommended"] = round(float(new_recommended_mm), 1)
            with open(self.standards_path, "w", encoding="utf-8") as f:
                json.dump(self.standards, f, ensure_ascii=False, indent=2)
            return True
        return False
