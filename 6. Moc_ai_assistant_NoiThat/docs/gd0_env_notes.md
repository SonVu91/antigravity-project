# Ghi Chú Môi Trường Nghiệm Thu GĐ 0 (`gd0_env_notes.md`)

> Tài liệu tham chiếu thực nghiệm trên máy PC triển khai để phục vụ **GĐ 1 (`cabinet_compiler.py` & `max_plugin/`)** và **GĐ 2 (SketchUp `.skp` / DXF / BOM)**.

---

## 1. Kết quả `probe_max_env.py` trong GUI 3ds Max 2023
Chạy trực tiếp qua MAXScript Listener (`python.ExecuteFile @"E:\Antigravity\6. Moc_ai_assistant_NoiThat\probe_max_env.py"`):

```json
{
  "python_version": "3.9.7",
  "python_full": "3.9.7 (remotes/origin/adsk-contrib/3dsmax/cpython-3.9.7:f86b13763a7, Nov  1 2021, 09:14) [MSC v.1916 64 bit (AMD64)]",
  "executable": "C:\\Program Files\\Autodesk\\3ds Max 2023\\3dsmax.exe",
  "pymxs_available": true,
  "pyside2_available": true,
  "qtmax_available": true,
  "main_window_available": true,
  "units_system_type": "millimeters",
  "units_system_scale": 1.0,
  "units_mm_ok": true,
  "corona_available": true,
  "corona_classes": ["Corona"],
  "errors": []
}
```

* **Trạng thái:** `#success` — `0` lỗi, đầy đủ `pymxs`, `PySide2`, `qtmax.GetQMaxMainWindow()`, `Corona 9`, hệ đơn vị chuẩn `millimeters` (`SystemScale = 1.0`).
* **Lưu ý về cổng mạng & batch mode:**
  * Máy đang có `[Antigravity] 3ds Max 2023 Bridge` (Dự án 5) chạy ở `http://127.0.0.1:8082`; MỘC dùng cổng `:8000` nên không xung đột.
  * `3dsmaxbatch.exe` trên máy báo `ADLSDK_STATUS_LICENSE_NOT_CHECKED_OUT` ở chế độ batch không giao diện — mọi kiểm thử `pymxs` / UI Panel ở GĐ 1 sẽ chạy trực tiếp trong GUI `3dsmax.exe`.

---

## 2. Phát hiện kỹ thuật SketchUp 2023 (Áp dụng cho GĐ 2)
1. **Thứ tự tham số CLI bắt buộc:** Trên SketchUp 2023 Windows, phải copy template chuẩn (`Temp01a - Simple.skp`) sang file có quyền ghi `seed.skp` trong thư mục job `C:\Temp\moc_skp_job\<job_id>\` và truyền **`seed.skp` TRƯỚC `-RubyStartup <script.rb>`**:
   ```text
   SketchUp.exe "<job_dir>\seed.skp" -RubyStartup "<job_dir>\skp_export_script.rb"
   ```
   Nếu thiếu `seed.skp` hoặc đặt sai thứ tự, SketchUp dừng ở màn hình Welcome và không chạy `-RubyStartup`.
2. **Định mức thời gian khởi động & Timeout GĐ 2:**
   * Máy hiện cài **31 plugin SketchUp** nên mỗi lần spawn tiến trình mất khoảng **`~35s`** để nạp xong và xuất file.
   * **Khuyến nghị GĐ 2:** Đặt timeout mặc định cho `/export/skp` ở mức **`90s`** (giữ cơ chế `SUCCESS.flag.tmp` → rename `SUCCESS.flag` → chờ tối đa `2s` → kill đúng PID vừa spawn).
3. **Xác minh chất lượng hình học `.skp`:**
   * Header file nhị phân xác nhận đúng phiên bản **`{20.0.1}` (`Sketchup::Model::VERSION_2020`)**.
   * Khối thử `600×600×820mm` mở lại trong SketchUp Pro 2023 nằm chuẩn gốc `(0,0,0)` theo góc `MIN_CORNER` và đúng hướng pháp tuyến mặt ngoài (màu trắng, không bị lộn mặt nhờ kiểm tra `face.normal.z < 0`).
4. **2 lỗi popup chặn chạy ngầm trên PC đã được xử lý triệt để:**
   * Đã sửa 13 đường dẫn đỏ `File Locations` (trỏ sang user cũ `quan 3s` / `SketchUp 2021`) trong `PrivatePreferences.json` (có bản sao lưu `PrivatePreferences.json.bak_gd0`).
   * Đã đổi tên vô hiệu hóa plugin hết hạn `afu_ht_toolbar_free.rb` → `afu_ht_toolbar_free.rb.disabled_expired` để triệt tiêu hộp thoại `Load Errors`. Kết quả chạy không cần tương tác đạt `PASS` cả 2 tình huống (`~36–42s`, tự thoát sạch).

---

## 3. Xác nhận tách biệt môi trường `.venv`
* `.venv` nằm cục bộ tại `E:\Antigravity\6. Moc_ai_assistant_NoiThat\.venv` (được tạo từ `C:\Program Files\Autodesk\3ds Max 2023\Python\python.exe` với `include-system-site-packages = false`).
* Toàn bộ thư viện trong `requirements-moc.txt` (`fastapi`, `uvicorn`, `pydantic`, `shapely`, `Pillow`, `pytest`, `httpx`) chỉ cài vào `.venv\Lib\site-packages`, **tuyệt đối không cài bất kỳ gói nào vào thư mục Python gốc của 3ds Max 2023**.
* Đường dẫn dự án có dấu cách (`6. Moc_ai_assistant_NoiThat`) nên mọi lệnh CLI và `start_builder.bat` đều bọc ngoặc kép `"..."`.
