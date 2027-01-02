# `9. Auto_CAD_FnB_Designer` (v2.0)

Hệ thống tự động hóa thiết kế CAD 2D cho chuỗi nhà hàng F&B theo kiến trúc **Lai (Python DXF-First Core + AutoCAD 2022 Bridge)**, học quy chuẩn trực tiếp từ kho công trình CAD thực tế, hỗ trợ **2 mô hình Bếp–Quầy** (tách 2 khu & gộp 1 khu chung), **2 chế độ tầng** (tầng trệt & tầng bổ sung), **kế thừa đổi tên thương hiệu nhanh** (VD: *Phở Lý Quốc Sư* → *Phở Bát Đàn*), tự động xuất trọn bộ **10 tờ hồ sơ kỹ thuật T.K.B.V.T.C (`KT-01..KT-10`) + PDF A3 10 trang + `BOQ.xlsx`**, và **đối chiếu ngược với kho công trình mẫu**.

## Web App Live (Sử Dụng Ngay Trên Trình Duyệt & Điện Thoại — Vercel Cloud)

- **Production URL:** https://auto-cad-fnb-designer.vercel.app
- Tự động đồng bộ từ nhánh `main` (Vercel FastAPI + Fluid Compute, `CLOUD_MODE=1`, không cần cài AutoCAD hay Python cục bộ).
- Hỗ trợ đầy đủ: nạp hiện trạng từ App 8 (`.dxf`, `.survey.zip`, `.json`) hoặc nhập kích thước `W × D`, sinh 3 phương án mặt bằng `PA1–PA3`, chỉnh sửa trực tiếp trên Studio 2D, đối chiếu Scorecard 23 công trình mẫu, và xuất tải trực tiếp **10 tờ `KT-01..KT-10` (`.dxf`) + PDF 10 trang A3 (`.pdf`) + `BOQ.xlsx` + ảnh Preview (`.png`)**.

## Khởi Chạy Nhanh (Local — Windows + AutoCAD 2022)

Nhấp đúp `run_studio.bat` hoặc chạy:
```powershell
.\.venv\Scripts\uvicorn.exe main:app --reload --port 8190
```
Mở trình duyệt tại: `http://127.0.0.1:8190` (hỗ trợ mở trực tiếp `.dxf` trong AutoCAD 2022 và cầu nối 1-click `cad_bridge/fnb_studio.lsp`).

## Triển Khai Cloud Miễn Phí (Render Free từ GitHub)

Dự án đã có sẵn cấu hình [render.yaml](render.yaml) (`CLOUD_MODE=1`, `PYTHON_VERSION=3.11.9`, health check `/api/health`) và `requirements.txt` tách riêng `pywin32` cho Windows:
1. Vào [Render Dashboard](https://dashboard.render.com/) → **New +** → **Blueprint** (hoặc **Web Service**) và kết nối repository GitHub.
2. Nếu tạo Web Service thủ công, cấu hình:
   - **Root Directory:** `9. Auto_CAD_FnB_Designer`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - **Environment Variables:** `CLOUD_MODE=1`, `PYTHON_VERSION=3.11.9`
3. Khi chạy trên Cloud Linux, Web UI tự bật **☁ Cloud Mode (PDF/DXF/BOQ)** (ẩn nút mở AutoCAD cục bộ, xuất trọn bộ `.dxf` 10 tờ `KT-01..KT-10`, `.pdf` 10 trang A3 và `BOQ.xlsx` qua trình duyệt).

## Các Lệnh CLI Chính
- **Tách `LQS.dwg` & thăm dò:** `.\.venv\Scripts\python.exe scripts\probe_lqs.py`
- **Khai phá quy chuẩn & `master_blocks.dxf`:** `.\.venv\Scripts\python.exe scripts\run_brand_mining.py`
- **Kiểm định toàn hệ thống (`preflight_check` + `pytest`):** `.\.venv\Scripts\python.exe scripts\preflight_check.py`

## Tài Liệu Chuẩn
- Đặc tả kỹ thuật v2.0 (`KT-01..KT-10`): [docs/tech_spec_cad_fnb_designer_v1.md](docs/tech_spec_cad_fnb_designer_v1.md)
- Bộ quy chuẩn thương hiệu gốc: [brands/pho_ly_quoc_su/brand_specs/README.md](brands/pho_ly_quoc_su/brand_specs/README.md)
- Cầu nối AutoCAD 2022 (`FNB_PLAN` / `FNB_DEPLOY`): [cad_bridge/README_AUTOCAD.md](cad_bridge/README_AUTOCAD.md)
- Template hiện trạng chuẩn: `brands/shared/site_template.dxf`
