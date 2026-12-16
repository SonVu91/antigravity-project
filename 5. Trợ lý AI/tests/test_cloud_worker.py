"""Unit tests for Outbound PC Worker (CloudWorkerAgent) & RUN_MODE=worker."""
from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from main import get_run_mode
from worker.cloud_worker import CloudWorkerAgent


class _DummyMemory:
    def list_skp_catalog(self, limit: int = 100):
        return [
            {
                "project_name": "Nha_Anh_Minh",
                "file_path": r"D:\2026\Nha_Anh_Minh\tu_bep.skp",
                "deep_learned": True,
                "category": "kitchen_cabinet",
            }
        ]


class _DummyOrchestrator:
    def __init__(self, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.calls: list[str] = []
        self.memory = _DummyMemory()
        self.router = MagicMock()
        self.router.get_runtime_status = AsyncMock(
            return_value={
                "gpu": {"name": "GTX 1060 3GB", "vram_total_gb": 3.0},
                "active_route": "cloud",
            }
        )
        self.bridges = MagicMock()
        self.bridges.status_all = AsyncMock(
            return_value={
                "autocad": {"ok": True},
                "sketchup": {"ok": True},
                "3dsmax": {"ok": False},
            }
        )

    async def handle_message(self, text: str, source: str = "manual_input"):
        self.calls.append(text)
        if len(self.calls) <= self.fail_times:
            raise RuntimeError(f"Transient 3D bridge error #{len(self.calls)}")
        return {"ok": True, "reply": f"Đã thực thi thành công lần {len(self.calls)}"}


@pytest.mark.asyncio
async def test_cloud_worker_self_healing_recovers_on_retry():
    orch = _DummyOrchestrator(fail_times=1)
    worker = CloudWorkerAgent(
        orchestrator=orch,
        cloud_url="https://lan-cloud.vercel.app",
        worker_id="PC-CONG-TY",
        auth_token="secret-token",
    )

    outcome = await worker.execute_job_with_self_healing(
        {
            "id": "job_test_1",
            "jobType": "build_3d",
            "title": "Dựng tủ bếp",
            "payload": {"instruction": "Dựng khối tủ bếp 2400x600x810"},
        },
        max_attempts=3,
    )

    assert outcome["ok"] is True
    assert outcome["result"]["attempts"] == 2
    assert "TỰ SỬA LỖI VÒNG 2/3" in orch.calls[1]


@pytest.mark.asyncio
async def test_cloud_worker_stops_cleanly_after_max_self_healing_attempts():
    orch = _DummyOrchestrator(fail_times=5)
    worker = CloudWorkerAgent(
        orchestrator=orch,
        cloud_url="https://lan-cloud.vercel.app",
        worker_id="PC-O-NHA",
        auth_token="secret-token",
    )

    outcome = await worker.execute_job_with_self_healing(
        {
            "id": "job_test_2",
            "jobType": "build_3d",
            "title": "Dựng tủ áo",
            "payload": {"instruction": "Dựng tủ áo kịch trần"},
        },
        max_attempts=2,
    )

    assert outcome["ok"] is False
    assert "Đã tự thử sửa 2 vòng" in outcome["errorText"]


@pytest.mark.asyncio
async def test_cloud_worker_collects_capabilities_and_status_job():
    orch = _DummyOrchestrator()
    worker = CloudWorkerAgent(
        orchestrator=orch,
        cloud_url="https://lan-cloud.vercel.app",
        worker_id="PC-CONG-TY",
        auth_token="secret-token",
    )
    res = await worker.execute_job_with_self_healing({"id": "job_st", "jobType": "status_check", "title": "Check"})
    assert res["ok"] is True
    assert res["result"]["sketchup_online"] is True
    assert res["result"]["max_online"] is False


def test_get_run_mode_honors_env(monkeypatch):
    monkeypatch.setenv("RUN_MODE", "worker")
    assert get_run_mode() == "worker"
    monkeypatch.setenv("RUN_MODE", "local")
    assert get_run_mode() == "local"
    assert os.getenv("RUN_MODE") == "local"


@pytest.mark.asyncio
async def test_cloud_worker_dispatches_shop_drawing_and_uploads_artifacts(tmp_path, monkeypatch):
    sample_png = tmp_path / "mau1_test.png"
    sample_pdf = tmp_path / "mau1_test.pdf"
    sample_png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    sample_pdf.write_bytes(b"%PDF-1.4 fake")

    orch = _DummyOrchestrator()
    orch.prepare_shop_drawing = AsyncMock(
        return_value={
            "ok": True,
            "summary": "Đã xuất Mẫu 1 tủ bếp 4000mm",
            "png_path": str(sample_png),
            "pdf_path": str(sample_pdf),
        }
    )

    worker = CloudWorkerAgent(
        orchestrator=orch,
        cloud_url="https://lan-cloud.vercel.app",
        worker_id="PC-CONG-TY",
        auth_token="secret-token",
    )

    uploaded: list[str] = []

    async def _fake_send(chat_id: str, artifact_paths, caption: str = "", client=None):
        assert chat_id == "859011803"
        names = [p.name for p in artifact_paths]
        uploaded.extend(names)
        return names

    monkeypatch.setattr(worker, "send_telegram_artifacts", _fake_send)

    outcome = await worker.execute_job_with_self_healing(
        {
            "id": "job_shop_1",
            "jobType": "shop_drawing",
            "title": "Vẽ tủ bếp 4000mm",
            "requestedByChatId": "859011803",
            "payload": {"instruction": "Vẽ tủ bếp chữ I 4000mm"},
        }
    )

    assert outcome["ok"] is True
    assert orch.prepare_shop_drawing.await_count == 1
    assert uploaded == ["mau1_test.png", "mau1_test.pdf"]
    assert outcome["result"]["sent_artifacts"] == ["mau1_test.png", "mau1_test.pdf"]
    assert "mau1_test.png" in outcome["summary"]


@pytest.mark.asyncio
async def test_cloud_worker_collects_active_autopilot_task():
    orch = _DummyOrchestrator()
    orch.is_template_queue_running = MagicMock(return_value=True)
    worker = CloudWorkerAgent(
        orchestrator=orch,
        cloud_url="https://lan-cloud.vercel.app",
        worker_id="PC-CONG-TY",
        auth_token="secret-token",
    )
    caps = await worker.collect_capabilities()
    assert caps["autopilot_task"] == "golden_template_training"
