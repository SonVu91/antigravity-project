# TÀI LIỆU ĐẶC TẢ KỸ THUẬT GỐC (MASTER TECHNICAL SPECIFICATION)

## Hệ thống Trợ lý AI Đa Tác nhân & Tự động hóa Nội thất 3D (LAN Cloud 24/24 + PC Worker MỘC–MAI)

> **Phiên bản tài liệu:** `v3.0-Final` (Single Source of Truth cho mọi phiên phát triển kế tiếp)  
> **Ngày chốt:** 16/12/2026  
> **Kho mã nguồn:** `E:\Antigravity\5. Trợ lý AI\` (`https://github.com/SonVu91/antigravity-project`)  
> **Production Control Plane:** `https://lan-cloud-orchestrator.vercel.app`  
> **Trạng thái kiến trúc chính thức:** **LAN Cloud 24/24 (Vercel + Neon Postgres)** kết hợp **Outbound PC Worker (`RUN_MODE=worker`)** trên 2 máy trạm `PC-CONG-TY` & `PC-O-NHA`.

---

## QUY ƯỚC CHỐT KIẾN TRÚC GỐC (ARCHITECTURAL DECISIONS RECORD)

Các quyết định kỹ thuật sau được chốt làm **quy chuẩn bất biến** cho các phiên bản tiếp theo:
1. **Mô hình vận hành duy nhất:** `LAN Cloud 24/24` + `RUN_MODE=worker` (Outbound HTTPS, tắt Telegram polling trên PC → xóa sổ hoàn toàn lỗi `409 Conflict` và không cần `/stop_bot`).
2. **Kênh Zalo chính thức:** Chrome/Edge Extension (`zalo_extension/`) + Android MacroDroid (`docs/ZALO_ANDROID_SETUP.md`) làm 2 kênh đọc tin chỉ đọc chính; `ZaloFolderWatcher` (`agents/skp_learner.py`) chỉ đảm nhiệm gom & lưu trữ file khách gửi tải về PC.
3. **Chuẩn sản xuất CNC gốc (Single Source of Truth):** Lấy `config/furniture_standards.json` làm chuẩn: **Ván thùng `17mm`**, **ván cánh Melamine `17mm` / Acrylic–Laminate `18mm`**, **hậu `9mm` lồng rãnh lùi `10mm`**, **khe hở cánh `2mm`** (trừ khỏi phủ bì), **chỉ dán cạnh `1mm` (trừ `2mm`/chiều) & `2mm` (trừ `4mm`/chiều)**, **khoảng cách chi tiết Nesting `≥ 10mm`** (dao `6–8mm`), sai số cộng dồn `≤ 1.0mm`.
4. **Phân tách rõ Hiện tại vs Mục tiêu 16GB VRAM:**
   - *Đang chạy thực tế:* Free-Tier Cloud Pool (Gemini / Groq / OpenRouter) + Groq Whisper (`whisper-large-v3-turbo`) + Local Ollama (`:11434`, tự bật khi `VRAM ≥ 12GB`).
   - *Phase nâng cấp GPU 16GB VRAM:* Bổ sung hỗ trợ LM Studio (`:1234`, OpenAI-compatible) và Local Whisper (`faster-whisper`).
5. **Thành phần Legacy / Deprecated (không phát triển mới):** `RUN_MODE=local` polling, lệnh `/stop_bot`, `worker/zalo_pc_listener.py` (Zalo PC `26.12.10` khóa Accessibility Tree), `agents/zalo_watcher.py` Mode 2 listener, `ChromaDB`, `Playwright`/`zca-js`, `ODA File Converter`, và các provider đã ngừng free (`Cerebras`, `Mistral`, `SambaNova`).

---

## 1. TỔNG QUAN KIẾN TRÚC & LUỒNG DỮ LIỆU (ARCHITECTURE & DATA FLOW)

### 1.1. Sơ đồ Kiến trúc Tổng thể

```mermaid
flowchart TB
  subgraph UserLayer["Tầng Người dùng (24/24 Mobile & Desktop)"]
    TG["Telegram App<br/>(Chat riêng LAN & Nhóm 3 Bot)"]
    CloudUI["Web Dashboard Cloud<br/>(Next.js + HMAC Cookie)"]
    LocalUI["Local Control Panel<br/>(http://127.0.0.1:8000/ui)"]
  end

  subgraph CloudPlane["Cloud Control Plane — Vercel Fluid Compute (maxDuration=300s)"]
    WH["/api/telegram/webhook<br/>(waitUntil async)"]
    Brain["cloud/src/lib/agent/brain.ts<br/>(Tier 0 + Guards A/B/D/E + Multi-action)"]
    Policy["cloud/src/lib/agent/policy.ts<br/>(SAFE_AUTO / CONFIRM_REQUIRED / FORBIDDEN)"]
    CloudRouter["cloud/src/lib/llm/router.ts<br/>(Circuit Breaker + 5-Tier Pool)"]
    ZaloAPI["/api/zalo/ingest<br/>(Privacy Filter + Context Summarizer)"]
    WorkerAPI["/api/worker/{heartbeat,poll,complete,index-sync}"]
    Sched["Vercel Schedules + Upstash QStash<br/>(/api/schedules/{reminders,daily-brief,zalo-digest})"]
    Neon[("Neon Postgres (12 bảng)<br/>workers, jobs, tasks, memory_rules,<br/>conversation_turns, zalo_messages, ...")]
  end

  subgraph ZaloSources["Kênh Thu thập Zalo Read-Only"]
    Ext["Chrome/Edge Extension v1.2.0<br/>(zalo_extension/content.js)"]
    Android["Android MacroDroid<br/>(Notification Forwarder)"]
  end

  subgraph PCStation["Máy trạm Windows (PC-CONG-TY & PC-O-NHA) — RUN_MODE=worker"]
    Worker["worker/cloud_worker.py<br/>(Heartbeat 30s, Poll 6s, Self-Healing 3 vòng)"]
    Orch["agents/orchestrator.py + agents/template_trainer.py<br/>(MỘC Maker • MAI Critic • LAN Gatekeeper)"]
    PyRouter["agents/llm_router.py<br/>(Free Pool / Local Ollama :11434 / Groq Whisper)"]
    SQLite[("SQLite ops_tasks.db (16 bảng)<br/>+ USER.md / MEMORY.md / PDF")]
    FolderWatch["ZaloFolderWatcher<br/>(D:\\Zalo_Received -> D:\\Zalo_Archive)"]
    Bridges["agents/bridge_client.py<br/>(X-Bridge-Token)"]
    SU["SketchUp 2023 :8081<br/>(ai_bridge.rb)"]
    Max["3ds Max 2021-2026 :8082<br/>(ai_bridge.py + Corona)"]
    ACAD["AutoCAD 2022 COM<br/>(autocad_bridge.py)"]
  end

  subgraph GDrive["Google Drive Sync (G:\\My Drive\\Antigravity_AI_Memory)"]
    EncFile[".private_worker_handoff.enc<br/>(AES-256-GCM + PBKDF2 200k)"]
    MemSync["sqlite/ops_tasks.db + standards_docs/*.pdf<br/>+ USER.md + MEMORY.md"]
  end

  TG <-->|"HTTPS Webhook / SendMessage"| WH
  CloudUI <-->|"HTTPS JSON"| Neon
  WH --> Brain
  Brain --> Policy
  Brain --> CloudRouter
  Brain <--> Neon
  Sched --> Neon
  Ext -->|"Bearer ZALO_INGEST_TOKEN"| ZaloAPI
  Android -->|"Bearer ZALO_INGEST_TOKEN"| ZaloAPI
  ZaloAPI --> Neon

  Worker <-->|"Outbound HTTPS + Bearer WORKER_AUTH_TOKEN"| WorkerAPI
  WorkerAPI <--> Neon
  Worker --> Orch
  LocalUI <--> Orch
  Orch --> PyRouter
  Orch <--> SQLite
  FolderWatch --> SQLite
  Orch --> Bridges
  Bridges --> SU
  Bridges --> Max
  Bridges --> ACAD

  EncFile -.->|"sync_home_worker.ps1<br/>giải mã RAM -> .env"| Worker
  MemSync <-->|"MEMORY_DIR"| SQLite
```

### 1.2. Các Luồng Dữ liệu Cốt lõi (End-to-End Data Flows)

#### Luồng 1: Tin nhắn Telegram → LAN Cloud → PC Worker → Báo cáo nhóm
```mermaid
sequenceDiagram
  autonumber
  participant Boss as Anh Sơn (Telegram)
  participant Cloud as LAN Cloud (Vercel)
  participant DB as Neon Postgres
  participant PC as PC Worker (PC-CONG-TY / PC-O-NHA)
  participant App3D as SketchUp / 3ds Max / AutoCAD

  Boss->>Cloud: Nhắn text / voice / ảnh / tài liệu qua Webhook
  Cloud->>DB: Chống trùng update_id (processed_updates)
  alt Lệnh 0-token (/status, /tasks, /files, /zalo...) hoặc Guard A/B
    Cloud->>DB: Truy vấn trực tiếp (workers, jobs, tasks, zalo_messages)
    Cloud-->>Boss: Trả lời tức thì (0 token LLM)
  else Hội thoại tự nhiên / Yêu cầu công việc
    Cloud->>Cloud: extractContextKeywords() + nạp 12 lượt chat + Rolling Summary
    Cloud->>Cloud: LLM Router (Smart/Fast) -> parsePlannedAction()
    alt action == queue_pc_job
      Cloud->>Cloud: Guard E (isPureDiscussionQuery) + evaluateJobPolicy()
      alt FORBIDDEN
        Cloud-->>Boss: Giữ nguyên reply + nối khung cảnh báo matchedRule (KHÔNG tạo job)
      else CONFIRM_REQUIRED
        Cloud->>DB: Tạo job status=WAITING_APPROVAL
        Cloud-->>Boss: Gửi nút [✅ Duyệt đẩy xuống PC] / [❌ Hủy]
        Boss->>Cloud: Bấm [✅ Duyệt] (callback approve_job:<id>)
        Cloud->>DB: Chuyển status=QUEUED
      else SAFE_AUTO
        Cloud->>DB: Tạo job status=QUEUED
      end
    end
  end

  loop Mỗi 6 giây (Outbound HTTPS)
    PC->>Cloud: POST /api/worker/poll (FOR UPDATE SKIP LOCKED + lease 300s)
  end
  Cloud-->>PC: Trả job đã khóa lease
  PC->>App3D: Thực thi lệnh + Self-Healing tối đa 3 vòng
  App3D-->>PC: Kết quả hình học / ảnh viewport / PDF / BOM
  PC->>Cloud: POST /api/worker/complete (ok, summary, result, senderRole)
  Cloud->>DB: Cập nhật job=DONE/FAILED + audit_logs
  Cloud-->>Boss: Gửi kết quả lên Telegram bằng avatar MỘC / MAI / LAN
```

#### Luồng 2: Thu thập Zalo Chỉ đọc (Read-Only) → Lọc Bảo mật → AI Tổng hợp
1. **Kênh 1 (Desktop Real-time + History Backfill):** `zalo_extension/content.js` theo dõi DOM trên `https://chat.zalo.me` bằng `MutationObserver` + sự kiện `scroll` (debounce `600ms`), áp dụng Strict Whitelist (`3s, 3s decor`), tách tên người gửi, nhận diện `isFromMe` (`Anh Sơn (Bạn)`) và `replyToMe` (trích dẫn tin của anh).
2. **Kênh 2 (Mobile 24/24 khi tắt PC):** MacroDroid bắt notification từ ứng dụng Zalo, gửi `POST /api/zalo/ingest` với `source: "android"`.
3. **Cổng `/api/zalo/ingest` (0-token Filter Layer):**
   - Kiểm tra `Authorization: Bearer <ZALO_INGEST_TOKEN>`.
   - `evaluateZaloPrivacyAndNoise()` (`cloud/src/lib/zalo/filter.ts`) loại bỏ ngay: OTP/mã xác thực, biến động số dư ngân hàng, mật khẩu/seed phrase, quảng cáo, tin trong `zalo_blacklist`, tin xã giao ngắn (`ok`, `dạ`, `[sticker]`, ...).
   - Chống trùng bằng `dedupHash` (SHA-256 trong cửa sổ thời gian).
   - Bộ lọc liên quan đến sếp (`ZALO_BOSS_ALIASES`, chống nhầm từ *"sơn tường / sơn PU / sơn bả / sơn inchem"*): giữ tin gọi anh Sơn, nhắc cả nhóm (`@All`, `mọi người`, `team`), reply tin của anh, hoặc nằm trong cửa sổ **30 phút** quanh tin anh nhắn (kèm 3 tin ngữ cảnh trước đó).
4. **Tổng hợp Ngữ cảnh (`cloud/src/lib/zalo/summarizer.ts`):**
   - Tin khẩn (`URGENT`) báo ngay kèm nút `[✅ Xong]` / `[🗑️ Bỏ qua]`.
   - Chế độ `history_backfill` và lịch `07:00` / `13:00` (`cloud/vercel.json`) dùng 1 lượt AI đọc liền mạch toàn bộ hội thoại theo thời gian, tách rõ `action_items` và `design_notes` theo định dạng `[Giờ] Người gửi (Nhóm): Nội dung`.
5. **Gom file Zalo cục bộ (tách biệt với luồng đọc tin):** `ZaloFolderWatcher` (`agents/skp_learner.py`) quét `ZALO_RECEIVED_DIR` (`D:\Zalo_Received`) mỗi 15 giây, bỏ qua file tạm/cache, chống trùng SHA-256, copy vào `D:\Zalo_Archive\YYYY-MM\<category>\` (`skp`, `cad`, `max3d`, `pdf`, `images`, `office`, `archives`, `other`) và tự ghi nhận `.skp` vào `skp_catalog`.

#### Luồng 3: Đồng bộ Đa máy Công ty ↔ Ở nhà qua Google Drive
1. Trên `PC-CONG-TY`: chạy `scripts/handoff_crypto.py encrypt` để mã hóa các biến bí mật thành `G:\My Drive\Antigravity_AI_Memory\.private_worker_handoff.enc` (AES-256-GCM) và xóa mọi bản `.env` plaintext trên Drive.
2. Dữ liệu tri thức cục bộ (`ops_tasks.db`, `standards_docs/*.pdf`, `USER.md`, `MEMORY.md`) nằm trực tiếp trong `MEMORY_DIR=G:\My Drive\Antigravity_AI_Memory` được Google Drive đồng bộ tự động.
3. Trên `PC-O-NHA`: chạy 1 lệnh `scripts/sync_home_worker.ps1 -MachineName "PC-O-NHA"` → tự `git pull --rebase origin main` → tìm Drive → hỏi mật khẩu Dashboard để giải mã `.enc` **chỉ trong RAM** → chạy `setup_machine.ps1` cài `.venv` & Bridge loaders → xuất `.env` cục bộ (`RUN_MODE=worker`) → bắn heartbeat kiểm thử `LIVE_HEARTBEAT=True`.

#### Luồng 4: Pipeline Tự động hóa 3D (CAD / Massing → Mẫu 2 → Mẫu 1 → SketchUp → 3ds Max Corona)
1. **Đầu vào:** File `.dwg`/`.dxf` (đọc qua AutoCAD 2022 `accoreconsole.exe` + `ezdxf`) HOẶC `Selection` khối thô trong SketchUp (`ai_bridge.rb`) + yêu cầu text/voice/ảnh mẫu.
2. **Bước 1 — Thảo luận Mẫu 2 (`v1 → v2 → v3`):** `DesignSessionManager` (`agents/template_trainer.py`) giữ trạng thái phiên trong `design_sessions`, xuất sơ đồ phân khu màu pastel đánh số `1..N` + bảng phụ kiện + mục mở để anh chỉnh sửa tự nhiên từng khoang.
3. **Bước 2 — Chốt Mẫu 1 & Cutlist:** Khi anh duyệt, tự xuất Bản vẽ Bổ Kỹ thuật 4 hình chiếu (Mặt đứng, Mặt cắt A-A, Mặt cắt B-B, Mặt bằng thẳng hàng 1:1) bằng SVG/HTML → Edge/Chrome headless (PNG 2x + PDF Vector), kèm BOM/Cutlist CSV (`agents/bom_cutlist.py` + `config/pricing_config.json`) và nút `[✅ Chốt & Dựng SketchUp 3D]`.
4. **Bước 3 — Dựng SketchUp & Tự sửa 5 vòng:** `ai_bridge.rb` (`:8081`) dựng kiến trúc & tủ đóng đo tham số (`parametric_lib.rb`) cùng đồ rời dạng Smart Proxy (`PROXY__<category>__<style>__<WxDxH>`), bọc trong 1-step `Ctrl+Z` (`model.start_operation`). Sau đó `run_visual_self_correction_loop(..., max_iterations=5)` (`agents/vision_qa.py`) chụp 2 góc nhìn (`perspective`, `front_elevation`), chạy AABB collision/floating check + Vision QA và tự điều chỉnh tọa độ nếu phát hiện va chạm/lơ lửng.
5. **Bước 4 — Hoàn thiện 3ds Max Corona:** `ai_bridge.py` (`:8082`) chạy `ThreadingHTTPServer` + `PySide6/PySide2 QTimer` (Main Thread), quy đổi đơn vị `mm`, import từ SketchUp, tự động thay thế Smart Proxy bằng model `.max` từ `asset_library` (`agents/asset_indexer.py`), ánh xạ vật liệu `MAT_*` → `CoronaPhysicalMtl` (fallback `CoronaLegacyMtl`/`CoronaMtl`) & `CoronaCam`, và trích xuất `State Diff` (`state_diff.ms`) sau khi anh chỉnh sửa thủ công.

---

## 2. ĐẶC TẢ CHI TIẾT TÍNH NĂNG, TÁC NHÂN AI & PHÂN BỔ MODEL

### 2.1. Ma trận Tác nhân AI (Multi-Agent Roles)

| Tác nhân | Nơi chạy | Đầu vào (Input) | Xử lý cốt lõi (Processing) | Đầu ra (Output) |
| :--- | :--- | :--- | :--- | :--- |
| **LAN Cloud** (`brain.ts`) | Vercel (24/24) | Telegram Webhook (text/voice/ảnh/file), Neon DB state (`workers`, `jobs`, `tasks`, `memory_rules`, `zalo_messages`, `project_files_index`) | Tier 0 command → Guard A/B → `extractContextKeywords` → 12 turns + Rolling Summary → `parsePlannedAction` → Multi-action (`task` + `rule`) → Guard E (`isPureDiscussionQuery`) + Policy (`FORBIDDEN` / `CONFIRM_REQUIRED` / `SAFE_AUTO`) | JSON `PlannedAction`, tin nhắn Telegram ngắn `<1200` ký tự, nút duyệt `approve_job`/`cancel_job`/`done_task`/`dismiss_task`, QStash reminder |
| **MỘC (Maker)** (`orchestrator.py`, `shop_drawing.py`, `coder_3d.py`) | PC Worker | Yêu cầu kỹ thuật, CAD `.dwg`/`.dxf`, Selection SketchUp, `golden_templates`, `procedural_playbooks`, `USER.md`/`MEMORY.md` | Phân làn `execution_policy.py` (`fast_ops` ≤ 900 ký tự vs `heavy_cnc` full context), dựng `ShopDrawingSpec`, xuất Mẫu 2 / Mẫu 1 (PNG + PDF Vector), sinh BOM CSV, sinh payload dựng 3D SketchUp/3ds Max | Bản vẽ 2D/4 hình chiếu, Cutlist CSV, Ruby/pymxs payload, báo cáo kỹ thuật `<1500` ký tự |
| **MAI (Critic 2 lớp)** (`cnc_auditor.py`, `standard_critic.py`, `vision_qa.py`) | PC Worker | `MakerDraft`, `ShopDrawingSpec`, ảnh render Mẫu 1, ảnh viewport 3D, `furniture_standards.json` | Lớp 1: Kiểm toán toán học cộng dồn (`audit_cabinet_stackup`, dung sai `≤ 1.0mm`), kiểm tra 4 cổng sản xuất CNC & `validate_cnc_parameter_sanity`. Lớp 2: Vision QA so khớp trực tiếp ảnh vẽ/viewport với ảnh mẫu & AABB collision/floating check | `MaiVisualReview` / `VisionQAReport` (điểm `/100`, `cnc_issues`, `visual_issues`, `fix_instructions`, giữ nguyên `open_decisions`) |
| **LAN Gatekeeper** (`template_trainer.py`, `debate_engine.py`) | PC Worker | Kết quả của MỘC + nhận xét của MAI | Ép tối thiểu `≥ 2` vòng rà soát; kiểm tra chéo các lỗi MAI bỏ sót (`missed_by_mai`), phản hồi ngược cho cả MỘC & MAI; chỉ phê duyệt khi hoàn thiện | `LanGateReview`, đúc kết `GoldenLessons` (`golden_templates` + `procedural_playbooks` + `.md`/PDF) trình anh duyệt khóa |
| **Skill Builder** (`skill_builder.py`, `skills/registry.py`) | PC Worker (`sandbox_skill`) | Yêu cầu thêm tính năng mới | Sinh code `python_tool` / `sketchup_ruby` / `max_pymxs` trong `skills/custom/<name>/`, chạy quét bảo mật tĩnh AST/Regex (`scan_skill_security`) | `SkillManifest` chờ duyệt 1 chạm trên Telegram → hot-reload không sửa code lõi |

### 2.2. Cơ chế Tự học & Đánh giá Tiêu chuẩn Nội thất (Self-Learning & Quality Gates)

1. **4 Cổng Khóa Cứng CNC (`agents/cnc_auditor.py`, `agents/debate_engine.py`):**
   - *Cổng 1:* Cấm tuyệt đối chấm `100/100` ở vòng 1 (bắt buộc ít nhất 1 vòng phản biện thực chất; từ vòng 2 dùng Diff-Only Re-grading, trần tối đa 6 vòng).
   - *Cổng 2:* Tài liệu bắt buộc `≥ 3` mục kỹ thuật (`≥ 250` ký tự tổng), đơn vị `mm`, gắn nhãn nguồn gốc `[ĐÃ CHỐT]` / `[NGUỒN]` / `[MỤC MỞ]` và giữ ít nhất 1 mục trong `open_decisions` (không tự ý khóa thông số xưởng).
   - *Cổng 3:* Kiểm toán cộng dồn kích thước `≤ 1.0mm`, cấm cánh mở rộng `> 600mm` (nguy cơ xệ bản lề), kiểm tra sâu lọt lòng tủ áo `≥ 520mm` & tủ bếp `≥ 500mm`, kiểm tra `validate_cnc_parameter_sanity` (chặn lỗi nuốt dấu kiểu `23mm` thay vì `2-3mm`).
   - *Cổng 4:* Dựng thử mẫu vào SketchUp 2023 + chụp viewport xác thực.
2. **Học 5 Kiểu mẫu Gốc (Category Registry — `agents/category_specs.py`):**
   - Chuỗi mặc định: `kitchen_cabinet` (chữ `I`, `L`, `U`, `L_island`) → `wardrobe` → `tv_console` → `wall_panel` → `study_desk`.
   - `run_lan_autopilot_tick` tự luyện nối tiếp hàng đợi, đẩy từng mẫu đạt chuẩn vào danh sách chờ duyệt khóa 1 chạm.
3. **Đúc kết Kinh nghiệm 0 Token (`agents/playbook_distiller.py`, `memory/core_markdown.py`):**
   - Các ca đạt `100/100` được rút trích tất định (0 token LLM) thành `procedural_playbooks` để tái sử dụng.
   - Sở thích mềm của anh tự lưu vào `USER.md`; mọi thay đổi quy chuẩn CNC ghi dấu `[CHỜ DUYỆT]` vào `MEMORY.md` kèm nút duyệt Telegram.
4. **Học Kho Công trình Thật (`agents/portfolio_learner.py`, `agents/skp_learner.py`):**
   - Lập chỉ mục nhanh `.skp` trong `PORTFOLIO_ARCHIVE_DIR` (`D:\2026`, `< 2s`, không mở SketchUp) vào `skp_catalog`, trích xuất `.dwg` qua `accoreconsole.exe` + `ezdxf`, đọc `.max` tốc độ cao (`~50ms`) qua `olefile` (fallback `3dsmaxbatch.exe -dm on -safescene off`), đồng bộ metadata (`project_files_index`) và `learning_summary` lên Cloud.

### 2.3. Cấu hình Phân bổ Model AI: Thực tế Hiện tại vs Mục tiêu GPU 16GB VRAM

#### A. Trạng thái Đang chạy Thực tế (Máy trạm hiện tại: Xeon 14C/28T, 64GB RAM, GTX 1060 3GB)
Do `VRAM (3GB) < VRAM_MIN_LOCAL_GB (12GB)`, `agents/llm_router.py` tự động định tuyến sang **Free-Tier Cloud Pool (0 đồng)** để giữ 100% CPU/RAM/VRAM cho SketchUp & Chaos Corona:
- **Cloud Control Plane (`cloud/src/lib/llm/router.ts`):**
  - *Tier 0:* Lệnh 0-token (`/status`, `/pc`, `/tasks`, `/memory`, `/jobs`, `/files`, `/zalo`, `/zalo_mute`) & Guard A/B.
  - *Tier 1 (Gemini AI Studio Free):* `gemini-3-flash-preview` (Smart/Vision) & `gemini-3.1-flash-lite` (Lite/Fast — chỉ bật `preferFast` cho câu chào ngắn `≤ 40` ký tự không có dấu `?`).
  - *Tier 2 (Groq Free):* `openai/gpt-oss-120b` (Smart), `openai/gpt-oss-20b` (Fast), `whisper-large-v3-turbo` (Voice Note tiếng Việt).
  - *Tier 3 (OpenRouter Free):* `openrouter/free` *(loại bỏ Cerebras/Mistral ở bản dọn code P1)*.
  - *Tier 4–5:* Optional Paid Fallback (`PAID_FALLBACK_API_KEY`) + Deterministic Fallback (không bao giờ im lặng).
  - *Circuit Breaker:* Cooldown `10 phút` cho `429`, `60 phút` cho `401/403/404`, `2 phút` cho `5xx/408`, lưu bền vững trong bảng `provider_health` của Neon Postgres.
- **PC Worker (`agents/llm_router.py`):**
  - Xoay vòng 3 bể miễn phí: `groq_free` (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`), `gemini_free` (`gemini-3-flash-preview` / `gemini-3.1-flash-lite`), `openrouter_free` (`openrouter/free`), cộng slot `supervisor` (`gemini-3.1-pro-preview` hoặc paid key riêng).
  - *Local Ollama (đã cài sẵn code kích hoạt tự động):* Sẵn sàng chạy ngay khi chạy trên máy `≥ 12GB VRAM` và `http://127.0.0.1:11434/api/tags` phản hồi `200`, với `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=2m`, tự hạ cấp sang Cloud/Fast khi `nvidia-smi` báo VRAM sử dụng `> 85%` (lúc đang render Chaos Corona).

#### B. Cấu hình Mục tiêu Nâng cấp cho Máy trạm GPU 16GB VRAM (Phase tiếp theo)
Khi nâng cấp GPU lên **16GB VRAM** (VD: RTX 4060 Ti 16GB / RTX 4070 Ti Super / RTX 5070 Ti), hệ thống hỗ trợ mô hình **Local-First (0đ không giới hạn rate limit)** với 3 thành phần:

| Vai trò Agent | Backend hiện có (Ollama `:11434`) | Backend nâng cấp (LM Studio `:1234`) | Quant & VRAM ước tính | Cơ chế Guardrail khi Render Corona |
| :--- | :--- | :--- | :--- | :--- |
| `orchestrator`, `standard_critic`, `supervisor` | `gemma3:12b` (hoặc `gemma4:12b`) | GGUF `Q4_K_M` qua `http://127.0.0.1:1234/v1` | ~8.5–10 GB | VRAM > 85% → chuyển Cloud Free Pool |
| `coder_3d`, `skill_builder` | `qwen2.5-coder:14b` | `Qwen2.5-Coder-14B-Instruct-Q4_K_M` | ~9.5–11 GB | Chỉ nạp 1 model tại 1 thời điểm (`MAX_LOADED=1`) |
| `vision_qa` | `qwen2.5vl:7b` | `Qwen2.5-VL-7B-Instruct-Q4_K_M` | ~6.0–7.5 GB | Nén ảnh đầu vào `≤ 1024px` |
| `zalo_watcher`, `fast_guardrail` | `qwen2.5:7b` / `qwen2.5:3b` | `Qwen2.5-7B` / `3B` `Q4_K_M` | ~2.5–5.0 GB | Giữ chạy nhanh cho tác vụ nhẹ |
| `voice_transcriber` | Hiện tại: **Groq Whisper API** (`whisper-large-v3-turbo`) | Phase tiếp theo: **`faster-whisper` (`large-v3-turbo`, `int8`/`float16`)** chạy cục bộ khi mất mạng hoặc chạy offline | ~1.5–3.0 GB (hoặc CPU Xeon 28T `int8`) | Tự fallback sang Groq Whisper khi GPU bận render |

> **Thiết kế tích hợp LM Studio (Phase tiếp theo):** Hợp nhất cấu hình `LOCAL_LLM_PROVIDER=ollama|lmstudio` và `LOCAL_LLM_BASE_URL` (mặc định Ollama `http://127.0.0.1:11434/v1`, LM Studio `http://127.0.0.1:1234/v1`), thêm hàm probe `/v1/models` song song với `/api/tags` trong `agents/llm_router.py`.

---

## 3. GIẢI PHÁP BẢO MẬT, MÃ HÓA & VẬN HÀNH NGOẠI TUYẾN

### 3.1. Ma trận Bảo vệ Token & Xác thực Đa tầng

| Kênh / Tài nguyên | Cơ chế bảo mật thực tế | Tệp thực thi | Nguyên tắc |
| :--- | :--- | :--- | :--- |
| **Telegram User/Group** | Kiểm tra whitelist `TELEGRAM_ALLOWED_USER_IDS` | `cloud/src/lib/telegram/client.ts` (L61), `agents/telegram_bot.py` | **Fail-closed:** Rỗng = chặn 100% |
| **Telegram Webhook** | Header `X-Telegram-Bot-Api-Secret-Token` so sánh `timingSafeEqual` với `TELEGRAM_WEBHOOK_SECRET` | `cloud/src/lib/telegram/client.ts` (L76) | *Bắt buộc siết fail-closed trên production (P1)* |
| **PC Worker ↔ Cloud** | Outbound HTTPS + `Authorization: Bearer <token>` hỗ trợ token riêng từng máy (`PC-CONG-TY:s1,PC-O-NHA:s2`), so sánh `timingSafeEqual` | `cloud/src/lib/worker/auth.ts`, `worker/cloud_worker.py` | **Fail-closed**, không mở bất kỳ inbound port nào trên PC |
| **Zalo Ingest API** | `Authorization: Bearer <ZALO_INGEST_TOKEN>` + CORS chặt + bộ lọc nhạy cảm 0-token | `cloud/src/app/api/zalo/ingest/route.ts`, `cloud/src/lib/zalo/filter.ts` | Chặn tuyệt đối OTP, ngân hàng, mật khẩu, seed phrase trước khi lưu DB |
| **Cloud Web Dashboard** | Đăng nhập bằng `DASHBOARD_PASSWORD` (`timingSafeEqual`), phát hành cookie `HttpOnly` `lan_cloud_session` ký **HMAC-SHA256** (`DASHBOARD_SESSION_SECRET`), TTL 7 ngày | `cloud/src/lib/auth/session.ts`, `cloud/src/app/api/dashboard/auth/route.ts` | **Fail-closed** khi thiếu `DASHBOARD_PASSWORD` |
| **Local FastAPI & 3D Bridges** | Middleware `X-API-Token` (`APP_API_TOKEN`); Bridge header `X-Bridge-Token` (`BRIDGE_AUTH_TOKEN`); tắt Raw Exec mặc định (`BRIDGE_ALLOW_RAW_EXEC=false`); chặn Path Traversal ở `/api/templates/file` | `main.py` (L79), `ai_bridge.rb` (L61), `ai_bridge.py` | Chỉ lắng nghe `127.0.0.1` |
| **AI Skill Sandbox** | Quét tĩnh Python AST (`_FORBIDDEN_IMPORTS`, `_FORBIDDEN_CALLS`, `_FORBIDDEN_SUBSTRINGS`) & Ruby Regex (`system`, `` `...` ``, `File.delete`, `ENV[`) + bắt buộc duyệt 1 chạm | `skills/registry.py` (L21–77) | Tuyệt đối không đụng file lõi |
| **Google Drive Handoff** | Mã hóa **AES-256-GCM** + KDF **PBKDF2-HMAC-SHA256 (`200.000` vòng)** + AAD `antigravity-lan-handoff-v1`, giải mã chỉ trong RAM | `scripts/handoff_crypto.py`, `scripts/sync_home_worker.ps1` | Zero plaintext token trên GitHub & Google Drive |

### 3.2. Quy chuẩn Bảo mật Bất biến & Guardrails chống Thao tác Sai (`FORBIDDEN`)
- **Chặn cứng cấp hệ thống (`cloud/src/lib/agent/policy.ts`):** Mọi lệnh chứa `C:/Windows`, `C:/Program Files`, `C:/ProgramData`, `/AppData/`, `.env`, `.env.local`, `wallets/`, `.skey`, `root.xprv`, `seed phrase / mnemonic / private key` đều bị xếp `FORBIDDEN`, không tạo job và trả rõ `matchedRule`.
- **Chặn 2 lớp chống tự ý tạo lệnh PC (`cloud/src/lib/agent/brain.ts`):**
  - *Guard A (`isBotStatusQuery`):* Hỏi tiến độ MỘC/MAI → báo thẳng từ `pc_jobs` & `workers` thật (0 hallucination).
  - *Guard B (`isEmergencyStopCommand`):* *"dừng lại hết"* → chỉ hủy `pc_jobs` đang `WAITING_APPROVAL`/`QUEUED`, không bao giờ xóa/đóng ghi chú Zalo.
  - *Guard D (`userExplicitlyNamedTaskId`):* Khóa cứng `complete_task` trừ khi anh nêu rõ `#ID` hoặc bấm nút `✅`.
  - *Guard E (`isPureDiscussionQuery`):* Câu hỏi trao đổi/tư vấn tự động hạ về `reply_only`; câu mơ hồ dùng `clarify_pc_job` gắn 2 nút `[📤 Đẩy lệnh xuống PC]` / `[💬 Chỉ trao đổi trên Cloud]`.

### 3.3. Nguyên tắc Zalo Chỉ đọc (Read-Only) & Phân tách Công ty / Ở nhà
- **Zalo Read-Only 100%:** Không sử dụng API không chính thức giả lập đăng nhập, không click/gõ/gửi tin tự động (0% rủi ro khóa tài khoản). Extension chỉ khai báo quyền tối thiểu `["storage", "activeTab"]` và `host_permissions` giới hạn đúng `chat.zalo.me` và `lan-cloud-orchestrator.vercel.app`.
- **Phân tách môi trường `PC-CONG-TY` vs `PC-O-NHA`:**
  - Định danh riêng bằng `MACHINE_NAME` và cặp token riêng trong `WORKER_AUTH_TOKENS="PC-CONG-TY:secret1,PC-O-NHA:secret2"`.
  - Không commit `.env` (chỉ commit `.env.example`); mỗi máy tự giữ đường dẫn cục bộ (`SKETCHUP_EXE_PATH`, `MAX_BATCH_EXE_PATH`, `PORTFOLIO_ARCHIVE_DIR`, `ZALO_RECEIVED_DIR`) riêng, chỉ dùng chung bộ não qua `MEMORY_DIR`.
  - Cả 2 máy đều chạy `RUN_MODE=worker` nên có thể bật song song cùng lúc; job có thể nhắm đích danh `targetWorker` hoặc để `null` cho bất kỳ máy nào đang online nhận bằng cơ chế khóa hàng nguyên tử `FOR UPDATE SKIP LOCKED` + `leaseExpiresAt`.

### 3.4. Xử lý Ngoại tuyến (Offline Resilience)
- **Khi tắt PC / PC mất mạng:** LAN Cloud vẫn trực 24/24 trên Vercel, nhận tin nhắn, trả lời, lưu nhắc việc QStash, lọc tin Zalo từ Android và xếp sẵn các lệnh 3D ở trạng thái `QUEUED` (khi PC bật lại sẽ tự poll và thực thi ngay).
- **Khi toàn bộ LLM Free Pool hết hạn mức (`429`):** LAN Cloud kích hoạt Tier 5 Deterministic Fallback (ghi nhận nguyên văn tin nhắn vào DB, báo rõ trạng thái và cho phép dùng các lệnh 0-token `/status`, `/tasks`, `/memory`, `/jobs`, `/files`, `/zalo`).
- **Khi mất Internet hoàn toàn trên PC:** FastAPI Local (`http://127.0.0.1:8000/ui`), 3D Bridges (`:8081`, `:8082`, COM AutoCAD), SQLite `ops_tasks.db`, và Local Ollama (`:11434`, trên máy 16GB VRAM) vẫn hoạt động cục bộ độc lập không phụ thuộc Cloud.

---

## 4. THIẾT KẾ GIAO DIỆN & TRẢI NGHIỆM TƯƠNG TÁC (UI/UX)

### 4.1. Ba Bề mặt Giao diện Web & Extension

1. **LAN Cloud Web Dashboard (`cloud/src/components/DashboardClient.tsx`, Dark Slate UI):**
   - Màn hình khóa Passcode (`DASHBOARD_PASSWORD`) → bảng điều khiển tổng quan tự làm mới từ `GET /api/dashboard/overview` và hành động qua `POST /api/dashboard/actions`.
   - Các khối chức năng: **PC Workers** (Online/Offline, GPU, 3D Bridges, tiến độ học MỘC/MAI), **Hàng đợi lệnh PC (Job Queue)** với badge trạng thái màu (`WAITING_APPROVAL` vàng, `QUEUED` xanh dương, `RUNNING` chàm, `DONE` xanh lá, `FAILED` đỏ, `CANCELED` xám) kèm nút Duyệt/Hủy/Thử lại, **Nhắc việc (Tasks)** kèm form tạo nhanh & nút Xong/Bỏ qua, **Trí nhớ Quy tắc (`memory_rules`)**, **Sức khỏe Pool AI (`provider_health`)**, và **Zalo Feed + Blacklist Manager**.
2. **Local Control Panel (`static/index.html`, `http://127.0.0.1:8000/ui`, Dark Slate 7-Card Grid):**
   - Header nhập `X-API-Token` + nút làm mới trạng thái.
   - **7 thẻ chuyên môn:** (1) Phần cứng/LLM/3D Bridges, (2) Test dựng khối 3D `mm` (`1-step Ctrl+Z`), (3) Đọc CAD `.dxf/.dwg` → Blueprint Review, (4) Hàng đợi tự học 2 Bot 100/100 & chốt Mục mở, (5) Quét thư viện `.max` & Kho công trình cũ, (6) Khung chat kèm dropdown sổ lệnh tiếng Việt (`/api/commands`), (7) Kho Kiểu mẫu Gốc 5 hạng mục (xem ảnh Mẫu 1/Mẫu 2/PDF, duyệt khóa 1 chạm, lịch sử phiên `v1 → v2 → v3`).
3. **Chrome/Edge Extension Popup (`zalo_extension/popup.html`, rộng `315px`, Dark Slate):**
   - Trường nhập `Zalo Ingest Token` (`type="password"`), `Whitelist nhóm` (mặc định `3s, 3s decor`), `Cloud Endpoint URL`, checkbox `Bật đồng bộ Read-Only`, nút `Lưu cấu hình`, nút **`📜 Quét lịch sử nhóm đang mở (1 tin tổng hợp)`**, và dòng `#status` hiển thị kết quả đồng bộ tức thì.

### 4.2. Quy chuẩn Lệnh & Phản hồi trên Telegram

- **Văn phong & Xưng hô bắt buộc:** Luôn xưng **"em" / "em Lan" / "em Mộc" / "em Mai"**, gọi người dùng là **"anh"** (cấm tuyệt đối "tôi"/"mình"/"bạn"). Phản hồi ngắn gọn theo gạch đầu dòng (`< 1200` ký tự cho LAN Cloud, `< 1500` ký tự cho MỘC, tự cắt đoạn `≤ 3800` ký tự tránh lỗi Telegram `400 Bad Request`). Luôn gửi trạng thái `typing...` trong lúc xử lý.
- **Lệnh 0-token chính thức trên LAN Cloud (`cloud/src/lib/agent/brain.ts`):**
  - `/start`, `/help` — Giới thiệu & danh sách lệnh nhanh.
  - `/status`, `/pc` — Trạng thái Cloud, PC Workers, GPU, tiến độ học MỘC/MAI và số lệnh chờ.
  - `/tasks` — Danh sách nhắc việc đang mở (`#ID [tag] tiêu đề — ⏰ giờ`).
  - `/memory` — Danh sách quy tắc trí nhớ đã lưu.
  - `/jobs` — 10 lệnh PC gần nhất và trạng thái.
  - `/files [từ khóa]` — Tra nhanh chỉ mục file đồng bộ từ PC.
  - `/zalo [từ khóa]` — Xem tin Zalo công việc đã lọc.
  - `/zalo_mute <tên>` — Thêm nhóm/người vào `zalo_blacklist`.
- **Nút bấm tương tác chuẩn (Inline Keyboard Callbacks):**
  - Phê duyệt lệnh PC: `[✅ Duyệt đẩy xuống PC]` (`approve_job:<id>`) | `[❌ Hủy]` (`cancel_job:<id>`).
  - Xác nhận ý định mơ hồ: `[📤 Đẩy lệnh xuống PC]` | `[💬 Chỉ trao đổi trên Cloud]`.
  - Quản lý nhắc việc & Zalo: `[✅ Đánh dấu xong #<id>]` (`done_task:<id>`) | `[🗑️ Bỏ qua]` (`dismiss_task:<id>`).
  - Duyệt dựng 3D & mẫu: `[✅ Chốt & Dựng SketchUp 3D]`, `[✅ Duyệt khóa TẤT CẢ]`.

### 4.3. Quy chuẩn Hiển thị Log & Cảnh báo
- **Cảnh báo chặn bảo mật (`FORBIDDEN`):** Giữ nguyên phần trả lời giải thích của Lan, nối khung `🛑 ĐÃ CHẶN LỆNH PC VÌ QUY CHUẨN BẢO MẬT` ghi rõ tên lệnh + `matchedRule`.
- **Cảnh báo hạn mức AI (`429`/`404`):** Giãn nhịp tối đa 30 phút/lần (`quota_alert_cooldown_sec = 1800`) chống spam, nêu rõ model gặp lỗi và model dự phòng vừa chuyển sang.
- **Báo cáo tiến độ thật (Guard A):** Luôn tách rõ 3 khối bằng tiêu đề in đậm: `💻 Máy tính (PC Worker)`, `⚙️ Lệnh PC đang chạy / xếp hàng`, và `📝 Ghi chú / Nhắc việc Zalo đang mở (CHỈ để theo dõi)`.
- **Audit Trail (`audit_logs` trên Neon Postgres):** Ghi đầy đủ `actor` (`lan`, `boss`, `worker:<id>`, `schedule`), `action` (`create_job`, `approve_job`, `cancel_job`, `job_blocked_policy`, `job_suppressed_discussion_query`, `clarify_pc_intent`, `emergency_stop_pc_jobs`, `llm_fallback_used`), `targetType`, `targetId`, `detail (jsonb)`.

---

## 5. CẤU TRÚC THƯ MỤC, QUY CHUẨN CODE & LỘ TRÌNH NÂNG CẤP

### 5.1. Bản đồ Thư mục & Vai trò File Lõi (Chống Tạo File Rác Chồng chéo)

```text
E:\Antigravity\5. Trợ lý AI\
├── main.py                      # Entrypoint FastAPI local (:8000), chuyển RUN_MODE=worker|local, X-API-Token guard
├── .env.example                 # Mẫu biến môi trường PC (TUYỆT ĐỐI không commit .env)
├── start_worker.bat             # Khởi chạy chuẩn chế độ RUN_MODE=worker
├── start_assistant.bat          # Khởi chạy local server/UI
├── cloud/                       # === CLOUD CONTROL PLANE (Next.js App Router + Drizzle + Neon) ===
│   ├── vercel.json              # Lịch Vercel Schedules (reminders */15m, daily-brief 08h, zalo-digest 07h/13h)
│   ├── src/app/api/
│   │   ├── telegram/webhook/    # Nhận Telegram Webhook 24/24 (waitUntil, maxDuration=300s)
│   │   ├── worker/              # heartbeat, poll (FOR UPDATE SKIP LOCKED), complete, index-sync
│   │   ├── zalo/ingest/         # Tiếp nhận Zalo Read-Only (realtime + history_backfill)
│   │   ├── schedules/           # reminders, daily-brief, zalo-digest
│   │   ├── dashboard/           # auth (HMAC cookie), overview, actions
│   │   └── health/              # Health check production
│   ├── src/components/DashboardClient.tsx  # Web Dashboard quản trị LAN Cloud
│   └── src/lib/
│       ├── agent/               # brain.ts (Não LAN + Guards), policy.ts (Risk Policy), qstash.ts
│       ├── db/                  # schema.ts (12 bảng Neon), repository.ts, client.ts
│       ├── llm/router.ts        # Pool LLM Cloud + Circuit Breaker + Groq Whisper
│       ├── zalo/                # filter.ts (lọc 0-token & theo sếp), summarizer.ts
│       ├── telegram/client.ts   # Telegram API client & fail-closed sender guard
│       ├── worker/auth.ts       # Xác thực Bearer token PC Worker
│       └── auth/session.ts      # Phiên đăng nhập HMAC-SHA256
├── worker/                      # === OUTBOUND PC WORKER ===
│   ├── cloud_worker.py          # Vòng lặp heartbeat/poll/complete/index-sync + Self-Healing 3 vòng + Job Dispatcher
│   ├── temp_cleaner.py          # Dọn rác ổ C theo Whitelist cứng (%LOCALAPPDATA%\Temp, C:\Windows\Temp, cache SU/Max > 24h; khóa cứng D:\2026 & autoback)
│   └── zalo_pc_listener.py      # [LEGACY] UIAutomation zalo.exe (bị khóa trên Zalo PC 26.12.10)
├── agents/                      # === LÕI ĐA TÁC NHÂN & ĐỒ HỌA CNC (PYTHON) ===
│   ├── orchestrator.py          # Điều phối trung tâm, unified/fast context, autonomous intents
│   ├── llm_router.py            # Hybrid Router (Auto-Local Ollama + Free Pool + Groq Whisper)
│   ├── debate_engine.py         # Vòng chấm chéo Maker–Critic 100/100 & DualBotMessenger
│   ├── template_trainer.py      # 3-Bot Trainer (MỘC–MAI–LAN) & DesignSessionManager (v1->v2->v3)
│   ├── shop_drawing.py          # Engine vẽ Mẫu 2 (phân khu) & Mẫu 1 (4 hình chiếu PNG/PDF Vector)
│   ├── category_specs.py        # Registry 5 hạng mục nội thất cốt lõi + tủ bếp I/L/U/L_island
│   ├── bom_cutlist.py           # Bóc tách tấm ván CNC (1220x2440 + 12% hao hụt) & dự toán CSV
│   ├── cnc_auditor.py           # Kiểm toán cộng dồn kích thước (<= 1.0mm) & 4 cổng sản xuất
│   ├── standard_critic.py       # Đối chiếu quy chuẩn furniture_standards.json
│   ├── cad_parser.py            # Đọc .dwg/.dxf (accoreconsole + ezdxf) & xuất Blueprint PNG
│   ├── coder_3d.py              # Sinh payload dựng SketchUp/3ds Max chuẩn mm
│   ├── vision_qa.py             # AABB collision/floating check, Vision QA 5 vòng, State Diff
│   ├── bridge_client.py         # HTTP client (:8081/:8082) + COM AutoCAD
│   ├── portfolio_learner.py     # Học sâu kho D:\2026 (.dwg/.max/ảnh)
│   ├── skp_learner.py           # Lập chỉ mục .skp & ZaloFolderWatcher (D:\Zalo_Received -> Archive)
│   ├── asset_indexer.py         # Lập chỉ mục thư viện model .max thay thế Smart Proxy
│   ├── knowledge_harvester.py   # Phụ đề YouTube 0đ & xuất PDF tiếng Việt Unicode
│   ├── playbook_distiller.py    # Rút trích Playbook 100/100 (0 token)
│   ├── skill_builder.py         # Tổng hợp skill rời trong skills/custom/
│   ├── vi_intent.py             # Sổ lệnh tiếng Việt 15 mục & hiểu ý 2 tầng
│   ├── workspace_tools.py       # Truy vấn dữ liệu thật SQLite & hậu kiểm chống bịa
│   ├── telegram_bot.py          # [LEGACY POLLING] Chỉ dùng khi RUN_MODE=local
│   └── zalo_watcher.py          # [LEGACY TRIAGE] Phân loại 3 luồng cục bộ vào SQLite
├── bridges/                     # === CẦU NỐI PHẦN MỀM 3D ===
│   ├── sketchup_plugin/         # ai_bridge.rb (:8081), parametric_lib.rb, batch_extract.rb
│   ├── max_startup/             # ai_bridge.py (:8082), batch_extract.py, state_diff.ms
│   └── autocad_bridge.py        # COM win32 AutoCAD 2022
├── config/                      # === CẤU HÌNH & SCHEMA CHUẨN ===
│   ├── furniture_standards.json # [SSOT] Quy chuẩn ván 17/18mm, khe 2mm, chỉ 1/2mm, công thái học VN
│   ├── hardware_catalog.json    # Danh mục phụ kiện Eurogold, Hafele, Blum
│   ├── pricing_config.json      # Đơn giá xưởng CNC cho BOM/Cutlist
│   ├── models.yaml              # Ánh xạ agent -> local_model / cloud_tier & VRAM guardrails
│   ├── execution_policy.py      # Phân làn fast_ops / heavy_cnc / sandbox_skill
│   ├── persona_rules.py         # Khóa xưng hô & chống bịa cho MỘC, MAI, LAN
│   └── schemas/models.py        # Pydantic v2 schemas (đơn vị mm)
├── memory/                      # === LƯU TRỮ CỤC BỘ & GOOGLE DRIVE ===
│   ├── db.py                    # SQLite MemoryStore (16 bảng trong ops_tasks.db)
│   └── core_markdown.py         # Quản lý USER.md & MEMORY.md trên MEMORY_DIR
├── skills/                      # === HỆ THỐNG PLUGIN RỜI ===
│   ├── registry.py              # Quét bảo mật AST/Regex & hot-reload
│   └── custom/                  # Nơi duy nhất chứa skill do AI tự viết
├── zalo_extension/              # Chrome/Edge Extension v1.2.0 (manifest.json, content.js, popup.*)
├── scripts/                     # handoff_crypto.py, sync_home_worker.ps1, setup_machine.ps1, install_bridges.ps1
├── static/index.html            # Giao diện Local Control Panel (7 thẻ)
├── docs/                        # tech-document-final.md (tài liệu gốc), ZALO_ANDROID_SETUP.md, HOME_PC_AUTO_SYNC.md
└── tests/                       # Bộ pytest hồi quy Python (cloud/tests/ chứa Vitest cho Cloud)
```

### 5.2. Quy chuẩn Phát triển Code (Engineering Standards)
1. **Không tạo file trùng chức năng:** Mọi thay đổi phải sửa đúng module sở hữu theo mục 5.1; tính năng mở rộng do AI sinh ra chỉ được đặt trong `skills/custom/<name>/`.
2. **Kỷ luật đơn vị & kiểu dữ liệu:** 100% tính toán kích thước nội thất dùng **milimet (`mm`)**; bắt buộc validate bằng **Pydantic v2** (Python) và **Zod** (TypeScript).
3. **Một nguồn chuẩn duy nhất (SSOT):** Không hardcode độ dày ván, khe hở cánh, hay danh sách model LLM rời rạc trong từng module — phải đọc từ `config/furniture_standards.json`, `config/models.yaml` và biến môi trường chuẩn hóa.
4. **Kiểm chứng bắt buộc trước khi đẩy code:**
   - Cloud (`cloud/`): `npm.cmd run typecheck` + `npm.cmd run test` + `npm.cmd run build`.
   - Python (`5. Trợ lý AI/`): `.venv\Scripts\python.exe -m pytest tests -v`.
   - Bảo mật: Tuyệt đối không commit `.env`, `.env.local`, `.private_worker_handoff.enc`, `ops_tasks.db`, khóa ví hay API key.

### 5.3. Lộ trình Nâng cấp & Danh mục Hạng mục Cần Hoàn thiện (Prioritized Roadmap)

| Ưu tiên | Hạng mục | Chi tiết kỹ thuật cần làm | Tệp mục tiêu | Trạng thái |
| :---: | :--- | :--- | :--- | :---: |
| **P0** | **Sửa lỗi mất `capabilities` mỗi 6 giây khi Worker poll** | Trong `upsertWorkerHeartbeat`, chỉ cập nhật cột `capabilities` khi `params.capabilities !== undefined` để không xóa mất thông tin GPU, 3D Bridges & `learning_summary` khi `/api/worker/poll` & `/api/worker/complete` gọi. | `cloud/src/lib/db/repository.ts` | ✅ Đã xong (`16/12/2026`) |
| **P0** | **Chuẩn hóa định tuyến `job_type` & gửi ảnh/PDF từ PC Worker** | Bổ sung dispatcher tường minh trong `execute_job_with_self_healing` cho `build_3d`, `shop_drawing`, `scan_projects`, `orchestrator_readonly`, `orchestrator_mutation` (`skip_triage=True`), kèm gửi PNG/PDF/CSV trực tiếp lên Telegram qua Bot MỘC outbound (`send_telegram_artifacts`); xóa 5 hàm trùng lặp trong `orchestrator.py`. | `worker/cloud_worker.py`, `agents/orchestrator.py` | ✅ Đã xong (`16/12/2026`) |
| **P1** | **Đồng bộ 100% chuẩn ván CNC `17mm`/`18mm` & khe `2mm`** | Đồng bộ mặc định `cnc_auditor.py`, `shop_drawing.py`, `category_specs.py`, `bom_cutlist.py` và `pricing_config.json` theo `config/furniture_standards.json` (thùng `17mm`, cánh Melamine `17mm` / tùy chọn Acrylic–Laminate `18mm`, khe `2.0mm`, giữ fallback key cũ). | `agents/cnc_auditor.py`, `agents/shop_drawing.py`, `agents/category_specs.py`, `agents/bom_cutlist.py`, `config/pricing_config.json` | ✅ Đã xong (`16/12/2026`) |
| **P1** | **Dọn sạch model cũ & đồng bộ Pool LLM** | Bỏ fallback `"gemini-2.5-flash"` ở `agents/llm_router.py` & `cloud/.env.example`; thống nhất `GROQ_MODEL_SMART=openai/gpt-oss-120b` và `GROQ_MODEL_FAST=openai/gpt-oss-20b`; gỡ `Cerebras`/`Mistral` khỏi `cloud/src/lib/llm/router.ts`; tắt mặc định `ZALO_PC_LISTENER_ENABLED=false` tránh crash UIAutomation. | `agents/llm_router.py`, `.env.example`, `cloud/.env.example`, `cloud/src/lib/llm/router.ts`, `worker/zalo_pc_listener.py` | ✅ Đã xong (`16/12/2026`) |
| **P1** | **Sửa lệnh `/mode` & siết Webhook Secret** | Đồng bộ mô tả `/mode` trong `agents/vi_intent.py` khớp với `auto/fast/cnc`; siết `verifyTelegramWebhookSecret` về **fail-closed** khi `NODE_ENV === "production"` (đã xác minh biến có sẵn trên Vercel). | `agents/vi_intent.py`, `cloud/src/lib/telegram/client.ts` | ✅ Đã xong (`16/12/2026`) |
| **P2** | **Hỗ trợ GPU 16GB VRAM (LM Studio + Local Whisper)** | Bổ sung `LOCAL_LLM_PROVIDER=ollama|lmstudio` (`:1234/v1` + probe `/v1/models`) và nhánh `faster-whisper` chạy cục bộ khi mất mạng hoặc ưu tiên offline. | `agents/llm_router.py`, `config/models.yaml` | ⏳ Kế hoạch Phase sau |
| **P2** | **Dọn tài liệu & script cũ (Legacy Cleanup)** | Cập nhật `README.md`, `AGENTS.md` (đổi `.private_worker_handoff.env` → `.enc`), `scripts/sync_home_worker.ps1` (header comment), `scripts/setup_machine.ps1` (bỏ hướng dẫn `/stop_bot`), và lưu trữ/xóa `docs/spec.md` cũ khi không còn cần đối chiếu. | `README.md`, `AGENTS.md`, `scripts/sync_home_worker.ps1`, `scripts/setup_machine.ps1` | ⏳ Kế hoạch Phase sau |
