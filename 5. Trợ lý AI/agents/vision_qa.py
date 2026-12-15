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
