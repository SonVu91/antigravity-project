# TÀI LIỆU ĐẶC TẢ KỸ THUẬT CHUẨN — DỰ ÁN `9. Auto_CAD_FnB_Designer` (v1.1)

> **Ngày lập:** 31/12/2026 (Cập nhật chốt kiến trúc v1.1)  
> **Vị trí dự kiến trong Monorepo:** `E:\Antigravity\9. Auto_CAD_FnB_Designer`  
> **Thương hiệu khởi điểm & Kế thừa:** Bộ quy chuẩn gốc học từ kho công trình **Phở Lý Quốc Sư** (`thu vien cad/LQS.dwg`), hỗ trợ **đổi tên thương hiệu / kế thừa nhanh** (VD: *Phở Bát Đàn*, *Phở Thìn*...) và mở rộng đa chuỗi F&B.  
> **Triết lý cốt lõi:** **Hybrid (Python DXF-First Core + AutoCAD COM/MCP Bridge) · Brand-Driven · Human-in-the-Loop** — Tự động bóc tách tri thức từ kho bản vẽ CAD cũ thành bộ quy chuẩn dữ liệu số → Tự sinh phương án mặt bằng công năng `.dxf` (hỗ trợ cả mô hình **Bếp–Quầy tách 2 khu** và **Bếp–Quầy gộp 1 khu chung**, cả tầng trệt lẫn tầng bổ sung) → Đọc lại mặt bằng đã chốt để tự động triển khai 70–85% bộ bản vẽ kỹ thuật 2D (`MB-01`..`MB-04` dàn ngang Model Space + `BOQ`).

---

## 1. Bối Cảnh, Mục Tiêu & Phạm Vi

### 1.1. Bài toán thực tế
Với các chuỗi F&B nhượng quyền hoặc phát triển nhiều điểm bán như **Phở Lý Quốc Sư**, 15–20 công trình đã thi công chứa gần như toàn bộ "DNA thiết kế" của chuỗi:
- Thư viện Block nội thất, thiết bị bếp phở, bàn ghế 2/4/6 chỗ, quầy thu ngân, tủ mát, WC.
- Quy luật phân khu công năng theo hình dạng mặt bằng (nhà ống hẹp, nhà rộng, căn góc 2 mặt tiền).
- Hệ thống Layer, Text style, Dim style, ký hiệu kỹ thuật và ghi chú thi công chuẩn của văn phòng/xưởng.
- Tiêu chuẩn điện nước công nghiệp (điện 3 pha cho nồi phở điện, ổ cắm thiết bị lạnh, cấp thoát nước, bẫy mỡ, đường ống hút mùi, đèn thả bàn ăn).

Tuy nhiên, mỗi khi có mặt bằng mới, kiến trúc sư vẫn phải lặp lại thủ công các công đoạn: rải bàn ghế, thử phương án quầy, kiểm tra lối đi, đánh dim, rải điện nước, rải đèn trần, copy ghi chú và thống kê thiết bị.

### 1.2. Mục tiêu sản phẩm
1. **Pha Học (Knowledge Extraction):** Đọc toàn bộ 15–20 dự án CAD mẫu (`.dxf`), tự động trích xuất thư viện Block, chuẩn Layer, toàn bộ ghi chú kỹ thuật (giải mã sạch font tiếng Việt CAD), và thống kê các quy luật bố trí công năng → lưu thành bộ quy chuẩn có kiểm duyệt (`brand_standards.json` + `brand_specs/*.md`).
2. **Pha Lên Phương Án (Space Planning Auto-Solver):** Nhận mặt bằng hiện trạng (`.dxf` hoặc JSON đo hiện trạng) → tự sinh **3 phương án mặt bằng công năng** (`PA1`, `PA2`, `PA3`) không va chạm, đảm bảo lối đi tối thiểu, xuất thẳng `.dxf` để chỉnh tay trên AutoCAD và ảnh/PDF chốt khách.
3. **Pha Triển Khai Kỹ Thuật (Technical Drawing Auto-Deployer):** Nhận lại file `.dxf` **mặt bằng công năng đã chốt** (sau khi kiến trúc sư tinh chỉnh tay) → tự động sinh bộ bản vẽ kỹ thuật 2D theo đúng chuẩn Layer/Block/Ghi chú của chuỗi + bảng thống kê BOQ Excel.
4. **Kiến trúc Đa Thương Hiệu & Kế Thừa Nhanh (Multi-Brand & Rebranding Ready):** Toàn bộ quy chuẩn và Block gốc nằm gọn trong `brands/pho_ly_quoc_su/`. Khi làm dự án đổi tên thương hiệu cùng mô hình quán phở (ví dụ: **Phở Bát Đàn**, **Phở Thìn**...), chỉ cần khai báo `BrandProfile` kế thừa `base_brand_id: "pho_ly_quoc_su"` kèm `brand_overrides` (tên thương hiệu hiển thị, vách logo, thông tin khung tên TitleBlock, tiền tố tên file) mà **không cần học lại từ đầu**. Khi mở rộng sang chuỗi khác biệt hoàn toàn (cà phê, trà sữa, nhà hàng), nạp thêm thư mục `brands/<brand_id>/` độc lập mà không sửa lõi.

### 1.3. Ranh giới kỳ vọng thực tế (Human-in-the-Loop)
- **Hệ thống tự động đảm nhiệm (70–85%):** Bóc tách chuẩn, phân loại mặt bằng, rải block công năng, kiểm tra va chạm 2D & lối đi, đánh dim cơ bản, sinh mặt bằng tường/quầy, rải điểm điện nước MEP, rải lưới đèn trần theo bàn ăn, điền bộ ghi chú kỹ thuật chuẩn, xuất BOQ.
- **Kiến trúc sư kiểm duyệt & tinh chỉnh (15–25%):** Các yếu tố hiện trạng dị hình (cột lệch, thang bộ góc chéo, hộp kỹ thuật đặc biệt, mặt tiền cải tạo phức tạp) được tinh chỉnh trực tiếp trên file `.dxf` xuất ra ở giữa Pha 2 và Pha 3.

---

## 2. Quy Trình Chuẩn Hóa Dữ Liệu Đầu Vào (DWG → DXF)

Python (`ezdxf`) xử lý `.dxf` ổn định và chính xác tuyệt đối, không phụ thuộc bản quyền AutoCAD. Trước khi nạp kho 15–20 dự án vào hệ thống, cần chuẩn hóa đầu vào như sau:

| Hạng mục | Quy cách bắt buộc | Ghi chú thực thi |
|---|---|---|
| **Định dạng file** | `.dxf` phiên bản **AutoCAD 2018 (R2018 / AC1032)** | Tự động chuyển từ `thu vien cad/LQS.dwg` sang `.dxf` bằng **AutoCAD 2022 `accoreconsole.exe` / COM Bridge** (hoặc *ODA File Converter* dự phòng). |
| **Cách tổ chức dự án** | Nguồn thực tế: **1 file tổng `LQS.dwg`**, mỗi công trình đóng khung **hình chữ nhật màu đỏ trên Layer `1`** | Script tự động nhận diện các khung đỏ Layer `1` và tách thành từng file `.dxf` riêng lẻ vào `brands/pho_ly_quoc_su/raw_dxf/` (chỉ đọc, không sửa file gốc). |
| **Đơn vị bản vẽ** | **`mm`** (kiểm tra tự động qua `$INSUNITS` và chiều dài bàn ghế mẫu để phát hiện file vẽ bằng `cm`/`m`) | Tự động chuẩn hóa nội bộ về `mm` trong quá trình phân tích. |
| **Font tiếng Việt CAD** | Hỗ trợ tự động giải mã **Unicode**, **TCVN3 (`.VnTime`, `.VnArial`)**, **VNI (`VNI-Helve`, `VNI-Times`)** | Bắt buộc có module `vietnamese_font_decoder.py` để ghi chú bóc ra không bị lỗi ký tự. |
| **Ảnh tham chiếu (Khuyến nghị)** | Xuất kèm ảnh `.png` hoặc `.pdf` mặt bằng công năng của từng dự án | Phục vụ bước kiểm tra chéo trực quan (Vision) đối chiếu với kết quả bóc `ezdxf`. |

---

## 3. Kiến Trúc Tổng Thể & Cấu Trúc Thư Mục

```text
E:\Antigravity\9. Auto_CAD_FnB_Designer\
├── AGENTS.md                          # Quy ước phân quyền Brain (Gemini Web) & Hands (Antigravity)
├── .gitignore                         # Bỏ qua .venv/, raw_dwg/, output/, __pycache__/, *.bak, *.dwg
├── requirements.txt                   # ezdxf, shapely, pydantic, fastapi, uvicorn, openpyxl, pytest, matplotlib
├── main.py                            # FastAPI server cục bộ (UI duyệt phương án & xem trước 2D)
│
├── brands\                            # Dữ liệu & quy chuẩn tách biệt theo từng chuỗi thương hiệu
│   └── pho_ly_quoc_su\
│       ├── raw_dxf\                   # 15–20 file .dxf gốc (chỉ đọc, không sửa đè)
│       ├── preview_images\            # Ảnh PNG/PDF tham chiếu từng công trình
│       ├── blocks\                    # Thư viện Block .dxf chuẩn trích xuất từ dự án mẫu
│       │   └── master_blocks.dxf      # 1 file DXF chứa toàn bộ Block sạch đã chuẩn hóa tên & gốc tọa độ
│       ├── extracted\                 # Kết quả dump JSON thô từ 15–20 công trình
│       ├── brand_standards.json       # Nguồn sự thật định lượng (kích thước, khoảng cách, MEP, đèn)
│       └── brand_specs\               # Bộ cẩm nang Markdown có kiểm duyệt của kiến trúc sư
│           ├── README.md
│           ├── 01_mat_bang_cong_nang.md
│           ├── 02_quay_pho_va_bep.md
│           ├── 03_dien_nuoc_mep.md
│           ├── 04_tran_den_hvac.md
│           └── 05_ghi_chu_ky_thuat.md
│
├── core\                              # Lõi xử lý độc lập thương hiệu
│   ├── __init__.py
│   ├── schemas.py                     # Pydantic IR: SiteIR, BrandStandards, BrandProfile, LayoutPlan, TechDrawingSet
│   ├── autocad_bridge.py              # Cầu nối AutoCAD 2022 (accoreconsole DWG->DXF + COM API tương tác nhanh)
│   ├── project_splitter.py            # Tách tự động các công trình từ LQS.dxf theo khung đỏ Layer `1`
│   ├── vietnamese_font_decoder.py     # Chuyển TCVN3 / VNI / MTEXT control codes -> Unicode sạch
│   ├── dxf_ingestor.py                # Đọc DXF: Layer, Block, INSERT, TEXT/MTEXT, DIMENSION, LWPOLYLINE
│   ├── pattern_miner.py               # Tổng hợp thống kê từ 15–20 dump -> đề xuất brand_standards.json & .md
│   ├── site_parser.py                 # Đọc mặt bằng hiện trạng (DXF / JSON) -> SiteIR (tường, cửa, cột, trục)
│   ├── space_planner.py               # Auto-Solver sinh 3 phương án mặt bằng công năng (PA1, PA2, PA3)
│   ├── collision_gate.py              # Cổng kiểm tra hình học 2D bằng Shapely (0 chồng lấn, đủ lối đi)
│   ├── reference_auditor.py           # Đối chiếu ngược với Top 3 công trình mẫu (Scorecard Pha 2 & Pha 3) + Nạp mẫu mới
│   ├── tech_drawing_generator.py      # Đọc lại DXF đã chốt -> sinh bộ bản vẽ kỹ thuật (MB01..MB04)
│   ├── dxf_exporter.py                # Xuất file .dxf sạch (giữ Block chuẩn, Layer chuẩn, Auto-Dim, Khung tên)
│   └── boq_exporter.py                # Thống kê thiết bị, bàn ghế, mét dài quầy, điểm MEP, đèn -> Excel/CSV
│
├── ui\                                # Web UI cục bộ (FastAPI + Canvas/SVG 2D xem phương án & chốt nhanh)
│   └── index.html
│
├── scripts\                           # CLI tiện ích chạy nhanh
│   ├── run_brand_mining.py            # Quét toàn bộ brands/<brand>/raw_dxf/ -> sinh báo cáo & standards
│   └── preflight_check.py             # Chạy pytest + kiểm tra schema + validate DXF mẫu
│
├── docs\
│   ├── specs\                         # Tệp đặc tả tác vụ task_XX.md do Gemini Web ("Não") ghi
│   └── reports\                       # Báo cáo nghiệm thu report_XX.md do Antigravity ("Tay") ghi
│
└── tests\                             # Bộ kiểm thử tự động (pytest)
    ├── test_vietnamese_decoder.py
    ├── test_dxf_ingestor.py
    ├── test_pattern_miner.py
    ├── test_site_parser.py
    ├── test_space_planner_and_gate.py
    └── test_tech_drawing_generator.py
```

---

## 4. Đặc Tả Chi Tiết 4 Module Lõi

### 4.1. Module 1 — Knowledge & Pattern Extractor (`dxf_ingestor.py` + `pattern_miner.py`)
**Mục tiêu:** Biến 15–20 file `.dxf` thành tri thức có cấu trúc, không đoán mò thông số.

- **Bóc tách hình học & siêu dữ liệu (`dxf_ingestor.py`):**
  - Liệt kê toàn bộ `LAYER` (tên, màu ACI, linetype, số lượng đối tượng) → nhận diện bảng chuẩn Layer của văn phòng.
  - Quét toàn bộ `INSERT` (Block references): tên block, số lần xuất hiện, kích thước bounding box (`W × D`), góc xoay, layer chứa block → tự động gợi ý phân loại vai trò (`TABLE_2`, `TABLE_4`, `TABLE_6`, `CHAIR`, `PHO_COUNTER`, `CASHIER`, `FRIDGE`, `SINK_INDUSTRIAL`, `WC`, `LIGHT_PENDANT`, `MEP_3PHASE`, `GREASE_TRAP`...).
  - Quét toàn bộ `TEXT` / `MTEXT` / `MLEADER` / `DIMENSION`: chạy qua `vietnamese_font_decoder.py` để làm sạch mã định dạng AutoCAD (`\P`, `\f...;`, `{\H...;}`) và chuyển mã TCVN3/VNI sang Unicode chuẩn.
  - **Tách cụm theo khung tên (khi 1 file chứa nhiều bản vẽ):** Nhận diện đường bao khung tên hoặc cụm hình học cách nhau `> 3000mm`, gán nhãn loại bản vẽ theo tiêu đề (`MẶT BẰNG BỐ TRÍ`, `MẶT BẰNG XÂY TƯỜNG`, `MẶT BẰNG ĐIỆN`, `MẶT BẰNG NƯỚC`, `MẶT BẰNG TRẦN ĐÈN`).
- **Tổng hợp quy luật (`pattern_miner.py`):**
  - Gom nhóm và khử trùng lặp các ghi chú kỹ thuật lặp lại ở `≥ 3` dự án → tự động soạn thư viện **Ghi chú kỹ thuật chuẩn (`05_ghi_chu_ky_thuat.md`)**.
  - Tính thống kê kích thước (`min / mode / median / max`) cho từng đối tượng: kích thước bàn ăn, chiều sâu & chiều dài quầy phở, bề rộng lối đi chính, khoảng cách giữa 2 lưng ghế, khoảng cách tâm đèn thả, cao độ ổ cắm/cấp thoát nước.
  - Trích xuất các Block xuất hiện thường xuyên nhất vào `brands/pho_ly_quoc_su/blocks/master_blocks.dxf` và chuẩn hóa điểm chèn (`insertion point`) về tâm hoặc góc dưới-trái.
  - Xuất báo cáo đối chiếu để kiến trúc sư duyệt (`APPROVE` / `ADJUST`) trước khi khóa thành `brand_standards.json`.

### 4.2. Module 2 — Site Parser (`site_parser.py`)
**Mục tiêu:** Đọc mặt bằng hiện trạng và chuyển về định dạng trung gian sạch `SiteIR`.

- **Đầu vào hỗ trợ:**
  1. **Template `.dxf` hiện trạng chuẩn** có sẵn 5 Layer quy ước (`SITE_BOUNDARY`, `SITE_WALL`, `SITE_OBSTACLE`, `SITE_FRONTAGE`, `SITE_MEP_SHAFT`).
  2. **File xuất trực tiếp từ dự án `8. Web app do hien trang`:** hỗ trợ cả `.dxf` (tự chuẩn hóa thiếu `AcDbPolyline`/UTF-8, đọc đúng `01_TUONG` / `00_KHUNG_VUONG_90` / `02_COT_HOPKT` / `03_CUA_DI` / `04_CUA_SO` / `06_MEP_DIEN_NUOC` và lọc bỏ mặt đứng `09_MAT_DUNG`), `.survey.zip`, và `.json` (hỗ trợ chọn phòng khi nhiều phòng).
  3. **File AutoCAD tự do (`.dxf` hoặc `.dwg`):** hỗ trợ tự ghép nét `LINE` thành đa giác khép kín, tự quy đổi đơn vị `m/cm → mm`, và tự chuyển `.dwg → .dxf` qua `accoreconsole.exe`; hỗ trợ xoay hướng Mặt tiền (`0°/90°/180°/270°`) và xem trước 2D hiện trạng qua `POST /api/inspect-site` trước khi sinh phương án.
- **Chế độ số tầng (`floor_mode`):**
  - `GROUND_FULL` (mặc định): Tầng trệt đầy đủ (Quầy phở + Khu khách + Bếp + WC).
  - `UPPER_DINING_ONLY`: Tầng bổ sung / gác lửng (chỉ bố trí Khu khách + WC + ô thang, không đặt quầy phở/bếp).
- **Dữ liệu đầu ra (`SiteIR`):**
  - `boundary_polygon`: đa giác khép kín lòng nhà (tọa độ `mm`, chuẩn hóa mặt tiền quay về cạnh đáy `Y = 0`).
  - `frontage_edge`: cạnh mặt tiền & chiều rộng mặt tiền (`frontage_w_mm`), chiều sâu trung bình (`depth_mm`), tổng diện tích sàn (`area_m2`).
  - `openings`: danh sách cửa đi chính, cửa sổ mặt tiền, hướng mở cửa.
  - `obstacles`: danh sách cột kết cấu, cầu thang, hộp kỹ thuật (hình đa giác cấm đặt nội thất).
  - `existing_mep`: vị trí hộp gen nước / nguồn điện hiện hữu (nếu có).
  - `site_archetype`: tự phân loại mặt bằng (`TUBE_NARROW` mặt tiền `< 4.5m`, `MEDIUM_RECT` `4.5–6.5m`, `WIDE_SHOP` `> 6.5m`, `CORNER_2_SIDES`, `IRREGULAR_L`).

### 4.3. Module 3 — Space Planning Auto-Solver & Collision Gate (`space_planner.py` + `collision_gate.py`)
**Mục tiêu:** Tự bố trí công năng hợp lý theo đúng bài của chuỗi Phở Lý Quốc Sư, đảm bảo 100% không chồng lấn 2D.

- **2 Chế độ bố cục Bếp & Quầy (`kitchen_counter_mode`) — hỗ trợ tự động chọn theo mặt bằng hoặc người dùng chỉ định:**
  1. **`SPLIT_COUNTER_KITCHEN` (Tách làm 2 khu):**
     - **Khu A — Quầy Chế Biến Phở & Thu Ngân (Front-of-House Anchor):** Đặt bám sát 1 bên tường ngay vùng mặt tiền/lối vào (thu hút khách, tiện mang về, dễ kéo ống hút mùi), chừa lối vào chính rõ ràng.
     - **Khu C — Bếp Phụ / Sơ Chế / Rửa Bát (Back-of-House):** Đặt tách riêng phía sau hoặc sau vách ngăn lửng/tường ngăn, liên thông ngắn nhất với quầy phở.
  2. **`COMBINED_KITCHEN_COUNTER` (Gộp làm 1 khu Bếp–Quầy chung):**
     - Gộp toàn bộ cụm nồi phở, bàn sơ chế, chậu rửa bát, tủ mát/đông và quầy ra đồ/thu ngân thành **1 khối Bếp–Quầy liên hoàn duy nhất** (đặt ở vùng mặt tiền/bên hông hoặc đẩy gọn thành 1 cụm ở phía sau tùy chiều rộng/sâu mặt bằng), giúp tối ưu nhân sự vận hành (1–2 người đứng bếp) và tối đa hóa diện tích phòng ăn liền mạch.
- **Các phân khu còn lại:**
  - **Khu B — Khu Khách Ăn (Dining Zone):** Tối ưu rải tổ hợp bàn 4 chỗ (chủ lực) + bàn 2 chỗ (kẹp sát tường hoặc khu hẹp) + bàn 6 chỗ (nếu mặt bằng rộng), chừa đủ khoảng ngồi/kéo ghế và hành lang phục vụ.
  - **Khu D — WC & Kho (Utility):** Bố trí cuối nhà hoặc gầm thang, cửa WC không mở thẳng vào bàn ăn/quầy phở.
- **Sinh 3 phương án tự động:**
  - `PA1_BALANCED`: Cân bằng giữa số chỗ ngồi và lối đi phục vụ thoáng (theo `kitchen_counter_mode` đã chọn hoặc mặc định phù hợp archetype mặt bằng).
  - `PA2_MAX_SEATS`: Tối đa hóa số ghế (phù hợp mặt bằng nhỏ / tiền thuê cao), giữ đúng ngưỡng lối đi tối thiểu an toàn.
  - `PA3_ALT_LAYOUT`: Phương án đối chứng — **so sánh đổi kiểu Bếp–Quầy (`SPLIT` ↔ `COMBINED`)** hoặc đảo cánh đặt quầy sang tường đối diện (trái ↔ phải) để chủ đầu tư so sánh trực quan.
- **Cổng Chống Va Chạm 2D (`collision_gate.py` — dùng `shapely`):**
  - Mọi block đặt ra đều có 2 vùng hình học: `footprint` (thân vật thể) và `clearance_zone` (vùng kéo ghế / mở cửa / thao tác nhân viên).
  - Kiểm tra bắt buộc:
    - `0` chồng lấn `footprint` với tường bao, cột, cầu thang, và giữa các block với nhau.
    - `100%` lối đi chính liên thông từ cửa chính → mọi bàn ăn → quầy phở → bếp phụ → WC (kiểm tra đường đi rộng tối thiểu bằng phép co đa giác / grid pathfinding).
  - Tính KPI cho từng phương án: **Tổng số ghế**, **Số bàn theo loại (2/4/6)**, **Diện tích khu khách vs khu bếp (%)**, **Chiều rộng lối đi hẹp nhất**.

### 4.4. Module 4 — Technical Drawing Auto-Deployer (`tech_drawing_generator.py` + `boq_exporter.py`)
**Mục tiêu:** Nhận file `.dxf` **mặt bằng công năng đã chốt** (người dùng có thể đã dịch bàn, xoay quầy, sửa vách bằng AutoCAD) → tự động triển khai đồng bộ toàn bộ hồ sơ kỹ thuật 2D.

- **Cơ chế nhận diện mặt bằng đã chốt (Hợp đồng Human-in-the-Loop):**
  - Đọc tất cả `INSERT` trong file `.dxf` đã chốt theo tên Block chuẩn từ `master_blocks.dxf` (**không Explode Block chuẩn** khi di chuyển/xoay/copy thêm trên AutoCAD); tường xây mới và vách ngăn vẽ trên 2 Layer quy ước (`WALL_NEW`, `PARTITION_NEW`).
  - Nếu phát hiện đối tượng lạ chưa map được trong danh mục Block chuẩn, hệ thống **báo cảnh báo rõ ràng** (tọa độ & tên layer/block) để KTS kiểm tra, không bỏ sót âm thầm.
- **Bố cục file `.dxf` đầu ra & Thương hiệu động:**
  - Xuất **1 file `.dxf` duy nhất**, dàn hàng ngang `MB-01` → `MB-04` trong **Model Space**, mỗi bản vẽ lồng trong Khung tên chuẩn (trích từ `LQS.dwg`) cùng tỷ lệ in để dễ chỉnh sửa và in hàng loạt.
  - Tự động điền thông tin thương hiệu từ `BrandProfile` (ví dụ đổi tên sang **Phở Bát Đàn** sẽ tự cập nhật tiêu đề Khung tên, text Vách Logo, đầu mục ghi chú kỹ thuật và tên file đầu ra).
  - Riêng `MB-03` (MEP) và `MB-04` (Trần – Đèn – Hút mùi) ở v1: rải chính xác toàn bộ điểm thiết bị + nhãn cao độ/quy cách chuẩn + tuyến gợi ý ống hút mùi & thoát nước (chưa tự đi nét dây cong nối công tắc để bản vẽ sạch, dễ chỉnh tay).
- **Bộ 5 đầu ra tự động sinh ra:**

| Mã bản vẽ | Nội dung tự động triển khai | Quy tắc tự động hóa cốt lõi |
|---|---|---|
| **`MB-01`** | **Mặt bằng Bố trí Nội thất & Kích thước** | Giữ nguyên layout đã chốt + tự động đánh chuỗi Dim tổng thể, Dim tim cột, Dim lối đi chính, ghi chú mã từng khu vực & tổng số ghế. |
| **`MB-02`** | **Mặt bằng Xây Tường, Vách Ngăn & Định Vị Quầy** | Lọc riêng tường xây mới, vách ngăn bếp, vách logo thương hiệu, khung quầy phở; tô Hatch tường xây/vách thạch cao; đánh Dim định vị quầy & vách từ mép tường chuẩn. |
| **`MB-03`** | **Mặt bằng Điện – Nước (MEP)** | Tự động bám theo tọa độ từng thiết bị đã chốt: điểm nguồn **3 pha / CB riêng** cho cụm nồi phở điện, ổ cắm đôi cho thu ngân/tủ mát/tủ đông/quạt/điều hòa, đầu **cấp nước + thoát sàn + vị trí hố ga tách mỡ** cho quầy phở & khu rửa bát, kèm bảng ghi chú tiết diện dây & đường kính ống chuẩn của chuỗi. |
| **`MB-04`** | **Mặt bằng Trần – Đèn – Hút Mùi** | Tự động rải **đèn thả đúng tâm từng bàn ăn**, đèn rọi vách logo/quầy phở, đèn downlight lối đi/bếp/WC theo bước lưới chuẩn; vẽ tuyến gợi ý chụp hút mùi & ống thoát mùi bếp. |
| **`BOQ`** | **Bảng Thống Kê Khối Lượng (`.xlsx`)** | Tự động đếm số lượng từng loại Block (bàn 2/4/6, ghế, nồi phở, tủ mát, chậu rửa, đèn thả, đèn downlight, ổ cắm, CB, cấp/thoát nước), tính mét dài quầy & diện tích vách ngăn. |

### 4.5. Module 5 — Reference Benchmark Auditor & Continuous Learning (`reference_auditor.py`)
**Mục tiêu:** Đảm bảo mỗi dự án mới sinh ra không chỉ đúng hình học (0 va chạm) mà còn **khớp thực tế thi công** với kho 23+ công trình mẫu của chuỗi.

- **Đối chiếu ở 2 mốc (Benchmark Cross-Check):**
  1. **Cuối Pha 2 (Mặt bằng công năng):** So sánh từng phương án `PA1/PA2/PA3` với **Top 3 công trình mẫu gần cỡ nhất** (`project_XX.dxf`) về mật độ ghế, tỷ lệ bàn 4/bàn 2, tỷ lệ diện tích khu khách–bếp.
  2. **Cuối Pha 3 (Hồ sơ kỹ thuật & BOQ):** Đối chiếu mật độ ổ cắm, quạt treo/trần, đèn thả/downlight, thoát sàn, bẫy mỡ và danh mục ghi chú kỹ thuật bắt buộc so với Top 3 công trình mẫu.
- **Cơ chế xử lý sai lệch:**
  - Xuất **Bảng Điểm Đối Chiếu (Benchmark Scorecard 0–100)** kèm cờ **Xanh / Vàng / Đỏ** và trích dẫn rõ tên Top 3 công trình mẫu để KTS đối chiếu trực tiếp.
  - **Tự động bổ sung** các hạng mục thiếu rõ ràng (thiếu ghi chú kỹ thuật bắt buộc, thiếu ký hiệu bẫy mỡ hoặc thiếu quạt tối thiểu); phần bố cục bàn ghế để KTS quyết định.
- **Vòng lặp học tích lũy (Continuous Learning):** Cung cấp lệnh/nút **"Lưu công trình đã chốt vào kho mẫu"** để nạp bản vẽ `.dxf` đã hoàn thiện sau khi KTS chỉnh tay vào kho tham chiếu (`23 → 24 → 25...` công trình) và cập nhật lại chỉ số Benchmark.

---

## 5. Chuẩn Dữ Liệu Cốt Lõi (Schema Mẫu)

### 5.1. `brands/pho_ly_quoc_su/brand_standards.json`
> *Lưu ý: Toàn bộ con số dưới đây là khung cấu trúc mẫu (`schema`); các giá trị thực tế sẽ được điền chính xác sau khi chạy Pha 1 (`pattern_miner.py`) trên 15–20 file `.dxf` gốc của bạn và qua bạn phê duyệt.*

```json
{
  "schema_version": "1.1",
  "brand_id": "pho_ly_quoc_su",
  "base_brand_id": null,
  "brand_name": "Phở Lý Quốc Sư",
  "brand_overrides": {
    "title_block_brand_text": "PHỞ LÝ QUỐC SƯ",
    "logo_wall_text": "PHỞ LÝ QUỐC SƯ",
    "file_prefix": "PLQS"
  },
  "supported_kitchen_modes": ["SPLIT_COUNTER_KITCHEN", "COMBINED_KITCHEN_COUNTER"],
  "source_project_count": 0,
  "unit": "mm",
  "layers": {
    "wall_existing": "[Sẽ trích từ DXF mẫu]",
    "wall_new": "[Sẽ trích từ DXF mẫu]",
    "furniture": "[Sẽ trích từ DXF mẫu]",
    "dim": "[Sẽ trích từ DXF mẫu]",
    "text_note": "[Sẽ trích từ DXF mẫu]",
    "mep_electric": "[Sẽ trích từ DXF mẫu]",
    "mep_plumbing": "[Sẽ trích từ DXF mẫu]",
    "ceiling_lighting": "[Sẽ trích từ DXF mẫu]"
  },
  "ergonomics": {
    "main_aisle_min_mm": 1000,
    "main_aisle_preferred_mm": 1200,
    "chair_pullback_mm": 500,
    "table_to_table_back_to_back_mm": 900,
    "counter_staff_aisle_min_mm": 900
  },
  "blocks_catalog": {
    "TABLE_4": { "block_name": "", "w_mm": 0, "d_mm": 0, "seats": 4 },
    "TABLE_2": { "block_name": "", "w_mm": 0, "d_mm": 0, "seats": 2 },
    "PHO_COUNTER": { "block_name": "", "w_mm": 0, "d_mm": 0 },
    "CASHIER": { "block_name": "", "w_mm": 0, "d_mm": 0 }
  },
  "mep_rules": {
    "pho_pot_cluster": { "power": "3-phase", "cable_spec": "[Từ mẫu]", "elevation_z_mm": 0 },
    "grease_trap_required": true,
    "lighting_pendant_over_table_center": true
  }
}
```

---

## 6. Lộ Trình Triển Khai 5 Giai Đoạn (Roadmap)

| Giai đoạn | Tên giai đoạn | Đầu việc chính | Tiêu chí nghiệm thu (Definition of Done) |
|---|---|---|---|
| **GĐ 0** | **Khởi tạo dự án & Hạ tầng** | Tạo thư mục `9. Auto_CAD_FnB_Designer`, `AGENTS.md`, `.gitignore`, `.venv`, cài `ezdxf`, `shapely`, `pydantic`, `fastapi`, `openpyxl`, `pytest`. Copy bộ file `.dxf` mẫu vào `brands/pho_ly_quoc_su/raw_dxf/`. | `pytest` chạy được khung cơ bản; `ezdxf` đọc được ít nhất 1 file mẫu không lỗi crash. |
| **GĐ 1** | **Học & Đúc rút từ 15–20 dự án CAD** | Xây `vietnamese_font_decoder.py`, `dxf_ingestor.py`, `pattern_miner.py`. Quét toàn bộ 15–20 dự án → xuất `master_blocks.dxf`, `brand_standards.json`, và 5 file `brand_specs/*.md`. | Đọc sạch tiếng Việt 100% ghi chú; trích xuất đúng bộ Block & Layer; kiến trúc sư duyệt & khóa `brand_standards.json`. |
| **GĐ 2** | **Đọc Hiện Trạng & Tự Sinh Mặt Bằng Công Năng** | Xây `site_parser.py`, `space_planner.py`, `collision_gate.py`, `dxf_exporter.py` (mức mặt bằng). Sinh `PA1 / PA2 / PA3` từ mặt bằng hiện trạng `.dxf`. | `0` lỗi chồng lấn 2D trên `collision_gate`; mở file `.dxf` đầu ra trong AutoCAD thấy đúng Block chuẩn, sạch Layer, dễ chỉnh tay. |
| **GĐ 3** | **Tự Triển Khai Bộ Bản Vẽ Kỹ Thuật & BOQ** | Xây `tech_drawing_generator.py` & `boq_exporter.py`. Đọc lại file `.dxf` mặt bằng đã chốt → tự động xuất `MB-01` (Nội thất + Dim), `MB-02` (Tường/Quầy), `MB-03` (MEP), `MB-04` (Trần/Đèn/Hút mùi) + `BOQ.xlsx`. | Test trên 3 mặt bằng thực tế (nhà ống, nhà rộng, căn góc): giảm tối thiểu 70% thao tác vẽ tay; BOQ khớp 100% số lượng Block trên bản vẽ. |
| **GĐ 4** | **Web UI Duyệt Phương Án & Mở Rộng Đa Chuỗi** | Xây giao diện `ui/index.html` (tải `.dxf` hiện trạng, xem so sánh trực quan 3 phương án `PA1/PA2/PA3`, KPI số ghế, bấm xuất `.dxf` & tải trọn bộ hồ sơ kỹ thuật); thêm cầu nối nhập JSON từ `8. Web app do hien trang`. | Chạy 1-click trên trình duyệt cục bộ; đóng gói quy trình nạp thương hiệu mới (`brands/<brand_2>/`). |

---

## 7. Quy Ước Phối Hợp Brain & Hands (Áp Dụng Cho Dự Án Mới)

- **Gemini Web ("Não"):** Phân tích báo cáo trích xuất từ 15–20 dự án, chốt kiến trúc thuật toán, chốt quy chuẩn `brand_specs/*.md` và viết đặc tả từng tác vụ `docs/specs/task_XX.md` (mỗi task 1 mục tiêu, tối đa 5 file sửa).
- **Antigravity ("Tay"):** Thực thi code theo `task_XX.md`, chạy bộ kiểm thử `pytest`, xác nhận mở sạch `.dxf` và ghi báo cáo vào `docs/reports/report_XX.md`.
- **Nguyên tắc vàng:** **Tuyệt đối không ghi đè** vào các file gốc trong `brands/pho_ly_quoc_su/raw_dxf/`. Mọi file sinh ra đều ghi vào `output/` hoặc `brands/<brand>/extracted/`.

---

## 8. Lệnh Mở Đầu Gợi Ý Khi Vào Antigravity

Sau khi tạo thư mục `E:\Antigravity\9. Auto_CAD_FnB_Designer`, lưu tệp này vào `docs\TECH_SPEC_v1.md` và chép các file `.dxf` mẫu Phở Lý Quốc Sư vào `brands\pho_ly_quoc_su\raw_dxf\`, bạn mở Antigravity và nhập lệnh:

> *"Đọc tệp `docs/TECH_SPEC_v1.md` và thực hiện **Giai đoạn 0**: khởi tạo cấu trúc thư mục chuẩn của dự án `9. Auto_CAD_FnB_Designer`, tạo `AGENTS.md`, `.gitignore`, `requirements.txt`, môi trường `.venv` (cài `ezdxf`, `shapely`, `pydantic`, `fastapi`, `uvicorn`, `openpyxl`, `pytest`), sau đó kiểm tra danh sách file trong `brands/pho_ly_quoc_su/raw_dxf/` và chạy thăm dò nhanh cấu trúc Layer / Block / Font tiếng Việt của 1 file mẫu đầu tiên để báo cáo lại trước khi vào Giai đoạn 1."*
