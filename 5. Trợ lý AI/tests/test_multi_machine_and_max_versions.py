"""Tests for 3ds Max 2021-2026 multi-version compatibility & multi-machine handover."""
from __future__ import annotations

import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents.portfolio_learner import find_max_batch_exe
from agents.telegram_bot import get_machine_name
from bridges.max_startup import ai_bridge as max_bridge
from memory.db import MemoryStore, get_default_db_path, get_memory_root, get_standards_docs_dir


def test_parse_max_release_label_all_versions():
    assert max_bridge.parse_max_release_label((23000, 62, 0)) == "3ds Max 2021"
    assert max_bridge.parse_max_release_label((24000, 62, 0)) == "3ds Max 2022"
    assert max_bridge.parse_max_release_label((25000, 62, 0)) == "3ds Max 2023"
    assert max_bridge.parse_max_release_label((26000, 62, 0)) == "3ds Max 2024"
    assert max_bridge.parse_max_release_label((27000, 62, 0)) == "3ds Max 2025"
    assert max_bridge.parse_max_release_label((28000, 62, 0)) == "3ds Max 2026"
    assert max_bridge.parse_max_release_label("unknown") == "3ds Max"


def test_corona_material_class_fallback_chain(monkeypatch):
    # Corona 7-12+: prefers CoronaPhysicalMtl
    monkeypatch.setattr(max_bridge, "rt", SimpleNamespace(CoronaPhysicalMtl=object(), CoronaMtl=object()))
    cls_name, ctor = max_bridge._corona_material_class()
    assert cls_name == "CoronaPhysicalMtl"
    assert ctor is not None

    # Corona 6 or legacy: falls back to CoronaLegacyMtl -> CoronaMtl
    monkeypatch.setattr(max_bridge, "rt", SimpleNamespace(CoronaLegacyMtl=object()))
    cls_name, _ = max_bridge._corona_material_class()
    assert cls_name == "CoronaLegacyMtl"

    monkeypatch.setattr(max_bridge, "rt", SimpleNamespace(CoronaMtl=object()))
    cls_name, _ = max_bridge._corona_material_class()
    assert cls_name == "CoronaMtl"

    # No Corona installed
    monkeypatch.setattr(max_bridge, "rt", SimpleNamespace())
    cls_name, ctor = max_bridge._corona_material_class()
    assert cls_name == ""
    assert ctor is None


def test_start_bridge_graceful_on_port_in_use(monkeypatch):
    monkeypatch.setattr(max_bridge, "_SERVER", None)
    monkeypatch.setattr(max_bridge, "_TIMER", None)
    # Occupy an ephemeral localhost port to simulate primary 3ds Max window
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    busy_port = sock.getsockname()[1]
    try:
        started = max_bridge.start_bridge(port=busy_port)
        assert started is False
        assert max_bridge._SERVER is None
    finally:
        sock.close()


def test_find_max_batch_exe_picks_newest_version(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("MAX_BATCH_EXE_PATH", raising=False)
    for year in (2022, 2025, 2023):
        exe = tmp_path / f"3ds Max {year}" / "3dsmaxbatch.exe"
        exe.parent.mkdir(parents=True)
        exe.write_text("stub", encoding="utf-8")

    found = find_max_batch_exe(search_roots=[tmp_path])
    assert found == tmp_path / "3ds Max 2025" / "3dsmaxbatch.exe"

    # Explicit env override takes precedence
    custom = tmp_path / "3ds Max 2022" / "3dsmaxbatch.exe"
    monkeypatch.setenv("MAX_BATCH_EXE_PATH", str(custom))
    assert find_max_batch_exe(search_roots=[tmp_path]) == custom


def test_memory_dir_env_override(tmp_path: Path, monkeypatch):
    cloud_mem = tmp_path / "GoogleDrive" / "AntigravityMemory"
    monkeypatch.setenv("MEMORY_DIR", str(cloud_mem))

    assert get_memory_root() == cloud_mem.resolve()
    assert get_default_db_path() == cloud_mem.resolve() / "sqlite" / "ops_tasks.db"
    assert get_standards_docs_dir() == cloud_mem.resolve() / "standards_docs"

    store = MemoryStore()
    assert store.db_path == cloud_mem.resolve() / "sqlite" / "ops_tasks.db"
    assert store.db_path.exists()


def test_get_machine_name(monkeypatch):
    monkeypatch.setenv("MACHINE_NAME", "PC-O-NHA")
    assert get_machine_name() == "PC-O-NHA"

    monkeypatch.delenv("MACHINE_NAME", raising=False)
    assert get_machine_name() == socket.gethostname()
