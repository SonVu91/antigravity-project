# Bộ Phần Mềm Ví Cardano Air-Gap v2.0.19 (Security Hardening Release)

Thư mục này chứa toàn bộ sản phẩm hoàn chỉnh và đóng gói của dự án **Cardano Air-Gap Vault** v2.0.19:
- **Ví Lạnh Android APK v2.0.19** (Cô lập Khóa Gốc JIT tuyệt đối khỏi RAM, mã hóa PBKDF2-HMAC-SHA512 300.000 vòng + Android Keystore, chống ký mù Stake/DRep, khóa cứng phí > 2.0 ADA, tối ưu 32-bit ARMv7 cho Samsung Galaxy J7 Prime và 64-bit ARMv8).
- **Ví Nóng Android APK v2.0.19** (Đối chiếu mã băm Blake2b-256 `TransactionBody` & xác thực chữ ký Ed25519 trước khi phát sóng, chặn địa chỉ cắt gọn `'...'`, bảo toàn 100% Native Token khi rút thưởng / hủy stake).
- **Ví Nóng Web Hot Wallet v2.0.19** (Truy cập trực tiếp tại `https://sonvu91.github.io/antigravity-project/` cho iOS Safari & Android Chrome).
- **Bộ công cụ quản lý cài đặt đa năng** (`cai_dat_vi_lanh_j7.bat` / `.ps1` hỗ trợ Cài mới sạch - Reset PIN / Cập nhật an toàn giữ nguyên 100% dữ liệu ví).

---

## 🏛️ Danh Mục Bản Đóng Gói v2.0.19 (`output/`)

```
output/
├── cardano-cold-wallet-v2.0.19.apk               # BẢN CÀI ĐẶT CHÍNH THỨC VÍ LẠNH (~23.8 MB Universal)
│                                                  (Tương thích 100% 32-bit ARMv7 cho J7 Prime & 64-bit)
├── cardano-cold-wallet-v2.0.19-armv7.apk         # Bản rút gọn tối ưu riêng cho ARMv7 32-bit (~8.4 MB)
├── cardano-cold-wallet-v2.0.19-arm64.apk         # Bản rút gọn tối ưu riêng cho ARM64 64-bit (~8.8 MB)
├── cardano-cold-wallet-v2.0.19-universal.apk     # Bản Universal nguyên gốc (~23.8 MB)
│
├── cardano-hot-wallet-v2.0.19.apk                # BẢN CÀI ĐẶT VÍ NÓNG ANDROID (~24.1 MB Universal)
├── cardano-hot-wallet-v2.0.19-armv7.apk          # Ví Nóng rút gọn ARMv7 (~8.9 MB)
├── cardano-hot-wallet-v2.0.19-arm64.apk          # Ví Nóng rút gọn ARM64 (~9.3 MB)
├── cardano-hot-wallet-v2.0.19-universal.apk      # Ví Nóng Universal (~24.1 MB)
│
├── cardano-hot-wallet-web-v2.0.19.zip            # Gói nén Web Hot Wallet v2.0.19 deploy PWA
├── web_hot_wallet/                               # Thư mục Web Hot Wallet xuất bản GitHub Pages
│
├── SHA256SUMS-v2.0.19.txt                        # Bảng mã băm xác minh toàn vẹn tệp v2.0.19
└── v2.0.19/                                      # Thư mục lưu trữ theo phiên bản
```

---

## 🛡️ Bảng Mã Băm Toàn Vẹn Chính Thức (SHA-256 Checksums)

```
d568d4dd23f0215dc10fcfb0ea77eb69ec21c6dbcda90321276832671c49a382  cardano-cold-wallet-v2.0.19-arm64.apk
89faaaf8cc9bdb38ce3e0f2d48418fef4d88529e6af3b2c098eb5fc8ef393e9b  cardano-cold-wallet-v2.0.19-armv7.apk
5f9dbdace4be5c8935c3b63f5dbbc0c413f36c0ce3776a5bb4a26d19f3d859be  cardano-cold-wallet-v2.0.19-universal.apk
5f9dbdace4be5c8935c3b63f5dbbc0c413f36c0ce3776a5bb4a26d19f3d859be  cardano-cold-wallet-v2.0.19.apk
833dfb064586265e8664d8e19df03b85ad4ccf25640658a607752bd9e4437d68f -> xem SHA256SUMS-v2.0.19.txt
```
Chi tiết đầy đủ 9 tệp xác minh:
```
d568d4dd23f0215dc10fcfb0ea77eb69ec21c6dbcda90321276832671c49a382  cardano-cold-wallet-v2.0.19-arm64.apk
89faaaf8cc9bdb38ce3e0f2d48418fef4d88529e6af3b2c098eb5fc8ef393e9b  cardano-cold-wallet-v2.0.19-armv7.apk
5f9dbdace4be5c8935c3b63f5dbbc0c413f36c0ce3776a5bb4a26d19f3d859be  cardano-cold-wallet-v2.0.19-universal.apk
5f9dbdace4be5c8935c3b63f5dbbc0c413f36c0ce3776a5bb4a26d19f3d859be  cardano-cold-wallet-v2.0.19.apk
833dfb064586265e8664d8e19df03b85ad4ccf25640658a607752bd9e437d68f  cardano-hot-wallet-v2.0.19-arm64.apk
a771d75f59434ba5b710f8b57e4af1cb6f2e0375138e52bdcb227c8883c602f3  cardano-hot-wallet-v2.0.19-armv7.apk
8f6b2ec68a5e1138dfd0de7a7210408f8e7b99068a9443d99d18392a7b25bb26  cardano-hot-wallet-v2.0.19-universal.apk
8f6b2ec68a5e1138dfd0de7a7210408f8e7b99068a9443d99d18392a7b25bb26  cardano-hot-wallet-v2.0.19.apk
78d2845c7fb37a54a07a81ada37e267784c11fa926e8ffbd75a277059a0beb84  cardano-hot-wallet-web-v2.0.19.zip
```

---

## 📱 Hướng Dẫn Cài Đặt & Nâng Cấp Cho Điện Thoại Android

### Phương thức 1: Sử dụng Kịch Bản 1-Click (`cai_dat_vi_lanh_j7.bat` - Khuyên dùng)
1. Cắm cáp USB nối điện thoại Android (ví dụ **Samsung Galaxy J7 Prime**) với máy tính và bật **Gỡ lỗi USB (USB Debugging)**.
2. Nhấp đúp vào tệp `cai_dat_vi_lanh_j7.bat` tại thư mục dự án:
   - **Chọn [2] Cập Nhật An Toàn (Giữ nguyên dữ liệu & mã PIN cũ):** Cài đè trực tiếp `v2.0.19` lên `v2.0.18`. Ngay lần mở khóa đầu tiên, hệ thống sẽ **tự động nâng cấp ngầm** kho khóa sang chuẩn `PBKDF2-HMAC-SHA512` (300.000 vòng) + Android Keystore mà không làm mất ví.
   - **Chọn [1] Cài Mới Sạch Hoàn Toàn:** Xóa sạch dữ liệu cũ và khởi tạo mới hoàn toàn với mã PIN 6–12 số hoặc Mật khẩu chữ-số.
3. Rút cáp USB để đưa thiết bị Ví Lạnh về chế độ **Cách ly ngoại tuyến hoàn toàn (Air-Gap Sentinel)**.

### Phương thức 2: Cài Đặt Thủ Công Bằng Thẻ Nhớ / USB OTG
1. Sao chép tệp `output/cardano-cold-wallet-v2.0.19.apk` (hoặc `-armv7.apk` cho máy 32-bit, `-arm64.apk` cho máy 64-bit) vào thẻ nhớ MicroSD hoặc USB OTG.
2. Cắm vào điện thoại và cài đặt trực tiếp.
