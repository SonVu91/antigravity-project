# Hướng Dẫn Cầu Nối 1-Click AutoCAD 2022 (`fnb_studio.lsp`)

1. **Khởi động Server cục bộ:** Chạy file `run_studio.bat` tại thư mục gốc `9. Auto_CAD_FnB_Designer` (server chạy trên `http://127.0.0.1:8190`).
2. **Nạp AutoLISP vào AutoCAD 2022:**
   - Gõ lệnh `APPLOAD` trên AutoCAD 2022.
   - Chọn file `cad_bridge\fnb_studio.lsp` rồi bấm **Load**.
   - *(Khuyến nghị)* Bấm **Contents...** trong mục **Startup Suite** và thêm `fnb_studio.lsp` để AutoCAD tự nạp mỗi lần mở.
3. **Sử dụng 2 lệnh Round-Trip:**
   - **`FNB_PLAN`**: Mở bản vẽ hiện trạng → gõ `FNB_PLAN` → tự xuất file tạm R2018 (không ghi đè DWG gốc), sinh phương án và tự mở Phương án #1 trong AutoCAD để KTS chỉnh tay.
   - **`FNB_DEPLOY`**: Sau khi KTS kéo chỉnh xong mặt bằng trên AutoCAD → gõ `FNB_DEPLOY` → tự sinh trọn bộ `KT-01..KT-10` (10 tờ A3 `.dxf`) + `PDF A3 10 trang` + `BOQ.xlsx` vào `output/cad_bridge/<session_id>/` và mở ngay file `KT-01..KT-10` (`.dxf`) trong AutoCAD.
4. **Đổi thư mục cài đặt (nếu khác ổ `E:`):** Mở `fnb_studio.lsp` và sửa biến `*FNB_PROJECT_ROOT*` ở đầu file.
