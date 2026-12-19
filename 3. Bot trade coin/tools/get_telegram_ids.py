"""In User ID / Chat ID / Message Thread ID từ các tin nhắn gần nhất (getUpdates).
Cách dùng: nhắn 1 tin vào Topic 1 và 1 tin vào Topic 2 của nhóm, rồi chạy `get_ids.bat`.
Lưu ý: không chạy khi bot đang chạy (getUpdates xung đột với polling)."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_token() -> str:
    p = ROOT / "config" / "config.env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip()
    return ""


def main() -> int:
    token = read_token()
    if not token:
        print("Thiếu TELEGRAM_BOT_TOKEN trong config/config.env")
        return 1
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates?limit=50", timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        print(f"Telegram trả lỗi HTTP {e.code} (kiểm tra token / bot đang chạy?)")
        return 1
    except Exception as e:  # noqa: BLE001 - không in URL (chứa token)
        print(f"Lỗi kết nối: {type(e).__name__}")
        return 1
    seen = set()
    print(f"{'USER_ID':>12} {'CHAT_ID':>16} {'THREAD_ID':>10}  Tên / nội dung")
    for u in data.get("result", []):
        m = u.get("message") or u.get("edited_message") or {}
        if not m:
            continue
        row = (m.get("from", {}).get("id"), m.get("chat", {}).get("id"), m.get("message_thread_id"))
        if row in seen:
            continue
        seen.add(row)
        print(f"{row[0]!s:>12} {row[1]!s:>16} {row[2]!s:>10}  {m.get('from', {}).get('first_name', '')} | {(m.get('text') or '')[:30]}")
    if not seen:
        print("Chưa có tin nhắn. Hãy nhắn vào nhóm/Topic cho bot (kèm '/help'), rồi chạy lại.")
    print("\nĐiền: ALLOWED_USER_IDS=<USER_ID>, TELEGRAM_TOPIC_LOOKUP_ID / TELEGRAM_TOPIC_ADMIN_ID=<THREAD_ID> của từng Topic.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
