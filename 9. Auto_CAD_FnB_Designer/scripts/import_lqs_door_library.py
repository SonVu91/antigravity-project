"""Import architectural door, sliding door, and glass partition blocks from LQS_master.dxf
(section 'THƯ VIỆN VẬT DỤNG CƠ BẢN') into brands/pho_ly_quoc_su/blocks/master_blocks.dxf
and register them in brand_standards.json (Layer AP_CUA).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox
from ezdxf.addons import Importer

ROOT = Path(__file__).resolve().parent.parent
LQS_MASTER_DXF = ROOT / "output" / "LQS_master.dxf"
MASTER_BLOCKS_DXF = ROOT / "brands" / "pho_ly_quoc_su" / "blocks" / "master_blocks.dxf"
BRAND_STANDARDS_JSON = ROOT / "brands" / "pho_ly_quoc_su" / "brand_standards.json"

# Exact library blocks from 'THƯ VIỆN VẬT DỤNG CƠ BẢN' in LQS.dwg
LIBRARY_BLOCKS: Dict[str, Tuple[str, str]] = {
    # block_name: (catalog_role, layer_hint)
    "D2-Slide_plan": ("DOOR_SLIDE_2", "AP_CUA"),
    "S1_plan": ("DOOR_SLIDE_1", "AP_CUA"),
    "S2_plan": ("DOOR_SLIDE_2_ALT", "AP_CUA"),
    "S3_plan": ("DOOR_SLIDE_3", "AP_CUA"),
    "S4_plan": ("DOOR_SLIDE_4", "AP_CUA"),
    "D1_plan": ("DOOR_SWING_1", "AP_CUA"),
    "D1b_plan": ("DOOR_SWING_1B", "AP_CUA"),
    "D1s_plan": ("DOOR_SWING_1S", "AP_CUA"),
    "D2_plan": ("DOOR_SWING_2", "AP_CUA"),
    "D2b_plan": ("DOOR_SWING_2B", "AP_CUA"),
    "D2s_plan": ("DOOR_SWING_2S", "AP_CUA"),
    "VK1_plan": ("GLASS_WALL_1", "AP_CUA"),
    "VK2_plan": ("GLASS_WALL_2", "AP_CUA"),
    "VK3_plan": ("GLASS_WALL_3", "AP_CUA"),
    "VK4_plan": ("GLASS_WALL_4", "AP_CUA"),
    "VK5_plan": ("GLASS_WALL_5", "AP_CUA"),
    "VK8_plan": ("GLASS_WALL_8", "AP_CUA"),
    "bontieu": ("URINAL", "NOITHAT"),
}


def import_door_library() -> None:
    if not LQS_MASTER_DXF.is_file():
        raise FileNotFoundError(f"Missing {LQS_MASTER_DXF}")
    if not MASTER_BLOCKS_DXF.is_file():
        raise FileNotFoundError(f"Missing {MASTER_BLOCKS_DXF}")

    src = ezdxf.readfile(str(LQS_MASTER_DXF))
    dst = ezdxf.readfile(str(MASTER_BLOCKS_DXF))

    if "AP_CUA" not in dst.layers:
        dst.layers.new(name="AP_CUA", dxfattribs={"color": 3})

    importer = Importer(src, dst)
    imported_meta: Dict[str, dict] = {}

    for bname, (role, layer_hint) in LIBRARY_BLOCKS.items():
        if bname not in src.blocks:
            print(f"[WARN] Block {bname!r} not found in {LQS_MASTER_DXF.name}")
            continue
        if bname not in dst.blocks:
            importer.import_block(bname)
        blk = src.blocks.get(bname)
        ext = ezdxf_bbox.extents(blk, fast=True)
        w_mm = round(float(ext.size.x), 1) if ext.has_data else 0.0
        d_mm = round(float(ext.size.y), 1) if ext.has_data else 0.0
        imported_meta[role] = {
            "role": role,
            "block_name": bname,
            "w_mm": w_mm,
            "d_mm": d_mm,
            "seats": 0,
            "occurrences": 1,
            "layer_hint": layer_hint,
            "source_blocks": [bname],
        }

    importer.finalize()
    dst.saveas(str(MASTER_BLOCKS_DXF))
    print(f"Saved updated {MASTER_BLOCKS_DXF} with {len(list(b for b in dst.blocks if not b.name.startswith('*')))} blocks.")

    # Update brand_standards.json
    data = json.loads(BRAND_STANDARDS_JSON.read_text(encoding="utf-8"))
    data["schema_version"] = "2.0"
    data.setdefault("layers", {})["door"] = "AP_CUA"
    catalog = data.setdefault("blocks_catalog", {})
    for role, meta in imported_meta.items():
        catalog[role] = meta

    # Update MEP rules to v2.0 (matching PDF T.K.B.V.T.C)
    mep = data.setdefault("mep_rules", {})
    mep["pho_pot_cable_spec"] = (
        "Nồi Chan/Chần: AT 3P-32A, dây 4x6mm2 | Nồi Xương: AT 3P-40A, dây 4x10mm2 | "
        "Tủ cơm: AT 3P-50A, dây 4x10mm2 | Máy rửa bát POSEIDON: AT 2P-40A, dây 3x6mm2 | "
        "Quạt hút mùi 1100W: AT 2P-16A, dây Cu 3x2.5mm2 có tiếp địa | Tủ bếp: tự tính MCCB theo tải thực"
    )
    BRAND_STANDARDS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {BRAND_STANDARDS_JSON} with {len(imported_meta)} library block entries.")


if __name__ == "__main__":
    import_door_library()
