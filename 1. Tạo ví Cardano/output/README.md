# Bộ Phần Mềm Ví Cardano Air-Gap v2.0.20 (Unified Keystore & IME Privacy Release)

Thư mục này chứa toàn bộ sản phẩm hoàn chỉnh và đóng gói của dự án **Cardano Air-Gap Vault** v2.0.20:
- **Ví Lạnh Android APK v2.0.20** (Kho lưu trữ hợp nhất `VaultStorage` tự động di chuyển mượt mà từ `v2.0.18` sang Android Keystore kèm dự phòng an toàn cho Android 6–8 trên Samsung Galaxy J7 Prime; chặn học từ bàn phím IME trên mọi ô bí mật; tự động xóa Clipboard sau 60s cho `.coldbackup`; cô lập khóa gốc JIT & khóa cứng phí > 2.0 ADA).
- **Ví Nóng Android APK v2.0.20** (Đối chiếu mã băm Blake2b-256 `TransactionBody` & xác thực chữ ký Ed25519 trước khi phát sóng, chặn địa chỉ cắt gọn `'...'`, bảo toàn 100% Native Token khi rút thưởng / hủy stake).
- **Ví Nóng Web Hot Wallet v2.0.20** (Truy cập trực tiếp tại `https://sonvu91.github.io/antigravity-project/` cho iOS Safari & Android Chrome).

---

## 🛡️ Bảng Mã Băm Toàn Vẹn Chính Thức (SHA-256 Checksums — v2.0.20)

```
8a77a6022e24726ba932697d406d4f6a6fe94fa82e13b709eb1ea1176458635f  cardano-cold-wallet-v2.0.20-arm64.apk
68574f99d2acfe57bd44d127c703c83a1144f5f8c0f6dc4a67987fa423291ddc  cardano-cold-wallet-v2.0.20-armv7.apk
577c1d9dc87928dd214b0add8607c8296c339c5d2ba77b582e7d4962eb68b534  cardano-cold-wallet-v2.0.20-universal.apk
577c1d9dc87928dd214b0add8607c8296c339c5d2ba77b582e7d4962eb68b534  cardano-cold-wallet-v2.0.20.apk
da146c396d706843baec676fb5fea96efb8c24e49c3da012a8ff33c0b07fdf8d  cardano-hot-wallet-v2.0.20-arm64.apk
32b9f21ad5db9a7e93d7778eda0e06b34a32c3821ac4e4f94afe6c154ea8abb4  cardano-hot-wallet-v2.0.20-armv7.apk
44a446700ac0abe43ddb85735b770436ded78271b05ca5def2c582473fe50985  cardano-hot-wallet-v2.0.20-universal.apk
44a446700ac0abe43ddb85735b770436ded78271b05ca5def2c582473fe50985  cardano-hot-wallet-v2.0.20.apk
207d3838f72071dcd65796d05efa1aad60a42dc0400edf012bb21d480c2f4ca1  cardano-hot-wallet-web-v2.0.20.zip
```

---

## 📱 Hướng Dẫn Cài Đặt & Nâng Cấp An Toàn (In-Place Upgrade)

1. Chọn đúng gói cài đặt cho điện thoại Android:
   - **Samsung Galaxy J7 Prime / Android 32-bit:** `cardano-cold-wallet-v2.0.20-armv7.apk` (hoặc bản Universal `cardano-cold-wallet-v2.0.20.apk`).
   - **Android 64-bit hiện đại:** `cardano-cold-wallet-v2.0.20-arm64.apk` và `cardano-hot-wallet-v2.0.20-arm64.apk`.
2. Cài đè trực tiếp lên `v2.0.18` hoặc `v2.0.19`: lần mở khóa đầu tiên, `VaultStorage` sẽ **tự động di chuyển dữ liệu ví cũ** và nâng cấp ngầm lên chuẩn `PBKDF2-HMAC-SHA512` (`300.000` vòng) + Android Keystore mà không làm mất ví hay mã PIN cũ.
