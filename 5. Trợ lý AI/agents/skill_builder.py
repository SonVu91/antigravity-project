"""Skill Builder Agent — Safely synthesizes new Modular Skills in skills/custom/."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Literal

from config.schemas.models import SkillManifest
from memory.db import MemoryStore
from skills.registry import SkillRegistry, scan_skill_security


class SkillBuilder:
    def __init__(self, registry: SkillRegistry, memory: MemoryStore) -> None:
        self.registry = registry
        self.memory = memory

    def propose_skill(
        self,
        name: str,
        description: str,
        skill_type: Literal["python_tool", "sketchup_ruby", "max_pymxs"],
        code: str,
        parameters_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Validate security & syntax, stage skill in skills/custom/<name>/ (disabled),
        and register a pending approval for Telegram 1-tap activation.
        """
        violations = scan_skill_security(code, skill_type)
        if violations:
            return {"ok": False, "violations": violations, "message": "Bị chặn bởi Static Security Check."}

        ext = {"python_tool": "handler.py", "sketchup_ruby": "macro.rb", "max_pymxs": "macro.py"}[skill_type]
        manifest = SkillManifest(
            name=name,
            description=description,
            skill_type=skill_type,
            entrypoint=ext,
            risk_level="low",
            parameters_schema=parameters_schema or {},
            enabled=False,
        )

        skill_dir = self.registry.custom_dir / manifest.name
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / manifest.entrypoint).write_text(code, encoding="utf-8")
        (skill_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

        approval_id = f"skill_{uuid.uuid4().hex[:8]}"
        self.memory.save_approval(
            approval_id=approval_id,
            approval_type="enable_skill",
            payload={"skill_name": manifest.name, "description": description, "skill_type": skill_type},
        )
        return {
            "ok": True,
            "approval_id": approval_id,
            "skill_name": manifest.name,
            "skill_dir": str(skill_dir),
            "message": f"Đã tạo bản nháp Skill `{manifest.name}` (vượt qua kiểm tra bảo mật). Chờ duyệt kích hoạt.",
        }
