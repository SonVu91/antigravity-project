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

## 4. Chuẩn Vàng Học Từ Kho Mẫu & Bố Trí Công Năng (Ưu tiên `project_16` → `project_23`)
- **Nguồn chuẩn ưu tiên:** Khi khai thác quy chuẩn, tinh chỉnh thuật toán hoặc đối chiếu Scorecard cho Phở Lý Quốc Sư, luôn ưu tiên nhóm **8 công trình mới nhất bên phải `LQS.dwg` (`project_16` → `project_23`)** thay vì trộn đều với bản vẽ cũ; bám sát cẩm nang [brands/pho_ly_quoc_su/brand_specs/02_quay_pho_va_bep.md](brands/pho_ly_quoc_su/brand_specs/02_quay_pho_va_bep.md).
- **Quy luật thiết bị bất biến:**
  - **Quầy Ra Đồ 2 lớp:** Mặt ngoài là Bàn Ra Đồ mặt đá, lớp trong là **Nồi Chan + Nồi Chần** (`AT 3P-32A, dây 4×6`) + Kệ Bát Gia Vị.
  - **Bếp Nấu & Hút Mùi:** **Bếp ga CN 2 họng** và **Nồi Xương** (`AT 3P-40A, dây 4×8`, cấp nước cao `1500 mm`) luôn đặt **sát cạnh nhau dưới 1 Chụp Hút Mùi chung (H ≥ 2000 mm)** + **Rãnh thoát sàn `250×200`** nối bể tách mỡ + Bàn Chặt Xương + Tủ Đông + Tủ Mát bếp.
  - **Phân khu bổ trợ:** **Bàn Thu Ngân** luôn ưu tiên gần cửa `LỐI VÀO`; **Bàn Thần Tài** góc cửa & **Tủ Mát Bán Nước** tách riêng ngoài khu khách (có tùy chọn bật/tắt); **Khu Rửa Bát** (Rửa bệt/chậu 2 hố hoặc Máy rửa bát 1m8) tách ẩm ở góc cuối nhà sát WC.
- **Quy luật Khu Bàn Ăn:** Tuyệt đối **không ghép 6–7 bàn liền thành 1 bức tường dài**. Chỉ dùng 2 kiểu chuẩn của 8 mẫu mới: **Bàn 4 kê rời cách đều** (thoáng, sang) hoặc **Cụm 2 bàn 4 ghép nhau 8 chỗ** có lối đi thoáng giữa các cặp + Bàn 2 lấp tường hẹp.

## 5. Quy Chuẩn Kiểm Chứng Trực Quan & Cổng Chạy Riêng
- **Cấm vẽ khối hộp rỗng:** Mọi khu chức năng trên `.dxf` và Web UI 2D phải thể hiện đầy đủ hình học kiến trúc (tường dày, cửa mở có cung, thiết bị bếp/WC/bàn ghế).
- **Cổng riêng & 1-click:** Server cục bộ dùng cổng riêng **`http://127.0.0.1:8190`** (tránh xung đột MOC Studio trên cổng `8000`), khởi động qua `run_studio.bat`; giao diện Web phải cảnh báo rõ nếu mở nhầm Preview HTML tĩnh.
- **Nghiệm thu thực tế:** Sau mọi thay đổi liên quan đến bố cục/DXF/UI, ngoài `pytest`, bắt buộc **render ảnh kiểm chứng từ `.dxf`** và **kiểm tra trực tiếp trên trình duyệt `http://127.0.0.1:8190`** trước khi báo xong.
- **Đầu ra kỹ thuật v2.1:** Bộ hồ sơ T.K.B.V.T.C xuất chuẩn **12 tờ A3 (`KT-01..KT-12`)** dạng `.dxf` + `.pdf` 12 trang + `BOQ.xlsx` (kèm khung vách quây Quầy bếp `50×50`, `KT-08 Mặt bên Quầy bếp`, `KT-12 Bàn thu ngân`, chạy đồng bộ cả Local AutoCAD 2022 lẫn Cloud Linux Render Free).
