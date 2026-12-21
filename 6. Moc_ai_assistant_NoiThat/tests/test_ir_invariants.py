"""Kiểm thử bất biến toán học PartList IR v5.5.1, text_utils và /health (GĐ 0).

Tuân thủ ANTIGRAVITY_RULES.md §5.2 & §5.3:
- Tổng chiều dài khoang + nẹp + giao góc = chiều dài cạnh (sai số <= 0.5mm).
- Không có kích thước âm / bằng 0; pivot_mode == "MIN_CORNER"; EXTRUDED_POLY có extrude_plane.
- Mọi mep_points đều có ref_z hợp lệ ("FLOOR" | "BASE").
- Không có lỗ khoét (holes_2d) nào đâm ra ngoài biên outer_2d (kiểm tra bằng shapely).
- /health trả về {"app": "moc_builder", "version": "5.5.1", "factory_profiles": [...]}.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Tuple

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import Polygon

from agents.schemas import CabinetSpec, CompiledCabinet
from agents.text_utils import normalize_vi
from main import app

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
FIXTURE_FILES = [
    FIXTURES_DIR / "golden_ir_kitchen_L.json",
    FIXTURES_DIR / "golden_ir_wardrobe.json",
]


def _load_fixture(path: Path) -> Tuple[CabinetSpec, CompiledCabinet, Dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    spec = CabinetSpec.model_validate(raw["spec"])
    compiled = CompiledCabinet.model_validate(raw["compiled"])
    return spec, compiled, raw


@pytest.mark.parametrize("fixture_path", FIXTURE_FILES, ids=lambda p: p.name)
def test_fixture_schema_and_basic_invariants(fixture_path: Path) -> None:
    spec, compiled, _ = _load_fixture(fixture_path)

    assert spec.schema_version == "5.5.1"
    assert compiled.schema_version == "5.5.1"
    assert spec.moc_cabinet_id == compiled.moc_cabinet_id
    assert len(compiled.parts) > 0

    # 1. Kiểm tra wall_polyline khớp segments[i].length (<= 0.5mm)
    for idx, seg in enumerate(spec.placement.segments):
        p0 = spec.placement.wall_polyline[idx]
        p1 = spec.placement.wall_polyline[idx + 1]
        euclid = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        assert abs(seg.length - euclid) <= 0.5

    # 2. Kiểm tra kích thước dương, MIN_CORNER, extrude_plane, và lỗ khoét không đâm biên
    for part in compiled.parts:
        assert part.pivot_mode == "MIN_CORNER"
        assert part.size.w > 0.0 and part.size.d > 0.0 and part.size.h > 0.0
        if part.geom_type == "EXTRUDED_POLY":
            assert part.extrude_plane in ("XY", "XZ", "YZ")
            assert part.thickness is not None and part.thickness > 0.0
            assert part.outer_2d is not None and len(part.outer_2d) >= 3
            outer_poly = Polygon(part.outer_2d)
            assert outer_poly.is_valid and outer_poly.area > 0.0
            for hole in part.holes_2d:
                hole_poly = Polygon(hole)
                assert hole_poly.is_valid and hole_poly.area > 0.0
                # Lỗ khoét phải nằm gọn bên trong biên mặt đá (không đâm vách/mép đá)
                assert outer_poly.contains(hole_poly), (
                    f"Part {part.id}: Lỗ khoét đâm/vượt ra ngoài biên outer_2d."
                )

    # 3. Mọi mep_points phải có ref_z hợp lệ
    assert len(compiled.mep_points) > 0
    for mep in compiled.mep_points:
        assert mep.ref_z in ("FLOOR", "BASE")


def test_kitchen_L_exact_segment_sum_zero_error() -> None:
    spec, _, _ = _load_fixture(FIXTURES_DIR / "golden_ir_kitchen_L.json")
    segs = {s.id: s for s in spec.placement.segments}
    ov = spec.overrides

    seg_a = segs["SEG_A"]
    seg_b = segs["SEG_B"]
    corner_base = ov.corner_filler_base or 0.0
    corner_upper = ov.corner_filler_upper or 0.0

    # SEG_A: TALL + BASE + corner_filler_base + SEG_B.base_depth == SEG_A.length
    seg_a_base_sum = sum(m.width for m in spec.modules if m.segment_id == "SEG_A" and m.tier in ("TALL", "BASE"))
    assert abs((seg_a_base_sum + corner_base + seg_b.base_depth) - seg_a.length) <= 0.001

    # SEG_A: TALL + UPPER + corner_filler_upper + SEG_B.upper_depth == SEG_A.length
    seg_a_tall_sum = sum(m.width for m in spec.modules if m.segment_id == "SEG_A" and m.tier == "TALL")
    seg_a_upper_sum = sum(m.width for m in spec.modules if m.segment_id == "SEG_A" and m.tier == "UPPER")
    assert abs((seg_a_tall_sum + seg_a_upper_sum + corner_upper + seg_b.upper_depth) - seg_a.length) <= 0.001

    # SEG_B: BASE + corner_filler_base + SEG_A.base_depth + right_wall_filler == SEG_B.length
    seg_b_base_sum = sum(m.width for m in spec.modules if m.segment_id == "SEG_B" and m.tier == "BASE")
    assert abs((seg_b_base_sum + corner_base + seg_a.base_depth + ov.right_wall_filler) - seg_b.length) <= 0.001

    # SEG_B: UPPER + corner_filler_upper + SEG_A.upper_depth + right_wall_filler == SEG_B.length
    seg_b_upper_sum = sum(m.width for m in spec.modules if m.segment_id == "SEG_B" and m.tier == "UPPER")
    assert abs((seg_b_upper_sum + corner_upper + seg_a.upper_depth + ov.right_wall_filler) - seg_b.length) <= 0.001

    # Máy rửa bát M3 đủ cao lọt lòng dưới mặt đá (>= 815mm)
    clear_under_stone = (ov.counter_height or 0.0) - (ov.stone_thickness or 0.0)
    assert clear_under_stone >= 815.0


def test_wardrobe_exact_segment_sum_and_height_zero_error() -> None:
    spec, _, _ = _load_fixture(FIXTURES_DIR / "golden_ir_wardrobe.json")
    seg_a = spec.placement.segments[0]
    ov = spec.overrides

    # Tổng chiều rộng khoang + nẹp tường trái + nẹp tường phải == SEG_A.length
    mod_sum = sum(m.width for m in spec.modules if m.segment_id == "SEG_A")
    assert abs((mod_sum + ov.left_wall_filler + ov.right_wall_filler) - seg_a.length) <= 0.001

    # Chiều sâu lọt lòng cánh mở HINGED: D_outer - 38.0 >= 520.0
    d_inner = seg_a.base_depth - 38.0
    assert d_inner == pytest.approx(562.0)
    assert d_inner >= 520.0

    # Tổng chiều cao = chân + phào trần + tủ dưới (2070) + tủ kịch trần (500) == 2700
    assert (ov.plinth_height or 0.0) + (ov.top_filler or 0.0) + 2070.0 + (ov.upper_cabinet_height or 0.0) == pytest.approx(
        ov.total_height or 0.0
    )


def test_normalize_vi_preserves_d_stroke() -> None:
    assert normalize_vi("Đồ gỗ nội thất — Tủ bếp đẹp") == "Do go noi that — Tu bep dep"
    assert normalize_vi("đĐ") == "dD"


def test_health_endpoint_contract() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["app"] == "moc_builder"
    assert payload["version"] == "5.5.1"
    assert "xuong_mac_dinh" in payload["factory_profiles"]
