"""Stage 1 CLI: Mine brand standards, master_blocks.dxf, and brand_specs/*.md."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.pattern_miner import mine_brand_standards


def main() -> None:
    parser = argparse.ArgumentParser(description="Mine CAD brand standards from raw_dxf/")
    parser.add_argument("--brand-id", default="pho_ly_quoc_su")
    parser.add_argument("--brand-name", default="Phở Lý Quốc Sư")
    parser.add_argument("--file-prefix", default="PLQS")
    args = parser.parse_args()

    brand_dir = ROOT / "brands" / args.brand_id
    print(f"[Stage 1] Mining brand '{args.brand_name}' from {brand_dir / 'raw_dxf'} ...")
    standards, exported_blocks = mine_brand_standards(
        brand_dir=brand_dir,
        brand_id=args.brand_id,
        brand_name=args.brand_name,
        file_prefix=args.file_prefix,
    )
    print(f"  - Projects mined       : {standards.source_project_count}")
    print(f"  - Canonical roles      : {len(standards.blocks_catalog)}")
    for role, b in sorted(standards.blocks_catalog.items()):
        print(
            f"      * {role:16s} -> '{b.block_name}' ({b.w_mm:.0f}x{b.d_mm:.0f} mm, count={b.occurrences})"
        )
    print(f"  - Master blocks saved  : {len(exported_blocks)} -> {brand_dir / 'blocks' / 'master_blocks.dxf'}")
    print(f"  - Standard notes (>=3) : {len(standards.standard_notes)}")
    print(f"  - Standards JSON       : {brand_dir / 'brand_standards.json'}")
    print(f"  - Specs Markdown       : {brand_dir / 'brand_specs'}")


if __name__ == "__main__":
    main()
