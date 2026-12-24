# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN TRIỂN KHAI (MASTER SPECIFICATION — v5.4-Final)

## Hệ thống MỘC 3ds Max 2023 & Corona 9 Builder (Nội thất Hiện đại & Bo cong) + LAN Cloud Tự Học

> **Phiên bản tài liệu:** `v5.4-Final` (Chốt sửa toàn bộ lỗi hợp đồng từ `v5.3` + Tối ưu **Phương án A**: `.skp` v2020 dựng theo Khối/Khoang để tham khảo hình dáng, kích thước tổng & chia khối — không bổ ván CNC)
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
| **Mục tiêu** | Dựng đồ gỗ công nghiệp hiện đại chuẩn Corona 9 $\rightarrow$ Xuất `.skp` v2020 **dạng Khối/Khoang sạch** tham khảo kích thước & chia khối + BOM báo giá nhanh + Ảnh 2D + `.dxf` 1:1 | Trợ lý việc vặt 24/24 (`/tasks`, `/memory`, Zalo Read-Only, `living_profile`) |
| **Hạ tầng & Cài đặt** | PC Local: FastAPI `:8000` (`.venv` dùng **`requirements-moc.txt`**) + Plugin 3ds Max 2023 (`Python 3.9` thuần, **0 thư viện ngoài**, dùng `urllib.request`) | Vercel Fluid Compute + Neon Postgres (dùng riêng **`requirements-cloud.txt`**) |
| **Luồng giao tiếp** | `PySide2` gọi HTTP trên `QThread` (có `timeout` + hủy an toàn trong `closeEvent`) $\rightarrow$ phát `Signal` về **Main Thread** $\rightarrow$ chạy `pymxs` trong `undo` block | App Telegram + Chrome Extension / MacroDroid |

### 1.2. Kiến trúc 1 Bộ Biên Dịch Duy Nhất (`agents/cabinet_compiler.py`)
```text
[CabinetSpec JSON] (từ AI / Preset / Kho Mẫu + Overrides của tủ)
          │
          ▼
[agents/cabinet_compiler.py]  <── DUY NHẤT 1 nơi tính toán hình học & kết cấu
   • Áp dụng Tháp Kế Thừa 4 tầng (Standard -> Factory -> Boss -> Override)
   • Sinh danh sách khối/khoang, cánh, đá, bo cong, rãnh LED, thiết bị, lỗ khoét
   • Chạy Design Auditor 3 cấp (Vàng / Cam / Đỏ) + Kiểm tra va chạm Khoang/Thiết bị
          │
          ▼
[CompiledCabinet JSON ("PartList IR" — Chỉ 2 loại hình học: BOX & EXTRUDED_POLY)]
   • moc_cabinet_id, schema_version ("5.4"), world_transform {x, y, z, rotation_z}
   • parts[]: id, module_id, group, role, material_group,
              geom_type ("BOX" | "EXTRUDED_POLY"),
              origin (x,y,z góc min), size (w,d,h), rotation_z,
              outer_2d[], holes_2d[], thickness,
              skp_export (bool), max_only (bool)
   • mep_points[]: type (DIEN/NUOC), code, x, y, elevation_z, label
   • audit_report: status (OK/WARN/CONFIRM_REQUIRED/BLOCK), items[]
   • summary_2d: { plan_2d, elevations[] (tách riêng theo từng segment L/U) }
          │
   ┌──────┼──────────────────┬──────────────────┐
   ▼      ▼                  ▼                  ▼
3ds Max   SketchUp 2023      DXF + SVG/PNG      BOM Excel
(Render   (Phương án A:      (Chiếu 2D từ       (Báo giá nhanh
Corona 9   Ruby dựng Khối     parts[]/mep[])     theo md/m²)
từ IR)     từng Khoang .mm)
```

---

## 2. HỢP ĐỒNG HỆ TỌA ĐỘ & ĐỊNH VỊ (`Coordinate Contract v5.4`)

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

* **Quy ước `origin(x, y, z)` trong Local Space:** Mọi khối `BOX` có `origin` là **góc nhỏ nhất (min corner: X min, Y min, Z min)** trước khi xoay. Chiều sâu tủ luôn dương từ `0` đến `+D`.
* **Định vị World (`world_transform`):** Bắt buộc gắn `world_transform: {x, y, z, rotation_z}` ngay trong `CompiledCabinet` để dùng chung cho 3ds Max, SketchUp và AutoCAD DXF — đảm bảo xuất nhiều tủ cùng lúc không bao giờ bị chồng tại gốc `(0,0,0)`.
* **Đọc khối `Box` (tủ chữ I):** Đọc kích thước trong **Local Space** (`width`, `length`, `height` nhân trị tuyệt đối `scale`), lấy `world_transform`, lấy **`base_z = box.min.z`**. Báo lỗi ngay nếu phát hiện **negative scale / mirror**.
* **Đọc `Line/Spline` (tủ chữ L/U):** Đọc mảng đỉnh quy đổi về Local Space vào **`wall_polyline: [[x0,y0], [x1,y1], ...]`**. Cung cấp nút **`[⇄ Đảo Mặt Tường]`** trên Panel để lật hướng mặt tiền trong 1 click.
* **Đơn vị:** 100% `mm` (`float`). Riêng Ruby SketchUp **bắt buộc** gọi `.mm` cho mọi tọa độ/kích thước.

---

## 3. HÌNH HỌC TỐI GIẢN, THÁP GHI ĐÈ 4 TẦNG & KIỂM TOÁN 3 CẤP

### 3.1. Chuẩn hóa 2 Dạng Hình Học Duy Nhất (Cấm `ProBoolean`)
1. **`BOX`**: Dùng cho ~85% khối phẳng/chữ nhật (khoang tủ, cánh, phào, chân, hộp thiết bị).
2. **`EXTRUDED_POLY`**: Dùng cho **mọi khối còn lại** (mặt đá chữ L có lỗ khoét chậu/bếp, bo cong `FILLET_2D`, vòm `ARCH_PANEL`, vách nan cong): gồm `outer_2d: [[x,y], ...]` (cung tròn chia sẵn 24–32 đoạn), `holes_2d: [ [[x,y], ...], ... ]`, `thickness`.
   * *Trong 3ds Max:* Dựng bằng **`SplineShape` + `Extrude`**.
   * *Trong SketchUp Ruby:* Dựng bằng **`add_face` + xóa mặt lỗ + `pushpull`**.

### 3.2. Tháp Kế Thừa Tham Số 4 Tầng
1. `config/furniture_standards.json` *(Chuẩn ngành mặc định)*
2. `config/factory_profiles/<xuong>.json` *(Hồ sơ xưởng đang chọn — validate bằng Pydantic)*
3. `config/boss_style_rules.json` *(Thói quen cá nhân của anh)*
4. **`overrides` của tủ hiện tại & `module_overrides` của từng khoang** *(Mọi kích thước hình học là `float`, tuyệt đối không dùng `Literal` khóa cứng số chẵn)*

* **Tham số thực chiến công trường tích hợp sẵn:**
  * `left_exposed` / `right_exposed` (`bool`): Tự sinh tấm hồi hở phủ bì đồng màu cánh.
  * `left_wall_filler` / `right_wall_filler` (`float`, mặc định `0`): Tự chèn nẹp bù tường tránh cấn cánh/tay nắm.
  * `depth_mode`: Chiều sâu `D` đọc từ Box là **chiều sâu phủ bì gỗ (thùng + cánh/ray)**; mặt đá bếp tự nhô trước thêm `stone_front_overhang = 15.0mm`.

### 3.3. Quy Tắc Neo Thông Số & Kiểm Toán 3 Cấp (`agents/design_auditor.py`)
* **Neo lỗ khoét chậu/bếp:** Cách mép trước mặt đá **`60–70mm`** (phần sâu dư khi tăng `D` tự dồn ra phía sau).
* **Kiểm tra va chạm thông minh:** Kiểm tra chồng lấn giữa các **Khoang (`Module`)**, **Thiết bị**, **Lỗ khoét**, và **TV với mặt kệ** (dùng ngưỡng lấn `EPS = 0.5mm` và `shapely.intersection.area > 1.0` cho đa giác cong/chữ L). Không kiểm tra va chạm từng tấm ván nhỏ.
* **Mã định danh cảnh báo:** Chuẩn hóa dạng **`"<RULE_CODE>:<MODULE_ID>"`** (vd: `"DOOR_WIDTH_OVER_600:M2"`).
  1. **Vàng (`WARN` — Dựng thẳng):** Bếp sâu `650mm`, đá mỏng `20mm`, tủ áo `D_inner` từ `480–519mm`, $100 \le R < 120\text{mm}$.
  2. **Cam (`CONFIRM_REQUIRED` — Có nút xác nhận):** Cánh mở `601–650mm`, tủ áo `D_inner < 480mm`, tủ áo cánh lùa vẽ Box `< 680mm`, $70 \le R < 100\text{mm}$. Khi xác nhận, tự in dòng lưu ý vào ảnh 2D & BOM Excel.
  3. **Đỏ (`BLOCK` — Chặn cứng):** Sai số cộng dồn $> 1.0\text{mm}$, sai `System Unit`, lỗ khoét đâm vào vách khoang/mép đá, thiết bị/khoang chồng lấn, hoặc $R < 70\text{mm}$.

---

## 4. QUY CHUẨN KỸ THUẬT 4 HỆ ĐỒ GỖ CỐT LÕI (TINH GỌN)

> **Lưu ý tinh gọn `v5.4`:** Không cần tách `hoi_boc_day`/`day_boc_hoi`, không dựng rãnh ngậm hậu, không khoét chữ U xi-phông 3D, không tính bậc ray chi tiết hay nẹp đệm bản lề 3D. Chỉ dựng đúng kích thước phủ bì, khe cánh `2mm`, chia khoang sạch đẹp và giữ nguyên quy tắc cảnh báo công năng.

### 4.1. Hệ Tủ Bếp (`kitchen`) — Layer `MOC_TB_XX_<PHONG>`
* **10 Group:** `TBXX_DUOI_THUNG`, `TBXX_DUOI_CANH`, `TBXX_TREN_THUNG`, `TBXX_TREN_CANH`, `TBXX_TUKHO_THUNG`, `TBXX_TUKHO_CANH`, `TBXX_DA_OP`, `TBXX_BO_CONG`, `TBXX_THIET_BI`, `TBXX_LED`.
* **Thông số mặc định:** Cao mặt đá `820mm` (`810–860`), sâu tủ dưới `600mm` (đá nhô trước `15mm`), chân `80mm` lùi `50mm`, kính ốp `600–650mm`, sâu tủ trên `350mm`, cao tủ trên `700–1000mm`, phào trần `50mm`, khe tản nhiệt tủ lạnh hai bên `20mm` & trên `30–50mm`.
* **Bắt buộc có trường `tier` (`"BASE" | "UPPER" | "TALL"`)**: Khoang `TALL` (tủ lạnh, tủ kho) tự động cắt chặn không gian của cả tầng `BASE` và `UPPER`.
* **Góc chữ L/U:** Tính động theo `segment.base_depth` và `segment.upper_depth`; chèn nẹp góc `50×50mm` (`65–75mm` nếu tay nắm nổi); dùng `shapely` gộp 2D mặt đá thành 1 đường bao duy nhất kèm lỗ khoét.
* **MEP Máy Rửa Bát (`DISHWASHER`):** Tự động đẩy điểm chờ **điện & cấp thoát nước sang khoang kề bên** (ưu tiên khoang `SINK`), tuyệt đối không đặt sau lưng máy rửa bát.

### 4.2. Hệ Tủ Áo (`wardrobe`) — Layer `MOC_TA_XX_<PHONG>`
* **7 Group:** `TAXX_THUNG`, `TAXX_CANH_GO`, `TAXX_CANH_KINH`, `TAXX_NGAN_KEO_TRONG`, `TAXX_BO_CONG`, `TAXX_PHU_KIEN`, `TAXX_LED`.
* **Thống nhất `D_inner`:**
  * Cánh mở: `D_inner = D_outer - 38.0mm` (cánh `17` + khe `2` + hậu `9` + lùi `10`).
  * Cánh lùa: `D_inner = D_outer - 85.0mm` (trừ ray trượt vào bên trong Box, nếu `< 480mm` báo Cam nhắc kéo Box ra `680–700mm`).
* Hiển thị rõ `W_inner` (lọt lòng) từng khoang và cộng vách `17mm` ra tổng `W_outer`. Cánh cao `> 2000mm` tự ghi chú thanh chống cong cánh vào BOM.

### 4.3. Hệ Tủ Lavabo (`vanity`) — Layer `MOC_LV_XX_<PHONG>`
* **5 Group:** `LVXX_THUNG_WPB`, `LVXX_CANH`, `LVXX_DA_OP`, `LVXX_GUONG_LED`, `LVXX_THIET_BI`.
* Đánh dấu vật liệu `WPB 17.0mm` trong BOM. Treo tường (gầm `250–350mm`, mặt đá `820–850mm` âm bàn / `700–750mm` dương bàn) hoặc chân đứng (`100–120mm`).
* Ổ cắm chống nước đặt cách mép chậu $\ge 300\text{mm}$ (được phép nằm ngoài chiều rộng tủ).

### 4.4. Hệ Kệ TV / Vách TV (`tv_unit`) — Layer `MOC_TV_XX_<PHONG>`
* **5 Group:** `TVXX_THUNG`, `TVXX_CANH`, `TVXX_DA_MAT`, `TVXX_VACH_NAN`, `TVXX_LED`.
* Khóa chống đụng TV: `tv_center_z = max(1000.0, ke_top_z + 150.0 + tv_height / 2.0)`. Khung TV chỉ là tham chiếu (không xuất `.skp`).

---

## 5. CHI TIẾT KỸ THUẬT 3 ĐẦU RA (TỐI ƯU PHƯƠNG ÁN A)

### 5.1. Đầu ra 1: 3ds Max 2023 + Corona 9 (`max_plugin/`)
* **UI Panel `PySide2`:** Vẽ mặt đứng tương tác 2D bằng `QGraphicsView` / `QPainter` (hiển thị tab riêng cho từng cạnh `SEG_A`, `SEG_B` của tủ chữ L/U). Gắn Panel vào `GetQMaxMainWindow()`, lưu worker `QThread` và hủy sạch trong `closeEvent`.
* **`MOC_ROOT` & `AppData`:** Dùng **`Dummy` (Parent-Child)** thay vì Group lồng Group để tránh lỗi Undo stack. Lưu `AppData` slot `73001` theo chuỗi `JSON UTF-8 -> zlib.compress -> Base64 ASCII`.
* **Chống trùng ID khi `Shift+Drag`:** Kiểm tra trùng `moc_cabinet_id` ngay tại nút `[🔄 Sửa Tủ]` và lúc xuất file; nếu trùng thì tự cấp ID mới.
* **An toàn `pymxs` & `Sync Drift Guard`:** Bọc trong `with pymxs.undo(True, "MOC_Build"):`. Đo sai lệch bằng ma trận nghịch đảo `inverse(moc_root.transform)` sau khi reset góc mở cánh về `0°`.
* **Vật liệu Corona 9:**
  * `Chamfer` (`0.8–1.0mm`, `Smooth Chamfers Only = ON`, `Min Angle = 30°`) chỉ gắn cho `BOX` phẳng.
  * Mặt đá kẹp `40mm` (tấm ngang `20mm` + yếm mòi `20mm`): Bật `Same Object Only` trên `CoronaRoundEdgesTex` hoặc `Attach + Weld` thành 1 mesh liền trong Max để triệt tiêu vạch rãnh đen giả.

### 5.2. Đầu ra 2: SketchUp 2023 $\rightarrow$ `.skp` v2020 (**Phương án A — Khối/Khoang Sạch**)
* **Tường `MOC_WALL`:** Xuất từ Max sang định dạng **`.dae` (Collada)**, Ruby gọi `model.import(wall_path, { merge_coplanar_faces: true })` (API gốc C++ gộp mặt giữ nguyên ô cửa cực nhanh), khóa cứng trên Tag `00_TUONG_COT_DAM`.
* **Dựng khối tủ (~100–120 dòng Ruby):**
  * Chỉ dựng **khối theo từng Khoang (`Module`), Cánh, Mặt đá (có lỗ khoét), Bo cong, Vệt rãnh LED và Hộp thiết bị wireframe**. Không dựng tấm ván rời, không xoay trục ABF/OpenCutList.
  * 1 hệ tủ bếp chỉ còn **~15–25 Group siêu nhẹ**, mở trong SketchUp 2020 bắt điểm đo kích thước tổng & từng khoang chuẩn từng `mm`.
* **Cơ chế chạy ngầm không treo máy:**
  * Single-job lock + copy file sang **`C:\Temp\moc_skp_job\`**.
  * Ruby lưu ép `model.save(out_path, Sketchup::Model::VERSION_2020)` xong **ghi ngay file `SUCCESS.flag`**, rồi gọi `UI.start_timer(0.5, false) { model.close(true); Sketchup.quit }`. Python thấy `SUCCESS.flag` sau 3 giây chưa thoát thì **kill đúng PID vừa spawn**.
* **BOM Excel (`.xlsx`) tinh gọn:** Tập trung chuẩn **Sheet 1 — Báo giá nhanh** (4 nhóm: MDF / WPB / Cánh kính / Bo cong–Nan sóng theo `md`/`m²` mặt đứng + ghi chú các mục Cam đã xác nhận + dòng loại trừ đá/phụ kiện/thiết bị). Kèm ảnh `.png` mặt đứng gửi Zalo.

### 5.3. Đầu ra 3: AutoCAD `.dxf` 1:1 (`ezdxf`)
* Khóa **`$INSUNITS = 4`** (mm), Text Style Unicode (`Arial`/`Tahoma`).
* 4 Layer: `01_MOC_MB_NOI_THAT` (cung mở cánh `90°`, mũi tên lùa `<>`, vùng kéo ngăn kéo), `02_MOC_RANH_TRAN`, `03_MOC_DIEN`, `04_MOC_NUOC` + Legend. Tự giãn nhãn (label offset) khi điểm chờ sát nhau.

---

## 6. HỢP ĐỒNG API & `CabinetSpec` JSON MẪU (`v5.4`)

### 6.1. Endpoint FastAPI (`:8000`)
| Method | Endpoint | Chức năng |
| :---: | :--- | :--- |
| `GET` | `/health` | Kiểm tra Backend sống + trả về `factory_profiles` |
| `POST` | `/preset/compile` | `[0-Token]` Trả `CabinetSpec` + `CompiledCabinet (PartList IR)` |
| `POST` | `/ai/plan` | Nhận tiếng Việt + ảnh mẫu (tùy chọn) + Box $\rightarrow$ `CabinetSpec` + `CompiledCabinet` |
| `POST` | `/audit/compile` | Biên dịch lại `PartList IR` trong `< 50ms` sau khi chỉnh trên Panel |
| `POST` | `/export/skp` | Xuất `.skp` v2020 từ danh sách `CompiledCabinet` + file `MOC_WALL.dae` |
| `POST` | `/export/dxf` | Xuất `.dxf` 1:1 dùng trực tiếp `world_transform` có sẵn trong `CompiledCabinet` |
| `POST` | `/export/bom` | Xuất `.xlsx` (Báo giá nhanh) + ảnh `.png` mặt đứng tách cạnh |

### 6.2. `CabinetSpec` JSON Mẫu (Chuẩn `v5.4`)
```json
{
  "schema_version": "5.4",
  "moc_cabinet_id": "TB01_BEP_20261217",
  "cabinet_type": "kitchen",
  "room_name": "BEP",
  "factory_profile": "xuong_mac_dinh",
  "placement": {
    "shape": "L_SHAPE",
    "base_z": 0.0,
    "world_transform": { "x": 1200.0, "y": 3500.0, "z": 0.0, "rotation_z": 0.0 },
    "wall_polyline": [[0.0, 0.0], [3200.0, 0.0], [3200.0, 1850.0]],
    "flip_wall_side": false,
    "segments": [
      { "id": "SEG_A", "length": 3200.0, "base_depth": 650.0, "upper_depth": 350.0 },
      { "id": "SEG_B", "length": 1850.0, "base_depth": 600.0, "upper_depth": 350.0 }
    ]
  },
  "overrides": {
    "plinth_height": 100.0,
    "top_filler": 0.0,
    "stone_thickness": 20.0,
    "stone_apron_height": 0.0,
    "left_exposed": true,
    "right_exposed": false,
    "left_wall_filler": 0.0,
    "right_wall_filler": 40.0,
    "is_client_custom": true
  },
  "modules": [
    { "id": "M1", "segment_id": "SEG_A", "tier": "TALL",  "role": "FRIDGE",     "width": 950.0, "module_overrides": { "base_depth": 700.0 } },
    { "id": "M2", "segment_id": "SEG_A", "tier": "BASE",  "role": "SINK",       "width": 850.0, "cutout": { "w": 780.0, "d": 460.0 } },
    { "id": "M3", "segment_id": "SEG_A", "tier": "BASE",  "role": "DISHWASHER", "width": 600.0 },
    { "id": "M4", "segment_id": "SEG_A", "tier": "UPPER", "role": "DISH_RACK",  "width": 850.0 },
    { "id": "M5", "segment_id": "SEG_B", "tier": "BASE",  "role": "COOKTOP",    "width": 800.0, "cutout": { "w": 680.0, "d": 380.0 } },
    { "id": "M6", "segment_id": "SEG_B", "tier": "UPPER", "role": "HOOD",       "width": 800.0 }
  ],
  "confirmed_warnings": ["DOOR_WIDTH_OVER_600:M2"]
}
```

---

## 7. CẤU TRÚC THƯ MỤC & LỘ TRÌNH TRIỂN KHAI (`v5.4`)

```text
E:\Antigravity\moc_ai_assistant\
├── ANTIGRAVITY_RULES.md           # [MỚI] Bộ luật cứng chống AI tự phá kiến trúc
├── main.py                        # FastAPI local (:8000)
├── requirements-moc.txt           # Gói PC Local (fastapi, pydantic, shapely, ezdxf, openpyxl...)
├── requirements-cloud.txt         # Gói nhẹ riêng cho Vercel LAN Cloud
├── start_builder.bat
├── docs/api_contract.md
├── scripts/
│   ├── probe_max_env.py           # Dump thông số Max 2023, Corona 9, PySide2, SketchUp 2023
│   └── verify_scene.py            # Tự kiểm chứng node, layer, AppData, kích thước trong Max
├── agents/
│   ├── cabinet_compiler.py        # [LÕI] Biên dịch CabinetSpec -> PartList IR (BOX + EXTRUDED_POLY)
│   ├── design_auditor.py          # Kiểm toán 3 cấp + va chạm Khoang/Thiết bị + SVG/PNG tách cạnh
│   ├── preset_planner.py
│   ├── cabinet_planner.py
│   ├── llm_router.py
│   ├── dxf_exporter.py
│   ├── skp_exporter.py            # Single-job lock + C:\Temp\moc_skp_job\ + SUCCESS.flag + kill PID
│   └── bom_estimator.py           # Excel Sheet 1 Báo giá nhanh + PNG mặt đứng
├── max_plugin/                    # Python 3.9.7 thuần, 0 thư viện ngoài
│   ├── moc_panel.py
│   ├── wall_extractor.py          # Xuất Layer MOC_WALL ra .dae (Collada)
│   └── max_builders/ir_builder.py # Dummy MOC_ROOT + Spline/Extrude + Corona 9
├── bridges/skp_export_script.rb   # [Phương án A] ~100-120 dòng dựng Khối/Khoang -> v2020 + SUCCESS.flag
├── assets/                        # corona9_base.mat + 10-15 file .max phụ kiện
├── config/                        # schemas.py, furniture_standards.json, factory_profiles/...
├── memory/ & logs/ & cloud/ & zalo_extension/
└── tests/
    ├── test_max_plugin_compat.py  # [MỚI] Quét AST cấm cú pháp > Python 3.9 & cấm import ngoài
    └── fixtures/
        ├── golden_ir_wardrobe.json
        └── golden_ir_kitchen_L.json
```

| Giai đoạn | Thời gian | Đầu việc kỹ thuật | Nghiệm thu |
| :---: | :---: | :--- | :--- |
| **GĐ 0** | Ngày 1–2 | Chạy `probe_max_env.py`; chốt `schemas.py` + `golden_ir_*.json` + `test_max_plugin_compat.py`; **test sớm SketchUp 2023** xuất 1 khối có lỗ khoét về `v2020` qua `SUCCESS.flag`. | Max gọi FastAPI mượt; SketchUp tự xuất `v2020` và tự thoát sạch. |
| **GĐ 1** | Tuần 1 | `cabinet_compiler.py` (Tủ áo + tháp 4 tầng) + `design_auditor.py` + `ir_builder.py` (`Dummy`, Corona 9) + Panel `QGraphicsView`. | Dựng tủ áo `< 2 phút`, sửa đè sạch `1-step Ctrl+Z`. |
| **GĐ 2** | Tuần 2 | Hoàn thiện `skp_export_script.rb` (Phương án A) + `wall_extractor.py` (`.dae`) + `dxf_exporter.py` + `bom_estimator.py`. | Thả `.dxf` khớp CAD; `.skp` v2020 nhẹ ~15–25 Group, đo chuẩn `mm`. |
| **GĐ 3** | Tuần 3–5 | Bổ sung **Lavabo**, **Tủ bếp L/U** (`tier`, `shapely`, MEP MRB), **Kệ TV**. | Chạy thật 5–10 công trình, giảm 50–60% thời gian dựng & xuất bản vẽ. |
| **GĐ 4–5** | Tháng 3+ | Kho Mẫu Chuẩn + Tự học từ `edit_diffs.jsonl` + LAN Cloud Telegram + Mở rộng tủ giày/bàn/giường. | Giảm tỷ lệ sửa tay `< 20–30%`. |