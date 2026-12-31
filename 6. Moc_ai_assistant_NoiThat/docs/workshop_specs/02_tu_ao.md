# Quy Cách Thi Công Tủ Áo & Phòng Ngủ (Tổng Hợp 14 File Phòng Ngủ & DC Thực Tế)

Nguồn phân tích tự động từ **14 file sản xuất & thư viện DC thực tế (~5.680 tấm 3D)**:
- 5 file phòng ngủ thực tế: `Pn aToan sx.skp` (1.372 tấm), `Pn master aToan.skp` (630 tấm), `SX PN master aNguyen.skp` (572 tấm), `sx T2 aTruong.skp` (908 tấm), `Pn con aNhat sx.skp` (311 tấm).
- 1 file tham chiếu cánh kính & LED: `Tang 4 aTruong.skp` (428 tấm).
- 8 file thư viện DC phòng ngủ mới: `DC_01_Tu_Ao_Canh_Mo.skp` (388 tấm), `DC_07_Tu_Ao_Canh_Ngan_Tab.skp` (413 tấm), `Tu TT.skp` (46 tấm), `Tu TT 2.skp` (97 tấm), `Tu TT 3.skp` (57 tấm), `05G - Bàn cong đa năng (Co Khung).skp` (298 tấm), `HH_DC_Giuong_Bay.skp` (36 tấm), `HH_DC_Giuong_Da_Nang.skp` (147 tấm).

---

## 1. Bảng thông số chuẩn đúc rút từ 6 file

| Hạng mục | Dải đo thực tế (6 file) | Chuẩn hệ thống MỘC v6 | Ghi chú kỹ thuật |
|---|---:|---:|---|
| Ván chính (MDF chống ẩm) | `17.0 mm` (6/6 file) | **`17.0 mm`** | `Mdf 217/402/611/205`, `230 PL AC` |
| Ván hậu | `8.0 mm` (5/5 PN) | **`8.0 mm`** | Soi rãnh **`ABF_Soi8.5`**, thụt `10 mm` |
| Sâu thùng tủ áo cánh mở | `570–590 mm` (mode **`570 mm`**) | **`570 mm`** (phủ bì **`600 mm`**) | Sâu lọt lòng `≥ 520 mm` cho móc áo |
| Sâu tủ áo cánh lùa | — | **`650 mm`** (khấu ray `85 mm`) | Đã tích hợp MỘC v6: ray nhôm trên/dưới + 2–3 cánh lồng so le (`0` va chạm AABB) |
| Cao khối dưới (`WARDROBE_LOWER`) | `2040–2225 mm` | **`2150–2220 mm`** (tự tính) | Không vượt khổ ván `2440 mm` |
| Cao khối trên (`WARDROBE_UPPER`) | `500–620 mm` | **`500 mm`** (tự co giãn theo trần) | `total_h - lower_z1 - top_filler` |
| Len chân & Phào trần | `60–80 mm` / `60 mm` (`sx T2 aTruong`: `60 mm`) | **`60 mm`** (len, tùy chọn `80 mm`) / **`60 mm`** (phào kín nắp) | Khớp `sx T2 aTruong`; tất cả khe cánh mặc định **`2.5 mm`**, khe móc tay **`26 mm`** |
| Rộng cánh mở gỗ (`17 mm`) | `445–480 mm` (mode `465–480 mm`) | **`450–480 mm`** (tối đa `550 mm`) | Cánh cao `> 2000 mm` bắt buộc nẹp chống cong |
| Rộng cánh kính | `395–445 mm` (max `560 mm`), khung `21 mm` + kính `5 mm` (`DC_01`/`DC_07`) | **`400–480 mm`** | Mặc định **khung nhôm mảnh `20–21 mm` (`4_Lic_Canh_Kinh` + hèm `ABF_Z6_HEM_KINH`) + kính `5 mm`** (`CANH_KINH`); tùy chọn **khung gỗ MDF giật `80 mm`** |
| Ngăn kéo âm (`3. ngan keo`) | Sâu hộp `400–420 mm`, cao thành `80–120 mm`, mặt `120–165 mm`, đáy `8 mm` | Sâu **`400 mm`**, mặt **`150–165 mm`**, khe móc **`25 mm`** | Dùng ray bi 3 tầng `400 mm` |
| Thanh đệm bản lề ngăn kéo âm | Hộp chữ L (`sx T2 aTruong`): nẹp mặt `70×17 mm` + vách phụ bắt ray kịch hậu + chặn `50 mm` | **Hộp chữ L `70 mm` + vách bắt ray + chặn `50 mm`**, mặt thụt `90 mm`, đợt trên thụt `80 mm` | Role `DRAWER_HINGE_SPACER` + `DRAWER_SUBSIDE`; khoang `≥ 800 mm` tự chia 2 cột; ngăn kéo ngoài không cần nẹp |
| Kệ bo cong đầu hồi (`TAM BO CONG` / `Tu TT 1–3`) | Sâu bằng tủ `600 mm`, rộng `250–357 mm` (`Tu TT 1–3` & 4/5 PN) | Rộng **`350 mm`** (`200–500 mm`), **`EXTRUDED_POLY` 24 đoạn cong**, `R = 120 mm` | Đủ 3 kiểu: `OPEN_CURVED` (4–6 đợt hở LED), `SOLID_FULL` (bo đặc nền→trần), `CUTOUT_MID` (hở giữa + đáy đặc cánh mở/3 ngăn kéo) |
| Bàn phấn / Bàn cong liền tủ (Đợt 2) | `05G Bàn cong`: `900×450×140 mm` khung xương; mặt cao `750 mm` | Cao **`750 mm`**, sâu **`450–500 mm`**, hộp mặt `140 mm` (2 ngăn kéo) | Gắn liền hồi phủ tủ áo / đầu giường (`DC_07`, `HH_DC_Giuong`) |
| Hệ LED (`ABF_LED7`) | Có ở **6/6 file** (>98% ngang âm đợt/nóc, 18×7 mm) | **`HORIZONTAL`** âm đáy đợt/nóc + tùy chọn **`VERTICAL`** dọc hồi kính | Rãnh cách mép trước `50 mm`; dây chờ Driver `12V` trên nóc tủ |

---

## 2. Quy tắc kết cấu xưởng bắt buộc (MỘC v6)

1. **Hồi phủ ngoài cùng nguyên tấm (`MDF_CANH`):**
   - Hai đầu hồi ngoài cùng kéo liền kịch từ sàn **`Z = 0` lên kịch trần**, sâu bằng mặt cánh (`carcass_d + door_gap + t = 600 mm` với cánh mở). Mép cánh/phào nóc ngoài cùng thu gọn lọt trong hồi phủ (`0` va chạm AABB).
2. **Vách ngăn chung & Tách khối vượt khổ ván `2440 mm`:**
   - Dùng **hồi đơn `17 mm`** làm vách ngăn chung trong cùng khối `≤ 2400 mm`.
   - Dải khoang dài **`> 2400 mm`** bắt buộc tách khối tại ranh giới vách đứng (thêm hồi kép `2 × 17 mm`).
3. **Khớp nối 2 khối trên – dưới (`WARDROBE_LOWER` ↔ `WARDROBE_UPPER`, chuẩn `sx T2 aTruong.skp`):**
   - Khối trên kịch trần **không có tấm đáy riêng** (đặt thẳng lên nóc khối dưới) + **đủ 3 thanh khớp nối**: thanh chặn khe đứng mặt trước `17 × 60 mm` (`JOINT_BLOCKER_60`) + thanh đỡ nằm ngang ngay sau `60 × 17 mm` (`JOINT_SUPPORT_60`) + thanh giằng sau `60 mm` (`WALL_CLEAT`).
   - Cánh khối trên dùng **`DOOR_BEVELED_45`** (`bevel_edge="BOTTOM"`), nâng đáy **`26 mm`** tạo khe móc tay rõ ràng; chế độ cánh trên `AUTO` mặc định dùng **1 cánh lật ngang (`UP`)** khi cao `≤ 650 mm` & rộng `≤ 1050 mm`, ngược lại chia cánh mở dọc thẳng mạch (tùy chọn `AUTO / FLIP_UP / HINGED`).
   - Phào trần **`60 mm`** đặt phẳng `0.00 mm` với mặt cánh tủ (`y = carcass_d + door_gap`) và đóng kín nắp trên (`TOP_FILLER_CAP`).
4. **Ngăn kéo âm trong khoang cánh mở/kính (chuẩn hộp chữ L `sx T2 aTruong.skp`):**
   - Bắt buộc sinh **cụm hộp chữ L 2 bên**: mặt nẹp đứng che bản lề **`70 × 17 mm`** (`DRAWER_HINGE_SPACER`) + **vách hồi phụ bắt ray bi chạy kịch hậu** (`DRAWER_SUBSIDE`) + **thanh chặn khe móc trên `50 mm`** (`DRAWER_FACE_STOP`), mặt ngăn kéo thụt sau cánh **`90 mm`** (khe móc `26 mm`), đợt trên thụt **`80 mm`** tránh cấn bản lề.
   - Khoang rộng **`≥ 800 mm`** tự chia đôi **2 cột × N tầng** (VD 2×2 = 4 hộc) với vách đứng chia giữa `17 mm`. Riêng **ngăn kéo ngoài** (`drawer_count > 0`) không cần thanh đệm bản lề.
5. **Chống cong cánh cao (`> 2000 mm`):**
   - Mọi cánh mở gỗ có chiều cao **`> 2000 mm`** bắt buộc phát cảnh báo `WARN` (`ANTI_WARP_REQUIRED`) và tự động cộng mã phụ kiện **nẹp nhôm chống cong cánh** vào BOM (2 thanh/cánh cao `> 2000 mm`).
6. **Hệ Cánh Kính & LED `ABF_LED7`:**
   - **Mặc định — Khung nhôm mảnh (`ALUMINUM_SLIM_20`):** 4 thanh khung nhôm mảnh **`20 × 20 mm`** (`NHOM_KHUNG`, tay nắm liền khung) + tấm kính cường lực **`5 mm`** (`CANH_KINH`).
   - **Tùy chọn — Khung gỗ MDF giật `80 mm` (`GLASS_FRAME_80`):** 4 thanh khung gỗ `80 mm` (`MDF_CANH`) + tấm kính **`5 mm`** (`CANH_KINH`), tương thích CNC khoét ô kính.
   - **LED `ABF_LED7`:** mặc định gắn thanh LED ngang âm đáy nóc/đợt (khoang treo & khoang cánh kính/kệ hở), tùy chọn LED dọc hồi; phát điểm chờ nguồn điện **`NGUON_LED_TU_AO_12V`** trên nóc tủ (tích hợp trực tiếp vào ô 4 Mặt bằng của Tờ chốt 2D A3 Tủ Áo).
7. **Công thái học chia khoang nội thất Tủ Áo:**
   - **`LONG_HANG` (Treo áo dài / váy):** thông thủy tối thiểu `≥ 1350–1500 mm` + 1 suốt treo trên + 1 đợt chia khoang trên/dưới.
   - **`DOUBLE_HANG` (Treo 2 tầng áo sơ mi/quần):** chia 2 tầng suốt treo (`~950–1050 mm`/tầng) + đợt ngăn giữa.
   - **`FOLDING` / `SHELVES` (Đợt gấp đồ + Ngăn kéo âm):** 2–3 ngăn kéo âm phía dưới (kèm cặp thanh đệm `60 mm`) + 3–4 đợt gấp đồ phía trên cách đều `320–380 mm`.
   - **`TROUSER_RACK` (Giá treo quần âu):** tích hợp mã phụ kiện từ `config/catalogs/wardrobe_hardware.json` + đợt ngăn trên + khoang treo áo ngắn phía trên.
   - **`END_CURVED_SHELF` (Kệ bo cong đầu hồi):** đặt ở đầu trái/phải/cả 2 đầu, dựng bằng `EXTRUDED_POLY` cung tròn 24 đoạn thật (làm mịn cạnh cong trên SketchUp), hỗ trợ 3 kiểu (`OPEN_CURVED`, `SOLID_FULL`, `CUTOUT_MID`), tùy chỉnh bán kính `R` (`120 mm`), chiều cao đáy đặc (`850 mm`), kiểu đáy (`HINGED_BEVELED` / `DRAWERS_3`), kèm LED `ABF_LED7` & hậu `8 mm`.
   - **Tùy biến theo hiện trạng & 3ds Max-grade UX:** hỗ trợ **Nẹp tường trái/phải (`mm`)**, **Bật/tắt Tủ kịch trần**, **Ngăn kéo ngoài (`drawer_count`)** (cánh mở/kính tự rút gọn lên trên cụm ngăn kéo ngoài), **trộn cánh gỗ / cánh kính riêng từng khoang**, **6 Preset mẫu nhanh**, **Tạo tổ hợp 1 dòng**, **Đảo vế Trái ↔ Phải**, và **2D Preview chiếu trực tiếp từ `parts` 3D thật** (Mặt đứng cánh / Mặt cắt X-Ray / Mặt bằng bo cong).
8. **Dải vật liệu cạnh ABF:** `Nẹp đơn` (`1 mm`), `Nẹp Đôi 1mm`, `KHẤU 0.3`, `KHẤU 0.5`, `VÁT CẠNH`.
