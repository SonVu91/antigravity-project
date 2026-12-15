# TECHNICAL SPECIFICATION: HỆ THỐNG TRỢ LÝ AI & AGENTIC 3D INTERIOR PIPELINE

**Phiên bản:** 1.4 (Đã tối ưu Free-Tier Pool 0đ cho Xeon 28T/64GB/GTX 1060 3GB + 2 Bot Maker–Critic chạy liên tục 100/100)  
**Mục tiêu triển khai:** Workspace Antigravity (`E:\Antigravity\5. Trợ lý AI\`) — Hybrid Multi-Machine (Free-Tier Cloud Pool 0đ + Auto-Local Ollama)  
**Phần mềm 3D mục tiêu:** SketchUp 2023 + 3ds Max 2023 (Chaos Corona)  
**Tối ưu phần cứng:** Tối ưu ngay cho máy trạm **Xeon 14C/28T + 64GB RAM + GTX 1060 3GB** (chạy AI qua **Free-Tier Cloud Pool 0đ + Groq Whisper Free** để giữ 100% CPU/RAM cho SketchUp & Chaos Corona), đồng thời tự bật **Local Ollama** khi nâng cấp lên GPU 16GB VRAM.

---

## 1. TỔNG QUAN KIẾN TRÚC (SYSTEM ARCHITECTURE)

Hệ thống được thiết kế theo mô hình **Multi-Agent Orchestration (Đa tác nhân có điều phối)** thay vì sử dụng một mô hình đơn lẻ. Người dùng giao tiếp qua đầu mối duy nhất là **Telegram Bot** kết nối tới **FastAPI Local Server + Orchestrator Agent** chạy nền trên PC. Hệ thống tự động phân rã tác vụ, chọn mô hình phù hợp theo tài nguyên phần cứng (Cloud hoặc Local Model Swapping) để bảo toàn VRAM cho SketchUp và 3ds Max.

### 1.1. Hai phân hệ vận hành chính
1. **Personal & Work Ops (Telegram Control, Zalo Watcher & Task Assistant):**
   * **Telegram Bot** là kênh giao tiếp, duyệt kế hoạch (inline buttons), gửi ảnh mẫu/voice note và nhận thông báo nhắc việc chính trên điện thoại.
   * **Zalo Ingestion (2 chế độ):** Hỗ trợ chuyển tiếp/dán nhanh tin nhắn, ảnh, voice từ Zalo sang Telegram (an toàn 100%, dùng ngay) và tùy chọn bật listener cục bộ (`Playwright` / `zca-js`) chỉ giám sát các nhóm/khách hàng trong **whitelist**.
   * Tự động phân loại 3 luồng (`TASK`, `NOTE`, `DESIGN_BRIEF`) bằng Pydantic v2 schemas.
2. **Autonomous 3D Interior Pipeline (CAD/Massing + Reference Images → SketchUp 2023 → 3ds Max 2023 Corona):**
   * **Đầu vào linh hoạt:** Hỗ trợ cả **Mặt bằng CAD 2D (`.dwg`/`.dxf`)** lẫn **Khung phòng / Khối thô (Massing Blocks)** đang chọn sẵn trong SketchUp, kết hợp **Ảnh mẫu (Reference Images)** và **Yêu cầu (Text/Voice)**.
   * **Dựng hình SketchUp 2023:** Dựng kiến trúc & đồ nội thất đóng đo chi tiết bằng Parametric Ruby; dựng đồ rời/hữu cơ thành **Smart Proxy** gắn metadata. Luôn có bước gửi **Bản kế hoạch dựng hình (Blueprint Review)** qua Telegram để người dùng duyệt trước khi chạy Ruby.
   * **Hoàn thiện 3ds Max 2023 (Chaos Corona):** Import từ SketchUp giữ nguyên cấu trúc vật liệu/tag; tự động thay thế **Smart Proxy** bằng model `.max` từ thư viện cục bộ (qua **Asset Library Indexer**); thiết lập vật liệu/đèn/camera chuẩn **Chaos Corona**; tự kiểm thử thị giác (Vision QA) và tự học từ thao tác chỉnh sửa thực tế của người dùng (State Diff).

---

## 2. PHÂN VAI MÔ HÌNH AI & QUẢN LÝ TÀI NGUYÊN (MODEL ROUTING)

Hệ thống dùng một lớp **Unified LLM Router (chuẩn OpenAI-compatible)** hỗ trợ chuyển đổi mượt mà giữa **Local Ollama** (khi chạy trên máy 16GB VRAM) và **Cloud API** (Gemini API / OpenRouter, dễ mở rộng thêm Anthropic Claude / DeepSeek).

| Mã Agent | Vai trò chuyên môn | Model Local (16GB VRAM) | Quant | Model Cloud (Máy yếu / Fallback) | Nhiệm vụ cốt lõi |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `orchestrator` | Điều phối, Tự học & Chuẩn hóa | `gpt-oss 20B` hoặc `Gemma 4 12B` | `MXFP4` / `Q4` | `Gemini 2.5 Pro` / OpenRouter | Giao tiếp Telegram, quản lý State Machine, định tuyến tác vụ, quản lý Bộ nhớ Quy tắc (`user_rules`), điều phối Skill Registry, ép kiểu Pydantic v2. |
| `skill_builder` | Tổng hợp Plugin/Skill mới | `Qwen3-Coder-30B-A3B` hoặc `Qwen3.8 27B` | `3-bit` / `4-bit` | `Claude Sonnet` / `Gemini 2.5 Pro` | Tự viết Plugin/Skill mới (`Python Tool`, `SketchUp Ruby Macro`, `3ds Max pymxs Macro`) kèm test & quét bảo mật trong `skills/custom/`. |
| `zalo_watcher` | Trợ lý hội thoại & Ghi chú | `Gemma 4 12B` hoặc `Qwen 3.5 9B` | `Q4` / `Q8` | `Gemini 2.5 Flash` | Lọc tin nhắn tiếng Việt, trích xuất deadline, lưu ghi chú vật liệu/thi công, xuất Brief. |
| `standard_critic` | Kỹ sư Tiêu chuẩn Nội thất | `Gemma 4 12B` | `Q4` | `Gemini 2.5 Pro` / Claude | Đối chiếu thông số đồ nội thất với chuẩn Việt Nam (`furniture_standards.json`) & lịch sử dự án; tạm dừng gửi cảnh báo duyệt qua Telegram. |
| `coder_3d` | Lập trình viên 3D (Ruby/MAX) | `Qwen3-Coder-30B-A3B` hoặc `Qwen3.8 27B` | `3-bit` / `4-bit` | `Claude Sonnet` / `Gemini 2.5 Pro` | Sinh code Ruby API (SketchUp 2023) và Python `pymxs`/MAXScript (3ds Max 2023), script merge model & state diff. |
| `vision_qa` | Thị giác CAD, Ảnh mẫu & Render | `Qwen3-VL` hoặc `Gemma 4 Vision` | `Q4` | `Gemini 2.5 Pro` | Đọc ảnh mặt bằng CAD 2D, trích xuất phong cách/tỷ lệ từ ảnh mẫu, soi lỗi viewport/render (va chạm, lơ lửng, ánh sáng). |
| `voice_transcriber` | Nhận diện giọng nói | `Whisper Large-v3-Turbo` | Local | Cloud Whisper / Gemini Audio | Chuyển voice note tiếng Việt gửi qua Telegram thành văn bản chỉ đạo dựng/sửa bài. |
| `fast_guardrail` | Dự phòng tốc độ cao | `Qwen 3.5 9B` hoặc `4B` | `Q4` / `Q8` | `Gemini 2.5 Flash` | Duy trì tác vụ nhẹ (nhắc việc/Zalo) khi GPU đang tải nặng (Render Corona). |

### 2.1. Quy tắc Tự động Định tuyến, Free-Tier Pool 0đ & Quản lý VRAM
* **Free-Tier Cloud Pool tự xoay vòng (0 đồng):** Trên máy trạm hiện tại (GTX 1060 3GB, VRAM < 12GB), hệ thống tự động xoay vòng qua danh sách các nhà cung cấp miễn phí chuẩn OpenAI-compatible theo thứ tự ưu tiên: **Google Gemini AI Studio Free → Groq Free (`llama-3.3-70b-versatile`) → OpenRouter `:free`**. Khi 1 provider gặp lỗi `429 Rate Limit`, Router tự chuyển sang provider Free tiếp theo hoặc tự giãn nhịp (exponential backoff) để chạy liên tục không đứt mạch và **không tốn chi phí**.
* **Voice Note 0 đồng:** Dùng **Groq Whisper `whisper-large-v3-turbo` Free API** (phản hồi < 1 giây, không chiếm CPU/VRAM của Chaos Corona).
* **Khi chạy trên máy 16GB VRAM (Local-First):**
  * Tự động ưu tiên **Local Ollama** (`OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=2m`) chạy 0 đồng vô hạn.
  * Khi tiến trình render (`3dsmax.exe` sử dụng > 85% VRAM) được phát hiện qua `nvidia-smi`, hệ thống tự động chuyển sang Free-Tier Cloud Pool hoặc hạ cấp xuống `fast_guardrail`.

---

## 3. CHI TIẾT KỸ THUẬT PHÂN HỆ 1: TELEGRAM CONTROL, ZALO & QUẢN LÝ CÔNG VIỆC

### 3.1. Kênh điều khiển chính (Telegram Bot + FastAPI Server)
* **Telegram Bot (`telegram_bot.py`):**
  * Nhận lệnh văn bản, ảnh mẫu tham khảo, file `.dwg`/`.dxf`, và **voice note** trực tiếp từ điện thoại/PC.
  * Gửi **Inline Keyboard Buttons** cho mọi điểm cần người dùng phê duyệt: cảnh báo `standard_critic`, duyệt **Bản kế hoạch dựng hình SketchUp**, duyệt cập nhật tiêu chuẩn động.
  * Gửi ảnh chụp viewport QA từ 3ds Max/SketchUp và thông báo nhắc việc tự động trước hạn.
* **FastAPI Local Server (`main.py`):** Chạy nền trên PC, quản lý webhook/polling Telegram, scheduler nhắc việc và điều phối kết nối tới SketchUp Bridge (`8081`) và 3ds Max Bridge (`8082`).

### 3.2. Cơ chế thu thập Zalo & Bộ lọc 3 luồng (`zalo_watcher.py` — Giai đoạn 3)
* **2 chế độ thu thập ngữ cảnh:**
  1. **Chế độ An toàn (Dùng ngay):** Người dùng chuyển tiếp/dán nhanh tin nhắn, ảnh mẫu hoặc voice từ Zalo vào Telegram Bot.
  2. **Chế độ Tự động có kiểm soát (Tùy chọn):** Tiến trình giám sát cục bộ (`Playwright` / `zca-js`) đọc phiên Zalo Web/PC, **chỉ lọc theo danh sách nhóm/khách hàng được cấp phép (`whitelist`)** để bảo vệ quyền riêng tư và hạn chế rủi ro tài khoản.
* **Bộ lọc 3 luồng (3-Way Triage — Pydantic v2):**
  1. **Nhắc việc & Lịch trình (`TASK`):** Nhận diện mốc thời gian, cam kết giao file, lịch khảo sát → Lưu vào SQLite (`ops_tasks.db`) và gửi thông báo Telegram trước hạn.
  2. **Ghi chú kỹ thuật (`NOTE`):** Nhận diện mã vật liệu (An Cường, Vicostone, Hafele...), lưu ý thợ thi công, báo giá → Đánh chỉ mục vào `ChromaDB` kèm metadata dự án.
  3. **Yêu cầu thiết kế (`DESIGN_BRIEF`):** Nhận diện mô tả không gian, kích thước đồ, ảnh tham khảo khách gửi → Đóng gói thành JSON chuẩn (`project_brief.schema.json`) chuyển sang Phân hệ 3D.

### 3.3. Schema Dữ liệu Yêu cầu Thiết kế (`project_brief.schema.json`)
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "required": ["project_id", "room_type", "items"],
  "properties": {
    "project_id": { "type": "string", "example": "PRJ_2026_089" },
    "source": { "type": "string", "enum": ["telegram", "zalo", "manual_input", "voice_note"] },
    "room_type": { "type": "string", "example": "Living_Room" },
    "cad_file_path": { "type": "string", "description": "Đường dẫn file .dwg/.dxf (nếu có)" },
    "input_mode": { "type": "string", "enum": ["cad_2d", "sketchup_massing", "brief_only"] },
    "room_dimensions_mm": {
      "type": "object",
      "properties": {
        "length": { "type": "number" },
        "width": { "type": "number" },
        "height": { "type": "number", "default": 2700 }
      }
    },
    "items": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["item_id", "category", "build_type", "dimensions_mm"],
        "properties": {
          "item_id": { "type": "string" },
          "category": { "type": "string", "example": "tv_console" },
          "build_type": { "type": "string", "enum": ["parametric_ruby", "smart_proxy"] },
          "custom_requirements": { "type": "string" },
          "dimensions_mm": {
            "type": "object",
            "properties": {
              "width": { "type": "number" },
              "depth": { "type": "number" },
              "height": { "type": "number" }
            }
          },
          "material_specs": {
            "type": "array",
            "items": { "type": "string", "example": "An Cuong MS 388 EV" }
          },
          "style_tags": {
            "type": "array",
            "items": { "type": "string", "example": "modern_minimalist_fluted" }
          },
          "reference_images": {
            "type": "array",
            "items": { "type": "string" }
          }
        }
      }
    }
  }
}
```

---

## 4. CHI TIẾT KỸ THUẬT PHÂN HỆ 2: HỆ THỐNG AGENTIC DỰNG 3D

### 4.1. Cơ chế Đầu vào CAD / Khối thô + Ảnh mẫu → SketchUp (`CAD & Style-Driven Pipeline`)

Hệ thống hỗ trợ linh hoạt **2 chế độ đầu vào hình học** kết hợp với **Ảnh mẫu (Reference Images)** và **Yêu cầu (Text/Voice)**:

```text
[Chế độ 1: File .dwg/.dxf]                [Chế độ 2: Khối thô trong SketchUp]
   │                                         │
   ▼ (ODA File Converter → .dxf)             ▼ (ai_bridge.rb đọc Selection)
[ezdxf Geometry + Text Extractor]         [Bounding Box + Front Vector JSON]
   │                                         │
   ▼ (Render ảnh 2D có lưới tọa độ/ID)       │
[vision_qa: Nhận diện phòng/tường/cửa/đồ]    │
   └──────────────────┬──────────────────────┘
                      ▼
   [Hợp nhất với Ảnh mẫu (vision_qa) + Yêu cầu + furniture_standards.json]
                      │
                      ▼
   [Xuất Spatial Layout JSON + Ảnh sơ đồ 2D đánh số + Bảng quy cách]
                      │
                      ▼
   [Duyệt nhanh qua Telegram Bot] ──(Chỉnh sửa nhanh)──► [Cập nhật Layout JSON]
                      │
                   (Duyệt)
                      ▼
   [coder_3d sinh Ruby Script → SketchUp 2023 (Parametric + Smart Proxy)]
```

#### A. Chế độ 1: Đọc Mặt bằng CAD thực tế (`agents/cad_parser.py`)
* **Chuyển đổi tự động:** Gọi **ODA File Converter** (miễn phí, chạy headless) chuyển `.dwg` → `.dxf` (hỗ trợ file thực tế nhiều mặt bằng, layer không đồng nhất).
* **Hybrid Parsing (Hình học chính xác + AI Vision):**
  1. `ezdxf` trích xuất toàn bộ đường line, polyline, block, text tên phòng và kích thước (quy đổi về `mm`), gom cụm các vùng bản vẽ trong Modelspace.
  2. Xuất ảnh PNG 2D sạch của từng cụm mặt bằng có gắn mã ID/tọa độ, gửi cho `vision_qa` nhận diện đúng vùng mặt bằng cần dựng, phân loại: **tường bao/tường ngăn, cột, cửa đi, cửa sổ, ranh giới từng phòng và vị trí bố trí đồ nội thất**.
  3. Khớp ngược kết quả nhận diện với tọa độ hình học thật từ `ezdxf` để bảo đảm sai số kích thước = `0mm`.
  4. Tùy chọn đưa mặt bằng CAD vào Tag `00_CAD_Underlay` trong SketchUp để người dùng đối chiếu trực quan.

#### B. Chế độ 2: Chi tiết hóa Khối thô đang mở trong SketchUp (`Massing-to-Detail`)
* Người dùng dựng sẵn khung phòng hoặc đặt các khối trắng (Group/Component) trong SketchUp 2023 và chọn (select) các khối cần dựng.
* `ai_bridge.rb` trích xuất `Bounding Box (W × D × H)`, tọa độ đặt, hướng mặt trước (`front_vector`) và tên Group/Tag của các khối đang chọn.
* AI dùng đúng khung kích thước đó để thay thế/chi tiết hóa thành đồ nội thất hoàn chỉnh mà không làm lệch mặt bằng.

#### C. Kết hợp Ảnh mẫu (Reference Images) & Phân tách Đồ đóng đo vs Đồ rời
* `vision_qa` phân tích ảnh mẫu người dùng gửi kèm yêu cầu để trích xuất **Style Spec**: tỷ lệ chia khoang/cánh tủ, kiểu vách ốp (nan gỗ, đá vân mây, phào chỉ, nẹp inox), trần giật cấp/khe rèm, bảng màu/vật liệu chủ đạo và mô tả phong cách cho đồ rời.
* **Phân loại dựng hình trong SketchUp 2023:**
  1. **Đồ đóng đo & Kiến trúc (`parametric_ruby`):** Tường, sàn, trần giật cấp, tủ bếp, tủ áo, kệ TV, vách ốp, bàn đảo, hệ đợt... được dựng chi tiết bằng **Parametric Ruby Modules** (chia khoang, cánh tủ có khe hở 2–3mm, hộc kéo, chân đế, nẹp, gán Tag & tên Material chuẩn).
  2. **Đồ rời / Hữu cơ (`smart_proxy`):** Sofa, ghế ăn, giường bọc nệm, bàn trà, đèn thả, decor... được dựng thành **khối Smart Proxy** đúng kích thước `W × D × H` và hướng xoay, đặt tên theo quy ước chuẩn `PROXY__<category>__<style_tags>__<WxDxH>` (kèm Attribute Dictionary trong SketchUp) để bước chuyển sang 3ds Max tự động thay thế bằng model `.max`.

#### D. Bước duyệt Kế hoạch dựng hình qua Telegram (Blueprint Confirmation)
* Trước khi chạy code Ruby dựng vào SketchUp, hệ thống **luôn** gửi lên Telegram:
  1. Ảnh sơ đồ mặt bằng 2D đã đánh số phòng & từng món đồ.
  2. Bảng tóm tắt: cao độ trần/cửa, kích thước & quy cách chia khoang tủ, vật liệu trích từ ảnh mẫu, danh sách Smart Proxy dự kiến.
  3. Nút bấm: `[✅ Dựng toàn bộ]` / `[🔹 Dựng theo phòng]` / `[✏️ Sửa thông số]`.
* Người dùng có thể nhắn chỉnh nhanh bằng chữ hoặc voice (VD: *"Trần hạ còn 2650mm, tủ áo kịch trần, bỏ vách nan"*), sau đó mới kích hoạt dựng vào SketchUp (hỗ trợ dựng toàn bộ mặt bằng, lẻ từng phòng hoặc lẻ từng món).

#### E. Quy chuẩn Tag & Vật liệu đầu ra trong SketchUp 2023
* **Hệ Tag chuẩn:** `00_CAD_Underlay`, `01_Architecture_Wall`, `01_Architecture_Floor`, `01_Architecture_Ceiling`, `01_Architecture_Opening`, `02_Cabinetry_<Room>`, `03_WallPanel_<Room>`, `04_Proxy_LooseFurniture`.
* **Quy ước tên Material:** `MAT_<Type>_<Code>` (VD: `MAT_Wood_AnCuong_MS388`, `MAT_Stone_Vicostone`, `MAT_Paint_White_Matte`, `MAT_Metal_Champagne`) để 3ds Max tự động ánh xạ sang `CoronaPhysicalMtl`.

---

### 4.2. Cầu nối Giao tiếp Phần mềm 3D (3D Local Bridges)
Hệ thống giao tiếp hai chiều với phần mềm 3D thông qua kiến trúc **Local HTTP / WebSocket RPC Server**:

1. **SketchUp 2023 Bridge (`port 8081` — `bridges/sketchup_plugin/ai_bridge.rb`):**
   * Plugin viết bằng **Ruby** đặt trong thư mục `Plugins/` của SketchUp 2023.
   * Sử dụng `UI.start_timer` hoặc luồng socket không chặn (non-blocking) để nhận payload từ `coder_3d` và trả về trạng thái/dữ liệu Selection.
   * Chức năng: Đọc Selection/Massing Blocks; dựng tường/sàn/trần/cửa; dựng đồ đóng đo tham số; tạo Smart Proxy; gán Tag/Material chuẩn; chụp ảnh viewport; xuất file `.skp` / `.fbx` sang 3ds Max.
2. **3ds Max 2023 Bridge (`port 8082` — `bridges/max_startup/ai_bridge.py`):**
   * Script khởi động viết bằng **Python (`pymxs`)** đặt trong `scripts/Startup/` của 3ds Max 2023.
   * Chức năng:
     * Thực thi lệnh `pymxs` / MAXScript từ xa.
     * Import file từ SketchUp **giữ nguyên cấu trúc Material/Tag**.
     * **Auto-Replace Smart Proxy:** Nhận diện các node `PROXY__*`, truy vấn **Asset Library Indexer** để tìm model `.max` phù hợp nhất (theo danh mục, kích thước `W×D×H` và `style_tags`), tự động merge đúng tọa độ & hướng xoay, scale tinh chỉnh (nếu được phép) và ẩn/xóa khối Proxy.
     * **Chaos Corona Setup:** Tự động ánh xạ `MAT_*` sang `CoronaPhysicalMtl`, đặt `CoronaCam` góc chuẩn và thiết lập ánh sáng cơ bản (`CoronaSun` / `CoronaLight`).
     * Chụp ảnh viewport đa góc nhìn (`Front`, `Top`, `Perspective`, `Clay/Wireframe`) lưu ra thư mục tạm để gửi cho `vision_qa` và Telegram.
     * Xuất **Scene State JSON** (tọa độ, kích thước Bounding Box, danh sách vật liệu, lỗi missing texture).

### 4.3. Bộ đánh chỉ mục Thư viện Model `.max` (Asset Library Indexer)
* Công cụ `agents/asset_indexer.py` quét đệ quy thư mục thư viện `.max` & ảnh preview (`.jpg`/`.png`) cục bộ của người dùng (chia theo danh mục Sofa, Giường, Bàn ăn, Ghế, Đèn...).
* Lưu metadata (đường dẫn `.max`, danh mục, ảnh preview, từ khóa phong cách sinh bởi `vision_qa`, kích thước Bounding Box nếu đã quét) vào **SQLite** và vector embedding vào **ChromaDB**.
* Khi 3ds Max cần thay thế một `Smart Proxy`, hệ thống truy vấn ngữ nghĩa + lọc kích thước để chọn model `.max` khớp nhất với ảnh mẫu.

### 4.4. Bộ máy Quản lý & Tiến hóa Tiêu chuẩn Đồ Nội thất (Dynamic Standards Engine)
* **Cấu trúc lưu trữ (`config/furniture_standards.json`):**
  Khởi tạo sẵn bộ **tiêu chuẩn nội thất Việt Nam** cho từng loại đồ (`kitchen_cabinet`, `wardrobe`, `dining_table`, `sofa`, `tv_console`, `bed`, `study_desk`...) bao gồm: kích thước tối thiểu/tối đa/khuyến nghị (`mm`), khoảng hở lưu thông (clearance), quy cách chia đợt/cánh, độ dày ván tiêu chuẩn An Cường (`17mm`/`18mm`/`25mm`), cao độ trần & cửa chuẩn.
* **Quy trình Kiểm định & Duyệt (`standard_critic`):**
  1. Nhận thông số yêu cầu của từng món đồ từ Brief / CAD / Massing.
  2. Đối chiếu với `furniture_standards.json` và truy vấn các dự án tương tự trong `ChromaDB`.
  3. **Chế độ duyệt bắt buộc (Human-in-the-Loop):** Nếu thông số vi phạm công thái học hoặc kết cấu (VD: cánh tủ rộng > 600mm không gia cố, chiều cao bàn làm việc lệch chuẩn 750mm, lối đi < 600mm), Agent **luôn tạm dừng** bước dựng hình và gửi cảnh báo kèm phương án chuẩn nhất qua **Telegram (có nút bấm duyệt)** để người dùng xác nhận.
  4. **Cập nhật tiêu chuẩn động:** Mỗi khi một thiết kế được nghiệm thu hoàn tất, hệ thống tính toán thông số mới và gửi đề xuất cập nhật vào `furniture_standards.json` qua Telegram để người dùng duyệt trước khi ghi đè.

### 4.5. Vòng lặp Tự đánh giá & Tự học (Self-Critique & RLHF Local)

```text
[CAD / Massing + Ảnh mẫu + Brief + Standards]
       │
       ▼
[0. Blueprint Review qua Telegram] ──(Duyệt)──► [1. coder_3d sinh Ruby / pymxs]
                                                       ▲             │
                                                       │             ▼
[4. Auto-Fix Script] ◄── (Có lỗi, tối đa 3 lần) ── [3. Chụp Viewport & Kiểm tra BBox]
                                                                     │
                                                               (Đạt chuẩn)
                                                                     ▼
                                                      [5. Người dùng nghiệm thu / Sửa tay]
                                                                     │
                                                                     ▼
                                                      [6. State Diff Extractor] ──► [7. Lưu Vector DB]
```

* **Bước 3 & 4 (Automated Visual & Geometric QA):**
  * Script kiểm tra toán học sự giao cắt giữa các Bounding Box (phát hiện đồ đâm xuyên tường hoặc lơ lửng trên sàn).
  * `vision_qa` phân tích ảnh chụp viewport đối chiếu với ảnh mẫu để kiểm tra tỷ lệ mảng khối và hướng ánh sáng. Nếu có lỗi, vòng lặp tự sửa chạy tối đa **3 lần** trước khi gửi ảnh báo cáo lên Telegram.
* **Bước 6 & 7 (Self-Learning qua State Diff):**
  * Trước khi bàn giao file cho người dùng chỉnh sửa, hệ thống lưu bản chụp trạng thái (`scene_state_before.json`).
  * Sau khi người dùng sửa trực tiếp trên SketchUp/3ds Max hoặc góp ý bằng voice note trên Telegram (`Whisper`), hệ thống chạy **State Diff** (`scene_state_after.json` - `scene_state_before.json`).
  * Sự khác biệt được tóm tắt thành quy tắc cá nhân hóa và lưu vào **Episodic Memory (`ChromaDB`)** để tự áp dụng cho các dự án sau.

---

## 5. CƠ CHẾ TỰ HỌC & TỰ MỞ RỘNG CHỨC NĂNG (`SELF-EVOLVING ORCHESTRATOR`)

Ngoài tự học hình học 3D qua `State Diff`, Agent chính (`orchestrator`) được thiết kế để **tự học từ hội thoại** và **tự thêm chức năng mới** khi người dùng hỏi hoặc ra lệnh một tác vụ chưa có sẵn — mà không làm hỏng mã nguồn lõi.

### 5.1. Tự học Quy tắc & Kinh nghiệm từ Hội thoại (`Conversational Self-Learning`)
* **Phát hiện tự động:** Trong quá trình trò chuyện, ra lệnh hoặc khi người dùng sửa sai AI trên Telegram (VD: *"Từ sau tủ bếp An Cường luôn trừ 18mm hậu tủ"*, *"Mỗi sáng thứ 2 tổng hợp việc chưa xong gửi cho tôi"*), `orchestrator` tự nhận diện các quy tắc/sở thích/kinh nghiệm có giá trị tái sử dụng.
* **Xác nhận 1-chạm trước khi lưu:** Agent gửi thẻ tóm tắt quy tắc ngắn gọn lên Telegram kèm nút `[✅ Lưu quy tắc]` / `[❌ Bỏ qua]` để tránh ghi nhớ nhầm.
* **Bộ nhớ Quy tắc dài hạn (`Procedural Memory`):** Quy tắc đã duyệt được lưu có cấu trúc trong SQLite (`user_rules`) và đánh chỉ mục vector trong `ChromaDB` theo phạm vi áp dụng (`global`, `sketchup`, `3dsmax`, `zalo`, `reporting`). Ở các phiên sau, `orchestrator` tự truy xuất các quy tắc liên quan nạp vào ngữ cảnh trước khi thực thi.
* **Quản trị minh bạch:** Người dùng có thể xem, tìm kiếm, tạm tắt hoặc xóa quy tắc bất cứ lúc nào qua lệnh Telegram `/memory`.

### 5.2. Tự thêm Chức năng mới qua Kiến trúc Plugin/Skill rời (`skills/custom/`)
Khi người dùng yêu cầu một chức năng chưa được lập trình sẵn (VD: *"Thêm lệnh xuất bảng thống kê kích thước gỗ từ SketchUp ra Excel"*, *"Tạo lệnh tự đánh số camera theo tên phòng trong 3ds Max"*):

```text
[Yêu cầu chức năng mới từ Telegram]
       │
       ▼
[1. skill_builder sinh Skill độc lập trong skills/custom/<skill_name>/]
    ├── manifest.json  (tên lệnh, mô tả, loại, Pydantic input schema, mức rủi ro)
    ├── handler.py / macro.rb / macro.py  (bọc try/catch + Undo nếu là 3D)
    └── test_skill.py  (unit test / dry-run tự sinh)
       │
       ▼
[2. Static Security Check + Syntax & Unit Test tự động]
    (Chặn lệnh nguy hiểm: xóa file hệ thống, subprocess/shell tùy ý, đọc .env)
       │
       ▼
[3. Gửi bản tóm tắt + nút duyệt qua Telegram]
    [✅ Kích hoạt]  [👀 Xem code]  [❌ Hủy]
       │
    (Kích hoạt)
       ▼
[4. Skill Registry tự Hot-Reload — sẵn sàng gọi ngay không cần restart server]
```

* **3 loại Skill hỗ trợ tự sinh:**
  1. **Python Tool (`python_tool`):** Tính toán khối lượng/diện tích, xuất báo cáo Excel/PDF, nhắc việc định kỳ, kết nối API phụ trợ.
  2. **SketchUp Ruby Macro (`sketchup_ruby`):** Dựng chi tiết/module nội thất đặc thù mới, thống kê vật liệu/kích thước nhóm trong SketchUp (luôn bọc `begin...rescue` + `model.start_operation`).
  3. **3ds Max `pymxs` Macro (`max_pymxs`):** Tự động đặt/đổi tên camera, kiểm tra missing map, xử lý đèn/vật liệu Corona hàng loạt (luôn bọc `try...catch` + `undo on`).
* **Bảo vệ mã nguồn lõi:** `skill_builder` **chỉ được phép ghi vào `skills/custom/`**, tuyệt đối không chỉnh sửa trực tiếp các file lõi trong `agents/`, `bridges/`, `main.py`.
* **Quản lý vòng đời Skill:** Người dùng dùng lệnh Telegram `/skills` để xem danh sách chức năng đã thêm, xem code, tạm tắt, yêu cầu sửa lại hoặc xóa bỏ bất kỳ lúc nào.

### 5.3. Tự học từ Kho Công trình Đã làm (`Portfolio & Past Projects Learning Engine`)
Hệ thống có khả năng quét kho lưu trữ các công trình bạn đã thực hiện (mỗi công trình là 1 thư mục riêng chứa **CAD + SketchUp `.skp` + 3ds Max `.max` + Ảnh render/thực tế**) để đúc rút **phong cách thẩm mỹ, tiêu chuẩn kích thước thực tế và phương thức làm việc cá nhân** (`agents/portfolio_learner.py`):

* **Cấu trúc gom nhóm thông minh (`Project Case Study`):** Tự nhận diện từng thư mục dự án, ghép trọn bộ `CAD ↔ .skp ↔ .max ↔ Ảnh render` vào cùng 1 hồ sơ công trình; tự lọc bỏ file rác/tạm (`*.skb`, `autoback`, `recover`, `*_old`, `*_copy`) và ưu tiên phiên bản cuối cùng/mới nhất.
* **Chiến lược quét phân tầng 2 bước (nhanh & không cản trở công việc):**
  1. **Tầng 1 — Quét nhanh Ảnh & CAD (dùng ngay):**
     * Chọn ảnh render/thực tế đại diện (tránh ảnh trùng góc) gửi `vision_qa` phân tích bảng màu, cặp vật liệu hay phối, tỷ lệ mảng tường/nan/phào, mood ánh sáng và ngôn ngữ thiết kế theo từng loại phòng.
     * Chuyển file CAD `.dwg → .dxf` qua **ODA File Converter** và chạy `ezdxf` thống kê kích thước thực tế, khoảng hở lối đi, cao độ, quy ước đặt tên layer và cách tổ chức mặt bằng.
  2. **Tầng 2 — Quét sâu `.skp` & `.max` chạy nền (Batch có checkpoint):**
     * Chạy theo hàng đợi có lưu **checkpoint trong SQLite** (cho phép tạm dừng/chạy tiếp hoặc hẹn giờ chạy ban đêm), chỉ mở file `.skp` và `.max` chính của từng công trình:
       * **SketchUp Batch (`bridges/sketchup_plugin/batch_extract.rb`):** Trích xuất kích thước & tỷ lệ chia khoang các Group/Component đồ đóng đo (tủ bếp, tủ áo, kệ TV, vách), cấu trúc Tag/Layer, danh sách Material và Component hay tái sử dụng.
       * **3ds Max Batch (`3dsmaxbatch.exe` + `bridges/max_startup/batch_extract.py`):** Trích xuất cấu hình `CoronaCam` (cao độ đặt cam, FOV, exposure, tone mapping), `CoronaSun` / `CoronaLight`, danh sách vật liệu `CoronaPhysicalMtl` hay dùng, cấu trúc Layer và danh sách model đồ rời tần suất cao.
* **Đầu ra tri thức & Cơ chế phê duyệt (`Personal Design DNA`):**
  1. **Kho tham chiếu Case-Based RAG (`ChromaDB`):** Lưu từng công trình cũ dưới dạng hồ sơ đa phương thức. Khi nhận dự án mới, AI tự tìm 2–3 công trình cũ tương đồng nhất của chính bạn để tham khảo cách chia mặt bằng, chia khoang tủ SketchUp, phối vật liệu và góc camera.
  2. **Báo cáo Hồ sơ Phong cách (`config/personal_style_dna.json`):** Tổng hợp báo cáo phong cách & đề xuất tinh chỉnh `furniture_standards.json` / `user_rules` gửi qua **Telegram** để bạn duyệt/sửa trước khi áp dụng làm quy tắc chính thức.

### 5.4. Dual-Bot Maker–Critic Chạy Liên tục 0đ & Hàng đợi Tự học YouTube/Web (`100/100`)
Mô hình nhóm Telegram 3 thành viên (**Bạn + Bot Maker + Bot Critic**, tên & token cấu hình trong `.env`, VD: `Tino` & `Đồng Đồng`):
* **Backend Debate Coordinator (`agents/debate_engine.py`):** Điều phối vòng lặp chéo giữa 2 AI và đăng công khai từng lượt bằng đúng avatar của từng bot vào nhóm Telegram (vượt qua giới hạn Telegram chặn 2 bot tự đọc tin nhau).
* **Hàng đợi Tự học liên tục (`Study Queue` trong SQLite):** Quản lý bằng `/study_add`, `/study_start`, `/study_pause`, `/study_resume`, `/study_queue`. Tự động lấy phụ đề video YouTube (`youtube-transcript-api`, 0đ) / tài liệu Web, tổng hợp quy trình & xuất **file PDF chuẩn tiếng Việt** (`fpdf2`, 0đ).
* **Rubric cố định 100 điểm & Diff-Only Re-grading (Chống lặp vô hạn):**
  * 5 tiêu chí cố định: Nguồn & trích dẫn (20đ), Nhất quán số kỹ thuật (25đ), Công thái học & vật liệu VN (25đ), Tách bạch Mục mở chờ Sếp chốt (20đ), Trình bày & PDF sạch (10đ).
  * Từ vòng 2 trở đi, Bot Critic **chỉ chấm lại đúng các điểm trừ vòng trước** + kiểm tra không làm lệch các số kỹ thuật cũ cho tới khi đạt **100/100**. Nếu kẹt quá **6 vòng** không tăng điểm, hệ thống tự tạm dừng và hỏi bạn 1 câu chốt để không cãi nhau vô tận.
  * Áp dụng cho cả **Tự học YouTube/Web** và **Phản biện phương án 3D trước khi dựng SketchUp**.
* **Sổ Mục mở chờ Sếp chốt (`Open-Decisions Ledger`):** 2 AI không tự ý khóa các quyết định đặc thù theo xưởng (ván 17/18, hở cánh 2/3, phào...). Khi bạn nhắn chốt trong nhóm (VD: *"Chốt ván 17, hở cánh 3mm, phào 60"*), hệ thống tự động nạp vào `furniture_standards.json` + `user_rules` và lưu PDF vào `memory/standards_docs/`.

---

## 6. CẤU TRÚC THƯ MỤC DỰ ÁN (`E:\Antigravity\5. Trợ lý AI\`)

Đặt mã nguồn trực tiếp trong thư mục dự án của Monorepo (không lồng thêm thư mục con thừa):

```text
5. Trợ lý AI/
├── .gitignore                   # Chặn tuyệt đối .env và memory/sqlite, vector_store, snapshots
├── .env.example                 # Mẫu cấu hình API keys, Telegram Bot Token, đường dẫn thư viện .max, kho công trình & ODA
├── docs/
│   └── spec.md                  # Tài liệu đặc tả kỹ thuật (tệp này)
├── config/
│   ├── models.yaml              # Cấu hình Unified LLM Router (Ollama + OpenAI-compatible Cloud + VRAM)
│   ├── furniture_standards.json # Kho tiêu chuẩn kích thước & công thái học nội thất Việt Nam
│   ├── personal_style_dna.json  # Hồ sơ phong cách, bảng vật liệu & thông số cam/đèn đúc rút từ kho công trình cũ
│   ├── schemas/                 # Pydantic / JSON Schemas (project_brief, spatial_layout, state_diff)
│   └── prompts/                 # System Prompt riêng biệt cho từng Agent
├── agents/
│   ├── llm_router.py            # Lớp gọi LLM thống nhất (OpenAI-compatible + Auto VRAM/Cloud switch)
│   ├── orchestrator.py          # StateGraph điều phối luồng chính (LangGraph) + Procedural Memory
│   ├── skill_builder.py         # Tự sinh, kiểm tra bảo mật & hot-reload Skill mới trong skills/custom/
│   ├── telegram_bot.py          # Giao diện Telegram Bot (lệnh, voice, ảnh mẫu, nút bấm duyệt, /skills, /memory)
│   ├── zalo_watcher.py          # Dịch vụ thu thập tin nhắn Zalo (Forward + Whitelist listener)
│   ├── cad_parser.py            # Chuyển .dwg→.dxf (ODA) + Hybrid ezdxf & Vision Parser
│   ├── asset_indexer.py         # Quét & đánh chỉ mục thư viện model .max + ảnh preview
│   ├── portfolio_learner.py     # Quét kho công trình cũ (CAD + Ảnh + .skp/.max Batch) đúc rút Personal Design DNA
│   ├── standard_critic.py       # Kiểm định công thái học & đề xuất cập nhật tiêu chuẩn
│   ├── coder_3d.py              # Sinh mã Ruby (SketchUp 2023) & pymxs/MAXScript (3ds Max 2023 Corona)
│   └── vision_qa.py             # Đọc ảnh mẫu, kiểm tra hình học & đánh giá ảnh viewport/render
├── skills/                      # Kiến trúc Plugin/Skill rời (Hot-Reload, không sửa code lõi)
│   ├── registry.py              # Bộ nạp, kiểm tra bảo mật tĩnh & đăng ký Skill động vào Orchestrator
│   └── custom/                  # Thư mục chứa các Skill do AI tự tạo (manifest.json + handler + test)
├── bridges/
│   ├── sketchup_plugin/
│   │   ├── ai_bridge.rb         # Ruby HTTP/WebSocket server nhúng vào SketchUp 2023 (port 8081)
│   │   ├── parametric_lib.rb    # Thư viện hàm dựng tham số (tường, trần, tủ bếp/áo, vách, Smart Proxy)
│   │   └── batch_extract.rb     # Script Ruby batch trích xuất kích thước tủ, Tag, Material, Component từ .skp cũ
│   └── max_startup/
│       ├── ai_bridge.py         # Python (pymxs) server nhúng vào 3ds Max 2023 (port 8082, Chaos Corona)
│       ├── batch_extract.py     # Script chạy nền bằng 3dsmaxbatch.exe trích xuất cam/đèn/vật liệu từ .max cũ
│       └── state_diff.ms        # MAXScript trích xuất thông số hình học & vật liệu
├── memory/                      # (Gitignored — dữ liệu riêng tư cục bộ)
│   ├── sqlite/
│   │   └── ops_tasks.db         # Lưu trữ lịch hẹn, nhắc việc, trạng thái dự án, index thư viện .max
│   ├── vector_store/            # ChromaDB lưu State Diff, ghi chú kỹ thuật & embedding thư viện .max
│   └── snapshots/               # Lưu trữ JSON state trước/sau khi người dùng chỉnh sửa
├── tests/
│   ├── test_3d_primitives.py    # Kiểm thử cầu nối SketchUp 2023 & 3ds Max 2023
│   └── test_cad_parser.py       # Kiểm thử đọc file .dxf và xuất Spatial Layout JSON
├── requirements.txt             # Python 3.11/3.12 (langgraph, fastapi, python-telegram-bot, ezdxf, chromadb, pydantic...)
└── main.py                      # Điểm khởi chạy FastAPI Server + Telegram Bot + Scheduler
```

---

## 7. QUY TẮC PHÁT TRIỂN & BẢO MẬT

1. **Strict Structured Outputs:** Mọi giao tiếp dữ liệu giữa các Agent bắt buộc phải validate thông qua **Pydantic v2** schemas (`ProjectBrief`, `SpatialLayout`, `StandardAuditResult`, `SceneStateDiff`, `SkillManifest`).
2. **Safe 3D Execution:** Mọi đoạn mã Ruby hoặc MAXScript/`pymxs` sinh ra bắt buộc bọc trong `begin...rescue` (Ruby) hoặc `try...catch` (MAXScript/Python) và gom vào **một thao tác Undo duy nhất** (`model.start_operation` trong SketchUp / `undo on` trong 3ds Max) để người dùng `Ctrl+Z` an toàn.
3. **Unit Consistency:** Toàn bộ hệ thống thống nhất đơn vị tính toán nội bộ là **Milimet (`mm`)**. Các cầu nối SketchUp và 3ds Max tự động quy đổi đơn vị hệ thống (`Units.SystemType`) trước khi dựng khối.
4. **Asynchronous Architecture:** Sử dụng `asyncio` cho Telegram Bot, FastAPI, LLM Router, Zalo listener và giao tiếp HTTP/WebSocket với phần mềm 3D.
5. **Safe Self-Extension:** `skill_builder` chỉ được ghi vào `skills/custom/`, bắt buộc qua bước quét bảo mật tĩnh (chặn truy cập `.env`, xóa file hệ thống, lệnh shell tùy ý), chạy test mẫu và chờ người dùng bấm `[✅ Kích hoạt]` trên Telegram trước khi hot-reload.
6. **Security & Git Hygiene (theo `AGENTS.md`):** Tuyệt đối không commit `.env`, API keys, Telegram Bot Token, session Zalo hay dữ liệu dự án trong `memory/`. Chỉ commit mã nguồn, `.env.example`, `config/furniture_standards.json` và tài liệu.

---

## 8. LỘ TRÌNH TRIỂN KHAI CUỐN CHIẾU (IMPLEMENTATION ROADMAP)

* **Giai đoạn 1: Nền tảng Hybrid & Cầu nối 3D (SketchUp 2023 + 3ds Max 2023)**
  * Cài đặt môi trường Python 3.11/3.12, tạo cấu trúc dự án, `.gitignore`, `.env.example`, `config/models.yaml` (Unified OpenAI-compatible + Auto VRAM/Cloud switch) và `config/furniture_standards.json` (chuẩn nội thất Việt Nam).
  * Xây dựng và kiểm thử `ai_bridge.rb` (SketchUp 2023, port `8081`) và `ai_bridge.py` (3ds Max 2023, port `8082`) nhận lệnh từ Python dựng khối chuẩn `mm`, đọc Selection và hỗ trợ `Ctrl+Z` an toàn.
  * Kết nối khung `main.py` + `telegram_bot.py` cơ bản để gửi lệnh test trực tiếp từ Telegram xuống SketchUp/3ds Max.
* **Giai đoạn 2: CAD/Massing + Ảnh mẫu → SketchUp, Standard Critic & Self-Evolving Core**
  * Xây dựng `cad_parser.py` (ODA `.dwg→.dxf` + `ezdxf` + `vision_qa` Hybrid) và chế độ đọc khối thô đang chọn trong SketchUp.
  * Xây dựng `standard_critic.py` + luồng **Blueprint Confirmation** (xuất sơ đồ 2D đánh số + bảng quy cách + nút bấm duyệt qua Telegram).
  * Phát triển `parametric_lib.rb` (tường/trần/cửa, tủ bếp, tủ áo, kệ TV, vách ốp + Smart Proxy gắn metadata & Tag/Material chuẩn).
  * Kích hoạt **Bộ nhớ Quy tắc hội thoại (`/memory`)** và **Skill Builder + Registry (`skills/custom/`, `/skills`)** với bước kiểm tra bảo mật + duyệt 1-chạm qua Telegram.
* **Giai đoạn 3: 3ds Max Chaos Corona Auto-Assembly, Asset Indexer, Portfolio Learner (Tầng 1) & Zalo/Voice**
  * Xây dựng `asset_indexer.py` quét thư viện `.max` & ảnh preview cục bộ; hoàn thiện chức năng **Auto-Replace Smart Proxy** + gán vật liệu/đèn/camera **Chaos Corona** trong `ai_bridge.py`.
  * Xây dựng `portfolio_learner.py` **Tầng 1** (quét nhanh Ảnh render + File CAD kho công trình cũ → lưu Case Study vào ChromaDB & xuất báo cáo `personal_style_dna.json` duyệt qua Telegram).
  * Triển khai `zalo_watcher.py` (chế độ Forward qua Telegram + tùy chọn Whitelist listener) phân loại 3 luồng (`TASK`, `NOTE`, `DESIGN_BRIEF`) và tích hợp `Whisper` xử lý voice note.
* **Giai đoạn 4: Vòng lặp Vision QA, Portfolio Learner (Tầng 2 `.skp` & `.max` Batch) & Tự học State Diff**
  * Hoàn thiện `batch_extract.rb` (SketchUp 2023) và `batch_extract.py` (`3dsmaxbatch.exe`) chạy nền có checkpoint SQLite để học quy cách chia khoang tủ/Tag/Component từ `.skp` cũ và thông số CoronaCam/Light/Material từ `.max` cũ.
  * Hoàn thiện chụp viewport đa góc gửi `vision_qa` tự kiểm tra va chạm/tỷ lệ/ánh sáng (tối đa 3 vòng tự sửa) và báo cáo ảnh về Telegram.
  * Kích hoạt `state_diff.ms` lưu lịch sử sửa bài vào `ChromaDB` và đề xuất cập nhật `furniture_standards.json` động qua Telegram.
