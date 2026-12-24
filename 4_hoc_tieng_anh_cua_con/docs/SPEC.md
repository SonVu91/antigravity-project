# ĐẶC TẢ SẢN PHẨM & KIẾN TRÚC: DAILY AI ENGLISH TEACHER FOR KIDS & FAMILY

**Trạng thái:** Bản chốt v1.1 (Đã bổ sung 5 nhóm độ tuổi & Hệ thống Avatar AI) — Chờ duyệt triển khai mã nguồn  
**Mục tiêu cốt lõi:** Xây dựng một ứng dụng Web (PWA) tinh gọn, đóng vai **Thầy giáo / Trợ lý giao tiếp tiếng Anh hàng ngày** cho **5 nhóm độ tuổi (từ 2 tuổi đến 13+ / Người lớn)**, vận hành trong môi trường **100% tiếng Anh**, giọng nói thời gian thực tự nhiên như người thật, giao diện nhân vật AI thích ứng theo tuổi (**Con vật ngộ nghĩnh** cho trẻ nhỏ, **Giáo viên trẻ trung** cho trẻ lớn & người lớn), bảo mật tuyệt đối API Key và lưu toàn bộ hồ sơ + lịch sử học trên **Google Drive cá nhân**.

---

## 1. Phạm vi & Triết lý sản phẩm (Scope & Non-Goals)

### Làm thật tốt (In Scope)
- Giao tiếp tiếng Anh bằng giọng nói thời gian thực **rảnh tay như gọi điện** (Hands-free Live Voice) với thầy giáo / người bạn AI.
- Cá nhân hóa sâu theo **5 nhóm độ tuổi**: `2–3`, `4–5`, `6–8`, `9–12`, `13+ / Người lớn`.
- **Giao diện Avatar AI thích ứng theo tuổi:** 4 bạn thú 3D phong cách Pixar/Disney (`Buddy`, `Mimi`, `Bobo`, `Pip`) cho trẻ nhỏ (2–8 tuổi); 2 giáo viên trẻ trung minh họa 3D hiện đại (`Teacher Emma`, `Teacher Leo`) cho trẻ lớn & người lớn (9–12 & 13+), tất cả có hiệu ứng nhịp thở/nghiêng đầu và vòng sóng âm phát sáng 60fps.
- **Trí nhớ hàng ngày:** AI nhớ tên, sở thích, tóm tắt các buổi trò chuyện gần nhất và chủ đề bố mẹ gợi ý hôm nay.
- **Tài khoản & Mã truy cập (Access Code):** Phụ huynh tạo hồ sơ, cấp mã truy cập cho từng người; đồng bộ lịch sử trên mọi thiết bị thông qua Google Drive cá nhân.

### Loại bỏ hoàn toàn so với bản cũ (Non-Goals)
- Không làm bản đồ đảo, tủ đồ thú cưng, cửa hàng phụ kiện, sổ sticker, thư viện sách, SRS flashcard hay minigame nối thẻ.
- Không nhồi nhét mô hình AI offline nặng 1.2GB hay đóng gói file cài `.exe`/`.apk` cồng kềnh.

---

## 2. Tổng hợp các quyết định đã thống nhất (`/grill-me` Alignment)

| Hạng mục | Quyết định đã chốt |
| :--- | :--- |
| **Các mức độ tuổi** | **5 nhóm tuổi:** `2–3 tuổi`, `4–5 tuổi`, `6–8 tuổi` (nhóm Con vật) và `9–12 tuổi`, `13+ / Người lớn` (nhóm Giáo viên trẻ trung). |
| **Hệ thống Avatar AI** | **4 Con vật SVG Vector hoạt hình (Lip-sync 60fps):** Cún con (Puppy), Mèo con (Kitty), Gấu bông (Bear), Khủng long/Thỏ (Dino/Bunny) cho 2–8 tuổi.<br>**2 Giáo viên trẻ trung (chân dung minh họa 2D/3D hiện đại + biểu cảm & sóng âm):** Cô Emma & Thầy Leo cho 9–12 & 13+. |
| **Quyền chọn nhân vật** | Phụ huynh chọn nhân vật mặc định trong trang Admin; người học có thể tự bấm đổi nhân vật trong nhóm tuổi của mình ngay trên màn hình chính. |
| **Ghép giọng nói & Tông màu** | Tự động khớp **Gemini Live Voice** theo nhân vật (giọng sáng vui cho 4 bạn thú, giọng nữ ấm cho Cô Emma, giọng nam năng động cho Thầy Leo; có thể chỉnh lại trong Admin). Tông màu nền sáng ấm hoạt hình cho 2–8 tuổi và nền hiện đại tối giản cho 9–12 & 13+. |
| **Bộ não & Giọng nói AI** | **Gemini Live API** (Native Audio 2 chiều thời gian thực, độ trễ < 1 giây, giọng tự nhiên có cảm xúc, hỗ trợ ngắt lời tự nhiên). |
| **Nền tảng triển khai** | **Web App (PWA)** — dùng chung cho Samsung Pad, điện thoại và PC Windows; thêm ra màn hình chính như app gốc. |
| **Phong cách giao tiếp** | **Trò chuyện tự do + Thẻ gợi ý chủ đề nhanh hàng ngày** để người học không bị bí ý tưởng. |
| **Ngôn ngữ hiển thị** | **100% tiếng Anh (English Immersion)**. Phụ đề tiếng Việt mặc định **tắt**, chỉ bật/dịch khi bấm lúc thật sự cần thiết. |
| **Sư phạm & Trí nhớ** | Nhớ tên, sở thích & tóm tắt các buổi gần nhất. Trẻ nhỏ (2–8 tuổi) sửa gián tiếp nhẹ nhàng (*Recasting*); Trẻ lớn & người lớn (9–12 & 13+) sửa tự nhiên khi nói + thẻ tổng kết 2–3 điểm hay/từ mới/cần chỉnh cuối buổi. |
| **Bảo mật API Key** | **Backend nhẹ trên Vercel (miễn phí)** giữ `GEMINI_API_KEY` trong biến môi trường server và cấp **Ephemeral Token** tạm thời cho trình duyệt. Tuyệt đối không lộ key ra client hay GitHub. |
| **Lưu trữ & Tài khoản** | Lưu trực tiếp vào **Google Drive cá nhân** (thư mục JSON riêng qua Google Drive API). Phụ huynh tạo tài khoản và cấp **Mã truy cập (Access Code)**. |
| **Trang Quản trị Phụ huynh** | Bảo vệ bằng mật khẩu Admin: (1) Quản lý tài khoản & mã truy cập, (2) Xem lịch sử hội thoại & báo cáo tóm tắt hàng ngày, (3) Nhắn gợi ý chủ đề hôm nay cho thầy AI. |

---

## 3. Ma trận 5 Nhóm Độ Tuổi & Sư phạm Giao tiếp

| Nhóm tuổi | Mã nhóm | Avatar mặc định | Tông giao diện | Phong cách nói & Sư phạm | Phụ đề mặc định | Tổng kết cuối buổi |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **2–3 tuổi** | `2-3` | Con vật ngộ nghĩnh | Sáng ấm hoạt hình, nút cực lớn (Zero-Reading) | Nói chậm rõ, câu cực ngắn (2–4 từ), tiếng kêu con vật, lặp lại vui nhộn, Recasting nhẹ nhàng | Tắt | Không |
| **4–5 tuổi** | `4-5` | Con vật ngộ nghĩnh | Sáng ấm hoạt hình, thẻ chủ đề bằng hình ảnh | Mẫu câu ngắn 3–5 từ, hỏi lựa chọn (*"Apple or Banana?"*), đố vui ngắn, Recasting | Tắt (bật được) | Không |
| **6–8 tuổi** | `6-8` | Con vật ngộ nghĩnh | Sáng ấm tươi vui, thẻ chủ đề hình + từ ngắn | Câu đơn hoàn chỉnh, hỏi đáp hàng ngày (*What, Where, Can you...*), đóng vai đơn giản, Recasting | Tắt hoặc Tiếng Anh | Tùy chọn ngắn gọn |
| **9–12 tuổi** | `9-12` | Giáo viên trẻ trung | Hiện đại, sạch sẽ, không trẻ con | Thầy/cô giáo thân thiện: kể chuyện ở trường, đóng vai tình huống, mở rộng vốn từ, Recasting | Tiếng Anh (dịch VI khi cần) | Có (2–3 điểm hay / cần chỉnh) |
| **13+ / Người lớn** | `13+` | Giáo viên trẻ trung | Hiện đại tối giản (Clean Modern) | Người bạn/gia sư giao tiếp tự nhiên: đời sống, học tập, công việc, tranh luận nhẹ, sửa diễn đạt tự nhiên (*native phrasing*) | Tiếng Anh (dịch VI khi cần) | Có (2–3 điểm hay / cách diễn đạt tự nhiên hơn) |

### Quy tắc xử lý thông minh trong lúc nói chuyện
- **Môi trường 100% tiếng Anh (English Immersion):** Toàn bộ nút bấm, lời chào và hội thoại đều bằng tiếng Anh. Chỉ có nút **VI** tinh gọn để dịch nhanh sang tiếng Việt khi người học thật sự không hiểu.
- **Khi bé nhỏ im lặng (> 5 giây):** AI tự hạ độ khó thành câu hỏi chọn 1 trong 2 hoặc gợi ý âm đầu.
- **Khi bé nói xen tiếng Việt:** AI hiểu ý vui vẻ rồi tự nhiên chuyển sang câu tiếng Anh tương ứng và khuyến khích bé nói theo.
- **Trí nhớ & Gợi ý hôm nay từ phụ huynh:** Trước khi mở phiên Gemini Live, hệ thống tự nạp vào `systemInstruction`: tên, nhóm tuổi, sở thích, tóm tắt 3–5 buổi gần nhất và **Ghi chú hôm nay** của phụ huynh (VD: *"Hôm nay bé vừa đi sở thú"* → AI tự khơi gợi bằng tiếng Anh: *"Hey! I heard you went to the zoo today! What animals did you see?"*).

---

## 4. Thiết kế Hệ thống Avatar AI & Trải nghiệm Màn hình

### 4.1. Bộ 4 Nhân vật Con vật 3D Ngộ nghĩnh (Nhóm `2–3`, `4–5`, `6–8`)
- **Công nghệ hiển thị:** **Chân dung 3D phong cách Pixar/Disney** đồng bộ chất lượng ánh sáng studio & nền pastel dịu mắt với Cô Emma & Thầy Leo; kèm ảnh tròn 3D thu nhỏ trên thanh đổi nhân vật.
- **Danh sách 4 nhân vật:**
  1. **Buddy (Puppy — Cún con):** Lông vàng mật ong mềm mại, đeo khăn quàng đỏ nhỏ, giọng sáng vui nhộn (`Puck`).
  2. **Mimi (Kitty — Mèo con):** Lông kem trắng mượt mà, cài nơ hồng xinh trên tai, giọng trong trẻo dịu dàng (`Zephyr`).
  3. **Bobo (Bear — Gấu bông):** Gấu nâu ấm áp, mặc áo len/nơ cổ nhỏ, giọng ấm áp chậm rãi (`Charon`).
  4. **Pip (Dino — Khủng long con):** Khủng long xanh ngọc ngộ nghĩnh, đeo khăn/ba lô xanh vui nhộn, giọng hào hứng kể chuyện (`Fenrir`).
- **Chuyển động thời gian thực (60fps):**
  - *Idle:* Nhún thở nhẹ nhàng (*float-slow*).
  - *Listening:* Nghiêng đầu chăm chú, vòng sóng mic phát sáng nhấp nhô.
  - *Thinking / Speaking:* Vòng sóng âm phát sáng và thanh nhịp giọng nói nhảy mượt 60fps theo biên độ âm thanh từ `AnalyserNode`.

### 4.2. Bộ 2 Giáo viên Trẻ trung (Nhóm `9–12`, `13+ / Người lớn`)
- **Công nghệ hiển thị:** **Chân dung minh họa 2D/3D hiện đại, sắc nét** (tối ưu định dạng WebP/PNG nhẹ), đặt trong khung tròn/bo góc tinh tế.
- **Danh sách 2 nhân vật:**
  1. **Teacher Emma (Cô giáo trẻ trung):** Phong cách thân thiện, truyền cảm hứng, khớp giọng nữ tiếng Anh ấm áp tự nhiên.
  2. **Teacher Leo (Thầy giáo trẻ trung):** Phong cách năng động, cởi mở, khớp giọng nam tiếng Anh rõ ràng hiện đại.
- **Chuyển động & Trạng thái:**
  - Hiệu ứng nhịp thở nhẹ (*subtle breathing*) khi chờ.
  - Đổi sắc thái biểu cảm theo trạng thái (*Idle / Listening / Thinking / Speaking*).
  - **Vòng sóng âm phát sáng (Reactive Voice Aura)** bao quanh chân dung giáo viên, co giãn mượt mà theo biên độ giọng nói của AI và của người học.

### 4.3. Các Màn hình Chính (UX Flow)
1. **Màn hình Nhập Mã Truy Cập (`Access Code Gate`):**
   - Giao diện tiếng Anh tối giản (`Enter your Access Code`). Nhập 1 lần tự nhớ trên thiết bị; có nút chuyển tài khoản nhanh ở góc trên (khi nhiều thành viên dùng chung 1 máy tính bảng) và nút `Parents` dẫn tới trang quản trị.
2. **Màn hình Trò chuyện Chính (`Main Live Room`):**
   - Tự động đổi tông nền & bộ nhân vật theo `ageGroup` của tài khoản đang đăng nhập.
   - Nút chọn/đổi nhanh nhân vật ngay trong nhóm tuổi (4 bạn thú hoặc Cô Emma / Thầy Leo).
   - Nút lớn **Start Talking / End Call** (rảnh tay hoàn toàn) + nút **Mute / Unmute**.
   - Hàng **3–5 thẻ chủ đề nhanh** (dạng hình lớn cho 2–8 tuổi; dạng thẻ tình huống tiếng Anh cho 9–12 & 13+).
   - Khu vực **Phụ đề tiếng Anh** (ẩn mặc định với 2–5 tuổi, bật mặc định với 9–12 & 13+) kèm nút **VI** nhỏ để dịch khi cần.
   - **Thẻ Tổng kết Cuối buổi (`Session Summary Card`)** cho nhóm 9–12 & 13+: hiển thị 2–3 điểm nói tốt & gợi ý cải thiện tự nhiên.
   - **Chống vọng âm (Anti-Echo):** Kích hoạt `echoCancellation: true`, `noiseSuppression: true`, `autoGainControl: true` trên Web Audio API để nói chuyện thoải mái bằng loa ngoài không cần tai nghe.
3. **Trang Quản trị Phụ huynh (`/admin`):**
   - Bảo vệ bằng mật khẩu Admin (`ADMIN_PASSWORD` trên Vercel).
   - **Tab 1 — Accounts & Access Codes:** Tạo/sửa/khóa hồ sơ (Tên, Nhóm tuổi `2-3` / `4-5` / `6-8` / `9-12` / `13+`, Nhân vật mặc định, Giọng đọc tùy chọn, Sở thích) và sinh/sao chép **Access Code**.
   - **Tab 2 — Today's Topic Hint:** Nhập ghi chú chủ đề hôm nay cho từng bé (nhập tiếng Việt hay tiếng Anh đều được).
   - **Tab 3 — Daily History & Reports:** Xem lịch sử hội thoại theo ngày, thời lượng nói, bản chép lời thoại và báo cáo tóm tắt AI.

---

## 5. Kiến trúc Kỹ thuật & Lưu trữ Google Drive

### 5.1. Sơ đồ Kiến trúc Tổng thể

```mermaid
flowchart LR
    subgraph Client ["Trình duyệt / PWA (Samsung Pad, Phone, PC)"]
        UI["Next.js React UI + Adaptive Avatar (SVG Lip-sync / Modern Teacher)"]
        Audio["Web Audio API (AEC + Mic Stream + AnalyserNode)"]
    end

    subgraph Vercel ["Vercel Serverless Backend (Miễn phí)"]
        AuthAPI["/api/auth (Xác thực Access Code / Admin)"]
        TokenAPI["/api/live-token (Cấp Gemini Ephemeral Token)"]
        MemoryAPI["/api/sessions & /api/accounts (Đọc/Ghi Drive)"]
        SummaryAPI["/api/summarize (Tóm tắt buổi học + Dịch VI khi cần)"]
    end

    subgraph Cloud ["Dịch vụ bên ngoài"]
        GeminiLive["Gemini Live API (WebSocket Audio 2 chiều)"]
        GeminiFlash["Gemini Flash API (Tóm tắt & Dịch theo yêu cầu)"]
        GDrive["Google Drive cá nhân (Thư mục JSON)"]
    end

    UI --> AuthAPI
    UI --> TokenAPI
    TokenAPI -->|"Ephemeral Token"| UI
    Audio <-->|"WebSocket trực tiếp (<1s)"| GeminiLive
    UI --> MemoryAPI
    MemoryAPI <-->|"Google Drive API (OAuth2)"| GDrive
    UI --> SummaryAPI
    SummaryAPI --> GeminiFlash
```

### 5.2. Cơ chế Bảo mật (Zero Secret Leakage)
- Mọi khóa bí mật chỉ lưu trong **Vercel Environment Variables** (và `.env.local` bị `.gitignore` khi chạy thử trên máy, tuyệt đối không commit lên GitHub):
  - `GEMINI_API_KEY`: Cấp Ephemeral Token cho Gemini Live & gọi Gemini Flash tóm tắt/dịch.
  - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `GOOGLE_DRIVE_FOLDER_ID`: Đọc/ghi thư mục riêng trên Google Drive cá nhân.
  - `ADMIN_PASSWORD` & `JWT_SECRET`: Xác thực trang Quản trị và phiên đăng nhập Access Code.

### 5.3. Cấu trúc Dữ liệu trên Google Drive cá nhân
Trong 1 thư mục riêng trên Google Drive của bạn (ví dụ: `AI-English-Teacher-Data/`):

```text
AI-English-Teacher-Data/
├── accounts.json                      # Danh sách tài khoản, mã truy cập, nhóm tuổi, nhân vật, sở thích, ghi chú hôm nay
└── sessions/
    ├── <accountId>_2026-12-12.json    # Lịch sử các buổi nói chuyện trong ngày + bản tóm tắt AI
    └── <accountId>_memory.json        # Trí nhớ rút gọn (5 buổi gần nhất) để nạp nhanh vào AI
```

**Mẫu `accounts.json`:**
```json
{
  "accounts": [
    {
      "id": "kid_01",
      "name": "Bi",
      "ageGroup": "2-3",
      "defaultAvatar": "puppy",
      "voiceOverride": null,
      "accessCode": "BI-2026",
      "active": true,
      "interests": ["cars", "cats", "bananas"],
      "todayHint": "Hôm nay Bi vừa đi công viên thấy con chó nhỏ",
      "createdAt": "2026-12-12T08:00:00Z"
    },
    {
      "id": "kid_02",
      "name": "Minh",
      "ageGroup": "9-12",
      "defaultAvatar": "teacher_emma",
      "voiceOverride": null,
      "accessCode": "MINH-2026",
      "active": true,
      "interests": ["football", "space", "Minecraft"],
      "todayHint": "Hôm nay Minh có bài kiểm tra Toán ở trường",
      "createdAt": "2026-12-12T08:00:00Z"
    }
  ]
}
```

---

## 6. Công nghệ sử dụng (Tech Stack)

| Lớp | Công nghệ | Lý do chọn |
| :--- | :--- | :--- |
| **Framework** | **Next.js (App Router) + TypeScript** | Vừa có giao diện PWA hiện đại, vừa có sẵn API Routes để deploy 1 phát lên Vercel miễn phí. |
| **Styling & UI** | **Tailwind CSS** | Responsive mượt trên Samsung Pad (ngang/dọc), điện thoại và Windows PC; hỗ trợ chuyển đổi theme linh hoạt theo độ tuổi. |
| **Voice AI** | **Google GenAI SDK (`@google/genai`) — Gemini Live API** | Hỗ trợ Ephemeral Token chính thức, nhiều giọng nói tự nhiên, độ trễ < 1 giây. |
| **Storage** | **`googleapis` (Google Drive API v3)** | Đọc/ghi trực tiếp file JSON vào Google Drive cá nhân. |
| **Avatar trẻ nhỏ** | **Interactive SVG Vector + Web Audio `AnalyserNode`** | Siêu nhẹ, sắc nét, chớp mắt + Lip-sync 60fps. |
| **Avatar trẻ lớn/người lớn** | **Modern Illustrated Portraits (WebP/PNG) + CSS/Canvas Voice Aura** | Hình giáo viên trẻ trung hiện đại, sinh động, không bị trẻ con. |

---

## 7. Lộ trình Triển khai Dự kiến (Chờ duyệt để bắt đầu)

1. **Giai đoạn 1 — Khung dự án & Kết nối Google Drive:** Khởi tạo Next.js PWA, xây dựng tầng đọc/ghi `accounts.json` và `sessions` trên Google Drive + xác thực Access Code & Admin Password.
2. **Giai đoạn 2 — Trang Quản trị Phụ huynh (`/admin`):** Quản lý tài khoản (5 nhóm tuổi, chọn nhân vật/giọng mặc định), sinh mã truy cập, nhập chủ đề hôm nay, xem lịch sử hội thoại.
3. **Giai đoạn 3 — Lõi Giao tiếp Gemini Live Voice:** Tạo `/api/live-token` (Ephemeral Token), xây dựng Web Audio pipeline (chống vọng âm AEC, stream PCM), nạp System Prompt thông minh theo 5 nhóm tuổi + trí nhớ buổi trước.
4. **Giai đoạn 4 — Giao diện 100% tiếng Anh & Hệ thống Avatar AI:** Xây dựng 4 bạn thú SVG hoạt hình Lip-sync (2–8 tuổi), tạo bộ chân dung minh họa Cô Emma & Thầy Leo kèm hiệu ứng sóng âm (9–12 & 13+), nút đổi nhân vật nhanh, thẻ chủ đề, phụ đề tiếng Anh + dịch VI khi cần, thẻ tổng kết cuối buổi.
5. **Giai đoạn 5 — Hướng dẫn cấu hình & Deploy lên Vercel:** Tài liệu hướng dẫn ngắn gọn cách lấy `GEMINI_API_KEY`, cấu hình OAuth2 Google Drive và kiểm thử thực tế trên PC, Samsung Pad và điện thoại.
