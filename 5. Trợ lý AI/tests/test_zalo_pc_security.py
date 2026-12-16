"""Security verification tests for Hardened Zalo.exe Listener & AES-256-GCM Handoff Crypto."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from scripts.handoff_crypto import decrypt_text, encrypt_text
from worker.zalo_pc_listener import (
    ZaloPcListener,
    ZaloPcSnapshotItem,
    is_allowed_zalo_process,
    matches_zalo_pc_whitelist,
    parse_zalo_pc_whitelist,
    parse_zalo_ui_texts_to_items,
)


def test_invariant_1_strict_zalo_exe_process_isolation():
    assert is_allowed_zalo_process(r"C:\Users\Admin36\AppData\Local\Programs\Zalo\Zalo.exe") is True
    assert is_allowed_zalo_process("zalo.exe") is True
    assert is_allowed_zalo_process("ZALO.EXE") is True

    # Must strictly reject every other process
    for bad in [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Windows\explorer.exe",
        r"C:\Program Files\1Password\1Password.exe",
        r"C:\Temp\zalo_fake.exe",
        r"C:\Temp\Zalo.exe.bak",
        "",
    ]:
        assert is_allowed_zalo_process(bad) is False


def test_invariant_2_strict_whitelist_3s_and_3s_decor():
    wl = parse_zalo_pc_whitelist("")
    assert wl == ["3s", "3s decor"]

    assert matches_zalo_pc_whitelist("Nhóm 3S Decor - Phòng Thiết Kế", wl) is True
    assert matches_zalo_pc_whitelist("3s - Xưởng Sản Xuất", wl) is True
    assert matches_zalo_pc_whitelist("3S Nội Thất", wl) is True

    # Non-whitelisted chats MUST be rejected locally at PC edge
    assert matches_zalo_pc_whitelist("Nhóm Gia Đình", wl) is False
    assert matches_zalo_pc_whitelist("Vietcombank", wl) is False
    assert matches_zalo_pc_whitelist("Anh Hùng Bạn Cấp 3", wl) is False


def test_parse_zalo_ui_texts_only_extracts_whitelisted_groups():
    wl = ["3s", "3s decor"]
    raw_ui = [
        "Vietcombank",
        "Ma OTP 123456",
        "Nhóm Gia Đình",
        "Tối nay ăn gì",
        "Nhóm 3S Decor - Công Trình",
        "10:45",
        "Anh Sơn kiểm tra bản vẽ tủ bếp gấp nhé",
        "Bạn: Ok em",
    ]
    items = parse_zalo_ui_texts_to_items(raw_ui, wl)
    assert len(items) == 1
    assert items[0].chat_title == "Nhóm 3S Decor - Công Trình"
    assert "tủ bếp gấp" in items[0].content


@pytest.mark.asyncio
async def test_listener_never_sends_non_whitelisted_items_over_network():
    listener = ZaloPcListener(
        cloud_url="https://lan-cloud-orchestrator.vercel.app",
        ingest_token="lan_zalo_test_token",
        whitelist=["3s", "3s decor"],
        enabled=True,
    )
    mock_client = MagicMock()
    mock_res = MagicMock(status_code=200)
    mock_client.post = AsyncMock(return_value=mock_res)

    candidates = [
        ZaloPcSnapshotItem(chat_title="Vietcombank", content="OTP 999888"),
        ZaloPcSnapshotItem(chat_title="Nhóm Gia Đình", content="Chiều đi đón con"),
        ZaloPcSnapshotItem(chat_title="3S Decor - Dự Án A", content="Khách chốt tủ áo kịch trần rồi anh"),
    ]
    forwarded = await listener.scan_and_forward_once(client=mock_client, override_items=candidates)
    assert forwarded == 1
    assert mock_client.post.call_count == 1
    sent_payload = mock_client.post.call_args.kwargs["json"]
    assert sent_payload["source"] == "zalo_pc"
    assert sent_payload["chatTitle"] == "3S Decor - Dự Án A"


def test_invariant_3_aes_256_gcm_handoff_encryption_and_tamper_rejection():
    secret_env = "ZALO_INGEST_TOKEN=lan_zalo_super_secret_token_999\nWORKER_AUTH_TOKEN=worker_secret_123\n"
    passphrase = "Lan247-TESTPASS"

    encrypted = encrypt_text(secret_env, passphrase)
    # Plaintext token must NEVER appear in encrypted file
    assert "lan_zalo_super_secret_token_999" not in encrypted
    assert "worker_secret_123" not in encrypted

    envelope = json.loads(encrypted)
    assert envelope["alg"] == "AES-256-GCM"
    assert envelope["iter"] >= 200_000

    # Valid passphrase decrypts cleanly
    assert decrypt_text(encrypted, passphrase) == secret_env

    # Wrong passphrase MUST fail
    with pytest.raises(ValueError, match="Sai mật khẩu"):
        decrypt_text(encrypted, "WrongPassword123")

    # Tampered ciphertext MUST fail authentication tag
    envelope["ct"] = envelope["ct"][:-4] + ("AAAA" if not envelope["ct"].endswith("AAAA") else "BBBB")
    with pytest.raises(ValueError):
        decrypt_text(json.dumps(envelope), passphrase)
