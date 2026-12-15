"""Tests for Asset Indexer, Portfolio Learner (CAD + .skp + .max + Renders), Zalo Triage & FastAPI."""
from __future__ import annotations

from pathlib import Path

import ezdxf
from fastapi.testclient import TestClient

from agents.asset_indexer import AssetIndexer
from agents.portfolio_learner import PortfolioLearner
from agents.zalo_watcher import heuristic_triage
from main import app
from memory.db import MemoryStore


def test_asset_indexer_and_proxy_matching(tmp_path: Path):
    lib = tmp_path / "MaxLibrary"
    (lib / "Sofa").mkdir(parents=True)
    (lib / "Sofa" / "modern_curved_sofa.max").write_bytes(b"fake_max")
    (lib / "Sofa" / "modern_curved_sofa.jpg").write_bytes(b"fake_jpg")
    (lib / "Sofa" / "autoback_01.max").write_bytes(b"trash")

    mem = MemoryStore(tmp_path / "test.db")
    indexer = AssetIndexer(mem)
    res = indexer.scan_directory(lib)
    assert res["ok"] is True
    assert res["indexed"] == 1  # autoback skipped

    matches = indexer.match_proxies(["PROXY__sofa__modern_curved__2400x900x800"])
    assert len(matches) == 1
    assert matches[0]["matched_name"] == "modern_curved_sofa"


def test_portfolio_learner_tier1_filters_trash_and_learns_dxf_skp_max(tmp_path: Path):
    archive = tmp_path / "CongTrinhCu"
    prj = archive / "2025_Vinhomes_AnhA"
    (prj / "CAD").mkdir(parents=True)
    (prj / "3D").mkdir(parents=True)
    (prj / "Render").mkdir(parents=True)

    # Create real DXF
    doc = ezdxf.new("R2018")
    doc.modelspace().add_line((0, 0), (4000, 0), dxfattribs={"layer": "WALL"})
    doc.saveas(str(prj / "CAD" / "mat_bang_final.dxf"))

    # Create .skp + trash .skb, .max + trash autoback, and render jpg
    (prj / "3D" / "phong_khach.skp").write_bytes(b"skp")
    (prj / "3D" / "phong_khach.skb").write_bytes(b"backup")
    (prj / "3D" / "render_final.max").write_bytes(b"max")
    (prj / "3D" / "autoback_01.max").write_bytes(b"trash")
    (prj / "Render" / "view_01.jpg").write_bytes(b"jpg")

    mem = MemoryStore(tmp_path / "test.db")
    dna_file = tmp_path / "personal_style_dna.json"
    learner = PortfolioLearner(mem, dna_path=dna_file)
    res = learner.run_tier1_scan(archive)

    assert res["ok"] is True
    assert res["projects_discovered"] == 1
    cases = mem.list_portfolio_cases()
    assert len(cases) == 1
    assert len(cases[0]["skp_files"]) == 1  # .skb excluded
    assert len(cases[0]["max_files"]) == 1  # autoback excluded
    assert cases[0]["tier1_status"] == "done"
    assert dna_file.exists()


def test_zalo_heuristic_3way_triage():
    t1 = heuristic_triage("Thứ 5 này hạn giao file phối cảnh phòng khách anh Hùng nhé")
    assert t1.category == "TASK"

    t2 = heuristic_triage("Ghi chú vật liệu: dùng ván An Cường MS 388 EV và đá Vicostone BQ8660")
    assert t2.category == "NOTE"
    assert len(t2.material_codes) >= 2

    t3 = heuristic_triage("Dựng tủ bếp chữ I dài 3200mm sâu 600mm cao 820mm phong cách hiện đại")
    assert t3.category == "DESIGN_BRIEF"


def test_fastapi_endpoints_live():
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["ok"] is True

        r_status = client.get("/status")
        assert r_status.status_code == 200
        body = r_status.json()
        assert "llm" in body and "bridges" in body

        r_triage = client.post("/triage", json={"text": "Ghi chú mã gỗ An Cường MS 388 EV cho tủ áo"})
        assert r_triage.status_code == 200
        assert r_triage.json()["triage"]["category"] == "NOTE"
