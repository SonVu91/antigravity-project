"""Ingest individual project DXF files into structured JSON dictionaries."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
from ezdxf import bbox as ezdxf_bbox

from core.vietnamese_font_decoder import decode_cad_text


def _norm(text: str) -> str:
    """Lowercase ASCII-folded string for robust Vietnamese keyword matching."""
    s = unicodedata.normalize("NFD", text.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d")
    return re.sub(r"\s+", " ", s).strip()


def classify_block_role(
    block_name: str,
    layer: str = "",
    w_mm: float = 0.0,
    d_mm: float = 0.0,
) -> Optional[str]:
    """Map real CAD block names to canonical F&B semantic roles."""
    n = _norm(block_name)
    if not n or n.startswith("*u") or n.startswith("a$c"):
        return None

    if "khung ban ve" in n or "khung ten" in n or "title" in n:
        return "TITLE_BLOCK"
    if re.search(r"\bban\s*4\b", n) or n == "ban4":
        return "TABLE_4"
    if re.search(r"\bban\s*2\b", n) or n == "ban2":
        return "TABLE_2"
    if re.search(r"\bban\s*6\b", n) or n == "ban6":
        return "TABLE_6"
    if "ghe" in n or "chair" in n:
        return "CHAIR"
    if "o cam" in n or "socket" in n:
        return "OUTLET"
    if "quat tran" in n:
        return "FAN_CEILING"
    if "quat" in n or "fan" in n:
        return "FAN_WALL"
    if "den tha" in n or "pendant" in n:
        return "LIGHT_PENDANT"
    if "den lon" in n or "downlight" in n or "am tran" in n or "den roi" in n:
        return "LIGHT_DOWNLIGHT"
    if "thoat san" in n or "pheu thu" in n or "drain" in n:
        return "FLOOR_DRAIN"
    if "lavabo" in n:
        return "LAVABO"
    if "bonc" in n or "bon cau" in n or "toilet" in n or "wc" in n:
        return "TOILET"
    if "mbvoi" in n or "voi" in n or "chau rua" in n or "sink" in n:
        return "FAUCET_SINK"
    if "quay" in n or "noi pho" in n:
        return "PHO_COUNTER"
    if "thu ngan" in n or "cashier" in n:
        return "CASHIER"
    if "tu lanh" in n or "tu mat" in n or "tu dong" in n or "fridge" in n:
        return "FRIDGE"
    return None


def _role_seats(role: Optional[str]) -> int:
    if role == "TABLE_4":
        return 4
    if role == "TABLE_2":
        return 2
    if role == "TABLE_6":
        return 6
    return 0


def _detect_kitchen_mode_from_texts(decoded_texts: List[str]) -> str:
    """Heuristic classification of SPLIT vs COMBINED kitchen/counter layout."""
    joined = " | ".join(_norm(t) for t in decoded_texts)
    has_counter = any(
        k in joined for k in ("quay pho", "quay bar", "quay che bien", "quay thu ngan", "quay ban hang")
    )
    has_separate_kitchen = any(
        k in joined for k in ("bep phu", "khu rua", "so che", "khu bep", "bep nau")
    )
    has_combined = any(
        k in joined for k in ("bep chung", "quay bep", "khu bep + quay", "bep - quay")
    )
    if has_combined and not (has_counter and has_separate_kitchen):
        return "COMBINED_KITCHEN_COUNTER"
    if has_counter and has_separate_kitchen:
        return "SPLIT_COUNTER_KITCHEN"
    return "COMBINED_KITCHEN_COUNTER" if has_separate_kitchen else "SPLIT_COUNTER_KITCHEN"


def ingest_project_dxf(dxf_path: Path) -> Dict[str, Any]:
    """Read a single project DXF and extract layers, blocks, decoded texts, and metadata."""
    dxf_path = Path(dxf_path).resolve()
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    # Map text style name -> font file name
    style_fonts: Dict[str, str] = {}
    for st in doc.styles:
        style_fonts[st.dxf.name] = st.dxf.get("font", "") or ""

    layer_colors: Dict[str, int] = {}
    for layer in doc.layers:
        layer_colors[layer.dxf.name] = layer.color

    layer_counts: Counter[str] = Counter()
    entity_type_counts: Counter[str] = Counter()
    inserts: List[Dict[str, Any]] = []
    texts: List[Dict[str, Any]] = []

    # Cache block definition extents (unscaled) for fast W x D computation
    block_base_dims: Dict[str, Tuple[float, float]] = {}
    cache = ezdxf_bbox.Cache()

    for ent in msp:
        etype = ent.dxftype()
        layer = ent.dxf.get("layer", "0")
        entity_type_counts[etype] += 1
        layer_counts[layer] += 1

        if etype == "INSERT":
            bname = ent.dxf.name
            if bname not in block_base_dims:
                w, d = 0.0, 0.0
                if bname in doc.blocks:
                    try:
                        ext = ezdxf_bbox.extents(doc.blocks.get(bname), cache=cache, fast=True)
                        if ext.has_data:
                            w = abs(ext.extmax.x - ext.extmin.x)
                            d = abs(ext.extmax.y - ext.extmin.y)
                    except Exception:
                        pass
                block_base_dims[bname] = (w, d)

            bw, bd = block_base_dims[bname]
            sx = abs(float(ent.dxf.get("xscale", 1.0) or 1.0))
            sy = abs(float(ent.dxf.get("yscale", 1.0) or 1.0))
            w_mm = round(bw * sx, 1)
            d_mm = round(bd * sy, 1)
            role = classify_block_role(bname, layer, w_mm, d_mm)
            ins_pt = ent.dxf.insert

            inserts.append(
                {
                    "block_name": bname,
                    "role": role,
                    "seats": _role_seats(role),
                    "layer": layer,
                    "x": round(ins_pt.x, 1),
                    "y": round(ins_pt.y, 1),
                    "rotation": round(float(ent.dxf.get("rotation", 0.0) or 0.0), 1),
                    "w_mm": w_mm,
                    "d_mm": d_mm,
                }
            )

            # Also decode block ATTRIBs (common in TitleBlocks)
            if ent.attribs:
                for att in ent.attribs:
                    raw_att = att.dxf.text or ""
                    if raw_att.strip():
                        st_name = att.dxf.get("style", "")
                        dec = decode_cad_text(raw_att, font_name=style_fonts.get(st_name, ""))
                        if dec:
                            texts.append(
                                {
                                    "type": "ATTRIB",
                                    "tag": att.dxf.tag,
                                    "layer": att.dxf.get("layer", layer),
                                    "style": st_name,
                                    "text": dec,
                                }
                            )

        elif etype in ("TEXT", "MTEXT"):
            raw = ent.dxf.text if etype == "TEXT" else ent.text
            if raw and raw.strip():
                st_name = ent.dxf.get("style", "")
                dec = decode_cad_text(raw, font_name=style_fonts.get(st_name, ""))
                if dec:
                    texts.append(
                        {
                            "type": etype,
                            "layer": layer,
                            "style": st_name,
                            "text": dec,
                        }
                    )

    decoded_list = [t["text"] for t in texts]
    kitchen_mode = _detect_kitchen_mode_from_texts(decoded_list)

    return {
        "project_file": dxf_path.name,
        "dxf_version": doc.dxfversion,
        "insunits": doc.header.get("$INSUNITS", 4),
        "total_entities": sum(entity_type_counts.values()),
        "entity_types": dict(entity_type_counts),
        "layers": [
            {"name": k, "count": v, "aci_color": layer_colors.get(k, 7)}
            for k, v in layer_counts.most_common()
        ],
        "inserts": inserts,
        "texts": texts,
        "detected_kitchen_mode": kitchen_mode,
    }
