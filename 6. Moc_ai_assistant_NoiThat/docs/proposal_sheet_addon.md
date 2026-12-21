# PHỤ LỤC KỸ THUẬT: TỜ BẢN VẼ CHỐT PHƯƠNG ÁN 2D 4-TRONG-1 (`v5.5.1-Addon`)

> **PHẠM VI TRIỂN KHAI (SCOPE LOCK):** Chỉ triển khai ở **GĐ 2–3** (không code trong GĐ 0–1). Ở GĐ 0–1 chỉ giữ sẵn 3 trường tùy chọn trong `schemas.py`: `hardware_code`, `pending_confirmations[]`, và `drawing_status`.
>
> **Mục tiêu:** Xuất trực tiếp từ `PartList IR` (**0-Token AI**, dùng `Pillow` — cấm `cairosvg`) ra 1 trang ảnh `.png` / `.pdf` chuẩn A3 gửi Zalo để khách duyệt công năng trước khi dựng 3D & Render Corona 9.

---

## 1. Bố cục 1 trang A3 (4-trong-1) cho Hệ Tủ Bếp (`agents/sheet_exporter.py`)

### 1.1. Thanh Tiêu Đề (Header Bar)
* **Tiêu đề chính:** `BẢN VẼ BỔ KỸ THUẬT TỦ BẾP DÀI <TỔNG_MM> × CAO <CAO_MM>` (tự tách theo cạnh nếu là bếp chữ L/U).
* **Dòng thông số tóm tắt:** `Mặt đá <counter_height> · khoảng giữa <backsplash_h> · tủ trên <upper_h> · chân <plinth_h>`.
* **Nhãn trạng thái bắt buộc:**
  * Mặc định: **`CHƯA KHÓA CẮT`** (`drawing_status = "UNCONFIRMED_NO_CUT"`) — tránh thợ mộc lấy kích thước đi cắt ván trước khi đo khảo sát.
  * Sau khi chốt hiện trạng: **`ĐÃ KHÓA CẮT`** (`drawing_status = "LOCKED_FOR_CUT"`).
* **Góc phải:** Ngày xuất + Đơn vị `mm`.

### 1.2. Bốn Khối Hình Học Chính (Tỷ lệ thống nhất)
1. **Khối 1 — `1 · MẶT ĐỨNG` (Trên - Trái):**
   * Vẽ từng khoang theo `PartList IR`, ghi số thứ tự khoang, tên công năng, kích thước từng khoang và tổng chiều dài bên dưới.
   * Với bếp chữ L/U: tự động xếp nối tiếp hoặc tách từng cạnh `SEG_A`, `SEG_B` rõ ràng.
2. **Khối 4 — `4 · MẶT BẰNG` (Dưới - Trái, chiếu thẳng hàng 1:1 với Mặt Đứng):**
   * Căn thẳng trục `X` với Mặt Đứng phía trên.
   * Vẽ tường áp lưng, lỗ khoét chậu/bếp, vùng mở cánh và dùng **nét đứt (`DASHED`)** thể hiện hình chiếu tủ trên (`upper_depth = 350mm`).
3. **Khối 2 — `2 · MẶT CẮT A-A QUA CHẬU` (Trên - Giữa/Phải):**
   * Tự động sinh theo thông số mặt cắt khoang `SINK`: mặt đá `stone_thickness`, chậu rửa, vùng xi-phông, không gian dự kiến cho **máy lọc nước + thùng rác**, chân thụt `50–60mm`, tủ trên (`DISH_RACK`) và cao độ đáy tủ trên.
4. **Khối 3 — `3 · MẶT CẮT B-B QUA BẾP` (Trên - Phải):**
   * Tự động sinh theo thông số khoang `COOKTOP` & `HOOD`: mặt đá, vùng bếp từ, **ngăn nông hở gió $\ge 50\text{mm}$**, khoang trống chờ điện phía sau cánh, cao độ đáy máy hút mùi và đường ống hút lên trần.

### 1.3. Khối Chú Thích & Chờ Chốt (Dưới - Phải)
* **`CHÚ THÍCH PHỤ KIỆN`:** Tự động tra `module.hardware_code` trong `config/hardware_catalog.json` để in mã phụ kiện, kích thước phủ bì/lọt lòng thực tế (`W_inner`).
* **`ĐIỆN / NƯỚC`:** Tóm tắt nhanh cao độ ổ cắm mặt đá (vd: `~1.100mm`), điểm chờ máy rửa bát (đẩy sang khoang chậu).
* **`CHỜ CHỐT` (`pending_confirmations[]`):** Liệt kê các đầu mục khách chưa gửi thông số (vd: *mã tủ lạnh / hướng mở cánh, cao độ dầm trần, mã máy rửa bát / lò nướng*) để gửi Zalo hỏi chốt 1 lần.
* **Dòng kiểm chứng tổng & Khoảng sơ chế:** Tự cộng kích thước các khoang (vd: `850+300+800+350+700+700+300 = 4.000`) + tự tính **khoảng sơ chế** (tổng chiều rộng các khoang nằm giữa `SINK` và `COOKTOP`).

---

## 2. Luật Kiểm Toán Phụ Kiện Bổ Sung (`design_auditor.py` — GĐ 2–3)

Khi một khoang có gán `hardware_code` (khác `null`):
1. **Đỏ (`BLOCK`):** `W_inner < hardware.min_inner_w` hoặc `D_inner < hardware.min_inner_d` (không lắp lọt phụ kiện).
2. **Vàng (`WARN`):** `0 <= (W_inner - hardware.min_inner_w) < 2.0mm` (lọt lòng quá sát khi dùng ván `18mm`, cảnh báo nguy cơ kích phụ kiện do dung sai ván thực tế `18.2–18.5mm`).
3. **Vàng (`WARN`):** Khoảng sơ chế giữa `SINK` và `COOKTOP` nhỏ hơn `600mm` (nhắc thao tác bếp hơi chật).