# ANTIGRAVITY_RULES.md — BỘ LUẬT CỨNG DỰ ÁN MỘC (v5.5.1)

> **Bắt buộc đọc trước mọi phiên code.** Vi phạm bất kỳ điều nào dưới đây đều bị coi là lỗi kiến trúc và phải sửa lại ngay.

---

## 1. KHÓA PHẠM VI GIAI ĐOẠN (SCOPE LOCK)
1. **GĐ 0–1:** TUYỆT ĐỐI KHÔNG code các tính năng thuộc phụ lục GĐ 2–3 (`docs/proposal_sheet_addon.md`, `agents/sheet_exporter.py`, tra cứu `config/hardware_catalog.json`); chỉ giữ sẵn 3 trường tùy chọn mặc định `None`/rỗng trong `schemas.py` (`hardware_code`, `pending_confirmations`, `drawing_status`).
2. **GĐ 0–3:** TUYỆT ĐỐI KHÔNG code các file/endpoint thuộc GĐ 4 (`learning_engine.py`, `run_weekly_learn.py`, `cloud/` learning endpoints, Telegram bot tự học).
3. Chỉ giữ sẵn:
   * Trường `is_client_custom: bool = False` trong `CabinetSpec`.
   * File nhẹ `agents/text_utils.py` (chuẩn hóa tiếng Việt có `.replace("đ", "d").replace("Đ", "D")` + `display_label_map`).
   * Lưu cặp `initial_spec.json` + `final_spec.json` vào `memory/exports/` khi xuất ở GĐ 2.

---

## 2. LUẬT KIẾN TRÚC & ĐỘC LẬP MÔI TRƯỜNG
1. **1 Bộ Biên Dịch Duy Nhất:** Mọi tính toán hình học, chia khoang, lỗ khoét, MEP và kiểm toán chỉ nằm trong `agents/cabinet_compiler.py` và `agents/design_auditor.py`. Nghiêm cấm tính lại kích thước trong `max_plugin/`, `skp_export_script.rb`, `dxf_exporter.py` hay `bom_estimator.py`.
2. **Tách `max_plugin/` tuyệt đối (Python 3.9.7 thuần):**
   * **0 thư viện ngoài** trong `max_plugin/` (chỉ dùng stdlib `urllib.request`, `json`, `zlib`, `base64` + `pymxs` + `PySide2`).
   * **Cấm** import `requests`, `pydantic`, `shapely`, `ezdxf`, `openpyxl`, `PIL`, hoặc bất kỳ module nào từ `agents.*`.
   * **Cấm** cú pháp Python 3.10+ (`match/case`, `int | str` không có `from __future__ import annotations`, `typing.Self`).
   * Mọi thay đổi trong `max_plugin/` phải pass `pytest tests/test_max_plugin_compat.py`.
3. **Không dùng `cairosvg` trên Windows:** Dùng `Pillow` (`PIL`) để vẽ và xuất ảnh `.png` mặt đứng / Tờ chốt phương án 2D.
4. **Cấm đẩy bí mật lên Git:** Mọi API key, token chỉ đọc từ `.env`; `.gitignore` phải chặn `.env`, `.venv/`, `*.max`, `*.skp`, `logs/`.

---

## 3. LUẬT HỆ TỌA ĐỘ & HÌNH HỌC (`Coordinate Contract v5.5.1`)
1. **Cấm `ProBoolean`:** Chỉ dùng 2 loại hình học: `BOX` và `EXTRUDED_POLY`.
2. **Tâm xoay cố định (`pivot_mode = "MIN_CORNER"`):** Mọi `origin` là góc `(X min, Y min, Z min)` trước khi xoay; `rotation_z` luôn xoay quanh chính điểm `origin`.
3. **Bắt buộc có `extrude_plane`** (`"XY" | "XZ" | "YZ"`) cho mọi `EXTRUDED_POLY`.
4. **Đơn vị tuyệt đối `mm`:**
   * 3ds Max: Kiểm tra `units.SystemType == #millimeters` và `units.SystemScale == 1.0` trước khi đọc/dựng.
   * SketchUp Ruby: Bắt buộc gắn `.mm` cho mọi số đo và kiểm tra `face.normal` trước khi `pushpull`.
   * AutoCAD DXF: Khóa `$INSUNITS = 4`.
5. **Không lưu kép độ dài cạnh:** `segments[i].length` phải khớp khoảng cách Euclid từ `wall_polyline` (sai lệch $\le 0.5\text{mm}$).

---

## 4. LUẬT AN TOÀN 3DS MAX & SKETCHUP
1. **Luồng `PySide2` / `QThread`:**
   * **Main Thread** đọc scene 3ds Max thành `dict` thuần $\rightarrow$ truyền `dict` sang `QThread`.
   * `QThread` **TUYỆT ĐỐI KHÔNG** gọi `pymxs` / `rt`. Chỉ gọi HTTP có `timeout` và phát `Signal(dict)` về Main Thread.
   * Không dùng `thread.terminate()`. Panel phải là singleton (chống mở trùng 2 cửa sổ).
2. **An toàn `pymxs`:** Mọi lệnh dựng/sửa scene phải bọc trong `with pymxs.undo(True, "MOC_Build"):` kèm `try/except/finally` để dọn sạch node dở dang nếu lỗi và luôn bật lại `enableSceneRedraw()`.
3. **Dùng `Dummy` (`MOC_ROOT`):** Không dùng Group lồng Group.
4. **SketchUp 2023 chạy ngầm:**
   * Mỗi job chạy trong thư mục riêng `C:\Temp\moc_skp_job\<job_id>\` (`os.makedirs(..., exist_ok=True)`).
   * Lưu ép `Sketchup::Model::VERSION_2020` $\rightarrow$ xác nhận file `size > 0` $\rightarrow$ ghi `SUCCESS.flag.tmp` rồi rename sang `SUCCESS.flag`.
   * Python chờ `2s` sau `SUCCESS.flag`, nếu chưa thoát thì kill **đúng PID vừa spawn**.

---

## 5. LUẬT KIỂM THỬ BẮT BUỘC TRƯỚC KHI BÁO XONG
Trước khi báo hoàn thành bất kỳ task nào, phải chạy và pass:
1. `pytest tests/test_max_plugin_compat.py` (kiểm tra AST Python 3.9 + cấm import ngoài).
2. `pytest tests/test_ir_invariants.py` (kiểm tra tổng chiều dài khoang + nẹp = cạnh, không kích thước âm, mọi `mep_points` có `ref_z`, không lỗ khoét đâm vách).
3. Kiểm tra `/health` trả về `{"app": "moc_builder", "version": "5.5.1"}`.