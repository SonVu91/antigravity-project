# TÀI LIỆU KỸ THUẬT THAM SỐ HÓA ĐỒ NỘI THẤT (VU SON STANDARD v1.0)
**Mục đích:** Quy chuẩn kích thước, biến số thay đổi (Parametric Variables), tập giá trị cho phép (Enum) và ràng buộc không gian (Spatial Constraints) dùng làm đầu vào cho hệ thống AI tự động dựng hình 3D (SketchUp Ruby API / 3ds Max MaxScript / Python Generator).
**Đơn vị tính:** Milimét (`mm`).

---

## 0. QUY TẮC CHUNG & VẬT LIỆU CƠ BẢN (GLOBAL RULES)
- **Độ dày ván tiêu chuẩn (`board_thickness`):** `17` hoặc `18` (Mặc định: `18` cho ván An Cường / Thái Lan E1; hậu tủ dùng ván `6` hoặc `9`).
- **Khe hở cánh tủ (`door_gap`):** `2` – `3` mỗi khe; khe hở hồi tủ sát tường (`scribe_strip` / nẹp bù): `15` – `30` để xử lý tường không phẳng.
- **Vật liệu chống ẩm bắt buộc:** Khoang chậu rửa và khu vực tiếp xúc nước dùng nhựa đặc chống nước **WPB (Water Proof Board)**; các khoang khô dùng **MDF lõi xanh chống ẩm** phủ Melamine / Laminate / Acrylic No-line.
- **Nguyên tắc xử lý kích thước lẻ:** Các khoang lắp phụ kiện kim khí (giá bát, xoong nồi, ray âm, giá dao thớt, giá treo quần áo thông minh) **bắt buộc** chọn chiều rộng từ danh sách giá trị chuẩn (`Enum`). Phần kích thước lẻ còn dư của tường dồn vào khoang bù (`filler_module`), khoang đợt trang trí, hoặc ngăn kéo tùy biến.

---

## 1. HỆ TỦ BẾP (KITCHEN CABINETS)

### 1.1. Kích thước tổng thể chuẩn
- **Tủ dưới (`base_cabinet`):**
  - Chiều cao tổng (`H`): `810` – `860` (Mặc định: `820`, bao gồm chân tăng chỉnh/bệ bê tông `100` và mặt đá `18`–`20`).
  - Chiều sâu thùng (`D`): `580` – `600` (Mặc định: `580`, mặt đá phủ bì `600`–`620`).
- **Tủ trên (`wall_cabinet`):**
  - Chiều cao (`H`): `700` – `800` (Tủ tiêu chuẩn); `350` – `500` (Tầng kịch trần phía trên nếu làm 2 tầng).
  - Chiều sâu (`D`): `350` (Phủ bì cánh).
  - Khoảng cách mặt đá đến đáy tủ trên (`backsplash_gap`): `600` – `650`.

### 1.2. Bảng tham số từng khoang tủ bếp
| Mã Khoang (`module_id`) | Vị trí | Chiều rộng chuẩn cho phép (`width_enum`) | Ràng buộc kỹ thuật & Phụ kiện |
| :--- | :--- | :--- | :--- |
| `KITCHEN_SINK` (Chậu rửa) | Tủ dưới | `[700, 800, 900, 1000]` *(Mặc định: `800`)* | Vật liệu thùng 100% nhựa WPB. Không chia đợt ngang bên trong để đặt máy lọc nước/xi-phông. |
| `KITCHEN_STOVE` (Bếp từ) | Tủ dưới | `[700, 800, 900]` *(Mặc định: `800`)* | Phải chừa khoảng thoáng đáy bếp tối thiểu `50`–`80` để tản nhiệt. Bên dưới thường ghép liền khối ngăn kéo xoong nồi. |
| `KITCHEN_POT_DRAWER` (Xoong nồi) | Tủ dưới | `[600, 700, 800, 900]` *(Mặc định: `800`)* | Chia 2 tầng ngăn kéo ray âm/ray hộp chịu tải `35`–`45 kg`. Chiều cao mặt ngăn kéo mỗi tầng `300`–`350`. |
| `KITCHEN_SPICE_RACK` (Gia vị / Dao thớt) | Tủ dưới | `[200, 250, 300, 350, 400]` *(Mặc định: `300`)* | Đặt cạnh khoang bếp từ. Có thể dùng để bù trừ phần lẻ chiều dài tổng dãy tủ dưới. |
| `KITCHEN_DRY_TALL` (Tủ đồ khô / Lò nướng) | Tủ kịch trần | `[450, 600]` *(Mặc định: `600`)* | Chiều sâu `580`–`600`. Khoang lò vi sóng/lò nướng đặt ở cao độ `850`–`1200` tính từ sàn. |
| `KITCHEN_FRIDGE` (Khoang tủ lạnh) | Tủ kịch trần | `[700, 750, 800, 900, 950, 1000]` | Cao lọt lòng máy: `1750`–`1850`. Bắt buộc chừa khe thoát nhiệt hai bên `20`–`30` và đỉnh máy `30`–`50`. |
| `KITCHEN_HOOD` (Hút mùi) | Tủ trên | `[700, 800, 900]` *(Khớp theo bếp)* | Đáy khoang hút mùi cao hơn đáy tủ trên tiêu chuẩn `100`–`150` để đảm bảo khoảng cách hút `650`–`750` tính từ mặt bếp. |
| `KITCHEN_DISH_RACK` (Giá bát cố định/nâng hạ) | Tủ trên | `[700, 800, 900]` *(Mặc định: `800`)* | Nên dùng đáy inox thoát nước hoặc khoét lỗ thông thoáng. |

### 1.3. Ràng buộc đồng trục tủ bếp (Alignment Constraints)
1. `CENTER_X(KITCHEN_HOOD) == CENTER_X(KITCHEN_STOVE)` (Tâm hút mùi bắt buộc thẳng trục đứng với tâm bếp từ).
2. `CENTER_X(KITCHEN_DISH_RACK) ≈ CENTER_X(KITCHEN_SINK)` (Ưu tiên thẳng trục đứng giữa giá bát tủ trên và chậu rửa tủ dưới).
3. Tam giác công năng (Kho lạnh -> Chậu rửa -> Bếp nấu): Khoảng cách thao tác giữa 2 điểm tối thiểu `400`–`600` (bàn soạn).

---

## 2. HỆ TỦ QUẦN ÁO (WARDROBE)

### 2.1. Kích thước tổng thể chuẩn
- **Chiều sâu (`D`):**
  - Tủ cánh mở: `550` – `600` (Mặc định: `580`–`600` để treo móc áo không bị cấn cánh).
  - Tủ cánh lùa (trượt): `620` – `650` (Trừ `70`–`80` cho hệ ray trượt).
- **Chiều cao (`H`):** `2200` – `2400` (Tủ tiêu chuẩn) hoặc kịch trần `2600` – `3000` (chia tầng trên `450`–`650` để chăn màn).
- **Chiều rộng 1 cánh mở (`single_door_width`):** `400` – `500` (Mặc định: `450`, tối đa `550` để tránh xệ bản lề).

### 2.2. Bảng tham số từng khoang tủ áo
| Mã Khoang (`module_id`) | Chiều rộng chuẩn (`width_enum`) | Phân chia chiều cao nội thất bên trong | Quy tắc kỹ thuật |
| :--- | :--- | :--- | :--- |
| `WARDROBE_LONG_HANG` (Treo đồ dài/Váy) | `[450, 500, 800, 900, 1000]` | Cao khoang treo: `1300` – `1500`. Phía dưới/trên làm đợt cố định. | Thanh suốt treo cách đỉnh khoang `40`–`60`. |
| `WARDROBE_SHORT_HANG` (Treo áo sơ mi/Vest) | `[800, 900, 1000]` | Chia 2 tầng treo chồng nhau, mỗi tầng cao `900` – `1000`. | Khoảng cách từ thanh suốt đến mặt đợt dưới tối thiểu `850`. |
| `WARDROBE_DRAWERS` (Ngăn kéo & Đồ gấp) | `[450, 500, 800, 900]` | 2–4 ngăn kéo cao `150`–`220`/ngăn ở vùng cao độ `200`–`900`; phía trên chia đợt gấp cao `300`–`350`/ô. | Ngăn kéo âm bên trong cánh tủ phải thụt lùi mặt trước `25`–`30` để không cấn bản lề bật. |
| `WARDROBE_CORNER_SHELF` (Kệ trang trí bo góc/vát) | `[250, 300, 350, 400]` | Chia 4–5 đợt hở cao `320`–`380`/ô. | Đặt ở đầu hồi gần cửa ra vào; hỗ trợ bo góc `R50`–`R100` hoặc vuông cạnh khớp trần. |

### 2.3. Ràng buộc không gian tủ áo
- Khoảng mở phía trước tủ cánh mở tối thiểu: `600` – `800`.
- Nếu khoảng trống lối đi giữa giường và tủ `< 600`: Bắt buộc chuyển thuộc tính tủ sang `door_type = "SLIDING"` (cánh lùa).

---

## 3. GIƯỜNG NGỦ & TAB ĐẦU GIƯỜNG (BED & NIGHTSTAND)

### 3.1. Kích thước chuẩn theo đệm (Mattress Size)
| Mã Kích Thước (`size_code`) | Kích thước đệm chuẩn (`W x L`) | Kích thước phủ bì giường (`W_total x L_total`) | Ghi chú kỹ thuật |
| :--- | :--- | :--- | :--- |
| `BED_SINGLE_1200` | `1200 x 2000` | `(1260–1300) x (2080–2150)` | Giường đơn / phòng trẻ em. |
| `BED_QUEEN_1600` | `1600 x 2000` | `(1660–1720) x (2080–2160)` | Giường đôi tiêu chuẩn. |
| `BED_KING_1800` | `1800 x 2000` | `(1860–1940) x (2080–2180)` | Giường phòng ngủ master phổ biến. |
| `BED_SUPER_KING_2000` | `2000 x 2200` | `(2060–2160) x (2280–2380)` | Giường master lớn (cần diện tích phòng `>= 16m²`). |

### 3.2. Tham số chi tiết giường & tab
- **Chiều cao vai giường (`frame_height`):** `300` – `350` (Khi đặt đệm dày `200`–`250`, mặt đệm đạt cao độ chuẩn `450`–`550`).
- **Chiều cao đầu giường (`headboard_height`):** `950` – `1200` (Hoặc kịch trần nếu gắn liền vách ốp đầu giường).
- **Tab đầu giường (`NIGHTSTAND`):**
  - Chiều rộng (`width_enum`): `[400, 450, 500, 550, 600]`.
  - Chiều sâu (`D`): `380` – `450`.
  - Chiều cao (`H`): `450` – `550` (Bằng hoặc thấp hơn mặt đệm `0`–`50`).

---

## 4. BÀN LÀM VIỆC & BÀN PHẤN (DESK & VANITY TABLE)

| Hạng mục (`module_id`) | Chiều rộng chuẩn (`width_enum`) | Chiều sâu (`D`) | Chiều cao (`H`) | Ràng buộc & Chi tiết kỹ thuật |
| :--- | :--- | :--- | :--- | :--- |
| `STUDY_DESK` (Bàn làm việc đơn) | `[1000, 1200, 1400, 1600]` | `550` – `650` *(Mặc định: `600`)* | `730` – `750` *(Chuẩn: `750`)* | Khoang để chân rộng tối thiểu `650`, cao lọt lòng dưới yếm/ngăn kéo tối thiểu `620`. Hộc tủ tài liệu rộng `400`–`450`. |
| `DOUBLE_DESK` (Bàn làm việc đôi) | `[1800, 2000, 2200, 2400]` | `600` – `700` | `750` | Bố trí hộc ngăn kéo ở giữa (`400`–`500`) để chia 2 khoang ngồi đối xứng. |
| `VANITY_TABLE` (Bàn phấn/trang điểm) | `[800, 900, 1000, 1100, 1200]` | `400` – `450` | `730` – `750` | Hộc ngăn kéo mỹ phẩm mỏng cao `120`–`150` để không cấn đùi. Gương tròn/vuông đường kính/rộng `500`–`700`, tâm gương ở cao độ `1250`–`1350`. |
| `BOOKSHELF_OVER` (Giá sách treo trên bàn) | Khớp theo `width` của bàn | `250` – `300` | `700` – `1000` | Đáy giá sách cách mặt bàn `450`–`550` (tránh cụng đầu khi đứng lên). |

---

## 5. VÁCH ỐP TƯỜNG, KỆ TIVI & VÁCH NGĂN (WALL PANELS & TV CONSOLE)

### 5.1. Kệ Tivi (`TV_CONSOLE`)
- **Chiều rộng (`width_enum`):** `[1600, 1800, 2000, 2200, 2400, 2600, 2800]`.
- **Chiều sâu (`D`):** `350` – `450` *(Mặc định: `400`)*.
- **Chiều cao (`H`):**
  - Kệ đặt sàn (chân thấp/chân sắt): `400` – `500`.
  - Kệ treo tường: Cao độ mặt kệ `450` – `550` từ sàn, thân kệ cao `250` – `350`.
- **Ràng buộc:** Chiều rộng kệ tivi phải lớn hơn chiều rộng màn hình Tivi tối thiểu `150`–`200` mỗi bên.

### 5.2. Vách ốp trang trí & Lam sóng (`WALL_PANEL` / `FLUTED_PANEL`)
- **Độ dày cốt vách (`thickness`):**
  - Vách phẳng ốp trực tiếp: `17` – `18` (Hoặc `25`–`35` nếu có xương hậu đi dây điện/đèn LED).
  - Vách lam sóng (than tre / nhựa / gỗ): `15` – `25` (Bước sóng phổ biến: `150`–`200`/tấm).
- **Khe hắt LED âm vách:** Chừa rãnh rộng `15`–`20`, sâu `12`–`15`, lùi vào mép vách `30`–`50`.
- **Vách CNC / Lam gỗ ngăn phòng (`PARTITION_SLAT`):**
  - Tiết diện thanh đứng: `40x80`, `40x100`, hoặc `50x100`.
  - Khoảng cách khe hở giữa các thanh (`slat_gap`): `40` – `60`.

---

## 6. CẤU TRÚC DỮ LIỆU JSON ĐẦU RA MẪU CHO AI GENERATOR
Khi người dùng nhập yêu cầu thiết kế phòng (kèm kích thước mặt bằng), AI Maker phải phân tích và xuất ra cấu trúc JSON chuẩn theo định dạng dưới đây trước khi gọi script dựng hình 3D:

```json
{
  "room_type": "BEDROOM_MASTER",
  "room_dimensions_mm": { "width": 3800, "length": 4500, "ceiling_height": 2850 },
  "items": [
    {
      "module_id": "BED_SUPER_KING_2000",
      "parametric_width": 2120,
      "parametric_length": 2320,
      "parametric_height": 1100,
      "material": "MDF_E1_MELAMINE_WALNUT",
      "position_xyz": [900, 0, 0],
      "constraints_checked": ["WALKWAY_CLEARANCE_OK", "MATTRESS_2000x2200"]
    },
    {
      "module_id": "WARDROBE_SHORT_HANG",
      "parametric_width": 900,
      "parametric_depth": 600,
      "parametric_height": 2850,
      "door_type": "HINGED_NO_HANDLE",
      "material": "MDF_E1_ACRYLIC_WHITE",
      "position_xyz": [3200, 1200, 0]
    }
  ]
}