# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN TRIỂN KHAI (MASTER SPECIFICATION — v5.5.1-Patched)

## Hệ thống MỘC 3ds Max 2023 & Corona 9 Builder (Nội thất Hiện đại & Bo cong) + LAN Cloud Tự Học

> **Phiên bản tài liệu:** `v5.5.1-Patched` (Nâng cấp trực tiếp từ `v5.5-Final`, vá toàn bộ lỗi hình học/tọa độ, chuẩn hóa `PartList IR`, đồng bộ JSON mẫu khớp toán `0.0mm`, tối ưu `MOC_WALL` & `Pillow`, đồng bộ bảo mật GĐ 4, đặt chỗ Phụ lục Tờ Chốt Phương Án 2D cho GĐ 2–3)
>
> **Ngày chốt:** 17/12/2026
>
> **Môi trường đích đã xác nhận:** 3ds Max 2023 (Python 3.9.7 + `pymxs` + `PySide2`) · Corona 9 · **SketchUp 2023** (xuất ép `VERSION_2020`) · AutoCAD (DXF 1:1)
>
> **Kho mã nguồn (Đường dẫn ASCII sạch, không dấu):** `E:\Antigravity\moc_ai_assistant\` (`https://github.com/SonVu91/antigravity-project`)
>
> **Triết lý thiết kế:** **1 Nguồn Dữ liệu (`CabinetSpec` JSON) $\rightarrow$ 1 Bộ Biên Dịch Duy Nhất (`PartList IR`) $\rightarrow$ 3 Đầu ra Tự động (3ds Max Render / SketchUp Khối Tham Khảo / DXF+BOM).** Tiêu chuẩn nội thất chỉ là *giá trị khởi tạo mặc định*, hỗ trợ ghi đè linh hoạt mọi kích thước phi tiêu chuẩn theo từng công trình và từng khoang tủ.

---

## 1. KIẾN TRÚC TỔNG THỂ & TẦNG TRUNG GIAN `PartList IR`

### 1.1. Tách 2 mảnh độc lập & Tách môi trường cài đặt
| Thành phần | Mảnh 1 (~80%): **MỘC — 3ds Max 2023 Builder** | Mảnh 2 (~20%): **LAN Cloud Telegram** |
| :--- | :--- | :--- |
| **Mục tiêu** | Dựng đồ gỗ công nghiệp hiện đại chuẩn Corona 9 $\rightarrow$ Xuất `.skp` v2020 **dạng Khối/Khoang sạch** tham khảo kích thước & chia khối + BOM báo giá nhanh + Ảnh 2D + `.dxf` 1:1 | Trợ lý việc vặt 24/24 (`/tasks`, `/memory`, Zalo Read-Only, `living_profile`) + Duyệt đề xuất tự học GĐ 4 qua chat tự nhiên & Sổ lệnh |
| **Hạ tầng & Cài đặt** | PC Local: FastAPI `:8000` (`.venv` dùng **`requirements-moc.txt`**) + Plugin 3ds Max 2023 (`Python 3.9` thuần, **0 thư viện ngoài**, dùng `urllib.request`) | Vercel Fluid Compute + Neon Postgres (dùng riêng **`requirements-cloud.txt`**) |
| **Luồng giao tiếp** | Main Thread đọc scene thành `dict` thuần $\rightarrow$ `QThread` gọi HTTP (có `timeout`, hủy an toàn) $\rightarrow$ phát `Signal(dict)` về **Main Thread** $\rightarrow$ chạy `pymxs` trong `undo` block | App Telegram + Chrome Extension / MacroDroid |

### 1.2. Kiến trúc 1 Bộ Biên Dịch Duy Nhất (`agents/cabinet_compiler.py`)
```text
[CabinetSpec JSON] (từ AI / Preset / Kho Mẫu + Overrides của tủ)
   • Trường tùy chọn đặt chỗ (cho GĐ 2-3): drawing_status ("UNCONFIRMED_NO_CUT" | "LOCKED_FOR_CUT"),
     pending_confirmations[], và module.hardware_code (str | None)
          │
          ▼
[agents/cabinet_compiler.py]  <── DUY NHẤT 1 nơi tính toán hình học & kết cấu
   • Áp dụng Tháp Kế Thừa 4 tầng (Standard -> Factory -> Boss -> Override)
   • Tự động tính chiều dài cạnh từ wall_polyline, khoang góc chết & AUTO_FILLER
   • Sinh danh sách khối/khoang, cánh, đá, bo cong, rãnh LED, thiết bị, lỗ khoét
   • Chạy Design Auditor 3 cấp (BLOCK > CONFIRM_REQUIRED > WARN)
          │
          ▼
[CompiledCabinet JSON ("PartList IR v5.5.1" — Chỉ 2 loại hình học: BOX & EXTRUDED_POLY)]
   • moc_cabinet_id, schema_version ("5.5.1"), ceiling_height, drawing_status
   • world_transform: { x, y, z, rotation_z }
   • parts[]:
       - id, module_id, group, role, material_group
       - geom_type ("BOX" | "EXTRUDED_POLY")
       - origin (x, y, z góc MIN_CORNER), size (w, d, h)
       - pivot_mode ("MIN_CORNER"), rotation_z
       - extrude_plane ("XY" | "XZ" | "YZ")  [Bắt buộc cho EXTRUDED_POLY]
       - outer_2d[], holes_2d[], thickness   [Bắt buộc cho EXTRUDED_POLY]
       - opening_symbol: { swing_dir, hinge_side, door_count, drawer_count } (tùy chọn)
       - skp_export (bool), max_only (bool)
   • mep_points[]: type (DIEN/NUOC), code, x, y, elevation_z, ref_z ("FLOOR" | "BASE"), label
   • audit_report: status (OK/WARN/CONFIRM_REQUIRED/BLOCK), items[]
   • summary_2d: { plan_2d, elevations[] (tách riêng theo từng segment L/U) }
```

---

## 2. HỢP ĐỒNG HỆ TỌA ĐỘ & ĐỊNH VỊ (`Coordinate Contract v5.5.1`)

Bắt buộc tuân thủ đồng nhất ở Backend, 3ds Max, SketchUp và DXF:

```text
         (-Y: Phía TƯỜNG áp lưng tủ)
                 ▲
                 │
   (0,0,0) ──────┼──────► (+X: Sang PHẢI mặt tiền tủ)
   Góc Trái-     │
   Sau-Đáy       ▼
         (+Y: Hướng MỞ CÁNH ra phòng — MỌI KÍCH THƯỚC ĐỀU DƯƠNG)
         (+Z: Hướng LÊN TRÊN, tính từ base_z thực tế của Box)
```

* **Quy ước `origin(x, y, z)` & `pivot_mode = "MIN_CORNER"`:** Mọi khối `BOX` có `origin` là **góc nhỏ nhất (X min, Y min, Z min)** trước khi xoay. Phép xoay `rotation_z` luôn xoay **quanh chính điểm `origin` (`MIN_CORNER`)** trên cả 3ds Max, SketchUp Ruby và DXF.
* **Định vị World (`world_transform`):** Bắt buộc gắn `world_transform: {x, y, z, rotation_z}` ngay trong `CompiledCabinet` để xuất nhiều tủ cùng lúc không bị chồng tại `(0,0,0)`.
* **Đọc khối `Box` (tủ chữ I):** Đọc kích thước trong Local Space (`width`, `length`, `height` nhân trị tuyệt đối `scale`), lấy `world_transform`, lấy **`base_z = box.min.z`**. Chặn cứng nếu phát hiện **negative scale / mirror**, hoặc `units.SystemType != #millimeters`, hoặc `units.SystemScale != 1.0`.
* **Đọc `Line/Spline` (tủ chữ L/U):**
  * Đọc mảng đỉnh quy đổi về Local Space vào `wall_polyline: [[x0,y0], [x1,y1], ...]`.
  * **Chiều chuẩn:** Đi từ Trái sang Phải dọc theo mặt tường; hướng mở cánh (`+Y` của từng cạnh) mặc định quay vào phía trong góc L/U (bên phải vector hướng đi). Nếu người dùng vẽ ngược chiều, dùng nút **`[⇄ Đảo Mặt Tường]`** (`flip_wall_side = true`).
  * **Chống lệch độ dài:** `segments[i].length` tự tính theo khoảng cách Euclid giữa 2 đỉnh `wall_polyline`; nếu truyền tay thì validate sai lệch $\le 0.5\text{mm}$. Góc tường lệch nhẹ ($88^\circ\text{–}92^\circ$) cho phép cảnh báo Vàng và bù nẹp góc; lệch $> 2^\circ$ báo Cam/Đỏ.
* **Đơn vị:** 100% `mm` (`float`). Riêng Ruby SketchUp **bắt buộc** gọi `.mm` cho mọi tọa độ/kích thước.

---

## 3. HÌNH HỌC TỐI GIẢN, THÁP GHI ĐÈ 4 TẦNG & KIỂM TOÁN 3 CẤP

### 3.1. Chuẩn hóa 2 Dạng Hình Học Duy Nhất (Cấm `ProBoolean`)
1. **`BOX`**: Dùng cho ~85% khối phẳng/chữ nhật (khoang tủ, cánh, phào, chân, hộp thiết bị).
2. **`EXTRUDED_POLY`**: Dùng cho **mọi khối còn lại** (mặt đá chữ L có lỗ khoét, bo cong `FILLET_2D`, vòm `ARCH_PANEL`, vách nan cong): gồm `extrude_plane` (`"XY"` đùn `+Z`, `"XZ"` đùn `+Y`, `"YZ"` đùn `+X`), `outer_2d: [[x,y], ...]` (cung tròn chia sẵn 24–32 đoạn), `holes_2d`, `thickness`.
   * *Trong 3ds Max:* Dựng bằng **`SplineShape` + `Extrude`** theo đúng `extrude_plane`.
   * *Trong SketchUp Ruby:* Dựng bằng **`add_face` + kiểm tra hướng `face.normal` (nếu ngược chiều đùn thì gọi `face.reverse!`) + xóa mặt lỗ + `pushpull(thickness.mm)`**.

### 3.2. Tháp Kế Thừa Tham Số 4 Tầng
1. `config/furniture_standards.json` *(Chuẩn ngành mặc định)*
2. `config/factory_profiles/<xuong>.json` *(Hồ sơ xưởng đang chọn — validate bằng Pydantic)*
3. `config/boss_style_rules.json` *(Thói quen cá nhân của anh)*
4. **`overrides` của tủ hiện tại & `module_overrides` của từng khoang** *(Mọi kích thước hình học là `float`, không dùng `Literal` khóa cứng)*

* **Tham số thực chiến công trường tích hợp sẵn:**
  * `ceiling_height` (`float`, mặc định `2700.0mm`): Dùng tính tủ kịch trần, phào trần và check cấn trần/dầm.
  * `left_exposed` / `right_exposed` (`bool`) + `exposed_panel_mode` (`"REPLACE_SIDE"` mặc định thay vách thùng `17mm` | `"ADD_CLAD_PANEL"` ốp phủ ngoài).
  * `left_wall_filler` / `right_wall_filler` (`float`, mặc định `0.0mm`): Tự chèn nẹp bù tường tránh cấn cánh/tay nắm.
  * `counter_height` (bếp/lavabo): Luôn giữ cố định khi thay đổi chân tủ (`carcass_height = counter_height - plinth_height - stone_thickness`).
  * `stone_front_overhang` (`float`, mặc định `15.0mm`): Mặt đá nhô trước so với chiều sâu phủ bì gỗ `D`.

### 3.3. Quy Tắc Neo Thông Số & Kiểm Toán 3 Cấp (`agents/design_auditor.py`)
* **Độ ưu tiên trạng thái:** `BLOCK > CONFIRM_REQUIRED > WARN > OK` (nếu 1 khoang dính nhiều cảnh báo, hiển thị rõ danh sách nhưng trạng thái tổng lấy mức cao nhất).
* **Neo lỗ khoét chậu/bếp:** Cách mép trước mặt đá **`60–70mm`** (phần sâu dư dồn ra sau). Bổ sung kiểm tra: khoảng hở sau lỗ khoét lắp vòi $\ge 55\text{mm}$ (sau khi trừ đá ốp tường `20mm`), và khoảng hở 2 bên tai chậu tới vách lọt lòng $\ge 15\text{mm}$.
* **Kiểm tra va chạm thông minh:** Kiểm tra chồng lấn giữa các **Khoang (`Module`)**, **Thiết bị**, **Lỗ khoét**, và **TV với mặt kệ/trần** (`EPS = 0.5mm` và `shapely.intersection.area > 1.0`).
* **Mã định danh cảnh báo:** Chuẩn hóa dạng **`"<RULE_CODE>:<MODULE_ID>"`** (vd: `"DOOR_WIDTH_OVER_600:M2"`).
  1. **Vàng (`WARN` — Dựng thẳng):** Bếp sâu `650mm`, đá mỏng `20mm`, tủ áo `D_inner` từ `480–519mm`, $100 \le R < 120\text{mm}$, góc tường lệch $1^\circ\text{–}2^\circ$.
  2. **Cam (`CONFIRM_REQUIRED` — Có nút xác nhận):** Cánh mở `601–650mm`, tủ áo `D_inner < 480mm`, tủ áo cánh lùa `D_outer < 640mm`, $70 \le R < 100\text{mm}$, khoảng cách mặt đá–hút mùi ngoài `600–750mm`. Khi xác nhận, tự in dòng lưu ý vào ảnh 2D & BOM Excel.
  3. **Đỏ (`BLOCK` — Chặn cứng):** Sai số cộng dồn $> 1.0\text{mm}$, cánh mở $> 650\text{mm}$, sai `System Unit`, lỗ khoét đâm vào vách khoang/mép đá, thiết bị/khoang chồng lấn, máy rửa bát không đủ cao lọt lòng dưới mặt đá (`< 815mm`), hoặc $R < 70\text{mm}$.

---

## 4. QUY CHUẨN KỸ THUẬT 4 HỆ ĐỒ GỖ CỐT LÕI (TINH GỌN)

### 4.1. Hệ Tủ Bếp (`kitchen`) — Layer `MOC_TB_XX_<PHONG>`
* **11 Group:** `TBXX_DUOI_THUNG`, `TBXX_DUOI_CANH`, `TBXX_TREN_THUNG`, `TBXX_TREN_CANH`, `TBXX_TUKHO_THUNG`, `TBXX_TUKHO_CANH`, `TBXX_DA_OP`, **`TBXX_KINH_OP`**, `TBXX_BO_CONG`, `TBXX_THIET_BI`, `TBXX_LED`.
* **Thông số mặc định:** Cao mặt đá `820mm` (`810–860`, tự gợi ý `850mm` nếu có `DISHWASHER`), sâu tủ dưới `600mm` (đá nhô trước `15mm`), chân `80–100mm` lùi `50mm`, kính ốp `600–650mm`, sâu tủ trên `350mm`, cao tủ trên `700–1000mm`, phào trần `50mm`.
* **Quy ước `TALL` & `FRIDGE`:** Trường `tier` (`"BASE" | "UPPER" | "TALL"`) bắt buộc. Khoang `TALL` cắt chặn cả `BASE` và `UPPER`. `width` của `FRIDGE` mặc định là **phủ bì khoang** (đã gồm khe tản nhiệt `20mm` mỗi bên và vách hồi).
* **Góc chữ L/U & Căn chỉnh tủ trên:**
  * Chèn nẹp góc `50×50mm` (`65–75mm` tay nắm nổi); phần hụt dư cuối cạnh tự điền bằng khoang `AUTO_FILLER` hoặc cảnh báo nếu chưa đủ chiều dài.
  * Tủ trên (`DISH_RACK`, `HOOD`) hỗ trợ `align_to_module_id` để khóa thẳng trục với `SINK` / `COOKTOP`.
  * Dùng `shapely` gộp 2D mặt đá thành 1 đường bao duy nhất kèm lỗ khoét.
* **MEP Máy Rửa Bát (`DISHWASHER`):** Đẩy điểm chờ **điện & cấp thoát nước sang khoang kề bên** (ưu tiên `SINK`), `ref_z = "FLOOR"`.

### 4.2. Hệ Tủ Áo (`wardrobe`) — Layer `MOC_TA_XX_<PHONG>`
* **7 Group:** `TAXX_THUNG`, `TAXX_CANH_GO`, `TAXX_CANH_KINH`, `TAXX_NGAN_KEO_TRONG`, `TAXX_BO_CONG`, `TAXX_PHU_KIEN`, `TAXX_LED`.
* **Thống nhất `D_inner`:**
  * Cánh mở (`HINGED`): `D_inner = D_outer - 38.0mm` (cánh `17` + khe `2` + hậu `9` + lùi `10`).
  * Cánh lùa (`SLIDING`): `D_inner = D_outer - 85.0mm` (nếu `D_inner < 480mm` hoặc `D_outer < 640mm` báo Cam).
* Hiển thị rõ `W_inner` (lọt lòng) từng khoang và tổng `W_outer`. Cánh cao `> 2000mm` tự ghi chú thanh chống cong cánh vào BOM.

### 4.3. Hệ Tủ Lavabo (`vanity`) — Layer `MOC_LV_XX_<PHONG>`
* **5 Group:** `LVXX_THUNG_WPB`, `LVXX_CANH`, `LVXX_DA_OP`, `LVXX_GUONG_LED`, `LVXX_THIET_BI`.
* Vật liệu `WPB 17.0mm` trong BOM. Treo tường (`base_z = 250–350mm`, mặt đá `820–850mm` âm bàn / `700–750mm` dương bàn) hoặc chân đứng (`100–120mm`).
* Ổ cắm chống nước đặt cách mép chậu $\ge 300\text{mm}$, `ref_z = "FLOOR"`.

### 4.4. Hệ Kệ TV / Vách TV (`tv_unit`) — Layer `MOC_TV_XX_<PHONG>`
* **5 Group:** `TVXX_THUNG`, `TVXX_CANH`, `TVXX_DA_MAT`, `TVXX_VACH_NAN`, `TVXX_LED`.
* Khóa chống đụng TV: `tv_center_z = max(1000.0, ke_top_z + 150.0 + tv_height / 2.0)` và kiểm tra `tv_center_z + tv_height / 2.0 <= ceiling_height - 100.0`. Khung TV chỉ là tham chiếu (`skp_export = false`).

---

## 5. CHI TIẾT KỸ THUẬT 3 ĐẦU RA (TỐI ƯU PHƯƠNG ÁN A)

### 5.1. Đầu ra 1: 3ds Max 2023 + Corona 9 (`max_plugin/`)
* **UI Panel `PySide2`:** Vẽ mặt đứng tương tác 2D bằng `QGraphicsView` / `QPainter` (tab riêng `SEG_A`, `SEG_B`). Gắn Panel vào `GetQMaxMainWindow()` dạng singleton (chống mở 2 cửa sổ chồng).
* **`MOC_ROOT` & `AppData`:** Dùng **`Dummy` (Parent-Child)**. Lưu `AppData` slot `73001` theo `JSON UTF-8 -> zlib.compress -> Base64 ASCII`.
* **Chống trùng ID & Instance:** Kiểm tra trùng `moc_cabinet_id` và `Instance` khi `Shift+Drag` tại nút `[🔄 Sửa Tủ]` và lúc xuất file; tự cấp ID mới / `makeUnique` nếu cần.
* **An toàn `pymxs` & `Sync Drift Guard`:** Bọc trong `with pymxs.undo(True, "MOC_Build"):` + `try/except/finally` (xóa sạch node mới tạo nếu crash giữa chừng và luôn bật lại `enableSceneRedraw()`). `Sync Drift Guard` đo sai lệch của node con trong hệ quy chiếu `MOC_ROOT` và check `moc_root.scale == [1,1,1]`.
* **Vật liệu Corona 9:**
  * `Chamfer` (`0.8–1.0mm`, `Smooth Chamfers Only = ON`, `Min Angle = 30°`) chỉ gắn cho `BOX` phẳng.
  * Mặt đá kẹp `40mm`: Dựng **1 mesh kín duy nhất** (extrude mặt cắt chữ L hoặc chia cạnh liền đỉnh) trước khi gắn `CoronaRoundEdgesTex` để triệt tiêu vạch rãnh đen.

### 5.2. Đầu ra 2: SketchUp 2023 $\rightarrow$ `.skp` v2020 (**Phương án A — Khối/Khoang Sạch**)
* **Tường `MOC_WALL` (Ưu tiên JSON đa giác, dự phòng `.dae`):**
  * *Chính:* `wall_extractor.py` xuất các đoạn tường/ô cửa trên layer `MOC_WALL` thành `walls.json` (tọa độ `mm` tuyệt đối) để Ruby dựng `add_face` + `pushpull` sạch, 0 lỗi đơn vị/trục `Y-up`, khóa trên Tag `00_TUONG_COT_DAM`.
  * *Dự phòng:* Nếu tường có hình cong phức tạp, xuất `.dae` và ép scale kiểm chứng theo bounding box.
* **Dựng khối tủ (~100–120 dòng Ruby):** Chỉ dựng khối theo từng **Khoang (`Module`), Cánh, Mặt đá (có lỗ khoét), Bo cong, Vệt rãnh LED và Hộp thiết bị wireframe**. 1 hệ bếp ~15–25 Group nhẹ, đo chuẩn `mm`.
* **Cơ chế chạy ngầm không treo máy:**
  * Single-job lock + tạo thư mục riêng `os.makedirs(r"C:\Temp\moc_skp_job\<job_id>", exist_ok=True)`.
  * Ruby lưu ép `model.save(out_path, Sketchup::Model::VERSION_2020)` $\rightarrow$ kiểm tra file tồn tại & `size > 0` $\rightarrow$ ghi `SUCCESS.flag.tmp` rồi `File.rename` sang `SUCCESS.flag` $\rightarrow$ thoát. Python thấy `SUCCESS.flag` chờ `2s`, nếu tiến trình chưa tắt thì **kill đúng PID vừa spawn**.
* **BOM Excel (`.xlsx`) & Tờ chốt phương án 2D `.png` (dùng `Pillow`, cấm `cairosvg`):**
  * **Sheet 1 — Báo giá nhanh:** 4 nhóm (MDF / WPB / Cánh kính / Bo cong–Nan sóng) + ghi chú các mục Cam đã xác nhận + dòng loại trừ đá/phụ kiện/thiết bị.
  * **Chốt công thức `md` bếp chữ L:** Mặc định tính theo **chiều dài áp tường trừ trùng góc 1 lần** (`SEG_A + SEG_B - depth_giao`, cấu hình được sang `WALL_CENTERLINE` trong `factory_profiles`). Khoang `TALL` (tủ lạnh/tủ kho) tách riêng tính theo `m²` mặt đứng.
  * **Nâng cấp Tờ chốt phương án A3 (GĐ 2–3):** Triển khai theo phụ lục **`docs/proposal_sheet_addon.md`** và **`config/hardware_catalog.json`**.
  * **Lưu log sớm từ GĐ 2:** Khi xuất thành công, lưu cặp `initial_spec.json` + `final_spec.json` vào `memory/exports/` làm dữ liệu thô cho GĐ 4.

### 5.3. Đầu ra 3: AutoCAD `.dxf` 1:1 (`ezdxf` R2010+)
* Khóa **`$INSUNITS = 4`** (mm), Text Style Unicode (`Arial`/`Tahoma`).
* 4 Layer: `01_MOC_MB_NOI_THAT` (đọc `opening_symbol` để vẽ cung mở cánh `90°`, mũi tên lùa `<>`, nét đứt `DASHED` cho tủ trên), `02_MOC_RANH_TRAN`, `03_MOC_DIEN`, `04_MOC_NUOC` + Legend + tự giãn nhãn MEP.

---

## 6. HỢP ĐỒNG API & BẢO MẬT (`v5.5.1`)

| Method | Endpoint | Chức năng | Giai đoạn |
| :---: | :--- | :--- | :---: |
| `GET` | `/health` | Trả `{"app": "moc_builder", "version": "5.5.1", "factory_profiles": [...]}` | GĐ 0 |
| `POST` | `/preset/compile` | `[0-Token]` Trả `CabinetSpec` + `CompiledCabinet (PartList IR)` | GĐ 1 |
| `POST` | `/ai/plan` | Nhận tiếng Việt + ảnh mẫu (tùy chọn) + Box $\rightarrow$ tự sửa lỗi validate tối đa 2 vòng (`max_retries=2`) $\rightarrow$ `CabinetSpec` + `CompiledCabinet` | GĐ 1 |
| `POST` | `/audit/compile` | Biên dịch lại `PartList IR` trong `< 50ms` sau khi chỉnh trên Panel | GĐ 1 |
| `POST` | `/export/skp` | Xuất `.skp` v2020 từ danh sách `CompiledCabinet` + `walls.json` (hoặc `.dae`) | GĐ 2 |
| `POST` | `/export/dxf` | Xuất `.dxf` 1:1 dùng trực tiếp `world_transform` trong `CompiledCabinet` | GĐ 2 |
| `POST` | `/export/bom` | Xuất `.xlsx` (Báo giá nhanh) + ảnh `.png` / Tờ chốt phương án A3 (vẽ bằng `Pillow`) | GĐ 2 |
| `GET/POST` | `/learn/*` | Toàn bộ nhóm API tự học (`/proposals`, `/aggregate`, `/sync`, `/approve`, `/reject`, `/rollback`) | **GĐ 4** |

---

## 7. CƠ CHẾ TỰ HỌC BÁN TỰ ĐỘNG & GIAO TIẾP TỰ NHIÊN (KHÓA TRIỂN KHAI Ở GĐ 4)

> **CHỈ THỊ BẮT BUỘC (SCOPE LOCK):** Tuyệt đối không code luồng Cloud/Telegram/Learning Engine trong GĐ 0–3. Chỉ giữ sẵn `agents/text_utils.py` (từ GĐ 0/2 để dùng chung cho BOM/DXF), trường `is_client_custom`, và ghi cặp `initial_spec.json`/`final_spec.json` ở GĐ 2.

* **Chuẩn hóa tiếng Việt (`agents/text_utils.py`):** Bắt buộc xử lý `.replace("đ", "d").replace("Đ", "D")` **trước** `unicodedata.normalize("NFD", ...)` để không bao giờ rớt chữ `đ/Đ`.
* **Bảo mật Cloud & Telegram (GĐ 4):**
  * Mọi request `PUSH` (`POST`), `PULL` (`GET`), và `PATCH` giữa PC Local $\leftrightarrow$ Vercel Cloud đều bắt buộc gửi header `Authorization: Bearer <MOC_LEARN_TOKEN>`.
  * Webhook Telegram bắt buộc kiểm tra `X-Telegram-Bot-Api-Secret-Token` và chỉ chấp nhận `chat_id` nằm trong `ALLOWED_TELEGRAM_CHAT_IDS`.
* **Đồng bộ 2 trạng thái từ Cloud về PC:** Khi `PULL`, PC lấy cả `status=APPROVED` **và** `status=ROLLBACK_REQUESTED` để thực thi khôi phục từ `config/backups/` khi anh bấm `/hoantac` trên Telegram.
* **Ánh xạ khóa Whitelist:** Các trường theo cạnh như `segments[i].base_depth` / `upper_depth` khi gom thống kê được ánh xạ về khóa chuẩn `default_base_depth` / `default_upper_depth` trong `factory_profiles` / `boss_style_rules.json`. Giữ nguyên toàn bộ Blacklist khóa cứng an toàn kỹ thuật và quy tắc duyệt 1 chạm / Sổ lệnh Telegram từ `v5.5-Final`.

---

## 8. CẤU TRÚC THƯ MỤC & LỘ TRÌNH (`v5.5.1`)

Bổ sung so với `v5.5-Final`:
* **`.env.example`** & **`.gitignore`** (chặn `.env`, `.venv/`, `*.max`, `*.skp`, `logs/`, `memory/exports/`).
* **`config/boss_style_rules.json`** (khởi tạo `{}` rỗng ở GĐ 0).
* **`config/hardware_catalog.json`** & **`docs/proposal_sheet_addon.md`** (phụ lục khóa ở GĐ 2–3).
* **`agents/text_utils.py`** (kéo về GĐ 0/2, bản nhẹ ~30 dòng).
* **`tests/test_ir_invariants.py`** (kiểm tra tự động các bất biến toán học trên mọi `CompiledCabinet` ngay từ GĐ 0).
* **GĐ 0 (Ngày 1–3):** `probe_max_env.py` + `schemas.py` + `golden_ir_*.json` + `test_max_plugin_compat.py` + `test_ir_invariants.py` + **test cứng SketchUp 2023** (cả khi chưa mở lẫn khi đang mở sẵn 1 cửa sổ SketchUp khác).