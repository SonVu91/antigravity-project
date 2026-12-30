# Quy ước phối hợp: Gemini Web (Brain) + Antigravity (Hands)

Tệp này áp dụng cho dự án con trong Monorepo `E:\Antigravity` khi vận hành cùng `gemini-hands` MCP.

## 1. Phân quyền tuyệt đối
- **Gemini Web ("Não" — qua `gemini-hands` MCP):**
  - Được phép: đọc mã nguồn (`workspace_context`, `code_outline`, `read_file`, `grep_search`, `find_by_name`, `execute`), chạy lệnh kiểm tra chỉ đọc (`git status`, `git diff`, `git log`).
  - **CHỈ ĐƯỢC GHI** vào thư mục `docs/specs/` (ví dụ: `docs/specs/task_01.md`).
  - **KHÔNG** trực tiếp sửa mã nguồn hay commit Git.
- **Antigravity ("Tay" — thực thi cục bộ):**
  - Đọc đúng tệp `docs/specs/task_XX.md` được giao và chỉ sửa các tệp trong mục **Danh sách file được phép sửa**.
  - Chạy bộ test chỉ định, ghi kết quả ra `docs/reports/report_XX.md`, và commit Git khi `PASS`.

## 2. Quy tắc tiết kiệm ngữ cảnh & token
- Đầu mỗi phiên, Gemini Web gọi `workspace_context` trước (không dựa vào cache `initialize`).
- Ưu tiên `code_outline` để định vị hàm/dòng trước khi gọi `read_file` cả tệp dài.
- Nếu dự án có tài liệu đặc tả chuẩn (`docs/tech-document-final.md`, `SRS.md`, ...), Gemini Web đọc và **trích đúng mục/số dòng liên quan** vào `docs/specs/task_XX.md` để Antigravity không phải đọc lại cả tệp lớn.
- Mỗi `task_XX.md` chỉ giải quyết **1 mục tiêu rõ ràng** và giới hạn **tối đa 5 file được phép sửa**.

## 3. Quy tắc cắt lỗ (Circuit Breaker) cho Antigravity
- Khi chạy test bị lỗi, Antigravity được phép tự sửa tối đa **2 lần**.
- Nếu gặp lỗi nằm ngoài phạm vi SPEC hoặc sửa 2 lần vẫn `FAIL`: **DỪNG NGAY**, không tự mày mò thêm. Ghi nguyên nhân và **30 dòng log lỗi cuối** vào `docs/reports/report_XX.md` để trả về Gemini Web chẩn đoán.

## 4. Nghiệm thu & Cập nhật đặc tả chuẩn
- Antigravity chịu trách nhiệm chạy test và dán log `PASS` thực tế (hoặc 30 dòng cuối nếu `FAIL`) vào `docs/reports/report_XX.md`.
- Gemini Web nghiệm thu bằng cách đọc `docs/reports/report_XX.md` + chạy `git diff`; không chạy lại toàn bộ bộ test trừ khi phát hiện dấu hiệu bất thường.
- Chỉ cập nhật tài liệu đặc tả chuẩn bằng chỉnh sửa cục bộ (**surgical edit**) sau khi chốt xong mốc và test đã `PASS`.
- Luôn chạy `gemini-hands` ở chế độ an toàn mặc định trên Windows (**không bật `--yolo`**).

## 5. Quy chuẩn thi công xưởng MỘC & Sửa Live SketchUp
- **Luôn tra mẫu xưởng trước khi đề xuất/sửa kết cấu:** Trước khi chỉnh thông số hoặc dựng mới chi tiết tủ (bếp, áo, TV, lavabo, tủ rượu), bắt buộc đọc tài liệu chuẩn tại `docs/workshop_specs/` (đúc rút từ 14 file ABF thực tế trong `library/production_samples/`). Không tự đoán số đo nếu đã có trong mẫu xưởng.
- **Chuẩn kết cấu Tủ Bếp, Tủ Áo & Các hệ tủ mặc định (MỘC v6):**
  1. **Hồi phủ ngoài cùng nguyên tấm:** Tất cả các hệ tủ (bếp, tủ áo, v.v.), hồi ngoài cùng (dù phẳng hay bo cong) luôn là **hồi phủ (`MDF_CANH`) sâu bằng mặt cánh tủ** (`carcass_d + door_gap + t`), kéo liền kịch từ dưới lên trên (Bếp dưới: sàn `Z = 0` lên sát mặt đá; Bếp trên + Tủ kho + Phào trần cùng sâu `350mm`: đáy cánh tủ trên kịch trần; Tủ áo: sàn `Z = 0` kịch trần); mép cánh/ngăn kéo/phào nóc ngoài cùng thu gọn lọt trong hồi phủ (0 va chạm AABB).
  2. **Phào trần bằng mặt cánh tủ:** Tấm mặt trước phào trần (`TOP_FILLER_FRONT`) đặt tại `y = carcass_d + door_gap` để phẳng tuyệt đối `0.00mm` với mặt cánh tủ; tủ kho kịch trần ưu tiên phương án **phẳng tủ bếp trên sâu `350mm`** (kèm tùy chọn `600mm` phẳng tủ lạnh hoặc không làm).
  3. **Khe móc tay `25mm` vát 45° giữa 2 khối xếp chồng:** Giữa Tủ bếp trên T1 ↔ Tủ kho T2 và Tủ áo dưới ↔ Tủ áo trên (chế độ không tay nắm), cánh khối trên luôn dùng `DOOR_BEVELED_45` (`bevel_edge="BOTTOM"`) nâng đáy `25mm` tạo khe móc tay rõ ràng.
  3b. **Khớp nối 2 khối trên – dưới thanh chặn `60mm` (`Khach bep aTruong`):** Mọi hệ tủ 2 tầng cùng chiều sâu (tủ áo, tủ kho, tủ lạnh, bếp T1–T2 cùng sâu `350mm`) **bỏ tấm đáy riêng** khối trên (đặt thẳng lên nóc khối dưới) + gắn **thanh chặn khe trước `60mm` (`MDF_THUNG`)** + **thanh giằng sau `60mm`**. Riêng T2 nhô sâu hơn T1 vẫn giữ đáy kín che gầm nhô + thanh chặn `60mm` tại khe móc.
  4. **Tách khối khoang hút mùi (`HOOD` — `SX Bep aNguyen`):** Bắt buộc tách Tủ trên T1 thành **2 khối trái/phải**, **0 đáy thấp dưới máy hút mùi**, **cắt dừng thanh LED gầm** ở 2 khối hai bên; ở giữa đặt **đáy nâng cao `+70mm`** + nóc + hậu `8mm` + **2 cánh gỗ nâng đáy `70mm`** bắt bản lề trực tiếp vào hồi 2 khối kế bên (chỉ áp dụng tầng `UPPER`, không áp dụng `CEILING`).
  5. **Góc giao chữ L `90°` & Tủ góc 2 cánh (`SX Bep aNguyen`):** Nẹp góc chữ L mặc định **`25mm`** (`20–30mm`), đặt thụt âm bằng mặt thùng (`y = carcass_d - t`), bỏ đáy thừa góc T2 khi cùng sâu, rãnh LED gầm T1 dừng gọn trước góc giao. Khi khoang góc mở rộng, phần góc chết đóng tấm mù (`_CORNER_BLIND_PANEL`), mặt thoáng `>= 550mm` tự chia 2 cánh mở.
  6. **Kết cấu lõi xưởng:** Len chân trước bằng mặt trước thùng tủ ghép đôi `2 × t`; chặn khe trên `80mm` ghép đôi `2 × t`, chặn khe giữa ngăn kéo `60mm`; dải khoang `> 2400mm` tự tách khối hồi kép `2 × t`; tủ trên T1/T2 có 2 thanh giằng treo tường sau `60mm` (trừ khoang hút mùi).
  7. **Khối Tủ lạnh Side-by-Side tiêu chuẩn (`Khach bep aTruong`):** Mặc định lọt lòng **`1000 × 1800 × sâu hồi 700mm`** (tách 2 hồi tại khớp nối tránh vượt khổ `2440mm`); nhập KT máy tự cộng **`+80R / +40C`, `sâu = max(700, sâu_máy)`** (ghi rõ lọt lòng giữ nguyên). Hốc dưới để trống hậu + **3 thanh giằng sau `80mm`** (đáy–giữa–đỉnh); khoang giữa hậu `8mm`, **khóa đỉnh bằng đỉnh T1** (`upper_z1`), 1 cánh lật ngang (`>550mm` chuyển 2 cánh mở); khối trên nối `60mm` + 2 cánh mở vát `45°` + phào chữ U; mặc định **đầu trái** (tùy chọn **đầu phải**).
- **Chuẩn Giao diện 2D CAD & Tờ Chốt Phương Án:**
  1. Khung xem trước 2D tách riêng cột phải toàn chiều cao, bắt buộc giữ **tỉ lệ 1:1 (`scaleX === scaleY`)**, mặc định **tự động `Vừa khung`**, hỗ trợ **cuộn chuột để phóng to/thu nhỏ**, cỡ chữ to rõ kèm nền trắng mờ để đường nét đứt mở cánh không cắt ngang chữ.
  2. Tờ xuất chốt 2D (`Xuất Tờ 2D + MEP`) theo bố cục **4-trong-1 khổ A3 ngang** (`1·Mặt đứng`, `2·Mặt cắt A-A qua chậu`, `3·Mặt cắt B-B qua bếp`, `4·Mặt bằng`, `Chú thích phụ kiện & Chờ chốt`), mặc định gắn nhãn **`CHƯA KHÓA CẮT`** và có nút tải ảnh PNG nét cao gửi Zalo.
  3. **Bắt buộc đồng bộ 100% 2D ↔ 3D:** Mọi thay đổi kết cấu trong `universal_engine.py` phải cập nhật đồng bộ cả `index.html` lẫn `bom_mep_exporter.py` — luôn vẽ rõ **hồi phủ ngoài cùng `17mm`**, tầng `KHO` vẽ đúng **1–2 cánh mở ngang** như 3D (chỉ vẽ cánh lật cho khoang thực sự dùng cánh lật), và thể hiện đủ khối Tủ lạnh / Hút mùi tách khối.
- **Sửa trực tiếp model đang mở trong SketchUp:** Khi người dùng yêu cầu sửa/co kéo trên file SketchUp đang mở, kích hoạt skill `sketchup-live-edit` để chỉnh live qua MỘC Live Bridge (không chỉ sửa code Python) và **tuyệt đối không ghi đè vào các file mẫu gốc** (như `Bep aNhat sx.skp`).
