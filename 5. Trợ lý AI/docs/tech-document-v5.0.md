# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN THỰC CHIẾN (MASTER SPECIFICATION — v5.0)

## Hệ thống MỘC 3ds Max 2023 & Corona 9 Builder (Nội thất Hiện đại & Bo cong) + LAN Cloud Tự Học

> **Phiên bản tài liệu:** `v5.0-Final` (Tối ưu 100% cho quy trình 3ds Max 2023 + Corona 9 $\rightarrow$ Xuất SKP sạch gửi Xưởng & DXF 4 bản vẽ CAD)
>
> **Ngày chốt:** 17/12/2026
>
> **Kho mã nguồn:** `E:\Antigravity\5. Trợ lý AI\` (`https://github.com/SonVu91/antigravity-project`)
>
> **Triết lý thiết kế:** **1 Nguồn Dữ liệu (JSON) — 3 Đầu ra Tự động — Tách biệt Thiết kế & Gia công.** Anh làm việc 100% trong 3ds Max 2023 (không cần học SketchUp hay bóc ABF). AI chỉ hiểu tiếng Việt, xem ảnh mẫu gợi ý ngoại thất và điền JSON; Code toán học kiểm soát 100% tiêu chuẩn nội thất hiện đại; Python (`pymxs`) dựng hình sạch chuẩn Render Corona 9, đồng thời tự động sinh file `.skp` sạch cho xưởng gỗ và file `.dxf` mặt bằng hỗ trợ 4 bản vẽ AutoCAD (Nội thất, Trần, Đèn, Điện nước).

---

## 1. KIẾN TRÚC TỔNG THỂ: TÁCH 2 MẢNH ĐỘC LẬP

| Thành phần | Mảnh 1 (Trọng tâm ~80%): **MỘC — 3ds Max 2023 Builder** | Mảnh 2 (~20%): **LAN Cloud Telegram** |
| :--- | :--- | :--- |
| **Mục tiêu** | Dựng đồ gỗ công nghiệp hiện đại (có bo cong) chuẩn Render Corona 9 $\rightarrow$ Xuất `.skp` sạch + Bảng khối lượng gửi xưởng & `.dxf` hỗ trợ 4 bản vẽ CAD | Trợ lý việc vặt 24/24: nhắc việc (`/tasks`), ghi chú (`/memory`), hỏi đáp nhanh, tóm tắt Zalo Read-Only |
| **Nơi chạy** | Trực tiếp trên PC: FastAPI `:8000` + Plugin **3ds Max 2023** (`Python 3.9` + `pymxs` + `PySide2` Dockable Panel) | Vercel Fluid Compute + Neon Postgres (giữ nguyên hạ tầng cũ) |
| **Luồng giao tiếp** | **1 chiều an toàn:** Panel `PySide2` trong 3ds Max $\rightarrow$ gọi HTTP tới FastAPI `:8000` lấy JSON/SVG $\rightarrow$ chạy trực tiếp `pymxs` dựng hình trên luồng chính 3ds Max | App Telegram + Chrome Extension / MacroDroid (Zalo) |
| **Trí thông minh phát triển** | Tự học có kiểm soát qua **Kho Mẫu Chuẩn (`approved_specs/`)** + **Sổ Luật Cá Nhân (`boss_style_rules.json`)** + mở rộng module độc lập | Tự tổng hợp **Hồ sơ sống (`living_profile`)** định kỳ hàng tuần qua QStash Cron |

---

## 2. LUỒNG LÀM VIỆC 5 BƯỚC THỰC CHIẾN HÀNG NGÀY

```text
[Bước 1: Dựng vỏ phòng trong 3ds Max 2023 từ mặt bằng CAD (System Unit = Millimeters)]
                                        │
                                        ▼
[Bước 2: Chọn khối Box định vị -> Nhập lệnh tiếng Việt + Ảnh mẫu trên Panel MỘC (PySide2)]
                                        │
                                        ▼
[Bước 3: Duyệt PHIẾU TÓM TẮT (6 mục) + Hình chiếu đứng 2D SVG -> Sửa trực tiếp nếu cần]
                                        │
                                        ▼
[Bước 4: 1-Click dựng 3D chuẩn Corona 9 (1-step Ctrl+Z) -> Decor, đèn, render chốt khách]
                                        │
                          (Khách duyệt phương án cuối cùng)
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
[Bước 5A: 1-Click Xuất SKP Sạch +           [Bước 5B: 1-Click Xuất DXF Mặt Bằng 1:1
 Bảng Khối Lượng Excel/CSV gửi Xưởng]        + Ranh Trần/Đèn + Điểm Chờ Điện Nước]
```

### Quy chuẩn Phiếu Tóm tắt Phương án (Hiển thị trước khi dựng 3D)
1. **Thông tin khóa cứng & Hướng mặt tiền:** Tên hạng mục, phủ bì `W × D × H` (`mm`) đọc từ `Box` đang chọn, nút xoay nhanh hướng mặt tiền (`0° / 90° / 180° / 270°`), tùy chọn `D` là *phủ bì gồm cánh* (mặc định) hay *sâu thùng*.
2. **Sơ đồ bố cục & Hình chiếu đứng 2D SVG (`0 token AI`):** Kích thước lọt lòng từng khoang (`mm`), cộng dồn tổng rộng/cao (`OK` hay lệch), liếc 3 giây thấy ngay tỷ lệ cánh, ngăn kéo, bo cong.
3. **Danh mục bo cong & Thiết bị:** Kiểu bo (`FILLET_2D` / `CURVED_PANEL` / `FLUTED_CURVE` / `ARCH_PANEL`), bán kính $R$ (`mm`), thiết bị đục mặt đá (chậu rửa, bếp từ, lavabo).
4. **Quy cách ván & Vật liệu Corona 9:** Ván thùng (`17.0mm` MDF / `17.5mm` Plywood / `WPB 17.0mm` khoang ướt), vật liệu cánh dưới/trên, đá bếp, kính, LED `3000K`.
5. **Cấu trúc Layer & Group sẽ tạo:** Hiển thị trước tên Layer và danh sách Group chức năng.
6. **Cảnh báo kỹ thuật:** Báo đỏ ngay nếu cánh mở $> 600\text{mm}$, sâu lọt lòng thiếu chuẩn, bán kính uốn quá nhỏ ($R < 120\text{mm}$), hoặc sai đơn vị `System Unit`.

---

## 3. QUY CHUẨN KỸ THUẬT NỘI THẤT HIỆN ĐẠI (SINGLE SOURCE OF TRUTH)

Toàn bộ thông số nằm tại `config/furniture_standards.json` và được kiểm toán cứng bởi `agents/design_auditor.py` (sai số cộng dồn bắt buộc $\le 1.0\text{mm}$):

* **Độ dày ván & Kết cấu thật:** Ván thùng `17.0mm` (MDF/Melamine) hoặc `17.5mm` (Plywood); khoang chậu rửa bếp và tủ lavabo mặc định nhựa chống ẩm **`WPB 17.0mm`**; ván cánh `17.0mm` / `18.0mm` (Acrylic–Laminate); hậu tủ `9.0mm` lùi `10.0mm`.
* **Khe hở & Tỷ lệ hiện đại:** Khe hở cánh `2.0mm` (tạo khe rãnh sắc nét khi render cận cảnh); chiều rộng cánh mở $\le 600\text{mm}$; sâu lọt lòng tủ áo $\ge 520\text{mm}$, tủ bếp $\ge 500\text{mm}$.
* **Thông số kiến trúc mặc định xưởng:**
  * Chân tủ cao **`80mm`**, lùi mặt trước **`50mm`**; phào/nẹp kịch trần **`50mm`**.
  * **Mặt đá bếp/lavabo bo kẹp `40mm`:** Tấm đá thực dày `20mm` nằm trên đỉnh thùng + dải ghép mòi mặt trước trùm xuống `20mm` lên thanh giằng trên của thùng.
* **4 kiểu bo cong hiện đại (Kiểm soát tính thi công thật):**
  1. `FILLET_2D`: Đợt, mặt bàn, mặt đá, nóc tủ bo góc 2D.
  2. `CURVED_PANEL`: Hông tủ, đầu bàn đảo bo cong (khuyến nghị $R \ge 120\text{–}150\text{mm}$ để xưởng uốn ổn định).
  3. `FLUTED_CURVE`: Vách nan sóng / lam dọc xếp bám đường cong.
  4. `ARCH_PANEL`: Hốc vòm / tấm khoét vòm hiện đại.
* **Phân ranh giới Thiết kế vs Gia công (Cố ý lược bỏ CAM):** Không đục lỗ cam chốt/bản lề, không xếp ván Nesting và không trừ chỉ dán cạnh vào kích thước 3D (để model nhẹ, đúng kích thước hoàn thiện và để kỹ thuật xưởng tự bóc ABF theo máy CNC của xưởng).

---

## 4. CHI TIẾT KỸ THUẬT 3 ĐẦU RA TỰ ĐỘNG

### 4.1. Đầu ra 1: Model 3D tối ưu cho 3ds Max 2023 + Corona 9

#### A. Hệ thống Quản lý 2 Tầng (Layer theo Món Đồ $\rightarrow$ Group theo Nhóm Thi Công)
Mỗi món đồ nằm trong **1 Layer riêng** (`MOC_<LOAI>_<STT>_<PHONG>`). Bên trong gom đúng **1 tầng Group chức năng** (không lồng nhiều cấp gây rối; các tấm ván bên trong giữ là Object độc lập, **không `Attach` dính chết** để dễ mở cánh diễn họa hoặc chỉnh sửa):

* **Hệ Tủ Bếp (`Layer: MOC_TB_01_BEP`):**
  * `TB01_DUOI_THUNG`: Thùng dưới, vách, đợt, hậu, chân `80mm` (khoang chậu gán vật liệu `WPB`).
  * `TB01_DUOI_CANH`: Cánh mở dưới, mặt ngăn kéo dưới, tấm ốp đầu hồi lộ thiên.
  * `TB01_TREN_THUNG`: Thùng trên, vách, đợt, hậu, phào kịch trần `50mm`.
  * `TB01_TREN_CANH`: Cánh trên, cánh lật, cánh kính tủ trên (khung & kính tách object).
  * `TB01_TUKHO_THUNG` & `TB01_TUKHO_CANH`: Hệ tủ đồ khô kịch trần, khung tủ lạnh, khoang lò nướng *(nếu có)*.
  * `TB01_DA_OP`: **Mặt đá bếp** (bo kẹp `40mm`, đã đục lỗ chậu/bếp) + **Đá/Kính ốp tường bếp** (tách 2 object độc lập bên trong).
  * `TB01_BO_CONG`: Đầu bàn đảo bo cong, vách nan cong *(nếu có)*.
  * `TB01_THIET_BI`: Chậu rửa, vòi, bếp từ, hút mùi, lò nướng, tay nắm.
  * `TB01_LED`: Thanh nhôm + dải đèn `CoronaLightMtl` (`3000K`) gầm tủ trên & khoang kính (gom nhanh vào **Corona LightMix**).
* **Tủ Áo (`Layer: MOC_TA_01_PNM`):** `TA01_THUNG` · `TA01_CANH_GO` · `TA01_CANH_KINH` · `TA01_NGAN_KEO_TRONG` · `TA01_BO_CONG` · `TA01_PHU_KIEN` · `TA01_LED`.
* **Tủ Lavabo (`Layer: MOC_LV_01_WC`):** `LV01_THUNG_WPB` · `LV01_CANH` · `LV01_DA_OP` *(đục sẵn lỗ chậu + lỗ vòi)* · `LV01_GUONG_LED` · `LV01_THIET_BI`.
* **Kệ TV / Vách TV (`Layer: MOC_TV_01_PK`):** `TV01_THUNG` · `TV01_CANH` · `TV01_DA_MAT` · `TV01_VACH_NAN` · `TV01_LED`.

#### B. Tiêu chuẩn Hình học & Đục Lỗ Mặt Đá Sạch (0% Boolean)
* **Vát cạnh bắt sáng:** Tự gắn modifier `Chamfer` (`0.8–1.0mm`, 1–2 đoạn) cho cánh tủ, mặt ngăn kéo, mặt đá và đợt lộ thiên.
* **Dựng bo cong & Đục lỗ mặt đá bằng `Spline + Extrude`:** Tuyệt đối **cấm dùng `Boolean/ProBoolean`**. Với mặt đá bếp/lavabo:
  1. Đọc kích thước lỗ khoét (`cutout_w × cutout_d`, `cutout_r`) và kiểu lắp (`am_ban` / `duong_ban`) từ `hardware_catalog.json`.
  2. Vẽ biên dạng mặt đá và các đường lỗ cắt chậu/bếp/vòi **lồng chung trong 1 `Editable Spline`** rồi `Extrude` dày `20mm` + dựng dải đá ghép mòi mặt trước cao `40mm`.
  3. Tại khoang chậu rửa và khoang bếp từ, tự động bỏ tấm nóc đặc và dựng **2 thanh giằng trước–sau** để không bị tấm gỗ đâm xuyên vào lòng chậu/thân bếp.
* **UVW & Vật liệu Corona 9:** Tự gắn `UVW Map` đúng hướng vân gỗ (cánh/hông vân dọc, đợt/nẹp vân ngang, mặt cong trải UV bám đường dẫn). Tự nạp vật liệu **`CoronaPhysicalMtl`** và **`CoronaLightMtl`** từ thư viện chuẩn của anh (`assets/corona9_base.mat`).
* **Thư viện phụ kiện `.max`:** `Merge` & `Instance` từ `assets/max_hardware/` (tay nắm, chậu vòi, bếp, hút mùi, suốt treo, thanh nan cong) để cảnh luôn nhẹ.
* **An toàn dữ liệu trong 3ds Max:** Khóa kiểm tra `System Unit == Millimeters` khi mở plugin; mọi lệnh dựng bọc trong `with pymxs.undo(True, "MOC Build"):`; lưu ngầm JSON thiết kế vào `User Defined Properties` của tủ để chọn lại là sửa được ngay.

#### C. Thanh Công cụ Quản lý Nhanh trên Panel `PySide2`
* `[👁️ Ẩn/Hiện Cánh]` · `[👁️ Ẩn/Hiện Đá & Ốp]` · `[🎨 Chọn nhanh theo Nhóm]` (`DUOI_CANH`, `TREN_CANH`, `DA_OP`, `LED`) · `[🔄 Sửa Tủ Đang Chọn]`.

---

### 4.2. Đầu ra 2: File SketchUp (`.skp`) Sạch & Bảng Khối Lượng gửi Xưởng Gỗ
* **Sinh thẳng từ JSON (Không export lưới tam giác từ 3ds Max):** Khi anh bấm `[📦 Xuất SKP gửi Xưởng]`, Backend chạy kịch bản Ruby tự động dựng lại toàn bộ các hệ tủ trong phòng bằng khối hộp/khối cong phẳng sạch hoàn toàn (**bỏ `Chamfer`**, đục lỗ mặt đá bằng `Push/Pull` phẳng, giữ nguyên cấu trúc Group chức năng y hệt 3ds Max), lưu ra `<TenCongTrinh>_GO_CONG_NGHIEP.skp`. Thợ xưởng mở ra đo thước (`Tape Measure`) bắt điểm chuẩn từng `mm` để bóc khối lượng và dựng lại file sản xuất CNC.
* **Bảng Khối Lượng Sơ Bộ (`.xlsx` / `.csv`):** Xuất kèm tự động tổng hợp diện tích mặt đứng ($m^2$) từng hệ tủ, mét dài tủ bếp trên/dưới, mét dài mặt đá & kính ốp, số lượng ngăn kéo, cánh kính, mét dài LED thanh nhôm để anh lập dự toán và đối chiếu báo giá xưởng.

---

### 4.3. Đầu ra 3: File AutoCAD (`.dxf`) Hỗ trợ 4 Bản vẽ Cốt lõi
Quét tọa độ `(X, Y)` và góc xoay thực tế của toàn bộ đồ gỗ trong phòng 3ds Max để xuất `<TenCongTrinh>_HO_TRO_CAD.dxf` tỷ lệ `1:1` (dùng thư viện `ezdxf`), chia sẵn 4 Layer chuẩn:

| Layer trong `.DXF` | Nội dung MỘC tự vẽ sẵn | Hỗ trợ trực tiếp bản vẽ nào |
| :--- | :--- | :--- |
| `01_MOC_MB_NOI_THAT` | Đường bao mặt bằng toàn bộ tủ gỗ + mã tên tủ + kích thước phủ bì `W×D×H` | **Mặt bằng bố trí nội thất** |
| `02_MOC_RANH_TRAN` | Đường nét đứt đánh dấu mép tủ kịch trần & phào trần `50mm` | **Bản vẽ trần & bố trí đèn** (tránh đặt đèn cấn nóc tủ) |
| `03_MOC_DIEN` | Ký hiệu điểm chờ nguồn LED (`+2200`/`+1400`), bếp từ, hút mùi, lò nướng, máy rửa bát, ổ cắm kệ TV/tab | **Bản vẽ điện** (khớp 100% tâm khoang tủ 3D) |
| `04_MOC_NUOC` | Ký hiệu tâm cấp/thoát nước tại đúng khoang chậu rửa bếp & tủ lavabo | **Bản vẽ nước** (tránh lệch ống vào vách thùng WPB) |

---

## 5. CƠ CHẾ TỰ HỌC CÓ KIỂM SOÁT (4 TẦNG — CHI PHÍ ~0 ĐỒNG)

1. **Tách vai trò Vision & Catalog:** Ảnh mẫu khách gửi chỉ dùng để AI học **Ngoại thất** (kiểu cánh, tay nắm, nan cong, phối màu); **Công năng bên trong** lấy từ `module_catalog.json` + yêu cầu chữ của anh.
2. **Tầng 1 — Kho Mẫu Chuẩn Chọn Lọc (`memory/approved_specs/`):** Không tự lưu bừa mọi tủ. Chỉ lưu khi anh chủ động bấm nút **`[⭐ Lưu làm Mẫu Chuẩn]`** sau khi chốt phương án đẹp. Mỗi mẫu gắn thẻ cứng: `loai_do`, `phong_cach`, `dai_kich_thuoc`, `he_van` + ảnh thumbnail SVG. Khi có yêu cầu mới, code lọc đúng thẻ và nhặt 2–3 mẫu gần nhất làm ví dụ tham chiếu.
3. **Tầng 2 — Học Thói Quen Sửa Bài (`boss_style_rules.json`):** Ghi log chênh lệch (`memory/edit_diffs.jsonl`) mỗi khi anh bấm `[✏️ Sửa phương án]`. Khi 1 kiểu sửa lặp lại $\ge 3$ lần trong cùng 1 loại đồ, hệ thống đề xuất lưu thành luật cứng có gắn phạm vi áp dụng (`scope`, ví dụ chỉ áp dụng cho `wardrobe` hoặc `kitchen`) — chỉ lưu khi anh bấm đồng ý.
4. **Tầng 3 — Rào Chắn Toán Học (`design_auditor.py`):** Mọi kinh nghiệm thi công thực tế được nâng cấp thành thông số trong `furniture_standards.json` để MỘC nhớ vĩnh viễn 100%.
5. **Tầng 4 — Mở rộng Module Độc Lập:** Mỗi loại đồ mới được viết thành 1 file Python nhỏ độc lập trong `max_builders/` mà không sửa vào lõi các món đồ cũ.
6. **LAN Cloud (`living_profile`):** Chạy QStash Cron cuối tuần trên Vercel tự tổng hợp `/tasks`, `/memory`, Zalo thành hồ sơ công trình & nhà cung cấp trên Neon Postgres.

---

## 6. CẤU TRÚC THƯ MỤC & BIẾN MÔI TRƯỜNG (ENV CONTRACT)

* **PC Local (`.env`):** Giữ nguyên bộ key cũ (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `APP_API_TOKEN`, `MEMORY_DIR`, `PORTFOLIO_IMAGES_DIR`, `EXPORT_HANDOFF_DIR`), bổ sung `GEMINI_VISION_MODEL=gemini-3-flash-preview` và `SKETCHUP_EXE_PATH` (dùng cho bước xuất `.skp` tự động gửi xưởng).
* **LAN Cloud (`cloud/.env.local` & Vercel):** Giữ nguyên 100% biến môi trường cũ.

```text
E:\Antigravity\5. Trợ lý AI\
├── main.py                        # FastAPI local (:8000) phục vụ Panel PySide2 của 3ds Max 2023
├── .env.example                   # ENV Contract
├── start_builder.bat              # 1-click khởi động Backend MỘC
├── agents/
│   ├── llm_router.py              # Free Pool (Gemini Vision / Groq / OpenRouter) + sẵn nhánh Local 16GB VRAM
│   ├── cabinet_planner.py         # AI đọc lệnh + ảnh mẫu (ngoại thất) + lọc approved_specs -> JSON CabinetSpec
│   ├── design_auditor.py          # Kiểm toán tiêu chuẩn nội thất hiện đại (sai số <= 1mm) + xuất SVG
│   ├── dxf_exporter.py            # [ezdxf] Xuất file .DXF 4 Layer (Nội thất, Ranh trần, Điện, Nước)
│   ├── skp_exporter.py            # Gọi kịch bản Ruby tự động xuất .SKP sạch không lưới tam giác gửi xưởng
│   └── bom_estimator.py           # Xuất Bảng Khối Lượng sơ bộ (.xlsx / .csv) đối chiếu báo giá xưởng
├── max_plugin/                    # Cài vào 3ds Max 2023 (Python 3.9 + pymxs + PySide2)
│   ├── moc_panel.py               # Dockable Panel (qtmax) + Phiếu 6 mục SVG + Thanh quản lý nhanh 4 nút
│   ├── max_builders/
│   │   ├── core_geom.py           # Lõi dựng tấm ván, Chamfer, UVW, Spline+Extrude bo cong & đục lỗ đá, Corona 9 Mat
│   │   ├── wardrobe.py            # Module Tủ áo
│   │   ├── kitchen.py             # Module Tủ bếp (dưới, trên, tủ kho, đá/ốp, thiết bị)
│   │   ├── vanity.py              # Module Tủ lavabo (WPB + đá đục lỗ)
│   │   └── tv_unit.py             # Module Kệ TV / Vách nan / Hốc vòm
├── bridges/skp_export_script.rb   # Kịch bản Ruby gọn nhẹ chỉ dùng để dựng lại .SKP phẳng sạch từ JSON
├── assets/
│   ├── corona9_base.mat           # Thư viện vật liệu Corona 9 chuẩn của anh
│   └── max_hardware/              # Thư viện 10–15 file .max tĩnh chuẩn Pivot (tay nắm, chậu, vòi, bếp, hút mùi...)
├── memory/
│   ├── approved_specs/            # Kho Mẫu Chuẩn (gắn thẻ lọc)
│   └── edit_diffs.jsonl           # Nhật ký sửa bài phục vụ học thói quen
├── config/
│   ├── furniture_standards.json   # [SSOT] Quy chuẩn nội thất hiện đại
│   ├── module_catalog.json        # Menu khoang & 4 kiểu bo cong
│   ├── hardware_catalog.json      # Danh mục thiết bị + thông số kích thước lỗ khoét mặt đá (cutout)
│   ├── boss_style_rules.json      # Sổ luật cá nhân hóa (có gắn scope)
│   └── schemas.py                 # Pydantic v2 schemas (mm) cho CabinetSpec
├── cloud/                         # [ĐỘC LẬP] LAN Cloud Telegram 24/24 (+ QStash cron living_profile)
├── zalo_extension/                # [ĐỘC LẬP] Chrome/Edge Extension Zalo Read-Only
└── tests/                         # Pytest kiểm tra toán học kích thước, lỗ khoét đá, DXF & BOM
```

---

## 7. LỘ TRÌNH TRIỂN KHAI THỰC TẾ (4 GIAI ĐOẠN)

| Giai đoạn | Thời gian dự kiến | Phạm vi xây dựng kỹ thuật | Tiêu chí nghiệm thu thực tế |
| :---: | :---: | :--- | :--- |
| **GĐ 1: Pilot 1 Tủ Khép kín** | Tuần 1–2 | FastAPI `:8000` + Panel `PySide2` trong **3ds Max 2023** + `core_geom.py` + `wardrobe.py` (Tủ áo phẳng có ngăn kéo & 1 đầu bo cong) + Corona 9 Mat + Xuất thử `.skp` sạch & `.dxf` 4 Layer. | Dựng xong 1 tủ áo trong 3ds Max 2023, render Corona 9 đẹp (cạnh Chamfer mượt, đúng vân gỗ); mở `.skp` đo chuẩn từng `mm` không lỗi lưới; mở `.dxf` trên AutoCAD đúng tỷ lệ `1:1` & đủ 4 Layer. |
| **GĐ 2: Phủ 80% Đồ Gỗ Kiếm Tiền** | Tuần 3–6 | Hoàn thiện `kitchen.py` (Tủ bếp chữ I/L + Bàn đảo + Đục lỗ mặt đá Spline sạch + Đủ 9 Group), `vanity.py` (WPB), `tv_unit.py`, đủ 4 kiểu bo cong + Bảng khối lượng Excel + Kho 15 file `.max` phụ kiện. | Áp dụng vào **5–10 công trình thật**; thời gian dựng khối 3ds Max + vẽ 4 mặt bằng CAD giảm tối thiểu **50–60%**; xưởng nhận file `.skp` báo giá & làm sản xuất trơn tru. |
| **GĐ 3: Kích Hoạt Trí Thông Minh** | Tháng 2–4 | Bật nút `[⭐ Lưu Mẫu Chuẩn]` lọc theo thẻ, tự đề xuất luật từ `edit_diffs.jsonl` có `scope`, tách Vision (ngoại thất) & Catalog (nội thất), đồng bộ tóm tắt khối lượng sang LAN Telegram. | Tỷ lệ phải bấm `[✏️ Sửa phương án]` giảm xuống dưới **20–30%** cho các hệ tủ phổ thông. |
| **GĐ 4: Phủ Kín & Tự Chủ Local** | Tháng 5–12 | Mở rộng giường ngủ, tab, kệ sách, vách vòm giật cấp; tối ưu nhánh chạy Model cục bộ (Local 16GB VRAM) từ kho `approved_specs/` sạch. | Hệ thống vận hành độc lập, ổn định; bất kỳ nhân sự vẽ phụ nào cũng dựng được đúng chuẩn kỹ thuật & thẩm mỹ của anh. |