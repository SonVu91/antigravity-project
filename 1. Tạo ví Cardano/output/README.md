# Bộ Phần Mềm Ví Cardano Air-Gap v2.0.22 (Maximum Defense-in-Depth Release)

Thư mục này chứa toàn bộ sản phẩm hoàn chỉnh và đóng gói của dự án **Cardano Air-Gap Vault** v2.0.22:
- **Ví Lạnh Android APK v2.0.22** (Phòng thủ theo chiều sâu ngay trong nhân ký Rust `tx_signer.rs` từ chối giao dịch phí `> 2.0 ADA` và ký mù trước cả bước dẫn xuất khóa riêng tư vào RAM; tự khóa tức thì & xóa sạch Ví Ẩn khỏi RAM ngay khi tắt màn hình / rời ứng dụng; kho lưu trữ hợp nhất `VaultStorage` tự động di chuyển từ `v2.0.18` sang Android Keystore kèm dự phòng Android 6–8 trên Samsung J7 Prime; chặn học từ bàn phím IME trên 100% hộp thoại nhạy cảm).
- **Ví Nóng Android APK v2.0.22** (Cưỡng chế 100% kết nối HTTPS ở tầng hệ điều hành Android `usesCleartextTraffic="false"`; huy hiệu **Quantum Hygiene** phát hiện địa chỉ đã lộ `vkey`; đối chiếu mã băm Blake2b-256 `TransactionBody` & xác thực chữ ký Ed25519 trước khi phát sóng; không lưu hay truyền `xpub`).
- **Ví Nóng Web Hot Wallet v2.0.22** (Truy cập trực tiếp tại `https://sonvu91.github.io/antigravity-project/` cho iOS Safari & Android Chrome).

---

## 🛡️ Bảng Mã Băm Toàn Vẹn Chính Thức (SHA-256 Checksums — v2.0.22)

```
8eb303cc569604e2476895cceb09310f1e8d7214b4f694f4009968e2ad589bf6  cardano-cold-wallet-v2.0.22-arm64.apk
45570c08e515f457316fdff4be32d90c291598fd34315ac7c4ebb2d047d184d0  cardano-cold-wallet-v2.0.22-armv7.apk
52c72f5b885fde88a9c3da8da16acd83cdcbb1e3a173a8842bd6fd9aec4618e1  cardano-cold-wallet-v2.0.22-universal.apk
52c72f5b885fde88a9c3da8da16acd83cdcbb1e3a173a8842bd6fd9aec4618e1  cardano-cold-wallet-v2.0.22.apk
4a523b417650fa38b9a91f27a25fdc3d6e1e4ff19a5e34b2456d53b615d8b098  cardano-hot-wallet-v2.0.22-arm64.apk
0afe616954e92284b249d37afb7df0087f56d02f7f8fd27468c064091f499fc2  cardano-hot-wallet-v2.0.22-armv7.apk
6c35906b193069ab07f8ed9841aea9c830583c3a56dbd7262d167e74319c5e0a  cardano-hot-wallet-v2.0.22-universal.apk
6c35906b193069ab07f8ed9841aea9c830583c3a56dbd7262d167e74319c5e0a  cardano-hot-wallet-v2.0.22.apk
bf03dd0017e7cb7c1ea8664f4fb9f3e6cb53255d387c40ac82e470e0401fe2d9  cardano-hot-wallet-web-v2.0.22.zip
```

---

## 📱 Hướng Dẫn Cài Đặt & Nâng Cấp An Toàn (In-Place Upgrade)

1. Chọn đúng gói cài đặt cho điện thoại Android:
   - **Samsung Galaxy J7 Prime / Android 32-bit:** `cardano-cold-wallet-v2.0.22-armv7.apk` (hoặc bản Universal `cardano-cold-wallet-v2.0.22.apk`).
   - **Android 64-bit hiện đại:** `cardano-cold-wallet-v2.0.22-arm64.apk` và `cardano-hot-wallet-v2.0.22-arm64.apk`.
2. Cài đè trực tiếp lên các bản `v2.0.18`–`v2.0.21`: `VaultStorage` tự động di chuyển và nâng cấp ngầm kho khóa sang chuẩn `PBKDF2-HMAC-SHA512` (`300.000` vòng) + Android Keystore mà không làm mất ví hay mã PIN cũ.
