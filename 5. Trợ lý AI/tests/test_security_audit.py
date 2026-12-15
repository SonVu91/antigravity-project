"""Security Audit Regression Tests for Antigravity Interior AI Ecosystem."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agents.orchestrator import Orchestrator
from agents.telegram_bot import InteriorTelegramBot
from main import app
from skills.registry import SkillRegistry, scan_skill_security


def test_telegram_bot_is_fail_closed_when_allowed_ids_empty(monkeypatch):
    monkeypatch.delenv("TELEGRAM_ALLOWED_USER_IDS", raising=False)
    bot = InteriorTelegramBot(Orchestrator())
    fake_update = SimpleNamespace(
        effective_user=SimpleNamespace(id=999999),
        effective_chat=SimpleNamespace(id=999999),
    )
    assert bot._is_authorized(fake_update) is False

    bot.allowed_ids = {123456}
    assert bot._is_authorized(fake_update) is False
    ok_update = SimpleNamespace(effective_user=SimpleNamespace(id=123456), effective_chat=SimpleNamespace(id=123456))
    assert bot._is_authorized(ok_update) is True


def test_skill_registry_blocks_path_traversal(tmp_path: Path):
    reg = SkillRegistry(tmp_path / "custom")
    for bad_name in ("../agents", "..\\..", "bad/name", "UPPERCASE", "a"):
        with pytest.raises(ValueError):
            reg.delete_skill(bad_name)
        with pytest.raises(ValueError):
            reg.get_skill_code(bad_name)


def test_security_scanner_blocks_sandbox_escapes():
    assert scan_skill_security("import importlib\nimportlib.import_module('os')", "python_tool")
    assert scan_skill_security("def run(p): return getattr(p, '__class__')", "python_tool")
    assert scan_skill_security("import os\ndef run(p): return os.environ['SECRET']", "python_tool")
    assert scan_skill_security("puts ENV['BRIDGE_AUTH_TOKEN']", "sketchup_ruby")


def test_fastapi_api_token_and_system_dir_guard(monkeypatch):
    monkeypatch.setenv("APP_API_TOKEN", "super_secret_test_token")
    with TestClient(app) as client:
        # /health remains accessible
        assert client.get("/health").status_code == 200
        # /status without token -> 401
        assert client.get("/status").status_code == 401
        # /status with valid token -> 200
        assert client.get("/status", headers={"X-API-Token": "super_secret_test_token"}).status_code == 200
        # Sensitive OS directory scan -> 403
        r_sys = client.post(
            "/assets/scan",
            json={"directory": "C:\\Windows\\System32"},
            headers={"X-API-Token": "super_secret_test_token"},
        )
        assert r_sys.status_code == 403
