# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN THỰC CHIẾN (MASTER SPECIFICATION — v5.2-Freeze)

## Hệ thống MỘC 3ds Max 2023 & Corona 9 Builder (Nội thất Hiện đại & Bo cong) + LAN Cloud Tự Học

> **Phiên bản tài liệu:** `v5.2-Freeze` (Bản đóng băng kiến trúc — Sẵn sàng code GĐ 0)
>
> **Ngày chốt:** 17/12/2026
>
> **Kho mã nguồn:** `E:\Antigravity\5. Trợ lý AI\` (`https://github.com/SonVu91/antigravity-project`)
>
> **Triết lý thiết kế:** **1 Nguồn Dữ liệu (JSON) — 3 Đầu ra Tự động — Tách biệt Thiết kế & Gia công.** Anh làm việc 100% trong 3ds Max 2023 (không cần học SketchUp hay bóc ABF). AI chỉ hiểu tiếng Việt, xem ảnh mẫu gợi ý ngoại thất và điền JSON theo Schema cứng; Code toán học kiểm soát 100% tiêu chuẩn nội thất hiện đại; Python (`pymxs`) dựng hình sạch chuẩn Render Corona 9, đồng thời tự động sinh file `.skp` sạch (bản 2020, **chỉ Tường/Cột/Dầm + Đồ gỗ sản xuất**) gửi xưởng và file `.dxf` mặt bằng 1:1 hỗ trợ 4 bản vẽ AutoCAD (Nội thất, Trần, Đèn, Điện nước).

---

## 1. KIẾN TRÚC TỔNG THỂ: TÁCH 2 MẢNH ĐỘC LẬP & AN TOÀN LUỒNG

| Thành phần | Mảnh 1 (Trọng tâm ~80%): **MỘC — 3ds Max 2023 Builder** | Mảnh 2 (~20%): **LAN Cloud Telegram** |
| :--- | :--- | :--- |
| **Mục tiêu** | Dựng đồ gỗ công nghiệp hiện đại (có bo cong, chữ I/L/U) chuẩn Render Corona 9 $\rightarrow$ Xuất `.skp` sạch (Tường/Cột/Dầm + Đồ gỗ) + BOM 4 nhóm giá + Ảnh 2D gửi xưởng & `.dxf` hỗ trợ 4 bản vẽ CAD | Trợ lý việc vặt 24/24: nhắc việc (`/tasks`), ghi chú (`/memory`), hỏi đáp nhanh, tóm tắt Zalo Read-Only |
| **Nơi chạy** | Trực tiếp trên PC: FastAPI `:8000` (`.venv` riêng) + Plugin **3ds Max 2023** (`Python 3.9` tích hợp sẵn + `pymxs` + `PySide2` Dockable Panel, **0 thư viện ngoài**) | Vercel Fluid Compute + Neon Postgres (giữ nguyên hạ tầng cũ) |
| **Luồng giao tiếp** | **Bất đồng bộ an toàn (`QThread` + `Signal/Slot`):** Panel `PySide2` gọi HTTP trên luồng phụ (có nút Hủy, không treo UI 3ds Max) $\rightarrow$ phát `Signal` trả JSON/SVG về **Main Thread** $\rightarrow$ chạy `pymxs` dựng hình | App Telegram + Chrome Extension / MacroDroid (Zalo) |
| **Hồ sơ Xưởng & Mở rộng** | Tách rời thông số kỹ thuật vào `config/factory_profiles/*.json` (dễ đổi xưởng hoặc thương mại hóa sau này); cấu trúc `max_plugin/` sẵn sàng đóng gói 1-click `.mzp` | Tự tổng hợp **Hồ sơ sống (`living_profile`)** định kỳ hàng tuần qua QStash Cron |

---

## 2. LUỒNG LÀM VIỆC 5 BƯỚC THỰC CHIẾN HÀNG NGÀY

```text
[Bước 1: Dựng vỏ phòng trong 3ds Max 2023 từ mặt bằng CAD]
(Khóa kiểm tra: System Unit = Millimeters, SystemScale = 1.0, Active Renderer = Corona 9,
 gốc World (0,0) khớp CAD; Tường + Cột + Dầm trần đặt trong Layer: MOC_WALL)
                                        │
                                        ▼
[Bước 2: Chọn đối tượng định vị -> Nhập yêu cầu trên Panel MỘC (PySide2)]
   • Định vị: Chọn 1 khối Box (tủ thẳng chữ I — đọc Bounding Box đã nhân Scale)
              HOẶC chọn 1 đường Line/Spline bám mép tường (tủ bếp chữ L/U)
   • 3 chế độ: [⚡ Tab Dựng Nhanh Preset (0 token, 0.2s)]
               [🖼️ Tab Kho Mẫu Đẹp Của Anh (Thumbnail Grid, 0 token)]
               [✨ Tab AI Ảnh Mẫu (Tiếng Việt + Ảnh ngoại thất)]
                                        │
                                        ▼
[Bước 3: Duyệt PHIẾU TÓM TẮT (6 mục) + Hình chiếu đứng 2D SVG tương tác]
(Sửa trực tiếp kích thước khoang trên bảng -> Khoang kế tự co giãn, vẽ lại SVG trong 50ms)
                                        │
                                        ▼
[Bước 4: 1-Click dựng 3D chuẩn Corona 9 (1-step Ctrl+Z) -> Nhân bản Phương án A/B -> Render]
                                        │
                          (Khách duyệt phương án cuối cùng)
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
[Bước 5A: 1-Click Xuất SKP Sạch (v2020)     [Bước 5B: 1-Click Xuất DXF Mặt Bằng 1:1
 TƯỜNG/CỘT/DẦM + ĐỒ GỖ + BOM 4 nhóm giá     khớp gốc World (0,0) + Vùng mở cánh +
 + Ảnh 2D Mặt Đứng gửi Xưởng]               Ranh Trần + Block Điện Nước + Legend]
```

### Quy chuẩn Phiếu Tóm tắt Phương án (Hiển thị trước khi dựng 3D)
1. **Thông tin khóa cứng & Hướng mặt tiền:** Tên hạng mục, phủ bì `W × D × H` (`mm`) đọc từ Bounding Box thực tế (hoặc mảng cạnh `segments[]` cho tủ chữ L/U), nút xoay nhanh hướng mặt tiền (`0° / 90° / 180° / 270°`), tùy chọn `D` là *phủ bì gồm cánh* (mặc định) hay *sâu thùng*.
2. **Sơ đồ bố cục & Hình chiếu đứng 2D SVG (`0 token AI`):** Kích thước lọt lòng từng khoang (`mm`), cộng dồn tổng rộng/cao (`OK` hay lệch), cho phép nhập sửa nhanh chiều rộng từng khoang trực tiếp trên giao diện để cập nhật SVG tức thì mà không cần gọi lại AI.
3. **Danh mục bo cong & Thiết bị:** Kiểu bo (`FILLET_2D` / `CURVED_PANEL` / `FLUTED_CURVE` / `ARCH_PANEL`), bán kính $R$ (`mm`), thiết bị đục mặt đá (chậu rửa, bếp từ, lavabo).
4. **Quy cách ván & Vật liệu Corona 9:** Ván thùng (`17.0mm` MDF / `17.5mm` Plywood / `WPB 17.0mm` khoang ướt) đọc từ `factory_profiles/*.json`, vật liệu cánh dưới/trên, đá bếp, kính, LED `3000K`.
5. **Cấu trúc Layer & Group sẽ tạo:** Hiển thị trước tên Layer, `MOC_ROOT` và danh sách Group chức năng.
6. **Cảnh báo kỹ thuật 2 cấp độ:**
   * **Cảnh báo Vàng (Warning — cho phép dựng tiếp):** Cánh mở `550–600mm`, sâu lọt lòng tủ áo hơi chật (`480–519mm`, ví dụ phủ bì `550mm`), bán kính uốn nhỏ ($100 \le R < 120\text{mm}$).
   * **Lỗi Đỏ (Hard Block — bắt buộc sửa):** Sai số cộng dồn kích thước $> 1.0\text{mm}$, sai `System Unit`/`SystemScale`, cánh mở $> 600\text{mm}$, bán kính uốn quá gắt ($R < 100\text{mm}$), **lỗ khoét chậu/bếp vượt quá lòng khoang thùng** (`cutout_w > khoang_lot_long - 40mm`), hoặc tâm thoát nước lavabo/bếp đâm vào vách thùng.

---

## 3. QUY CHUẨN KỸ THUẬT NỘI THẤT HIỆN ĐẠI (SSOT & FACTORY PROFILES)

Thông số chung đặt tại `config/furniture_standards.json` và cho phép ghi đè theo xưởng gia công tại `config/factory_profiles/*.json` (kiểm toán cứng bởi `agents/design_auditor.py`, sai số cộng dồn $\le 1.0\text{mm}$):

* **Độ dày ván & Kết cấu thật (mặc định `xuong_mac_dinh.json`):** Ván thùng `17.0mm` (MDF/Melamine) hoặc `17.5mm` (Plywood); khoang chậu rửa bếp và toàn bộ tủ lavabo mặc định nhựa chống ẩm **`WPB 17.0mm`**; ván cánh `17.0mm` / `18.0mm` (Acrylic–Laminate); hậu tủ `9.0mm` lùi `10.0mm`.
* **Khe hở & Tỷ lệ hiện đại:** Khe hở cánh `2.0mm`; chiều rộng cánh mở $\le 600\text{mm}$; nhịp đợt ván `17mm` tối đa $\le 800\text{mm}$ (rộng hơn phải chèn vách đứng chống võng).
* **Thông số kiến trúc mặc định xưởng:**
  * Chân tủ cao **`80mm`**, lùi mặt trước **`50mm`**; phào/nẹp kịch trần **`50mm`**.
  * **Mặt đá bếp/lavabo bo kẹp `40mm` (Chống Z-fighting tuyệt đối):** Tấm đá nằm ngang dày `20mm` đặt trên đỉnh thùng + dải yếm ghép mòi mặt trước đặt **nối tiếp ngay bên dưới mặt đá, cao đúng `20mm`** (tổng mặt đứng đúng `40mm`, không chồng lấn bề mặt).
* **4 kiểu bo cong hiện đại:**
  1. `FILLET_2D`: Đợt, mặt bàn, mặt đá, nóc tủ bo góc 2D.
  2. `CURVED_PANEL`: Hông tủ, đầu bàn đảo bo cong (khuyến nghị $R \ge 120\text{–}150\text{mm}$).
  3. `FLUTED_CURVE`: Vách nan sóng / lam dọc xếp bám đường cong.
  4. `ARCH_PANEL`: Hốc vòm / tấm khoét vòm hiện đại.
* **Phân ranh giới Thiết kế vs Gia công (Cố ý lược bỏ CAM):** Không đục lỗ cam chốt/bản lề, không xếp ván Nesting và không trừ chỉ dán cạnh vào kích thước 3D.

---

## 4. QUY CHUẨN CHI TIẾT TỪNG HỆ ĐỒ GỖ (`config/module_catalog.json`)

### 4.1. Hệ Tủ Bếp (`kitchen.py` — Layer `MOC_TB_XX_<PHONG>`)
* **Danh sách 9 Group chức năng:** `TBXX_DUOI_THUNG` (khoang chậu `WPB`) · `TBXX_DUOI_CANH` · `TBXX_TREN_THUNG` · `TBXX_TREN_CANH` · `TBXX_TUKHO_THUNG` & `TBXX_TUKHO_CANH` · `TBXX_DA_OP` (mặt đá & kính/đá ốp tường tách 2 object) · `TBXX_BO_CONG` · `TBXX_THIET_BI` · `TBXX_LED`.
* **Xử lý Tủ bếp chữ L/U (`segments[]` + `shapely`):**
  * Tự động nhận góc giao $90^\circ$, trừ khoảng lùi góc mù và chèn tự động **thanh nẹp góc chữ L (`50×50mm`)** ở cả tủ dưới và tủ trên để mở cánh/kéo ngăn kéo cạnh A không va tay nắm cạnh B.
  * Dùng thư viện **`shapely`** ở Backend để **gộp 2D (Union)** toàn bộ các đoạn mặt đá chữ L/U thành đúng **1 đường bao ngoài liền mạch** kèm danh sách lỗ khoét chậu/bếp trước khi dựng `Spline + Extrude`.
* **Khoang chậu rửa & Bếp từ:** Tự động bỏ tấm nóc đặc và dựng **2 thanh giằng trước–sau** để tránh tấm gỗ đâm xuyên lòng chậu/thân bếp.
* **Điểm chờ DXF:** Cấp/thoát nước đúng tâm khoang chậu (`04_MOC_NUOC`); nguồn bếp từ, hút mùi, lò nướng, máy rửa bát, LED gầm tủ trên (`03_MOC_DIEN`).

### 4.2. Tủ Áo (`wardrobe.py` — Layer `MOC_TA_XX_<PHONG>`)
* **Danh sách 7 Group chức năng:** `TAXX_THUNG` · `TAXX_CANH_GO` · `TAXX_CANH_KINH` · `TAXX_NGAN_KEO_TRONG` · `TAXX_BO_CONG` · `TAXX_PHU_KIEN` · `TAXX_LED`.
* **Phủ bì & kết cấu chung:**
  * Sâu phủ bì `D`: mặc định **`600mm`** cho cánh mở (lọt lòng ~`561mm`); **cánh lùa** cộng thêm `80–100mm` ray trượt (thường `650–680mm`). Cảnh báo vàng nếu `< 550mm`.
  * Phân tầng chiều cao `H` (`2600–2800mm`): chân `80mm` (lùi `50mm`), tầng sử dụng dưới `1900–2150mm` (cánh mở cao `> 2000mm` ghi chú thêm thanh **tăng cứng chống cong cánh**), tầng khoang vali/chăn màn trên `450–650mm` + phào trần `50mm`.
  * Chia khoang ngang: khoang 1 cánh `400–550mm`, khoang 2 cánh `800–1050mm` (giữ mỗi cánh $\le 600\text{mm}$).
* **Công năng bên trong & khóa lỗi thi công:**
  * Khoang treo dài (váy/áo khoác): cao lọt lòng `1350–1500mm`; treo ngắn 2 tầng: mỗi tầng `900–1050mm`; đợt gấp: bước `300–350mm`; suốt treo đặt dưới đáy đợt trên `60–80mm`.
  * **Ngăn kéo trong:** Mặt cao `160–220mm`, ray sâu `450–500mm`, mặt lùi trong `25–30mm`. **Bắt buộc:** phía có bản lề cánh mở tự động chèn **thanh nẹp đệm rộng `35–50mm`** để ngăn kéo không va bản lề chén.
  * **Ngăn kéo lộ ngoài:** Tùy chọn hở mặt vát `45°` / khe móc `20–25mm` không tay nắm.
* **Cánh kính & bo cong:**
  * Cánh kính khung nhôm: profile viền rộng `20–25mm`, dày `20–22mm`, kính cường lực `5mm` (xám khói/trà/trong) — tách riêng object khung & kính.
  * Hông bo cong hở đợt trang trí: sâu bằng thùng, rộng `250–350mm`, $R = 120\text{–}250\text{mm}$, đợt hở cách đều `320–400mm`.
* **LED & Điểm chờ DXF:** Thanh nhôm `10×10mm` âm dọc hông trong (lùi `40–50mm`) hoặc gầm đợt; DXF vẽ cung mở cánh `90°`, ranh trần phào tủ, nguồn driver LED (`CĐ +2200` / nóc tủ).

### 4.3. Tủ Lavabo (`vanity.py` — Layer `MOC_LV_XX_<PHONG>`)
* **Danh sách 5 Group chức năng:** `LVXX_THUNG_WPB` · `LVXX_CANH` · `LVXX_DA_OP` · `LVXX_GUONG_LED` · `LVXX_THIET_BI`.
* **Kiểu lắp & kích thước chuẩn:**
  * **Treo tường** (mặc định): gầm cách sàn `250–350mm`; mặt đá `CĐ +820–850mm` (chậu âm/bán âm) hoặc hạ xuống `CĐ +700–750mm` (chậu dương bàn cao `130–150mm`).
  * **Chân đứng** (tùy chọn): chân nhựa/inox cao `100–120mm`.
  * Rộng `W`: `600 / 800 / 1000 / 1200mm`; sâu `D`: `480–550mm` (WC nhỏ `450mm` đi chậu mini).
* **Kết cấu chống nước & tránh ống xi-phông:**
  * **100% thùng, vách, đáy, hậu, mặt ngăn kéo dùng `WPB 17.0mm`** (tách rõ nhóm giá WPB trong BOM).
  * Dưới chậu bỏ tấm nóc đặc, dựng 2 thanh giằng WPB trước–sau (`70–100mm`).
  * **Ngăn kéo trên:** Tự động **khoét chữ U** (rộng `180–220mm`, sâu `250–300mm` tính từ hậu tủ) né bộ xả xi-phông; nếu cánh mở thì khoét ô hậu kỹ thuật `250×250mm` đúng tâm ống.
  * **Mặt đá (`*_DA_OP`):** Đá `20mm` + yếm ghép mòi `20mm` (tổng `40mm`), đục theo chế độ `am_ban` (lỗ chậu + lỗ vòi `Ø35mm`) hoặc `duong_ban` (lỗ thoát `Ø45–50mm` + lỗ vòi `Ø35mm`), tùy chọn len đá sát tường cao `80–100mm`.
* **Gương / Tủ gương LED:** Đáy gương cách mặt đá `250–350mm` (`CĐ +1100–1200mm`), cao `700–900mm`; tủ gương có hộc sâu `130–160mm`, thùng WPB + cánh gương.
* **Điểm chờ DXF:**
  * `04_MOC_NUOC`: Cấp nước nóng–lạnh (`CĐ +500–550mm`, 2 đầu cách nhau `100–150mm`) + thoát (`CĐ +450–500mm`, đúng tâm chậu — báo lỗi đỏ nếu đâm vách giữa tủ lavabo đôi).
  * `03_MOC_DIEN`: Dây chờ gương LED (`CĐ +1500–1700mm`) + ổ cắm chống nước (`CĐ +1100–1200mm`, cách mép chậu $\ge 300\text{mm}$).

### 4.4. Kệ TV / Vách TV (`tv_unit.py` — Layer `MOC_TV_XX_<PHONG>`)
* **Danh sách 5 Group chức năng:** `TVXX_THUNG` · `TVXX_CANH` · `TVXX_DA_MAT` · `TVXX_VACH_NAN` · `TVXX_LED`.
* **Kệ TV:**
  * Treo tường (gầm cách sàn `180–250mm`, mặt kệ `CĐ +450–500mm`) hoặc chân thấp (`50–80mm`, mặt kệ `CĐ +450–550mm`); sâu `D = 350–400mm`.
  * Chừa tối thiểu 1 khoang thoáng/nan hoặc cánh kính cho thiết bị (router/đầu thu/console) để tản nhiệt và không cản sóng; mặt trên gỗ hoặc đá `15–20mm`, tự đục lỗ luồn dây `Ø50–60mm`.
* **Vách ốp & Nan sóng (`*_VACH_NAN`):**
  * Vách phẳng (PVC/đá nung kết/laminate) tạo khung xương giật tường `15–20mm` giấu dây.
  * Vách nan dọc: tham số hóa bản nan (`20–30mm`), dày/sâu (`20–40mm`), khe hở (`15–25mm`).
  * Khung tham chiếu TV (`55" / 65" / 75" / 85"`, không xuất `.skp`): căn tâm màn hình `CĐ +1000–1150mm`.
* **LED & Điểm chờ DXF:** Rãnh LED khe vách & gầm kệ treo (`3000K`); `03_MOC_DIEN` đặt cụm ổ cắm nguồn + LAN + ống gen âm tường `Ø50mm` luồn HDMI sau màn hình (`CĐ +1000–1200mm`) và ổ cắm trong khoang kệ (`CĐ +250–350mm`).

### 4.5. Khung thông số chuẩn cho nhóm Mở rộng (GĐ 5)

| Hạng mục | Layer chuẩn | Phủ bì & công thái học chuẩn | Lưu ý kết cấu & Điểm chờ DXF |
| :--- | :--- | :--- | :--- |
| **Tủ giày** | `MOC_TG_XX_<PHONG>` | `D = 320–350mm` (`< 300mm` chuyển đợt nghiêng); gầm hở dép `120–180mm`; ghế thay giày `H = 420–450mm`, `D = 350–400mm`. | Khe thông gió/lá sách; LED gầm hộc dép & nguồn driver. |
| **Bàn làm việc / Bàn phấn** | `MOC_BLV_XX_` / `MOC_BP_XX_` | Mặt bàn `CĐ +730–750mm`; `D = 500–600mm` (làm việc), `420–500mm` (bàn phấn); ngăn kéo mặt `<= 120–130mm` giữ khoảng đùi `>= 600mm`. | Nắp luồn dây `Ø60mm`; ổ cắm dưới bàn `CĐ +500` / nổi `CĐ +900`, gương LED `CĐ +1200–1300`. |
| **Giường ngủ & Tab** | `MOC_GN_XX_` / `MOC_TAB_XX_` | Lọt lòng nệm `1600/1800×2000`, `2000×2200` (phủ bì cộng **`70–100mm`** mỗi chiều); vai `300–350mm`; Tab `W 400–500`, `D 350–450`, `H 400–500mm`. | Ngăn kéo gầm giường trừ khoảng tab; ổ cắm + công tắc 2 bên `CĐ +600–700mm` đúng tâm tab. |
| **Tủ rượu / Kệ sách** | `MOC_TR_XX_` / `MOC_KS_XX_` | Tủ rượu `D = 350–400mm` (cánh kính + LED rãnh đứng/ngang); kệ sách `D = 280–350mm`. | Nhịp đợt ván `17mm` $\le 800\text{mm}$ (rộng hơn chèn vách chống võng). |

---

## 5. CHI TIẾT KỸ THUẬT 3 ĐẦU RA TỰ ĐỘNG

### 5.1. Đầu ra 1: Model 3D tối ưu cho 3ds Max 2023 + Corona 9
* **Hệ thống Quản lý `MOC_ROOT` (Parent–Child + Base64 `AppData`):**
  * Mỗi món đồ có 1 `Point Helper` gốc không render (`MOC_ROOT_<MA_TU>`). Toàn bộ Group chức năng được gắn làm **Con (Child)** của `MOC_ROOT` để khi anh kéo/xoay tủ bằng tay, dữ liệu gốc đi theo 100%, không bao giờ lệch tọa độ.
  * JSON thiết kế, `schema_version` và `moc_cabinet_id` được mã hóa **Base64** lưu vào **`AppData` (`setAppData`)** của `MOC_ROOT` (miễn nhiễm lỗi tiếng Việt/ký tự đặc biệt của `User Defined Properties`).
* **Kiểm tra lệch dữ liệu (`Sync Drift Guard`):** Khi bấm xuất `.skp`/`.dxf`, plugin so sánh Bounding Box thực tế của tủ với `W × D × H` trong JSON. Nếu lệch `> 2mm` (do chỉnh tay `Editable Poly`), hiện cảnh báo ngay trên Panel.
* **Vát cạnh bắt sáng & Vân gỗ cong chuẩn:**
  * Modifier `Chamfer` (`0.8–1.0mm`, `Smooth Chamfers Only = ON`, `Min Angle = 30°`) **chỉ gắn cho tấm hộp phẳng**.
  * **Mặt đá có lỗ khoét** & **vách nan cong `FLUTED_CURVE`** dùng **`CoronaRoundEdgesTex` (`1.0mm`)** — bắt buộc nối map Bump gốc của đá/gỗ vào cổng **`Additional bump`** bên trong `CoronaRoundEdgesTex` để không mất vân nhám vốn có.
  * **Tấm cong (`CURVED_PANEL`):** Bật **`Generate Mapping Coords`** trên `Spline + Extrude` / `Sweep` thay vì `UVW Map Box` để vân gỗ chạy ôm đều theo cung tròn.
* **Đặt chuẩn Pivot cánh mở & Nút quản lý nhanh trên `PySide2`:**
  * Pivot cánh mở tự động đặt tại cạnh bản lề.
  * Thanh công cụ: `[👁️ Ẩn/Hiện Cánh]` · `[👁️ Ẩn/Hiện Đá & Ốp]` · `[🚪 Mở/Đóng Cánh 45°]` · `[📑 Nhân bản Phương án A/B]` · `[🎨 Chọn theo Nhóm]` · `[🔄 Sửa Tủ Đang Chọn]`.

### 5.2. Đầu ra 2: File SketchUp (`.skp` v2020) Sạch & Bộ Hồ sơ Giao Xưởng
* **Cơ chế xuất Ruby 1-shot an toàn (GĐ 1–4):** Gọi `sketchup.exe -RubyStartup skp_export_script.rb` (tự động nạp xong, lưu ép phiên bản **`SketchUp 2020`**, tự thoát bằng `UI.start_timer(1, false) { Sketchup.quit }`, có `timeout` tự ngắt ở `skp_exporter.py`). Chưa cần đụng SketchUp C API SDK ở giai đoạn đầu để tối ưu tốc độ phát triển.
* **Ma trận Lọc Xuất `.skp` Bắt Buộc (Phục vụ sản xuất gỗ):**

| Hạng mục trong 3ds Max | Xuất sang `.skp`? | Cách xuất tối ưu cho Xưởng CNC |
| :--- | :---: | :--- |
| Tường, Cột, Dầm, Ô cửa (`MOC_WALL`) | **Có** | Xuất trung gian `.dxf`/`.obj` $\rightarrow$ SketchUp nạp vào, gộp mặt đồng phẳng (`merge coplanar faces`), đóng Group khóa cứng `00_TUONG_COT_DAM`. |
| Thùng, Cánh gỗ, Hậu, Phào, Bo cong, Nan | **Có** | Dựng sạch 100% từ JSON, bỏ `Chamfer`, đúng từng `mm`. |
| Cánh kính khung nhôm (`*_CANH_KINH`) | **Có** | Xuất khung + tấm kính phẳng từ JSON để xưởng đo đặt kính. |
| Mặt đá & Kính ốp bếp/lavabo (`*_DA_OP`) | **Có** | Xuất khối phẳng có sẵn lỗ khoét từ JSON, tách Tag riêng. |
| Đèn LED thanh nhôm (`*_LED`) | **Chỉ xuất vệt rãnh** | Không xuất mesh đèn Corona; chỉ vẽ khối/nét chỉ định vị **rãnh phay `10×10mm`** vào Tag `MOC_RANH_LED`. |
| Chậu rửa, Bếp từ, Lò nướng, Tủ lạnh (`*_THIET_BI`) | **Chỉ xuất khối bao** | Không xuất mesh 3D nặng; chỉ xuất **khối hộp wireframe kích thước phủ bì** vào Tag `MOC_THIET_BI_REF` (bán trong suốt/ẩn mặc định). |
| Decor, Đèn trần, Trần thạch cao, Sàn, Rèm, TV, Camera | **Loại bỏ 100%** | Không đọc, không đưa vào file `.skp`. |

* **Bộ hồ sơ xuất kèm tự động:**
  1. `<TenCongTrinh>_SAN_XUAT_GO.skp` (bản 2020).
  2. **Bảng Khối Lượng Excel (`.xlsx` / `.csv`) tách 4 nhóm đơn giá xưởng:** *(1)* MDF chống ẩm chuẩn, *(2)* Nhựa chống ẩm `WPB`, *(3)* Cánh kính khung nhôm, *(4)* Chi tiết bo cong / nan sóng (hệ số gia công riêng).
  3. **Bộ ảnh Mặt đứng 2D kích thước (`.png` / `.pdf`)** xuất từ SVG để gửi nhanh qua Zalo cho xưởng báo giá.

### 5.3. Đầu ra 3: File AutoCAD (`.dxf`) Hỗ trợ 4 Bản vẽ Cốt lõi
Quét tọa độ `World (X, Y)` thực tế của `MOC_ROOT`, xuất `<TenCongTrinh>_HO_TRO_CAD.dxf` tỷ lệ `1:1` (khớp gốc tọa độ CAD ban đầu) bằng `ezdxf`:

| Layer trong `.DXF` | Nội dung MỘC tự vẽ sẵn | Hỗ trợ bản vẽ nào |
| :--- | :--- | :--- |
| `01_MOC_MB_NOI_THAT` | Đường bao mặt bằng tủ gỗ + mã tên + kích thước `W×D×H` + **nét đứt cung tròn mở cánh `90°` & vùng kéo ngăn kéo `400mm`** | **Mặt bằng bố trí nội thất** |
| `02_MOC_RANH_TRAN` | Đường nét đứt đánh dấu mép tủ kịch trần & phào trần `50mm` | **Bản vẽ trần & bố trí đèn** |
| `03_MOC_DIEN` | **CAD Block chuẩn + Text cao độ** (`CĐ +2200`, `CĐ +1400`, `CĐ +1000`, `CĐ +550`...) cho LED, bếp, hút mùi, lò, MRB, TV/HDMI, ổ cắm WC/tab + **Bảng Chú thích (Legend)** | **Bản vẽ điện** |
| `04_MOC_NUOC` | **CAD Block chuẩn + Text cao độ** cho tâm cấp/thoát nước đúng khoang chậu rửa bếp & tủ lavabo | **Bản vẽ nước** |

---

## 6. CƠ CHẾ TỰ HỌC CÓ KIỂM SOÁT (4 TẦNG — CHI PHÍ ~0 ĐỒNG)

1. **Tách vai trò Vision & Catalog + Structured Outputs:** Ảnh mẫu chỉ dùng học **Ngoại thất**; công năng bên trong lấy từ `module_catalog.json`. Đầu ra LLM ép chuẩn bằng JSON Schema + model dự phòng trong `llm_router.py`.
2. **Tầng 1 — Kho Mẫu Chuẩn (`memory/approved_specs/`):** Chỉ lưu khi anh bấm **`[⭐ Lưu làm Mẫu Chuẩn]`**; gắn `schema_version` + thẻ lọc + thumbnail hiển thị trực tiếp thành **Lưới thẻ hình ảnh (Thumbnail Grid)** trên Panel `PySide2` để chọn dựng lại trong 1 giây (0 token AI).
3. **Tầng 2 — Học Thói Quen Sửa Bài (`boss_style_rules.json`):** Ghi log `edit_diffs.jsonl` mỗi khi sửa phương án; lặp lại $\ge 3$ lần trong cùng loại đồ sẽ đề xuất luật cứng có `scope` (chỉ lưu khi anh đồng ý).
4. **Tầng 3 & 4:** Rào chắn toán học `design_auditor.py` + mở rộng module độc lập trong `max_builders/`.
5. **LAN Cloud (`living_profile`):** QStash Cron tổng hợp định kỳ trên Neon Postgres + nhận webhook tóm tắt khối lượng từ MỘC.

---

## 7. CẤU TRÚC THƯ MỤC CHUẨN

```text
E:\Antigravity\5. Trợ lý AI\
├── main.py                        # FastAPI local (:8000) chạy trong .venv riêng
├── .env.example                   # ENV Contract (giữ key cũ + GEMINI_VISION_MODEL, SKETCHUP_EXE_PATH)
├── start_builder.bat              # 1-click khởi động Backend MỘC
├── agents/
│   ├── llm_router.py              # Free Pool + Fallback + Structured Outputs
│   ├── cabinet_planner.py         # AI đọc lệnh + ảnh ngoại thất + approved_specs -> CabinetSpec
│   ├── preset_planner.py          # [0-Token] Chia khoang tức thì (0.2s) cho mẫu phổ thông
│   ├── design_auditor.py          # Kiểm toán Vàng/Đỏ, shapely Union mặt đá chữ L, SVG tương tác & PNG 2D
│   ├── dxf_exporter.py            # [ezdxf] .DXF 1:1, 4 Layer, cung mở cánh, Block cao độ + Legend
│   ├── skp_exporter.py            # Điều phối Ruby 1-shot xuất .SKP v2020 (Ma trận lọc sản xuất)
│   └── bom_estimator.py           # Xuất Excel tách 4 nhóm đơn giá xưởng (MDF / WPB / Kính / Bo cong)
├── max_plugin/                    # Cài vào 3ds Max 2023 (Python 3.9 thuần, 0 thư viện ngoài, sẵn đóng gói .mzp)
│   ├── moc_panel.py               # Dockable Panel (PySide2 + QThread), 3 Tab (Preset/Kho Mẫu/AI), SVG, 6 nút quản lý
│   ├── wall_extractor.py          # Xuất riêng Layer MOC_WALL (Tường/Cột/Dầm) sang .dxf/.obj trung gian cho SKP
│   └── max_builders/
│       ├── core_geom.py           # Ván, MOC_ROOT (Parent-Child + Base64 AppData), Pivot, Chamfer/RoundEdges, Corona 9
│       ├── wardrobe.py            # Module Tủ áo (chi tiết mục 4.2)
│       ├── kitchen.py             # Module Tủ bếp chữ I/L/U + nẹp góc 50x50 (chi tiết mục 4.1)
│       ├── vanity.py              # Module Tủ lavabo WPB + khoét chữ U xi-phông (chi tiết mục 4.3)
│       └── tv_unit.py             # Module Kệ TV / Vách nan / Hốc vòm (chi tiết mục 4.4)
├── bridges/skp_export_script.rb   # Ruby 1-shot nạp tường (gộp mặt phẳng) + dựng đồ gỗ JSON -> lưu v2020 & tự thoát
├── assets/
│   ├── corona9_base.mat           # Vật liệu Corona 9 (đấu sẵn Additional bump trong CoronaRoundEdgesTex)
│   └── max_hardware/              # 10–15 file .max tĩnh chuẩn Pivot (mm)
├── memory/
│   ├── approved_specs/            # Kho Mẫu Chuẩn (schema_version + thumbnail)
│   └── edit_diffs.jsonl           # Nhật ký sửa bài
├── config/
│   ├── factory_profiles/          # Hồ sơ thông số theo từng xưởng (xuong_mac_dinh.json...)
│   ├── furniture_standards.json   # [SSOT] Quy chuẩn chung
│   ├── module_catalog.json        # Chi tiết đầy đủ 4 hệ chính + khung Phase 5
│   ├── hardware_catalog.json      # Danh mục thiết bị + thông số cutout
│   ├── boss_style_rules.json      # Sổ luật cá nhân hóa (có scope)
│   └── schemas.py                 # Pydantic v2 schemas (mm, segments[], schema_version)
├── cloud/                         # [ĐỘC LẬP] LAN Cloud Telegram 24/24
├── zalo_extension/                # [ĐỘC LẬP] Chrome/Edge Extension Zalo Read-Only
└── tests/                         # Pytest kiểm tra toán học, góc chữ L, lỗ khoét, lọc SKP, DXF & BOM
```

---

## 8. LỘ TRÌNH PHÁT TRIỂN THỰC TẾ (5 GIAI ĐOẠN)

| Giai đoạn | Thời gian | Đầu việc kỹ thuật cụ thể | Tiêu chí nghiệm thu thực tế |
| :---: | :---: | :--- | :--- |
| **GĐ 0: Nền móng & Tài sản** | Ngày 1–3 | • Chốt `schemas.py` (`segments[]`, `schema_version`), `furniture_standards.json`, `factory_profiles/xuong_mac_dinh.json`, `module_catalog.json`.<br>• Tạo `assets/corona9_base.mat` (đấu chuẩn `Additional bump`) + 5 file `.max` phụ kiện.<br>• Dựng khung FastAPI `:8000` + Panel `PySide2` (`QThread`, 0 thư viện ngoài trong Max) + kiểm tra `System Unit`, `SystemScale` & Corona 9. | Mở 3ds Max 2023, bấm nút test trên Panel gọi sang FastAPI mượt, Max không treo UI. |
| **GĐ 1: Lõi 3ds Max + Tủ Áo MVP** | Tuần 1–2 | • Viết `core_geom.py` (`MOC_ROOT` Parent–Child + Base64 `AppData`, `Sync Drift Guard`, Pivot cánh, `Chamfer`/RoundEdges, UV cong).<br>• Viết `design_auditor.py` (cảnh báo Vàng/Đỏ + SVG tương tác) + `wardrobe.py` (ngăn kéo trong có nẹp đệm `35–50mm`, cánh kính, bo cong, LED) + Tab Preset 0-token & AI Ảnh Mẫu. | Dựng xong 1 tủ áo hoàn chỉnh chuẩn Corona 9 trong `< 2 phút`; kéo tủ đi không lệch gốc; bấm `[🔄 Sửa Tủ]` dựng đè sạch sẽ (`1-step Ctrl+Z`); mở cánh `45°` đúng bản lề. |
| **GĐ 2: Hoàn thiện DXF, SKP & BOM** | Tuần 3–4 | • Viết `dxf_exporter.py` (khớp `World (0,0)`, cung mở cánh, 4 Layer, Block điện nước kèm Text cao độ + Legend).<br>• Viết `wall_extractor.py` + `skp_exporter.py` + `skp_export_script.rb` (Ruby 1-shot ép lưu `SKP 2020`, áp dụng Ma trận Lọc Sản xuất) + `bom_estimator.py` (tách 4 nhóm giá) + xuất kèm PNG mặt đứng. | Thả `.dxf` vào CAD gốc khớp 100%; `.skp` chỉ có Tường/Cột/Dầm + Đồ gỗ + rãnh LED + khối bao thiết bị (0 decor/đèn/trần/sàn), xưởng mở đo chuẩn từng `mm`. |
| **GĐ 3: Phủ 80% Đồ Gỗ Kiếm Tiền** | Tuần 5–8 | • `vanity.py` (100% WPB, khoét chữ U xi-phông, đá `Spline + Extrude` không Z-fighting).<br>• `kitchen.py` (chữ I $\rightarrow$ chữ L/U có nẹp góc `50×50`, gộp đá `shapely`, đủ 9 Group).<br>• `tv_unit.py` (vách nan sóng, khung TV tham chiếu, LED & điện/HDMI) + đủ 15 file `.max` phụ kiện. | Áp dụng vào 5–10 công trình thật; thời gian dựng khối + ra 4 bản vẽ CAD giảm tối thiểu 50–60%. |
| **GĐ 4: Tự Học & Nối LAN Cloud** | Tháng 3–4 | • Bật Kho Mẫu Chuẩn hiển thị Thumbnail Grid trên Panel + đề xuất luật từ `edit_diffs.jsonl`.<br>• Nối webhook tóm tắt khối lượng sang LAN Telegram + đóng gói plugin `.mzp`. | Tỷ lệ phải bấm sửa lại phương án AI đề xuất giảm dưới 20–30%; cài đặt 1-click cho máy phụ. |
| **GĐ 5: Mở rộng & Chuẩn hóa Đội ngũ** | Tháng 5–12 | • Mở rộng module độc lập: Tủ giày, bàn làm việc/bàn phấn, giường/tab, tủ rượu/kệ sách.<br>• Xây bộ Preset 30–50 mẫu hiện đại & sẵn sàng tùy chọn đóng gói thương mại hóa. | Nhân sự vẽ phụ cài vào dựng đúng chuẩn kỹ thuật & thẩm mỹ của anh. |