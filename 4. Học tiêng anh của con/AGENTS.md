# Project Rules — Daily AI English Teacher (`4. Học tiêng anh của con`)

## Quy tắc Phát hành & Đồng bộ Tự động (Auto-Release Protocol)

Mỗi khi hoàn tất triển khai tính năng mới, sửa lỗi hoặc nâng cấp giao diện trong dự án này (sau khi người dùng đã đồng ý triển khai):

1. **Kiểm định chất lượng đầy đủ trước khi phát hành:**
   - Chạy `npm test` (tất cả unit tests phải pass 100%).
   - Chạy `npm run lint` (0 lỗi, 0 cảnh báo).
   - Chạy `npm run build` (build production Next.js thành công).
   - Nếu có thay đổi UI/Avatar, kiểm tra trực quan trên trình duyệt trước khi chốt.
2. **Tự động Commit & Push lên GitHub (`main`):**
   - Kiểm tra `git status` để chắc chắn **tuyệt đối không commit** `.env.local`, khóa bí mật, hoặc dữ liệu cá nhân trong `.local-data/`.
   - Commit với thông điệp Semantic Commit rõ ràng (`feat:`, `fix:`, `release:`) và `git push origin main`.
3. **Tự động Deploy & Xác minh Vercel Production trên link cũ:**
   - Dự án đã được liên kết sẵn tại `app/.vercel/project.json` (`antigravity-project-app`).
   - Sau khi `git push origin main`, chủ động chạy `vercel --prod --yes` (nếu Vercel CLI sẵn sàng) hoặc xác minh bản deploy production mới nhất đã live thành công trên link cũ để người dùng mở lên sử dụng ngay lập tức.

## Quy chuẩn Thẩm mỹ Avatar Giáo viên
- Giữ trọn vẻ đẹp chân dung người thật studio sắc nét của `teacher-emma.png` và `teacher-leo.png` (không thay bằng model 3D phong cách hoạt hình/game thấp cấp).
- Ưu tiên WebGL LivePortrait siêu thực trên ảnh gốc kết hợp 15/15 Oculus Visemes Mouth Atlas + Look-ahead PCM 24kHz (+30ms) + giữ nguyên file `.glb` làm dự phòng.
