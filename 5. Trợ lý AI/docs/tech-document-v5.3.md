# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN TRIỂN KHAI (MASTER SPECIFICATION — v5.3-Impl-Ready)

## Hệ thống MỘC 3ds Max 2023 & Corona 9 Builder (Nội thất Hiện đại & Bo cong) + LAN Cloud Tự Học

> **Phiên bản tài liệu:** `v5.3-Impl-Ready` (Nâng cấp từ `v5.2-Freeze` — Đóng băng hợp đồng kiến trúc, sẵn sàng nạp vào Antigravity code GĐ 0)
>
> **Ngày chốt:** 17/12/2026
>
> **Môi trường đích đã xác nhận:** 3ds Max 2023 (Python 3.9 + `pymxs` + `PySide2`) · Corona 9 · **SketchUp 2023** (đã cài sẵn & kích hoạt, xuất ép `VERSION_2020`) · AutoCAD (DXF 1:1)
>
> **Kho mã nguồn:** `E:\Antigravity\5. Trợ lý AI\` (`https://github.com/SonVu91/antigravity-project`)
>
> **Triết lý thiết kế:** **1 Nguồn Dữ liệu (`CabinetSpec` JSON) $\rightarrow$ 1 Bộ Biên Dịch Duy Nhất (`PartList IR`) $\rightarrow$ 3 Đầu ra Tự động (3ds Max / SketchUp / DXF+BOM).** Tiêu chuẩn nội thất chỉ là *giá trị khởi tạo mặc định*, hỗ trợ ghi đè linh hoạt mọi kích thước phi tiêu chuẩn theo từng công trình và từng khoang tủ.

---

## 1. KIẾN TRÚC TỔNG THỂ & TẦNG TRUNG GIAN `PartList IR`

### 1.1. Tách 2 mảnh độc lập & Tách môi trường cài đặt
| Thành phần | Mảnh 1 (~80%): **MỘC — 3ds Max 2023 Builder** | Mảnh 2 (~20%): **LAN Cloud Telegram** |
| :--- | :--- | :--- |
| **Mục tiêu** | Dựng đồ gỗ công nghiệp hiện đại (thẳng, bo cong, chữ I/L/U, phi tiêu chuẩn) chuẩn Corona 9 $\rightarrow$ Xuất `.skp` v2020 sạch + BOM 2 sheet + Ảnh 2D + `.dxf` 1:1 | Trợ lý việc vặt 24/24 (`/tasks`, `/memory`, Zalo Read-Only, `living_profile`) |
| **Hạ tầng & Cài đặt** | PC Local: FastAPI `:8000` (`.venv` dùng **`requirements-moc.txt`**) + Plugin 3ds Max 2023 (`Python 3.9` thuần, **0 thư viện ngoài**, dùng `urllib.request`) | Vercel Fluid Compute + Neon Postgres (dùng riêng **`requirements-cloud.txt`** để tránh xung đột gói nặng `shapely`/`ezdxf`/`openpyxl`) |
| **Luồng giao tiếp** | `PySide2` gọi HTTP trên `QThread` (có `timeout` + `threading.Event` hủy) $\rightarrow$ phát `Signal` về **Main Thread** $\rightarrow$ chạy `pymxs` trong `undo` block | App Telegram + Chrome Extension / MacroDroid |

### 1.2. Kiến trúc 1 Bộ Biên Dịch Duy Nhất (`agents/cabinet_compiler.py`)
Triệt tiêu hoàn toàn tình trạng lặp logic dựng tủ ở 4 nơi và chống lệch dữ liệu giữa 3ds Max – SketchUp – DXF – BOM:

```text
[CabinetSpec JSON] (từ AI / Preset / Kho Mẫu + Overrides của tủ)
          │
          ▼
[agents/cabinet_compiler.py]  <── DUY NHẤT 1 nơi tính toán hình học & kết cấu
   • Áp dụng Tháp Kế Thừa 4 tầng (Standard -> Factory -> Boss -> Override)
   • Sinh danh sách tấm ván, kính, đá, rãnh LED, khối thiết bị, lỗ khoét
   • Chạy Design Auditor 3 cấp (Vàng / Cam / Đỏ) + AABB Collision Check
          │
          ▼
[CompiledCabinet JSON ("PartList IR")]
   • parts[]: id, group, role, material_group, origin(x,y,z), size(w,d,h),
              rotation_z, shape_type(BOX/EXTRUSION/CURVE), polygon_2d,
              cutouts[], pivot_local, grain_axis, skp_export_mode
   • mep_points[]: type(DIEN/NUOC), code, x, y, elevation_z, label
   • audit_report: status(OK/WARN/CONFIRM_REQUIRED/BLOCK), items[]
   • summary_2d: dữ liệu vẽ mặt đứng tương tác cho PySide2 & xuất SVG/PNG
          │
   ┌──────┼──────────────────┬──────────────────┐
   ▼      ▼                  ▼                  ▼
3ds Max   SketchUp 2023      DXF + SVG/PNG      BOM Excel
(In 3D    (Ruby đọc parts[]  (Chiếu 2D từ       (Cộng diện tích
 từ IR)    gọi .mm -> v2020)  parts[]/mep[])     từ parts[])
```

---

## 2. HỢP ĐỒNG HỆ TỌA ĐỘ & ĐỊNH VỊ (`Coordinate Contract`)

Bắt buộc tuân thủ đồng nhất ở cả Backend, 3ds Max và SketchUp:

```text
         (+Y: Vào phía TƯỜNG)
                 ▲
                 │
   (0,0,0) ──────┼──────► (+X: Sang PHẢI mặt tiền tủ)
   Góc Trái-     │
   Sau-Đáy       ▼
         (-Y: Hướng MỞ CÁNH ra phòng)
         (+Z: Hướng LÊN TRÊN, tính từ base_z thực tế của Box)
```

* **Đọc khối `Box` định vị (tủ chữ I):** Đọc kích thước trong **Local Space** (`width`, `length`, `height` nhân trị tuyệt đối `scale`), lấy góc xoay `rotation_z` từ transform ma trận, và lấy **`base_z = box.min.z`** (hỗ trợ nền WC hạ cốt `-30` đến `-50mm`, bệ bếp bê tông xây sẵn). Báo lỗi ngay nếu phát hiện **negative scale / mirror**.
* **Đọc đường `Line/Spline` (tủ chữ L/U):** Đọc mảng đỉnh theo thứ tự `segments[]`, tính pháp tuyến hướng mặt tiền và vẽ mũi tên preview trong Panel. Cung cấp nút **`[⇄ Đảo Mặt Tường]`** trên Panel để lật hướng mặt tiền trong 1 click nếu anh vẽ Spline ngược chiều.
* **Đơn vị:** 100% `mm` (`float`) trong toàn bộ JSON, Backend và 3ds Max. Riêng Ruby SketchUp **bắt buộc** gọi `.mm` cho mọi giá trị tọa độ/kích thước.

---

## 3. CƠ CHẾ ĐỒ PHI TIÊU CHUẨN: THÁP GHI ĐÈ 4 TẦNG & KIỂM TOÁN 3 CẤP

### 3.1. Tháp Kế Thừa Tham Số 4 Tầng (Parameter Override Cascade)
Tầng dưới luôn ghi đè tầng trên nhưng **không bao giờ sửa ngược lên file chuẩn**:
1. `config/furniture_standards.json` *(Chuẩn ngành mặc định)*
2. `config/factory_profiles/<xuong>.json` *(Hồ sơ xưởng đang chọn — validate bằng Pydantic)*
3. `config/boss_style_rules.json` *(Thói quen cá nhân của anh)*
4. **`overrides` của chiếc tủ hiện tại & `module_overrides` của từng khoang** *(Đọc từ Box vẽ trong Max + lệnh tiếng Việt + sửa trực tiếp trên Panel — ví dụ cả bếp sâu `600`, riêng khoang tủ lạnh sâu `700`)*

> **Quy tắc Schema bắt buộc:** Mọi kích thước hình học (`W, D, H`, chân, phào, dày ván, dày đá, khe hở) đều là **`float`** với biên độ rộng (vd: `depth: 200..1200`, `plinth_height: 0..300`, `top_filler: 0..200`). **Tuyệt đối không dùng `Literal`** khóa cứng kích thước chẵn.

### 3.2. Quy tắc Neo Thông Số Khi Co Giãn Phi Tiêu Chuẩn
* **Lỗ khoét chậu/bếp:** Neo cố định từ **mép trước mặt đá vào `55–65mm`** (phần sâu dư khi tăng `D` từ `600` lên `650mm` tự dồn ra phía sau để đi ống/thoáng lưng).
* **Ray ngăn kéo:** Tự động nhảy theo bậc ray chuẩn (`300 / 350 / 400 / 450 / 500 / 550mm`), chọn bậc lớn nhất thỏa `ray <= D_inner - 35mm`.
* **Góc chữ L:** Tính động theo `segment_A.depth` và `segment_B.depth` (hỗ trợ 2 cạnh khác chiều sâu).
* **Thiết bị (MRB, tủ lạnh, lò, chậu):** Giữ nguyên kích thước thật, không kéo giãn theo `D` tủ.

### 3.3. Kiểm Toán Kỹ Thuật 3 Cấp (`agents/design_auditor.py`)
1. **Cảnh báo Vàng (`WARN` — Dựng thẳng):** Khác chuẩn mặc định nhưng an toàn (vd: bếp sâu `650mm`, mặt đá mỏng `20mm`, tủ áo `D_inner` từ `480–519mm`, $100 \le R < 120\text{mm}$).
2. **Cảnh báo Cam (`CONFIRM_REQUIRED` — Có nút `[✓] Xác nhận làm theo yêu cầu`):** Vượt ngưỡng khuyến nghị xưởng nhưng vẫn thi công được (cánh mở `601–650mm`, tủ áo `D_inner < 480mm`, đợt `17mm` dài `801–900mm`, $70 \le R < 100\text{mm}$). Khi anh xác nhận, hệ thống vẫn dựng 3D và **tự động in dòng lưu ý xưởng vào ảnh 2D & BOM Excel**.
3. **Lỗi Đỏ (`BLOCK` — Chặn cứng vật lý):** Sai số cộng dồn kích thước $> 1.0\text{mm}$, sai `System Unit`/`SystemScale`, lỗ khoét `cutout_w` hoặc `cutout_d` đâm vào vách/mép đá, tâm ống thoát nước đâm vách thùng, phát hiện **AABB Collision** (2 tấm ván đâm xuyên nhau), hoặc $R < 70\text{mm}$.

---

## 4. QUY CHUẨN KỸ THUẬT 4 HỆ ĐỒ GỖ CỐT LÕI (ĐÃ CHUẨN HÓA SỐ HỌC)

### 4.1. Thông số chung (`furniture_standards.json` & `factory_profiles/*.json`)
* **Độ dày ván:** Thùng `17.0mm` (MDF) / `17.5mm` (Plywood); khoang chậu bếp & 100% tủ lavabo dùng **`WPB 17.0mm`**; cánh `17.0mm` hoặc `18.0mm`; hậu `9.0mm` lùi `10.0mm`.
* **Cấu tạo liên kết (`construction_method` trong `factory_profiles`):** Cho phép chọn `hoi_boc_day` (mặc định) hoặc `day_boc_hoi`, kiểu tay nắm mặc định (`vat_45` / `gola` / `tay_nam_noi`).
* **Mặt đá kẹp `40mm` chống Z-fighting:** Tấm đá ngang `20mm` + dải yếm ghép mòi cao `20mm` **chỉ sinh tại các cạnh hở mặt trước/hông hở** (không sinh ở cạnh áp tường). Hỗ trợ ghi đè `stone_apron_height = 0` khi làm đá mỏng `20mm`.
* **4 kiểu bo cong:** `FILLET_2D`, `CURVED_PANEL`, `FLUTED_CURVE`, `ARCH_PANEL`. Không đục lỗ cam chốt/bản lề, không nesting.

### 4.2. Hệ Tủ Bếp (`kitchen`) — Layer `MOC_TB_XX_<PHONG>`
* **9 Group:** `TBXX_DUOI_THUNG`, `TBXX_DUOI_CANH`, `TBXX_TREN_THUNG`, `TBXX_TREN_CANH`, `TBXX_TUKHO_THUNG`, `TBXX_TUKHO_CANH`, `TBXX_DA_OP`, `TBXX_BO_CONG`, `TBXX_THIET_BI`, `TBXX_LED`.
* **Thông số khởi tạo mặc định (ghi đè tự do):** Cao mặt đá `810–860mm` (mặc định `820mm`), sâu tủ dưới `600mm` (mặt đá phủ bì `610–620mm`), chân `80mm` lùi `50mm`, khoảng hở kính ốp `600–650mm`, sâu tủ trên `350mm`, cao tủ trên `700–1000mm`, phào trần `50mm`, khe tản nhiệt tủ lạnh hai bên `20mm` & trên `30–50mm`.
* **Xử lý đặc thù:**
  * Góc chữ L/U: Tách riêng khoảng lùi góc mù tủ dưới (`segment_B.base_depth`) và tủ trên (`segment_B.upper_depth`); chèn nẹp góc `50×50mm` (tự tăng lên `65–75mm` hoặc cảnh báo Cam nếu dùng `tay_nam_noi`); dùng **`shapely`** gộp 2D mặt đá thành 1 đường bao duy nhất kèm lỗ khoét.
  * Khoang **Máy rửa bát (`DISHWASHER`)** & **Tủ lạnh (`FRIDGE`)**: Không sinh tấm đáy/thùng gỗ thừa, chỉ tạo khoảng trống + hồi kẹp hai bên (nếu có).
  * Khoang **Chậu rửa (`SINK`)**: 100% `WPB 17.0mm` (vách tiếp giáp khoang khô chọn `wpb_shared` hoặc `double_wall` theo `factory_profile`), bỏ tấm nóc đặc, dựng 2 thanh giằng trước–sau. Kiểm tra cả **`cutout_w` và `cutout_d`**.

### 4.3. Hệ Tủ Áo (`wardrobe`) — Layer `MOC_TA_XX_<PHONG>`
* **7 Group:** `TAXX_THUNG`, `TAXX_CANH_GO`, `TAXX_CANH_KINH`, `TAXX_NGAN_KEO_TRONG`, `TAXX_BO_CONG`, `TAXX_PHU_KIEN`, `TAXX_LED`.
* **Thống nhất công thức `D_inner`:** `D_inner = D_outer - door_thick - door_gap - back_thick - back_recess` (với `D=600`, cánh `17mm`, khe `2mm`, hậu `9mm`, lùi `10mm` $\rightarrow$ `D_inner = 562mm`). Cảnh báo thống nhất theo **`D_inner`**: Vàng `480–519mm`, Cam `< 480mm`. Cánh lùa cộng thêm `80–100mm` ray trượt.
* **Quy ước chia khoang:** Kích thước khoang trên bảng duyệt hiển thị rõ `W_inner` (lọt lòng) và tự cộng vách `17mm` ra tổng `W_outer` (lệch $\le 1.0\text{mm}$).
* **Khóa lỗi thi công:** Ngăn kéo trong tự động hạ bậc ray theo `D_inner`, mặt lùi `25–30mm`, tự chèn **nẹp đệm `35–50mm`** phía có bản lề cánh mở; nếu là **cánh lùa**, kiểm tra không đặt ngăn kéo trong vướng mép cánh chồng. Cánh cao `> 2000mm` tự ghi chú thanh chống cong cánh vào BOM.

### 4.4. Hệ Tủ Lavabo (`vanity`) — Layer `MOC_LV_XX_<PHONG>`
* **5 Group:** `LVXX_THUNG_WPB`, `LVXX_CANH`, `LVXX_DA_OP`, `LVXX_GUONG_LED`, `LVXX_THIET_BI`.
* **Kết cấu:** 100% `WPB 17.0mm`; treo tường (gầm `250–350mm`, mặt đá `820–850mm` âm bàn / `700–750mm` dương bàn) hoặc chân đứng (`100–120mm`). Dưới chậu bỏ nóc đặc, dựng 2 giằng WPB; ngăn kéo trên tự **khoét chữ U** (`W 180–220`, `D 250–300`) né xi-phông; cánh mở khoét ô hậu `250×250mm`.
* **Gương & Điện nước:** `LVXX_GUONG_LED` nếu là **tủ gương có thùng WPB** thì xuất sang `.skp`, nếu chỉ là gương dán phẳng thì xuất khung tham chiếu. Ổ cắm chống nước đặt cách mép chậu $\ge 300\text{mm}$ (được phép nằm ngoài phạm vi chiều rộng tủ trên tường, không báo lỗi đỏ giả với lavabo `600mm`).

### 4.5. Hệ Kệ TV / Vách TV (`tv_unit`) — Layer `MOC_TV_XX_<PHONG>`
* **5 Group:** `TVXX_THUNG`, `TVXX_CANH`, `TVXX_DA_MAT`, `TVXX_VACH_NAN`, `TVXX_LED`.
* **Khóa chống đụng TV:** Tâm màn hình TV tính tự động: `tv_center_z = max(1000.0, ke_top_z + 150.0 + tv_height / 2.0)` (tránh đáy TV `75"–85"` đâm xuyên mặt kệ). Khung TV chỉ là tham chiếu (không xuất `.skp`). Chừa tối thiểu 1 khoang thoáng/kính cho thiết bị + lỗ luồn dây `Ø50–60mm`.

*(Nhóm Mở rộng GĐ 5 — Tủ giày, Bàn làm việc/phấn, Giường/Tab, Tủ rượu/Kệ sách — giữ nguyên khung thông số từ `v5.2` và áp dụng chung kiến trúc `PartList IR`.)*

---

## 5. CHI TIẾT KỸ THUẬT 3 ĐẦU RA & BẢN VÁ MÔI TRƯỜNG

### 5.1. Đầu ra 1: 3ds Max 2023 + Corona 9 (`max_plugin/`)
* **UI Panel `PySide2`:** Vẽ bản vẽ mặt đứng tương tác 2D bằng **`QGraphicsView` / `QPainter` thuần** trực tiếp từ `summary_2d` (nhẹ, mượt 50ms, không lệ thuộc `QtSvg`/`QtWebEngine`). Giao tiếp FastAPI bằng `urllib.request` trong `QThread`.
* **Quản lý `MOC_ROOT` & `AppData`:** Dùng slot `AppData` cố định riêng (ví dụ `73001`) lưu JSON nén Base64 + `schema_version` + `moc_cabinet_id`. Khi bấm `[📑 Nhân bản Phương án A/B]` hoặc phát hiện trùng ID lúc xuất file, tự động cấp `moc_cabinet_id` mới.
* **An toàn `pymxs`:** Mọi lệnh dựng/xóa chạy trên Main Thread, bọc trong `with pymxs.undo(True, "MOC_Build"):` + tạm tắt `redrawViews` trong `try...finally`. Không truyền node `pymxs` qua `QThread`.
* **`Sync Drift Guard`:** Trước khi đo kiểm tra sai lệch `> 2mm`, tự động **reset góc mở cánh về `0°`** và chỉ đo **Local Space nhóm gỗ kết cấu**.
* **Vật liệu Corona 9 & Vát cạnh:**
  * `Chamfer` (`0.8–1.0mm`, `Smooth Chamfers Only = ON`, `Min Angle = 30°`) chỉ gắn cho tấm hộp phẳng.
  * `CoronaRoundEdgesTex` (`1.0mm`, đấu sẵn `Additional bump`) dùng cho mặt đá có lỗ khoét & vách nan cong; **tách vật liệu/exclude** tại khe tiếp giáp mặt đá `20mm` và yếm mòi `20mm` để không bị vạch rãnh đen giả.
  * Tấm cong (`CURVED_PANEL`) bật `Generate Mapping Coords` trên `Spline + Extrude` / `Sweep`.
  * `assets/corona9_base.mat` dùng đường dẫn tương đối (`assets/textures/`). Chụp thumbnail Kho Mẫu Chuẩn tự động qua `gw.getViewportDib()`.

### 5.2. Đầu ra 2: SketchUp 2023 $\rightarrow$ `.skp` v2020 & BOM Excel
* **Cơ chế Ruby 1-shot an toàn (`skp_exporter.py` + `skp_export_script.rb`):**
  * Dùng **single-job lock** tránh bấm đúp treo máy.
  * Copy script và `PartList IR` JSON sang thư mục ASCII không dấu **`C:\Temp\moc_skp_job\`**.
  * Gọi `sketchup.exe -RubyStartup C:\Temp\moc_skp_job\run.rb`. Trong Ruby: dựng **mỗi tấm ván thành 1 Solid Group kín riêng biệt** (chuẩn đầu vào ABF / OpenCutList), gọi `.mm` cho mọi kích thước, lưu ép **`model.save(out_path, Sketchup::Model::VERSION_2020)`**, tự thoát sạch không hiện popup lưu, kèm `timeout` cưỡng bức từ Python.
  * **Ma trận Lọc Xuất `.skp`:** Xuất `MOC_WALL` (gộp mặt phẳng cẩn thận giữ nguyên ô cửa, khóa cứng `00_TUONG_COT_DAM`), gỗ thùng/cánh/hậu/phào/bo cong/nan, cánh kính khung nhôm, mặt đá/kính ốp, tủ gương WPB, vệt rãnh LED (`MOC_RANH_LED`), khối wireframe thiết bị (`MOC_THIET_BI_REF`). Loại bỏ 100% decor, đèn Corona, trần, sàn, rèm, TV, camera.
* **BOM Excel (`.xlsx`) gồm 2 Sheet:**
  * *Sheet 1 — Báo giá nhanh:* Tách 4 nhóm (MDF / WPB / Cánh kính / Bo cong–Nan sóng) theo `md` / `m²` mặt đứng + **bảng ghi chú các mục Cam đã xác nhận** + dòng loại trừ rõ đá/phụ kiện/thiết bị.
  * *Sheet 2 — Bóc ván tham khảo:* Tổng `m²` ván thực theo độ dày & quy đổi số tấm `1220×2440mm` (kèm hệ số hao hụt cấu hình được `15–20%`).
* **Ảnh 2D gửi Zalo:** Xuất `.png` / `.pdf` từ SVG Backend kèm đầy đủ kích thước và ghi chú xưởng.

### 5.3. Đầu ra 3: AutoCAD `.dxf` 1:1 (`ezdxf`)
* Khóa **`$INSUNITS = 4`** (Millimeters), tạo **Text Style Unicode** (`Arial`/`Tahoma`) để không lỗi tiếng Việt (`CĐ +1100`).
* 4 Layer chuẩn: `01_MOC_MB_NOI_THAT` (tách rõ ký hiệu cung mở cánh `90°`, mũi tên cánh lùa `<>`, vùng kéo ngăn kéo `400mm`), `02_MOC_RANH_TRAN`, `03_MOC_DIEN`, `04_MOC_NUOC` + Legend.
* Tự động **xếp chồng/giãn nhãn (label offset)** khi nhiều điểm chờ điện nước đứng sát nhau.

---

## 6. HỢP ĐỒNG API (`docs/api_contract.md`) & JSON MẪU

### 6.1. Danh sách Endpoint FastAPI (`:8000`)
| Method | Endpoint | Chức năng |
| :---: | :--- | :--- |
| `GET` | `/health` | Kiểm tra Backend sống + trả về danh sách `factory_profiles` hiện có |
| `POST` | `/preset/compile` | `[0-Token]` Nhận loại tủ + kích thước Box + `overrides` $\rightarrow$ trả `CabinetSpec` + `CompiledCabinet (PartList IR)` |
| `POST` | `/ai/plan` | Nhận lệnh tiếng Việt + ảnh ngoại thất (tùy chọn) + Box $\rightarrow$ gọi `llm_router` $\rightarrow$ trả `CabinetSpec` + `CompiledCabinet` |
| `POST` | `/audit/compile` | Nhận `CabinetSpec` sau khi anh sửa trên Panel (kể cả cờ `confirmed_warnings[]`) $\rightarrow$ biên dịch lại `PartList IR` trong `< 50ms` |
| `POST` | `/export/skp` | Nhận danh sách `CompiledCabinet` + đường dẫn file tường `MOC_WALL` $\rightarrow$ chạy Ruby SketchUp 2023 $\rightarrow$ trả đường dẫn `.skp` v2020 |
| `POST` | `/export/dxf` | Nhận danh sách `CompiledCabinet` kèm tọa độ World `(X, Y, rot_z)` $\rightarrow$ xuất `.dxf` 1:1 |
| `POST` | `/export/bom` | Nhận danh sách `CompiledCabinet` $\rightarrow$ xuất `.xlsx` (2 sheet) + ảnh `.png` mặt đứng |

### 6.2. Cấu trúc `CabinetSpec` JSON mẫu (Minh họa Override phi tiêu chuẩn)
```json
{
  "schema_version": "5.3",
  "moc_cabinet_id": "TB01_BEP_20261217",
  "cabinet_type": "kitchen",
  "room_name": "BEP",
  "factory_profile": "xuong_mac_dinh",
  "placement": {
    "shape": "L_SHAPE",
    "base_z": 0.0,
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
    "is_client_custom": true
  },
  "modules": [
    { "id": "M1", "segment_id": "SEG_A", "role": "FRIDGE", "width": 950.0, "module_overrides": { "base_depth": 700.0 } },
    { "id": "M2", "segment_id": "SEG_A", "role": "SINK", "width": 850.0, "cutout": { "w": 780.0, "d": 460.0 } },
    { "id": "M3", "segment_id": "SEG_A", "role": "DISHWASHER", "width": 600.0 },
    { "id": "M4", "segment_id": "SEG_B", "role": "COOKTOP", "width": 800.0, "cutout": { "w": 680.0, "d": 380.0 } }
  ],
  "confirmed_warnings": []
}
```

---

## 7. CẤU TRÚC THƯ MỤC CHUẨN (`v5.3`)

```text
E:\Antigravity\5. Trợ lý AI\
├── main.py                        # FastAPI local (:8000)
├── requirements-moc.txt           # Gói cho PC Local (fastapi, pydantic, shapely, ezdxf, openpyxl...)
├── requirements-cloud.txt         # Gói nhẹ riêng cho Vercel LAN Cloud
├── start_builder.bat              # 1-click khởi động Backend MỘC
├── docs/api_contract.md           # Hợp đồng API & JSON mẫu
├── scripts/
│   ├── probe_max_env.py           # [CHẠY NGÀY 1] Dump thông số Max 2023, Corona 9, PySide2, SketchUp 2023
│   └── verify_scene.py            # Chạy trong Max để tự kiểm chứng node, layer, AppData, kích thước
├── agents/
│   ├── cabinet_compiler.py        # [LÕI] Biên dịch CabinetSpec -> CompiledCabinet (PartList IR)
│   ├── design_auditor.py          # Kiểm toán 3 cấp (Vàng/Cam/Đỏ) + AABB Collision + SVG/PNG 2D
│   ├── preset_planner.py          # [0-Token] Sinh CabinetSpec tức thì
│   ├── cabinet_planner.py         # AI đọc tiếng Việt + ảnh ngoại thất -> CabinetSpec
│   ├── llm_router.py              # Free Pool + Fallback + Structured Outputs
│   ├── dxf_exporter.py            # [ezdxf] .DXF 1:1 ($INSUNITS=4, Unicode, chống đè chữ)
│   ├── skp_exporter.py            # Single-job lock + copy C:\Temp\moc_skp_job\ + gọi SketchUp 2023
│   └── bom_estimator.py           # Xuất Excel 2 Sheet (Báo giá nhanh + Bóc ván tấm)
├── max_plugin/                    # Python 3.9 thuần, 0 thư viện ngoài (KHÔNG import Pydantic)
│   ├── moc_panel.py               # PySide2 + QThread + QGraphicsView 2D + 6 nút quản lý + [⇄ Đảo Mặt Tường]
│   ├── wall_extractor.py          # Xuất Layer MOC_WALL cho SketchUp
│   └── max_builders/
│       └── ir_builder.py          # "Máy in 3D" đọc trực tiếp PartList IR -> dựng Max + Corona 9 + MOC_ROOT
├── bridges/skp_export_script.rb   # "Máy in SKP" đọc PartList IR -> Solid Group (.mm) -> lưu v2020 & tự thoát
├── assets/                        # corona9_base.mat (relative textures/) + 10-15 file .max phụ kiện
├── config/                        # schemas.py, furniture_standards.json, factory_profiles/, module_catalog.json...
├── memory/                        # approved_specs/ (có thumbnail) + edit_diffs.jsonl (loại trừ is_client_custom)
├── logs/moc.log                   # Log tập trung
├── cloud/ & zalo_extension/       # [ĐỘC LẬP] LAN Cloud & Zalo Read-Only
└── tests/                         # Pytest: compiler, override 4 tầng, AABB collision, góc L, SKP, DXF, BOM
```

---

## 8. LỘ TRÌNH TRIỂN KHAI 5 GIAI ĐOẠN (TỐI ƯU CHO ANTIGRAVITY)

| Giai đoạn | Thời gian | Đầu việc kỹ thuật (Chia theo Vertical Slice có test ngay) | Tiêu chí nghiệm thu thực tế |
| :---: | :---: | :--- | :--- |
| **GĐ 0: Nền móng & Probe Môi trường** | Ngày 1–3 | • Chạy `scripts/probe_max_env.py` dump `max_env_snapshot.json` (tên property thật của Corona 9 & Chamfer).<br>• Chốt `schemas.py` (`float` không `Literal`), `docs/api_contract.md`, `factory_profiles/xuong_mac_dinh.json`, tách `requirements-moc.txt`.<br>• **Test sớm SketchUp 2023:** Chạy thử `skp_export_script.rb` qua `C:\Temp\moc_skp_job\` xuất 1 khối Solid `1000×600×800mm` có lỗ khoét về `v2020`.<br>• Dựng khung FastAPI + Panel `PySide2` (`QThread`). | 3ds Max 2023 gọi FastAPI không treo UI; SketchUp 2023 tự xuất được file `.skp` v2020 đúng từng `mm` và tự thoát sạch. |
| **GĐ 1: Lõi `PartList IR` + Tủ Áo MVP** | Tuần 1–2 | • Viết `cabinet_compiler.py` (tháp Override 4 tầng + Tủ áo) + `design_auditor.py` (3 cấp Vàng/Cam/Đỏ + AABB) + `pytest` pass 100%.<br>• Viết `ir_builder.py` (`MOC_ROOT`, `AppData` slot `73001`, `Sync Drift Guard`, Pivot cánh, `Chamfer`/RoundEdges) + `verify_scene.py`.<br>• Hoàn thiện preview 2D `QGraphicsView` + Tab Preset & AI Ảnh Mẫu. | Dựng xong 1 tủ áo chuẩn Corona 9 trong `< 2 phút` (kể cả kích thước phi tiêu chuẩn); kéo/xoay không lệch gốc; bấm `[🔄 Sửa Tủ]` dựng đè sạch (`1-step Ctrl+Z`). |
| **GĐ 2: Hoàn thiện SKP, DXF & BOM** | Tuần 3–4 | • Hoàn thiện `skp_export_script.rb` & `wall_extractor.py` đọc trực tiếp `PartList IR` (Ma trận lọc sản xuất).<br>• Viết `dxf_exporter.py` (`$INSUNITS=4`, Unicode, chống đè chữ) + `bom_estimator.py` (Excel 2 sheet + PNG mặt đứng). | Thả `.dxf` vào CAD gốc khớp 100%; `.skp` v2020 chỉ có Tường/Cột/Dầm + Solid từng tấm ván + rãnh LED + khối thiết bị; xưởng mở đo chuẩn từng `mm`. |
| **GĐ 3: Phủ 80% Đồ Gỗ Kiếm Tiền** | Tuần 5–8 | • Bổ sung trình biên dịch trong `cabinet_compiler.py` cho: **Lavabo** (100% WPB, khoét chữ U xi-phông), **Tủ bếp** (chữ I/L/U động theo `segment.depth`, `shapely` mặt đá, khoang MRB/tủ lạnh), **Kệ TV** (khóa `tv_center_z`, vách nan).<br>• Bổ sung đủ 15 file `.max` phụ kiện. | Áp dụng vào 5–10 công trình thật; thời gian dựng khối + ra 4 bản vẽ CAD giảm tối thiểu 50–60%. |
| **GĐ 4: Tự Học & Nối LAN Cloud** | Tháng 3–4 | • Bật Kho Mẫu Chuẩn (Thumbnail Grid chụp tự động) + đề xuất luật từ `edit_diffs.jsonl` (bỏ qua `is_client_custom`).<br>• Nối webhook tóm tắt khối lượng sang LAN Telegram + đóng gói plugin `.mzp`. | Tỷ lệ phải sửa lại phương án AI giảm `< 20–30%`; cài 1-click cho máy phụ. |
| **GĐ 5: Mở rộng & Chuẩn hóa Đội ngũ** | Tháng 5–12 | • Mở rộng module: Tủ giày, bàn làm việc/phấn, giường/tab, tủ rượu/kệ sách.<br>• Xây 30–50 Preset hiện đại & sẵn sàng tùy chọn thương mại hóa. | Nhân sự vẽ phụ cài vào dựng đúng chuẩn kỹ thuật & thẩm mỹ của anh. |