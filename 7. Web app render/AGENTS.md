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
  - **Khi chạy song song 2 dự án (Slot 1 & Slot 2):** CHỈ `git add` các file nằm trong đúng thư mục dự án của mình (tuyệt đối không dùng `git add .` hoặc chạy `sync_push.bat` khi Slot kia đang dở việc).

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
