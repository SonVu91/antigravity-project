# Bộ Phần Mềm Ví Cardano Air-Gap v2.0.21 (Quantum Hygiene & Full Hardening Release)

Thư mục này chứa toàn bộ sản phẩm hoàn chỉnh và đóng gói của dự án **Cardano Air-Gap Vault** v2.0.21:
- **Ví Lạnh Android APK v2.0.21** (Hỗ trợ Mật khẩu chữ-số & chặn IME Cache trên 100% hộp thoại nhạy cảm kể cả thoát Kiosk và khôi phục Backup; cảnh báo bảo mật Quantum & Quyền riêng tư trên tab `xpub`; kho lưu trữ hợp nhất `VaultStorage` tự động di chuyển từ `v2.0.18` sang Android Keystore có dự phòng cho Android 6–8 trên Samsung J7 Prime; cô lập khóa gốc JIT khỏi RAM & khóa cứng phí > 2.0 ADA).
- **Ví Nóng Android APK v2.0.21** (Huy hiệu **Quantum Hygiene** cảnh báo địa chỉ đã từng chi tiêu / lộ `vkey` trên chuỗi; đối chiếu mã băm Blake2b-256 `TransactionBody` & xác thực chữ ký Ed25519 trước khi phát sóng; không lưu hay truyền `xpub` ra mạng).
- **Ví Nóng Web Hot Wallet v2.0.21** (Truy cập trực tiếp tại `https://sonvu91.github.io/antigravity-project/` cho iOS Safari & Android Chrome).

---

## 🛡️ Bảng Mã Băm Toàn Vẹn Chính Thức (SHA-256 Checksums — v2.0.21)

```
ee2045e5a470b8a88570ed33301ab386a526b629482e897cb5afc9723dbe0043  cardano-cold-wallet-v2.0.21-arm64.apk
161a3284b62f2dede04a76504e9487eeea94c487cd388ef10452bea30ad2ad97  cardano-cold-wallet-v2.0.21-armv7.apk
ddc93d877e8c4cf987f55efbb5273e855b4ba4797441c82e77a6f6d72b3583e1  cardano-cold-wallet-v2.0.21-universal.apk
ddc93d877e8c4cf987f55efbb5273e855b4ba4797441c82e77a6f6d72b3583e1  cardano-cold-wallet-v2.0.21.apk
7564913a1fc78715ae1a8e6ebfd5a1dd57e331b532ac8d4e7762b39be07a4302  cardano-hot-wallet-v2.0.21-arm64.apk
91b960ffec6f42f4789adc7fd3057c9e6afff9ce7c579ac896ab3d6a55ca3179  cardano-hot-wallet-v2.0.21-armv7.apk
c736e276d133f1b46ccbcdff7d4707c507dd515192f546a8ef43ed5cd3fb4a9b  cardano-hot-wallet-v2.0.21-universal.apk
c736e276d133f1b46ccbcdff7d4707c507dd515192f546a8ef43ed5cd3fb4a9b  cardano-hot-wallet-v2.0.21.apk
c82329f279492ded890b37a893664f3f3a2a3075608e0c9c7a88aee5c17b777e  cardano-hot-wallet-web-v2.0.21.zip
```

---

## 📱 Hướng Dẫn Cài Đặt & Nâng Cấp An Toàn (In-Place Upgrade)

1. Chọn đúng gói cài đặt cho điện thoại Android:
   - **Samsung Galaxy J7 Prime / Android 32-bit:** `cardano-cold-wallet-v2.0.21-armv7.apk` (hoặc bản Universal `cardano-cold-wallet-v2.0.21.apk`).
   - **Android 64-bit hiện đại:** `cardano-cold-wallet-v2.0.21-arm64.apk` và `cardano-hot-wallet-v2.0.21-arm64.apk`.
2. Cài đè trực tiếp lên `v2.0.18` / `v2.0.19` / `v2.0.20`: `VaultStorage` tự động di chuyển và nâng cấp ngầm kho khóa sang chuẩn `PBKDF2-HMAC-SHA512` (`300.000` vòng) + Android Keystore mà không làm mất ví hay mã PIN cũ.
