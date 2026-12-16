"""End-to-end tests for 3-Bot Golden Template Training (MỘC-MAI-LAN),
Mẫu 1 & Mẫu 2 Vector SVG Rendering, Category Registry, and Stateful Design Sessions (v1->v2->Lock).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agents.llm_router import UnifiedLLMRouter
from agents.orchestrator import Orchestrator
from agents.shop_drawing import (
    audit_shop_drawing_engineering,
    build_default_kitchen_4000_spec,
    render_concept_zoning_sheet,
    render_shop_drawing_sheet,
    verify_shop_drawing_math,
)
from memory.db import MemoryStore


def _make_offline_orchestrator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Orchestrator:
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path / "mem"))
    mem = MemoryStore(db_path=tmp_path / "mem" / "sqlite" / "ops_tasks.db")
    router = UnifiedLLMRouter()
    monkeypatch.setattr(router, "has_valid_cloud_key", lambda: False)

    async def _no_ollama() -> bool:
        return False

    monkeypatch.setattr(router, "is_ollama_online", _no_ollama)
    return Orchestrator(memory=mem, router=router)


def test_mau1_and_mau2_vector_rendering_and_engineering_audit(tmp_path: Path):
    spec = build_default_kitchen_4000_spec(4000.0, 2800.0)
    audit = audit_shop_drawing_engineering(spec)
    assert audit["ok"] is True
    assert audit["score"] == 100
    assert audit["math"]["prep_zone_mm"] == 1050.0

    m1 = render_shop_drawing_sheet(
        spec,
        png_path=tmp_path / "m1.png",
        pdf_path=tmp_path / "m1.pdf",
        save_html_path=tmp_path / "m1.html",
    )
    m2 = render_concept_zoning_sheet(
        spec,
        png_path=tmp_path / "m2.png",
        pdf_path=tmp_path / "m2.pdf",
        save_html_path=tmp_path / "m2.html",
    )
    assert Path(m1["png_path"]).exists() and Path(m1["png_path"]).stat().st_size > 20_000
    assert Path(m1["pdf_path"]).exists() and Path(m1["pdf_path"]).stat().st_size > 10_000
    assert Path(m2["png_path"]).exists() and Path(m2["png_path"]).stat().st_size > 20_000
    assert Path(m2["pdf_path"]).exists() and Path(m2["pdf_path"]).stat().st_size > 10_000
    assert "CHÚ THÍCH PHỤ KIỆN" in Path(m1["html_path"]).read_text(encoding="utf-8")
    assert "CHÚ THÍCH PHỤ KIỆN TỪNG KHOANG" in Path(m2["html_path"]).read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_three_bot_template_training_lock_and_stateful_session_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    orch = _make_offline_orchestrator(tmp_path, monkeypatch)
    progress_events: list[str] = []

    async def _on_prog(msg: str) -> None:
        progress_events.append(msg)

    # 1. Phase A: 3-Bot MỘC -> MAI -> LAN Golden Template Training
    train_res = await orch.train_golden_template(
        category="kitchen_cabinet",
        user_brief="Luyện kiểu mẫu tủ bếp 4000x2800 chuẩn Ảnh 1 & Ảnh 2",
        max_rounds=4,
        min_rounds=2,
        on_progress=_on_prog,
    )
    assert train_res["ok"] is True
    assert train_res["lan_approved"] is True
    assert train_res["lan_score"] >= 95
    assert train_res["rounds_used"] >= 2  # LAN enforces strict review past Round 1
    assert len(progress_events) >= 2
    assert Path(train_res["mau1_png_path"]).exists()
    assert Path(train_res["mau1_pdf_path"]).exists()
    assert Path(train_res["mau2_png_path"]).exists()
    assert Path(train_res["lessons_md_path"]).exists()

    # Pending Boss approval before lock
    tid = train_res["template_id"]
    pending = orch.memory.get_golden_template(tid)
    assert pending is not None and pending["status"] == "pending_boss_approval"
    assert len(pending["training_log"]) == train_res["rounds_used"]

    # 2. Boss locks the Golden Template
    lock_res = orch.lock_golden_template(tid, boss_note="Chuẩn đẹp, khóa làm mẫu gốc")
    assert lock_res["ok"] is True
    assert lock_res["playbook_id"] > 0
    assert lock_res["rule_id"] > 0
    locked = orch.memory.get_locked_golden_template("kitchen_cabinet")
    assert locked is not None and locked["template_id"] == tid and locked["status"] == "locked"

    # 3. Phase B: Start Stateful Design Session (v1 -> Mẫu 2) using locked template
    s1 = await orch.start_design_session("lên phương án tủ bếp dài 3m6 cao 2m7", chat_id="chat_boss")
    assert s1["ok"] is True
    assert s1["version"] == 1
    assert s1["template_id"] == tid
    assert s1["spec"]["overall_width_mm"] == 3600.0
    assert s1["spec"]["overall_height_mm"] == 2700.0
    assert s1["audit"]["ok"] is True
    assert Path(s1["mau2_png_path"]).exists()

    # 4. Revise Session naturally (v2 -> Mẫu 2)
    sid = s1["session_id"]
    s2 = await orch.revise_design_session(sid, "bỏ thùng gạo, thêm máy rửa bát, hạ tủ trên 800")
    assert s2["ok"] is True
    assert s2["version"] == 2
    assert s2["spec"]["upper_height_mm"] == 800.0
    assert any(m["module_type"] == "dishwasher" for m in s2["spec"]["modules"])
    assert not any(m["module_type"] == "rice" for m in s2["spec"]["modules"])
    # Exact math must remain 3600mm after adding dishwasher & removing rice bin
    assert sum(m["width_mm"] for m in s2["spec"]["modules"]) == pytest.approx(3600.0, abs=1.0)
    assert Path(s2["mau2_png_path"]).exists()

    # 5. Boss approves session -> Auto-renders full Mẫu 1 (PNG + Vector PDF) + stages SketchUp 3D
    fin = orch.approve_design_session(sid)
    assert fin["ok"] is True
    assert fin["math"]["ok"] is True
    assert Path(fin["mau1_png_path"]).exists()
    assert Path(fin["mau1_pdf_path"]).exists()
    assert orch.memory.get_approval(fin["approval_id"]) is not None
    assert orch.memory.get_design_session(sid)["status"] == "approved"
    assert len(fin["learned_edits"]) == 1
    assert Path(fin["bom_csv_path"]).exists()
    assert fin["bom"]["totals"]["sheets_18mm"] >= 1
    assert fin["bom"]["estimate_vnd"]["grand_total_vnd"] > 0


def test_all_five_categories_multi_wall_kitchens_and_bom_cutlist(tmp_path: Path):
    from agents.bom_cutlist import export_bom_csv, format_bom_telegram_summary, generate_bom_and_cutlist
    from agents.category_specs import CORE_TEMPLATE_CATEGORIES, build_default_spec_for_category

    # 1. All 5 core categories pass math + engineering audit + BOM generation
    for cat, _label in CORE_TEMPLATE_CATEGORIES:
        spec = build_default_spec_for_category(cat)
        aud = audit_shop_drawing_engineering(spec)
        assert aud["ok"] is True, f"{cat} failed audit: {aud['errors']}"
        assert aud["score"] >= 95, f"{cat} low score: {aud}"
        bom = generate_bom_and_cutlist(spec)
        assert bom["panel_count"] > 0
        assert bom["totals"]["sheets_18mm"] >= 1
        assert bom["estimate_vnd"]["grand_total_vnd"] > 0
        csv_file = export_bom_csv(bom, tmp_path / f"{cat}_bom.csv")
        assert Path(csv_file).exists()
        content = Path(csv_file).read_text(encoding="utf-8-sig")
        assert "BẢNG CẮT VÁN CNC" in content
        assert "TỔNG DỰ TOÁN SƠ BỘ" in content
        assert "BÓC TÁCH CNC" in format_bom_telegram_summary(bom)

    # 2. Multi-wall L, U, and L+Island kitchens verify per-wing math & render cleanly
    for shape in ("L", "U", "L_island"):
        kspec = build_default_spec_for_category("kitchen_cabinet", layout_shape=shape)
        mres = verify_shop_drawing_math(kspec)
        assert mres["ok"] is True, f"Shape {shape} math failed: {mres['errors']}"
        assert len(kspec.wings) >= 2
        out = render_shop_drawing_sheet(kspec, png_path=tmp_path / f"kitchen_{shape}.png")
        assert Path(out["png_path"]).exists() and Path(out["png_path"]).stat().st_size > 20_000


@pytest.mark.asyncio
async def test_lan_batch_lock_and_web_templates_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    orch = _make_offline_orchestrator(tmp_path, monkeypatch)

    # Train 2 distinct categories sequentially (simulating LAN queue)
    r1 = await orch.train_golden_template(category="wardrobe", max_rounds=2, min_rounds=2)
    r2 = await orch.train_golden_template(category="tv_console", max_rounds=2, min_rounds=2)
    assert r1["ok"] and r2["ok"]

    missing = [c for c, _ in orch.template_trainer.get_missing_core_categories()]
    assert "wardrobe" not in missing and "tv_console" not in missing
    assert "kitchen_cabinet" in missing and "wall_panel" in missing and "study_desk" in missing

    # Batch lock all pending templates in one click
    batch = orch.lock_all_pending_templates(boss_note="Batch test")
    assert batch["locked_count"] == 2
    assert orch.memory.get_locked_golden_template("wardrobe") is not None
    assert orch.memory.get_locked_golden_template("tv_console") is not None

    # Starting a kitchen L+Island session detects layout_shape automatically
    ds = await orch.start_design_session("lên phương án tủ bếp chữ L có đảo bếp", chat_id="boss_l")
    assert ds["ok"] is True
    assert ds["spec"]["layout_shape"] == "L_island"
    assert len(ds["spec"]["wings"]) == 3

