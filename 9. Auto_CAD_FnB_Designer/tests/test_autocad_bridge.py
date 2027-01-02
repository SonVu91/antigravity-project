"""Tests for AutoCAD 2022 PDF plotting bridge (accoreconsole + PdfPages fallback) & fnb_cli."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Tuple

import ezdxf
import httpx
from pypdf import PdfReader

from cad_bridge import fnb_cli
from core.autocad_bridge import find_accoreconsole, plot_dxf_sheets_to_pdf


def _create_sample_4sheet_dxf(dxf_path: Path) -> List[Tuple[float, float, float, float]]:
    """Create a lightweight 4-frame R2018 DXF mimicking MB-01..MB-04 in Model Space."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()

    frame_w = 21000.0
    frame_h = 14850.0
    pitch_x = frame_w + 2500.0
    windows: List[Tuple[float, float, float, float]] = []

    for idx in range(4):
        x0 = idx * pitch_x
        y0 = 0.0
        windows.append((x0, y0, x0 + frame_w, y0 + frame_h))
        msp.add_lwpolyline(
            [(x0, y0), (x0 + frame_w, y0), (x0 + frame_w, y0 + frame_h), (x0, y0 + frame_h)],
            close=True,
        )
        msp.add_lwpolyline(
            [(x0 + 2000, y0 + 2000), (x0 + 10000, y0 + 2000), (x0 + 10000, y0 + 11000), (x0 + 2000, y0 + 11000)],
            close=True,
        )
        msp.add_mtext(
            f"MB-0{idx + 1} TEST SHEET",
            dxfattribs={"char_height": 600.0, "insert": (x0 + 3000, y0 + 7000)},
        )

    doc.saveas(str(dxf_path))
    return windows


def test_plot_dxf_sheets_to_pdf_fallback_pdfpages(tmp_path: Path) -> None:
    dxf_path = tmp_path / "sample_4sheets.dxf"
    pdf_path = tmp_path / "fallback_4sheets.pdf"
    windows = _create_sample_4sheet_dxf(dxf_path)

    out = plot_dxf_sheets_to_pdf(
        dxf_path=dxf_path,
        pdf_path=pdf_path,
        sheet_windows=windows,
        accoreconsole_path=Path("nonexistent_accoreconsole.exe"),
    )
    assert out is not None
    assert out.is_file()
    raw = out.read_bytes()
    assert raw.startswith(b"%PDF-")
    reader = PdfReader(str(out))
    assert len(reader.pages) == 4


def test_plot_dxf_sheets_to_pdf_primary_autocad_or_auto(tmp_path: Path) -> None:
    dxf_path = tmp_path / "sample_4sheets_primary.dxf"
    pdf_path = tmp_path / "primary_4sheets.pdf"
    windows = _create_sample_4sheet_dxf(dxf_path)

    out = plot_dxf_sheets_to_pdf(
        dxf_path=dxf_path,
        pdf_path=pdf_path,
        sheet_windows=windows,
    )
    assert out is not None
    assert out.is_file()
    raw = out.read_bytes()
    assert raw.startswith(b"%PDF-")
    reader = PdfReader(str(out))
    assert len(reader.pages) == 4
    # Verify A3 Landscape aspect ratio (width > height)
    box = reader.pages[0].mediabox
    assert float(box.width) > float(box.height)
    if find_accoreconsole() is not None:
        # AutoCAD ISO full bleed A3 is ~1190.55 x 841.89 pt
        assert 1150.0 <= float(box.width) <= 1230.0
        assert 810.0 <= float(box.height) <= 880.0


def test_fnb_cli_plan_deploy_and_server_offline(tmp_path: Path) -> None:
    sample_dxf = tmp_path / "site_from_cad.dxf"
    sample_dxf.write_bytes(b"0\nSECTION\n2\nEOF\n")

    opened_files: List[Path] = []

    def fake_opener(p: Path) -> str:
        opened_files.append(p)
        return "mock_com"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/health":
            return httpx.Response(200, json={"status": "ok"})
        if path == "/api/plan" and request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "session_id": "sess_plan_1",
                    "plans": [
                        {
                            "plan": {"plan_id": "PA1_BALANCED", "total_seats": 32},
                            "scorecard": {"score": 94, "overall_flag": "GREEN"},
                            "download_url": "/api/download/sess_plan_1/PLQS_PA1_BALANCED.dxf",
                        }
                    ],
                },
            )
        if path == "/api/deploy" and request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "session_id": "sess_dep_1",
                    "scorecard": {"score": 98, "overall_flag": "GREEN"},
                    "dxf_download_url": "/api/download/sess_dep_1/PLQS_cad_MB01_MB04.dxf",
                    "pdf_download_url": "/api/download/sess_dep_1/PLQS_cad_MB01_MB04.pdf",
                    "boq_download_url": "/api/download/sess_dep_1/PLQS_cad_BOQ.xlsx",
                },
            )
        if path.endswith(".dxf"):
            return httpx.Response(200, content=b"MOCK_DXF_DATA")
        if path.endswith(".pdf"):
            return httpx.Response(200, content=b"%PDF-1.4\nMOCK_PDF")
        if path.endswith(".xlsx"):
            return httpx.Response(200, content=b"PK\x03\x04MOCK_XLSX")
        return httpx.Response(404, json={"detail": "Not found"})

    transport = httpx.MockTransport(handler)
    out_root = tmp_path / "cad_bridge_out"

    # 1. Test `plan` command
    rc_plan = fnb_cli.run_plan(
        dxf_path=sample_dxf,
        output_root=out_root,
        open_cad=True,
        transport=transport,
        opener=fake_opener,
    )
    assert rc_plan == 0
    pa1_file = out_root / "sess_plan_1" / "PLQS_PA1_BALANCED.dxf"
    assert pa1_file.is_file()
    assert opened_files[-1] == pa1_file

    # 2. Test `deploy` command
    rc_dep = fnb_cli.run_deploy(
        dxf_path=sample_dxf,
        output_root=out_root,
        open_cad=True,
        transport=transport,
        opener=fake_opener,
    )
    assert rc_dep == 0
    dep_dir = out_root / "sess_dep_1"
    assert (dep_dir / "PLQS_cad_MB01_MB04.dxf").is_file()
    assert (dep_dir / "PLQS_cad_MB01_MB04.pdf").read_bytes().startswith(b"%PDF-")
    assert (dep_dir / "PLQS_cad_BOQ.xlsx").is_file()
    assert opened_files[-1] == dep_dir / "PLQS_cad_MB01_MB04.dxf"

    # 3. Test server offline returns exit code 1 cleanly
    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    offline_transport = httpx.MockTransport(offline_handler)
    assert fnb_cli.run_plan(dxf_path=sample_dxf, output_root=out_root, transport=offline_transport) == 1
    assert fnb_cli.run_deploy(dxf_path=sample_dxf, output_root=out_root, transport=offline_transport) == 1
