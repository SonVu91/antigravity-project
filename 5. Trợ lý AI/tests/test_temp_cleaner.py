"""Tests for strict-whitelist C: temp cleaner and CloudWorkerAgent clean_temp dispatch."""
from __future__ import annotations

import os
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from worker.cloud_worker import CloudWorkerAgent
from worker.temp_cleaner import (
    WhitelistTarget,
    clean_whitelisted_temp_dirs,
    is_path_strictly_allowed,
)


def test_clean_temp_deletes_old_files_and_protects_recent_autoback_and_locked(tmp_path, monkeypatch):
    user_temp = tmp_path / "LocalAppData" / "Temp"
    win_temp = tmp_path / "WindowsTemp"
    su_temp = tmp_path / "LocalAppData" / "SketchUp" / "SketchUp 2023" / "SketchUp" / "working"
    max_autoback = tmp_path / "LocalAppData" / "Autodesk" / "3dsMax" / "2023" / "ENU" / "autoback"

    user_temp.mkdir(parents=True)
    win_temp.mkdir(parents=True)
    su_temp.mkdir(parents=True)
    max_autoback.mkdir(parents=True)

    now = time.time()
    old_mtime = now - 48 * 3600  # 48h ago (> 24h)
    recent_mtime = now - 2 * 3600  # 2h ago (< 24h)

    old_file = user_temp / "old_installer.tmp"
    old_file.write_bytes(b"A" * 2048)
    os.utime(old_file, (old_mtime, old_mtime))

    locked_file = win_temp / "in_use.log"
    locked_file.write_bytes(b"B" * 1024)
    os.utime(locked_file, (old_mtime, old_mtime))

    recent_file = user_temp / "fresh_render.tmp"
    recent_file.write_bytes(b"C" * 512)
    os.utime(recent_file, (recent_mtime, recent_mtime))

    autoback_inside = su_temp / "AutoSave_Villa.skp"
    autoback_inside.write_bytes(b"D" * 4096)
    os.utime(autoback_inside, (old_mtime, old_mtime))

    max_auto_file = max_autoback / "AutoBackup01.max"
    max_auto_file.write_bytes(b"E" * 4096)
    os.utime(max_auto_file, (old_mtime, old_mtime))

    # Simulate OS file lock on locked_file
    orig_unlink = Path.unlink

    def _mock_unlink(self: Path, missing_ok: bool = False):
        if self.name == "in_use.log":
            raise PermissionError("File is locked by another process")
        return orig_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", _mock_unlink)

    targets = [
        WhitelistTarget("User Temp", user_temp),
        WhitelistTarget("Windows Temp", win_temp),
        WhitelistTarget("SketchUp working", su_temp),
    ]
    res = clean_whitelisted_temp_dirs(targets=targets, min_age_hours=24.0, now_ts=now)

    assert res["ok"] is True
    assert res["deleted_files"] == 1
    assert res["freed_bytes"] == 2048
    assert res["skipped_locked"] == 1
    assert res["skipped_recent"] == 1
    assert res["skipped_protected"] >= 1
    assert not old_file.exists()
    assert locked_file.exists()
    assert recent_file.exists()
    assert autoback_inside.exists()
    assert max_auto_file.exists()
    assert "DỌN DẸP FILE TẠM Ổ C AN TOÀN" in res["summary"]


def test_is_path_strictly_allowed_blocks_d_2026_and_escape(tmp_path):
    allowed = tmp_path / "Temp"
    allowed.mkdir()
    assert is_path_strictly_allowed(Path(r"D:\2026\DuAn\test.tmp"), allowed) is False
    assert is_path_strictly_allowed(tmp_path / "outside.tmp", allowed) is False
    assert is_path_strictly_allowed(allowed / ".env", allowed) is False
    assert is_path_strictly_allowed(allowed / "normal.tmp", allowed) is True


@pytest.mark.asyncio
async def test_cloud_worker_executes_clean_temp_job(monkeypatch):
    orch = MagicMock()
    worker = CloudWorkerAgent(
        orchestrator=orch,
        cloud_url="https://lan-cloud.vercel.app",
        worker_id="PC-CONG-TY",
        auth_token="secret-token",
    )

    monkeypatch.setattr(
        "worker.cloud_worker.clean_whitelisted_temp_dirs",
        lambda: {
            "ok": True,
            "freed_bytes": 10 * 1024 * 1024,
            "freed_mb": 10.0,
            "deleted_files": 42,
            "skipped_locked": 3,
            "summary": "🧹 Đã giải phóng 10.00 MB (42 file).",
        },
    )

    outcome = await worker.execute_job_with_self_healing(
        {
            "id": "job_clean_1",
            "jobType": "clean_temp",
            "title": "Dọn dẹp file rác ổ C",
            "payload": {"instruction": "Dọn file tạm trên PC-CONG-TY"},
        }
    )

    assert outcome["ok"] is True
    assert "10.00 MB" in outcome["summary"]
    assert outcome["result"]["raw"]["deleted_files"] == 42
