# AGENTS.md — Quy ước làm việc cho dự án `9. Auto_CAD_FnB_Designer`

## 1. Tài liệu chuẩn
- Luôn đọc [docs/tech_spec_cad_fnb_designer_v1.md](docs/tech_spec_cad_fnb_designer_v1.md) trước khi phân tích, sửa lỗi hoặc triển khai tính năng mới.

## 2. Phân quyền Brain & Hands
- **Gemini Web ("Não"):** Phân tích báo cáo trích xuất, chốt quy chuẩn `brand_specs/*.md`, viết đặc tả tác vụ `docs/specs/task_XX.md`.
- **Antigravity ("Tay"):** Thực thi code theo đặc tả, chạy `pytest`, xác nhận mở sạch `.dxf` và báo cáo.

## 3. Quy chuẩn bất biến
- **Tuyệt đối không ghi đè** vào file gốc trong `thu vien cad/` hay `brands/*/raw_dxf/`.
- Mọi file trung gian / đầu ra sinh ra đều ghi vào `output/` hoặc `brands/<brand>/extracted/`.
- Khi commit Git trong Monorepo, **chỉ `git add` trong phạm vi thư mục `9. Auto_CAD_FnB_Designer/`**, không chạy `git add .` ở gốc monorepo.
- Luôn chạy `.\.venv\Scripts\pytest.exe -v` đạt `PASS` trước khi báo hoàn thành.
