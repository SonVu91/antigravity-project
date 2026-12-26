"""CLI Cầu nối Antigravity <-> SketchUp 2023 qua MỘC Live Bridge (`/v6/bridge/*`).

Ví dụ sử dụng:
  python scripts/su_bridge.py status
  python scripts/su_bridge.py selection
  python scripts/su_bridge.py scene
  python scripts/su_bridge.py capture --out output/bridge_view.png
  python scripts/su_bridge.py exec --code "g = entities.add_group; ..." --op "MOC Build" --capture output/view.png
  python scripts/su_bridge.py exec --file path/to/script.rb --op "MOC Build"
  python scripts/su_bridge.py undo
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def resolve_base_url(explicit_url: Optional[str] = None) -> str:
    if explicit_url:
        return explicit_url.rstrip("/")
    load_dotenv(BASE_DIR / ".env", override=False)
    host = os.getenv("MOC_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = os.getenv("MOC_PORT", "8000").strip() or "8000"
    return f"http://{host}:{port}"


def _save_base64_png(b64_str: str, out_path: Path) -> Path:
    raw = b64_str.split(",", 1)[-1] if b64_str.startswith("data:") else b64_str
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(raw))
    return out_path


def send_bridge_command(
    base_url: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    timeout_s: float = 20.0,
    session_id: Optional[str] = None,
    source: str = "antigravity",
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "action": action,
        "params": params or {},
        "source": source,
        "wait_timeout_s": timeout_s,
    }
    if session_id:
        payload["session_id"] = session_id

    http_timeout = max(timeout_s + 5.0, 10.0)
    with httpx.Client(timeout=http_timeout) as client:
        resp = client.post(f"{base_url}/v6/bridge/commands", json=payload)
        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text
            raise RuntimeError(f"HTTP {resp.status_code}: {detail}")
        return resp.json()


def fetch_bridge_status(base_url: str) -> Dict[str, Any]:
    with httpx.Client(timeout=5.0) as client:
        resp = client.get(f"{base_url}/v6/bridge/status")
        resp.raise_for_status()
        return resp.json()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MOC v6.5 Live Bridge CLI (Antigravity <-> SketchUp 2023)")
    parser.add_argument("--url", default=None, help="FastAPI base URL (mặc định đọc từ .env hoặc http://127.0.0.1:8000)")
    parser.add_argument("--session", default=None, help="Session ID SketchUp đích (mặc định tự chọn phiên đang sống)")
    parser.add_argument("--timeout", type=float, default=20.0, help="Thời gian chờ SketchUp phản hồi (giây)")

    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Kiểm tra trạng thái kết nối SketchUp Live Bridge")
    sub.add_parser("ping", help="Gửi lệnh ping kiểm tra vòng lặp tới SketchUp")
    sub.add_parser("selection", help="Đọc sâu ngữ cảnh Selection (Face, Edge/Curve, CAD 2D, Box, MOC_V6 tag)")
    sub.add_parser("scene", help="Đọc tóm tắt model SketchUp hiện tại")
    sub.add_parser("undo", help="Hoàn tác 1 bước (Ctrl+Z) trong SketchUp")

    p_cap = sub.add_parser("capture", help="Chụp ảnh viewport SketchUp hiện tại")
    p_cap.add_argument("--out", required=True, help="Đường dẫn file PNG để lưu ảnh viewport")
    p_cap.add_argument("--width", type=int, default=1280)
    p_cap.add_argument("--height", type=int, default=720)

    p_exec = sub.add_parser("exec", help="Thực thi mã Ruby trong SketchUp Sandbox (1 bước Ctrl+Z)")
    group = p_exec.add_mutually_exclusive_group(required=True)
    group.add_argument("--code", help="Đoạn mã Ruby truyền trực tiếp")
    group.add_argument("--file", help="Đường dẫn file .rb cần chạy trong Sandbox")
    p_exec.add_argument("--op", default="MOC Agent Build", help="Tên bước Undo trong SketchUp")
    p_exec.add_argument("--capture", default=None, help="Tùy chọn chụp ảnh viewport sau khi dựng và lưu ra file PNG")
    p_exec.add_argument("--width", type=int, default=1280)
    p_exec.add_argument("--height", type=int, default=720)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    base_url = resolve_base_url(args.url)

    try:
        if args.cmd == "status":
            data = fetch_bridge_status(base_url)
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "ping":
            res = send_bridge_command(base_url, "ping", {}, timeout_s=args.timeout, session_id=args.session)
        elif args.cmd == "selection":
            res = send_bridge_command(base_url, "get_selection_context", {}, timeout_s=args.timeout, session_id=args.session)
        elif args.cmd == "scene":
            res = send_bridge_command(base_url, "get_scene_summary", {}, timeout_s=args.timeout, session_id=args.session)
        elif args.cmd == "undo":
            res = send_bridge_command(base_url, "undo_last", {}, timeout_s=args.timeout, session_id=args.session)
        elif args.cmd == "capture":
            res = send_bridge_command(
                base_url,
                "capture_viewport",
                {"width": args.width, "height": args.height},
                timeout_s=args.timeout,
                session_id=args.session,
            )
            b64 = res.get("viewport_base64") or (res.get("result") or {}).get("base64")
            if b64:
                saved = _save_base64_png(b64, Path(args.out))
                res["saved_viewport_path"] = str(saved.resolve())
                res.pop("viewport_base64", None)
                if isinstance(res.get("result"), dict):
                    res["result"].pop("base64", None)
        elif args.cmd == "exec":
            code = args.code if args.code is not None else Path(args.file).read_text(encoding="utf-8")
            params: Dict[str, Any] = {
                "code": code,
                "operation_name": args.op,
                "capture_after": bool(args.capture),
                "viewport_width": args.width,
                "viewport_height": args.height,
            }
            res = send_bridge_command(base_url, "exec_ruby", params, timeout_s=args.timeout, session_id=args.session)
            if args.capture:
                b64 = res.get("viewport_base64")
                if b64:
                    saved = _save_base64_png(b64, Path(args.capture))
                    res["saved_viewport_path"] = str(saved.resolve())
                    res.pop("viewport_base64", None)
        else:
            parser.error(f"Lệnh không hỗ trợ: {args.cmd}")
            return 2

        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") is True else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
