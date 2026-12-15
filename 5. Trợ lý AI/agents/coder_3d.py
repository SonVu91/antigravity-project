"""3D Coder Agent — Generates safe SketchUp Ruby & 3ds Max pymxs payloads."""
from __future__ import annotations

from typing import Any

from config.schemas.models import SpatialLayout


def build_sketchup_layout_payload(layout: SpatialLayout) -> dict[str, Any]:
    """Convert an approved SpatialLayout into a deterministic /build_layout RPC payload."""
    walls_payload = [
        {
            "wall_id": w.wall_id,
            "start_mm": list(w.start_mm),
            "end_mm": list(w.end_mm),
            "thickness_mm": w.thickness_mm,
            "height_mm": w.height_mm,
            "layer": w.layer,
        }
        for w in layout.walls
    ]

    items_payload = []
    for item in layout.items:
        mat_door = (
            f"MAT_{item.material_specs[0].replace(' ', '_')}"
            if item.material_specs
            else "MAT_Wood_AnCuong_MS388"
        )
        items_payload.append(
            {
                "name": f"{item.category}_{item.item_id}",
                "category": item.category,
                "build_type": item.build_type,
                "width_mm": item.dimensions_mm.width,
                "depth_mm": item.dimensions_mm.depth,
                "height_mm": item.dimensions_mm.height,
                "x_mm": item.position_mm.x,
                "y_mm": item.position_mm.y,
                "z_mm": item.position_mm.z,
                "rotation_deg": item.rotation_deg,
                "door_material": mat_door,
                "material": mat_door,
                "style_tags": item.style_tags or ["modern"],
                "tag": (
                    "04_Proxy_LooseFurniture"
                    if item.build_type == "smart_proxy"
                    else f"02_Cabinetry_{layout.project_id}"
                ),
            }
        )

    return {
        "operation_name": f"Antigravity Build {layout.project_id}",
        "walls": walls_payload,
        "items": items_payload,
    }


def wrap_safe_ruby(code: str, operation_name: str = "Antigravity Custom Ruby") -> str:
    """Guarantee every generated Ruby snippet has begin..rescue and 1-step Undo."""
    indented = "\n".join(f"  {line}" for line in code.splitlines())
    return (
        "model = Sketchup.active_model\n"
        f"model.start_operation({operation_name!r}, true)\n"
        "begin\n"
        f"{indented}\n"
        "  model.commit_operation\n"
        "rescue StandardError => e\n"
        "  model.abort_operation\n"
        "  raise e\n"
        "end\n"
    )
