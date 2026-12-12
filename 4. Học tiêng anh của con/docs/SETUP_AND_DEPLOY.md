# Hướng dẫn Cài đặt, Kết nối Google Drive & Deploy lên Vercel

Tài liệu này hướng dẫn bạn chạy thử ứng dụng **Daily AI English Teacher** trên máy cá nhân và triển khai lên **Vercel (miễn phí)** để dùng trên Samsung Pad, điện thoại và PC Windows mà **không bao giờ lộ API Key**.

---

## 1. Chạy thử nhanh trên máy tính (Localhost)

1. Mở terminal tại thư mục `app/`:
   ```powershell
   cd "e:\Antigravity\4. Học tiêng anh của con\app"
   ```
2. Sao chép file mẫu cấu hình:
   ```powershell
   Copy-Item .env.example .env.local
   ```
3. Mở `.env.local` và điền ít nhất 3 biến sau:
   - `GEMINI_API_KEY`: Lấy miễn phí tại [Google AI Studio](https://aistudio.google.com/apikey).
   - `ADMIN_PASSWORD`: Mật khẩu đăng nhập trang Quản trị Phụ huynh (`/admin`).
   - `SESSION_SECRET`: Một chuỗi ký tự ngẫu nhiên bất kỳ dài >= 32 ký tự.
   *(Nếu chưa điền 4 biến Google Drive, ứng dụng sẽ tự động lưu hồ sơ & lịch sử vào thư mục `.local-data/` trên máy để bạn test ngay.)*
4. Khởi chạy ứng dụng:
   ```powershell
   npm run dev
   ```
5. Mở trình duyệt tại `http://localhost:3000`:
   - Vào `/admin` để tạo tài khoản & sinh **Access Code** cho từng bé (5 nhóm tuổi: `2-3`, `4-5`, `6-8`, `9-12`, `13+`).
   - Quay lại `/` và nhập Access Code để bắt đầu giao tiếp tiếng Anh!

---

## 2. Kết nối Google Drive cá nhân (Lưu trữ hồ sơ & lịch sử đồng bộ)

Để toàn bộ hồ sơ (`accounts.json`) và lịch sử nói chuyện (`sessions/`) lưu trực tiếp vào Google Drive cá nhân của bạn:

1. **Tạo thư mục trên Google Drive:**
   - Mở Google Drive → Tạo 1 thư mục mới tên `AI-English-Teacher-Data`.
   - Mở thư mục đó lên và copy **Folder ID** trên thanh địa chỉ (phần sau `/folders/`). Dán vào `GOOGLE_DRIVE_FOLDER_ID`.
2. **Tạo OAuth2 Client trong Google Cloud Console:**
   - Vào [Google Cloud Console](https://console.cloud.google.com/) → Tạo Project mới → Bật **Google Drive API**.
   - Vào **APIs & Services → Credentials → Create Credentials → OAuth client ID** (chọn loại **Web application**).
   - Thêm Authorized redirect URI: `https://developers.google.com/oauthplayground`.
   - Copy `Client ID` và `Client Secret` dán vào `GOOGLE_CLIENT_ID` và `GOOGLE_CLIENT_SECRET`.
3. **Lấy Refresh Token 1 lần duy nhất:**
   - Mở [Google OAuth 2.0 Playground](https://developers.google.com/oauthplayground/).
   - Bấm biểu tượng bánh răng (góc phải trên) → tích **Use your own OAuth credentials** → nhập `Client ID` và `Client Secret`.
   - Ở cột trái, chọn scope: `https://www.googleapis.com/auth/drive.file` (hoặc `https://www.googleapis.com/auth/drive`).
   - Bấm **Authorize APIs** → đăng nhập tài khoản Google của bạn → bấm **Exchange authorization code for tokens**.
   - Copy `Refresh token` dán vào `GOOGLE_REFRESH_TOKEN`.

---

## 3. Deploy miễn phí lên Vercel (Dùng trên Samsung Pad, Điện thoại, PC)

1. Push mã nguồn lên GitHub (lưu ý: `.env.local` đã nằm trong `.gitignore`, **không bao giờ đẩy key lên GitHub**).
2. Đăng nhập [Vercel](https://vercel.com/) → **Add New Project** → chọn repository `antigravity-project`.
3. Ở mục **Root Directory**, chọn `4. Học tiêng anh của con/app`.
4. Ở mục **Environment Variables**, dán các biến từ `.env.local`:
   - `GEMINI_API_KEY`
   - `GEMINI_LIVE_MODEL` (`gemini-2.5-flash-native-audio-preview-12-2025`)
   - `GEMINI_TEXT_MODEL` (`gemini-2.5-flash`)
   - `ADMIN_PASSWORD`
   - `SESSION_SECRET`
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `GOOGLE_DRIVE_FOLDER_ID`
5. Bấm **Deploy**!

---

## 3.5. Cấu hình Gmail tự động gửi thông báo đăng ký & mã đăng nhập

Để người dùng mở link web có thể **tự đăng ký tài khoản**, hệ thống gửi thông báo về Gmail của bạn, và khi bạn xác nhận sẽ tự động gửi **Mã đăng nhập** lại cho người dùng:

1. **Bật Xác minh 2 bước (2-Step Verification)** cho tài khoản Google của bạn (nếu chưa bật) tại [myaccount.google.com/security](https://myaccount.google.com/security).
2. **Tạo Mật khẩu ứng dụng (App Password):**
   - Truy cập [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).
   - Đặt tên ứng dụng (VD: `AI English Teacher`) → bấm **Create**.
   - Sao chép chuỗi **16 ký tự** hiện ra (bỏ khoảng trắng).
3. **Thêm 4 biến môi trường** vào `.env.local` (chạy local) và **Vercel Project Settings → Environment Variables** (bản online):
   - `SMTP_GMAIL_USER`: Địa chỉ Gmail của bạn (VD: `tenban@gmail.com`)
   - `SMTP_GMAIL_APP_PASSWORD`: Mật khẩu ứng dụng 16 ký tự vừa tạo
   - `ADMIN_NOTIFY_EMAIL`: (Tùy chọn) Email nhận thông báo nếu muốn khác `SMTP_GMAIL_USER`
   - `APP_BASE_URL`: Link Vercel của ứng dụng (VD: `https://ten-app.vercel.app`) để nút **"Xác nhận duyệt nhanh"** và nút **"Mở ứng dụng"** trong email trỏ đúng địa chỉ.
4. **Redeploy** trên Vercel. Từ giờ bạn chỉ cần gửi 1 đường link Vercel cho người dùng!

---

## 4. Cài đặt dạng App (PWA) lên Samsung Pad & Điện thoại

- **Samsung Pad / Android (Chrome):** Mở đường link Vercel → bấm menu `⋮` góc trên phải → **Add to Home screen / Install app**.
- **iPad / iPhone (Safari):** Mở link → bấm nút **Share** → **Add to Home Screen**.
- **Windows PC (Chrome / Edge):** Bấm biểu tượng **Install** ngay trên thanh địa chỉ trình duyệt.
