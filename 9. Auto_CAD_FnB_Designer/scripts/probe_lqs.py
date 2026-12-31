"""Stage 0 probe script: convert LQS.dwg -> DXF, split red frames on Layer 1, and report stats."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ezdxf

from core.autocad_bridge import convert_dwg_to_dxf
from core.project_splitter import split_master_dxf


def probe_dxf_summary(dxf_path: Path) -> dict:
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    entity_types = Counter()
    layer_counts = Counter()
    block_counts = Counter()
    layer_colors = {}

    for layer in doc.layers:
        layer_colors[layer.dxf.name] = layer.color

    for ent in msp:
        etype = ent.dxftype()
        entity_types[etype] += 1
        layer_counts[ent.dxf.get("layer", "0")] += 1
        if etype == "INSERT":
            block_counts[ent.dxf.name] += 1

    text_styles = []
    for st in doc.styles:
        text_styles.append(
            {
                "name": st.dxf.name,
                "font": st.dxf.get("font", ""),
                "bigfont": st.dxf.get("bigfont", ""),
            }
        )

    # Sample raw text strings to inspect Vietnamese encoding (TCVN3/VNI/Unicode)
    sample_texts = []
    for ent in msp:
        if ent.dxftype() in ("TEXT", "MTEXT"):
            txt = ent.dxf.text if ent.dxftype() == "TEXT" else ent.text
            if txt and txt.strip():
                sample_texts.append(
                    {
                        "type": ent.dxftype(),
                        "style": ent.dxf.get("style", ""),
                        "layer": ent.dxf.get("layer", ""),
                        "raw": txt[:120],
                    }
                )
            if len(sample_texts) >= 25:
                break

    return {
        "dxf_version": doc.dxfversion,
        "insunits": doc.header.get("$INSUNITS", None),
        "total_msp_entities": sum(entity_types.values()),
        "entity_types": dict(entity_types.most_common()),
        "total_layers": len(doc.layers),
        "top_layers": [
            {"name": k, "count": v, "aci_color": layer_colors.get(k)}
            for k, v in layer_counts.most_common(25)
        ],
        "total_unique_blocks_used": len(block_counts),
        "top_blocks": [{"name": k, "count": v} for k, v in block_counts.most_common(30)],
        "text_styles": text_styles,
        "sample_texts": sample_texts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert and probe LQS.dwg")
    parser.add_argument(
        "--dwg",
        type=Path,
        default=ROOT / "thu vien cad" / "LQS.dwg",
        help="Path to master LQS.dwg",
    )
    parser.add_argument(
        "--dxf",
        type=Path,
        default=ROOT / "output" / "LQS_master.dxf",
        help="Path for converted master DXF",
    )
    parser.add_argument(
        "--split-dir",
        type=Path,
        default=ROOT / "brands" / "pho_ly_quoc_su" / "raw_dxf",
        help="Directory to write split project DXF files",
    )
    parser.add_argument(
        "--force-convert",
        action="store_true",
        help="Force re-converting DWG to DXF even if DXF already exists",
    )
    args = parser.parse_args()

    print(f"[1/3] Converting DWG -> DXF: {args.dwg}")
    dxf_path = convert_dwg_to_dxf(args.dwg, args.dxf, overwrite=args.force_convert)
    print(f"      Converted DXF: {dxf_path} ({dxf_path.stat().st_size / (1024*1024):.2f} MB)")

    print(f"[2/3] Splitting projects by red frames (Layer '1 - TUONG' / '1') -> {args.split_dir}")
    frames = split_master_dxf(dxf_path, args.split_dir, frame_layer="1 - TUONG", red_aci=1)
    print(f"      Detected & exported {len(frames)} projects.")
    for f in frames:
        print(
            f"      - project_{f.index:02d}.dxf | W={f.width:.0f} x H={f.height:.0f} | entities={f.entity_count}"
        )

    print("[3/3] Probing Layer / Block / Text style summary...")
    summary = probe_dxf_summary(dxf_path)
    summary["split_projects_count"] = len(frames)

    report_path = ROOT / "brands" / "pho_ly_quoc_su" / "extracted" / "stage0_probe_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"      Saved probe report: {report_path}")
    print(
        f"      DXF={summary['dxf_version']}, $INSUNITS={summary['insunits']}, "
        f"entities={summary['total_msp_entities']}, layers={summary['total_layers']}, "
        f"blocks_used={summary['total_unique_blocks_used']}"
    )


if __name__ == "__main__":
    main()
