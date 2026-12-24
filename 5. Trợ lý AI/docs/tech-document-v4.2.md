# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN THỰC CHIẾN (MASTER SPECIFICATION — v4.2)

## Hệ thống MỘC SketchUp CNC Builder (Nội thất Hiện đại & Bo cong) + LAN Cloud Gọn Nhẹ

> **Phiên bản tài liệu:** `v4.2-Final` (Bản chốt thực chiến — Khả thi 100%, chuẩn ABF & 3ds Max)  
> **Ngày chốt:** 17/12/2026  
> **Kho mã nguồn:** `E:\Antigravity\5. Trợ lý AI\` (`https://github.com/SonVu91/antigravity-project`)  
> **Triết lý thiết kế:** **Tách 2 công cụ độc lập — Giao việc đúng sở trường.** AI chỉ làm việc hiểu tiếng Việt, xem ảnh mẫu gợi ý bố cục và điền JSON; Code toán học xử lý 100% thông số CNC; Ruby dựng hình tất định từ thư viện chuẩn. Cắt bỏ hoàn toàn đọc CAD/3ds Max tự động, đa bot tranh luận 100/100, AI tự viết plugin nóng và Vision QA 5 vòng.

---

## 1. KIẾN TRÚC TỔNG THỂ: TÁCH 2 MẢNH ĐỘC LẬP

| Thành phần | Mảnh 1 (Trọng tâm ~80%): **MỘC — SketchUp CNC Builder** | Mảnh 2 (~20%): **LAN Cloud Telegram** |
| :--- | :--- | :--- |
| **Mục tiêu** | Dựng đồ nội thất hiện đại (có bo cong) chuẩn sản xuất CNC (ABF) và xuất file sạch sang 3ds Max | Trợ lý việc vặt 24/24: nhắc việc (`/tasks`), ghi chú (`/memory`), hỏi đáp nhanh, tóm tắt Zalo Read-Only |
| **Nơi chạy** | Trực tiếp trên PC (FastAPI `:8000` + SketchUp Plugin `:8081`) | Vercel Fluid Compute + Neon Postgres (giữ nguyên hạ tầng cũ) |
| **Giao diện giao tiếp** | Bảng **`HtmlDialog` mở ngay bên trong SketchUp** | App Telegram + Chrome Extension / MacroDroid (Zalo) |
| **Kết nối giữa 2 mảnh** | **Độc lập hoàn toàn** (bỏ poll 6 giây, bỏ khóa lease, bỏ đẩy lệnh 3D qua Telegram). Dùng chung bộ API Key miễn phí đã có. |

---

## 2. KIẾN TRÚC "KHO LEGO" 3 TẦNG (THAY THẾ DYNAMIC COMPONENT & PROMPT DÀI)

Thay vì nhồi hàng trăm dòng tiêu chuẩn vào prompt AI hoặc dùng Dynamic Component `.skp` (dễ vỡ công thức khi co giãn bo cong và hay xung đột với ABF), hệ thống dùng **Kiến trúc Kho Lego 3 tầng**:

1. **Tầng 1 — Sổ Tiêu chuẩn & Menu Module (JSON, `0 token` AI):**
   - `config/furniture_standards.json`: Chứa toàn bộ quy chuẩn xưởng (độ dày ván `17mm` / `17.5mm` / `18mm`, WPB, hậu `9mm`, khe `2mm`, chân `80mm`, phào `50mm`, đá `40mm`, dung sai `≤ 1.0mm`). Sửa 1 chỗ, toàn bộ module tự cập nhật.
   - `config/module_catalog.json`: Menu các khoang chuẩn để MỘC chọn (khoang chậu rửa, khoang xoong nồi, khoang hút mùi, khoang treo dài/ngắn, hộc ngăn kéo, đầu bo cong `R150–R350`, vách nan cong, hốc vòm...).
   - `config/hardware_catalog.json`: Danh mục bản lề (thẳng / cong vừa / lọt lòng; Hafele, Blum, Eurogold), ray trượt, thiết bị bếp & đường dẫn file `.skp` tĩnh tương ứng.
2. **Tầng 2 — Thư viện Dựng sẵn (Tách 2 loại rõ ràng):**
   - **Thư viện Module Ván & Bo cong tham số (`bridges/sketchup_plugin/parametric_lib.rb`):** Sinh mới hoàn toàn từng tấm **`Solid Group`** đúng độ dày và trục vân gỗ (tuyệt đối không `Scale` tấm cũ).
   - **Thư viện Component `.skp` tĩnh (`assets/skp_components/`):** Chứa thiết bị & phụ kiện ít co giãn (chậu rửa, vòi, bếp từ, hút mùi, giá bát, suốt treo, tay nắm, bản lề mẫu...). Gom dần 10–15 món thiết yếu cho Đợt 1, chuẩn hóa đơn vị `mm`, gốc trục `Axis` ở góc sau–trái–dưới (chậu/bếp đặt tâm mặt trên), đã `Purge Unused`.
3. **Tầng 3 — Vai trò siêu nhẹ của MỘC (AI Điều phối):**
   - Nhận kích thước phủ bì `W × D × H` từ `Selection` khối hộp thô (`Massing Block`) + yêu cầu tiếng Việt + 1–2 ảnh mẫu tham khảo (nén cạnh dài `≤ 1024px`, gửi qua model Vision `gemini-3-flash-preview`).
   - Chỉ chọn mã module từ `module_catalog.json` và điền thông số ra JSON `CabinetSpec` (số khoang, kiểu cánh, bán kính `R`, loại bản lề, mã vật liệu).

---

## 3. LUỒNG LÀM VIỆC 4 BƯỚC & PHIẾU TÓM TẮT PHƯƠNG ÁN (BẮT BUỘC)

```text
[1. Chọn Massing Block + Nhập lệnh / Ảnh mẫu trong HtmlDialog]
                          │
                          ▼
[2. MỘC sinh JSON CabinetSpec -> cnc_auditor.py kiểm toán toán học]
                          │
                          ▼
[3. Hiện PHIẾU TÓM TẮT PHƯƠNG ÁN (CHƯA dựng 3D) + Hình chiếu đứng SVG]
        ├── Anh thấy lệch -> Bấm [✏️ Sửa phương án] (gõ câu ngắn) -> Cập nhật phiếu
        └── Anh duyệt     -> Bấm [✅ Dựng 3D SketchUp] (1-step Ctrl+Z)
                          │
                          ▼
[4. Xuất Cutlist CSV + Lưu bản ABF (*_CNC.skp) & bản 3ds Max (*_EXPORT_MAX.skp)]
```

### Quy chuẩn Phiếu Tóm tắt Phương án (6 mục + 3 nút)
Trước khi tạo bất kỳ tấm ván nào trong SketchUp, `HtmlDialog` bắt buộc hiển thị gọn 6 mục:
1. **Thông tin khóa cứng:** Tên hạng mục, phủ bì `W × D × H` (`mm`) đọc từ `Selection`, hướng mặt tiền đang nhận diện.
2. **Sơ đồ bố cục & kiểm toán chia khoang:** Kích thước lọt lòng từng khoang (`mm`), cộng dồn tổng rộng/cao (`OK` hay lệch), kèm **hình chiếu đứng 2D SVG đơn giản (`0 token AI`)** để anh liếc 3 giây thấy ngay tỷ lệ.
3. **Danh mục bo cong:** Vị trí bo, kiểu bo (`FILLET_2D` / `CURVED_PANEL` / `FLUTED_CURVE` / `ARCH_PANEL`), bán kính `R` (`mm`), hướng gia công (cắt CNC phẳng hay xẻ rãnh + xương).
4. **Quy cách ván & phụ kiện:** Loại ván thùng (`17mm` hoặc `Plywood 17.5mm`), khoang ướt (`WPB`), loại cánh, loại bản lề đang chọn, tay nắm/rãnh âm.
5. **Cấu trúc Group & Material ID sang 3ds Max:** Tên Group cấp 1 và danh sách mã `MAT_*` sẽ gán.
6. **Cảnh báo & Mục mở:** Báo ngay nếu cánh mở `> 600mm`, sâu lọt lòng thiếu chuẩn, hoặc còn thông số chưa chốt.

**3 nút điều khiển:**
- `[✅ Dựng 3D SketchUp]` *(tự khóa mờ nếu hàm toán học báo sai số cộng dồn `> 1.0mm` hoặc thiếu mục bắt buộc)*.
- `[✏️ Sửa phương án]` *(nhận sửa trực tiếp bằng tiếng Việt rồi xuất lại phiếu)*.
- `[❌ Hủy]`.

---

## 4. QUY CHUẨN KỸ THUẬT XƯỞNG & CHI TIẾT BO CONG

### 4.1. Thông số Cấu tạo Xưởng (Single Source of Truth — `furniture_standards.json`)
- **Ván thùng (`carcass_thickness`):** Hỗ trợ biến động **`17.0mm` (MDF/Melamine)** và **`17.5mm` (Plywood)** *(lưu ý: thuật toán cộng dồn tự tính theo biến thực tế, không hardcode `17mm`)*.
- **Khoang ướt (Chậu rửa bếp, Tủ lavabo):** Mặc định **nhựa WPB `17.0mm`**.
- **Ván cánh:** Melamine `17.0mm` / Acrylic–Laminate `18.0mm`; cánh mở rộng tối đa **`≤ 600mm`**.
- **Hậu tủ:** `9.0mm` lồng rãnh lùi `10.0mm`.
- **Khe hở & Chỉ dán cạnh:** Khe hở cánh `2.0mm` (trừ khỏi phủ bì); chỉ dán cạnh `1.0mm` (trừ `2.0mm`/chiều) và `2.0mm` (trừ `4.0mm`/chiều).
- **Thông số mặc định xưởng:** Chân tủ cao **`80mm`**, lùi mặt trước **`50mm`**; phào/nẹp trần **`50mm`**; mặt đá bếp/lavabo bo kẹp **`40mm`**; **bản lề cho phép chọn đổi loại** (thẳng / cong vừa / lọt lòng theo từng khoang).
- **Kiểm toán & Nesting:** Khoảng cách chi tiết Nesting `≥ 10mm` (dao `6–8mm`); sai số cộng dồn kích thước bắt buộc **`≤ 1.0mm`**; sâu lọt lòng tủ áo `≥ 520mm`, tủ bếp `≥ 500mm`.

### 4.2. Quy chuẩn Kỹ thuật Bo Cong (Thi công Ván xẻ rãnh + Xương CNC)
- **4 kiểu bo cong hỗ trợ trong Đợt 1:**
  1. `FILLET_2D`: Đợt, mặt bàn, nóc tủ bo góc 2D cắt CNC thẳng từ ván phẳng.
  2. `CURVED_PANEL`: Hông tủ, đầu đảo bếp, tab bo cong gồm **vỏ ván xẻ rãnh** + **hệ xương ngang CNC (`XUONG_CONG`)** đặt đều mỗi `300–450mm` (luôn có xương đỉnh, đáy, giữa). Khuyến nghị `R ≥ 120–150mm` để uốn ổn định.
  3. `FLUTED_CURVE`: Vách nan sóng / lam dọc xếp bám đường cong + khung xương cong đỡ sau.
  4. `ARCH_PANEL`: Hốc vòm / tấm khoét vòm CNC xếp lớp + dải uốn lòng vòm.
  *(Tạm khóa **cánh tủ mở bo cong** ngoài phạm vi tự động Đợt 1.)*
- **Quy tắc số đoạn cung (`Segments`) để nhẹ file & render Corona mượt:**
  - `R ≤ 50mm`: `8–12` đoạn · `50mm < R ≤ 150mm`: `16–24` đoạn · `R > 150mm` hoặc vòm lớn: `24–36` đoạn (hoặc `12–16` đoạn mỗi cung $90^\circ$).
  - Tự động bật `Soft/Smooth` cho cạnh nội bộ trên mặt cong, giữ sắc cạnh tại điểm giao mặt phẳng.
- **Tách dữ liệu Cutlist CSV:**
  - Tấm phẳng & xương cong CNC: Xuất bảng cắt ván phẳng chuẩn (đã trừ chỉ dán cạnh).
  - Tấm vỏ uốn xẻ rãnh: Tách mục riêng trong CSV, tự tính chiều dài trải phẳng $L = \frac{\pi \cdot R \cdot \theta}{180}$, chiều cao $H$, bán kính $R$, ghi chú *xẻ rãnh*.

---

## 5. QUY CHUẨN FILE SKETCHUP: TƯƠNG THÍCH ABF & KHOA HỌC KHI SANG 3DS MAX

> **Lưu ý kỹ thuật ABF:** Plugin ABF yêu cầu mỗi tấm ván cắt CNC là **`Solid Group`** (không dùng Component vì ABF sẽ explode). Do đó, Cấp 3 bắt buộc dựng bằng **`Solid Group`** ngay từ đầu và luôn tách riêng 2 file khi xuất bàn giao.

### 5.1. Cấu trúc Cây Group 3 Cấp (Không dấu, không khoảng trắng)
```text
📦 [Cấp 1: Group Món Đồ]          --> <LOAI>_<STT>_<PHONG>   (VD: TA_01_PNM, TB_D_01_BEP, BD_01_BEP)
 ├── 📁 [Cấp 2: Group Bộ Phận]    --> G1_THUNG
 │    ├── 🧱 [Cấp 3: Solid Group] --> TA01_HONG_T_01         (manifold? == true, Trục đỏ X = vân gỗ, Z = độ dày)
 │    ├── 🧱 [Cấp 3: Solid Group] --> TA01_HONG_P_02
 │    ├── 🧱 [Cấp 3: Solid Group] --> TA01_DAY_01 / TA01_NOC_01 / TA01_VACH_01 / TA01_DOT_01
 ├── 📁 [Cấp 2: Group Bộ Phận]    --> G2_HAU
 │    └── 🧱 [Cấp 3: Solid Group] --> TA01_HAU_01            (tự thụt 10mm tạo rãnh hậu)
 ├── 📁 [Cấp 2: Group Bộ Phận]    --> G3_CANH
 │    ├── 🧱 [Cấp 3: Solid Group] --> TA01_CANH_01           (tự trừ khe hở 2mm)
 │    └── 📦 [Sub-Group]          --> TA01_NK_01             (gồm các Solid Group mặt, hông, đáy, hậu ngăn kéo)
 ├── 📁 [Cấp 2: Group Bộ Phận]    --> G4_XUONG_CONG          (xương cong & vòm phẳng cắt CNC được)
 │    └── 🧱 [Cấp 3: Solid Group] --> TA01_XC_01
 ├── 📁 [Cấp 2: Group Bộ Phận]    --> G5_VO_UON              (tấm xẻ rãnh uốn cong — tách khỏi nesting phẳng)
 │    └── 🧱 [Cấp 3: Solid Group] --> TA01_VU_01
 └── 📁 [Cấp 2: Group Bộ Phận]    --> G6_PHU_KIEN            (Component .skp tĩnh: tay nắm, suốt treo, bản lề, LED)
```

### 5.2. Hệ thống Tag (Layer) & Material ID (Cho cả ABF và 3ds Max)
- **Tag / Layer chuẩn:**
  - *Nhóm đưa vào ABF Nesting:* `01_THUNG`, `02_HAU`, `03_CANH`, `04_NGAN_KEO`, `05_BO_CONG_XUONG`.
  - *Nhóm tắt đi khi chạy ABF:* `06_VO_UON`, `07_PHU_KIEN`, `08_LED`, `09_PROXY_MAX`, `99_MASSING_REF`.
- **Tên Material chuẩn (`MAT_<BO_PHAN>_<VAT_LIEU>_<DO_DAY>` — dùng `175` cho `17.5mm`):**
  - `MAT_THUNG_PLY_175`, `MAT_THUNG_MEL_170`, `MAT_THUNG_WPB_170`, `MAT_HAU_MDF_090`
  - `MAT_CANH_MEL_170`, `MAT_CANH_ACR_180`, `MAT_CONG_XR_175`, `MAT_CONG_XR_170`, `MAT_NAN_GO`
  - `MAT_DA_BEP_40`, `MAT_KINH_XAM`, `MAT_KIM_LOAI_DEN`, `MAT_LED_3000K`
  - *Lợi ích:* Trên ABF không bị xếp nhầm phôi khác độ dày; trên 3ds Max anh chỉ cần **Select by Material** để đổ Corona Material hàng loạt.
- **Quy trình Xuất Bàn Giao (1 Click trong `HtmlDialog`):**
  - Tự động `Purge Unused` + `Orient Faces` (mặt phải quay ra ngoài) + giữ đơn vị `mm`.
  - Lưu 2 bản riêng vào `EXPORT_HANDOFF_DIR`:
    1. `<TenDo>_CNC.skp` (dùng chạy nhãn & Nesting ABF).
    2. `<TenDo>_EXPORT_MAX.skp` (bản sạch nguyên Group 3 cấp, import thẳng vào 3ds Max làm vật liệu & ánh sáng).

---

## 6. DANH MỤC TÀI KHOẢN & BIẾN MÔI TRƯỜNG GIỮ NGUYÊN (ENV CONTRACT)

Giữ nguyên 100% tên biến cũ để tái sử dụng toàn bộ `.env`, Vercel, Neon Postgres và `.private_worker_handoff.enc` mà **không cần nhập lại bất kỳ key nào**:

- **PC Local (`.env`):** `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_MODEL_SMART`, `GROQ_MODEL_FAST`, `APP_API_TOKEN`, `BRIDGE_AUTH_TOKEN`, `BRIDGE_ALLOW_RAW_EXEC=false`, `MEMORY_DIR`, `PORTFOLIO_IMAGES_DIR`, `SKETCHUP_EXE_PATH`, `EXPORT_HANDOFF_DIR`.
- **LAN Cloud Telegram (`cloud/.env.local` & Vercel):** `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_IDS`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_GROUP_CHAT_ID`, `DASHBOARD_PASSWORD`, `DASHBOARD_SESSION_SECRET`, `ZALO_INGEST_TOKEN`, `ZALO_BOSS_ALIASES`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `QSTASH_TOKEN`, `CRON_SECRET`.

---

## 7. CẤU TRÚC THƯ MỤC TINH GỌN (~13 FILE LÕI PC)

```text
E:\Antigravity\5. Trợ lý AI\
├── main.py                      # FastAPI local (:8000) phục vụ HtmlDialog của SketchUp
├── .env.example                 # Giữ nguyên ENV Contract
├── start_builder.bat            # 1-click chạy backend MỘC cục bộ
├── agents/
│   ├── llm_router.py            # Free Pool (Gemini Vision / Groq / OpenRouter) + sẵn nhánh Local 16GB VRAM
│   ├── cabinet_planner.py       # AI đọc lệnh + ảnh mẫu -> chọn module từ catalog -> JSON CabinetSpec
│   ├── cnc_auditor.py           # Kiểm toán toán học cứng (17/17.5/18mm, WPB, khe 2mm, sai số <= 1mm) + xuất SVG
│   ├── bom_cutlist.py           # Xuất Cutlist CSV (tách riêng tấm phẳng & vỏ uốn trải phẳng L)
│   └── bridge_client.py         # Giao tiếp SketchUp (:8081) qua X-Bridge-Token
├── bridges/sketchup_plugin/
│   ├── ai_bridge.rb             # HTTP Server :8081 + mở HtmlDialog ngay trong SketchUp + Export *_EXPORT_MAX.skp
│   ├── dialog.html              # Giao diện MỘC trong SketchUp (Nhập lệnh, kéo thả ảnh mẫu, Phiếu Tóm tắt 6 mục)
│   └── parametric_lib.rb        # Thư viện dựng Group 3 cấp, Solid Group chuẩn ABF, 4 kiểu bo cong
├── assets/skp_components/       # Thư viện .skp tĩnh (chậu, vòi, bếp, hút mùi, tay nắm, bản lề, suốt treo...)
├── config/
│   ├── furniture_standards.json # [SSOT] Quy chuẩn xưởng (17/17.5mm, WPB, chân 80/50, phào 50, đá 40)
│   ├── module_catalog.json      # Menu các khoang & kiểu bo cong cho MỘC chọn
│   ├── hardware_catalog.json    # Danh mục bản lề, ray, phụ kiện & đường dẫn file .skp tĩnh
│   └── schemas.py               # Pydantic v2 schemas (mm) cho CabinetSpec
├── cloud/                       # [ĐỘC LẬP] LAN Cloud Telegram 24/24
├── zalo_extension/              # [ĐỘC LẬP] Chrome/Edge Extension Zalo Read-Only
└── tests/                       # Pytest kiểm tra toán học CNC, công thức bo cong & Cutlist
```

---

## 8. LỘ TRÌNH TRIỂN KHAI THEO ĐỢT (LÀM DỨT ĐIỂM TỪNG PHẦN)

| Đợt | Phạm vi hạng mục | Tiêu chí nghiệm thu thực tế |
| :---: | :--- | :--- |
| **Đợt 1 (MVP Chính)** | **Tủ áo phẳng/bo đầu** + **Tủ bếp chữ I / Bàn đảo** + **4 kiểu bo cong** (đợt, hông xẻ rãnh + xương, nan cong, vòm) + **Phiếu Tóm tắt 6 mục (SVG)** + **`HtmlDialog` trong SketchUp** | Chọn Massing Block → xem Phiếu Tóm tắt → 1 click dựng ra Group 3 cấp `Solid Group` → chạy thử ABF nhận đủ tấm & vân gỗ, mở `*_EXPORT_MAX.skp` trên 3ds Max chọn vật liệu `MAT_*` một phát ăn ngay. |
| **Đợt 2** | Tủ bếp chữ `L`/`U`, Tủ giày, Tủ lavabo (WPB), Tủ rượu cánh kính, Kệ TV bo góc, Bàn làm việc / Bàn trang điểm | Mở rộng thêm hàm trong `parametric_lib.rb` và khai báo thêm vào `module_catalog.json` (không sửa kiến trúc lõi). |
| **Đợt 3** | Giường ngủ hiện đại, Tab đầu giường, Kệ sách, Vách TV phức hợp & Hốc vòm giật cấp | Phủ kín toàn bộ danh mục nội thất hiện đại; đồ rời phức tạp đặt khối `PROXY__` thay trong 3ds Max. |