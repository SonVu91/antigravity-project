# Báo Cáo Phân Tích Quy Cách Sản Xuất Tủ Bếp (Từ File `.skp` Thực Tế)

- **Số file bếp phân tích:** 3 (Bep aNhat sx.skp, Khach bep aTruong sx.skp, SX Bep aNguyen.skp)
- **Quy ước mặt đá áp dụng:** Đá dày `20mm` + Lợi giả đá nhìn dày `40mm` (che `20mm` đỉnh thùng dưới) + Cánh dưới hạ `30mm` dưới đáy lợi đá (`= 50mm` dưới đỉnh thùng dưới / `70mm` dưới mặt đá hoàn thiện).
- **Số thông số lệch chuẩn GĐ 1 cần duyệt (`DIFF_NEED_APPROVAL`):** `2`
- **Trạng thái áp dụng:** *Chưa ghi đè vào `config/furniture_standards.json` — chờ anh duyệt từng mục.*

## 1. Bảng Tổng Hợp Đề Xuất Chuẩn Xưởng (Mode + Dải Min–Max + Đối Chiếu GĐ 1)

| Hạng mục | Đề xuất (Mode) | Dải Min–Max | Chuẩn GĐ 1 | Trạng thái | Bep aNhat sx.skp | Khach bep aTruong sx.skp | SX Bep aNguyen.skp |
|---|---:|---:|---:|---|---:|---:|---:|
| Độ dày ván chính (mm) | **17.5** | 17.0–17.5 | 17.0 | `DIFF_NEED_APPROVAL` | 17.5 | 17.5 | 17.0 |
| Độ dày hậu tủ (mm) | **8.0** | 8.0–8.0 | 8.0 | `MATCH` | 8.0 | 8.0 | 8.0 |
| Chiều cao len chân (mm) | **60.0** | 60.0–90.0 | 60.0 | `MATCH` | 80.0 | 90.0 | 60.0 |
| Chiều cao thùng dưới (chưa đá) (mm) | **840.0** | 840.0–870.0 | — | `NEW_PROPOSAL` | 840.0 | 855.0 | 870.0 |
| Cao độ mặt đá hoàn thiện (+20mm đá) (mm) | **860.0** | 860.0–890.0 | 860.0 | `MATCH` | 860.0 | 875.0 | 890.0 |
| Độ hạ cánh dưới so với đáy lợi đá 40mm (mm) | **31.0** | 31.0–36.0 | 30.0 | `MATCH` | 31.0 | 36.0 | 35.0 |
| Độ hạ cánh dưới so với đỉnh thùng dưới (mm) | **51.0** | 51.0–56.0 | 50.0 | `MATCH` | 51.0 | 56.0 | 55.0 |
| Khoảng hở kính bếp (từ mặt đá lên tủ trên) (mm) | **600.0** | 600.0–600.0 | 600.0 | `MATCH` | 600.0 | 600.0 | 600.0 |
| Chiều cao tủ trên tầng 1 (mm) | **800.0** | 780.0–800.0 | 800.0 | `MATCH` | 780.0 | 800.0 | 800.0 |
| Chiều cao tủ trên tầng 2 kịch trần (mm) | **390.0** | 390.0–695.0 | — | `NEW_PROPOSAL` | 390.0 | 695.0 | 455.0 |
| Chiều cao phào trần (mm) | **60.0** | 60.0–110.0 | 60.0 | `MATCH` | 60.0 | 70.0 | 110.0 |
| Chiều sâu thùng dưới (mm) | **560.0** | 560.0–680.0 | 560.0 | `MATCH` | 605.0 | 680.0 | 560.0 |
| Chiều sâu tủ trên tầng 1 (mm) | **350.0** | 350.0–350.0 | 350.0 | `MATCH` | 350.0 | 350.0 | 350.0 |
| Chiều sâu tủ trên tầng 2 (mm) | **570.0** | 570.0–650.0 | — | `NEW_PROPOSAL` | 650.0 | 570.0 | 570.0 |
| Khe hở cánh đo 3D (mm) | **4.5** | 0.0–4.5 | 2.5 | `DIFF_NEED_APPROVAL` | 4.5 | 4.5 | 0.0 |
| Rộng cánh bếp dưới phổ biến (mm) | **310.0** | 310.0–370.0 | — | `NEW_PROPOSAL` | 310.0 | 365.0 | 370.0 |
| Rộng cánh tủ trên T1 phổ biến (mm) | **305.0** | 305.0–360.0 | — | `NEW_PROPOSAL` | 305.0 | 360.0 | 325.0 |
| Khe dọc giữa các mặt ngăn kéo / khe móc tay (mm) | **27.0** | 0.0–27.0 | — | `NEW_PROPOSAL` | 27.0 | 27.0 | 0.0 |
| Rộng nẹp góc / filler (mm) | **60.0** | 60.0–60.0 | 60.0 | `MATCH` | 60.0 | — | 60.0 |
| Độ nâng đáy khoang hút mùi (mm) | **60.0** | 60.0–125.0 | — | `NEW_PROPOSAL` | 125.0 | 60.0 | 60.0 |
| Rộng lọt lòng khoang tủ lạnh (mm) | **770.0** | 773.3–1000.0 | — | `NEW_PROPOSAL` | 773.3 | 1000.0 | 986.0 |
| Chiều sâu tủ lạnh (mm) | **680.0** | 678.1–822.0 | — | `NEW_PROPOSAL` | 678.1 | 700.0 | 822.0 |

## 2. Kết Cấu Thùng, Hậu & Vật Liệu Chung

- **Kiểu chia thùng bếp dưới:** `SINGLE_DIVIDER_CONTINUOUS` (Hồi đơn / thùng liền dùng chung vách ngăn; chỉ tách hồi kép ở điểm nối khoang nhựa chống nước hoặc góc).
- **Kết cấu hậu tủ:** `GROOVED_ABF_SOI` (Soi rãnh hậu `ABF_Soi8.5` cho ván hậu `8mm`).
- **Có dùng ván nhựa chống nước (Picomat / Nhựa 17–18mm):** Bep aNhat sx.skp, Khach bep aTruong sx.skp, SX Bep aNguyen.skp.
- **Có soi rãnh LED (`ABF_LED7`):** Bep aNhat sx.skp, Khach bep aTruong sx.skp, SX Bep aNguyen.skp.

## 3. Chi Tiết Chia Khoang & Cánh Từng File

### Bep aNhat sx.skp
- **Bố cục:** `L_OR_U_SHAPE` | **Ván chính / Hậu:** `17.5mm` / `8.0mm` | **Kiểu vát/nẹp ABF:** `['Nẹp đơn', 'KHẤU 0.5', 'KHẤU 0.3']`
- **Cao độ hoàn thiện:** Len `80.0mm` → Đỉnh thùng dưới `840.0mm` → Mặt đá `(+20mm) = 860.0mm` → Đáy lợi đá `(-40mm) = 820.0mm` → Mép trên cánh dưới `789.0mm` (hạ `31.0mm` dưới lợi đá).
- **Tủ trên:** Kính bếp `600.0mm` → Tầng 1 cao `780.0mm` (sâu `350.0mm`, hút mùi nâng `125.0mm`) → Tầng 2 cao `390.0mm` (sâu `650.0mm`) → Phào trần `60.0mm`.
- **Lọt lòng khoang bếp dưới (mm):** `[287.3, 291.1, 296.2, 320.0, 523.0, 607.8, 739.0, 766.0, 800.0]` (hồi kép: `1` cặp).
- **Rộng cánh bếp dưới (mm):** `[309.7, 309.8, 326.2, 342.5, 404.5, 404.5]` (khe 3D: `4.5mm`).
- **Rộng cánh tủ trên T1 (mm):** `[287.2, 288.5, 301.0, 302.2, 305.6, 305.6, 305.6, 305.6, 341.5, 341.7, 341.8, 761.0, 761.5]` (khe 3D: `4.5mm`).
- **Mặt ngăn kéo (cao mm):** `[193.5, 218.5, 349.0, 350.5]` (khe dọc: `27.0mm`).
- **Tủ lạnh:** Rộng lọt lòng `773.3mm` × Sâu `678.1mm` × Cao lọt lòng `1870.0mm`.

### Khach bep aTruong sx.skp
- **Bố cục:** `I_SHAPE` | **Ván chính / Hậu:** `17.5mm` / `8.0mm` | **Kiểu vát/nẹp ABF:** `['Nẹp đơn', 'KHẤU 0.5', 'KHẤU 0.3']`
- **Cao độ hoàn thiện:** Len `90.0mm` → Đỉnh thùng dưới `855.0mm` → Mặt đá `(+20mm) = 875.0mm` → Đáy lợi đá `(-40mm) = 835.0mm` → Mép trên cánh dưới `799.0mm` (hạ `36.0mm` dưới lợi đá).
- **Tủ trên:** Kính bếp `600.0mm` → Tầng 1 cao `800.0mm` (sâu `350.0mm`, hút mùi nâng `60.0mm`) → Tầng 2 cao `695.0mm` (sâu `570.0mm`) → Phào trần `70.0mm`.
- **Lọt lòng khoang bếp dưới (mm):** `[339.2, 357.3, 603.0, 666.0, 766.0, 800.0]` (hồi kép: `0` cặp).
- **Rộng cánh bếp dưới (mm):** `[366.2, 366.3, 418.0, 418.0]` (khe 3D: `0.0mm`).
- **Rộng cánh tủ trên T1 (mm):** `[345.9, 346.0, 357.6, 357.7, 360.5, 360.5, 787.8, 787.8]` (khe 3D: `4.5mm`).
- **Mặt ngăn kéo (cao mm):** `[156.7, 156.8, 340.5]` (khe dọc: `27.0mm`).
- **Tủ lạnh:** Rộng lọt lòng `1000.0mm` × Sâu `700.0mm` × Cao lọt lòng `1800.0mm`.

### SX Bep aNguyen.skp
- **Bố cục:** `L_OR_U_SHAPE` | **Ván chính / Hậu:** `17.0mm` / `8.0mm` | **Kiểu vát/nẹp ABF:** `['Nẹp đơn', 'KHẤU 0.3', 'KHẤU 0.5', 'Nẹp Đôi 1mm']`
- **Cao độ hoàn thiện:** Len `60.0mm` → Đỉnh thùng dưới `870.0mm` → Mặt đá `(+20mm) = 890.0mm` → Đáy lợi đá `(-40mm) = 850.0mm` → Mép trên cánh dưới `815.0mm` (hạ `35.0mm` dưới lợi đá).
- **Tủ trên:** Kính bếp `600.0mm` → Tầng 1 cao `800.0mm` (sâu `350.0mm`, hút mùi nâng `60.0mm`) → Tầng 2 cao `455.0mm` (sâu `570.0mm`) → Phào trần `110.0mm`.
- **Lọt lòng khoang bếp dưới (mm):** `[266.0, 340.0, 346.5, 566.0, 610.0, 766.0, 830.0, 944.5]` (hồi kép: `1` cặp).
- **Rộng cánh bếp dưới (mm):** `[349.0, 355.5, 370.5, 370.5, 415.5, 428.5, 428.5]` (khe 3D: `0.0mm`).
- **Rộng cánh tủ trên T1 (mm):** `[317.2, 317.3, 323.5, 323.5, 323.5, 336.5, 336.5, 336.5, 347.3, 347.3, 783.0, 783.0]` (khe 3D: `0.0mm`).
- **Mặt ngăn kéo (cao mm):** `[160.0, 251.6, 251.7, 297.5, 313.0]` (khe dọc: `0.0mm`).
- **Tủ lạnh:** Rộng lọt lòng `986.0mm` × Sâu `822.0mm` × Cao lọt lòng `1830.0mm`.
