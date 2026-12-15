"""Vision QA & Geometric Bounding Box + State Diff Analyzer."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from agents.llm_router import UnifiedLLMRouter
from config.schemas.models import SceneStateDiff, VisionQAReport


def _boxes_overlap(a: dict[str, Any], b: dict[str, Any], tolerance_mm: float = 5.0) -> bool:
    amin, amax = a["min_pt"], a["max_pt"]
    bmin, bmax = b["min_pt"], b["max_pt"]
    return (
        (amin["x"] + tolerance_mm < bmax["x"] and amax["x"] - tolerance_mm > bmin["x"])
        and (amin["y"] + tolerance_mm < bmax["y"] and amax["y"] - tolerance_mm > bmin["y"])
        and (amin["z"] + tolerance_mm < bmax["z"] and amax["z"] - tolerance_mm > bmin["z"])
    )


def run_geometric_qa(nodes: list[dict[str, Any]], iteration: int = 1) -> VisionQAReport:
    """Mathematical AABB collision & floating check on scene nodes (in mm)."""
    collisions: list[str] = []
    floating: list[str] = []

    valid = [n for n in nodes if "bbox" in n and "min_pt" in n["bbox"]]
    for n in valid:
        name = n.get("name", "Unnamed")
        min_z = float(n["bbox"]["min_pt"].get("z", 0.0))
        low = name.lower()
        if min_z > 10.0 and not any(k in low for k in ("upper", "wall_panel", "lamp", "light", "ceiling", "treo")):
            floating.append(f"{name} đang lơ lửng cách sàn {round(min_z, 1)}mm")

    for i in range(len(valid)):
        for j in range(i + 1, len(valid)):
            if _boxes_overlap(valid[i]["bbox"], valid[j]["bbox"]):
                collisions.append(f"Va chạm Bounding Box giữa '{valid[i]['name']}' và '{valid[j]['name']}'")

    passed = not collisions and not floating
    fix_text = ""
    if not passed:
        fix_text = "; ".join(collisions + floating)
    return VisionQAReport(
        passed=passed,
        iteration=iteration,
        collisions=collisions,
        floating_items=floating,
        fix_instructions=fix_text,
    )


async def run_visual_qa(
    router: UnifiedLLMRouter,
    viewport_image: str,
    reference_image: Optional[str] = None,
    nodes: Optional[list[dict[str, Any]]] = None,
    iteration: int = 1,
) -> VisionQAReport:
    """Combine deterministic BBox QA with multimodal Vision LLM inspection."""
    geo_report = run_geometric_qa(nodes or [], iteration=iteration)
    images = [viewport_image] + ([reference_image] if reference_image else [])

    if not router.has_valid_cloud_key() and not await router.is_ollama_online():
        return geo_report

    try:
        vis = await router.chat_structured(
            agent_name="vision_qa",
            system_prompt=(
                "Bạn là chuyên gia Vision QA nội thất 3D. Hãy soi ảnh viewport và đối chiếu ảnh mẫu "
                "(nếu có) để phát hiện lỗi tỷ lệ, va chạm, vật thể lơ lửng và ánh sáng."
            ),
            user_prompt=(
                f"Kết quả kiểm tra hình học BBox: collisions={geo_report.collisions}, "
                f"floating={geo_report.floating_items}. Hãy đánh giá thêm về thị giác."
            ),
            response_model=VisionQAReport,
            image_paths=images,
        )
        vis.collisions = list(dict.fromkeys(geo_report.collisions + vis.collisions))
        vis.floating_items = list(dict.fromkeys(geo_report.floating_items + vis.floating_items))
        vis.passed = vis.passed and geo_report.passed
        vis.iteration = iteration
        return vis
    except Exception:
        return geo_report


def compute_state_diff(before_path: str | Path, after_path: str | Path, project_id: str) -> SceneStateDiff:
    """Compute geometric & material State Diff between before/after user edits."""
    before = json.loads(Path(before_path).read_text(encoding="utf-8"))
    after = json.loads(Path(after_path).read_text(encoding="utf-8"))

    b_map = {n["name"]: n for n in before.get("nodes", [])}
    a_map = {n["name"]: n for n in after.get("nodes", [])}

    moved = []
    resized = []
    mat_changes = []
    learned_rules = []

    for name, b_node in b_map.items():
        if name not in a_map:
            continue
        a_node = a_map[name]
        b_min, b_max = b_node["bbox"]["min_pt"], b_node["bbox"]["max_pt"]
        a_min, a_max = a_node["bbox"]["min_pt"], a_node["bbox"]["max_pt"]

        dx = round(a_min["x"] - b_min["x"], 1)
        dy = round(a_min["y"] - b_min["y"], 1)
        dz = round(a_min["z"] - b_min["z"], 1)
        if abs(dx) > 5 or abs(dy) > 5 or abs(dz) > 5:
            moved.append({"name": name, "delta_mm": [dx, dy, dz]})
            learned_rules.append(f"Người dùng dịch chuyển '{name}' thêm ({dx}, {dy}, {dz}) mm.")

        bw, bd, bh = b_max["x"] - b_min["x"], b_max["y"] - b_min["y"], b_max["z"] - b_min["z"]
        aw, ad, ah = a_max["x"] - a_min["x"], a_max["y"] - a_min["y"], a_max["z"] - a_min["z"]
        if abs(aw - bw) > 5 or abs(ad - bd) > 5 or abs(ah - bh) > 5:
            resized.append(
                {
                    "name": name,
                    "before_mm": [round(bw, 1), round(bd, 1), round(bh, 1)],
                    "after_mm": [round(aw, 1), round(ad, 1), round(ah, 1)],
                }
            )
            learned_rules.append(
                f"Người dùng chỉnh kích thước '{name}' từ {int(bw)}x{int(bd)}x{int(bh)}mm "
                f"thành {int(aw)}x{int(ad)}x{int(ah)}mm."
            )

        if b_node.get("material") != a_node.get("material"):
            mat_changes.append({"name": name, "before": b_node.get("material"), "after": a_node.get("material")})
            learned_rules.append(
                f"Người dùng đổi vật liệu '{name}' từ '{b_node.get('material')}' sang '{a_node.get('material')}'."
            )

    return SceneStateDiff(
        project_id=project_id,
        before_path=str(before_path),
        after_path=str(after_path),
        moved_items=moved,
        resized_items=resized,
        material_changes=mat_changes,
        learned_rules=learned_rules,
    )


def _item_get(it: dict[str, Any], flat_key: str, nested: str, sub: str, default: float = 0.0) -> float:
    """Read a value from the REAL flat payload (x_mm/width_mm...) or the nested form (position_mm/dimensions_mm)."""
    if flat_key in it and it[flat_key] is not None:
        return float(it[flat_key])
    box = it.get(nested) or {}
    if sub in box and box[sub] is not None:
        return float(box[sub])
    return default


def _item_set(it: dict[str, Any], flat_key: str, nested: str, sub: str, value: float) -> None:
    """Write back in whichever schema the item already uses (never invent a conflicting second copy)."""
    if flat_key in it or nested not in it:
        it[flat_key] = value
    if nested in it and isinstance(it[nested], dict):
        it[nested][sub] = value


def _layout_items_to_bbox_nodes(layout_payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert SketchUp build_layout payload items into AABB nodes for geometric collision/floating QA."""
    nodes: list[dict[str, Any]] = []
    for idx, it in enumerate(layout_payload.get("items", [])):
        w = _item_get(it, "width_mm", "dimensions_mm", "width")
        d = _item_get(it, "depth_mm", "dimensions_mm", "depth")
        h = _item_get(it, "height_mm", "dimensions_mm", "height")
        x = _item_get(it, "x_mm", "position_mm", "x")
        y = _item_get(it, "y_mm", "position_mm", "y")
        z = _item_get(it, "z_mm", "position_mm", "z")
        if w <= 0 or d <= 0 or h <= 0:
            continue
        nodes.append(
            {
                "index": idx,
                "name": str(it.get("name") or it.get("item_id") or f"item_{idx}"),
                "category": str(it.get("category") or ""),
                "bbox": {
                    "min_pt": {"x": x, "y": y, "z": z},
                    "max_pt": {"x": x + w, "y": y + d, "z": z + h},
                },
            }
        )
    return nodes


_WALL_MOUNTED_HINTS = ("upper", "wall_panel", "lamp", "light", "ceiling", "treo", "tv_console")


def apply_deterministic_layout_fixes(layout_payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Deterministically resolve floating floor-standing items and AABB overlaps before rebuilding in SketchUp."""
    patched = json.loads(json.dumps(layout_payload))
    items = patched.get("items", [])
    fixes: list[str] = []

    # 1. Ground floating floor-standing items to z = 0 (smart_proxy loose furniture also stands on the floor)
    for it in items:
        name = str(it.get("name") or it.get("item_id") or "")
        low = (name + " " + str(it.get("category") or "")).lower()
        z_val = _item_get(it, "z_mm", "position_mm", "z")
        if z_val > 10.0 and not any(k in low for k in _WALL_MOUNTED_HINTS):
            _item_set(it, "z_mm", "position_mm", "z", 0.0)
            fixes.append(f"Hạ '{name}' xuống sàn z=0mm (trước đó lơ lửng {round(z_val, 1)}mm)")

    # 2. Separate overlapping bounding boxes along X with 20mm clearance
    for _ in range(len(items) * 2 + 1):  # bounded: each pass resolves at least one overlap
        nodes = _layout_items_to_bbox_nodes(patched)
        moved = False
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                if _boxes_overlap(nodes[i]["bbox"], nodes[j]["bbox"]):
                    target_idx = nodes[j]["index"]
                    new_x = round(nodes[i]["bbox"]["max_pt"]["x"] + 20.0, 1)
                    _item_set(items[target_idx], "x_mm", "position_mm", "x", new_x)
                    fixes.append(
                        f"Tách va chạm '{nodes[j]['name']}' sang x={new_x}mm (hở 20mm khỏi '{nodes[i]['name']}')"
                    )
                    moved = True
                    break
            if moved:
                break
        if not moved:
            break

    return patched, fixes


async def run_visual_qa_dual_view(
    router: UnifiedLLMRouter,
    perspective_image: str,
    elevation_image: str,
    reference_image: Optional[str] = None,
    nodes: Optional[list[dict[str, Any]]] = None,
    iteration: int = 1,
) -> VisionQAReport:
    """MAI Vision Critic inspecting BOTH Perspective + Front Elevation views simultaneously."""
    geo_report = run_geometric_qa(nodes or [], iteration=iteration)
    images = [p for p in (perspective_image, elevation_image, reference_image) if p and Path(p).exists()]

    if not images or (not router.has_valid_cloud_key() and not await router.is_ollama_online()):
        return geo_report

    try:
        vis = await router.chat_structured(
            agent_name="vision_qa",
            system_prompt=(
                "Bạn là MAI — Chuyên gia Vision QA Nội thất 3D CNC. Bạn được cung cấp ĐỒNG THỜI 2 góc chụp thật "
                "từ SketchUp: (1) Ảnh Phối cảnh 3D và (2) Ảnh Mặt đứng chính diện. "
                "Hãy kiểm tra chặt: va chạm đâm xuyên, vật thể lơ lửng, cân đối chia cánh mặt đứng, chân đế, tỷ lệ tổng thể."
            ),
            user_prompt=(
                f"Vòng kiểm định #{iteration}/5.\n"
                f"Kết quả kiểm tra hình học BBox: collisions={geo_report.collisions}, floating={geo_report.floating_items}.\n"
                "Hãy soi cả 2 ảnh Phối cảnh + Mặt đứng và chấm đạt/không đạt kèm hướng dẫn sửa cụ thể nếu có lỗi."
            ),
            response_model=VisionQAReport,
            image_paths=images,
        )
        vis.collisions = list(dict.fromkeys(geo_report.collisions + vis.collisions))
        vis.floating_items = list(dict.fromkeys(geo_report.floating_items + vis.floating_items))
        vis.passed = vis.passed and geo_report.passed
        vis.iteration = iteration
        return vis
    except Exception:
        return geo_report


async def run_visual_self_correction_loop(
    bridges: Any,
    router: UnifiedLLMRouter,
    layout_payload: dict[str, Any],
    output_dir: Path,
    max_iterations: int = 5,
    reference_image: Optional[str] = None,
) -> dict[str, Any]:
    """Closed-loop 3D Visual Self-Correction (inspired by interioragent & CAD-MCP).

    Up to `max_iterations` (default 5):
      Build in SketchUp -> Capture 2 mandatory views (Perspective + Front Elevation) ->
      Geometric QA + MAI Vision QA -> if FAIL & iter < max: Undo + Patch layout + Rebuild.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    current_payload = json.loads(json.dumps(layout_payload))
    history: list[dict[str, Any]] = []
    last_persp = ""
    last_elev = ""
    last_report: Optional[VisionQAReport] = None

    for it in range(1, max(1, max_iterations) + 1):
        build_res = await bridges.build_sketchup_layout(current_payload)
        if not build_res.ok:
            return {
                "ok": False,
                "passed": False,
                "iterations_used": it,
                "error": build_res.error or "SketchUp bridge không phản hồi",
                "history": history,
            }

        persp_path = str(output_dir / f"qa_iter{it}_perspective.png")
        elev_path = str(output_dir / f"qa_iter{it}_front_elevation.png")

        cap_p = await bridges.capture_viewport("sketchup", persp_path, camera_view="perspective")
        cap_e = await bridges.capture_viewport("sketchup", elev_path, camera_view="front_elevation")
        last_persp = persp_path if cap_p.ok else ""
        last_elev = elev_path if cap_e.ok else ""

        nodes = _layout_items_to_bbox_nodes(current_payload)
        report = await run_visual_qa_dual_view(
            router=router,
            perspective_image=last_persp,
            elevation_image=last_elev,
            reference_image=reference_image,
            nodes=nodes,
            iteration=it,
        )
        last_report = report
        step_rec: dict[str, Any] = {
            "iteration": it,
            "passed": report.passed,
            "collisions": report.collisions,
            "floating_items": report.floating_items,
            "fix_instructions": report.fix_instructions,
            "perspective_image": last_persp,
            "elevation_image": last_elev,
            "applied_fixes": [],
        }

        if report.passed:
            history.append(step_rec)
            return {
                "ok": True,
                "passed": True,
                "iterations_used": it,
                "perspective_image": last_persp,
                "elevation_image": last_elev,
                "report": report.model_dump(),
                "final_payload": current_payload,
                "history": history,
            }

        # Not passed — if retries remain, Undo cleanly in SketchUp and patch layout
        if it < max_iterations:
            await bridges.undo_sketchup()
            current_payload, applied = apply_deterministic_layout_fixes(current_payload)
            step_rec["applied_fixes"] = applied
            history.append(step_rec)
            if not applied and not (report.collisions or report.floating_items):
                # Visual-only issue without deterministic geometric patch — stop early and ask Boss
                break
        else:
            history.append(step_rec)

    return {
        "ok": True,
        "passed": False,
        "iterations_used": len(history),
        "perspective_image": last_persp,
        "elevation_image": last_elev,
        "report": last_report.model_dump() if last_report else {},
        "final_payload": current_payload,
        "history": history,
    }
