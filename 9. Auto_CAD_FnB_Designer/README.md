# `9. Auto_CAD_FnB_Designer`

Hệ thống tự động hóa thiết kế CAD 2D cho chuỗi nhà hàng F&B theo kiến trúc **Lai (Python DXF-First Core + AutoCAD 2022 Bridge)**, học quy chuẩn trực tiếp từ kho công trình CAD thực tế, hỗ trợ **2 mô hình Bếp–Quầy** (tách 2 khu & gộp 1 khu chung), **2 chế độ tầng** (tầng trệt & tầng bổ sung), **kế thừa đổi tên thương hiệu nhanh** (VD: *Phở Lý Quốc Sư* → *Phở Bát Đàn*), và **đối chiếu ngược với kho công trình mẫu**.

## Khởi Chạy Nhanh (Web UI Cục Bộ)

Nhấp đúp `run_studio.bat` hoặc chạy:
```powershell
.\.venv\Scripts\uvicorn.exe main:app --reload --port 8190
```
Mở trình duyệt tại: `http://127.0.0.1:8190`

## Các Lệnh CLI Chính
- **Tách `LQS.dwg` & thăm dò:** `.\.venv\Scripts\python.exe scripts\probe_lqs.py`
- **Khai phá quy chuẩn & `master_blocks.dxf`:** `.\.venv\Scripts\python.exe scripts\run_brand_mining.py`
- **Kiểm định toàn hệ thống (`preflight_check` + `pytest`):** `.\.venv\Scripts\python.exe scripts\preflight_check.py`

## Tài Liệu Chuẩn
- Đặc tả kỹ thuật v1.1: [docs/tech_spec_cad_fnb_designer_v1.md](docs/tech_spec_cad_fnb_designer_v1.md)
- Bộ quy chuẩn thương hiệu gốc: [brands/pho_ly_quoc_su/brand_specs/README.md](brands/pho_ly_quoc_su/brand_specs/README.md)
- Template hiện trạng chuẩn: `brands/shared/site_template.dxf`
