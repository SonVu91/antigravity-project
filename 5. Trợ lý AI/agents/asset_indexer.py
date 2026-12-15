"""Local .max Asset Library Indexer & Smart Proxy Matcher."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Optional

from memory.db import MemoryStore

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

_FOLDER_CATEGORY_MAP = {
    "sofa": "sofa",
    "ghe": "chair",
    "chair": "chair",
    "giuong": "bed",
    "bed": "bed",
    "ban an": "dining_table",
    "dining": "dining_table",
    "ban tra": "coffee_table",
    "den": "lighting",
    "light": "lighting",
    "decor": "decor",
    "cay": "plant",
}


def _infer_category(path: Path, root: Path) -> str:
    rel = str(path.relative_to(root)).lower()
    for kw, cat in _FOLDER_CATEGORY_MAP.items():
        if kw in rel:
            return cat
    return path.parent.name.lower() or "general"


def _find_preview_image(max_file: Path) -> Optional[str]:
    stem = max_file.stem.lower()
    for sib in max_file.parent.iterdir():
        if sib.is_file() and sib.suffix.lower() in _IMAGE_EXTS:
            if sib.stem.lower() == stem or stem in sib.stem.lower():
                return str(sib)
    # Fallback: first image in same folder
    for sib in max_file.parent.iterdir():
        if sib.is_file() and sib.suffix.lower() in _IMAGE_EXTS:
            return str(sib)
    return None


def _extract_style_tags(max_file: Path, root: Path) -> list[str]:
    rel = str(max_file.relative_to(root)).replace("\\", " ").replace("/", " ")
    tokens = re.findall(r"[a-zA-Z\u00C0-\u1EF9]{3,}", rel.lower())
    stop = {"max", "model", "library", "thuvien", "file", "final", "vray", "corona"}
    return sorted({t for t in tokens if t not in stop})[:12]


class AssetIndexer:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def scan_directory(self, library_dir: str | Path | None = None) -> dict[str, Any]:
        target = Path(library_dir or os.getenv("MAX_ASSET_LIBRARY_DIR", ""))
        if not str(target) or not target.exists():
            return {"ok": False, "indexed": 0, "error": f"Thư mục thư viện .max không tồn tại: {target}"}

        indexed = 0
        for max_file in target.rglob("*.max"):
            low_name = max_file.name.lower()
            if "autoback" in low_name or "recover" in low_name:
                continue
            category = _infer_category(max_file, target)
            preview = _find_preview_image(max_file)
            tags = _extract_style_tags(max_file, target)
            self.memory.upsert_asset(
                category=category,
                name=max_file.stem,
                max_file_path=str(max_file),
                preview_path=preview,
                style_tags=tags,
            )
            indexed += 1

        return {"ok": True, "indexed": indexed, "library_dir": str(target)}

    def match_proxies(self, proxy_names: list[str]) -> list[dict[str, str]]:
        """Parse PROXY__<category>__<style>__<WxDxH> names and find best .max matches."""
        replacements = []
        for pname in proxy_names:
            if not pname.startswith("PROXY__"):
                continue
            parts = pname.split("__")
            category = parts[1] if len(parts) > 1 else "furniture"
            style_tags = parts[2].split("_") if len(parts) > 2 else []
            target_w = None
            if len(parts) > 3:
                m = re.match(r"(\d+)x(\d+)x(\d+)", parts[3])
                if m:
                    target_w = float(m.group(1))
            matches = self.memory.search_assets(category=category, style_tags=style_tags, target_width_mm=target_w, limit=1)
            if matches:
                replacements.append(
                    {
                        "proxy_name": pname,
                        "max_file_path": matches[0]["max_file_path"],
                        "matched_name": matches[0]["name"],
                    }
                )
        return replacements
