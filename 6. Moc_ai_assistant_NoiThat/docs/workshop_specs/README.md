# Bộ Quy Cách Thi Công Xưởng MỘC (Đúc Rút Từ 22 File ABF/DC Thực Tế)

Tài liệu này tổng hợp trực tiếp từ **22 file SketchUp ABF & Dynamic Component sản xuất thực tế (~10.100 tấm ván)** trong `library/production_samples/`.

## 1. Danh mục 22 file nguồn

| STT | File `.skp` | Nhóm nội thất | Số tấm | Ván chính | Hậu |
|---:|---|---|---:|---:|---:|
| 1 | `Bep aNhat sx.skp` | Tủ bếp + Tủ lạnh + Tủ rượu | 348 | `17.5` / `17.0` / `18.0` mm | `8.0` mm |
| 2 | `Khach bep aTruong sx.skp` | Tủ bếp + Khách | 734 | `17.5` / `17.0` mm | `8.0` mm |
| 3 | `SX Bep aNguyen.skp` | Tủ bếp | 345 | `17.0` / `18.0` mm | `8.0` mm |
| 4 | `Lavabo a truong.skp` | Tủ Lavabo | 83 | `17.0` / `18.0` mm (nhựa/Picomat) | — |
| 5 | `Pn aToan sx.skp` | Tủ áo / Phòng ngủ | 1.372 | `17.0` mm | `8.0` mm |
| 6 | `Pn con aNhat sx.skp` | Phòng ngủ con | 311 | `17.0` mm | `8.0` mm |
| 7 | `Pn master aToan.skp` | Phòng ngủ master | 630 | `17.0` mm | `8.0` mm |
| 8 | `SX PN master aNguyen.skp` | Phòng ngủ master | 572 | `17.0` mm | `8.0` mm |
| 9 | `sx T2 aTruong.skp` | Phòng ngủ / Tầng 2 | 908 | `17.0` mm | `8.0` mm |
| 10 | `T1 aToan sx.skp` | Tủ tầng 1 / Trang trí | 646 | `18.0` mm (Plywood) | `8.0` mm |
| 11 | `Tang 4 aTruong.skp` | Tủ tầng 4 / Cánh kính | 428 | `17.0` mm | `8.0` / `10.0` mm |
| 12 | `Vach Tv aNguyen sx.skp` | Kệ & Vách TV | 937 | `17.0` mm (+ khung sắt, PVC) | `8.0`–`10.0` mm |
| 13 | `Phong Tra aNguyen sx.skp` | Phòng trà / Tủ rượu | 549 | `17.0` mm (+ kính) | `8.0` mm |
| 14 | `aNguyen phong Gara sx.skp` | Phòng Gara / Tủ kỹ thuật | 345 | `17.0` mm | `8.0` / `12.0` mm |
| 15 | `DC_01_Tu_Ao_Canh_Mo.skp` | Tủ áo cánh mở + cánh kính `21 mm` | 388 | `17.0` mm | `8.0` mm (+ kính `5 mm`) |
| 16 | `DC_07_Tu_Ao_Canh_Ngan_Tab.skp` | Tủ áo cánh ngắn liền tab đầu giường | 413 | `17.0` mm | `8.0` mm (+ kính `5 mm`) |
| 17 | `Tu TT.skp` | Kệ trang trí bo cong + 3 ngăn kéo | 46 | `17.0` mm | `8.0` mm |
| 18 | `Tu TT 2.skp` | Kệ đầu hồi bo cong sâu `600 mm` | 97 | `17.0` mm | `7.0`–`8.0` mm |
| 19 | `Tu TT 3.skp` | Kệ bo cong phân đoạn cao | 57 | `17.0` mm | `7.0`–`8.0` mm |
| 20 | `05G - Bàn cong đa năng (Co Khung).skp` | Bàn phấn / Bàn cong khung xương `900×450×140` | 298 | `17.0` mm | — |
| 21 | `HH_DC_Giuong_Bay.skp` | Giường bay phòng ngủ (`1939×2078`) | 36 | `17.0` mm | — |
| 22 | `HH_DC_Giuong_Da_Nang.skp` | Giường đa năng có ngăn kéo + tab | 147 | `17.0` mm | `8.0` mm |

## 2. DNA kết cấu chung của toàn xưởng

- **Ván chính:** `17.0 mm` (MDF chống ẩm) hoặc `17.5–18.0 mm` (Plywood / Picomat / Nhựa chống nước).
- **Ván hậu:** `8.0 mm`, soi rãnh **`ABF_Soi8.5`**.
- **Rãnh LED:** **`ABF_LED7`** (gầm tủ bếp trên, đợt tủ áo, tủ rượu/phòng trà).
- **Các loại nẹp / vát cạnh ABF:** `Nẹp đơn` (1 mm), `Nẹp Đôi 1mm`, `KHẤU 0.3`, `KHẤU 0.5`, `VÁT CẠNH`.
- **Hệ thanh dải chuẩn:**
  - **`60 mm`** — Phổ biến nhất trên cả 14/14 file: giằng treo tường tủ trên T1/T2, chặn khe giữa 2 ngăn kéo, phào nóc kịch trần, nẹp góc.
  - **`80 mm`** — Chuẩn #2: len chân tủ bếp/tủ áo, tấm chặn khe trên tủ bếp dưới đỡ mặt đá.
- **Quy tắc tách khối vượt khổ ván:** Dải khoang dài **`> 2400 mm`** bắt buộc tách khối tại ranh giới vách đứng (thêm hồi kép `2 × t`).

## 3. Tài liệu chi tiết theo hệ tủ

1. [01_tu_bep.md](01_tu_bep.md) — Tủ bếp (dưới, trên T1, kịch trần T2, góc chữ L, tủ lạnh)
2. [02_tu_ao.md](02_tu_ao.md) — Tủ áo cánh mở / cánh lùa & phòng ngủ
3. [03_ke_tv_va_vach.md](03_ke_tv_va_vach.md) — Kệ TV, vách trang trí & hệ tủ tầng 1 / tầng 4
4. [04_lavabo_va_tu_phu.md](04_lavabo_va_tu_phu.md) — Lavabo chống nước, tủ rượu, tủ kho & gara
5. [05_dien_nuoc_bep_mep.md](05_dien_nuoc_bep_mep.md) — Tiêu chuẩn Điện – Nước (MEP) khu bếp & bản vẽ Bổ Điện Nước
