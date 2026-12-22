# SPEC: Task XX — <Tên ngắn gọn của nhiệm vụ>

- **Dự án:** `<Tên thư mục dự án>`
- **Mục tiêu (1–2 câu):** `<Mô tả chính xác kết quả cần đạt>`
- **Tham chiếu đặc tả chuẩn (nếu có):** `<vd: docs/tech-document-final.md#L120-L155 hoặc Không có>`

## 1. Phạm vi file được phép sửa (tối đa 5 file)
- `<đường-dẫn-tương-đối-1>`
- `<đường-dẫn-tương-đối-2>`

## 2. Các bước logic cần thực hiện
1. `<File 1 — hàm/dòng cụ thể>`: `<Mô tả chính xác thay đổi>`
2. `<File 2 — hàm/dòng cụ thể>`: `<Mô tả chính xác thay đổi>`

## 3. Lệnh kiểm chứng & Tiêu chí hoàn thành
- **Lệnh test:** `<vd: pytest tests/test_xxx.py -q>`
- **Tiêu chí PASS:**
  - [ ] Toàn bộ lệnh test trên trả về `PASS` (exit code 0).
  - [ ] Không sửa file nào ngoài danh sách mục 1.
  - [ ] Ghi kết quả ra `docs/reports/report_XX.md` và commit Git (nếu `PASS`).

## 4. Ghi chú cho Antigravity (Circuit Breaker)
- Tối đa **2 lần** thử sửa nếu test fail. Quá 2 lần hoặc phát sinh lỗi ngoài phạm vi: **dừng ngay**, ghi 30 dòng lỗi cuối vào `docs/reports/report_XX.md` và không commit.
