# Hướng dẫn Kết nối Zalo ↔ LAN Cloud 24/24 (An toàn 100%, Read-Only)

Hệ thống hỗ trợ 2 nguồn đồng bộ song song (tự động chống trùng lặp trong 5 phút, tự động chặn tuyệt đối OTP / biến động số dư ngân hàng / quảng cáo / Blacklist):

---

## Cách 1: Điện thoại Android (Chạy 24/24 kể cả khi tắt PC — 0% rủi ro khóa nick)

1. Cài ứng dụng miễn phí **MacroDroid** từ Google Play Store (cấp quyền **Đọc thông báo / Notification Access**).
2. Bấm **Add Macro** → đặt tên `LAN Zalo Sync`:
   - **Triggers (Kích hoạt):** `Device Events` → `Notification` → `Notification Received` → chọn ứng dụng **Zalo**.
   - **Actions (Hành động):** `Web Interactions` → `HTTP Request`:
     - **Method:** `POST`
     - **URL:** `https://lan-cloud-orchestrator.vercel.app/api/zalo/ingest`
     - **Headers:**
       - `Authorization`: `Bearer <ZALO_INGEST_TOKEN>`
       - `Content-Type`: `application/json`
     - **Content Body (JSON):**
       ```json
       {
         "source": "android",
         "chatTitle": "[not_title]",
         "senderName": "[not_title]",
         "content": "[notification]"
       }
       ```
3. Bấm **Lưu** và bật Macro. Từ giờ mọi tin nhắn công việc đến điện thoại Android sẽ được lọc & đẩy thẳng lên **LAN Cloud 24/24**!

---

## Cách 2: Chrome / Edge Extension trên PC (Đọc đầy đủ nhóm công việc trên Zalo Web)

1. Mở trình duyệt **Chrome** hoặc **Edge** → gõ `chrome://extensions` (hoặc `edge://extensions`).
2. Bật công tắc **Developer mode (Chế độ nhà phát triển)** ở góc trên bên phải.
3. Bấm **Load unpacked (Tải tiện ích đã giải nén)** → chọn thư mục:
   `E:\Antigravity\5. Trợ lý AI\zalo_extension`
4. Bấm biểu tượng tiện ích **LAN Cloud 24/24 — Zalo Read-Only Sync** → dán `ZALO_INGEST_TOKEN` → tick **Bật đồng bộ Read-Only** → bấm **Lưu cấu hình**.
5. Mở `https://chat.zalo.me` làm việc bình thường — Extension hoàn toàn chỉ đọc, tuyệt đối không tự nhắn tin!

---

## Cách dùng trên Telegram với LAN
- Tin khẩn / deadline / yêu cầu thiết kế mới sẽ được LAN **báo ngay** kèm nút **`[✅ Đã xong]`** và **`[🗑️ Bỏ qua]`**.
- Mỗi **`07:00` sáng** và **`13:00` trưa**, LAN tự động gom tóm tắt Zalo + đối chiếu các đầu mục việc còn mở.
- Gõ `/zalo [từ khóa]` để tra nhanh kho tin Zalo bất cứ lúc nào.
- Gõ `/zalo_mute <tên nhóm/người>` (hoặc vào Web Dashboard) để chặn vĩnh viễn các chat riêng tư.
