"""Headless 3dsmaxbatch.exe extractor for past .max project files.

Usage:
  "C:\\Program Files\\Autodesk\\3ds Max 2023\\3dsmaxbatch.exe" batch_extract.py ^
      -sceneFile "path\\to\\project.max" -mxsStringValue "out:path\\to\\report.json"
"""
from __future__ import annotations

import json
import os
import sys

try:
    from pymxs import runtime as rt
except ImportError:
    rt = None


def extract_current_scene(output_json: str) -> None:
    if rt is None:
        raise RuntimeError("Must be executed inside 3dsmaxbatch.exe / 3ds Max")

    cameras = []
    lights = []
    materials = set()
    layers = []

    for i in range(rt.LayerManager.count):
        layer = rt.LayerManager.getLayer(i)
        if layer:
            layers.append(str(layer.name))

    for obj in rt.objects:
        cls_name = str(rt.classOf(obj))
        if "Cam" in cls_name or "Camera" in cls_name:
            cameras.append(
                {
                    "name": str(obj.name),
                    "class": cls_name,
                    "height_z": round(float(obj.pos.z), 1),
                    "fov": round(float(getattr(obj, "fov", 0.0)), 1) if hasattr(obj, "fov") else None,
                }
            )
        elif "Light" in cls_name or "Sun" in cls_name:
            lights.append({"name": str(obj.name), "class": cls_name})

        if obj.material:
            materials.add(f"{obj.material.name} ({rt.classOf(obj.material)})")

    report = {
        "scene_file": str(rt.maxFilePath) + str(rt.maxFileName),
        "system_units": str(rt.units.SystemType),
        "object_count": len(rt.objects),
        "layers": layers[:100],
        "cameras": cameras[:30],
        "lights": lights[:50],
        "materials": sorted(materials)[:150],
    }
    os.makedirs(os.path.dirname(output_json), exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    out_file = os.environ.get("ANTIGRAVITY_BATCH_OUT", "")
    if not out_file and len(sys.argv) > 1:
        out_file = sys.argv[-1]
    if out_file and rt is not None:
        extract_current_scene(out_file)
