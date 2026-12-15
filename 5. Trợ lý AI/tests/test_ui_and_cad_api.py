"""Tests for Local Web Control Panel (/ui) and /cad/parse endpoint."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from main import app


def test_local_web_ui_renders():
    with TestClient(app) as client:
        r = client.get("/ui")
        assert r.status_code == 200
        assert "Antigravity Interior AI Ecosystem" in r.text


def test_cad_parse_endpoint_on_sample_dxf():
    with TestClient(app) as client:
        r = client.post(
            "/cad/parse",
            json={
                "cad_file_path": "samples/sample_living_room.dxf",
                "project_id": "PRJ_SAMPLE",
                "ceiling_height_mm": 2700.0,
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert len(body["layout"]["walls"]) == 4
        assert len(body["layout"]["items"]) == 2
        assert Path(body["blueprint_image_path"]).exists()
