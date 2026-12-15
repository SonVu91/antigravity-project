"""AutoCAD 2022 Windows COM Bridge (via pywin32).

Connects directly to a running AutoCAD instance (`AutoCAD.Application`) to:
- Read active document status, layers, blocks, and text labels (read-only).
- Export `.dwg` -> `.dxf` natively without needing ODA File Converter.
- Draw/edit geometry (rectangles, walls, annotations) safely inside `StartUndoMark` / `EndUndoMark`
  so the user can always `Ctrl+Z` cleanly in 1 step.
"""
from __future__ import annotations

import array
from pathlib import Path
from typing import Any, Optional

try:
    import pythoncom
    import win32com.client
except ImportError:
    pythoncom = None
    win32com = None


def _get_acad():
    if win32com is None or pythoncom is None:
        raise RuntimeError("Chưa cài pywin32 để kết nối AutoCAD COM.")
    pythoncom.CoInitialize()
    return win32com.client.GetActiveObject("AutoCAD.Application")


def ping_autocad() -> dict[str, Any]:
    """Check if AutoCAD 2022 is running and inspect active document metadata."""
    try:
        acad = _get_acad()
        doc = acad.ActiveDocument
        return {
            "ok": True,
            "bridge": "autocad",
            "action": "ping",
            "message": "AutoCAD COM Bridge Online",
            "data": {
                "version": str(acad.Version),
                "document_name": str(doc.Name),
                "full_name": str(doc.FullName),
                "layers_count": int(doc.Layers.Count),
                "modelspace_count": int(doc.ModelSpace.Count),
            },
        }
    except Exception as exc:
        return {
            "ok": False,
            "bridge": "autocad",
            "action": "ping",
            "error": f"AutoCAD chưa mở hoặc chưa sẵn sàng nhận COM: {exc}",
        }


def get_active_document_summary(max_entities: int = 500) -> dict[str, Any]:
    """Read layers, block names, and text room labels from the open AutoCAD drawing."""
    try:
        acad = _get_acad()
        doc = acad.ActiveDocument
        layers = [str(doc.Layers.Item(i).Name) for i in range(min(int(doc.Layers.Count), 100))]
        blocks = set()
        texts: list[str] = []
        type_counts: dict[str, int] = {}

        ms = doc.ModelSpace
        limit = min(int(ms.Count), max_entities)
        for i in range(limit):
            try:
                ent = ms.Item(i)
                ename = str(ent.ObjectName)
                type_counts[ename] = type_counts.get(ename, 0) + 1
                if ename in ("AcDbText", "AcDbMText"):
                    t = str(getattr(ent, "TextString", "")).strip()
                    if t and len(t) <= 60:
                        texts.append(t)
                elif ename == "AcDbBlockReference":
                    blocks.add(str(getattr(ent, "EffectiveName", getattr(ent, "Name", ""))))
            except Exception:
                continue

        return {
            "ok": True,
            "bridge": "autocad",
            "action": "summary",
            "data": {
                "document_name": str(doc.Name),
                "layers": layers,
                "blocks": sorted(blocks)[:60],
                "texts": texts[:60],
                "entity_types_sampled": type_counts,
                "total_modelspace_entities": int(ms.Count),
            },
        }
    except Exception as exc:
        return {"ok": False, "bridge": "autocad", "action": "summary", "error": str(exc)}


def export_dwg_to_dxf_via_autocad(dwg_path: str | Path, output_dxf: str | Path) -> Path:
    """Convert .dwg -> .dxf using running AutoCAD 2022 (zero ODA dependency)."""
    src = Path(dwg_path).resolve()
    dst = Path(output_dxf).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    acad = _get_acad()
    doc = acad.Documents.Open(str(src), True)  # Read-only open
    try:
        # ac2018_dxf = 65 in AutoCAD AcSaveAsType enum
        doc.SaveAs(str(dst), 65)
    finally:
        doc.Close(False)
    if not dst.exists():
        raise RuntimeError(f"AutoCAD không xuất được file DXF: {dst}")
    return dst


def draw_box_2d_mm(
    x_mm: float,
    y_mm: float,
    width_mm: float,
    depth_mm: float,
    layer: str = "ANTIGRAVITY_AI",
    label: Optional[str] = None,
) -> dict[str, Any]:
    """Draw a 2D closed LWPolyline rectangle (mm) in active AutoCAD doc inside 1-step Undo."""
    try:
        acad = _get_acad()
        doc = acad.ActiveDocument
        doc.StartUndoMark()
        try:
            try:
                doc.Layers.Add(layer)
            except Exception:
                pass
            pts = array.array(
                "d",
                [
                    x_mm, y_mm,
                    x_mm + width_mm, y_mm,
                    x_mm + width_mm, y_mm + depth_mm,
                    x_mm, y_mm + depth_mm,
                ],
            )
            pline = doc.ModelSpace.AddLightWeightPolyline(pts)
            pline.Closed = True
            pline.Layer = layer
            if label:
                ins = array.array("d", [x_mm + width_mm / 2.0, y_mm + depth_mm / 2.0, 0.0])
                txt = doc.ModelSpace.AddText(label, ins, 120.0)
                txt.Layer = layer
            doc.Regen(1)
        finally:
            doc.EndUndoMark()
        return {
            "ok": True,
            "bridge": "autocad",
            "action": "draw_box_2d",
            "message": f"Đã vẽ khối 2D {int(width_mm)}x{int(depth_mm)}mm trên layer {layer} (1-step Ctrl+Z).",
        }
    except Exception as exc:
        return {"ok": False, "bridge": "autocad", "action": "draw_box_2d", "error": str(exc)}
