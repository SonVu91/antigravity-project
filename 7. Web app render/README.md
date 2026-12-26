# AI Interior Studio — Web App Diễn Hoạ Nội Thất Dual-Mode (v1.2.1)

Ứng dụng Web diễn hoạ nội thất chuyên biệt cho quy trình **AutoCAD • 3ds Max 2023 • Corona 9**, chạy thuần Node.js/TypeScript (không cần Python backend), hỗ trợ song song 2 chế độ:
- **`0đ Pro Bridge` (Mặc định):** Vẽ Mask / Mũi tên ghi chú / Đặt điểm đèn trên Canvas → bấm 1-Click **Copy Prompt** & **Copy Ảnh thẳng vào Clipboard** (tự fallback Tải PNG trên mạng LAN HTTP) → dán vào **Gemini Pro** hoặc **Google Flow** → `Ctrl+V` ảnh kết quả ngược về App để kéo **Before / After**, đi tiếp chuỗi **Version Chain** và xuất ảnh ghép đôi gửi Zalo cho khách.
- **`Auto API`:** Gọi trực tiếp **`gemini-nano-banana-3`** (`1K`/`2K`/`4K`/`8K`), **`gemini-3-pro-image-preview`** (Nano Banana Pro), hoặc Custom Model ID bằng Google AI Studio API Key (BYOK), chạy song song 1–4 phương án (Partial Success), có bảng ước tính chi phí USD & VND và **Auto-Fallback** về `0đ Pro Bridge` khi gặp lỗi quota/billing.

---

## 1. Chạy nhanh trên máy tính (Windows)

- **Cách 1 (1-Click — Khuyến nghị):** Click đúp tệp **`Chay_App_Render.bat`** trong thư mục `E:\Antigravity\7. Web app render` (tự cài thư viện nếu thiếu, bật server và mở sẵn `http://localhost:3000`).
- **Cách 2 (Mở trực tiếp trên Web — không cần bật terminal):** Mở `https://sonvu91.github.io/antigravity-project/interior-studio/` trên trình duyệt.
- **Cách 3 (Terminal thủ công):** Mở PowerShell tại `E:\Antigravity\7. Web app render` và chạy:

```powershell
npm.cmd install
npm.cmd run dev
```

Sau đó mở trình duyệt tại: **`http://localhost:3000`**

*(Mở từ iPad / điện thoại qua Tailscale hoặc mạng LAN: `npx.cmd next dev -H 0.0.0.0 -p 3000`)*

---

## 2. Hướng dẫn sử dụng nhanh

### Chế độ `0đ Pro Bridge` (Mặc định — Tạo Prompt + Ảnh đánh dấu dán sang Gemini Pro / Flow)
> **Lưu ý:** Chế độ `0đ Pro Bridge` không tự vẽ ảnh trong App mà xuất sẵn **Prompt chuẩn kiến trúc + Ảnh đã đánh dấu** để anh dán sang gói **Google AI Pro** (0đ) rồi nhận kết quả ngược lại App kéo Before/After. Bấm nút **`? Hướng dẫn`** trên thanh trên cùng bất cứ lúc nào để xem nhanh 6 công cụ & 2 chế độ.

1. **Đưa ảnh vào Stage:** Kéo thả, bấm nút nạp ảnh hoặc bấm **`Ctrl+V`** dán ảnh Viewport 3ds Max / ảnh Corona nháp ít pass / phòng trống / AutoCAD 2D. Thanh tiến trình phía trên Canvas sẽ tự đánh dấu xanh từng bước anh đã làm xong.
2. **Đánh dấu trên Canvas:** Dùng **Zoom/Pan** (cuộn chuột, giữ `Space` kéo), vẽ **Brush Mask**, kéo **Mũi tên + Ghi chú**, hoặc chấm **Đặt Đèn** (LED 3000K / 4000K / Nắng cửa sổ).
3. **Chọn thông số ở 3 Tab cột phải:** Cột phải tự chuyển sang đúng tab liên quan khi đổi công cụ bên trái:
   - Tab `Cơ bản`: Chọn nguồn ảnh (có chế độ **Corona Draft — Enhance khử noise**), chọn phong cách (`Luxury Hiện đại` đứng đầu), loại phòng, mức bám hình khối.
   - Tab `Vật liệu & Mẫu`: Chọn chip chi tiết thi công tủ (Plywood 17.5mm/WPB, bo cong, nẹp inox PVD, đá ghép 40mm, LED hắt khe, kính trà khung nhôm slim), hoặc gắn mẫu từ **Kho Vật Liệu Cá Nhân**.
   - Tab `Camera & Khác`: Khóa tỷ lệ khung hình, chọn ống kính `24/35/50mm` và bật Negative Prompt chống méo đường đứng.
4. **Xuất sang Gemini Pro (luồng 1-2-3 ngay đáy cột phải):** Bấm **`1. Copy Prompt`** và **`2. Copy Ảnh`** (có thể bấm *Xem / Sửa Prompt* nếu muốn tùy biến chữ) → mở **Gemini Pro** hoặc **Google Flow** → dán vào tạo ảnh.
5. **Đưa kết quả ngược lại App:** Copy ảnh vừa tạo bên Gemini Pro → quay lại AI Interior Studio bấm **`Ctrl+V`** (hoặc bấm nút **`3. Nhận ảnh từ Gemini Pro`**) → kéo **Before / After**, bấm **Xuất ảnh ghép Before/After (Zalo)** hoặc **Tiếp tục sửa** (tạo chuỗi `v0 → v1 → v2`).

### Chế độ `Auto API` (Render trực tiếp ra ảnh trong App — BYOK Google AI Studio)
1. Bấm nút **`API Key`** ở góc phải thanh trên cùng (hoặc bấm dòng nhắc ngay cạnh nút Render), dán Gemini API Key đã bật thanh toán (chỉ lưu cục bộ trên trình duyệt `localStorage`, tuyệt đối không gửi lên Git) — hoặc tự tạo file `.env.local` từ `.env.example`.
2. Chọn tab **`Render Tự động (API)`** ngay tại đáy cột phải (hoặc công tắc trên TopBar), chọn model (`Nano Banana 3` / `Nano Banana Pro`), độ phân giải (`1K`/`2K`/`4K`/`8K`), số lượng (`1–4`), xem chi phí ước tính USD/VND rồi bấm **`Render AI ngay`**.

### Sao lưu & Chuyển máy (`pc-cong-ty` ↔ `pc-o-nha`)
- Mở **`Lịch sử`** (hoặc **`Kho Vật Liệu`**) → bấm **`Export JSON`** để lưu toàn bộ Công trình / Kho vật liệu ra 1 tệp `.json`, sang máy khác bấm **`Import JSON`** để khôi phục nguyên vẹn.

---

## 3. Kiểm thử & Build kiểm chứng

```powershell
npm.cmd test
npm.cmd run lint
npm.cmd run build
```
