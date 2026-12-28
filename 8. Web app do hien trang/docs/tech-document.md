# BẢN ĐẶC TẢ KỸ THUẬT: SITE-SURVEY PRO (v1.11)

**Ứng dụng đo đạc hiện trạng nội thất (Offline-First PWA — Tối ưu Điện thoại & Mọi dòng Máy tính bảng: Samsung Galaxy Tab, iPad, Android Tablet)**

## 1. Mục tiêu & Kiến trúc tổng thể

Xây dựng ứng dụng web tiến bộ (**PWA**) chuyên dụng cho kỹ sư/thợ khảo sát nội thất tại công trường, hoạt động mượt mà trên **Điện thoại (Android/iOS), Máy tính bảng (Samsung Galaxy Tab, iPad, Xiaomi Pad, Surface...) và Windows PC**.

* **100% Offline-First:** Tạo dự án, vẽ mặt bằng, chụp ảnh, ghi chú, xuất PDF / CAD / SketchUp hoàn toàn không cần Internet.
* **Đơn vị chuẩn duy nhất:** Milimét (`mm`) cho toàn bộ hệ thống (Canvas, JSON, PDF, DXF, SketchUp).
* **Hệ tọa độ gốc (Geometry Core):** Đường nối các đỉnh `vertices` luôn là **Mép trong (Lọt lòng / Thông thủy)** khớp trực tiếp số bắn thước laser; thứ tự đỉnh chuẩn **chiều kim đồng hồ (CW)**; độ dày tường (`110/200mm`) luôn đẩy **ra phía ngoài** để thống nhất trái–phải giữa Mặt bằng, Mặt đứng, AutoCAD và SketchUp (không ngược mặt).
* **Quản lý đa phòng (Multi-Room):** Mỗi phòng trong công trình độc lập với hệ tọa độ riêng `(0, 0)`. Khi xuất PDF sẽ nối tiếp từng phòng; khi xuất DXF / SketchUp cho phép chọn xuất **1 phòng hiện tại** hoặc **toàn bộ dự án** (các phòng tự xếp gọn thành hàng cạnh nhau kèm nhãn tên phòng).
* **Bố cục hiển thị chuẩn CAD VN (v1.5):** 2 lớp Dim bên ngoài tường (Lớp 1: Dim chi tiết tự chia theo Cửa & Cột áp tường; Lớp 2: Dim tổng có nền che đường dim), vòng tròn nhãn `A, B, C, D` đặt ngoài cùng không chồng lấn; hỗ trợ nhập khoảng cách 2 đầu (`Cách mép trái` / `Cách mép phải`), kéo trượt Cửa/MEP dọc tường, `Chia đôi tường` / `Tạo hốc giật cấp` & kéo đỉnh góc; Cột tự động hít sát tường `0 mm` đồng bộ Mặt bằng → Mặt đứng → DXF/DAE; Keypad 1 tay tự bôi chọn số cũ + nút `Xóa hết` + hỗ trợ bàn phím vật lý; Bottom Inspector Drawer trên điện thoại dọc và PDF A4 tiếng Việt có dấu 100%.
* **Chuẩn hóa sai số & Chống xoay trục SketchUp (v1.6):** Tách riêng `Dài hình học` và `Tổng đo laser (thực tế)` hiển thị dạng `3600 [Đo: 3580 | -20]` trên Mặt bằng, Ma trận, DXF & PDF; chọn **Tường chuẩn trục `0°` (`datumWallId` ★)** tự động xoay phòng bám tuyệt đối trục Đỏ SketchUp khi xuất `.rbz` / `.dae` / `.dxf`; tự động sinh **Khung vuông 90° nội tiếp an toàn** (`00_KhungVuong_AnToan` / `00_KHUNG_VUONG_90`) để vẽ đồ CNC không bị kích; tự hiện số đo góc tại các đỉnh lệch `≠ 90°` và 4 tia laser raycast cho cột giữa phòng.
* **Chuẩn hóa UI/UX CAD, Dim TCVN `-90°` & Mobile/Tablet Toolbar (v1.7):** Công tắc 2 chế độ không mất dữ liệu `Vuông 90° | Xéo thực tế` đồng bộ cả khi xuất file; chữ Dim tuân thủ chuẩn TCVN/ISO AutoCAD `[-90°, +90°)` (tường đứng xoay `-90°` đọc từ dưới lên trên, tường xéo bám song song theo góc tường); mở rộng Auto-Repel chống chồng chéo cho cả Dim ngoài tường & Hốc tường; thanh công cụ tự động nhảy dòng (`flex-wrap` trên Desktop/Tablet, lưới 5 cột 2 hàng kèm nút Thu gọn/Mở rộng trên Điện thoại).
* **CAD Leader Callout, Sửa Dim chi tiết & Quản lý Dự án/Phòng (v1.8):** Đường gióng CAD gãy khúc kéo ra ngoài chu vi phòng cho mọi tường ngắn/hốc tường kèm vùng cấm bảo vệ lòng phòng; click trực tiếp từng đoạn Dim chi tiết & Dim tổng để chỉnh sửa bằng Keypad; `Tạo hốc tường` / `Chia đôi tường` an toàn tự tìm khoảng trống lớn nhất không cắt đè cửa; trình quản lý Dự án (tìm kiếm, tạo mới kèm thông tin, sửa/đổi tên, nhân bản, xóa có xác nhận) & trình quản lý Phòng (đổi tên, nhân bản, xóa có xác nhận, xem diện tích `m²`).
* **Chuẩn Dim Kỹ Thuật TCVN — Cắt Dim & Bằng Dim 3 Lớp (v1.9):** Module `cadDims.ts` tự động gom **Bằng dim** thẳng hàng tuyệt đối 3 lớp bên ngoài khung bao cho 4 mặt Trên/Dưới/Trái/Phải (Lớp 1: Chi tiết cửa/cột; Lớp 2: Đoạn tường thẳng hàng; Lớp 3: Tổng bao ngoài khi mặt có ≥ 2 tường), **Cắt chân dim** đều gọn không đâm xuyên tường, **gạch chéo 45° (Architectural Tick)** tại mọi nút chia và chữ số đặt gọn trên đường dim (TCVN `[-90°, +90°)`), đồng bộ cả Canvas 2D lẫn AutoCAD `.dxf`; riêng tường xéo vẫn giữ Dim chạy song song bám theo tường xéo.
* **Phân biệt Số Chưa Đo (`~` mờ) & Chống Sót Số Đo (v1.10):** Module `measurement.ts` theo dõi trạng thái đo thực tế (`lengthMeasured`, `ceilingMeasured`, `measuredFields`) trên Tường, Trần, Cửa đi/Cửa sổ (`W`, `L/R`, `C/C1/C2`), Cột/Hộp KT, Dầm, Hộp rèm và MEP (tương thích ngược dự án cũ). Số ước lượng ban đầu hiển thị **mờ + nghiêng + dấu `~`** và tự chuyển **đậm, rõ nét** khi xác nhận qua Keypad/Ma trận; tường bị Solver tự co giãn hoặc đối tượng kéo tay trên canvas vẫn giữ trạng thái chưa đo; đoạn mép còn lại cạnh cửa/cột tự sáng đậm khi đã đo Tổng tường + Rộng + 1 bên mép. Header hiển thị badge vàng **`Còn N số chưa đo`** mở danh sách nhảy thẳng tới Keypad; Tab Xuất file nhắc nhẹ trước khi xuất (PDF giữ `~` nhạt cho số chưa đo, AutoCAD `.dxf` xuất số sạch).
* **Tường cong, Bo góc R (`Fillet R`) & Cột tròn `Ø` (v1.11):** Hỗ trợ đầy đủ tường cong cung tròn (`Wall.arcSagitta`, giới hạn góc cung $\le 180^\circ$ đảm bảo quy đổi 1-1 $h \leftrightarrow R$ và tính chiều dài cung $S$, diện tích hình viên phân chính xác), bo góc `Fillet R` tự động cắt lùi 2 tường kề chèn tường cong tiếp tuyến, và cột tròn (`ColumnItem.shape = 'round'`, nhập Đường kính `Ø` hoặc Chu vi `C` tự chia $\pi$, trừ diện tích $\pi(\emptyset/2)^2$). Hỗ trợ vẽ cung nối tiếp ngay trong chế độ **Chấm góc (`[Thẳng | ⌒ Cung tròn]` 3 điểm)**, tự nhận diện đoạn cong khi **Vẽ 1 nét (Freehand)**, kéo nút giữa tường uốn trực tiếp trên Canvas 2D, Cửa/MEP bám cong và tự trải phẳng Mặt đứng theo chiều dài cung $S$. Xuất **Native `ARC` & `CIRCLE`** chuẩn AutoCAD `.dxf`, xuất khối 3D mượt (24 cạnh cho cột tròn, 12–36 cạnh cho tường cong) trong `.dae` & Plugin `SiteSurveyImporter.rbz`, và xuất vector trong PDF A4.
* **Single Source of Truth:** Mọi góc nhìn (Mặt bằng, Ma trận, Mặt đứng, PDF, CAD, 3D SketchUp) đều sinh ra từ 1 cấu trúc dữ liệu JSON duy nhất.
* **Triển khai (Hosting):** Deploy Production trên **Vercel** tại https://site-survey-pro-five.vercel.app (domain gốc `/` riêng cho app, liên kết trực tiếp GitHub `SonVu91/antigravity-project` với `rootDirectory: "8. Web app do hien trang"`) nhằm tối ưu Service Worker caching và trải nghiệm cài đặt PWA (Add to Home Screen) trên Samsung Tab, iPad và Điện thoại.

### Stack công nghệ đề xuất

* **Core:** React 18 + TypeScript + Vite.
* **State & Undo/Redo:** Zustand + Zundo (lưu lịch sử thao tác tối thiểu 50 bước).
* **Canvas 2D Engine:** `Konva.js` (`react-konva`) — hỗ trợ tốt đa điểm (pinch-zoom, pan), chuẩn **W3C Pointer Events**, hit-testing chính xác và hiệu năng cao trên cả Chrome/Samsung Internet (Android) lẫn Safari (iOS/iPadOS).
* **Offline Database:** `IndexedDB` qua `Dexie.js` (lưu JSON dự án + ảnh thực tế đã nén dạng Blob/WebP cạnh dài tối đa `1600px`, ~150–250KB/ảnh). Tự động gọi `navigator.storage.persist()` trên Android/Samsung Tab để hệ điều hành không tự ý xóa dữ liệu offline.
* **PWA Caching:** `vite-plugin-pwa` (Workbox) cache toàn bộ app shell, font tiếng Việt và thư viện export để chạy offline tuyệt đối.
* **Sync / Backup không cần Server:** Đóng gói & nhập file `.survey.zip` (dùng `JSZip`, gồm `project.json` + thư mục `photos/`) kết hợp **Web Share API** để gửi trực tiếp qua Zalo/AirDrop/Quick Share từ điện thoại/máy tính bảng về máy tính văn phòng.

## 2. Tối ưu thực chiến cho Điện thoại & Đa dạng Máy tính bảng (Mobile/Tablet UX)

Đây là các yêu cầu bắt buộc để sử dụng thoải mái ngoài công trường (tay dính bụi, 1 tay cầm thước laser, nắng chói) trên cả **Samsung Galaxy Tab (tỷ lệ 16:10)**, **iPad (tỷ lệ 4:3)** và **Điện thoại**:

1. **Bố cục thích ứng đa tỷ lệ màn hình (Fluid Responsive Layout):**
   * **Điện thoại (Portrait):** Toàn bộ công cụ thao tác thường xuyên nằm ở vùng ngón cái (Bottom Bar + Bottom Sheet). Các nút chuyên biệt (`Cos`, `Dầm`, `Rèm`, `Chéo`) đặt dạng thanh trượt gọn hoặc nút nổi có thể thu gọn để tối đa diện tích bản vẽ. Vùng chạm tối thiểu `44x44px`.
   * **Máy tính bảng (Samsung Tab, iPad, Android Tablet):**
     * Tự động chia đôi giao diện (Split-View) khi xoay ngang (Landscape) — Bên trái là Canvas Mặt bằng, bên phải là Panel nhập số đo / Ma trận hoặc xem trước Mặt đứng trực tiếp.
     * **Hỗ trợ Đa cửa sổ (Multi-Window / Samsung DeX):** Giao diện tự co giãn linh hoạt theo kích thước cửa sổ thực tế (CSS Container Queries / Flexbox) để người dùng có thể mở song song app đo đạc và Zalo/Bản vẽ PDF trên cùng màn hình Samsung Tab.
2. **Hỗ trợ đa loại Bút cảm ứng (S-Pen, Apple Pencil, Universal Stylus) & Chống chạm nhầm:**
   * Sử dụng chuẩn **W3C Pointer Events (`e.pointerType`)** để phân biệt chính xác `'pen'`, `'touch'`, `'mouse'` trên mọi thiết bị.
   * Tách biệt thao tác: `1 ngón tay / Bút = Vẽ & Chọn`, `2 ngón tay = Pan & Pinch-Zoom`.
   * **Nút gạt `Chế độ Bút (Palm Rejection)`:** Khi bật, Canvas chỉ nhận nét vẽ từ `pointerType === 'pen'` (S-Pen, Apple Pencil...), chạm lòng bàn tay (`'touch'`) sẽ bị bỏ qua để không làm lệch bản vẽ.
   * **Tối ưu riêng cho Samsung S-Pen / Bút có nút bấm:**
     * Hỗ trợ **Hover Preview** (rê đầu bút cách màn hình để hiện tâm ngắm/điểm bắt dính trước khi chạm).
     * Hỗ trợ **nút hông trên S-Pen** (`e.buttons === 32` hoặc `e.button === 5`) để chuyển nhanh sang chế độ Xóa tạm thời hoặc Kéo khung hình (Pan).
3. **Bàn phím số 1 tay tích hợp máy tính nhanh:**
   * Tự xây dựng bàn phím số riêng trong Bottom Sheet (chặn bàn phím ảo mặc định của Android/iOS gây che bản vẽ).
   * Tích hợp sẵn phím **`+`** và **`-`** để cộng dồn nhanh khi phải bắn thước laser 2 chặng (ví dụ gõ `2450 + 1150` → tự tính `3600`).
   * Hàng phím gợi ý nhanh kích thước chuẩn nội thất (`110`, `200`, `900`, `2100`, `2200`, `2700`).
   * Hỗ trợ bàn phím rời (Bluetooth / Book Cover Keyboard trên Samsung Tab, iPad, PC) với phím tắt `Ctrl+Z`, `Ctrl+Y`, `Enter`, `Tab` khi nhập ở Tab Ma trận.
4. **Giữ sáng màn hình (Screen Wake Lock API):**
   * Tự động giữ màn hình không tắt khi đang ở màn hình vẽ/nhập số đo (hỗ trợ tốt trên Chrome Android/Samsung Tab và iOS/iPadOS 16.4+).
5. **Chế độ Ngoài trời / Chống chói (High-Contrast Sunlight Mode):**
   * Nút chuyển nhanh giao diện: **Tối (Dark)** / **Sáng tương phản cao (Sunlight CAD)** với bảng màu tương phản sâu đồng bộ toàn bộ 4 Tab (nền app `#f1f5f9`, bề mặt thẻ `#ffffff`, viền `#94a3b8`, chữ & nét CAD đậm sâu `#020617` / `#0369a1` / `#1d4ed8` / `#b45309` / `#047857` / `#b91c1c` / `#6d28d9`), số chưa đo (`~`) giữ độ mờ `0.68` đọc rõ ngoài nắng, nhãn cao độ MEP có nền che tách khỏi nét tường và bảng màu MEP riêng `getMepColor(category, isSunlight)`.
   * **Chống ép tối 2 lớp (Anti-Force-Dark cho Samsung Internet / Chrome Android):** Khai báo `color-scheme: only light` + `forced-color-adjust: none` và đồng bộ động `<meta name="color-scheme">` / `<meta name="theme-color">` theo theme; đồng thời vẽ nền đặc trực tiếp bên trong `<canvas>` Konva (Mặt bằng) và `<rect>` nền trong `<svg>` (Mặt đứng), kết hợp `force-light-surface` cho khung xem trước phiếu A4 để ngăn trình duyệt di động đảo màu làm chìm chữ Dim.
6. **Ghi chú nhanh bằng giọng nói (Voice Input / Memo):**
   * Ưu tiên **ghi âm ngắn offline (5–15 giây, lưu Audio Blob trong IndexedDB)** gắn trực tiếp vào từng bức tường (chạy 100% không cần mạng), kèm nút tùy chọn đọc số đo tiếng Việt (qua Web Speech API khi có mạng).

## 3. Phân rã giao diện & Chức năng (4 Tab chuẩn)

### Header (Thanh điều hướng trên)

* Quản lý nhiều phòng trong cùng 1 công trình: `[Phòng khách ▼]` | `[+ Phòng]` | `[Nhân bản]`.
* Badge kiểm lỗi thời gian thực (Real-time Validator): **`15.12 m² • 0 lỗi`** — bấm vào để tô đỏ các lỗi (tổng mảng con lệch tổng tường, cửa đè cột, thiếu cao độ trần `Trần: ___`).
* Công tắc chuyển lớp nhanh: **`Hiện trạng` | `Điện nước`**.
* Nút tiện ích: `Lưu`, `Gửi (.zip)`, `Chế độ Bút`, `Sáng/Tối`, tải Plugin **`SU .rbz`**.

### Tab 1: `① Mặt bằng` (2D Plan Editor)

* **Vẽ tay kết hợp 2 chế độ — Chấm góc (Polyline) & Vẽ phác 1 nét (Freehand-to-Ortho):** Khi tạo phòng `+ Trống (Vẽ tay)` tự bật ngay công cụ `Vẽ phác` ở chế độ mặc định **Chấm góc** (chấm từng đỉnh tự hít vuông 90° kèm đường gióng thẳng hàng điểm đầu, xem trước kích thước tạm mm, chạm lại điểm đầu / bấm `Khép kín` / `Enter` để tạo phòng, hỗ trợ `Lùi 1 điểm` & `Hủy`) và cho phép chuyển nhanh sang **Vẽ 1 nét** (Ramer-Douglas-Peucker + snap góc 90° nếu lệch < 15°, có `setPointerCapture` mượt khi kéo sát mép). Thanh chọn mẫu nhanh trên phòng trống đặt gọn phía trên không chặn thao tác vẽ và tự ẩn ngay khi bắt đầu vẽ. Hỗ trợ bật chế độ `Góc tự do` cho tường xéo.
* **Tạo phòng mẫu nhanh:** Khung chữ nhật, chữ L, chữ U cho các phòng đơn giản.
* **Chế độ `Hiện trạng`:**
  * Công cụ: `Tường`, `Cửa đi` (1 cánh mở quay, 2 cánh mở quay, cửa lùa, lỗ mở không cánh), `Cửa sổ` (mở quay, cửa lùa, vách kính cố định), `Cột/Hộp KT` (đối tượng `columns[]` độc lập — tự snap vào góc/mép tường hoặc đứng giữa phòng, tự trừ diện tích lọt lòng, giữ nguyên mạch tường chính trên Mặt đứng & Ma trận; vẫn hỗ trợ vẽ chu vi tường gãy khúc tự do), `Cos` (chênh cốt sàn), `Dầm` (dầm trần), `Rèm` (hộp rèm), `Chéo` (đo đường chéo kiểm tra vuông góc).
  * **Quy ước nhãn chuẩn thợ Việt hiển thị trực tiếp trên mặt bằng:**
    * Cửa đi: `C: 2200` (chiều cao cửa).
    * Cửa sổ: `C1: 900` (cao bệ cửa) và `C2: 1400` (cao cánh cửa sổ).
    * Trần: `Trần: 2700` đặt ở tâm phòng.
  * **Cơ chế Khóa (Lock), Solver & Đường chéo thực tế:**
    * Khóa (`Lock`) các đoạn đã đo chắc chắn; khi sửa chiều dài 1 cạnh vuông góc, bộ giải (`solver.ts`) tự co giãn thông minh các cạnh song song/liền kề chưa khóa để giữ đa giác khép kín (nếu cạnh đối diện đã khóa sẽ báo sai số lệch, ví dụ `+20 / 2580 (2600)`).
    * Khi nhập đường chéo (`diagonals`), mặc định cảnh báo độ lệch góc vuông (`mm`/độ) kèm nút tùy chọn **"Áp dụng nắn méo hình học"** để dựng đúng góc xéo theo tam giác cạnh–cạnh–chéo.
* **Chế độ `Điện nước` (MEP):**
  * Làm mờ nét kiến trúc xuống 30% opacity và khóa bắt sự kiện lớp kiến trúc (`listening=false`) để không bị chọn nhầm Cửa/Dầm/Cột khi đang đặt MEP; bổ sung nút `Chọn / Kéo` tách biệt với chế độ đặt thiết bị.
  * Tự động hít sát tường gần nhất (vùng chạm rộng `450 mm`) kèm đường gióng khoảng cách Trái/Phải bấm sửa trực tiếp; chạm sâu trong lòng phòng tự tạo điểm MEP tự do (`room.mepPoints[]` — đèn trần, thoát sàn, ổ cắm sàn) kèm 4 tia khoảng cách đến tường; kéo thả linh hoạt chuyển tường hoặc tách ra giữa phòng, tự cập nhật cao độ `Z` mặc định khi đổi loại thiết bị, hỗ trợ bấm sửa cao độ `Z` trực tiếp trên Mặt đứng, chỉnh sửa tại Tab Ma trận và xuất đồng bộ sang DXF / DAE / PDF.

### Tab 2: `② Ma trận` (Bảng nhập liệu tốc độ cao)

* Giao diện dạng bảng tính gọn gàng liệt kê toàn bộ tường (`A, B, C, D...`), chiều dài, độ dày, danh sách cửa (`Rộng`, `C1`, `C2`), `Dầm`, `Hộp rèm`.
* Cho phép gõ/sửa liên tục nhiều thông số mà không cần zoom qua lại trên bản vẽ 2D. Thay đổi ở Ma trận cập nhật tức thì sang Mặt bằng và Mặt đứng.

### Tab 3: `③ Mặt đứng & Ảnh` (Auto Elevations & Site Photos)

* Tự động trải phẳng từng bức tường (nhìn từ trong phòng ra), tự động vẽ: Cửa đi, Cửa sổ (đúng `C1/C2`), Cột, Dầm trần nhô xuống, Hộp rèm, và vị trí Điện/Nước kèm cao độ (`±0`, `+300`, `+1100`, `+2700`).
* Chạm trực tiếp vào đối tượng trên mặt đứng để chỉnh nhanh cao độ.
* Khung **`+ Thêm ảnh thực tế`** ngay dưới mỗi mặt đứng: Chụp trực tiếp từ camera hoặc chọn thư viện; tích hợp trình **vẽ mũi tên + gõ chữ chú thích nhanh lên ảnh** (hỗ trợ mượt bằng S-Pen / Apple Pencil).

### Tab 4: `④ Xuất file` (Export Hub & Phiếu A4)

* Xem trước **Phiếu khảo sát hiện trạng A4** (tự dàn trang: Mặt bằng + thông tin công trình + bảng diện tích + các mặt đứng kèm ảnh thực tế song song). Tích hợp mục **Hồ sơ công ty (Company Profile)** lưu sẵn trong IndexedDB (Logo ảnh, Tên công ty, SĐT/Website, tên kỹ thuật viên mặc định) để tự động điền vào khung tên PDF A4.
* Chọn phạm vi xuất: **Phòng hiện tại** hoặc **Toàn bộ dự án** (PDF nối tiếp từng phòng; DXF/SketchUp xếp gọn các phòng thành hàng cạnh nhau kèm tên phòng).
* Nút xuất 1 chạm (hoạt động 100% Offline, hỗ trợ lưu file trực tiếp hoặc chia sẻ qua Zalo/Quick Share/AirDrop):
  * **Xuất PDF (A4 Vector)**
  * **Xuất AutoCAD (`.dxf`)**
  * **Xuất SketchUp Plugin Data (`.survey.json`)**
  * **Xuất SketchUp 3D trực tiếp (`.dae`)**
  * **Xuất Gói dự án (`.survey.zip`)**

## 4. Cấu trúc dữ liệu chuẩn (JSON Schema)

```json
{
  "schemaVersion": "1.4",
  "projectId": "uuid-v4",
  "meta": {
    "name": "Căn hộ 1205 - Chung cư X",
    "client": "Anh Nam",
    "address": "Thanh Hóa",
    "surveyor": "Kỹ thuật viên",
    "date": "2026-12-28",
    "notes": ""
  },
  "rooms": [
    {
      "roomId": "room-1",
      "name": "Phòng ngủ mẫu",
      "coordinateConvention": "inner_face_cw",
      "ceilingHeight": 2700,
      "defaultWallThickness": 110,
      "vertices": [
        { "id": "v1", "x": 0, "y": 0 },
        { "id": "v2", "x": 3600, "y": 0 }
      ],
      "walls": [
        {
          "id": "w1",
          "label": "A",
          "startVertexId": "v1",
          "endVertexId": "v2",
          "thickness": 200,
          "isFacade": false,
          "measuredTotal": 3600,
          "locked": false,
          "openings": [
            {
              "id": "op1",
              "type": "door",
              "subType": "single_swing",
              "offsetFromStart": 1000,
              "width": 900,
              "sillHeight": 0,
              "height": 2200,
              "swingDirection": "inward_right",
              "hasLeaf": true
            }
          ],
          "beams": [
            { "id": "b1", "offsetFromStart": 0, "length": 3600, "dropHeight": 350, "depth": 220 }
          ],
          "curtainBoxes": [
            { "id": "cb1", "offsetFromStart": 0, "length": 3600, "width": 180, "depth": 180 }
          ],
          "mepPoints": [
            { "id": "m1", "category": "outlet", "offsetFromStart": 600, "elevationZ": 300, "note": "Ổ cắm đầu giường" }
          ],
          "photos": [
            { "id": "p1", "blobKey": "img_001", "annotations": [] }
          ],
          "voiceNotes": [
            { "id": "vn1", "blobKey": "audio_001", "durationSec": 8 }
          ]
        }
      ],
      "columns": [
        {
          "id": "col1",
          "kind": "column",
          "x": 0,
          "y": 0,
          "width": 220,
          "depth": 400,
          "rotationDeg": 0,
          "attachedWallId": "w1",
          "label": "Cột KT1"
        }
      ],
      "floorLevels": [
        { "id": "fl1", "x": 1800, "y": 2100, "value": 0, "label": "Cos ±0.000" }
      ],
      "diagonals": [
        { "id": "d1", "vStart": "v1", "vEnd": "v3", "measuredLength": 5532, "applied": false }
      ]
    }
  ]
}
```

*Ghi chú mở rộng Schema v1.4:*
* `openings.subType`: Cửa đi (`single_swing`, `double_swing`, `sliding`, `opening_no_leaf`); Cửa sổ (`casement`, `sliding_window`, `fixed_glass`).
* `mepPoints.category`: `outlet`, `switch`, `water_supply`, `water_drain`, `ac_drain`, `light_point`, `network_tv`.
* `columns[].kind`: `column` (Cột kết cấu) hoặc `shaft` (Hộp kỹ thuật); tọa độ `(x, y)` tính theo hệ lọt lòng phòng.
* `companyProfile` (lưu riêng trong bảng `settings` của IndexedDB): `{ companyName, phone, website, defaultSurveyor, logoBlobKey }`.

## 5. Tiêu chuẩn kỹ thuật xuất bản vẽ (CAD, SketchUp & PDF)

Toàn bộ bộ xuất file chạy **100% ở phía Client (Offline)**.

### 5.1. Xuất AutoCAD (`.dxf`)

* **Thư viện:** `@tarikjabiri/dxf` hoặc `dxf-writer` (chuẩn DXF R2000/AC1015, hỗ trợ Unicode tiếng Việt).
* **Tỷ lệ & Đơn vị:** Đúng **1:1**, đơn vị `mm` (`$INSUNITS = 4`).
* **Phân tách Layer chuẩn:**
  * `01_TUONG` (Trắng/7), `02_COT_HOPKT` (Hatch solid), `03_CUA_DI` (Xanh dương/5), `04_CUA_SO` (Xanh lơ/4), `05_DAM_REM` (Nét đứt, Tím/6), `06_MEP_DIEN_NUOC` (Đỏ/1), `07_DIM` (Xám/8), `08_TEXT` (Vàng/2), `09_MAT_DUNG`.
* **Bố cục Model Space:** Xuất **Mặt bằng + Toàn bộ Mặt đứng trải phẳng** đặt thẳng hàng bên cạnh nhau để mở CAD là triển khai được ngay.

### 5.2. Xuất SketchUp 3D (Song song 2 phương án)

1. **Phương án tối ưu — Plugin `SiteSurveyImporter.rbz` (Khuyên dùng cho SketchUp Pro 2020–2026):**
   * Viết sẵn bộ plugin Ruby gọn nhẹ đóng gói `.rbz`, cho phép tải trực tiếp từ nút `SU .rbz` trên header của web app.
   * Người dùng cài 1 lần vào SketchUp (`Extension Manager → Install Extension`).
   * Khi nhập file `.survey.json`, plugin tự động dựng **Native Solid Groups** (không rác, không mặt ngược / reversed faces): `01_San`, `02_Tuong` (đã Push/Pull đục lỗ cửa chuẩn `C1/C2`), `03_Cot`, `04_DamTran`, `05_HopRem`, `06_MEP_Markers`.
   * Tự động tạo **Tags (Layers)** và **Scenes** (Top, Mặt đứng A, B, C, D).
2. **Phương án dự phòng — Xuất trực tiếp `.dae` (COLLADA 1.4.1):**
   * Dùng khi mở trên máy không cài plugin. Xuất lưới sạch (clean polygons), đơn vị `<unit meter="0.001" name="millimeter"/>`, tách sẵn Node/Group cho Sàn, Tường, Cột, Dầm.

### 5.3. Xuất Phiếu khảo sát A4 (`.pdf`)

* **Thư viện:** `jsPDF` + `svg2pdf.js` (xuất vector nét căng, nhúng font tiếng Việt `Roboto` hoặc `Be Vietnam Pro`).
* Đảm bảo tỷ lệ bản vẽ rõ ràng, ảnh chụp hiện trạng không bị méo tỷ lệ, có khung tên công ty tùy chỉnh.

## 6. Cấu trúc thư mục dự án

```text
8. Web app do hien trang/
├── docs/
│   └── tech-document.md              # Bản đặc tả kỹ thuật chuẩn (v1.4)
├── public/
│   ├── manifest.json                 # Cấu hình PWA (Add to Home Screen Android/iOS)
│   ├── plugins/
│   │   └── SiteSurveyImporter.rbz    # Plugin SketchUp đóng gói sẵn để tải từ Header
│   └── icons/
├── sketchup-plugin/                  # Mã nguồn Ruby của plugin .rbz
│   ├── site_survey_importer.rb
│   └── site_survey_importer/main.rb
├── src/
│   ├── core/
│   │   ├── schema.ts                 # TypeScript interfaces & Zod validation
│   │   ├── geometry.ts               # Thuật toán nắn vuông, tọa độ, tính diện tích
│   │   ├── validator.ts              # Kiểm lỗi real-time (diện tích, sai số, xung đột)
│   │   ├── solver.ts                 # Bộ giải ràng buộc kích thước (Lock/Unlock)
│   │   └── storage.ts                # Dexie.js (IndexedDB) + Storage Persistence
│   ├── exporters/
│   │   ├── dxfExporter.ts            # Xuất AutoCAD .dxf
│   │   ├── daeExporter.ts            # Xuất SketchUp .dae
│   │   ├── pdfExporter.ts            # Xuất Phiếu A4 vector PDF
│   │   └── zipBackup.ts              # Đóng gói / Khôi phục .survey.zip + Web Share
│   ├── components/
│   │   ├── PlanCanvas/               # Canvas 2D (Konva), W3C Pointer Events, S-Pen/Pencil
│   │   ├── MatrixView/               # Tab Ma trận nhập liệu nhanh
│   │   ├── ElevationView/            # Tab Mặt đứng + chụp/vẽ chú thích lên ảnh
│   │   ├── ReportPreview/            # Tab Xuất file & Xem trước A4
│   │   └── KeypadSheet/              # Bàn phím số 1 tay (+/-, gợi ý nhanh, Lock)
│   ├── hooks/
│   │   └── useWakeLock.ts            # Giữ sáng màn hình trên Mobile/Tablet
│   ├── store/
│   │   └── useSurveyStore.ts         # Zustand + Zundo (Undo/Redo)
│   └── App.tsx
└── vite.config.ts                    # Cấu hình vite-plugin-pwa
```

## 7. Lộ trình triển khai chia giai đoạn (Milestones cho Antigravity)

* **Giai đoạn 1 — Core 2D, Đa nền tảng Mobile/Tablet & Offline PWA:**
  * Dựng khung PWA offline + IndexedDB (có `storage.persist()`) + Wake Lock + Responsive cho Điện thoại, Samsung Tab (16:10 / Multi-Window), iPad (4:3) + Chế độ Sáng/Tối.
  * Vẽ phác 1 nét tự nắn vuông (hỗ trợ W3C Pointer Events cho S-Pen & Apple Pencil, có Palm Rejection) + Dim 2 lớp + Nhãn A, B, C, D + Badge kiểm lỗi.
  * Bottom Sheet bàn phím số 1 tay (có `+`/`-`, gợi ý nhanh, Lock, Tổng đo thực tế).
* **Giai đoạn 2 — Hiện trạng chuyên sâu, Điện nước (MEP), Ma trận & Ảnh:**
  * Bổ sung `Cos`, `Dầm`, `Rèm`, `Chéo`, công tắc `Hiện trạng / Điện nước` và nhãn `C1/C2`.
  * Hoàn thiện Tab `② Ma trận` (hỗ trợ cả bàn phím rời) và Tab `③ Mặt đứng & Ảnh` (nén ảnh offline, vẽ mũi tên chú thích lên ảnh bằng bút/tay, ghi âm nhanh).
* **Giai đoạn 3 — Bộ Exporter (PDF, AutoCAD DXF, SketchUp `.rbz` & `.dae`):**
  * Hoàn thiện Tab `④ Xuất file`: PDF A4 vector, DXF chuẩn layer 1:1 mm, DAE 3D, và viết + đóng gói Plugin SketchUp `SiteSurveyImporter.rbz`.
  * Đóng gói/khôi phục `.survey.zip` + Web Share API (gửi thẳng Zalo).
* **Giai đoạn 4 — Kiểm thử thực địa (Acceptance Criteria):**
  * **Test Offline:** Bật chế độ máy bay trên Samsung Tab / Điện thoại / iPad, tạo phòng, chụp ảnh, xuất đủ PDF/DXF/JSON/DAE thành công 100%.
  * **Test độ chính xác `0 mm`:** Đo lại file `.dxf` trong AutoCAD và mô hình dựng từ `.rbz`/`.dae` trong SketchUp Pro 2023 phải khớp tuyệt đối kích thước từng milimét, không ngược mặt (reversed faces).
  * **Test Đa thiết bị & Bút:** Không bị bàn phím hệ điều hành che bản vẽ, không chạm nhầm lòng bàn tay khi dùng S-Pen / Apple Pencil, chạy mượt ở chế độ chia đôi màn hình (Multi-Window) trên Samsung Tab.