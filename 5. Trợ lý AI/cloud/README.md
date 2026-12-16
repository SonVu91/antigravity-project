# LAN Cloud 24/24 — Trợ lý Tổng quản trên Vercel (0 đồng)

Dự án Next.js App Router đóng vai trò **Cloud Control Plane 24/24** cho Trợ lý Tổng quản **LAN**, hoạt động kể cả khi tắt hoàn toàn máy tính và điều phối các máy PC (**PC Công ty**, **PC Ở nhà** chạy MỘC / MAI + 3D Bridges) qua kiến trúc **Outbound Worker Agent + Job Queue**.

---

## 1. Triển khai lên Vercel (0 đồng)

1. Vào [Vercel Dashboard](https://vercel.com) → **Add New Project** → chọn repo GitHub `SonVu91/antigravity-project`.
2. Đặt **Root Directory** là: `5. Trợ lý AI/cloud`
3. Thêm Database 0đ: Trong tab **Storage** của project Vercel → **Connect Store → Neon Postgres** (tự động điền `DATABASE_URL`).
4. Điền các biến môi trường theo mẫu `.env.example` vào **Project Settings → Environment Variables**:
   - Bắt buộc: `DATABASE_URL`, `TELEGRAM_SUPERVISOR_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_IDS`, `TELEGRAM_WEBHOOK_SECRET`, `GEMINI_API_KEYS` (nên điền thêm `GROQ_API_KEY` để có Whisper nghe voice + fallback 429), `WORKER_AUTH_TOKENS`, `DASHBOARD_PASSWORD`, `DASHBOARD_SESSION_SECRET`, `CRON_SECRET`.
   - Tùy chọn: `TELEGRAM_MAKER_BOT_TOKEN` (MỘC), `TELEGRAM_CRITIC_BOT_TOKEN` (MAI), `OPENROUTER_API_KEY`, `QSTASH_TOKEN` + `APP_BASE_URL` (để nhắc việc chính xác từng phút).
5. Deploy xong, chạy lệnh đồng bộ bảng lên Neon Postgres 1 lần duy nhất từ máy tính:
   ```powershell
   cd "E:\Antigravity\5. Trợ lý AI\cloud"
   # Sao chép DATABASE_URL vào .env.local rồi chạy:
   npm.cmd run db:push
   ```

---

## 2. Đăng ký Telegram Webhook cho LAN (chỉ chạy 1 lần)

Thay `<LAN_TOKEN>`, `<VERCEL_DOMAIN>` và `<WEBHOOK_SECRET>` rồi chạy PowerShell:

```powershell
$token = "<LAN_TOKEN>"
$url = "https://<VERCEL_DOMAIN>/api/telegram/webhook"
$secret = "<WEBHOOK_SECRET>"
Invoke-RestMethod -Method Post -Uri "https://api.telegram.org/bot$token/setWebhook" -Body @{
  url = $url
  secret_token = $secret
  drop_pending_updates = $true
}
```

> Sau bước này, **LAN chính thức online 24/24 trên Cloud**. Mở Telegram nhắn `/status` để kiểm tra ngay!

---

## 3. Chuyển PC Công ty & PC Ở nhà sang chế độ Worker (Xóa sổ lỗi 409)

Trên mỗi máy tính (`E:\Antigravity\5. Trợ lý AI\.env`), thêm 3 dòng sau:

```env
RUN_MODE=worker
CLOUD_CONTROL_PLANE_URL=https://<VERCEL_DOMAIN>
WORKER_AUTH_TOKEN=<token-khop-voi-WORKER_AUTH_TOKENS-tren-Vercel>
```

Rồi nhấp đúp **`start_worker.bat`** (hoặc chạy `start_assistant.bat`). Máy tính sẽ tự tắt polling Telegram, tự báo danh `Online` lên LAN Cloud và tự kéo việc về cho MỘC/MAI chạy mà không bao giờ còn lỗi `409 Conflict` hay phải gõ `/stop_bot` nữa!
