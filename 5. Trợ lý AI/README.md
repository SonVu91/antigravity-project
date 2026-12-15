# Hệ thống Trợ lý AI & Agentic 3D Interior Pipeline

Hệ thống đa tác nhân AI (Multi-Agent Orchestration) tối ưu cho quy trình thiết kế nội thất thực chiến: **Telegram Bot + Zalo Ops + CAD/Massing & Ảnh mẫu → SketchUp 2023 → 3ds Max 2023 (Chaos Corona)**, hỗ trợ **Hybrid đa máy** (tự động dùng Cloud API trên máy VRAM thấp và ưu tiên Local Ollama trên máy 16GB VRAM) cùng cơ chế **Tự học & Tự mở rộng chức năng**.

Xem đặc tả kỹ thuật đầy đủ tại [docs/spec.md](docs/spec.md).

## 1. Cài đặt nhanh (Windows + Python 3.11)

```powershell
# 1. Tạo môi trường ảo từ Python 3.11
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" -m venv .venv

# 2. Cài đặt thư viện
& ".\.venv\Scripts\pip.exe" install -r requirements.txt

# 3. Tạo file .env từ mẫu và điền API Key / Telegram Bot Token
Copy-Item .env.example .env

# 4. Cài đặt cầu nối (Bridge Loader) vào SketchUp 2023 & 3ds Max 2023
powershell -ExecutionPolicy Bypass -File .\scripts\install_bridges.ps1
```

> **Lưu ý Telegram Bot:** Tạo 1 bot riêng qua `@BotFather` cho Trợ lý Nội thất (không dùng chung token với Bot Trade Coin đang chạy để tránh lỗi `409 Conflict`). Bạn có thể dùng lại `Chat ID` (`TELEGRAM_ALLOWED_USER_IDS`).

## 2. Khởi chạy hệ thống

```powershell
& ".\.venv\Scripts\python.exe" main.py
```

- FastAPI local server: `http://127.0.0.1:8000` (Swagger UI tại `/docs`).
- SketchUp 2023 Bridge: `http://127.0.0.1:8081`.
- 3ds Max 2023 Bridge: `http://127.0.0.1:8082`.

## 3. Kiểm thử tự động

```powershell
& ".\.venv\Scripts\python.exe" -m pytest tests -v
```

## 4. Các lệnh chính trên Telegram Bot

- `/status` — Kiểm tra tên máy đang trực (`MACHINE_NAME`), GPU/VRAM, chế độ LLM (Cloud/Local) và trạng thái kết nối AutoCAD, SketchUp & 3ds Max (mọi phiên bản 2021–2026).
- `/stop_bot` — Tắt gọn bot từ xa trên máy hiện tại để chuyển ca sang máy khác (tránh lỗi `409 Conflict` của Telegram).
- `/ping3d` — Kiểm tra kết nối 3 cầu nối 3D.
- `/testbox_su [W] [D] [H]` / `/testbox_max [W] [D] [H]` — Dựng nhanh khối hộp chuẩn `mm` (có hỗ trợ 1-step `Ctrl+Z`).
- `/memory` — Xem và quản lý các quy tắc, sở thích cá nhân AI đã học từ hội thoại.
- `/skills` — Xem, bật/tắt hoặc xóa các chức năng (Plugin/Skill rời) do AI tự viết trong `skills/custom/`.
- `/tasks` — Xem danh sách nhắc việc & lịch hẹn.
- `/learn_portfolio` — Quét kho công trình cũ (CAD + `.skp` + `.max` + Ảnh) để đúc rút `Personal Design DNA`.

## 5. Dùng tiếp trên máy ở nhà (Chuyển ca Công ty ↔ Ở nhà)

1. **Thiết lập lần đầu ở máy nhà:**
   - Chạy `sync_pull.bat` ở thư mục gốc monorepo để kéo code mới nhất từ GitHub.
   - Chạy `powershell -ExecutionPolicy Bypass -File .\scripts\setup_machine.ps1` (tự tạo `.venv`, cài thư viện và tự quét cài Bridge cho **tất cả các phiên bản** SketchUp & 3ds Max 2021–2026 đang cài trên máy).
   - Copy file `.env` cá nhân sang máy nhà (không commit lên GitHub), chỉnh `MACHINE_NAME=PC-O-NHA` và trỏ `MEMORY_DIR` vào cùng thư mục Google Drive / OneDrive đã cài trên cả 2 máy để tự động đồng bộ `ops_tasks.db` + `standards_docs/*.pdf`.
2. **Quy trình chuyển ca hằng ngày:**
   - Nếu lỡ quên tắt bot ở máy công ty, nhắn `/stop_bot` trên Telegram từ điện thoại → chờ 3 giây → mở `start_assistant.bat` trên máy ở nhà là tiếp tục làm việc liền mạch.
