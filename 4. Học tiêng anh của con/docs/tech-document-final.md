# TÀI LIỆU ĐẶC TẢ KỸ THUẬT & SẢN PHẨM HOÀN CHỈNH (FINAL SPECIFICATION)
# DAILY AI ENGLISH TEACHER FOR KIDS & FAMILY

> **Mã dự án:** `daily-ai-english-teacher` (`antigravity-project-app`)  
> **Phiên bản tài liệu:** v2.0 Final (*As-Built Single Source of Truth*)  
> **Ngày cập nhật:** 2026-12-14  
> **Trạng thái hệ thống:** Đang vận hành Production trên Vercel (`https://antigravity-project-app-ten.vercel.app`)  
> **Mục đích:** Nguồn sự thật duy nhất (Single Source of Truth) mô tả toàn diện sản phẩm, sư phạm, kiến trúc hệ thống, pipeline âm thanh thời gian thực, động cơ WebGL LivePortrait & Hybrid Lip-Sync, bảo mật đa lớp, hợp đồng API, lược đồ dữ liệu, thiết kế UI/UX, kiểm thử và lộ trình nâng cấp.

---

## Mục lục

1. [Tổng quan Sản phẩm, Triết lý & Quyết định Kiến trúc (ADR)](#1-tổng-quan-sản-phẩm-triết-lý--quyết-định-kiến-trúc-adr)
2. [Đặc tả Sư phạm 5 Nhóm Độ Tuổi & Lộ trình 750 Từ vựng Chuẩn Mỹ](#2-đặc-tả-sư-phạm-5-nhóm-độ-tuổi--lộ-trình-750-từ-vựng-chuẩn-mỹ)
3. [Kiến trúc Hệ thống Tổng thể & Sơ đồ Luồng Tương tác](#3-kiến-trúc-hệ-thống-tổng-thể--sơ-đồ-luồng-tương-tác)
4. [Pipeline Âm thanh Thời gian thực & Tối ưu Độ trễ (Gemini Live)](#4-pipeline-âm-thanh-thời-gian-thực--tối-ưu-độ-trễ-gemini-live)
5. [Hệ thống Avatar Siêu thực 60fps & Động cơ Hybrid Lip-Sync](#5-hệ-thống-avatar-siêu-thực-60fps--động-cơ-hybrid-lip-sync)
6. [Kiến trúc Bảo mật & Phòng thủ Đa lớp](#6-kiến-trúc-bảo-mật--phòng-thủ-đa-lớp)
7. [Đặc tả API Contract Đầy đủ (15 Endpoints)](#7-đặc-tả-api-contract-đầy-đủ-15-endpoints)
8. [Kiến trúc Lưu trữ & Lược đồ Dữ liệu (Storage & Data Schemas)](#8-kiến-trúc-lưu-trữ--lược-đồ-dữ-liệu-storage--data-schemas)
9. [Thiết kế Giao diện Người dùng, Design System & PWA](#9-thiết-kế-giao-diện-người-dùng-design-system--pwa)
10. [Công nghệ, Cấu trúc Mã nguồn, Kiểm thử & Quy trình Vận hành](#10-công-nghệ-cấu-trúc-mã-nguồn-kiểm-thử--quy-trình-vận-hành)
11. [Giới hạn Hiện tại, Nợ Kỹ thuật & Lộ trình Nâng cấp (Future Roadmap)](#11-giới-hạn-hiện-tại-nợ-kỹ-thuật--lộ-trình-nâng-cấp-future-roadmap)

---

## 1. Tổng quan Sản phẩm, Triết lý & Quyết định Kiến trúc (ADR)

### 1.1. Tầm nhìn & Phạm vi Sản phẩm
**Daily AI English Teacher** là một ứng dụng Web tiến bộ (**PWA**) chạy trực tiếp trên trình duyệt của Samsung Pad, điện thoại (Android/iOS) và máy tính Windows, đóng vai **người bạn / thầy cô giáo giao tiếp tiếng Anh Mỹ hàng ngày** cho cả gia đình theo **5 nhóm độ tuổi** (`2–3`, `4–5`, `6–8`, `9–12`, `13+ / Người lớn`).

- **Trong phạm vi (In-Scope — Đã triển khai 100%):**
  - Giao tiếp giọng nói 2 chiều thời gian thực rảnh tay (*Hands-free Live Voice*) qua **Gemini Live API** (Native Audio, hỗ trợ ngắt lời tự nhiên *barge-in*, độ trễ phản hồi thấp).
  - Môi trường **100% tiếng Anh Mỹ (General American English Immersion)** có cầu nối hiểu đa ngữ (người học có thể nói xen tiếng Việt, AI hiểu hoàn toàn nhưng luôn phản hồi tự nhiên bằng tiếng Anh).
  - **Hệ thống Avatar WebGL LivePortrait siêu thực 60fps** kết hợp **15/15 Oculus Visemes Mouth Sprite Atlas** và **Hybrid Text+Audio Phoneme Lip-Sync** (chạy 100% client-side, chi phí API avatar \$0) cho cả 4 bạn thú Pixar/Disney và 2 giáo viên trẻ trung.
  - **Lộ trình 750 từ vựng chuẩn Mỹ** chia làm 75 Units across 3 Levels cho 5 nhóm tuổi + **Conversational Placement** (đánh giá đầu vào ẩn) + **Spaced Repetition System (SRS)** + **AI Unlimited Unit Expansion** (sinh Unit mới vô hạn không trùng lặp).
  - **Trí nhớ liên phiên & Cá nhân hóa phụ huynh:** Nhớ tên, sở thích, 5–10 buổi trò chuyện gần nhất, **Ghi chú hôm nay (`todayHint`)** và **Từ vựng ưu tiên của phụ huynh (`customWords`)**.
  - **Tự đăng ký, duyệt 1 chạm qua Gmail & Quản trị Phụ huynh (`/admin`):** Phụ huynh duyệt tài khoản ngay trong email hoặc trang quản trị, hệ thống tự sinh và gửi **Access Code**.
  - **Lưu trữ toàn bộ dữ liệu trên Google Drive cá nhân** (tự động fallback sang `.local-data/` khi chạy local) và bảo vệ tuyệt đối khóa bí mật (*Zero Secret Leakage*).
- **Ngoài phạm vi (Non-Goals):**
  - Không làm minigame gây xao nhãng (bản đồ đảo, cửa hàng phụ kiện, tủ đồ, nối thẻ flashcard).
  - Không đóng gói ứng dụng native `.apk`/`.exe` hay nhúng mô hình LLM offline nặng hàng GB.
  - Không sử dụng dịch vụ video avatar trả phí bên ngoài (HeyGen, Tavus, Simli).

### 1.2. Nhật ký Quyết định Kiến trúc (Architecture Decision Records — ADR)

Bảng dưới đây tổng hợp các quyết định kỹ thuật cốt lõi được đúc kết qua toàn bộ các phiên thảo luận và lịch sử phát triển mã nguồn:

| Mã ADR | Quyết định Kiến trúc | Phương án đã cân nhắc & Lý do lựa chọn |
| :--- | :--- | :--- |
| **ADR-01** | **Gemini Live Native Audio + Ephemeral Token** | Thay vì chuỗi STT → LLM → TTS (độ trễ 2.5–4s, thiếu cảm xúc), chọn Gemini Live WebSocket 2 chiều trực tiếp từ trình duyệt bằng Ephemeral Token (`uses: 1`, `expireTime: 30m`) cấp từ Vercel Serverless → độ trễ < 1s, hỗ trợ *barge-in* và giữ `GEMINI_API_KEY` tuyệt đối trên server. |
| **ADR-02** | **Lưu trữ JSON trên Google Drive cá nhân + `StorageAdapter`** | Thay vì vận hành database trả phí (Postgres/Firebase), chọn lưu JSON trực tiếp vào Google Drive cá nhân của phụ huynh qua OAuth2 v3 (`accounts.json`, `sessions/`). Dữ liệu thuộc 100% quyền sở hữu gia đình, miễn phí và có `LocalFileStorage` tự động cho môi trường dev. |
| **ADR-03** | **Tiến hóa Avatar: SVG → 2.5D CSS → 3D GLB → WebGL LivePortrait 15-Viseme** | Thử nghiệm thực tế cho thấy model 3D `.glb` (Avaturn V2) vẫn mang cảm giác game/nhựa và nặng ~3MB/model. Cuối cùng chốt **Photorealistic WebGL LivePortrait** trực tiếp trên chân dung studio sắc nét kết hợp **5×3 15-Oculus-Viseme WebP Atlas (~180–235 KB)** cho toàn bộ 6 nhân vật (giữ `.glb` và 2.5D CSS làm lớp dự phòng). |
| **ADR-04** | **Hybrid Text+Audio Phoneme Lip-Sync + Look-ahead +32ms** | Chỉ phân tích âm học (Acoustic Formants) khó phân biệt một số phụ âm môi/lưỡi (`PP/FF/TH/DD/nn`). Kết hợp luồng `outputTranscription` (Text-to-Viseme) với phân tích 6 dải Formant Goertzel + bù trễ loa + look-ahead `+32ms` cho khẩu hình khớp chính xác từng âm tiết ở 60fps. |
| **ADR-05** | **Xác thực Access Code + `sessionVersion` + Duyệt Email 1 chạm** | Trẻ em không thể nhớ email/mật khẩu phức tạp → dùng mã `PREFIX-NNNN` lưu cookie HttpOnly 30 ngày. Khi phụ huynh xoay mã (*Rotate Code*), tăng `sessionVersion` để vô hiệu hóa tức thì mọi phiên cũ. Luồng tự đăng ký dùng HMAC Approval Token 7 ngày giúp phụ huynh duyệt bằng 1 cú chạm từ Gmail. |
| **ADR-06** | **Kiến trúc Sư phạm Từ vựng ẩn trong hội thoại (Stealth SRS)** | Thay vì kiểm tra trắc nghiệm gây áp lực, tích hợp thẳng mục tiêu từ vựng, SRS và đánh giá đầu vào (*Placement*) vào `systemInstruction` của Gemini Live; cuối buổi Gemini Flash chấm mức độ (`heard` / `repeated` / `used_independently`) để cập nhật SRS tự động. |
| **ADR-07** | **Tối ưu Độ trễ Phản hồi cho Trẻ em** | Đặt `thinkingBudget: 0`, chunk micro `40ms` (640 mẫu @ 16kHz), khởi động mic song song WebSocket handshake, và tách ngưỡng im lặng VAD: `550ms` cho trẻ 2–8 tuổi (cần thêm thời gian suy nghĩ) vs `350ms` cho 9–12 & 13+ (đối thoại nhanh tự nhiên). |

---

## 2. Đặc tả Sư phạm 5 Nhóm Độ Tuổi & Lộ trình 750 Từ vựng Chuẩn Mỹ

### 2.1. Ma trận 5 Nhóm Độ Tuổi (`AGE_GROUPS`)

Định nghĩa tại [avatars.ts](file:///e:/Antigravity/4.%20H%E1%BB%8Dc%20ti%C3%AAng%20anh%20c%E1%BB%A7a%20con/app/src/lib/avatars.ts) và [pedagogy.ts](file:///e:/Antigravity/4.%20H%E1%BB%8Dc%20ti%C3%AAng%20anh%20c%E1%BB%A7a%20con/app/src/lib/pedagogy.ts):

| Nhóm tuổi | Mã (`AgeGroup`) | Bộ Avatar | Avatar mặc định | Theme UI | Phụ đề mặc định | Tổng kết cuối buổi | VAD Silence | Từ mục tiêu/buổi | Phong cách Sư phạm & Sửa lỗi |
| :--- | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **2–3 tuổi** | `2-3` | 4 Bạn thú | `puppy` (Buddy) | `playful` | Tắt (ẩn nút bật) | Không | `550 ms` | **3 từ** | Câu cực ngắn 2–5 từ, âm thanh động vật vui nhộn, hỏi chọn 2 đáp án (*"Apple or Banana?"*), *Recasting* siêu nhẹ, không bao giờ nói *"wrong"*. |
| **4–5 tuổi** | `4-5` | 4 Bạn thú | `kitty` (Mimi) | `playful` | Tắt (bật được) | Không | `550 ms` | **3 từ** | 1–2 câu ngắn (4–8 từ), đố vui, trò chơi lựa chọn, lặp mẫu tự nhiên (*Recasting*). |
| **6–8 tuổi** | `6-8` | 4 Bạn thú | `dino` (Pip) | `playful` | Bật (EN) | Không | `550 ms` | **4 từ** | 2 câu đơn hoàn chỉnh, câu hỏi mở (*What, Where, Why, Can you...*), đóng vai đơn giản, *Recasting*. |
| **9–12 tuổi** | `9-12` | 2 Giáo viên | `teacher_emma` | `modern` | Bật (EN + dịch VI) | **Có** | `350 ms` | **5 từ** | Thầy/cô giáo trẻ trung (không trẻ con), 2–3 câu tự nhiên, kể chuyện trường lớp, mở rộng ý, *Recasting* + tổng kết cuối buổi. |
| **13+ / Người lớn** | `13+` | 2 Giáo viên | `teacher_leo` | `modern` | Bật (EN + dịch VI) | **Có** | `350 ms` | **5 từ** | Đối tác giao tiếp tự nhiên, thảo luận công việc/học tập/đời sống, *native phrasing* & thành ngữ Mỹ + tổng kết 2–3 điểm hay & gợi ý nâng cấp. |

### 2.2. Các Quy tắc Giao tiếp Thông minh trong `systemInstruction`
Trước mỗi phiên gọi, hàm `buildSystemInstruction()` nạp đầy đủ ngữ cảnh vào Gemini Live:
1. **Chuẩn Tiếng Anh Mỹ (General American English):** Bắt buộc dùng từ vựng & cách diễn đạt Mỹ (*mom, soccer, cookie, candy, eraser, truck, sneakers, pants, elevator, sidewalk, vacation, fall*).
2. **100% English Spoken Output + Cầu nối Đa ngữ (Multilingual Bridge):** AI hiểu hoàn toàn khi người học nói tiếng Việt hoặc pha trộn Anh-Việt, nhưng **100% lời nói phát ra bằng tiếng Anh** theo đúng chủ đề người học vừa nhắc (không dịch máy móc, không phớt lờ câu tiếng Việt).
3. **Unlimited Topic Fluency:** Người học có thể chuyển sang bất kỳ chủ đề nào họ thích bất cứ lúc nào; AI bắt nhịp tự nhiên thay vì ép quay lại kịch bản cũ (*FLEXIBILITY RULE*).
4. **Live Pace & Clarity Memory:** Khi người học bấm nút **Slower** hoặc yêu cầu nói chậm, AI duy trì nhịp nói chậm, rõ từng âm tiết cho đến hết buổi hoặc đến khi người học yêu cầu bình thường.
5. **Trí nhớ Liên phiên & Ghi chú Phụ huynh:** Tự động chèn tên người học, sở thích (`interests`), tối đa **5 tóm tắt buổi gần nhất** (`memory.recentNotes.slice(-5)`), và **Ghi chú hôm nay** (`todayHint`) do phụ huynh nhập.
6. **Không đọc ký tự Markdown / Stage Directions:** Cấm xuất bullet, dấu sao hay chỉ dẫn hành động (như `*smiles*`) để âm thanh phát ra tự nhiên 100%.

### 2.3. Lộ trình 750 Từ vựng Chuẩn Mỹ & Hệ thống SRS (`src/lib/vocab/**`)

Toàn bộ chương trình chuẩn tích hợp sẵn gồm **75 Units × 10 từ = 750 từ vựng Tiếng Anh Mỹ**, phân bổ chính xác **15 Units (3 Levels × 5 Units) = 150 từ** cho mỗi nhóm tuổi:

| Nhóm tuổi | Level 1 (Units 1–5) | Level 2 (Units 6–10) | Level 3 (Units 11–15) | Nguồn Chuẩn Học thuật |
| :--- | :--- | :--- | :--- | :--- |
| **`2-3`** | First Words (5u) | Play & Home (5u) | Little Explorer (5u) | MacArthur-Bates CDI (US) |
| **`4-5`** | Kindergarten Basics (5u) | World Around Me (5u) | Preschool Explorer (5u) | Dolch Pre-K/K + Oxford Picture Dictionary for Kids (US) + US Preschool STEM/SEL |
| **`6-8`** | Pre-A1 Starters (5u) | A1 Movers Core (5u) | Movers → Flyers Bridge (5u) | Cambridge Pre-A1/A1/A2 (US) + Fry 300 + Oxford 3000 (A1) + US Elementary Science |
| **`9-12`** | A2 Flyers / KET (5u) | B1 Pre-Intermediate (5u) | Fluent Young Speaker (5u) | Cambridge A2/B1 + TOEFL Primary/Junior + Oxford 3000 (A2–B1) + US Middle-Grade STEM/Idioms |
| **`13+`** | B1–B2 Everyday Fluency (5u) | B2 Real-World Mastery (5u) | B2–C1 Advanced Speaker (5u) | Oxford 3000/5000 (B1–C1) + Collocations/Phrasal Verbs/Idioms in Use + US Business/Tech/Wellness |

#### Cơ chế Đánh giá Đầu vào (Conversational Placement) & SRS Engine (`engine.ts`)
- **Placement Mode (`placementStatus === "pending"`):** Chọn mẫu 6 từ trải đều từ 4 Unit đầu (2 từ/unit) đưa vào buổi trò chuyện đầu tiên một cách tự nhiên (tuyệt đối không gọi là "bài kiểm tra"). Cuối buổi, `/api/summarize` đánh giá `recommendedUnitId` & `knownWordIds` → tự đánh dấu các từ đã biết thành `mastered` (`reviewStage = 3`, lịch ôn +7 ngày) và đặt `placementStatus = "completed"`.
- **Lập kế hoạch Từ vựng mỗi phiên (`buildSessionVocabPlan`):**
  1. Ưu tiên tuyệt đối các **Từ vựng phụ huynh thêm (`customWords`, tối đa 50 từ)** chưa `mastered`.
  2. Điền đủ hạn mức phiên (`3` từ cho `2-3`/`4-5`; `4` từ cho `6-8`; `5` từ cho `9-12`/`13+`) bằng các từ chưa `mastered` trong Unit hiện tại (sắp theo số lần tiếp xúc `exposures` ít nhất). Nếu Unit hiện tại gần xong, tự động lấy trước từ Unit kế tiếp (`order + 1`).
  3. Bổ sung tối đa **2 từ đến hạn ôn tập (`reviewWords`)** có `status !== "new"` và `nextReviewAt <= now`.
- **Thuật toán Spaced Repetition (`REVIEW_INTERVAL_DAYS = [0, 1, 3, 7, 14]` ngày):**
  - `heard`: `exposures + 1`, chuyển sang `learning` (giữ nguyên nếu đã `mastered`), `reviewStage = max(1, prev)`.
  - `repeated`: `exposures + 1`, `correctUses + 1`; riêng trẻ nhỏ (`2-3`, `4-5`) đạt `mastered` khi `correctUses >= 2` (`reviewStage = min(4, max(2, prev + 1))`); nhóm lớn giữ `learning`.
  - `used_independently`: `exposures + 1`, `correctUses + 1`, `reviewStage = min(4, max(2, prev + 1))`; đạt `mastered` sau **1 lần** (`2-3`/`4-5`) hoặc **2 lần** (`6-8`/`9-12`/`13+`).
- **Tự động lên Unit (Auto-Advance):** Khi tỷ lệ từ `mastered` trong Unit hiện tại đạt **≥ 80% (`masteredInUnit / words.length >= 0.8`)**, hệ thống tự động chuyển `currentUnitId` sang Unit tiếp theo.
- **AI Mở rộng Unit Vô hạn (`generator.ts`):** Khi hoàn thành hoặc muốn học thêm chủ đề riêng, phụ huynh/người học bấm **Tạo thêm Unit AI (+10 từ)**. Hệ thống gọi `GEMINI_TEXT_MODEL` (`responseMimeType: "application/json"`), lọc trùng toàn bộ từ hiện có (tối thiểu 5 từ mới hợp lệ, tối đa 10 từ), tự động tăng độ khó (*step-up difficulty*) khi tổng số Unit ≥ 18, và lưu thành **Level 4: AI Expansion** (`id: uai_<ageGroup>_<6hex>`, `isAiGenerated: true`).

### 2.4. Thẻ Chủ đề Nhanh Hàng ngày (`topics.ts`)
Mỗi nhóm tuổi có **4 thẻ chủ đề nhanh (`QuickTopic`)** hiển thị ngay trên màn hình chính:
- **`2-3` & `4-5`:** Animals, Colors, Fruits, Toys.
- **`6-8`:** Morning Routine, At the Zoo, Little Shop, Mini Story.
- **`9-12`:** School Day, Roleplay, Story Collab, Fun Facts.
- **`13+`:** Daily Chat, Real-Life, Work & Study, Opinion.

---

## 3. Kiến trúc Hệ thống Tổng thể & Sơ đồ Luồng Tương tác

### 3.1. Sơ đồ Kiến trúc Tổng thể

```mermaid
flowchart LR
    subgraph Client ["Trình duyệt / PWA (Samsung Pad, Phone, Windows PC)"]
        UI["Next.js 15 React 19 UI"]
        Avatar["WebGL LivePortrait 15-Viseme + 3D GLB / 2.5D Fallback"]
        AudioIn["MicAudioCapture (AudioWorklet 16kHz PCM, 40ms)"]
        AudioOut["PcmAudioPlayer (24kHz PCM + Look-ahead +32ms + Hybrid Viseme)"]
    end

    subgraph Vercel ["Vercel Serverless Backend (Next.js App Router)"]
        AuthAPI["Auth & Registration APIs (/api/auth/*)"]
        AdminAPI["Admin & Approval APIs (/api/admin/*)"]
        LiveAPI["Ephemeral Token API (/api/live-token)"]
        AiAPI["Summarize & Translate APIs (/api/summarize, /api/translate)"]
        DataAPI["Sessions & Vocab APIs (/api/sessions, /api/vocab/progress)"]
        Adapter["StorageAdapter (Drive v3 / Local Dev)"]
    end

    subgraph External ["Dịch vụ Đám mây bên ngoài"]
        GeminiLive["Gemini Live API (WebSocket Native Audio 2 chiều)"]
        GeminiFlash["Gemini 2.5 Flash (Tóm tắt, Dịch VI, Sinh Unit AI)"]
        GDrive["Google Drive cá nhân (Thư mục JSON)"]
        Gmail["Gmail SMTP (Nodemailer App Password)"]
    end

    UI --> AuthAPI
    UI --> AdminAPI
    UI --> LiveAPI
    UI --> AiAPI
    UI --> DataAPI

    LiveAPI -->|"Ephemeral Token (uses=1, 30m)"| UI
    AudioIn -->|"WebSocket PCM 16kHz"| GeminiLive
    GeminiLive -->|"WebSocket PCM 24kHz + Transcript"| AudioOut
    AudioOut -->|"15 Oculus Visemes + Energy (60fps)"| Avatar

    AiAPI --> GeminiFlash
    DataAPI --> GeminiFlash
    AuthAPI --> Adapter
    AdminAPI --> Adapter
    DataAPI --> Adapter
    Adapter <-->|"OAuth2 Drive API v3"| GDrive
    AuthAPI -->|"Email thông báo Admin"| Gmail
    AdminAPI -->|"Email cấp Access Code"| Gmail
```

### 3.2. Luồng Gọi Thoại Thời gian thực & Hybrid Lip-Sync

```mermaid
sequenceDiagram
    actor User as Người học
    participant Room as LiveRoom UI
    participant API as Vercel /api/live-token
    participant Live as Gemini Live WebSocket
    participant Player as PcmAudioPlayer + HybridQueue
    participant Stage as WebGL LivePortrait (60fps)

    User->>Room: Bấm Start Talking (hoặc chọn Topic)
    Room->>Player: warmUp() đồng bộ trong user gesture
    Room->>API: POST /api/live-token (avatarId)
    API-->>Room: { token, model, voiceName, vocabPlan }

    par Khởi động song song
        Room->>Live: Mở WSS BidiGenerateContentConstrained?access_token=...
        Room->>Room: Khởi tạo MicAudioCapture (AudioWorklet 16kHz, 40ms)
    end

    Live-->>Room: setupComplete
    Room->>Live: Gửi initialCue (lời chào / chủ đề)

    loop Hội thoại thời gian thực
        User->>Room: Nói tiếng Anh (hoặc xen tiếng Việt)
        Room->>Live: realtimeInput (Base64 PCM 16kHz, 640 mẫu/chunk)
        Live-->>Room: outputTranscription (text) + inlineData (PCM 24kHz)
        Room->>Player: pushTranscriptText(text) + enqueuePcm24kBase64(data)
        loop requestAnimationFrame (60fps)
            Stage->>Player: getAudioMetrics() tại (now - speakerLatency + 32ms)
            Player-->>Stage: 15 Oculus Visemes (Hybrid Acoustic + Phoneme) + Amplitude
            Stage->>Stage: SharpVisemeTransition + Superellipse Atlas Shader
        end
    end

    Note over User,Stage: Nếu người học ngắt lời (Barge-in)
    Live-->>Room: serverContent.interrupted
    Room->>Player: interrupt() (dừng nguồn âm, xóa hàng đợi, khép miệng tức thì)

    User->>Room: Bấm End Call
    Room->>API: POST /api/summarize (transcript, vocabPlan)
    Room->>API: POST /api/sessions (lưu lịch sử + memory + cập nhật SRS)
```

### 3.3. Luồng Tự Đăng ký & Duyệt Email 1 Chạm

```mermaid
sequenceDiagram
    actor Learner as Phụ huynh / Người học
    participant Gate as AccessCodeGate UI
    participant RegAPI as /api/auth/register
    participant Store as Google Drive (accounts.json)
    participant Mail as Gmail SMTP
    actor Admin as Quản trị viên (Phụ huynh)
    participant Approve as /admin/approve & /api/admin/approve-token

    Learner->>Gate: Điền Tên, Email, Nhóm tuổi, Ghi chú
    Gate->>RegAPI: POST /api/auth/register
    RegAPI->>RegAPI: Kiểm tra Honeypot, Rate Limit (IP & Email), Max 5 hồ sơ/email
    RegAPI->>Store: Tạo tài khoản status="pending", active=false
    RegAPI->>RegAPI: Ký HMAC Approval Token (TTL 7 ngày)
    RegAPI->>Mail: Gửi email tới Admin kèm link duyệt 1 chạm
    RegAPI-->>Gate: 201 Created (Chờ xác nhận)

    Admin->>Approve: Bấm nút "Xác nhận duyệt nhanh" trong Gmail (?token=...)
    Approve->>Approve: Verify HMAC Token & hạn 7 ngày
    Admin->>Approve: Xác nhận Approve (POST action="approve")
    Approve->>Store: Đổi status="active", sinh Access Code duy nhất (PREFIX-NNNN)
    Approve->>Mail: Gửi email Access Code + link tự điền (/?code=...) cho người học
    Learner->>Gate: Mở link tự điền mã -> POST /api/auth/login -> Vào học ngay
```

---

## 4. Pipeline Âm thanh Thời gian thực & Tối ưu Độ trễ (Gemini Live)

Toàn bộ cấu hình âm thanh và độ trễ nằm tại `app/src/lib/live/`:

### 4.1. Thu âm Micro (`audio-capture.ts` — `MicAudioCapture`)
- **Chống vọng âm (Anti-Echo):** Khởi tạo `getUserMedia` với `echoCancellation: true`, `noiseSuppression: true`, `autoGainControl: true`, `channelCount: 1` → cho phép trẻ nói thoải mái qua loa ngoài Samsung Pad/điện thoại mà không cần tai nghe.
- **Inline `AudioWorkletProcessor` (`pcm16k-processor`):** Nạp qua Blob URL (không cần file tĩnh riêng), chạy trên audio thread tách biệt UI:
  - Downsample tuyến tính từ native sample rate (44.1/48kHz) về chuẩn **16,000 Hz**.
  - Gom đủ **`640` mẫu (`LIVE_MIC_CHUNK_SAMPLES_16K` = `40 ms`)**, chuyển sang `Int16Array` (`< 0 ? * 0x8000 : * 0x7fff`), gửi ArrayBuffer zero-copy về main thread.
  - Tính RMS liên tục, throttle báo mức mic (`MIC_LEVEL_THROTTLE_MS = 50 ms`, ~20fps) để nuôi hiệu ứng sóng mic và gật đầu lắng nghe.
- Mã hóa Base64 theo khối `0x8000` bytes và stream qua `realtimeInput.mediaChunks` (`mimeType: "audio/pcm;rate=16000"`).

### 4.2. Cấu hình Độ trễ Thấp (`live-latency-config.ts`)
Được nhúng thẳng vào `liveConnectConstraints` khi cấp Ephemeral Token tại `/api/live-token`:
- `thinkingConfig: { thinkingBudget: 0 }` — tắt chuỗi suy nghĩ ẩn (chain-of-thought) của Gemini 2.5 để trả âm thanh tức thì.
- `automaticActivityDetection`:
  - `disabled: false`
  - `startOfSpeechSensitivity: START_SENSITIVITY_HIGH`
  - `endOfSpeechSensitivity: END_SENSITIVITY_HIGH`
  - `prefixPaddingMs: 120`
  - `silenceDurationMs`: **`550 ms`** cho nhóm `2-3`, `4-5`, `6-8`; **`350 ms`** cho nhóm `9-12`, `13+`.
- **Parallel Startup (`gemini-live-client.ts`):** `PcmAudioPlayer.warmUp()` chạy đồng bộ ngay trong sự kiện click; `MicAudioCapture.start()` chạy song song với quá trình bắt tay WebSocket `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained`.

### 4.3. Phát Âm thanh & Đồng bộ Trễ Loa (`audio-player.ts` — `PcmAudioPlayer`)
- Khởi tạo `AudioContext({ sampleRate: 24000 })` nối qua `AnalyserNode` (`fftSize = 256`, `smoothingTimeConstant = 0.55`).
- Mỗi gói Base64 PCM 24kHz được giải mã sang `Float32Array`, xếp lịch liên tục không ngắt quãng (`startAt = Math.max(now + 0.01, nextStartTime)`) và lưu vào hàng đợi `scheduledChunks` (tự động dọn các chunk cũ hơn `260 ms`).
- **Bù trễ Loa & Look-ahead thị giác:**
  - Đo `reportedLatency = audioCtx.baseLatency + audioCtx.outputLatency`; nếu `> 0.005s`, kẹp trong `[15 ms, 120 ms]`, ngược lại dùng mặc định `35 ms`.
  - Thời điểm âm thanh thực sự thoát khỏi loa: `speakerSyncTime = max(0, nowSec - speakerLatencySec)`.
  - Thời điểm trích xuất khẩu hình sớm: `lookaheadTime = speakerSyncTime + 0.032` (**`+32 ms` Visual Look-ahead** để mắt người cảm nhận môi khớp khít với sóng âm).
  - Cửa sổ phân tích: **`512` mẫu (~`21.3 ms` @ 24kHz)**.
- **Xử lý Ngắt lời (`interrupt()`):** Dừng tức thì mọi `AudioBufferSourceNode` đang phát, xóa sạch `scheduledChunks`, reset `RealtimeVisemeTracker` và `HybridVisemeQueue` về trạng thái im lặng (`sil = 1`) để miệng khép ngay lập tức.

---

## 5. Hệ thống Avatar Siêu thực 60fps & Động cơ Hybrid Lip-Sync

### 5.1. Danh mục 6 Nhân vật & 8 Giọng Gemini Live (`avatars.ts`)

| ID (`AvatarId`) | Tên hiển thị | Nhóm tuổi | Giọng mặc định | Voice Formant Profile | Màu chủ đạo | Chân dung gốc | Mouth Atlas (5×3 WebP) | 3D GLB Dự phòng |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| `puppy` | Buddy | `2–8` | `Puck` | `male` | `#F59E0B` | `/avatars/animal-puppy.png` | `puppy_visemes.webp` | — |
| `kitty` | Mimi | `2–8` | `Zephyr` | `female` | `#EC4899` | `/avatars/animal-kitty.png` | `kitty_visemes.webp` | — |
| `bear` | Bobo | `2–8` | `Charon` | `male` | `#B45309` | `/avatars/animal-bear.png` | `bear_visemes.webp` | — |
| `dino` | Pip | `2–8` | `Fenrir` | `male` | `#10B981` | `/avatars/animal-dino.png` | `dino_visemes.webp` | — |
| `teacher_emma` | Teacher Emma | `9–12`, `13+` | `Aoede` | `female` | `#4F46E5` | `/avatars/teacher-emma.png` | `teacher_emma_visemes.webp` | `teacher-emma.glb` |
| `teacher_leo` | Teacher Leo | `9–12`, `13+` | `Orus` | `male` | `#0284C7` | `/avatars/teacher-leo.png` | `teacher_leo_visemes.webp` | `teacher-leo.glb` |

> Danh sách đầy đủ 8 giọng Gemini Live hỗ trợ tùy chỉnh trong Admin (`voiceOverride`): `Puck`, `Zephyr`, `Charon`, `Fenrir`, `Aoede`, `Orus`, `Kore`, `Leda` (trong đó `Aoede`, `Zephyr`, `Kore`, `Leda` map sang formant `female`, các giọng còn lại sang `male`).

### 5.2. Động cơ Hybrid Text+Audio Phoneme Lip-Sync (15 Oculus Visemes)

15 kênh Oculus Visemes chuẩn: `sil`, `PP`, `FF`, `TH`, `DD`, `kk`, `CH`, `SS`, `nn`, `RR`, `aa`, `E`, `I`, `O`, `U`.

1. **Nhánh 1 — Phân tích Âm học PCM 24kHz (`pcm-viseme-analyzer.ts`):**
   - **Silence Gate:** `amplitude < 0.045` → trả ngay `sil = 1`.
   - **Pre-emphasis Filter:** `pre[i] = samples[i] - 0.94 * samples[i - 1]` + Zero-Crossing Rate (`preZcr`) để tách âm xì (`SS`, `CH`, `FF`, `TH`).
   - **6 Dải Formant Goertzel (cửa sổ Hann, trung bình 3 tần số tâm/dải)** hiệu chỉnh riêng theo phổ giọng:
     - `female`: `[250..470]`, `[600..890]`, `[1080..1600]`, `[1950..2720]`, `[3050..4200]`, `[4800..7200]` Hz.
     - `male`: `[190..380]`, `[470..720]`, `[880..1280]`, `[1580..2240]`, `[2600..3650]`, `[4200..6500]` Hz.
     - `neutral`: `[220..420]`, `[520..780]`, `[950..1400]`, `[1700..2400]`, `[2800..3850]`, `[4500..6800]` Hz.
   - **Phát hiện âm bật môi `PP` (3 nhánh):** Từ khoảng lặng (`prevAmp < 0.065 && delta > 0.13`), âm bật giữa câu (`recentPeak > 0.22 && prevAmp < recentPeak * 0.62 && delta > 0.085`), và âm mũi khép môi (*nasal bilabial murmur*).
   - **Conversational Openness Gating & Winner-Sharpening:** Tránh há miệng quá lớn ở âm lượng nói chuyện bình thường; phóng đại viseme thắng thế (`* 1.18`) và giảm các viseme phụ (`* 0.52`).
   - **Adaptive AGC & Làm mượt bất đối xứng (`RealtimeVisemeTracker`):** Tự hiệu chỉnh biên độ giọng nói theo `runningSpeechRms` (`tau = 1.1s`, kẹp `[0.075, 0.22]`); làm mượt tấn công nhanh (`tau = 18 ms`) và thả mượt (`tau = 52 ms`).

2. **Nhánh 2 — Dự đoán Âm vị từ Transcript (`english-phoneme-viseme.ts` — `HybridVisemeQueue`):**
   - `textToVisemeSequence(text)` chuyển chuỗi phụ đề tiếng Anh thời gian thực sang chuỗi Oculus Visemes (xử lý cụm 3 chữ `tch/dge/igh`, cụm 2 chữ `th/sh/ch/ph/wh/oo/ee/ea/oa/ow/...`, bỏ chữ `e` câm cuối từ, khử lặp liên tiếp).
   - Xếp hàng đợi tối đa `48` visemes (`STALE_ITEM_MS = 2200 ms`), thời lượng mặc định: phụ âm `58 ms`, nguyên âm (`aa, E, I, O, U`) `96 ms`, tự động bắt kịp (`1.12x` khi > 5 item, `1.32x` khi > 10 item), chỉ chạy đồng hồ khi tín hiệu âm thanh thực đang có tiếng (`amplitude >= 0.045 && sil < 0.65`).
   - **Hòa trộn Hybrid:** `textWeight = min(1, 0.52 + amplitude * 0.45)`. Viseme mục tiêu được tính bằng `acoustic * 0.42 + textWeight * 0.72`, các viseme khác nhân `0.55`. Khi hàng đợi trống hoặc im lặng → tự động chuyển về 100% acoustic.

3. **Bộ điều khiển Chuyển tiếp Sắc nét (`viseme-transition.ts` — `SharpVisemeTransitionController`):**
   - Giữ khẩu hình tối thiểu `38 ms` (`SYLLABLE_HOLD_MS`) để tránh rung giật; cho phép phụ âm mạnh (`PP >= 0.55`, `SS/FF >= 0.65`) ngắt sớm sau `18 ms` (`CONSONANT_PREEMPT_HOLD_MS`).
   - Nội suy mượt bằng đường cong **Smoothstep** `t²(3 - 2t)` trong `36 ms` (`MICRO_DISSOLVE_MS`) và khép tức thì về slot `0` khi im lặng (`amplitude < 0.042 || sil >= 0.65`).

### 5.3. Trình Kết xuất WebGL LivePortrait (`PhotorealisticLivePortraitStage.tsx`)
Áp dụng làm trình kết xuất mặc định cho **toàn bộ 6 nhân vật** (riêng 4 bạn thú được bọc thêm trong `AnimalAvatar3D.tsx` với chuyển động nhún nhẹ `bounceY` và co giãn `pulseScale` đồng bộ biên độ âm thanh):
- **Tài nguyên siêu nhẹ:** Mỗi nhân vật dùng 3 texture nạp ở `THREE.NoColorSpace` (giữ trọn dải màu gốc sRGB, tránh tối midtone 2.2x): ảnh gốc `uBaseTex`, Mouth Sprite Atlas 5×3 `uAtlasTex` (180–235 KB WebP), và ảnh nhắm mắt `uBlinkTex`.
- **Shader GLSL 60fps (`PlaneGeometry(2,2)`):**
  - **Depth-Map 3D Parallax & Chuyển động đầu/cổ:** Xoay nghiêng quanh khớp cổ `(0.5, 0.74)`, nhịp thở ngực/vai, nhướng mày khi hỏi (`curious`/`surprised`), vi chuyển động tròng mắt (*iris micro-saccades*) và ánh sáng lấp lánh giác mạc (*catchlight shimmer*).
  - **Mặt nạ Miệng Superellipse chống Ghosting & chống Cắt cằm:** Sử dụng vùng cắt mở rộng xuống dưới cằm (`VISEME_ATLAS_CROPS` trong `portrait-landmarks.ts`) kết hợp mặt nạ superellipse (`center (0.5, 0.56)`, `half (0.45, 0.39)`, mũ `2.6`, feather `0.78..0.99`), trộn 2 slot viseme liên tiếp + hạ cằm liên tục (tự tắt trên slot khép miệng `0/1` để chống *anti-double-warp*).
  - **Chớp mắt Độc lập:** Chỉ áp dụng `uBlinkTex` trong vùng elip mắt trái/phải (`uLeftEye`, `uRightEye`), hỗ trợ nháy mắt kép (*double-blink*) ở mỗi chu kỳ thứ 4 (`computeBlinkWeight`, chu kỳ `3.6s`).
  - **4-Emotion State Machine (`emotion-engine.ts`):** Tự động nhận diện 4 cảm xúc `friendly`, `happy`, `thinking`, `surprised` từ thẻ cảm xúc hoặc ngữ nghĩa lời nói AI (tự reset pill sau `3000 ms`).
- **Tự động Fallback an toàn:** Nếu trình duyệt lỗi WebGL, lỗi nạp texture hoặc xảy ra `webglcontextlost`, hệ thống tự động lùi về **`LivePortrait25DStage.tsx`** (CSS 3D Perspective + 4 khung miệng chuyển tiếp tuần tự) để buổi học không bao giờ gián đoạn.

### 5.4. Trình Kết xuất 3D GLB Dự phòng & Pipeline Công cụ (`scripts/**`)
- **`TalkingHead3DStage.tsx`:** Sẵn sàng render file `.glb` (`teacher-emma.glb` ~3.2 MB, `teacher-leo.glb` ~2.8 MB) với `GLTFLoader` + `MeshoptDecoder`, 52 ARKit Blendshapes + 15 Oculus Visemes, `MeshPhysicalMaterial` mô phỏng da/mắt/tóc kiểu Donghua/Pixar, ánh sáng 3 điểm studio + `RoomEnvironment` PMREM, tự động hạ tay T-pose và tự đóng khung camera bán thân.
- **3 Script công cụ tự động hóa (`app/scripts/`):**
  1. `build-viseme-atlas.mjs`: Căn chỉnh tự động ảnh khẩu hình theo vùng mắt/mũi bằng thuật toán SAD 2 tầng (`±18px` bước 2 → `±2px` bước 1), cân bằng sắc độ viền `20px` (kẹp `[0.92, 1.08]`), tổng hợp các viseme thiếu (blend tuyến tính & radial lip-pucker warp cho `U`) và đóng gói thành WebP 5×3 (`quality: 90`).
  2. `optimize-glb-avatar.mjs`: Tối ưu file `.glb` thô (~14 MB → ~2.8–3.2 MB) qua `dedup` → `prune` → nén texture WebP (`2048px` cho mặt/mắt, `1024px` cho phần còn lại) → nén hình học `Meshopt`.
  3. `verify-glb-avatar.mjs`: Kiểm định nhị phân header GLB xác nhận đủ xương (`Head/Neck/Spine`), core ARKit morphs và 15 Oculus Visemes.

---

## 6. Kiến trúc Bảo mật & Phòng thủ Đa lớp

### 6.1. Zero Secret Leakage & Ephemeral Token
- Toàn bộ 13 biến môi trường nhạy cảm (`GEMINI_API_KEY`, `ADMIN_PASSWORD`, `SESSION_SECRET`, bộ 4 khóa OAuth2 Google Drive, bộ SMTP Gmail) **chỉ tồn tại trên server** (Vercel Environment Variables hoặc `.env.local` bị `.gitignore`).
- Trình duyệt **không bao giờ nhận `GEMINI_API_KEY`**. Thay vào đó, `/api/live-token` tạo **Ephemeral Token** qua `@google/genai` (`apiVersion: "v1alpha"`) với ràng buộc cứng:
  - `uses: 1` (chỉ mở được duy nhất 1 phiên WebSocket).
  - `newSessionExpireTime: +2 phút` (phải kết nối trong vòng 2 phút).
  - `expireTime: +30 phút` (thời lượng tối đa mỗi phiên).
  - `liveConnectConstraints` khóa cứng model, giọng nói, `systemInstruction` và cấu hình VAD ngay từ server.

### 6.2. Xác thực, Ký Token & Thu hồi Phiên Tức thì (`auth.ts`)
- **Định dạng Cookie Token:** `<base64url(JSON)>.<base64url(HMAC-SHA256)>` ký bằng `SESSION_SECRET`, kiểm tra chữ ký bằng `crypto.timingSafeEqual` (chống *timing attack*) và đối chiếu hạn `exp`.
  - Cookie người học: `eng_teacher_learner` (`httpOnly: true`, `sameSite: "lax"`, `secure: production`, TTL `30 ngày`).
  - Cookie quản trị: `eng_teacher_admin` (`httpOnly: true`, `sameSite: "lax"`, `secure: production`, TTL `7 ngày`).
- **So sánh Mật khẩu Admin không lộ độ dài (`verifySecretString`):** Băm SHA-256 cả chuỗi nhập vào lẫn `ADMIN_PASSWORD` trước khi so sánh bằng `crypto.timingSafeEqual`.
- **Thu hồi Phiên Tức thì (`sessionVersion`):** Mỗi tài khoản có bộ đếm `sessionVersion`. Khi phụ huynh thực hiện `rotate_code` hoặc đổi `accessCode`, `sessionVersion` tăng `+1` → mọi thiết bị cũ mang cookie phiên bản cũ bị từ chối ngay ở lần gọi API kế tiếp và tự xóa cookie.
- **Approval Token 1 chạm:** Ký HMAC-SHA256 với `purpose: "approve_registration"`, `accountId`, TTL `7 ngày` — không thể giả mạo hay đổi mục đích sử dụng.

### 6.3. Giới hạn Tần suất (Rate Limiting) & Chống Spam (`rate-limit.ts`)
Sử dụng bộ đếm trượt (*sliding window*) trong bộ nhớ (tự dọn bucket quá hạn khi > 500 keys), xác định IP qua `x-forwarded-for` / `x-real-ip` (cắt tối đa 64 ký tự):

| Endpoint | Khóa Rate Limit | Hạn mức | Cửa sổ | Phản hồi khi vượt |
| :--- | :--- | :---: | :---: | :--- |
| `POST /api/auth/login` | `learner-login:${ip}` | 15 req | 10 phút | `429` + `Retry-After` |
| `POST /api/auth/register` | `reg:ip:${ip}` & `reg:email:${email}` | 5 req (IP) / 3 req (Email) | 15 phút | `429` |
| `POST /api/admin/login` | `admin-login:${ip}` | 10 req | 15 phút | `429` + `Retry-After` |
| `POST /api/live-token` | `live-token:${accountId}` | 15 req | 10 phút | `429` + `Retry-After` |
| `POST /api/sessions` | `sessions:${accountId}` | 20 req | 10 phút | `429` + `Retry-After` |
| `POST /api/summarize` | `summarize:${accountId}` | 15 req | 10 phút | `429` + `Retry-After` |
| `POST /api/translate` | `translate:${accountId}` | 40 req | 10 phút | `429` + `Retry-After` |
| `PATCH /api/vocab/progress` | `vocab-patch:${accountId}` | 60 req | 10 phút | `429` + `Retry-After` |

- **Biện pháp chống bot đăng ký:** Trường ẩn **Honeypot (`website`)** (nếu bot điền vào → trả `200 OK` giả mà không ghi dữ liệu hay gửi email) + giới hạn cứng tối đa **5 hồ sơ/địa chỉ email** (`MAX_PROFILES_PER_EMAIL = 5`).

### 6.4. HTTP Security Headers & Vệ sinh Dữ liệu (`next.config.ts`)
Áp dụng toàn cục cho mọi route `/(.*)`:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY` (chống Clickjacking)
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), geolocation=(), microphone=(self)` (chỉ cấp quyền micro cho chính origin, khóa camera & định vị)
- `X-DNS-Prefetch-Control: off`
- **Vệ sinh đầu vào:** Escape toàn bộ HTML khi tạo email (`escapeHtml`), giới hạn cứng độ dài mọi trường (`name <= 60`, `email <= 160`, `registerNote <= 200`, `todayHint <= 400`, `translate text <= 1000`, `transcript <= 200` lượt × `1500` ký tự, `customWords <= 50` từ).

---

## 7. Đặc tả API Contract Đầy đủ (15 Endpoints)

### 7.1. Nhóm Xác thực & Đăng ký Người học (4 Endpoints)

| Method & Path | Xác thực | Request Payload / Query | Response Thành công | Mã Lỗi Chính |
| :--- | :---: | :--- | :--- | :--- |
| `POST /api/auth/login` | Public (RL 15/10m) | `{ accessCode }` | `200 { account }` + set cookie `eng_teacher_learner` (30d) | `400` thiếu mã, `401` sai mã, `403` chờ duyệt/bị khóa, `429` |
| `POST /api/auth/logout` | Public | — | `200 { ok: true }` + xóa cookie `eng_teacher_learner` | — |
| `GET /api/auth/me` | Learner Cookie | — | `200 { storageMode, account }` hoặc `{ account: null }` (tự xóa cookie nếu bị thu hồi) | — |
| `POST /api/auth/register` | Public (RL IP/Email) | `{ name, email, ageGroup, registerNote?, website? }` | `201 { ok: true, accountId, emailSent, message }` | `400` sai định dạng / vượt 5 hồ sơ, `429` |

### 7.2. Nhóm Quản trị Phụ huynh & Duyệt Tài khoản (6 Endpoints)

| Method & Path | Xác thực | Request Payload / Query | Response Thành công | Mã Lỗi Chính |
| :--- | :---: | :--- | :--- | :--- |
| `GET /api/admin/login` | Admin Cookie (tùy chọn) | — | `200 { authenticated, storageMode?, hasGeminiKey?, hasEmailConfig? }` | — |
| `POST /api/admin/login` | Public (RL 10/15m) | `{ password }` | `200 { authenticated: true }` + set cookie `eng_teacher_admin` (7d) | `401` sai mật khẩu, `429` |
| `POST /api/admin/logout` | Public | — | `200 { ok: true }` + xóa cookie `eng_teacher_admin` | — |
| `GET /api/admin/accounts` | Admin Cookie | — | `200 { accounts, storageMode }` | `401` |
| `POST /api/admin/accounts` | Admin Cookie | `{ name, email?, ageGroup?, defaultAvatar?, voiceOverride?, accessCode?, interests?, todayHint?, sendEmail? }` | `201 { account, emailResult }` | `400`, `401` |
| `PATCH /api/admin/accounts/[id]` | Admin Cookie | `{ action?: "approve"\|"resend_email"\|"rotate_code", ...fields }` | `200 { account, emailResult }` | `400`, `401`, `404` |
| `DELETE /api/admin/accounts/[id]` | Admin Cookie | — | `200 { ok: true }` | `401`, `404` |
| `GET /api/admin/approve-token` | HMAC Approval Token | `?token=...` | `200 { account }` (dữ liệu rút gọn an toàn) | `400` token lỗi/hết hạn, `404` |
| `POST /api/admin/approve-token` | HMAC Approval Token | `{ token, action?: "approve"\|"reject" }` | `200 { ok, alreadyApproved?, emailResult?, loginUrl?, account? }` | `400`, `404`, `409` (reject tài khoản không phải pending) |
| `GET /api/admin/vocab/[accountId]` | Admin Cookie | — | `200 { account, progress, units, stats }` | `401`, `404` |
| `PATCH /api/admin/vocab/[accountId]` | Admin Cookie | `{ action: "set_unit"\|"set_placement"\|"set_word_status"\|"add_custom_word"\|"remove_custom_word"\|"generate_unit", ... }` | `200 { progress, units, stats }` | `400`, `401`, `404`, `409` (trùng từ), `500` |

### 7.3. Nhóm Học tập, AI & Lịch sử (5 Endpoints)

| Method & Path | Xác thực | Request Payload / Query | Response Thành công | Mã Lỗi Chính |
| :--- | :---: | :--- | :--- | :--- |
| `POST /api/live-token` | Learner Cookie (RL 15/10m) | `{ avatarId? }` | `200 { token, model, voiceName, avatarId, expiresAt, vocabPlan }` | `401`, `403`, `429`, `503` (thiếu Gemini key) |
| `GET /api/sessions` | Admin hoặc Learner | `?accountId=...` (Admin) | `200 { sessions }` (tối đa 30 buổi gần nhất) | `401` |
| `POST /api/sessions` | Learner Cookie (RL 20/10m) | `{ id?, avatarId, startedAt, endedAt, durationSec, topicSelected?, transcript, summary?, vocabEvaluation? }` | `201 { session, vocabStats }` (lưu session + cập nhật memory tối đa 10 mục + cập nhật SRS) | `401`, `429` |
| `POST /api/summarize` | Learner Cookie (RL 15/10m) | `{ transcript, vocabPlan? }` | `200 { summary, vocabEvaluation }` (luôn trả fallback an toàn, không crash UI) | `401`, `429` |
| `POST /api/translate` | Learner Cookie (RL 40/10m) | `{ text }` (≤ 1000 ký tự) | `200 { translation }` | `400`, `401`, `429`, `503` |
| `GET /api/vocab/progress` | Learner Cookie | — | `200 { stats, progress, units, todayHint }` | `401` |
| `PATCH /api/vocab/progress` | Learner Cookie (RL 60/10m) | 6 action như Admin Vocab + `"set_today_hint"` (`todayHint <= 400`) | `200 { stats, progress, units, todayHint }` | `400`, `401`, `404`, `409`, `429` |

---

## 8. Kiến trúc Lưu trữ & Lược đồ Dữ liệu (Storage & Data Schemas)

### 8.1. Cơ chế `StorageAdapter` (`src/lib/storage/**`)
Hàm singleton `getStorage()` tự động chọn tầng lưu trữ tại thời điểm khởi chạy:
- **Production (`mode: "google-drive"`):** Khi đủ 4 biến `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `GOOGLE_DRIVE_FOLDER_ID` → dùng `GoogleDriveStorage` (Google Drive API v3 OAuth2).
- **Local Dev (`mode: "local"`):** Khi thiếu bất kỳ biến nào → tự động dùng `LocalFileStorage` lưu tại `<cwd>/.local-data/` (đã được `.gitignore`).

```text
AI-English-Teacher-Data/                  # Thư mục gốc trên Google Drive (hoặc .local-data/)
├── accounts.json                         # Danh sách toàn bộ tài khoản, Access Code, sở thích, todayHint
└── sessions/                             # Tự động tạo & cache folderId trên Drive
    ├── <accountId>_memory.json           # Trí nhớ rút gọn (tối đa 10 ghi chú buổi gần nhất)
    ├── <accountId>_vocab.json            # Trạng thái SRS từng từ, Placement, Custom Words, AI Units
    └── <accountId>_<YYYY-MM-DD>.json     # Mảng các buổi trò chuyện trong ngày (transcript + summary)
```

### 8.2. Lược đồ Dữ liệu Cốt lõi (`src/lib/types.ts`)

```typescript
// 1. Hồ sơ tài khoản (accounts.json)
interface Account {
  id: string;                             // "acc_<12hex>"
  name: string;
  ageGroup: "2-3" | "4-5" | "6-8" | "9-12" | "13+";
  defaultAvatar: AvatarId;
  voiceOverride: GeminiVoiceName | null;
  accessCode: string;                     // "PREFIX-NNNN" (rỗng khi đang pending)
  active: boolean;
  status?: "pending" | "active" | "disabled";
  email?: string;
  registerNote?: string;
  sessionVersion?: number;                // Tăng +1 khi xoay mã để thu hồi phiên cũ
  approvedAt?: string;
  interests: string[];
  todayHint: string;                      // Ghi chú chủ đề hôm nay từ phụ huynh
  createdAt: string;
  updatedAt: string;
}

// 2. Tiến độ từ vựng & SRS (<accountId>_vocab.json)
interface VocabProgress {
  accountId: string;
  ageGroup: AgeGroup;
  placementStatus: "pending" | "completed" | "skipped";
  currentUnitId: string;
  wordStates: Record<string, {
    wordId: string;
    word: string;
    status: "new" | "learning" | "mastered";
    exposures: number;
    correctUses: number;
    lastPracticedAt?: string;
    nextReviewAt?: string;                // ISO timestamp tính theo [0, 1, 3, 7, 14] ngày
    reviewStage: number;                  // 0..4
  }>;
  customWords: Array<{ id: string; word: string; viMeaning?: string; addedAt: string; source: "parent" }>;
  generatedUnits?: CurriculumUnit[];      // Level 4: AI Expansion Units
  placementNote?: string;
  updatedAt: string;
}

// 3. Bản ghi buổi trò chuyện (<accountId>_<YYYY-MM-DD>.json)
interface SessionRecord {
  id: string;                             // "sess_<12hex>"
  accountId: string;
  avatarId: AvatarId;
  startedAt: string;
  endedAt: string;
  durationSec: number;
  topicSelected?: string;
  transcript: Array<{ role: "user" | "assistant"; text: string; timestamp: string; viTranslation?: string }>;
  summary?: {
    greatJob: string[];                   // Tối đa 3 điểm tốt
    tipsAndNewWords: string[];            // Tối đa 3 từ mới / gợi ý cải thiện
    shortMemoryNote: string;              // Nạp vào <accountId>_memory.json
    vocabPracticed?: Array<{ wordId: string; word: string; outcome: "heard" | "repeated" | "used_independently" }>;
    unitProgressNote?: string;
  };
}
```

---

## 9. Thiết kế Giao diện Người dùng, Design System & PWA

### 9.1. Hệ thống Design Tokens & PWA (`layout.tsx`, `globals.css`, `manifest.json`)
- **Typography (`next/font/google`):**
  - Nhóm trẻ nhỏ (`playful`, 2–8 tuổi): **`Nunito`** (`600, 700, 800, 900`) — bo tròn thân thiện, dễ đọc.
  - Nhóm trẻ lớn & người lớn (`modern`, 9–12 & 13+): **`Plus Jakarta Sans`** (`400, 500, 600, 700`) — hiện đại, gọn gàng.
- **Responsive & Adaptive Theme:** Thiết kế ưu tiên màn hình dọc/ngang của Samsung Pad, điện thoại và PC Windows; tự động chuyển bảng màu ấm vui nhộn (`playful`) sang tối giản thanh lịch (`modern`) theo `account.ageGroup`.
- **Chuyển động CSS (`globals.css`):** `.animate-float-slow` (3.6s), `.animate-breathe` (4s), `.animate-pulse-ring` (2s).
- **Cài đặt PWA (`public/manifest.json`):** `display: "standalone"`, `short_name: "English Buddy"`, `theme_color: "#4F46E5"`, `background_color: "#FFFDF7"`, `orientation: "any"`, icon `512x512` `any maskable`, hỗ trợ `appleWebApp.capable`.

### 9.2. Đặc tả 6 Màn hình & Modal Chính

1. **Màn hình Cổng Truy Cập (`AccessCodeGate.tsx` — `/` khi chưa đăng nhập):**
   - Hai tab rõ ràng: **Sign In** (nhập Access Code viết hoa, tự điền sẵn từ tham số `/?code=...` trong email) và **Register** (tự đăng ký tài khoản mới gồm Tên, Email, Nhóm tuổi, Ghi chú). Góc trên phải có lối tắt `Parents` dẫn tới `/admin`.
2. **Phòng Trò Chuyện Chính (`LiveRoom.tsx` — `/` khi đã đăng nhập):**
   - **Header tinh gọn:** Lời chào theo tên, nút **Lộ trình** (ẩn khi đang gọi để tránh bấm nhầm), nút **Subtitles On/Off** (ẩn với nhóm `2-3`), link `/admin`, nút **Switch** (đăng xuất chuyển tài khoản nhanh trên máy dùng chung).
   - **Pre-call Bar:** Thanh tiến độ Unit hiện tại, nút xem lại tổng kết vừa rồi, và **Avatar Switcher** cho phép đổi nhanh nhân vật trong cùng nhóm tuổi.
   - **Sân khấu Avatar trung tâm:** `AnimalAvatar3D` (`296px`/`284px`) hoặc `TeacherAvatar` (`292px`) chạy `requestAnimationFrame` 60fps chỉ khi `isInCall` (tiết kiệm pin lúc nhàn rỗi).
   - **Thanh điều khiển cuộc gọi:** Nút lớn **Start Talking / End Call**, đồng hồ `MM:SS`, nút **Slower** (giữ nhịp nói chậm), nút **Repeat** (ẩn với `2-3`), nút **Mute / Unmute**.
   - **Lưới 4 Thẻ Chủ đề Nhanh:** Chạm vào thẻ khi chưa gọi sẽ mở cuộc gọi với đúng chủ đề đó; chạm khi đang gọi sẽ gửi cue chuyển chủ đề tức thì.
   - **Khung Phụ đề Tiếng Anh:** Cuộn tự động bên trong khung cố định (`max-h-72`, không làm giật trang), kèm nút **VI** trên từng lượt thoại để dịch tiếng Việt theo yêu cầu qua `/api/translate`.
3. **Thẻ Tổng kết Cuối buổi (`SessionSummaryCard.tsx`):**
   - Tự động hiển thị sau khi kết thúc buổi học với nhóm `9-12` & `13+`: gồm mục *Great Job*, *Tips & New Words*, nhãn từ vựng đã thực hành (`used_independently` / `repeated` / `heard`), ghi chú tiến độ Unit và nút dịch tiếng Việt toàn thẻ.
4. **Modal Lộ trình Từ vựng & Ghi chú Phụ huynh (`VocabRoadmapModal.tsx`):**
   - **Parent Math Gate:** Đối với trẻ `2-3`, `4-5`, `6-8`, yêu cầu giải phép cộng nhanh (`a + b = ?`, `a ∈ [4..9]`, `b ∈ [3..8]`) để tránh bé bấm đổi cài đặt.
   - Gồm 4 thẻ thống kê (Unit hiện tại, Tổng từ đã thuộc, Từ đến hạn ôn SRS, Trạng thái Placement), ô sửa **Ghi chú hôm nay**, quản lý **Từ ưu tiên của phụ huynh**, nút **Tạo Unit AI (+10 từ)**, và danh sách Accordion 3–4 Level cho phép chuyển Unit hoặc chạm đổi trạng thái từng từ (`new → learning → mastered`).
5. **Trang Quản trị Phụ huynh (`/admin` — `admin/page.tsx` + `AdminVocabPanel.tsx`):**
   - Đăng nhập bằng `ADMIN_PASSWORD`, hiển thị badge trạng thái hạ tầng (`Google Drive` / `Local Dev`, `Gemini API`, `Gmail SMTP`).
   - **4 Tab quản trị:** (1) **Accounts** (lọc `all/pending/active/disabled`, tìm kiếm, duyệt/từ chối, sao chép mã, gửi lại email, xoay mã thu hồi phiên, khóa/mở, tạo mới thủ công); (2) **Today's Hints** (cập nhật nhanh ghi chú hôm nay cho từng tài khoản); (3) **Vocab Roadmap** (quản lý lộ trình/từ tùy chỉnh/AI Unit cho từng tài khoản); (4) **History** (xem lịch sử 30 buổi gần nhất, tóm tắt AI và bản chép lời thoại).
6. **Trang Duyệt 1 Chạm từ Email (`/admin/approve` — `admin/approve/page.tsx`):**
   - Đọc `?token=...`, hiển thị thông tin người đăng ký và 2 nút **Approve** / **Reject** mà không cần đăng nhập lại trang Admin; sau khi duyệt hiển thị ngay Access Code mới cấp và trạng thái gửi email.

---

## 10. Công nghệ, Cấu trúc Mã nguồn, Kiểm thử & Quy trình Vận hành

### 10.1. Tech Stack Thực tế (`app/package.json`)

| Lớp | Thư viện / Công nghệ | Phiên bản | Vai trò |
| :--- | :--- | :---: | :--- |
| **Framework** | `next` (App Router), `react`, `react-dom` | `15.3.0` / `19.1.0` | Frontend PWA + Serverless API Routes |
| **Ngôn ngữ & Style** | `typescript`, `tailwindcss`, `@tailwindcss/postcss`, `lucide-react` | `5.8.0` / `4.1.0` / `0.511.0` | Type-safe toàn dự án, UI responsive |
| **Voice & Text AI** | `@google/genai` | `^1.28.0` | Gemini Live Ephemeral Token + Gemini 2.5 Flash |
| **Đồ họa WebGL / 3D** | `three`, `@types/three` | `^0.187.0` | WebGL LivePortrait Shader & 3D GLB Talking Head |
| **Lưu trữ & Email** | `googleapis`, `nodemailer` | `^144.0.0` / `^10.6.6` | Google Drive API v3 & Gmail SMTP |
| **Tối ưu Tài nguyên** | `sharp`, `@gltf-transform/*`, `meshoptimizer` | `^0.35.6` / `^4.5.1` / `^1.3.0` | Đóng gói 15-viseme WebP atlas & nén `.glb` |
| **Kiểm thử & Lint** | `vitest`, `eslint`, `eslint-config-next` | `^3.1.0` / `^9.25.0` | Unit tests & kiểm tra chuẩn mã nguồn |

### 10.2. Cấu trúc Thư mục Dự án

```text
4. Học tiêng anh của con/
├── AGENTS.md                         # Quy tắc Auto-Release & Thẩm mỹ Avatar của dự án
├── README.md                         # Giới thiệu tổng quan dự án
├── docs/
│   ├── tech-document-final.md        # Tài liệu đặc tả hoàn chỉnh (Tài liệu này)
│   ├── SPEC.md                       # Đặc tả bản v1.1 (tham chiếu lịch sử)
│   ├── 3d-talking-head-spec.md       # Đặc tả nhánh 3D GLB (tham chiếu lịch sử)
│   └── SETUP_AND_DEPLOY.md           # Hướng dẫn cài đặt, OAuth2 Drive, Gmail & Vercel
└── app/
    ├── next.config.ts                # Security Headers & cấu hình Next.js
    ├── .env.example                  # Mẫu 13 biến môi trường
    ├── public/
    │   ├── manifest.json             # PWA Manifest
    │   ├── avatars/                  # 6 ảnh gốc + atlases/ (6 file 15-viseme WebP) + frames/
    │   └── models/                   # teacher-emma.glb, teacher-leo.glb (đã nén Meshopt+WebP)
    ├── scripts/                      # build-viseme-atlas.mjs, optimize-glb-avatar.mjs, verify-glb-avatar.mjs
    └── src/
        ├── app/                      # Pages (/, /admin, /admin/approve) + 15 API routes (/api/**)
        ├── components/               # AccessCodeGate, LiveRoom, SessionSummaryCard, VocabRoadmapModal, AdminVocabPanel
        │   └── avatars/              # PhotorealisticLivePortraitStage, TeacherAvatar, AnimalAvatar3D, TalkingHead3DStage, LivePortrait25DStage
        └── lib/                      # auth, rate-limit, email, pedagogy, topics, avatars, avatar-expression, types
            ├── live/                 # gemini-live-client, audio-capture, audio-player, live-latency-config, pcm-viseme-analyzer, english-phoneme-viseme
            ├── storage/              # index, drive, local, types
            ├── three/                # live-portrait-driver, portrait-landmarks, arkit-face-driver, emotion-engine, viseme-transition
            └── vocab/                # curriculum (750 từ), engine (SRS), generator (AI Unit)
```

### 10.3. Hệ thống Kiểm thử Tự động (Vitest)
Tổng cộng **14 file test** gồm **69 test cases** (`22 describe blocks`), chạy bằng `npm test`:
- **Bảo mật, Đăng ký & Lưu trữ (3 file, 12 tests):** `registration.test.ts` (6), `security.test.ts` (3), `storage-auth.test.ts` (3) — kiểm định HMAC token, `sessionVersion`, constant-time password, rate limiting, `LocalFileStorage` CRUD.
- **Sư phạm & Từ vựng SRS (2 file, 10 tests):** `pedagogy.test.ts` (3), `vocab/engine.test.ts` (7) — kiểm định invariant 15×10 = 150 từ/nhóm tuổi, placement, SRS intervals, 80% auto-advance, AI unit, system instruction.
- **Gemini Live & Hybrid Lip-Sync (3 file, 12 tests):** `live-latency-config.test.ts` (3), `pcm-viseme-analyzer.test.ts` (7), `english-phoneme-viseme.test.ts` (2).
- **Avatar, Biểu cảm & WebGL/ARKit Drivers (6 file, 35 tests):** `avatar-expression.test.ts` (14), `avatars.test.ts` (5), `arkit-face-driver.test.ts` (4), `emotion-engine.test.ts` (3), `live-portrait-driver.test.ts` (5), `viseme-transition.test.ts` (4).

### 10.4. Cấu hình Biến Môi trường & Quy trình Phát hành (Auto-Release Protocol)

| Nhóm | Biến Môi trường | Bắt buộc | Mô tả |
| :--- | :--- | :---: | :--- |
| **Gemini AI** | `GEMINI_API_KEY` | Có | Khóa API từ Google AI Studio (chỉ lưu trên server) |
| | `GEMINI_LIVE_MODEL` | Tùy chọn | Mặc định `gemini-2.5-flash-native-audio-preview-12-2025` |
| | `GEMINI_TEXT_MODEL` | Tùy chọn | Mặc định `gemini-2.5-flash` |
| **Bảo mật** | `ADMIN_PASSWORD` | Có | Mật khẩu trang quản trị `/admin` |
| | `SESSION_SECRET` | Có | Chuỗi bí mật ≥ 32 ký tự ký HMAC Cookie & Approval Token |
| **Google Drive** | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `GOOGLE_DRIVE_FOLDER_ID` | Production | Kết nối thư mục JSON trên Google Drive cá nhân (bỏ trống khi dev sẽ dùng `.local-data/`) |
| **Gmail SMTP** | `SMTP_GMAIL_USER`, `SMTP_GMAIL_APP_PASSWORD`, `ADMIN_NOTIFY_EMAIL`, `APP_BASE_URL` | Khuyến nghị | Tự động gửi email thông báo duyệt & gửi Access Code |

**Quy trình Phát hành Chuẩn (theo `AGENTS.md`):**
1. Kiểm định chất lượng: `npm test` (100% pass) → `npm run lint` (0 lỗi/0 cảnh báo) → `npm run build` (build production thành công) + kiểm tra trực quan trình duyệt nếu có thay đổi UI/Avatar.
2. Kiểm tra `git status` (tuyệt đối không commit `.env.local` hay `.local-data/`), commit theo chuẩn Semantic Commit và `git push origin main`.
3. Xác minh bản deploy Production trên Vercel (`app/.vercel/project.json` → `antigravity-project-app`) đã live tại `https://antigravity-project-app-ten.vercel.app`.

---

## 11. Giới hạn Hiện tại, Nợ Kỹ thuật & Lộ trình Nâng cấp (Future Roadmap)

### 11.1. Giới hạn Hiện tại & Nợ Kỹ thuật (Known Limitations & Tech Debt)
1. **In-Memory Rate Limiter trên Serverless:** `src/lib/rate-limit.ts` lưu bộ đếm trong RAM của từng instance Vercel Serverless; khi traffic cao hoặc cold-start sinh nhiều instance, giới hạn tần suất không đồng bộ tuyệt đối giữa các instance.
2. **Tranh chấp Ghi đồng thời (Concurrency) trên Google Drive JSON:** `accounts.json` và `<accountId>_<date>.json` sử dụng cơ chế đọc-sửa-ghi trực tiếp không có khóa lạc quan (ETag/optimistic locking). Với quy mô gia đình nhỏ rất ổn định, nhưng nếu nhiều quản trị viên hoặc nhiều thiết bị cùng ghi đồng thời cùng 1 file có thể xảy ra ghi đè.
3. **Thiếu Header `Content-Security-Policy` (CSP) & Cờ `secure` ở Route Logout:** `next.config.ts` đã có 5 security header quan trọng nhưng chưa cấu hình CSP chặt cho WebSocket/WebGL; đồng thời 2 route `/api/auth/logout` và `/api/admin/logout` khi xóa cookie đang bỏ qua thuộc tính `secure: NODE_ENV === "production"` (nên đồng bộ với route login).
4. **Độ phủ Integration Test:** 69 unit tests hiện tại phủ tốt lõi thuật toán, nhưng chưa có integration/route-handler test trực tiếp cho 15 API routes, `GoogleDriveStorage`, `topics.ts` và `vocab/generator.ts`.
5. **Bản quyền Model 3D `.glb` Dự phòng:** Hai file `.glb` dự phòng (`teacher-emma.glb`, `teacher-leo.glb`) thuộc hệ sinh thái CC BY-NC 4.0 (miễn phí cho gia đình/phi thương mại). Nếu thương mại hóa sản phẩm và bật chế độ 3D GLB, cần thay bằng model có giấy phép thương mại hoặc CC0 (không ảnh hưởng đến chế độ mặc định WebGL LivePortrait).

### 11.2. Lộ trình Nâng cấp Đề xuất (Future Roadmap)
- **Ngắn hạn (Hardening & Quality):**
  - Bổ sung `Content-Security-Policy` tương thích `wss://generativelanguage.googleapis.com` & Blob `AudioWorklet`, chuẩn hóa `secure` flag ở 2 route logout.
  - Viết bộ integration test với mock `StorageAdapter` & mock `@google/genai` cho toàn bộ 15 API routes.
  - Bổ sung cảnh báo runtime nếu triển khai production mà vẫn dùng fallback `SESSION_SECRET` / `ADMIN_PASSWORD`.
- **Trung hạn (Learning Experience):**
  - Biểu đồ thống kê tiến độ hàng tuần/tháng cho phụ huynh (số phút nói tiếng Anh, chuỗi ngày học *streak*, tỷ lệ từ vựng lên `mastered`).
  - Hỗ trợ phát âm mẫu từng từ vựng ngay bên trong `VocabRoadmapModal` để phụ huynh và bé ôn nhanh trước khi vào cuộc gọi.
- **Dài hạn (Scaling ngoài quy mô Gia đình):**
  - Nâng cấp tầng `StorageAdapter` sang Postgres/Supabase (hoặc Neon) kết hợp Upstash Redis cho distributed rate-limiting nếu mở rộng sang mô hình lớp học hoặc nhiều gia đình dùng đồng thời.
