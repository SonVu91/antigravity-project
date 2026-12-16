# Hướng dẫn Tự động Đồng bộ Máy Ở Nhà (`PC-O-NHA`) qua Antigravity

Tài liệu này giúp **Antigravity trên máy tính ở nhà (`PC-O-NHA`)** tự động kéo code, cài môi trường, nạp biến cấu hình bảo mật từ Google Drive cá nhân và kết nối thẳng vào **LAN Cloud 24/24** (`https://lan-cloud-orchestrator.vercel.app`) chỉ trong 1 câu lệnh, **không lưu bí mật trên GitHub**.

## Quy trình cho Antigravity trên máy ở nhà

Khi người dùng nhắn trên máy ở nhà: *"đồng bộ máy ở nhà cho anh"* hoặc *"cài LAN Cloud cho máy ở nhà"*, hãy chạy lần lượt:

```powershell
# 1. Kéo code mới nhất và tự động cấu hình PC-O-NHA + test bắt tay sống với LAN Cloud
powershell -ExecutionPolicy Bypass -File "E:\Antigravity\5. Trợ lý AI\scripts\sync_home_worker.ps1" -MachineName "PC-O-NHA"
```

### Script tự làm gì?
1. Chạy `git pull --rebase origin main` để kéo toàn bộ code mới nhất của monorepo.
2. Tự dò thư mục Google Drive đồng bộ (`*\My Drive\Antigravity_AI_Memory`) và đọc file bàn giao riêng tư `.private_worker_handoff.env` (không có trên Git).
3. Chạy `scripts\setup_machine.ps1` để tạo `.venv`, cài thư viện Python và tự cài Bridge cho mọi phiên bản SketchUp / 3ds Max (2021–2026) trên máy nhà.
4. Tự ghi `.env` cục bộ với `MACHINE_NAME=PC-O-NHA`, `RUN_MODE=worker`, `CLOUD_CONTROL_PLANE_URL=https://lan-cloud-orchestrator.vercel.app`, `WORKER_AUTH_TOKEN=...` (tắt hoàn toàn Telegram polling để không bao giờ đụng lỗi `409 Conflict` với `PC-CONG-TY`).
5. Gửi **Heartbeat sống** + **đồng bộ chỉ mục file (`index-sync`)** lên LAN Cloud và xác nhận `LIVE_HEARTBEAT=True`.

Sau khi xác nhận `LIVE_HEARTBEAT=True`, mở `5. Trợ lý AI\start_worker.bat` để máy ở nhà sẵn sàng nhận lệnh 3D từ LAN Cloud 24/24!
