# Site-Survey Pro (v1.4)

Ứng dụng Web PWA **100% Offline-First** chuyên dụng cho kỹ sư/thợ khảo sát đo đạc hiện trạng nội thất tại công trường — tối ưu cho **Điện thoại (Android/iOS), Máy tính bảng (Samsung Galaxy Tab 16:10 / Multi-Window, iPad 4:3) và PC**, chuẩn độ chính xác **`0 mm`** cho **AutoCAD (`.dxf`)**, **SketchUp (`.rbz` / `.dae`)** và **Phiếu khảo sát PDF A4**.

## Tính năng chính

1. **① Mặt bằng 2D (Konva + W3C Pointer Events):**
   - Hệ tọa độ chuẩn **Mép trong (Lọt lòng / Thông thủy)** theo chiều kim đồng hồ (CW), độ dày tường đẩy ra ngoài.
   - Vẽ phác 1 nét tự nắn vuông 90° (RDP + Ortho Snap `< 15°`) hoặc chọn mẫu nhanh (Chữ nhật, Chữ L, Chữ U), hỗ trợ `Góc tự do`.
   - Tối ưu bút cảm ứng (**S-Pen / Apple Pencil**): `Chế độ Bút (Palm Rejection)`, Hover Preview, nút hông S-Pen để Pan.
   - Bàn phím số 1 tay tích hợp máy tính nhanh (`+` / `-`), gợi ý kích thước chuẩn (`110`, `200`, `900`, `2100`, `2200`, `2700`), cơ chế `Lock` + Solver cảnh báo sai số thực tế và đo đường chéo có nút **"Áp dụng nắn méo hình học"**.
   - Công tắc lớp **Hiện trạng | Điện nước (MEP)** (7 loại thiết bị MEP kèm cao độ `Z`), đầy đủ Cửa đi (4 loại), Cửa sổ (3 loại), `Cột/Hộp KT` độc lập, `Cos`, `Dầm`, `Hộp rèm`.
   - Chế độ **Ngoài trời tương phản cao (Sunlight Mode)** và tự giữ sáng màn hình (**Screen Wake Lock**).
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
