# TECHNICAL SPECIFICATION (PRD/TRD v1.2): INTERIOR DESIGN PORTFOLIO & PDF GENERATOR (OFFLINE-FIRST WEB APP)

## 1. TỔNG QUAN DỰ ÁN (PROJECT OVERVIEW)
- **Tên dự án:** Interior Portfolio Studio (Cho phép đổi thương hiệu/logo trên UI).
- **Mục tiêu:** Xây dựng ứng dụng web chạy 100% trên trình duyệt (Client-side / Offline-capable PWA) giúp kiến trúc sư và nhà thiết kế nội thất kéo-thả ảnh render 3D (từ 3ds Max, Corona, D5, SketchUp...), chọn các mẫu bố cục (layout) sang trọng, tùy chỉnh thông tin dự án/tên phòng/mặt bằng định vị và xuất ra file PDF thuyết trình chuẩn in ấn/gửi khách hàng (tỷ lệ 16:9 Widescreen).
- **Yêu cầu cốt lõi:**
  - **Zero-Backend & Zero-Cost:** Không cần máy chủ, không tốn phí API, toàn bộ ảnh và PDF được xử lý trực tiếp trên RAM/CPU của máy tính người dùng (Windows 10 / Chrome / Edge) bằng JavaScript.
  - **Lưu trữ cục bộ (Local Persistence):** Tự động lưu nháp dự án (ảnh, cấu hình chữ, màu sắc, thương hiệu) vào `IndexedDB` để không mất dữ liệu khi tải lại trang hoặc tắt máy.
  - **Nâng cấp toàn diện từ bản mẫu:** Kế thừa cấu trúc 3 loại trang chuẩn của hồ sơ thiết kế nội thất nhưng bổ sung nhiều tùy chọn lưới ảnh (1 ảnh, 2 ảnh, 3 ảnh), chọn bảng màu, công cụ chấm điểm định vị trên mặt bằng 2D, chế độ Auto-Generate hàng loạt từ thư mục ảnh, và hệ thống chuẩn hóa nhãn Việt/Anh tự động.

---

## 2. KIẾN TRÚC CÔNG NGHỆ (TECH STACK)
- **Framework:** React 18+ với Vite + TypeScript (nhẹ, build ra file tĩnh dễ chạy offline hoặc host lên Vercel/GitHub Pages).
- **Styling:** Tailwind CSS + Lucide React (icons).
- **Quản lý State & Lưu trữ Offline:**
  - `Zustand` (quản lý state toàn cục của dự án, danh sách trang, thông tin chủ đầu tư).
  - `idb-keyval` hoặc `Dexie.js` (lưu trữ file ảnh gốc dưới dạng Blob/ArrayBuffer vào IndexedDB để tránh giới hạn 5MB của LocalStorage).
- **Kéo thả & Sắp xếp (Drag & Drop):** `@dnd-kit/core` & `@dnd-kit/sortable` (kéo thả ảnh vào khung, kéo thả đổi thứ tự các trang).
- **Xử lý & Xuất PDF chất lượng cao:**
  - `jspdf` kết hợp `html-to-image` (render qua Canvas độ phân giải cao 1920x1080px hoặc 2560x1440px) đảm bảo font tiếng Việt có dấu hiển thị sắc nét, không vỡ hình, hỗ trợ xuất file nặng 20-50 trang mượt mà.
- **PWA (Offline Support):** `vite-plugin-pwa` để cài đặt thành ứng dụng desktop độc lập trên Windows 10 và chạy không cần mạng Internet.

---

## 3. HỆ THỐNG CHUẨN HÓA NGÔN NGỮ & NHÃN HIỂN THỊ (TYPOGRAPHY & LABEL ENGINE)
Khắc phục triệt để lỗi sai chính tả (như `INVESTER`) và sự thiếu nhất quán về căn lề/khoảng cách chữ của các mẫu thủ công bằng bộ từ điển nhãn chuẩn hóa. Người dùng chọn **1 trong 3 chế độ hiển thị nhãn** ở Cài đặt chung (toàn bộ các trang tự động cập nhật theo):
1. **Tiếng Việt thuần (Vietnamese Standard):**
   - Bìa: `CHỦ ĐẦU TƯ:` | `ĐỊA ĐIỂM:` | `HẠNG MỤC:` | `ĐƠN VỊ THIẾT KẾ:`
   - Trang ảnh: `CHỦ ĐẦU TƯ` | `KHÔNG GIAN` | `VỊ TRÍ MẶT BẰNG` | `GHI CHÚ VẬT LIỆU`
2. **Tiếng Anh chuẩn (English Architectural):**
   - Bìa: `INVESTOR:` | `LOCATION:` | `SCOPE:` | `DESIGN STUDIO:`
   - Trang ảnh: `INVESTOR` | `SPACE / ZONE` | `KEY PLAN` | `MATERIAL NOTES`
3. **Song ngữ Việt - Anh (Bilingual Luxury):**
   - Hiển thị dòng chính tiếng Việt in đậm + dòng phụ tiếng Anh chữ nhỏ mảnh bên dưới (VD: `CHỦ ĐẦU TƯ / INVESTOR`, `KHÔNG GIAN / SPACE`, `VỊ TRÍ MẶT BẰNG / KEY PLAN`).
- **Quy tắc chuẩn hóa chữ tự động (Auto-Formatting):** Tự động loại bỏ khoảng trắng thừa, chuẩn hóa viết hoa (Uppercase) cho tiêu đề phòng và địa điểm, đảm bảo khoảng cách ký tự (`letter-spacing`) đồng nhất trên mọi trang.

---

## 4. PHÂN TÍCH CẤU TRÚC HỒ SƠ & HỆ THỐNG BỐ CỤC (LAYOUT ENGINE)
Khổ giấy mặc định: **16:9 Landscape (`1920px x 1080px` hoặc `297mm x 167mm`)**.

### 4.1. Nhóm 1: Trang Bìa Dự Án (Cover Page Templates)
Cho phép người dùng nhập: Tên tiêu đề lớn (VD: `DỰ ÁN` / `HỒ SƠ THIẾT KẾ NỘI THẤT`), Tên Chủ đầu tư (`Mr. Nguyễn Đình Diễn`), Địa điểm (`THANH HOÁ`), Ngày tháng/Mã hồ sơ, Logo & Tên đơn vị thiết kế (`XHOME Design` hoặc logo tự tải lên).
- **Layout Cover 01 (Classic Band - Kế thừa bản mẫu):** Nền tối chuyển sắc (Dark Gradient), dải băng màu nâu be (Warm Taupe `#C2A890`) nằm ngang chính giữa chứa thông tin dự án được căn thẳng hàng trái/giữa chuẩn xác, logo đơn vị thiết kế ở chân trang.
- **Layout Cover 02 (Full-Bleed Hero):** 1 ảnh phối cảnh đẹp nhất tràn viền 100%, phủ lớp gradient đen mờ bên trái hoặc bên dưới để làm nổi bật khối thông tin dự án và logo.
- **Layout Cover 03 (Editorial Split):** Chia đôi màn hình (60% ảnh phối cảnh bên phải, 40% nền trắng/đen tối giản bên trái chứa typography lớn).

### 4.2. Nhóm 2: Trang Chuyển Tiếp Phân Khu (Section Divider Templates)
Dùng để ngăn cách các không gian (VD: `PHÒNG KHÁCH - BẾP`, `PHÒNG NGỦ MASTER`, `PHÒNG NGỦ CON`).
- **Layout Divider 01 (Horizontal Band - Kế thừa bản mẫu):** Nền tối sang trọng với dải băng màu nhấn ở giữa, tên không gian căn giữa in hoa.
- **Layout Divider 02 (Minimalist Numbered):** Đánh số thứ tự khu vực cỡ lớn mờ làm nền (VD: `01`, `02`, `03`), tên phòng sắc nét đè lên trên kèm đường kẻ mảnh.
- **Layout Divider 03 (Preview Strip):** Tên không gian bên trái, bên phải hiển thị 3 khung ảnh thu nhỏ (thumbnail) xem trước của không gian đó.

### 4.3. Nhóm 3: Trang Trình Bày Ảnh Phối Cảnh (Content Page Templates)
Hỗ trợ tự động kế thừa thông tin "Chủ đầu tư" từ trang bìa và "Tên không gian" từ trang phân khu gần nhất (vẫn cho phép sửa đè từng trang nếu muốn).
- **Layout Content 01 (Sidebar Info - Kế thừa & nâng cấp từ bản mẫu):**
  - **Cột trái (72% chiều rộng):** Khung ảnh render lớn (tự động crop/fit thông minh, cho phép kéo chỉnh vị trí tâm ảnh - pan/zoom).
  - **Cột phải (28% chiều rộng):** Nền sáng (hoặc tối theo theme), chia các khối thông tin có đường kẻ mảnh tinh tế:
    1. `CHỦ ĐẦU TƯ`: Tên khách hàng.
    2. `KHÔNG GIAN`: Tên phòng hiện tại.
    3. `VỊ TRÍ MẶT BẰNG`: Khung hiển thị ảnh mặt bằng 2D tổng thể + **Công cụ chấm điểm đỏ & hình nón hướng nhìn (Camera Pin & View Cone)** trực tiếp trên mặt bằng để khách biết góc render này đang đứng ở đâu nhìn về hướng nào. (Nếu dự án chưa tải lên mặt bằng 2D, cho phép chọn ẩn mục này để không bị khoảng trắng trống như file cũ).
    4. *(Tùy chọn)* Ghi chú vật liệu / số trang (`01 / 19`).
- **Layout Content 02 (Full-Bleed + Floating Card):** Ảnh phối cảnh tràn 100% trang, góc dưới bên phải có thẻ thông tin mờ (Glassmorphism) chứa tên phòng, chủ đầu tư và góc nhìn mặt bằng.
- **Layout Content 03 (2-Image Split - So sánh góc nhìn):** Chia 2 ảnh ngang hoặc dọc (tỷ lệ 50/50 hoặc 65/35) kèm thanh header/footer mỏng chứa thông tin dự án. Rất hợp để đặt 2 góc nhìn của cùng một phòng nhỏ (như phòng ngủ con, WC).
- **Layout Content 04 (3-Image Gallery - Chi tiết vật liệu/decor):** 1 ảnh chính lớn bên trái + 2 ảnh chi tiết nhỏ xếp chồng bên phải.

---

## 5. TÍNH NĂNG CHI TIẾT & LUỒNG NGƯỜI DÙNG (UX/UI WORKFLOW)

### 5.1. Giao diện làm việc 3 cột (Studio Workspace)
1. **Cột trái (240px) - Quản lý danh sách trang (Page Navigator):**
   - Hiển thị thumbnail trực quan của toàn bộ các trang trong file PDF.
   - Nút `+ Thêm trang` (chọn nhanh: Trang bìa, Trang tên phòng, Trang ảnh).
   - Nút **`Tạo nhanh theo thư mục phòng (Batch Auto-Generate)`**: Mở modal cho phép người dùng tạo các nhóm phòng (VD: Phòng Khách - Bếp, Phòng Ngủ Master...), kéo thả hàng loạt 20-50 ảnh vào từng nhóm -> App tự động sinh Trang bìa + Trang ngăn cách từng phòng + Toàn bộ trang ảnh tương ứng chỉ trong 1 cú click.
   - Kéo thả để đổi vị trí trang, nhân bản (Duplicate) hoặc xóa trang.
2. **Khu vực giữa (Fluid) - Bàn thiết kế trực quan (Live Canvas):**
   - Hiển thị trang đang chọn đúng tỷ lệ 16:9.
   - Cho phép **click trực tiếp vào chữ trên trang để sửa** (Inline editing) hoặc kéo thả ảnh từ máy tính thẳng vào khung ảnh trên trang.
   - Nút zoom In/Out, bật/tắt lưới căn lề.
3. **Cột phải (320px) - Bảng điều khiển thuộc tính (Inspector Panel):**
   - **Tab 1: Thiết lập Dự án & Thương hiệu (Global Settings):**
     - Nhập Tên dự án, Chủ đầu tư, Địa chỉ, Đơn vị thiết kế, Upload Logo công ty.
     - Chọn **Chế độ nhãn (Label Mode):** Tiếng Việt thuần / Tiếng Anh / Song ngữ.
     - Tải lên ảnh **Mặt bằng tổng thể (Floor Plan)** dùng chung cho cả dự án (kèm nút bật/tắt hiển thị ô Vị trí mặt bằng trên toàn bộ hồ sơ).
     - Chọn **Bộ giao diện màu (Theme Preset):**
       - *X-Luxury (Mặc định):* Đen than `#1A1A1A` + Nâu be `#C2A890` + Trắng `#FFFFFF` (chuẩn theo file mẫu).
       - *Modern Minimal:* Trắng tinh `#FFFFFF` + Xám nhạt `#F4F4F5` + Đen mực `#111827`.
       - *Neo-Classic Gold:* Xanh đen `#0F172A` + Vàng đồng `#D4AF37` + Kem `#FAF8F5`.
     - Chọn cặp Font chữ tiếng Việt chuẩn kiến trúc (`Montserrat` + `Be Vietnam Pro`, hoặc `Playfair Display` + `Inter`).
   - **Tab 2: Bố cục trang hiện tại (Page Layout):**
     - Lưới icon trực quan để đổi qua lại giữa các mẫu Layout (01, 02, 03, 04) mà không mất ảnh đã chèn.
     - Tùy chỉnh tỷ lệ lề (Padding: Tràn viền 0px hoặc Có khung trắng 24px/40px).
   - **Tab 3: Chỉnh sửa Ảnh & Vị trí mặt bằng (Media & Pin):**
     - Thanh trượt Zoom ảnh (100% - 200%) và kéo tâm ảnh trong khung.
     - **Bản đồ mini mặt bằng:** Click chuột lên ảnh mặt bằng thu nhỏ để đặt ghim vị trí camera (`Red Dot`) và xoay thanh trượt góc hướng nhìn (`View Cone` 0° - 360°) cho riêng trang đang chọn. Hỗ trợ nút "Sao chép vị trí ghim từ trang trước" để chỉnh nhanh các góc chụp gần nhau.

### 5.2. Quy trình Xuất File PDF & Lưu Dự Án
- **Xuất PDF (Export PDF):**
  - Chọn độ phân giải: *Gửi Zalo/Xem nhanh (1280x720px)*, *Trình chiếu chuẩn (1920x1080px Full HD)*, hoặc *In ấn cao cấp (2560x1440px 2K)*.
  - Đặt tên file tự động không dấu chuẩn hóa: `[YYMMDD] - [Ten Du An] - [Ten Chu Dau Tu].pdf`.
  - Hiển thị thanh tiến trình kết xuất từng trang và tự giải phóng bộ nhớ sau mỗi trang để tránh tràn RAM.
- **Lưu & Mở lại gói dự án (.zip):**
  - Đóng gói file cấu hình `project.json` + toàn bộ ảnh gốc vào 1 file `.zip` lưu trên ổ cứng Windows để mở lại chỉnh sửa bất cứ lúc nào.

---

## 6. CẤU TRÚC DỮ LIỆU CỐT LÕI (DATA SCHEMA - TYPESCRIPT)

```typescript
export type ThemeId = 'x-luxury' | 'modern-minimal' | 'neo-classic-gold';
export type LabelLanguageMode = 'vi' | 'en' | 'bilingual';
export type FontPairingId = 'sans-modern' | 'serif-luxury' | 'architect-clean';

export interface FloorPlan {
  id: string;
  name: string;         // VD: "Tầng 1", "Tầng 2"
  imageId: string;      // Tham chiếu MediaBlob trong IndexedDB
}

export interface ProjectSettings {
  projectName: string;          // VD: "HỒ SƠ THIẾT KẾ NỘI THẤT"
  investorName: string;         // VD: "Mr. Nguyễn Đình Diễn"
  address: string;              // VD: "THANH HOÁ"
  scope: string;                // VD: "Thiết kế Nội thất"
  documentDate: string;         // VD: "12/2026"
  documentCode: string;         // VD: "HS-01"
  studioName: string;           // VD: "XHOME Design"
  studioLogoId?: string;        // Tham chiếu ảnh logo lưu trong IndexedDB
  floorPlans: FloorPlan[];      // Danh sách mặt bằng nhiều tầng
  showFloorPlanBox: boolean;    // Bật/tắt khung Vị trí mặt bằng trên các trang
  labelLanguage: LabelLanguageMode; // Tiếng Việt / Tiếng Anh / Song ngữ
  theme: ThemeId;
  fontPairing: FontPairingId;
  showPageNumbers: boolean;
}

export interface CameraPin {
  x: number;       // Tọa độ % (0 - 100) trên ảnh mặt bằng
  y: number;       // Tọa độ % (0 - 100) trên ảnh mặt bằng
  angle: number;   // Góc xoay hướng nhìn (0 - 360 độ)
  visible: boolean;
}

export interface PageImageSlot {
  id: string;
  imageId?: string; // Tham chiếu tới ảnh lưu trong IndexedDB (đã nén tối ưu <= 2560px)
  fitMode: 'cover' | 'contain'; // Fill (kéo/zoom) hoặc Fit (nguyên ảnh)
  zoom: number;     // Mặc định 1 (1 - 2)
  offsetX: number;  // Vị trí pan X (%)
  offsetY: number;  // Vị trí pan Y (%)
  caption?: string; // Ghi chú góc chụp (tùy chọn)
}

export type PageType = 'cover' | 'divider' | 'content';

export interface PortfolioPage {
  id: string;
  order: number;
  type: PageType;
  layoutId: string; // 'cover-1'..'cover-3', 'divider-1'..'divider-3', 'content-1'..'content-4'
  roomName: string; // VD: "PHÒNG KHÁCH - BẾP"
  roomNameOverridden?: boolean;
  customInvestorName?: string;
  subTitle?: string;
  materialNotes?: string;
  floorPlanId?: string; // Gắn mặc định ở Divider hoặc ghi đè riêng từng trang Content
  floorPlanOverridden?: boolean;
  images: PageImageSlot[];
  cameraPin?: CameraPin;
  paddingMode: 'bleed' | 'framed';
  splitOrientation?: 'horizontal' | 'vertical';
  splitRatio?: '50-50' | '65-35';
}