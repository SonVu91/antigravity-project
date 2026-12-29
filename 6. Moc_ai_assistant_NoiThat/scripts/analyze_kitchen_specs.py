"""CLI phân tích gộp quy cách sản xuất tủ bếp từ các file *_abf_dump.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.kitchen_spec_extractor import (  # noqa: E402
    StoneConvention,
    aggregate_kitchen_specs,
    analyze_kitchen_dump,
    render_kitchen_spec_markdown,
)

DEFAULT_SAMPLES_DIR = PROJECT_ROOT / "library" / "production_samples"
DEFAULT_STANDARDS_JSON = PROJECT_ROOT / "config" / "furniture_standards.json"


def discover_kitchen_dumps(samples_dir: Path) -> List[Path]:
    """Tự động tìm các file *_abf_dump.json thuộc nhóm tủ bếp."""
    dumps = sorted(samples_dir.glob("*_abf_dump.json"))
    kitchen_dumps = [p for p in dumps if "bep" in p.name.lower()]
    return kitchen_dumps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phân tích quy cách sản xuất tủ bếp từ ABF dump JSON.")
    parser.add_argument(
        "dumps",
        nargs="*",
        help="Danh sách file *_abf_dump.json (bỏ trống để tự tìm các file bếp trong library/production_samples).",
    )
    parser.add_argument("--stone-thickness", type=float, default=20.0)
    parser.add_argument("--stone-apron", type=float, default=40.0)
    parser.add_argument("--door-drop-below-apron", type=float, default=30.0)
    parser.add_argument(
        "--out-md",
        default=str(DEFAULT_SAMPLES_DIR / "kitchen_workshop_spec_report.md"),
    )
    parser.add_argument(
        "--out-json",
        default=str(DEFAULT_SAMPLES_DIR / "kitchen_workshop_spec_report.json"),
    )
    args = parser.parse_args(argv)

    dump_paths = [Path(p) for p in args.dumps] if args.dumps else discover_kitchen_dumps(DEFAULT_SAMPLES_DIR)
    if not dump_paths:
        print("Khong tim thay file *_abf_dump.json nao cho bep.", file=sys.stderr)
        return 1

    stone = StoneConvention(
        stone_thickness_mm=args.stone_thickness,
        stone_apron_height_mm=args.stone_apron,
        door_drop_below_apron_mm=args.door_drop_below_apron,
    )

    per_file = []
    for p in dump_paths:
        data = json.loads(p.read_text(encoding="utf-8"))
        source_name = p.name.replace("_abf_dump.json", ".skp")
        per_file.append(analyze_kitchen_dump(data, source_name=source_name, stone=stone))

    gd1_standards = None
    if DEFAULT_STANDARDS_JSON.exists():
        gd1_standards = json.loads(DEFAULT_STANDARDS_JSON.read_text(encoding="utf-8"))

    aggregated = aggregate_kitchen_specs(per_file, gd1_standards=gd1_standards)
    md_text = render_kitchen_spec_markdown(aggregated)

    out_md = Path(args.out_md)
    out_json = Path(args.out_json)
    out_md.write_text(md_text, encoding="utf-8")
    out_json.write_text(json.dumps(aggregated, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"KITCHEN_SPEC_ANALYSIS_PASS: files={len(per_file)} | diffs={aggregated['diff_need_approval_count']}")
    print(f"  MD  : {out_md}")
    print(f"  JSON: {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
