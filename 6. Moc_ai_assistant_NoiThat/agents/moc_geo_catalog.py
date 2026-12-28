"""Metadata & Prompt Catalog cho MocGeo Ruby SDK (MỘC v6.5 — GĐ B).

Cung cấp:
- Danh mục đầy đủ 4 trụ cột (`curved_walls`, `moldings_ceiling`, `walls_openings`, `staircase`),
  10 hàm nguyên thủy `MocGeo.*`, và 8 mặt cắt phào/nẹp chuẩn (`PROFILE_PRESETS`).
- Bộ tính nhân trắc học cầu thang (`calculate_stair_metrics`) đồng bộ 100% với `staircase.rb`.
- Hàm `build_moc_geo_prompt_reference()` sinh tài liệu gọn để nạp trực tiếp vào System Prompt
  cho AI Agent (GĐ C) và Antigravity Live Bridge.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

MOC_GEO_SDK_VERSION = "6.5.0-phase-b"

MOLDING_PROFILE_PRESETS: List[str] = [
    "crown_classic",
    "crown_modern",
    "baseboard_90",
    "wall_trim_30",
    "wall_trim_45",
    "inox_t_10",
    "inox_u_10",
    "led_channel_18",
]

MOC_GEO_PILLARS: List[Dict[str, Any]] = [
    {
        "id": "curved_walls",
        "title_vi": "Trụ cột 1: Vách trang trí & Vách bo cong nhiều lớp",
        "ruby_file": "moc_sketchup_plugin/moc_studio/moc_geo/curved_walls.rb",
        "functions": [
            {
                "name": "MocGeo.curved_wall_layers",
                "summary": "Dựng vách bo cong nhiều lần (nhiều góc bo riêng biệt) và đa lớp giật cấp kèm khe LED hắt.",
                "signature": (
                    "MocGeo.curved_wall_layers(entities, path_2d_mm:, layers:, radii_mm: 0.0, "
                    "segments_per_arc: 16, closed: false, name: 'MOC_VachBoCong')"
                ),
                "required_params": ["path_2d_mm", "layers"],
                "example_ruby": (
                    "geo.curved_wall_layers(entities, path_2d_mm: [[0,0],[1200,0],[1200,300],[2800,300]], "
                    "radii_mm: [0, 180, 180, 0], layers: ["
                    "{name: 'LopNen', offset_mm: 0, thickness_mm: 18, height_mm: 2700, rgb: [235,230,222]}, "
                    "{name: 'LopNoi', offset_mm: 25, thickness_mm: 20, height_mm: 2500, trim_start_mm: 180, trim_end_mm: 180, "
                    "led_groove: {side: 'back', width_mm: 12}}])"
                ),
            },
            {
                "name": "MocGeo.slat_array_along_curve",
                "summary": "Rải lam/nan gỗ (vuông `rect` hoặc bán nguyệt `half_round`) bám đều cung cong nhiều lần.",
                "signature": (
                    "MocGeo.slat_array_along_curve(entities, path_2d_mm:, slat_w_mm: 35.0, slat_d_mm: 25.0, "
                    "spacing_mm: 20.0, height_mm: 2700.0, radii_mm: 0.0, offset_mm: 0.0, slat_profile: 'rect')"
                ),
                "required_params": ["path_2d_mm"],
                "example_ruby": (
                    "geo.slat_array_along_curve(entities, path_2d_mm: [[0,0],[1500,0],[1500,600]], "
                    "radii_mm: [0, 220, 0], slat_w_mm: 32, slat_d_mm: 22, spacing_mm: 18, slat_profile: 'half_round')"
                ),
            },
            {
                "name": "MocGeo.rounded_box",
                "summary": "Dựng khối hộp bo cong 4 góc đứng (bàn đảo bo cong, quầy bar, bục kệ TV, giường bục).",
                "signature": (
                    "MocGeo.rounded_box(entities, origin_mm: [0,0,0], w_mm:, d_mm:, h_mm:, radius_mm: 40.0)"
                ),
                "required_params": ["w_mm", "d_mm", "h_mm"],
                "example_ruby": (
                    "geo.rounded_box(entities, origin_mm: [0,0,0], w_mm: 2200, d_mm: 900, h_mm: 850, radius_mm: 120)"
                ),
            },
        ],
    },
    {
        "id": "moldings_ceiling",
        "title_vi": "Trụ cột 2: Phào chỉ, Nẹp inox & Trần thạch cao giật cấp",
        "ruby_file": "moc_sketchup_plugin/moc_studio/moc_geo/moldings_ceiling.rb",
        "functions": [
            {
                "name": "MocGeo.extrude_profile_along_path",
                "summary": "Chạy FollowMe phào chỉ / nẹp inox / tay vịn bám theo đường 3D (có hệ trục trực giao chống gãy góc).",
                "signature": (
                    "MocGeo.extrude_profile_along_path(entities, path_3d_mm:, profile_2d_mm: nil, "
                    "profile_preset: 'crown_modern', closed: false)"
                ),
                "required_params": ["path_3d_mm"],
                "example_ruby": (
                    "geo.extrude_profile_along_path(entities, path_3d_mm: [[0,0,2800],[4000,0,2800],[4000,3500,2800]], "
                    "profile_preset: 'crown_classic', closed: false)"
                ),
            },
            {
                "name": "MocGeo.molding_frame",
                "summary": "Dựng khung chỉ tường chữ nhật khép kín áp khít đúng pháp tuyến mặt tường đang chọn.",
                "signature": (
                    "MocGeo.molding_frame(entities, origin_mm:, width_mm:, height_mm:, "
                    "wall_normal: [0,1,0], profile_preset: 'wall_trim_30', inset_mm: 0.0)"
                ),
                "required_params": ["width_mm", "height_mm"],
                "example_ruby": (
                    "geo.molding_frame(entities, origin_mm: [300, 0, 900], width_mm: 900, height_mm: 1500, "
                    "wall_normal: [0,1,0], profile_preset: 'wall_trim_30')"
                ),
            },
            {
                "name": "MocGeo.ceiling_tray",
                "summary": "Dựng trần thạch cao giật cấp (có gờ che đèn & LED hắt sáng ABF_LED7, hỗ trợ bo góc lõi trần).",
                "signature": (
                    "MocGeo.ceiling_tray(entities, boundary_2d_mm:, ceiling_z_mm: 2800.0, drop_mm: 180.0, "
                    "border_width_mm: 450.0, include_led: true, radii_mm: 0.0)"
                ),
                "required_params": ["boundary_2d_mm"],
                "example_ruby": (
                    "geo.ceiling_tray(entities, boundary_2d_mm: [[0,0],[4500,0],[4500,3800],[0,3800]], "
                    "ceiling_z_mm: 2850, drop_mm: 180, border_width_mm: 500, radii_mm: 200, include_led: true)"
                ),
            },
        ],
    },
    {
        "id": "walls_openings",
        "title_vi": "Trụ cột 3: Tường xây, Vách ngăn & Ô cửa (từ Mặt bằng / CAD 2D)",
        "ruby_file": "moc_sketchup_plugin/moc_studio/moc_geo/walls_openings.rb",
        "functions": [
            {
                "name": "MocGeo.wall_with_openings",
                "summary": "Dựng đoạn tường 3D liền khối có trổ sẵn cửa đi, cửa sổ hoặc cửa vòm (`shape: 'rect'|'arch'`).",
                "signature": (
                    "MocGeo.wall_with_openings(entities, start_mm:, end_mm:, height_mm: 3000.0, "
                    "thickness_mm: 110.0, openings: [])"
                ),
                "required_params": ["start_mm", "end_mm"],
                "example_ruby": (
                    "geo.wall_with_openings(entities, start_mm: [0,0], end_mm: [4200,0], height_mm: 3200, "
                    "thickness_mm: 110, openings: [{offset_mm: 900, width_mm: 1200, sill_mm: 0, height_mm: 2400, shape: 'arch'}])"
                ),
            },
            {
                "name": "MocGeo.walls_from_polyline",
                "summary": "Dựng hệ tường liên tiếp từ polyline mặt bằng, hỗ trợ trổ cửa theo từng chỉ số đoạn.",
                "signature": (
                    "MocGeo.walls_from_polyline(entities, polyline_2d_mm:, height_mm: 3000.0, "
                    "thickness_mm: 110.0, closed: false, openings_by_segment: {})"
                ),
                "required_params": ["polyline_2d_mm"],
                "example_ruby": (
                    "geo.walls_from_polyline(entities, polyline_2d_mm: [[0,0],[4500,0],[4500,3800],[0,3800]], "
                    "closed: true, height_mm: 3000, thickness_mm: 110)"
                ),
            },
            {
                "name": "MocGeo.walls_from_cad_segments",
                "summary": "Nhận thẳng mảng `cad_segments_mm` từ Deep Selection Reader để dựng hệ tường CAD 3D.",
                "signature": (
                    "MocGeo.walls_from_cad_segments(entities, cad_segments_mm:, height_mm: 3000.0, "
                    "thickness_mm: 110.0, min_length_mm: 150.0)"
                ),
                "required_params": ["cad_segments_mm"],
                "example_ruby": (
                    "geo.walls_from_cad_segments(entities, cad_segments_mm: selection_context['groups'][0]['cad_segments_mm'], "
                    "height_mm: 3200, thickness_mm: 110)"
                ),
            },
        ],
    },
    {
        "id": "staircase",
        "title_vi": "Trụ cột 4: Cầu thang chuẩn nhân trắc học (Thẳng / Chữ L / Chữ U + Lan can)",
        "ruby_file": "moc_sketchup_plugin/moc_studio/moc_geo/staircase.rb",
        "functions": [
            {
                "name": "MocGeo.staircase",
                "summary": "Dựng cầu thang thẳng / chữ L / chữ U có bản thang, mặt bậc gỗ mũi 20mm, chiếu nghỉ, lan can kính 12mm & tay vịn gỗ.",
                "signature": (
                    "MocGeo.staircase(entities, type: 'straight'|'l_shape'|'u_shape', origin_mm: [0,0,0], "
                    "total_height_mm: 3300.0, width_mm: 1000.0, tread_mm: 275.0, turn: 'left'|'right', "
                    "railing_side: 'left'|'right'|'both'|'none')"
                ),
                "required_params": ["total_height_mm"],
                "example_ruby": (
                    "geo.staircase(entities, type: 'l_shape', origin_mm: [0,0,0], total_height_mm: 3600, "
                    "width_mm: 1050, tread_mm: 275, turn: 'left', railing_side: 'left')"
                ),
            },
        ],
    },
]


def calculate_stair_metrics(
    total_height_mm: float,
    step_count: Optional[int] = None,
    target_riser_mm: float = 165.0,
    tread_mm: float = 275.0,
) -> Dict[str, Any]:
    """Tính thông số bậc thang chuẩn Blondel Việt Nam (đồng bộ công thức với staircase.rb)."""
    if total_height_mm <= 300.0:
        raise ValueError("total_height_mm phai > 300mm.")
    n = max(int(step_count), 2) if step_count is not None else max(int(round(total_height_mm / target_riser_mm)), 2)
    riser = total_height_mm / float(n)
    tread = max(float(tread_mm), 220.0)
    blondel = 2.0 * riser + tread
    return {
        "step_count": n,
        "riser_mm": round(riser, 2),
        "tread_mm": round(tread, 2),
        "blondel_mm": round(blondel, 1),
        "ergonomic_ok": (145.0 <= riser <= 185.0 and 570.0 <= blondel <= 660.0),
    }


def get_moc_geo_catalog() -> Dict[str, Any]:
    """Trả toàn bộ thông tin MocGeo SDK để phục vụ API /v6/moc_geo/catalog & AI Agent."""
    total_functions = sum(len(p["functions"]) for p in MOC_GEO_PILLARS)
    return {
        "sdk_version": MOC_GEO_SDK_VERSION,
        "total_pillars": len(MOC_GEO_PILLARS),
        "total_functions": total_functions,
        "profile_presets": list(MOLDING_PROFILE_PRESETS),
        "pillars": MOC_GEO_PILLARS,
    }


def build_moc_geo_prompt_reference() -> str:
    """Sinh tài liệu tham chiếu gọn dùng để nhúng vào System Prompt của AI Tầng 2."""
    lines: List[str] = [
        f"=== MocGeo Ruby SDK v{MOC_GEO_SDK_VERSION} (gọi trực tiếp qua `geo.*` hoặc `MocGeo.*` trong Sandbox) ===",
        f"Mặt cắt phào chuẩn (`profile_preset`): {', '.join(MOLDING_PROFILE_PRESETS)}",
    ]
    for pillar in MOC_GEO_PILLARS:
        lines.append(f"\n[{pillar['title_vi']}]")
        for fn in pillar["functions"]:
            lines.append(f"- {fn['signature']}")
            lines.append(f"  Công dụng: {fn['summary']}")
            lines.append(f"  Ví dụ: {fn['example_ruby']}")
    return "\n".join(lines)
