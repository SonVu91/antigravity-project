# Daily AI English Teacher for Kids & Family

Ứng dụng Web (PWA) đóng vai **Thầy giáo / Trợ lý giao tiếp tiếng Anh hàng ngày** bằng giọng nói thời gian thực (Gemini Live API), hỗ trợ **5 nhóm độ tuổi** (`2–3`, `4–5`, `6–8`, `9–12`, `13+ / Người lớn`) với giao diện nhân vật AI thích ứng (4 bạn thú SVG hoạt hình Lip-sync cho trẻ nhỏ; 2 giáo viên trẻ trung minh họa hiện đại cho trẻ lớn & người lớn) và lưu trữ đồng bộ trên **Google Drive cá nhân**.

## Tài liệu liên quan
- Đặc tả sản phẩm & kiến trúc: [docs/SPEC.md](docs/SPEC.md)
- Hướng dẫn cài đặt, kết nối Google Drive & Deploy Vercel: [docs/SETUP_AND_DEPLOY.md](docs/SETUP_AND_DEPLOY.md)

## Khởi chạy nhanh
```powershell
cd app
Copy-Item .env.example .env.local
npm install
npm run dev
```
Mở `http://localhost:3000` (trang người học) và `http://localhost:3000/admin` (trang Quản trị Phụ huynh).
