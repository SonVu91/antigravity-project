# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN — MỘC v6.5 (HYBRID ARCHITECTURAL & AGENTIC SKETCHUP)

> **Phiên bản:** `v6.5` (Mở rộng trực tiếp trên nền `MỘC v6.0` — `202/202 pytest PASS`, không phá vỡ bất kỳ tính năng ABF/BOM/MEP nào đã chốt)  
> **Ngày chốt thiết kế:** 27/12/2026  
> **Triết lý cốt lõi:** **Kiến trúc Lai 2 Tầng + `MocGeo` Ruby SDK (Không cài OpenClaw)** — Giữ nguyên 100% lõi Parametric + Catalog + AABB Gate + ABF CNC của MỘC v6 cho 4 hệ tủ sản xuất, đồng thời bổ sung Tầng 2 Agentic để dựng **toàn bộ hạng mục kiến trúc & nội thất thực chiến** (tường xây/ô cửa, vách trang trí bo cong nhiều lớp, rải lam bám đường cong, phào chỉ `FollowMe`, trần thạch cao giật cấp khe LED, cầu thang, đồ rời đặc thù) và sửa trực tiếp trên đối tượng đang chọn trong SketchUp 2023.

---

## 1. 7 QUYẾT ĐỊNH KIẾN TRÚC BẤT BIẾN (ĐÃ CHỐT)

1. **Kiến trúc Lai 2 Tầng (Hybrid):**
   - **Tầng 1 (Core Parametric — Giữ nguyên MỘC v6):** `universal_engine.py` + `auto_solver.py` + `catalog_loader.py` + Zero-Overlap AABB Gate + ABF CNC + BOM + MEP 2D cho 4 hệ tủ chính (Bếp, Áo, Kệ TV, Lavabo).
   - **Tầng 2 (Architectural & Agentic — Mới):** Dựng tổng lực toàn bộ tường, vách bo cong nhiều lớp, lam gỗ, phào chỉ, nẹp inox, trần giật cấp, cầu thang, đồ đặc thù & chỉnh sửa trực tiếp trên `Selection`.
2. **Dual-Brain AI:**
   - Dùng **Gemini API** tích hợp sẵn trong FastAPI `:8000` cho trải nghiệm chat & dựng tức thì ngay trong SketchUp.
   - Mở sẵn **Live Bridge** cục bộ để **Antigravity** kết nối thẳng vào SketchUp khi cần xử lý ca khó, tự soi ảnh viewport hoặc viết/chuẩn hóa hàm mới không tốn chi phí API ngoài.
3. **An toàn tuyệt đối & Vòng lặp `REV.01 → REV.02`:**
   - Phòng thủ **2 lớp** (Python Static Validator + Ruby Sandbox trong SketchUp): chặn lệnh hệ thống (`system`, `` `...` ``, `%x`, `exec`, `spawn`, `IO.popen`, `Open3`, `File.delete/unlink`, `FileUtils.rm`, `Dir.rmdir`, `Net::HTTP`, `Socket`, `UI.openURL`, `model.save`, `model.close`, `entities.clear!`, `exit`, `abort`).
   - 100% bọc `model.start_operation(..., true)` để mỗi lệnh/đoạn dựng luôn hoàn tác sạch trong **1 bước `Ctrl+Z`**.
   - Vòng lặp bán tự động: tự vá lỗi Ruby tối đa **2 vòng** (Circuit Breaker); có công tắc bật/tắt **"AI tự soi ảnh & chỉnh REV.02"** cho các hình khối phức tạp.
4. **Thư viện Hàm có tham số (`library/ruby_skills/`):**
   - Nút `⭐ Lưu thành Hàm Xưởng` đóng gói hàm Ruby đã duyệt thành hàm nhận tham số + metadata JSON + ảnh thumbnail chụp từ viewport.
   - Lần sau Router ưu tiên gọi lại từ `library/ruby_skills/` (`< 1s`, 0 tốn token) trước khi nhờ AI viết mới; tự đồng bộ 2 PC qua Git.
5. **Smart Router bảo vệ chuẩn ABF:**
   - Tủ dựng bởi Tầng 1 tự gắn metadata ẩn trên `root_grp` (`attribute dictionary "MOC_V6"` gồm `tier=1`, `cabinet_id`, `cabinet_type`, `is_abf_protected=true`, `spec_json`).
   - Chọn tủ Tầng 1 để sửa → Router định tuyến về lõi Tầng 1, giữ 100% chuẩn ABF/BOM/MEP.
   - Chọn khối tự do / mặt tường / đường cong / nhóm nét CAD 2D → chạy Tầng 2 Ruby với Layer/Vật liệu xưởng (mặc định tag `8. Trang tri / Phao chi`, không ép gắn thuộc tính cắt CNC ABF cho khối điêu khắc/phào/cầu thang).
6. **Giao diện 2 cửa sổ / 2 nút Toolbar trong SketchUp:**
   - Giữ nguyên cửa sổ rộng `MỘC Studio` (`1160 × 760`) cho Sơ đồ 2D mặt đứng & Tab AI Render.
   - Thêm cửa sổ nổi gọn góc phải `MỘC Agent` (`~380 × 640`) cho chat tự nhiên, kéo thả ảnh mẫu/mặt bằng, chip hiển thị đối tượng đang chọn, công tắc `Tự soi ảnh REV.02`, nút `⭐ Lưu Hàm` và trạng thái Live Bridge.
7. **Bridge Hub nội bộ trên FastAPI `:8000` (Không cài OpenClaw):**
   - Nhúng thẳng hàng đợi lệnh `/v6/bridge/*` vào FastAPI `:8000` (`start_builder.bat`), giữ 100% `127.0.0.1` localhost và thiết kế REST API mở sạch để sau này có thể nối Dự án 5 (`LAN Cloud`) nếu cần điều khiển từ xa.

---

## 2. SƠ ĐỒ KIẾN TRÚC & LUỒNG DỮ LIỆU

```text
 [SketchUp 2023]                                           [Antigravity (Local)]
  ├─ MỘC Studio (1160×760): Builder 2D · AI Render            │
  └─ MỘC Agent (380×640 gọn góc phải)                         ▼
                │                                    [scripts/su_bridge.py]
                ▼                                             │
 ┌────────────────────────────────────────────────────────────┘
 ▼
 [FastAPI :8000 — agents/bridge_hub.py + agents/v6_api.py]
  • Hàng đợi lệnh thread-safe `/v6/bridge/*` (hỗ trợ đồng bộ wait_timeout_s & bất đồng bộ)
  • Static Ruby Security Validator (Lớp phòng thủ 1)
  • Smart Router + Skill Manager + Dual-Brain (GĐ C)
                │
                ▼  (Sketchup::Http::Request bất đồng bộ — không bao giờ treo SketchUp)
 [moc_sketchup_plugin/moc_studio/]
  • live_bridge.rb       : Poller heartbeat 0.8s (backoff 3s khi offline) + Dispatcher
  • selection_reader.rb  : Deep Selection Reader (Face, Edge/Curve, CAD 2D, Box, MOC_V6 tag)
  • ruby_sandbox.rb      : Lớp phòng thủ 2 + SandboxContext + 1-step Ctrl+Z + Viewport Capture
  • moc_geo.rb (GĐ B)    : 4 trụ cột SDK hình học kiến trúc
```

---

## 3. HỢP ĐỒNG KỸ THUẬT MỘC v6.5 (ĐÃ HOÀN THÀNH & KIỂM THỬ SỐNG SKETCHUP 2023)

### 3.1. Endpoints `/v6/bridge/*` (`agents/bridge_hub.py`)
| Method & Path | Vai trò |
| :--- | :--- |
| `GET /v6/bridge/status` | Trả trạng thái kết nối các phiên SketchUp (`connected`, `sketchup_version`, `model_title`, `last_heartbeat_at`), số lệnh chờ. |
| `POST /v6/bridge/heartbeat` | SketchUp gửi nhịp tim định kỳ và nhận ngay danh sách `commands[]` đang chờ thực thi (1 vòng HTTP cho cả 2 việc). |
| `POST /v6/bridge/commands` | Client (Antigravity CLI / MỘC Agent / LAN Cloud) đẩy lệnh (`ping`, `get_selection_context`, `get_scene_summary`, `exec_ruby`, `capture_viewport`, `undo_last`). Hỗ trợ `wait_timeout_s` (`0..60s`) để chờ kết quả đồng bộ. |
| `GET /v6/bridge/commands/{command_id}` | Tra cứu trạng thái, kết quả, lỗi, traceback & ảnh viewport của lệnh. |
| `POST /v6/bridge/commands/{command_id}/result` | SketchUp báo cáo kết quả thực thi về Hub và đánh thức caller đang chờ. |
| `GET /v6/bridge/history` | Lịch sử 20 lệnh gần nhất (ẩn chuỗi `viewport_base64` để gọn JSON). |
| `POST /v6/bridge/validate_ruby` | Kiểm tra tĩnh 1 đoạn mã Ruby trước khi gửi thực thi. |

### 3.2. Deep Selection Reader (`selection_reader.rb`)
`MocStudioV6::SelectionReader.read_context(model)` trả về cấu trúc thống nhất (100% đơn vị `mm`):
- `ok`, `selection_count`, `selection_kind` (`empty | moc_tier1_cabinet | face | curve_path | cad_2d_group | group_or_component | mixed`)
- `bounds`: `{ w, d, h, x, y, z }` (tương thích ngược hoàn toàn với `read_selection_bounds`)
- `moc_tier1`: `{ cabinet_id, cabinet_type, is_abf_protected, spec }` nếu chọn trúng tủ Tầng 1
- `faces[]`: tối đa 20 mặt gồm `area_mm2`, `normal`, `plane_orientation`, `center_mm`, `width_mm`, `height_mm`, `outer_loop_mm`, `inner_loops_mm`, `material_name`, `layer_name`
- `paths[]`: các đường dẫn từ `Edge`/`Curve`/`ArcCurve` nối liên tục (`is_arc`, `is_closed`, `radius_mm`, `length_mm`, `points_mm`)
- `groups[]`: thông tin `Group`/`ComponentInstance` gồm `name`, `layer_name`, `bounds_mm`, `is_cad_2d`, `cad_segments_mm` (tối đa 200 đoạn cho nhóm nét CAD phẳng)

### 3.3. Metadata Tầng 1 trên SketchUp Group (`MOC_V6`)
- `POST /v6/build_payload` đính kèm thêm khóa `moc_v6_spec` (JSON nguyên bản của `CabinetSpec`).
- `MocStudioV6.build_in_sketchup` ghi lên `root_grp`:
  - `root_grp.set_attribute("MOC_V6", "tier", 1)`
  - `root_grp.set_attribute("MOC_V6", "cabinet_id", ...)`
  - `root_grp.set_attribute("MOC_V6", "cabinet_type", ...)`
  - `root_grp.set_attribute("MOC_V6", "is_abf_protected", true)`
  - `root_grp.set_attribute("MOC_V6", "spec_json", JSON.generate(spec))`

### 3.4. CLI Cầu nối Antigravity (`scripts/su_bridge.py`)
Các lệnh chuẩn:
- `python scripts/su_bridge.py status`
- `python scripts/su_bridge.py selection`
- `python scripts/su_bridge.py scene`
- `python scripts/su_bridge.py capture --out output/bridge_view.png`
- `python scripts/su_bridge.py exec --code "..." --op "MOC Build" --capture output/view.png`
- `python scripts/su_bridge.py exec --file path/to/script.rb --op "MOC Build"`
- `python scripts/su_bridge.py undo`

### 3.5. Lõi `MocGeo` Ruby SDK — 4 Trụ cột (GĐ B)
- **Lõi toán & đường dẫn (`moc_geo.rb`):** `fillet_polyline_2d` (bo cong nhiều lần tại nhiều đỉnh, tự kẹp bán kính an toàn `<= 45%` cạnh kề), `offset_polyline_2d` (có `miter_limit` chống văng đỉnh), `sample_along_2d_path`, `add_clean_face` (chống ngược mặt), `extrude_polygon_z`, `build_ribbon_solid`.
- **Trụ cột 1 (`moc_geo/curved_walls.rb`):** `curved_wall_layers` (vách bo cong đa lớp giật cấp + khe LED `ABF_LED7`), `slat_array_along_curve` (rải lam vuông/`half_round` bám cung cong), `rounded_box`.
- **Trụ cột 2 (`moc_geo/moldings_ceiling.rb`):** `extrude_profile_along_path` (`FollowMe` hệ trục `(T, U, V)` + 8 `PROFILE_PRESETS`), `molding_frame` (áp theo `wall_normal`), `ceiling_tray` (tự chuẩn hóa chiều CCW, hỗ trợ bo góc lõi + gờ khe hắt sáng + LED `ABF_LED7`).
- **Trụ cột 3 (`moc_geo/walls_openings.rb`):** `wall_with_openings` (trổ cửa đi/sổ/vòm `rect|arch`, 0 `ProBoolean`), `walls_from_polyline`, `walls_from_cad_segments`.
- **Trụ cột 4 (`moc_geo/staircase.rb`):** `staircase` (`straight` / `l_shape` / `u_shape`, công thức Blondel Việt Nam, bản thang đỡ dưới, mặt bậc gỗ mũi 20mm, chiếu nghỉ, lan can kính 12mm + tay vịn gỗ `FollowMe`).
- **Catalog & Prompt SDK (`agents/moc_geo_catalog.py` + `GET /v6/moc_geo/catalog`):** Nạp sẵn `geo.*` / `MocGeo.*` trực tiếp trong `RubySandbox`.

### 3.6. Kho Skill, Smart Router & Dual-Brain (GĐ C)
- **Kho Skill có tham số (`agents/ruby_skill_store.py` + `library/ruby_skills/`):** Mỗi Skill lưu tại `library/ruby_skills/<skill_id>/` gồm `skill.json`, `script.rb` (bắt buộc qua `validate_ruby_code_safety`), và `preview.png`. Đã tích hợp sẵn 4 Skill mẫu xưởng (`vach_bo_cong_3_lop_lam_led`, `tran_giat_cap_bo_goc_led`, `tuong_vach_cua_vom`, `cau_thang_chu_l_kinh`).
- **Smart Router 3 nhánh (`agents/agentic_router.py`):**
  1. `tier1_abf_protected`: Khóa bảo vệ ABF khi chọn tủ Tầng 1 (`MOC_V6`) hoặc dựng 4 hệ tủ chuẩn xưởng (Bếp/Áo/TV/Lavabo).
  2. `skill_library`: Tự so khớp từ khóa + trích kích thước từ prompt & `Selection` → gọi lại hàm xưởng `< 1s`, `0` token.
  3. `tier2_agentic_ruby`: Hỗ trợ Dual-Brain (`gemini_api` mặc định có vòng lặp tự vá lỗi ≤ 2 lần + công tắc `visual_review` `REV.01 → undo_last → REV.02`; hoặc `antigravity_bridge` handoff 0 tốn Gemini API).
- **API Endpoints (`agents/agentic_api.py`):** `GET/POST/DELETE /v6/skills`, `POST /v6/skills/{id}/render`, `POST /v6/agent/route`, `POST /v6/agent/chat`.

### 3.7. Cửa sổ nổi `MỘC Agent` trong SketchUp 2023 (GĐ D)
- **Giao diện nổi góc phải (`moc_sketchup_plugin/moc_studio/ui/agent.html` — `390 × 660`):** Khung chat gọn, chip hiển thị Selection sống (nhận diện rõ Tủ MỘC Tầng 1 bảo vệ ABF / Face / Đường cong / CAD 2D), ngăn kéo **📚 Kho Hàm Xưởng** dựng `< 1s`, kéo thả / đính kèm ảnh mẫu, công tắc chuyển **Dual-Brain (`Gemini` / `Anti Bridge`)**, công tắc **`Tự soi REV.02`**, nút **`⭐ Lưu thành Hàm Xưởng`**, nút **`🏗 Dựng chuẩn ABF`** & **`Studio 2D`**, và đèn trạng thái **Live Bridge**.
- **Toolbar & Menu SketchUp (`main.rb` & `moc_studio.rb` v`6.5.0`):** Gồm đủ 3 nút độc lập (`MOC Studio`, `MOC Agent`, `MOC Live Bridge`) cùng đầy đủ 8 callback trực tiếp giữa `agent.html` và SketchUp Ruby.

---

## 4. LỘ TRÌNH 4 GIAI ĐOẠN & TRẠNG THÁI

| Giai đoạn | Phạm vi | Trạng thái |
| :--- | :--- | :--- |
| **GĐ A** | Live Bridge Hub (`/v6/bridge/*`), Ruby Sandbox 2 lớp, Deep Selection Reader, Lưu Spec Tầng 1 (`MOC_V6`), CLI `scripts/su_bridge.py` | **Hoàn thành (226/226 pytest PASS)** |
| **GĐ B** | Lõi `MocGeo` Ruby SDK (4 trụ cột: Vách bo cong nhiều lớp + lam + LED; Phào chỉ `FollowMe` + nẹp + trần giật cấp; Tường & ô cửa CAD; Cầu thang thẳng/L/U + lan can) | **Hoàn thành (231/231 pytest PASS)** |
| **GĐ C** | Thư viện `library/ruby_skills/` có tham số + ảnh preview, Smart Router bảo vệ ABF, Dual-Brain Gemini API + vòng lặp tự vá lỗi & tùy chọn `Tự soi ảnh REV.02` | **Hoàn thành (238/238 pytest PASS)** |
| **GĐ D** | Cửa sổ nổi `MỘC Agent` (`390 × 660`) trong SketchUp 2023 (chat, đính kèm ảnh mẫu/mặt bằng, chip Selection, công tắc `REV.02`, nút `⭐ Lưu Hàm`, đèn Live Bridge) | **Hoàn thành (241/241 pytest PASS)** |
| **QA Live v6.5** | Kiểm thử sống trên SketchUp 2023 (`scripts/qa_v65_live_sketchup.py`), vá `LiveBridge` GC, `extrude_polygon_z`, `wall_with_openings`, thay thế Tầng 1 ABF tại chỗ, tự tách tham số Skill & chụp đủ 4 `preview.png` | **Hoàn thành (244/244 pytest + 6/6 Live SketchUp PASS)** |
