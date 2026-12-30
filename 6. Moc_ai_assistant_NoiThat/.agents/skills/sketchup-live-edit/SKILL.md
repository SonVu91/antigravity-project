---
name: sketchup-live-edit
description: >-
  Use this skill whenever the user asks to directly edit, resize, move, add, or
  inspect parts inside an open SketchUp model via the MỘC Live Bridge
  (http://127.0.0.1:8000/v6/bridge/*).
---

# SketchUp Live Edit via MỘC Live Bridge

## Steps

1. **Kiểm tra kết nối Live Bridge:**
   Gọi `GET http://127.0.0.1:8000/v6/bridge/status` để xác nhận `connected: true` và phiên SketchUp đang chạy.
2. **Kiểm tra model đang active (BẮT BUỘC trước khi sửa):**
   Chạy lệnh Ruby chỉ đọc qua `POST http://127.0.0.1:8000/v6/bridge/commands` (`action: "exec_ruby"`, `capture_after: false`) để lấy `model.title`, `model.path` và danh sách `top_groups`.
   - **An toàn tuyệt đối:** Nếu phát hiện cửa sổ đang mở file mẫu sản xuất gốc (ví dụ chứa `__*. Bep duoi aNhat`, `__ABF_Nesting` hoặc thuộc `library/production_samples/`), **DỪNG NGAY** và báo người dùng chuyển sang file đang vẽ.
3. **Đọc tọa độ bounding box thực tế (mm):**
   Liệt kê chính xác `X:[min,max] Y:[min,max] Z:[min,max]` của các group liên quan trước khi tính toán di chuyển/co kéo để tránh va chạm hoặc lệch trục.
4. **Thực thi sửa live an toàn (1 bước Undo):**
   - Gửi Ruby qua `POST http://127.0.0.1:8000/v6/bridge/commands` với `action: "exec_ruby"`, `operation_name` rõ ràng, và `capture_after: true`.
   - Khi co kéo group hộp có sẵn, ưu tiên dùng `Geom::Transformation` (`make_unique` + scale/translate) để giữ nguyên `material`, `layer` và thuộc tính ABF.
   - Khi thêm tấm mới (như tấm chặn khe cánh, xương chân, giằng treo), gán đúng `material` & `layer` tham chiếu từ group thùng tủ tương ứng.
5. **Xác minh trực quan:**
   Lưu `viewport_base64` ra `output/live_edit_verify.png` và mở kiểm tra bằng `read_file` trước khi báo hoàn thành.
