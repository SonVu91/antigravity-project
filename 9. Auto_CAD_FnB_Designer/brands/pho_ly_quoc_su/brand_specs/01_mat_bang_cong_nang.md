# 01. Mặt Bằng Công Năng & Thư Viện Block — Phở Lý Quốc Sư

## 1. Bảng Layer Chuẩn
| Vai trò | Tên Layer thực tế |
|---|---|
| `wall_existing` | `Tuong` |
| `wall_new` | `WALL_NEW` |
| `partition_new` | `PARTITION_NEW` |
| `furniture` | `NOITHAT` |
| `dim` | `DIM` |
| `text_note` | `TEXT` |
| `hatch` | `TH-Hatch 1` |
| `door` | `A-Cua` |
| `mep_electric` | `Dây điên 1.5` |
| `mep_plumbing` | `AP_NET NUOC` |
| `ceiling_lighting` | `CEILING_LIGHTING` |

## 2. Danh Mục Block Chuẩn (trích từ 23 công trình)
| Vai trò | Tên Block chuẩn | Kích thước W×D (mm) | Số ghế | Tần suất | Layer |
|---|---|---:|---:|---:|---|
| `CHAIR` | `ghe an 2` | 469 × 450 | 0 | 451 | `NOITHAT` |
| `FAN_CEILING` | `QUAT TRAN` | 529 × 551 | 0 | 67 | `DIM` |
| `FAN_WALL` | `Quạt` | 514 × 514 | 0 | 213 | `DIM` |
| `FAUCET_SINK` | `MBVOI` | 288 × 183 | 0 | 115 | `DIM` |
| `FLOOR_DRAIN` | `Thoát sàn` | 150 × 150 | 0 | 78 | `DIM` |
| `LAVABO` | `VC2 - THAP C - Basic Design - 13-08-2014$0$lavabo2` | 500 × 450 | 0 | 51 | `NOITHAT` |
| `LIGHT_DOWNLIGHT` | `ĐÈN LON NỔI` | 166 × 166 | 0 | 33 | `DIEN-TB` |
| `OUTLET` | `Ổ CẮM` | 338 × 315 | 0 | 294 | `NV-HATCH FUNIURE` |
| `TABLE_2` | `Bàn 2` | 1487 × 700 | 2 | 100 | `netthay` |
| `TABLE_4` | `bàn 4` | 1200 × 1487 | 4 | 850 | `NOITHAT` |
| `TITLE_BLOCK` | `Khung bản vẽ` | 15130 × 10699 | 0 | 219 | `netthay` |
| `TOILET` | `bonc` | 511 × 814 | 0 | 46 | `NOITHAT` |

## 3. Thông Số Công Thái Học (Ergonomics)
- Lối đi chính tối thiểu: `1000 mm` (khuyến nghị `1200 mm`)
- Khoảng kéo ghế: `500 mm`
- Khoảng cách lưng ghế đối lưng: `900 mm`
- Lối thao tác nhân viên trong quầy: `900 mm`
