"""Brand Manager supporting base brands and lightweight derived brand profiles (rebranding)."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from core.schemas import BrandOverrides, BrandProfile, BrandStandards


def create_derived_brand_profile(
    brands_root: Path,
    brand_id: str,
    brand_name: str,
    base_brand_id: str = "pho_ly_quoc_su",
    file_prefix: Optional[str] = None,
    project_subtitle: str = "THIẾT KẾ NỘI THẤT NHÀ HÀNG PHỞ",
) -> Path:
    """Create a lightweight BrandProfile that inherits standards & blocks from `base_brand_id`."""
    brands_root = Path(brands_root).resolve()
    brand_dir = brands_root / brand_id
    brand_dir.mkdir(parents=True, exist_ok=True)

    prefix = file_prefix or "".join(w[0].upper() for w in brand_name.split() if w)[:5] or "FNB"
    profile = BrandProfile(
        brand_id=brand_id,
        base_brand_id=base_brand_id,
        brand_name=brand_name,
        overrides=BrandOverrides(
            title_block_brand_text=brand_name.upper(),
            logo_wall_text=brand_name.upper(),
            file_prefix=prefix,
            project_subtitle=project_subtitle,
        ),
    )
    profile_path = brand_dir / "brand_profile.json"
    profile_path.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    return profile_path


def list_brands(brands_root: Path) -> List[BrandProfile]:
    """List all available base and derived brands under `brands_root`."""
    brands_root = Path(brands_root).resolve()
    if not brands_root.is_dir():
        return []

    profiles: List[BrandProfile] = []
    for sub in sorted(brands_root.iterdir()):
        if not sub.is_dir() or sub.name == "shared":
            continue
        p_file = sub / "brand_profile.json"
        s_file = sub / "brand_standards.json"
        if p_file.is_file():
            profiles.append(BrandProfile.model_validate_json(p_file.read_text(encoding="utf-8")))
        elif s_file.is_file():
            std = BrandStandards.model_validate_json(s_file.read_text(encoding="utf-8"))
            profiles.append(
                BrandProfile(
                    brand_id=std.brand_id,
                    base_brand_id=std.base_brand_id,
                    brand_name=std.brand_name,
                    overrides=std.brand_overrides,
                )
            )
    return profiles


def load_brand_standards(
    brands_root: Path,
    brand_id: str,
) -> Tuple[BrandStandards, Path, Path]:
    """Load effective BrandStandards, master_blocks.dxf path, and base brand_dir.

    Returns:
        (standards, master_blocks_dxf_path, reference_brand_dir)
    """
    brands_root = Path(brands_root).resolve()
    brand_dir = brands_root / brand_id
    s_file = brand_dir / "brand_standards.json"
    p_file = brand_dir / "brand_profile.json"

    if s_file.is_file():
        std = BrandStandards.model_validate_json(s_file.read_text(encoding="utf-8"))
        master_blocks = brand_dir / "blocks" / "master_blocks.dxf"
        return std, master_blocks, brand_dir

    if p_file.is_file():
        profile = BrandProfile.model_validate_json(p_file.read_text(encoding="utf-8"))
        base_id = profile.base_brand_id or "pho_ly_quoc_su"
        base_dir = brands_root / base_id
        base_s_file = base_dir / "brand_standards.json"
        if not base_s_file.is_file():
            raise FileNotFoundError(
                f"Base brand standards '{base_id}' not found at {base_s_file}"
            )
        base_std = BrandStandards.model_validate_json(base_s_file.read_text(encoding="utf-8"))
        derived_std = base_std.apply_profile(profile)
        own_blocks = brand_dir / "blocks" / "master_blocks.dxf"
        master_blocks = own_blocks if own_blocks.is_file() else (base_dir / "blocks" / "master_blocks.dxf")
        return derived_std, master_blocks, base_dir

    raise FileNotFoundError(f"Brand '{brand_id}' not found in {brands_root}")
