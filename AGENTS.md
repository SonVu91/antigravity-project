# Antigravity Monorepo - Workspace Rules & Multi-Device Sync Protocol

Chào mừng trợ lý AI Antigravity đến với không gian làm việc Monorepo đa dự án.
Kho lưu trữ này được đồng bộ liên tục với GitHub: `https://github.com/SonVu91/antigravity-project.git`.

Tài liệu này định nghĩa các quy tắc cốt lõi để đảm bảo dữ liệu, mã nguồn và ngữ cảnh luôn nhất quán, an toàn khi người dùng chuyển đổi làm việc giữa nhiều máy tính khác nhau.

---

## 1. Cấu trúc tổ chức Monorepo

```
E:\Antigravity\  (hoặc thư mục gốc trên máy tính khác)
├── 1. Tạo ví Cardano/               # Dự án 1: Cardano Air-Gap Dual-Wallet System (Hot & Cold Vault)
│   ├── .agents/                      # Kỹ năng AI cấp dự án (Security, Code-Review)
│   ├── cardano_airgap_bridge/        # Thư viện Dart pure & FFI Bridge
│   ├── mobile_cold/                  # Ứng dụng Flutter Cold Wallet (Lưu trữ cục bộ - Local only)
│   ├── mobile_online/                # Ứng dụng Flutter Hot Wallet (Web PWA & Android APK)
│   ├── rust_cardano_core/            # Thư viện lõi Rust mật mã & Bech32
│   ├── output/                       # Các bản build release (APK Cold & Hot Wallet, Web bundle)
│   └── docs/                         # Tài liệu kỹ thuật & kiểm định an ninh
├── 2. App trình bầy slide PDF từ các ảnh/ # Dự án 2: Trình bày slide PDF từ ảnh
├── 3. Bot trade coin/                # Dự án 3: Bot giao dịch crypto
├── 4_hoc_tieng_anh_cua_con/          # Dự án 4: Daily AI English Teacher (Next.js + Vercel)
├── <N>. [Dự án tiếp theo]/           # Các dự án về sau nằm trong từng thư mục đánh số riêng
├── .agents/
│   └── environment.json              # Cấu hình tự động cài môi trường cho Antigravity Remote Agents (Cloud)
├── AGENTS.md                         # Quy tắc AI toàn hệ thống (tệp này)
├── README.md                         # Tài liệu tổng thể Monorepo & Hướng dẫn bắt đầu nhanh
├── sync_pull.bat / .ps1              # Kịch bản 1-click kéo code mới từ GitHub khi mở máy
├── sync_push.bat / .ps1              # Kịch bản 1-click commit & push code lên GitHub khi xong việc
└── setup_new_machine.bat / .ps1      # Kịch bản 1-click thiết lập môi trường trên máy tính mới
```

---

## 2. Quy trình làm việc đa máy tính (Multi-Device Protocol)

Mỗi khi người dùng bắt đầu một phiên làm việc mới trên bất kỳ máy tính nào:
1. **Kiểm tra trạng thái đồng bộ ban đầu:**
   * Trợ lý AI hãy chủ động nhắc nhở người dùng hoặc kiểm tra xem máy hiện tại đã có mã nguồn mới nhất từ GitHub chưa.
   * Nếu người dùng vừa mở máy hoặc chuyển từ máy khác sang, khuyến nghị chạy `sync_pull.bat` (hoặc `git pull --rebase origin main`) để cập nhật các thay đổi mới nhất.
2. **Trong quá trình làm việc:**
   * Phát triển mã nguồn, viết tài liệu và kiểm thử tuân thủ các quy tắc chất lượng cao.
   * Khi tạo dự án mới, luôn đặt trong một thư mục con được đánh số thứ tự (ví dụ: `2. Tên Dự Án`).
3. **Kết thúc phiên làm việc & Đóng gói phát hành (Auto-Push Protocol):**
   * **Tự động đẩy khi đóng gói phát hành:** Mỗi khi hoàn tất việc kiểm thử và đóng gói một phiên bản mới (Release), Trợ lý AI tự động cập nhật bản build Web PWA (với `<base href="/antigravity-project/">`), tạo commit chuẩn Semantic Commit (`release: ...`) và tự động đẩy (`git push origin main`) lên GitHub để người dùng có thể sử dụng ngay trên điện thoại và đồng bộ đa máy.
   * **Quy tắc tự động xuất bản Web cho Dự án 2 (`2. App trình bầy slide PDF từ các ảnh` — Interior Portfolio Studio):** Sau **mọi lần chỉnh sửa** dự án này (không cần người dùng nhắc lại), Trợ lý AI **BẮT BUỘC** tự động thực hiện đủ chuỗi bước:
     1. Tăng patch version trong `package.json` (nếu có thay đổi tính năng/giao diện) và chạy `npm run test -- --run` (đảm bảo mọi test pass).
     2. Chạy `npm run build:pages` (build bản Web PWA kèm `version.json` mới vào `E:\Antigravity\portfolio-studio\`).
     3. Commit cả mã nguồn trong `2. App trình bầy slide PDF từ các ảnh/` lẫn bản build trong `portfolio-studio/` và `git push origin main`.
     4. **Tự kiểm tra bản live trước khi báo xong:** Chờ GitHub Pages (`pages build and deployment`) chạy xong và kiểm tra `https://sonvu91.github.io/antigravity-project/portfolio-studio/version.json` trả về đúng `buildId` & `version` vừa build (đồng thời app Web đã có cơ chế tự kiểm tra `version.json` để xóa cache PWA cũ và tự tải lại trang ngay cho người dùng).
   * Ngoài ra, kết thúc mỗi phiên làm việc, hỗ trợ người dùng chạy `sync_push.bat` để gom toàn bộ thay đổi còn lại.
   * Nhờ đó, khi người dùng sang máy tính khác hoặc mở điện thoại, dữ liệu luôn ở trạng thái mới nhất.

---

## 3. Quy chuẩn bảo mật bất biến (Security Invariants)

* **TUYỆT ĐỐI KHÔNG BAO GIỜ COMMIT HOẶC ĐẨY LÊN GITHUB:**
  1. Thư mục chứa ví thật, cụm từ khôi phục (seed phrase / mnemonic 12/15/24 từ), hoặc khóa riêng tư (`wallets/`, `*.skey`, `root.xprv`).
  2. Tệp cấu hình chứa API key thật (ví dụ: `online/config.env` chứa key Blockfrost cá nhân).
* **Quy chuẩn:** Luôn chỉ đẩy tệp mẫu cấu hình (như `config.env.example`). Người dùng trên máy mới sẽ sao chép thành `config.env` và điền key riêng tại máy đó.

---

## 4. Hướng dẫn thêm dự án mới trong tương lai

Khi người dùng muốn tạo một dự án mới:
1. Tạo thư mục mới tại thư mục gốc: `E:\Antigravity\<Số thứ tự>. <Tên dự án>` (hoặc tương ứng trên máy tính khác).
2. Tạo tệp `README.md` riêng cho dự án đó để mô tả chức năng, cách chạy và kiểm thử.
3. Đồng bộ dự án mới lên GitHub chỉ bằng 1 thao tác: chạy `sync_push.bat`. Hệ thống sẽ tự động nhận diện thư mục dự án mới và đưa lên nhánh `main` của repository `antigravity-project`.

---

## 5. Giao thức Vận hành Song song Desktop & Điện thoại (Antigravity Remote)

Monorepo này được thiết kế vận hành theo mô hình **Hybrid** trên `https://antigravity.google.com` để người dùng có thể giao việc code và quản lý từ điện thoại mọi lúc, tự động áp dụng cho mọi dự án hiện tại và tương lai:

1. **Khi máy tính đang bật — dùng Remote Control:**
   * Chiếu song song toàn bộ các đoạn hội thoại cục bộ, dự án đang mở (`E:\Antigravity` và các dự án con), file chưa commit và môi trường local sang điện thoại.
   * Cấu hình khuyến nghị trong Antigravity Desktop App (`Settings > Application`): bật **Enable Remote Control**, **Keep computer awake**, **Run in background** và đặt tên máy dễ nhận diện.
2. **Khi máy tính tắt hoặc không có mạng — dùng Remote Agents (Cloud):**
   * Gắn dự án Remote tới repo GitHub `SonVu91/antigravity-project` (và có thể gắn thêm thư mục Google Drive làm tài liệu tham khảo chỉ đọc).
   * Mỗi phiên Cloud mới sẽ tự chạy lệnh cài đặt trong `.agents/environment.json`.
   * Quyền thực thi mặc định trên Cloud: **Proceed in Sandbox** (tự chạy lệnh an toàn, gửi thông báo đẩy về điện thoại khi cần duyệt thao tác nhạy cảm).
   * **Đồng bộ 2 chiều giữa Cloud & Máy tính:** Khi kết thúc công việc trên Cloud, luôn commit & push lên nhánh `main` (hoặc tạo PR rồi merge). Khi quay lại máy tính, chạy `sync_pull.bat` để kéo toàn bộ thay đổi mới nhất về ổ `E:\Antigravity`.
   * **Bảo mật Secrets trên Cloud:** Tuyệt đối không đưa `.env.local` hay API key vào `.agents/environment.json` hay Git; cấu hình qua **Settings / Project Settings → Environment → Network secrets / Environment variables** trên `antigravity.google.com`.
3. **Áp dụng tự động cho mọi dự án mới (`5.`, `6.`, ...):**
   * Vì Project Tổng trỏ trực tiếp vào gốc monorepo `E:\Antigravity` (Local) và repo `SonVu91/antigravity-project` (Cloud), mọi dự án mới tạo trong `E:\Antigravity` sau khi `sync_push.bat` đều tự động xuất hiện và quản lý được ngay từ điện thoại mà không cần cấu hình lại.
   * Nếu dự án mới cần công cụ cài đặt riêng trên Cloud (Node/Python/v.v.), bổ sung bước cài nhẹ, idempotent vào `.agents/environment.json`.
4. **Tự động đồng bộ Máy Ở Nhà (`PC-O-NHA`) với LAN Cloud 24/24 (Dự án 5):**
   * Khi người dùng mở Antigravity trên máy tính ở nhà và yêu cầu *"đồng bộ máy ở nhà"* / *"cài đặt LAN Cloud cho máy ở nhà"*, Trợ lý AI tự động thực hiện quy trình tại `5. Trợ lý AI/docs/HOME_PC_AUTO_SYNC.md` bằng lệnh:
     `powershell -ExecutionPolicy Bypass -File "E:\Antigravity\5. Trợ lý AI\scripts\sync_home_worker.ps1" -MachineName "PC-O-NHA"`
   * Script sẽ tự kéo Git, đọc file bàn giao bí mật từ Google Drive cá nhân (`Antigravity_AI_Memory\.private_worker_handoff.env` — không lưu trên Git), cài `.venv` + 3D Bridges, cấu hình `RUN_MODE=worker` và kiểm thử bắt tay sống (`LIVE_HEARTBEAT=True`) với `https://lan-cloud-orchestrator.vercel.app`.

---

## 6. Quy trình Gemini Web (Brain) + Antigravity (Hands) tiết kiệm Quota

Monorepo hỗ trợ tách vai trò giữa **Gemini Web** (suy luận, lập kế hoạch, nghiệm thu qua `gemini-hands` MCP) và **Antigravity** (thực thi code 1 lượt theo SPEC):

1. **Khởi động nhanh theo từng dự án con (hỗ trợ tối đa 2 Slot song song):** Chạy `brain.bat` (hoặc `brain.ps1 -Project <số> -Slot <1|2>`) ở gốc `E:\Antigravity`. Script tự cô lập workspace vào đúng dự án được chọn (tránh quét chéo sang `1. Tạo ví Cardano/`), tự tạo `AGENTS.md`, `docs/specs/`, `docs/reports/` từ `templates/` nếu chưa có, kiểm tra Git checkpoint, tự chặn mở trùng 1 dự án trên cả 2 Slot, và khởi chạy `gemini-hands serve --workspace <dự-án> --port <7676|7677>` ở chế độ an toàn (**không bật `--yolo`** trên Windows).
   * **Slot 1 (mặc định):** cổng `7676` ↔ Tailscale `:443` → `https://<host>.<tailnet>.ts.net/mcp` (Connector: `<host>`).
   * **Slot 2 (song song):** cổng `7677` ↔ Tailscale `:8443` → `https://<host>.<tailnet>.ts.net:8443/mcp` (Connector: `<host>-slot2`). Mở 1 lần trên mỗi máy bằng `tailscale funnel --bg --https=8443 --yes 7677`.
   * **Kỷ luật chống lẫn dự án khi chạy song song:** Mỗi tab Gemini Web chỉ bật **đúng 1 Connector** (Slot 1 hoặc Slot 2); mỗi cửa sổ Antigravity chỉ `git add` đúng thư mục dự án của mình (`git add "<thư-mục-dự-án>/"`), tuyệt đối không chạy `git add .` hay `sync_push.bat` khi Slot kia đang dở việc.
2. **Handoff sạch Git:** `**/docs/specs/` và `**/docs/reports/` nằm trong `.gitignore` để `git diff` chỉ chứa mã nguồn.
3. **Circuit Breaker bảo vệ quota:** Antigravity sửa theo đúng danh sách file trong `docs/specs/task_XX.md` (tối đa 5 file/task), thử sửa test tối đa **2 lần**; nếu vẫn lỗi thì dừng ngay, ghi 30 dòng lỗi cuối vào `docs/reports/report_XX.md` trả về Gemini Web chẩn đoán.
4. **Đồng bộ 2 máy (`pc-cong-ty` & `pc-o-nha`):** Mã nguồn, `templates/`, `brain.ps1` đồng bộ qua `sync_pull.bat` / `sync_push.bat`. Riêng `~/.gemini-hands/` (`config.json`, `auth.json`, `oauth.json`) **giữ cục bộ từng máy, tuyệt đối không sync**. Cặp tên máy Tailscale chuẩn:
   * Máy công ty: **`pc-cong-ty`** → `https://pc-cong-ty.<tailnet>.ts.net/mcp` (Connector: `pc-cong-ty`)
   * Máy ở nhà: **`pc-o-nha`** → `https://pc-o-nha.<tailnet>.ts.net/mcp` (Connector: `pc-o-nha`)
   * Đổi tên Tailscale trên Windows bằng: `tailscale set --hostname=pc-o-nha` (rồi `tailscale funnel reset` → `tailscale funnel --bg --yes 7676`).
