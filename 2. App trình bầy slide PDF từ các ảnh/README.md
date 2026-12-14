# Interior Portfolio Studio (v1.2)

Ứng dụng web **Offline-First PWA** giúp kiến trúc sư và nhà thiết kế nội thất sắp xếp ảnh render 3D thành hồ sơ thuyết trình PDF tỷ lệ 16:9 chuẩn in ấn/gửi khách hàng — chạy 100% trên trình duyệt (Zero-Backend, Zero-Cost).

- **Truy cập trực tuyến (GitHub Pages):** https://sonvu91.github.io/antigravity-project/portfolio-studio/

## Tính năng chính
- **10 mẫu bố cục chuẩn kiến trúc (16:9):** 3 mẫu Trang Bìa, 3 mẫu Trang Phân Khu (Divider 03 tự động lấy 3 ảnh đầu phân khu), 4 mẫu Trang Ảnh (Sidebar 72/28, Full-Bleed Glassmorphism, 2-Image Split, 3-Image Gallery).
- **Hệ thống nhãn chuẩn hóa 3 chế độ:** Tiếng Việt thuần, Tiếng Anh kiến trúc, và Song ngữ Việt–Anh; tự động ẩn các khối thông tin trống.
- **3 Bộ giao diện & 3 Cặp font tiếng Việt đóng gói Offline:** `X-Luxury`, `Modern Minimal`, `Neo-Classic Gold`; font `@fontsource` chạy mượt không cần Internet.
- **Mặt bằng định vị đa tầng (Multi-Floor Key Plan):** Quản lý nhiều mặt bằng (Tầng 1, Tầng 2...), gắn mặc định theo Phân khu, chấm ghim `Red Dot` + xoay góc nhìn `View Cone` (0°–360°), hỗ trợ sao chép ghim từ trang trước.
- **Batch Auto-Generate:** Quét trực tiếp thư mục cha từ Windows (thư mục con = nhóm phòng) hoặc tạo nhóm thủ công, sinh toàn bộ hồ sơ chỉ với 1 cú click.
- **Lưu trữ cục bộ & Gói dự án `.zip`:** Tự động lưu nhiều dự án trong `IndexedDB`, Undo/Redo (`Ctrl+Z` / `Ctrl+Y`), nén ảnh thông minh tối đa 2560px + chế độ `Fill / Fit`, xuất/nhập gói `.zip`.
- **Xuất PDF 3 mức độ phân giải:** Zalo/Xem nhanh (`1280×720`), Trình chiếu Full HD (`1920×1080`), In ấn 2K (`2560×1440`) với tên file tự động không dấu `[YYMMDD] - [Ten Du An] - [Ten Chu Dau Tu].pdf`.

## Khởi chạy nhanh trên Windows
- Nhấp đúp vào `start_app.bat`, hoặc chạy qua PowerShell:
```powershell
$env:PATH = "C:\Program Files\nodejs;$env:PATH"
npm.cmd install
npm.cmd run dev
```

## Kiểm thử & Đóng gói PWA
```powershell
$env:PATH = "C:\Program Files\nodejs;$env:PATH"
npm.cmd test -- --run
npm.cmd run build
npm.cmd run preview
```
