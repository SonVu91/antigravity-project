# Raw Avaturn `.glb` Import Folder

Đặt file `.glb` thô tải từ **Avaturn Studio** (https://hub.avaturn.me/) vào thư mục này với đúng tên:
- `teacher-emma.glb` (tạo từ ảnh `app/public/avatars/teacher-emma.png`)
- `teacher-leo.glb` (tạo từ ảnh `app/public/avatars/teacher-leo.png`)

## Hướng dẫn 3 bước xuất chuẩn siêu thực từ Avaturn Studio
1. Mở [Avaturn Hub / Studio](https://hub.avaturn.me/) -> đăng nhập -> chọn **Create Avatar** -> **Upload Selfie / Photo** rồi tải ảnh `teacher-emma.png` (và làm tương tự cho `teacher-leo.png`).
2. Tinh chỉnh kiểu tóc & trang phục giáo viên lịch sự (áo sơ mi / blazer / áo len gọn gàng giống ảnh gốc).
3. Bấm **Export / Download `.glb`** (Avaturn mặc định đã nhúng sẵn **52 ARKit Blendshapes + 15 Oculus Visemes** + xương đầu/cổ/mắt), sau đó lưu 2 file vào thư mục `app/public/models/raw/` này.

## Tối ưu tự động & đưa vào ứng dụng (1 lệnh)
Chạy từ thư mục `app/`:
```bash
npm run avatar:import-raw
```
Lệnh này sẽ tự động:
- Nén geometry bằng **Meshopt** (giữ nguyên 100% xương & 52 ARKit + 15 Oculus Visemes).
- Chuyển texture sang **WebP** (da mặt & mắt giữ **2048px**, quần áo/phụ kiện **1024px**) giảm dung lượng xuống ~4–6 MB cho 60fps trên điện thoại/tablet.
- Chạy kiểm định tự động và xuất thẳng ra `app/public/models/teacher-emma.glb` & `teacher-leo.glb`.
