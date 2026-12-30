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

1. **Hồi đầu hồi tách riêng từng tầng:** `KITCHEN_BASE` cắm thẳng xuống đất **`Z = 0 → 840 mm`**, kính hở bên hông, `KITCHEN_UPPER` (T1) và `KITCHEN_CEILING` (T2) có hồi riêng từng tầng.
2. **Len chân trước ghép đôi (`2 × t`):** đặt **bằng mặt trước thùng tủ** (`Y = carcass_d`), lọt giữa 2 tấm hồi (`[x0 + t, x1 - t]`). Xương chân lùi lại chạm mặt sau lớp lót len chân (`Y = t .. carcass_d - 2t`).
3. **Tấm chặn khe cánh:**
   - **Chặn khe trên** (đỡ trực tiếp mặt đá): cao **`80 mm`**, **ghép đôi `2 × t`**, lọt từng khoang (`[c.x0, c.x1]`), mặt trước bằng mặt thùng (`Y = carcass_d`). `TOP_RAIL_FRONT` lùi ra sau lớp lót (`Y = carcass_d - 2t - rail_d .. carcass_d - 2t`).
   - **Chặn khe giữa 2 ngăn kéo bếp**: cao **`60 mm`**, dày `t`, mặt trước bằng mặt thùng, tự giới hạn giữa 2 hộp ngăn kéo (`0` giao cắt).
4. **Tách khối khi vượt khổ ván `2440 mm`:** dải khoang liên tục dài **`> 2400 mm`** tự động tách tại ranh giới vách đứng (thêm hồi kép `2 × t`). Áp dụng cho cả `BASE`, `UPPER`, `CEILING` và phào nóc.
5. **Tủ bếp trên T1 & T2 & Khớp nối `60 mm` (theo chốt `/grill-me`):**
   - Soi rãnh hậu `ABF_Soi8.5` (ván `8 mm`); 2 thanh giằng treo tường sau (`WALL_CLEAT`) cao `60 mm` tại đáy & nóc mỗi khoang (trừ khoang hút mùi).
   - **Khớp nối 2 khối trên – dưới (T1 ↔ T2 cùng sâu `350 mm`):** khối trên **không có tấm đáy riêng** (đặt thẳng lên nóc khối dưới) + **thanh chặn khe trước `60 mm` (`MDF_THUNG`)** + **thanh giằng sau `60 mm`**. Khi T2 nhô sâu hơn T1 (`570–600 mm`), T2 giữ đáy kín che gầm nhô + thanh chặn `60 mm` tại khe móc `25 mm` (cánh khối trên vát `45°` cạnh dưới).
   - **Tách khối khoang hút mùi (`HOOD` — chuẩn `SX Bep aNguyen`):** tách T1 thành 2 khối trái/phải có hồi riêng, cắt dừng thanh LED gầm hai bên; ở giữa **không có đáy thấp**, chỉ đặt **đáy nâng cao `+70 mm`** + nóc + hậu `8 mm` + 2 cánh gỗ nâng đáy `70 mm` bắt bản lề trực tiếp vào hồi 2 khối kế bên.
6. **Góc chữ L (`BASE`, `T1`, `T2` — chuẩn `SX Bep aNguyen`):** nhánh 1 chạy sâu kịch góc tường (`0 → depth`), nhánh 2 bắt đầu sau `depth + nẹp góc 25 mm` (tùy chọn `20–30 mm`, đặt thụt âm bằng mặt thùng); rãnh LED gầm T1 tự dừng gọn trước góc giao.
7. **Khoang chậu rửa chống nước:** tách hồi riêng (`separate_carcass = true`), vật liệu `WPB_THUNG` / `Picomat 18 mm` hoặc `Nhựa thường 17 mm`.
8. **Khối Tủ lạnh Side-by-Side tiêu chuẩn (từ `Khach bep aTruong sx.skp`):**
   - Mặc định (chưa nhập kích thước): lọt lòng **`1000 × 1800 mm`**, hồi phủ sâu **`700 mm`** (thùng `680 mm`, tách hồi tại khớp nối tránh vượt khổ `2440 mm`). Khi nhập kích thước máy → tự cộng **`Rộng +80 mm`, `Cao +40 mm`, `Sâu = max(700, sâu_máy)`** (nhập `lọt lòng/hốc` thì giữ nguyên).
   - **Hốc dưới:** để trống hậu sau lưng thoáng khí + **3 thanh giằng sau `80 mm`** (đáy – giữa – đỉnh hốc).
   - **Khoang giữa:** có hậu `8 mm`, đỉnh khóa bằng đỉnh T1 (`upper_z1`, đứng độc lập `2280 mm`), dùng **1 cánh lật ngang** (`> 550 mm` tự chuyển 2 cánh mở).
   - **Khối trên cùng:** nối trực tiếp bằng **2 thanh `60 mm`** (không đáy riêng) + hậu `8 mm` + 2 cánh mở vát `45°` khe `25 mm` + phào nóc chữ U, tự co giãn theo chiều cao tủ bếp. Mặc định đặt **đầu trái** (tùy chọn **đầu phải**).
