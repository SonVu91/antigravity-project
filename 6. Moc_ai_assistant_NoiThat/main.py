"""MỘC — 3ds Max 2023 & Corona 9 Builder API Server (GĐ 0: /health)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI

from agents.schemas import FactoryProfile

APP_NAME = "moc_builder"
APP_VERSION = "5.5.1"
BASE_DIR = Path(__file__).resolve().parent
FACTORY_PROFILES_DIR = BASE_DIR / "config" / "factory_profiles"

app = FastAPI(title="MOC 3ds Max 2023 Builder", version=APP_VERSION)


def load_factory_profile_ids() -> List[str]:
    """Đọc và validate danh sách factory_profiles hợp lệ từ config/factory_profiles/*.json."""
    if not FACTORY_PROFILES_DIR.exists():
        return []
    profiles: List[str] = []
    for path in sorted(FACTORY_PROFILES_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        profile = FactoryProfile.model_validate(data)
        profiles.append(profile.profile_id)
    return profiles


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "factory_profiles": load_factory_profile_ids(),
    }
