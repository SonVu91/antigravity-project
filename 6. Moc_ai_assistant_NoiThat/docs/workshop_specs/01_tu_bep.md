# Quy Cách Thi Công Tủ Bếp (Chuẩn `Bep aNhat sx` + Đối Chiếu 3 File)

Nguồn: `Bep aNhat sx.skp` (348 tấm — **mặc định kết cấu**), `Khach bep aTruong sx.skp` (734 tấm), `SX Bep aNguyen.skp` (345 tấm).

## 1. Bảng đối chiếu thông số 3 file thực tế

| Hạng mục | `Bep aNhat sx` (chuẩn kết cấu) | `Khach bep aTruong` | `SX Bep aNguyen` | Giá trị chuẩn hệ thống |
|---|---:|---:|---:|---:|
| Ván chính (mm) | `17.5` (Plywood) / `17.0` (Nhựa) | `17.5` (Plywood) | `17.0` (MDF/Nhựa) | `17.0` (preset xưởng chọn `17.5`) |
| Ván hậu (mm) | `8.0` (`ABF_Soi8.5`) | `8.0` (`ABF_Soi8.5`) | `8.0` (`ABF_Soi8.5`) | `8.0` |
| Len chân (mm) | `80.0` (ghép đôi `34.5`) | `90.0` | `60.0` | `60.0` (hoặc `80.0` theo preset) |
| Đỉnh thùng dưới (mm) | `840.0` | `855.0` | `870.0` | `840.0` / `870.0` |
| Mặt đá hoàn thiện (mm) | `860.0` | `875.0` | `890.0` | `860.0` (`890.0` khi có MRB) |
| Lợi đá / hạ cánh (mm) | Đá `20`, lợi `40`, hạ `50` | Đá `20`, lợi `40`, hạ `56` | Đá `20`, lợi `40`, hạ `55` | Đá `20`, lợi `40`, hạ `50` |
| Sâu thùng dưới (mm) | `605.0` | `680.0` | `560.0` | `560.0` (phủ bì `580–600`) |
| Kính ốp bếp (mm) | `600.0` | `600.0` | `600.0` | `600.0` |
| Tủ trên T1 cao × sâu (mm) | `780 × 350` | `800 × 350` | `800 × 350` | `800 × 350` |
| Tủ trên T2 cao × sâu (mm) | `390 × 650` | `695 × 570` | `455 × 570` | `auto × 570` (hoặc `600` phẳng tủ lạnh) |
| Phào nóc trần (mm) | `60.0` (3 thanh `≤ 2400`) | `70.0` | `110.0` | `60.0` |
| Khe dọc giữa ngăn kéo (mm) | `27.0` | `27.0` | — | `27.0` |

## 2. Kết cấu bắt buộc (theo chốt `/grill-me`)

1. **Hồi phủ ngoài cùng nguyên tấm:** `KITCHEN_BASE` cắm thẳng xuống sàn **`Z = 0 → 840 mm`** (sát mặt đá), kính hở bên hông; `KITCHEN_UPPER` (T1) và `KITCHEN_CEILING` (T2) khi cùng sâu `350 mm` dùng **hồi phủ nguyên tấm liền từ đáy T1 lên kịch trần**; chỉ tách hồi khi T2 nhô sâu hơn T1 (`570–600 mm`).
2. **Len chân trước ghép đôi (`2 × t`):** đặt **bằng mặt trước thùng tủ** (`Y = carcass_d`), lọt giữa 2 tấm hồi (`[x0 + t, x1 - t]`). Xương chân lùi lại chạm mặt sau lớp lót len chân (`Y = t .. carcass_d - 2t`).
3. **Tấm chặn khe cánh:**
   - **Đỉnh tủ bếp dưới (chuẩn `SX Bep aNguyen`):** bỏ hoàn toàn 2 thanh đỡ mặt nằm ngang (`TOP_RAIL_FRONT` & `TOP_RAIL_BACK` nằm phẳng); mặt trước dùng **thanh chặn khe trên đứng ghép đôi `2 × 17 mm` cao `80 mm`** lọt từng khoang (`Y = carcass_d`), mặt sau dùng **1 thanh giằng đứng `17 mm` cao `80 mm`** sát sau ván hậu (`Y = back_recess + back_t`).
   - **Chặn khe giữa 2 ngăn kéo bếp**: cao **`60 mm`**, dày `t`, mặt trước bằng mặt thùng, tự giới hạn giữa 2 hộp ngăn kéo (`0` giao cắt).
4. **Tách khối khi vượt khổ ván `2440 mm`:** dải khoang liên tục dài **`> 2400 mm`** tự động tách tại ranh giới vách đứng (thêm hồi kép `2 × t`). Áp dụng cho cả `BASE`, `UPPER`, `CEILING` và phào nóc.
5. **Tủ bếp trên T1 & T2 & Khớp nối `60 mm` (theo chốt `/grill-me`):**
   - Soi rãnh hậu `ABF_Soi8.5` (ván `8 mm`); 2 thanh giằng treo tường sau (`WALL_CLEAT`) cao `60 mm` tại đáy & nóc mỗi khoang (trừ khoang hút mùi).
   - **Khớp nối 2 khối trên – dưới (T1 ↔ T2):** khi cùng sâu `350 mm`, khối trên **không có tấm đáy riêng** (đặt thẳng lên nóc khối dưới) + **thanh chặn khe trước `60 mm` (`MDF_THUNG`)** + **thanh giằng sau `60 mm`**, cánh vát `45°` cạnh dưới nâng khe móc `25–27 mm`. Khi T2 nhô sâu hơn T1 (`570–600 mm`), T2 giữ đáy kín che gầm nhô, **cánh T2 phủ hết xuống bằng đúng đáy thùng (`bottom_raise = 0`, vát `45°` cạnh dưới móc từ gầm nhô) và bỏ thanh chặn khe `60 mm` mặt trước** (chuẩn `SX Bep aNguyen`).
   - **Cánh & Hồi tủ bếp trên T1 & Đèn LED gầm (theo chốt `/grill-me`):** Cánh tủ bếp trên không tay nắm (`DOOR_BEVELED_45`, `bevel_edge="BOTTOM"`, vát 45° cạnh dưới) và hồi phủ ngoài cùng dừng **đúng bằng đáy thùng tủ `upper_z0` (= đỉnh kính ốp bếp, `door_overhang = 0`)**; đèn LED gầm (`ABF_LED7`) đặt **âm vào tấm đáy thùng** (`z = upper_z0 .. upper_z0 + 7 mm`), phẳng sạch dưới đáy.
   - **Tách khối khoang hút mùi (`HOOD` — chốt `/grill-me`):** tách T1 thành 2 khối trái/phải có hồi riêng, cắt dừng thanh LED gầm hai bên; ở giữa **bỏ hoàn toàn tấm đợt/đáy ngang**, thay bằng **2 thanh nẹp chặn đứng trước & sau cao `80 mm` dày `17 mm` (`MDF_THUNG`) đặt cách đáy tủ `150 mm`** (`z0 + 150 .. z0 + 230 mm`, thanh trước bằng mặt thùng, thanh sau sát mặt trước hậu) + nóc + **hậu `8 mm` chạy từ đáy thanh nẹp sau (`z0 + 150 mm`) lên sát nóc** (phía dưới `150 mm` trống hoàn toàn để bắt thân máy & ổ cắm) + **2 cánh gỗ phẳng nâng đáy `+70 mm`** (`upper_z0 + 70 mm`) bắt bản lề trực tiếp vào hồi 2 khối kế bên.
   - **Khối tủ kho trên cùng (T2) — Cánh Lật vs Cánh Mở (chốt `/grill-me`):** khi chiều cao T2 **`≤ 480 mm`**, tự động ưu tiên **gộp cặp khoang nhỏ liền kề (`≤ 1000 mm`) thành 1 cánh lật ngang (`FLIP_UP`)** đồng bộ cả 3D & 2D; khi chiều cao T2 **`> 480 mm`**, giữ **cánh mở dọc** thẳng mạch tủ trên T1.
6. **Góc chữ L & Hướng tọa độ 3D (`BASE`, `T1`, `T2` — chốt `/grill-me`):**
   - **Tủ bếp dưới (`BASE`):** nhánh 1 chạy sâu kịch góc tường (`0 → depth`), nhánh 2 bắt đầu sau `depth + nẹp góc dưới 25 mm` (tùy chọn `20–30 mm`, đặt thụt âm bằng mặt thùng) + **nẹp giả cánh nhỏ (`CORNER_FILLER_BASE_FACE`, `MDF_CANH`)** đặt bằng mặt cánh (khe `2 mm` hai bên) để xử lý khe góc; tại ranh giới góc đặt **thanh hông giả đứng `100 mm`** (`_CORNER_HINGE_STILE_100`) để bắt bản lề cánh mở tủ góc thuận tiện.
   - **Tủ bếp trên (`T1`) & Tầng kịch trần (`T2`):** **bỏ nẹp góc (`cf_upper = 0`), bỏ `CORNER_SEAL` và bỏ hoàn toàn thanh nẹp 8cm (`_CORNER_GAP_FILLER_80`)** — kéo thùng `SEG_2` áp sát **`0.00 mm`** vào mặt trước thùng `SEG_1` (nhìn từ dưới lên kín khít 100% như `SX Bep aNguyen`), cánh nhánh 1 sát cách mặt cánh nhánh 2 `2.0 mm` và cánh đầu nhánh 2 dừng cách mặt cánh nhánh 1 `2.0 mm`; giữ **thanh hông giả đứng `100 mm`** (`_CORNER_HINGE_STILE_100`, đồng màu cánh `MDF_CANH`) bên `SEG_1` kéo kịch xuống tấm nóc T1 / đáy khoang + **tấm bịt kín mặt trước góc khuất** (`_CORNER_BLIND_FACE`); phào trần trước chạm khít vuông 90°, phào sau kín tường; rãnh LED gầm T1 tự dừng gọn trước góc giao.
   - **Tự gộp khoang góc chữ L (`BASE`):** nếu cạnh khoang góc có khoang nhỏ `< 450 mm` (tổng `<= 1350 mm`) sẽ tự động gộp thành 1 khoang góc lớn; số cánh khoang góc tính theo mặt thoáng mở (`>= 550 mm` chia 2 cánh, `< 550 mm` giữ 1 cánh).
   - **Tấm hồi đỡ đá cạnh Máy rửa bát (MRB):** khi MRB nằm sát khối Tủ lạnh (hoặc biên ngoài cùng), đặt tấm hồi phủ đỡ đá `17 mm` (`MDF_CANH`, sâu bằng mặt cánh `600 mm`, cao từ sàn `Z = 0` lên sát mặt đá) **sát mép hồi tủ lạnh** (lọt lòng MRB còn `~603 mm`); hồi giữa Chậu rửa và MRB giữ là hồi thùng bình thường.
   - **Hệ tọa độ xuất SketchUp:** chuẩn hóa sang **SketchUp Front View** (lưng tường phía sau `+Y`, mặt cánh quay về `-Y`, trục `+X` từ trái sang phải) để bản dựng 3D khớp 100% Trái/Phải và L-Trái/L-Phải với bản vẽ 2D.
7. **Khoang chậu rửa chống nước:** tách hồi riêng (`separate_carcass = true`), vật liệu `WPB_THUNG` / `Picomat 18 mm` hoặc `Nhựa thường 17 mm`.
8. **Khối Tủ lạnh Side-by-Side tiêu chuẩn (từ `Khach bep aTruong sx.skp`):**
   - Mặc định (chưa nhập kích thước): lọt lòng **`1000 × 1800 mm`**, hồi phủ sâu **`700 mm`** (thùng `680 mm`, tách hồi tại khớp nối tránh vượt khổ `2440 mm`). Khi nhập kích thước máy → tự cộng **`Rộng +80 mm`, `Cao +40 mm`, `Sâu = max(700, sâu_máy)`** (nhập `lọt lòng/hốc` thì giữ nguyên).
   - **Hốc dưới:** để trống hậu sau lưng thoáng khí + **3 thanh giằng sau `80 mm`** (đáy – giữa – đỉnh hốc).
   - **Khoang giữa:** có hậu `8 mm`, đỉnh khóa bằng đỉnh T1 (`upper_z1`, đứng độc lập `2280 mm`), dùng **1 cánh lật ngang** (`> 550 mm` tự chuyển 2 cánh mở).
   - **Khối trên cùng:** nối trực tiếp bằng **2 thanh `60 mm`** (không đáy riêng) + hậu `8 mm` + 2 cánh mở vát `45°` khe `25 mm` + phào nóc chữ U, tự co giãn theo chiều cao tủ bếp. Mặc định đặt **đầu trái** (tùy chọn **đầu phải**).
9. **Tủ đồ khô (`TALL_PANTRY` — chốt `/grill-me`):**
   - **Tách 2 khối tại đỉnh T1 (`upper_z1`):** 2 tấm hồi trái & phải đều là hồi phủ `MDF_CANH` sâu bằng mặt cánh (nhập tay, mặc định `600 mm`), cắm thẳng sàn `Z = 0`; thùng thụt `19 mm` để **cánh lọt phẳng tuyệt đối `0.00 mm`** giữa 2 hồi; rộng mặc định `450 mm` (`>= 700 mm` tự chia 2 cánh).
   - **Khối trên:** đặt trực tiếp không đáy riêng + 2 thanh khớp nối `60 mm` (`JOINT_BLOCKER_60` & `WALL_CLEAT`) + cánh kín phẳng vát `45°` nâng khe móc thẳng hàng T1–T2 + phào nóc chữ U.
   - **Cánh dưới (2 phương án):** mặc định **Cánh kín phẳng (`SOLID`)** dùng nhấn mở Tip-on khi không tay nắm; tùy chọn **Khung kính giật đều `80 mm` (`GLASS_FRAME_80`)** (3D dựng 4 thanh khung `80 mm` + tấm kính `5 mm` `CANH_KINH`, BOM ghi nhận CNC khoét ô kính `80 mm` + tấm kính `5 mm`).
   - **Bên trong khối dưới (2 lựa chọn):** mặc định **Chia đều 5 khoang (`SHELVES_5`)** = 4 đợt gỗ `MDF_THUNG` (không cộng phụ kiện giá rổ); tùy chọn **Phụ kiện giá đồ khô 6 tầng (`PULLOUT_6_TIER`)** (0 đợt gỗ, vẽ 6 rổ inox & cộng mã phụ kiện hãng vào BOM).
   - **Vị trí đặt:** hỗ trợ cả Bếp chữ I & L với 4 chế độ `AUTO` (đầu đối diện tủ lạnh) / `BESIDE_FRIDGE` (`[Tủ lạnh ngoài cùng] → [Tủ đồ khô kề trong]`) / `LEFT` / `RIGHT`.
10. **Module Lò nướng đặt tủ bếp dưới (`OVEN_BASE` — chuẩn `SX Bep aNguyen.skp` & chốt `/grill-me`):**
    - Mặc định đặt trong **tủ bếp dưới cạnh khoang Bếp từ** (giữ tùy chọn phụ `OVEN_TOWER` tháp đứng).
    - **Tham số hóa co giãn dồn vào ngăn kéo dưới:** rộng phủ bì tùy chỉnh `550 / 600 mm` (mặc định `600 mm`), cao hốc lò `380 / 450 / 595 mm` hoặc nhập tay (mặc định `380 mm`).
    - **Kết cấu CNC:** đợt nóc hốc lò `17 mm` (tự tránh thanh giằng sau & thanh chặn khe trên `80 mm`) + tấm bịt mặt trước trên `60 mm` (`MDF_CANH`, ngang đỉnh cánh bếp dưới, tự thu gọn khi hốc lò cao `595 mm`) + hậu `8 mm` soi rãnh + đợt đỡ lò `17 mm` + 1 ngăn kéo bên dưới có **mặt ngăn kéo vát `45°` cạnh trên để móc tay mở** + khối máy lò nướng 3D & điểm MEP `CB_LO_NUONG_20A`.
