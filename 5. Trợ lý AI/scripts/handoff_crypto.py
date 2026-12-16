"""AES-256-GCM + PBKDF2-HMAC-SHA256 encryption utility for Google Drive worker handoff files.

Never stores plaintext tokens on Google Drive or GitHub.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

_AAD = b"antigravity-lan-handoff-v1"
_ITERATIONS = 200_000


def _derive_key(passphrase: str, salt: bytes, iterations: int = _ITERATIONS) -> bytes:
    if not passphrase or len(passphrase.strip()) < 6:
        raise ValueError("Passphrase phải có ít nhất 6 ký tự.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def encrypt_text(plaintext: str, passphrase: str) -> str:
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_key(passphrase, salt)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), _AAD)
    envelope = {
        "v": 1,
        "alg": "AES-256-GCM",
        "kdf": "PBKDF2-HMAC-SHA256",
        "iter": _ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ct": base64.b64encode(ct).decode("ascii"),
    }
    return json.dumps(envelope, indent=2)


def decrypt_text(envelope_json: str, passphrase: str) -> str:
    try:
        envelope = json.loads(envelope_json)
        if envelope.get("v") != 1 or envelope.get("alg") != "AES-256-GCM":
            raise ValueError("Định dạng file mã hóa không hợp lệ.")
        salt = base64.b64decode(envelope["salt"])
        nonce = base64.b64decode(envelope["nonce"])
        ct = base64.b64decode(envelope["ct"])
        iterations = int(envelope.get("iter", _ITERATIONS))
    except Exception as exc:
        raise ValueError(f"File mã hóa bị hỏng hoặc sai định dạng: {exc}") from exc

    key = _derive_key(passphrase, salt, iterations=iterations)
    try:
        pt = AESGCM(key).decrypt(nonce, ct, _AAD)
    except InvalidTag as exc:
        raise ValueError("Sai mật khẩu giải mã hoặc dữ liệu đã bị chỉnh sửa trái phép.") from exc
    return pt.decode("utf-8")


def encrypt_file(src: Path, dst: Path, passphrase: str) -> None:
    plaintext = src.read_text(encoding="utf-8")
    encrypted = encrypt_text(plaintext, passphrase)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(encrypted, encoding="utf-8")


def decrypt_file(src: Path, dst: Path, passphrase: str) -> str:
    encrypted = src.read_text(encoding="utf-8")
    plaintext = decrypt_text(encrypted, passphrase)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(plaintext, encoding="utf-8")
    return plaintext


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AES-256-GCM handoff file encrypt/decrypt tool.")
    parser.add_argument("action", choices=["encrypt", "decrypt"])
    parser.add_argument("--in", dest="in_path", required=True)
    parser.add_argument("--out", dest="out_path", required=False)
    parser.add_argument("--passphrase", default="")
    args = parser.parse_args(argv)

    pw = args.passphrase or os.getenv("HANDOFF_PASSPHRASE", "")
    if not pw:
        print("ERROR: Missing passphrase (--passphrase or HANDOFF_PASSPHRASE env).", file=sys.stderr)
        return 2

    src = Path(args.in_path)
    if args.action == "encrypt":
        if not args.out_path:
            print("ERROR: --out is required for encrypt.", file=sys.stderr)
            return 2
        encrypt_file(src, Path(args.out_path), pw)
        print("ENCRYPT_OK")
        return 0

    encrypted = src.read_text(encoding="utf-8")
    plaintext = decrypt_text(encrypted, pw)
    if args.out_path:
        Path(args.out_path).write_text(plaintext, encoding="utf-8")
        print("DECRYPT_OK")
    else:
        sys.stdout.write(plaintext)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
