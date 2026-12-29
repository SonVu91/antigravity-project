"""Bộ kiểm thử MỘC v6 — Giai đoạn 4: Đọc Mặt Bằng DXF/PDF, NL Planner tiếng Việt & Cầu nối Corona 9."""

from __future__ import annotations

import base64
from pathlib import Path

import ezdxf
import pytest
from fastapi.testclient import TestClient

from agents.floorplan_reader import (
    compute_wall_from_calibration,
    parse_dxf_floorplan,
    parse_floorplan_file,
)
from agents.v6_nl_planner import parse_vietnamese_command
from main import app

BASE_DIR = Path(__file__).resolve().parent.parent
client = TestClient(app)


def _build_minimal_pdf_bytes(text_line: str = "WALL 3200mm x 2400mm") -> bytes:
    """Tạo file PDF 1.4 hợp lệ tối thiểu (1 trang A4 có text layer) để test pypdfium2 thật."""
    stream_content = f"BT /F1 18 Tf 50 700 Td ({text_line}) Tj ET\n".encode("ascii")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream_content)} >>\nstream\n".encode("ascii")
            + stream_content
            + b"endstream\nendobj\n"
        ),
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        (
            f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(buf)


def test_dxf_floorplan_l_shape_via_api(tmp_path: Path) -> None:
    """Tạo file DXF thật (R2010) với 2 tường chữ L 3200x2100mm trên layer A-WALL -> POST /v6/parse_floorplan."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # Millimeters
    msp = doc.modelspace()
    msp.add_line((0, 0), (3200, 0), dxfattribs={"layer": "A-WALL"})
    msp.add_line((3200, 0), (3200, 2100), dxfattribs={"layer": "A-WALL"})
    # Thêm 1 đoạn ngắn < 600mm phải bị lọc bỏ
    msp.add_line((100, 100), (400, 100), dxfattribs={"layer": "FURN"})

    dxf_path = tmp_path / "kitchen_l.dxf"
    doc.saveas(dxf_path)
    raw_bytes = dxf_path.read_bytes()

    resp = client.post(
        "/v6/parse_floorplan",
        json={
            "filename": "kitchen_l.dxf",
            "file_base64": base64.b64encode(raw_bytes).decode("ascii"),
            "min_wall_mm": 600.0,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["file_type"] == "dxf"
    assert data["unit_scale_to_mm"] == 1.0
    assert len(data["wall_candidates"]) == 2
    lengths = sorted([w["length_mm"] for w in data["wall_candidates"]], reverse=True)
    assert lengths == [3200.0, 2100.0]
    assert all(w["is_wall_layer"] is True for w in data["wall_candidates"])

    assert len(data["l_shape_candidates"]) == 1
    l_cand = data["l_shape_candidates"][0]
    assert l_cand["length_1_mm"] == 3200.0
    assert l_cand["length_2_mm"] == 2100.0
    assert l_cand["corner_xy"] == [3200.0, 0.0]


def test_dxf_unit_heuristic_meters(tmp_path: Path) -> None:
    """DXF vẽ theo đơn vị mét ($INSUNITS=0 không khai báo) phải tự nhân 1000 sang mm."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 0
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (3.4, 0), (3.4, 2.2)], dxfattribs={"layer": "TUONG"})
    dxf_path = tmp_path / "meters.dxf"
    doc.saveas(dxf_path)

    res = parse_dxf_floorplan(dxf_path.read_bytes(), min_wall_mm=600.0)
    assert res["unit_scale_to_mm"] == 1000.0
    assert [w["length_mm"] for w in res["wall_candidates"]] == [3400.0, 2200.0]
    assert len(res["l_shape_candidates"]) == 1


def test_pdf_floorplan_via_api_and_calibration(tmp_path: Path) -> None:
    """PDF thật -> pypdfium2 render preview_base64 (PNG hợp lệ) + test compute_wall_from_calibration."""
    pdf_bytes = _build_minimal_pdf_bytes("BEP 3200mm VA 2400mm")
    pdf_path = tmp_path / "plan.pdf"
    pdf_path.write_bytes(pdf_bytes)

    resp = client.post(
        "/v6/parse_floorplan",
        json={
            "filename": "plan.pdf",
            "file_base64": base64.b64encode(pdf_path.read_bytes()).decode("ascii"),
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["file_type"] == "pdf"
    assert data["page_count"] == 1
    assert data["width_px"] > 0 and data["height_px"] > 0
    png_bytes = base64.b64decode(data["preview_base64"])
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert 3200.0 in data["detected_dimensions_mm"]
    assert 2400.0 in data["detected_dimensions_mm"]

    # Test hiệu chuẩn 2 điểm chuẩn -> 2 điểm đo
    measured = compute_wall_from_calibration(
        cal_p1=(0, 0),
        cal_p2=(200, 0),
        cal_real_mm=2000.0,
        target_p1=(10, 50),
        target_p2=(360, 50),
    )
    assert measured == 3500.0

    with pytest.raises(ValueError):
        compute_wall_from_calibration((10, 10), (10, 10), 2000.0, (0, 0), (100, 0))
    with pytest.raises(ValueError):
        compute_wall_from_calibration((0, 0), (100, 0), 0.0, (0, 0), (100, 0))
    with pytest.raises(ValueError):
        parse_floorplan_file("plan.dwg", b"abc")


@pytest.mark.parametrize(
    "prompt,expected_type,expected_shape,expected_w,expected_w2,extra_checks",
    [
        (
            "Tủ bếp chữ L 3m2 x 2m1 cao 2m7, hãng Garis, có máy rửa bát và tủ lạnh",
            "kitchen",
            "L_SHAPE",
            3200.0,
            2100.0,
            {"brand": "Garis", "must_have_features": ["DISHWASHER", "FRIDGE", "SINK", "COOKTOP"]},
        ),
        (
            "Làm tủ quần áo rộng 2m4 cao 2m6 sâu 600, hãng Hafele, có giá treo quần âu",
            "wardrobe",
            "I_SHAPE",
            2400.0,
            None,
            {"brand": "Hafele", "height": 2600.0, "must_have_features": ["TROUSER_RACK"]},
        ),
        (
            "Kệ TV 3m2 gắn TV 65 inch kèm loa soundbar",
            "tv_unit",
            "I_SHAPE",
            3200.0,
            None,
            {"tv_code": "TV-65", "include_soundbar": True},
        ),
        (
            "Tủ lavabo 1m2 chậu TOTO âm bàn có gương LED",
            "vanity",
            "I_SHAPE",
            1200.0,
            None,
            {"basin_code": "TOTO-LT548", "include_mirror": True},
        ),
    ],
)
def test_plan_from_text_4_cabinet_systems(
    prompt: str,
    expected_type: str,
    expected_shape: str,
    expected_w: float,
    expected_w2: float | None,
    extra_checks: dict,
) -> None:
    """Test POST /v6/plan_from_text cho đủ 4 hệ tủ tiếng Việt -> sinh đủ PA1 & PA2 hợp lệ."""
    resp = client.post(
        "/v6/plan_from_text",
        json={"prompt": prompt, "use_ai": False, "auto_solve": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    parsed = body["parsed"]
    assert parsed["cabinet_type"] == expected_type
    assert parsed["shape"] == expected_shape
    assert parsed["width"] == expected_w
    assert parsed["segment2_width"] == expected_w2

    if "brand" in extra_checks:
        assert parsed["brand"] == extra_checks["brand"]
    if "height" in extra_checks:
        assert parsed["height"] == extra_checks["height"]
    if "tv_code" in extra_checks:
        assert parsed["tv_code"] == extra_checks["tv_code"]
    if "include_soundbar" in extra_checks:
        assert parsed["include_soundbar"] is extra_checks["include_soundbar"]
    if "basin_code" in extra_checks:
        assert parsed["basin_code"] == extra_checks["basin_code"]
    if "include_mirror" in extra_checks:
        assert parsed["include_mirror"] is extra_checks["include_mirror"]
    for feat in extra_checks.get("must_have_features", []):
        assert feat in parsed["features"]

    solve_res = body["solve_result"]
    assert solve_res is not None
    assert "PA1_BALANCED" in solve_res["plans"]
    assert "PA2_WIDE_BAYS" in solve_res["plans"]
    assert solve_res["plans"]["PA1_BALANCED"]["total_parts"] > 0
    assert solve_res["plans"]["PA2_WIDE_BAYS"]["total_parts"] > 0


def test_nl_planner_use_ai_fallback_offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Khi use_ai=True nhưng không có GEMINI_API_KEY, phải fallback êm về rule_based không crash."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = parse_vietnamese_command("Tủ bếp chữ I 3.4m có thùng gạo", use_ai=True, base_dir=tmp_path)
    assert res["cabinet_type"] == "kitchen"
    assert res["width"] == 3400.0
    assert "RICE_BIN" in res["features"]
    assert res["source"] == "rule_based"


def test_corona_bridge_endpoint_and_static_files() -> None:
    """Kiểm tra GET /v6/corona_bridge, bridges/corona9_material_remapper.ms và UI Tab 1."""
    resp = client.get("/v6/corona_bridge")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["relative_path"] == "bridges/corona9_material_remapper.ms"
    ms_text = data["script_content"]
    assert "CoronaPhysicalMtl" in ms_text
    assert "mocRemapToCorona9" in ms_text
    for abf_name in (
        "mdf thung 17mm",
        "mdf hau 6mm",
        "mdf canh 17mm",
        "nhua wpb 17mm",
        "da mat bep",
        "kinh op bep",
        "canh kinh",
        "nhom khung",
        "inox phu kien",
    ):
        assert abf_name in ms_text.lower(), f"Thiếu ánh xạ vật liệu ABF: {abf_name}"

    assert len(data["material_mappings"]) >= 10

    ui_path = BASE_DIR / "moc_sketchup_plugin" / "moc_studio" / "ui" / "index.html"
    ui_text = ui_path.read_text(encoding="utf-8")
    assert "btnReadFloorplan" in ui_text
    assert "Đọc DXF/PDF" in ui_text
    assert "/v6/parse_floorplan" in ui_text
    assert "nlPromptInput" in ui_text
    assert "btnPlanFromText" in ui_text
    assert "/v6/plan_from_text" in ui_text
