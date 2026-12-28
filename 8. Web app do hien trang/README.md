# Site-Survey Pro (v1.9)

🌐 **Bản Web App Live (Production trên Vercel):** https://site-survey-pro-five.vercel.app

Ứng dụng Web PWA **100% Offline-First** chuyên dụng cho kỹ sư/thợ khảo sát đo đạc hiện trạng nội thất tại công trường — tối ưu cho **Điện thoại (Android/iOS), Máy tính bảng (Samsung Galaxy Tab 16:10 / Multi-Window, iPad 4:3) và PC**, chuẩn độ chính xác **`0 mm`** cho **AutoCAD (`.dxf`)**, **SketchUp (`.rbz` / `.dae`)** và **Phiếu khảo sát PDF A4**.

> **Cài đặt như App gốc (chạy 100% Offline ngoài công trường):**
> - **Android / Samsung Galaxy Tab (Chrome / Samsung Internet):** Mở https://site-survey-pro-five.vercel.app → chọn **Thêm vào Màn hình chính / Cài đặt ứng dụng**.
> - **iPhone / iPad (Safari):** Mở https://site-survey-pro-five.vercel.app → bấm nút **Chia sẻ (Share)** → **Thêm vào MH chính (Add to Home Screen)**.

## Tính năng nổi bật (v1.9)

1. **① Mặt bằng 2D (Konva + W3C Pointer Events):**
   - Hệ tọa độ chuẩn **Mép trong (Lọt lòng / Thông thủy)** theo chiều kim đồng hồ (CW), độ dày tường đẩy ra ngoài.
   - **Bằng dim 3 lớp thẳng hàng & Cắt chân dim chuẩn AutoCAD TCVN (v1.9):** Tự động gom bằng dim 3 lớp bên ngoài (Lớp 1: Chi tiết cửa/cột; Lớp 2: Đoạn tường; Lớp 3: Tổng bao ngoài), gạch chéo 45° (Architectural Tick), chữ dim chuẩn TCVN `[-90°, +90°)` đồng bộ cả Canvas 2D và `.dxf`.
   - **CAD Leader Callout & Auto-Repel:** Đường gióng gãy khúc ra ngoài cho tường ngắn/hốc tường, bảo vệ lòng phòng, click trực tiếp từng đoạn dim để sửa bằng Keypad.
   - **2 chế độ Vuông 90° | Xéo thực tế** không mất dữ liệu (đồng bộ Xuất file), chọn **Tường chuẩn trục `0°` (`★`)** chống xoay trục SketchUp và **Khung vuông 90° nội tiếp an toàn**.
   - Vẽ phác 1 nét tự nắn vuông 90° (RDP + Ortho Snap `< 15°`) hoặc chọn mẫu nhanh (Chữ nhật, Chữ L, Chữ U), hỗ trợ `Góc tự do`, `Tạo hốc tường` & `Chia đôi tường` an toàn.
   - Tối ưu bút cảm ứng (**S-Pen / Apple Pencil**): `Chế độ Bút (Palm Rejection)`, Hover Preview, nút hông S-Pen để Pan.
   - Bàn phím số 1 tay tích hợp máy tính nhanh (`+` / `-`), tự bôi chọn số cũ + nút `Xóa hết`, gợi ý kích thước chuẩn (`110`, `200`, `900`, `2100`, `2200`, `2700`), cơ chế `Lock` + Solver cảnh báo sai số tổng đo laser thực tế và 4 tia laser raycast cho cột giữa phòng.
   - Công tắc lớp **Hiện trạng | Điện nước (MEP)** (7 loại thiết bị MEP kèm cao độ `Z`), đầy đủ Cửa đi (4 loại), Cửa sổ (3 loại), `Cột/Hộp KT` độc lập tự hít sát tường `0 mm`, `Cos`, `Dầm`, `Hộp rèm`.
   - Chế độ **Ngoài trời tương phản cao (Sunlight Mode)**, tự giữ sáng màn hình (**Screen Wake Lock**) và trình quản lý **Dự án / Phòng** đầy đủ (tìm kiếm, tạo mới, sửa, nhân bản, xóa có xác nhận).
2. **② Ma trận nhập liệu tốc độ cao:** Nhập/sửa liên tục bằng bàn phím rời (`Tab`, `Enter`, `Ctrl+Z`, `Ctrl+Y`) đồng bộ tức thì sang Mặt bằng & Mặt đứng.
3. **③ Mặt đứng tự động & Ảnh thực tế:** Tự động trải phẳng từng bức tường nhìn từ trong phòng ra, nén ảnh WebP offline (`<= 1600px`), vẽ mũi tên & ghi chữ chú thích trực tiếp lên ảnh bằng bút/tay, ghi âm nhắc việc Audio Blob 100% offline.
4. **④ Xuất file 100% Offline:**
   - **PDF A4 Vector** kèm Hồ sơ công ty (Logo + Tên + SĐT lưu offline).
   - **AutoCAD `.dxf` (R2000/AC1015)** tỷ lệ 1:1 `mm` (`$INSUNITS = 4`), 9 layer chuẩn, xuất kèm Mặt bằng + Mặt đứng trải phẳng.
   - **SketchUp 3D:** Plugin Ruby `SiteSurveyImporter.rbz` (tải trực tiếp từ Header/Tab Xuất file) + xuất trực tiếp `.dae` (COLLADA 1.4.1 `millimeter`, `Z_UP`, không ngược mặt).
   - **Đóng gói `.survey.zip`** (JSON + ảnh + ghi âm) kèm **Web Share API** (gửi thẳng Zalo / Quick Share / AirDrop).

## Cài đặt & Chạy lệnh

```powershell
# Cài thư viện
npm.cmd install

# Đóng gói lại Plugin SketchUp (.rbz) nếu chỉnh sửa mã Ruby
npm.cmd run build:rbz

# Chạy máy chủ phát triển
npm.cmd run dev

# Chạy bộ kiểm thử tự động (Vitest)
npm.cmd run test -- --run

# Build bản Production PWA (sẵn sàng deploy Vercel tại domain gốc /)
npm.cmd run build
```

## Tài liệu kỹ thuật
Xem đặc tả chi tiết tại [docs/tech-document.md](docs/tech-document.md).
