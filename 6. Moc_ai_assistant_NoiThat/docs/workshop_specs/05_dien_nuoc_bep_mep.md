# Tiêu Chuẩn Điện – Nước (MEP) Khu Bếp — Xưởng MỘC v6

> **Nguồn chuẩn hóa:** Đúc rút từ bản vẽ bổ điện nước công trình thực tế (bếp chữ I & L hiện đại) và chốt trực tiếp quy chuẩn thi công xưởng MỘC.
> **Đơn vị:** Tất cả kích thước tính bằng **`mm`**, cao độ `Z` tính từ **cốt sàn hoàn thiện (`FLOOR = 0`)**, tọa độ `X` tính từ **mép trái ngoài cùng của từng nhánh tủ** (riêng ống hút mùi ghi kèm khoảng cách từ mép gần nhất cho thợ dễ bắn laser).

---

## 1. Bốn Tầng Cao Độ Chuẩn (Neo tương đối theo chiều cao tủ)

| Tầng | Phạm vi bố trí | Công thức chuẩn | Mặc định (Đá `860`, Kính `600`, Tủ trên `800`) |
|---|---|---|---|
| **Tầng 1 — Nước thải & Cấp nước** | Lòng khoang chậu rửa | Cấp nóng/lạnh `Z = 500`, Thoát `Z = 400` | `Z = 500mm` (cấp) / `Z = 400mm` (thoát) |
| **Tầng 2 — Điện gầm tủ dưới** | Trong thùng tủ dưới (Tủ lạnh, Chậu/Lọc nước/MRB, Bếp/Lò) | Cố định `Z = 580mm` (khi mặt đá `810–890mm`) | **`Z = 580mm`** |
| **Tầng 3 — Điện vùng kính ốp** | Ổ cắm đôi bàn thao tác & Cụm AT + Công tắc + Ổ cắm | `Z = mặt_đá + 290mm` (kẹp trong `1120..1180mm`) | **`Z = 1150mm`** |
| **Tầng 4 — Hút mùi, LED & Ống kỹ thuật** | Dây chờ hút mùi, Driver LED 12V, Ống nhựa D150 | Dây hút mùi `Z = đáy_tủ_trên + 400mm`; Ống D150 xuyên trần | **`Z ≈ 1900mm`** (dây chờ) / Xuyên trần (D150) |

---

## 2. Quy Chuẩn Chi Tiết Từng Điểm Điện – Nước

### 2.1. Nhóm Điện Gầm Tủ Dưới (`Z = 580mm`)
1. **Tủ lạnh (`O_CAM_TU_LANH`):**
   - **Vị trí:** Tâm khoang tủ lạnh (`X = center_x`), cao độ `Z = 580mm`.
   - **Loại:** Ổ cắm đôi chống giật / có tiếp địa, nguồn **24/7 tách riêng khỏi tổng chiếu sáng** (dây `2×2.5mm² + E`, CB riêng `16A`).
2. **Khoang Chậu rửa & Máy rửa bát — GỘP 01 MẶT Ổ CẮM ĐÔI (`O_CAM_MAY_LOC_NUOC` / `O_CAM_MAY_RUA_BAT`):**
   - **QUY TẮC BẤT BIẾN:** **Cấm tuyệt đối đặt ổ cắm điện hoặc đầu cấp/thoát nước sau lưng Máy rửa bát** (gây cấn chiều sâu 600mm).
   - **Gộp dùng chung 01 mặt ổ cắm đôi (`Z = 580mm`):** Khi có Máy rửa bát cạnh Chậu rửa, **dùng chung đúng 1 mặt ổ cắm đôi chống ẩm** (cấp cho cả Máy rửa bát + Máy lọc nước RO), đặt tại **đúng tim 1 cánh của khoang Chậu rửa nằm sát Máy rửa bát** (`x0 + 25%W` nếu MRB bên trái, `x1 - 25%W` nếu MRB bên phải).
3. **Bếp từ & Lò nướng / Lò vi sóng đặt dưới — GỘP 01 VỊ TRÍ NGUỒN GẦM (`O_CAM_BEP_TU` / `CB_LO_NUONG_20A`):**
   - **QUY TẮC BẤT BIẾN:** **Cấm đặt ổ cắm ngay sau lưng Lò nướng / Lò vi sóng âm tủ** (cấn lưng lò & khó rút phích bảo trì).
   - **Gộp dùng chung 01 vị trí nguồn gầm (`Z = 580mm`):** Khi Lò nướng/vi sóng nằm cạnh Bếp từ, **gộp chung thành 1 vị trí** trong khoang Bếp từ (ổ cắm đôi `20A` + đầu chờ dây `2×4.0mm² + E` nối từ AT 32A kính ốp), đặt tại **tim cánh / nửa khoang Bếp từ phía sát Lò nướng**.
4. **Gốc đo Dim Nhánh 2 bếp chữ L:**
   - Trên Nhánh 2 (`SEG_2`) của bếp chữ L, toàn bộ chuỗi dim ngang **bắt buộc đo từ mép tường góc chữ L** (tính trọn chiều rộng khối `Góc L = sâu_tủ_dưới + nẹp_góc`, ví dụ `600 + 25 = 625mm`) để thợ bắn laser từ góc tường ra không bị hụt kích thước.

### 2.2. Nhóm Điện Vùng Kính Ốp Bếp (`Z = 1150mm`)
1. **Vùng cấm (No-go zones):**
   - Không đặt ổ cắm/công tắc trong phạm vi bề rộng **Chậu rửa** (tránh nước bắn) và **Bếp từ** (tránh nhiệt & dầu mỡ); mép ổ cắm cách mép khoang Chậu/Bếp tối thiểu **`≥ 150mm`**.
2. **Cụm điều khiển trung tâm 2 mặt ghép đôi (`CUM_AT_BEP_CONG_TAC_OCAM`):**
   - **Vị trí:** Đặt tại vùng kính ốp trống **gần Bếp từ nhất** (ưu tiên khoảng giữa Chậu rửa và Bếp từ).
   - **Cấu tạo bắt buộc 2 mặt ghép liền nhau:**
     - **Mặt 1:** Aptomat bếp từ **`32A`** (dây nguồn `2×4.0mm² + E`).
     - **Mặt 2:** Công tắc **LED gầm tủ trên** + Công tắc **Hút mùi** + **01 Ổ cắm** tiện dụng.
3. **Ổ cắm đôi mặt bàn thao tác (`O_CAM_KINH_OP_1`, `O_CAM_KINH_OP_2`, ...):**
   - Rải tự động tại các khoảng bàn trống ngoài vùng cấm (khu nồi cơm điện, ấm siêu tốc, máy pha cà phê, máy xay):
     - Bếp chữ I: tối thiểu **2 ổ cắm đôi** ở 2 bên bàn thao tác (trái & phải).
     - Bếp chữ L: mỗi nhánh có khoảng bàn trống `≥ 450mm` bố trí tối thiểu **1 ổ cắm đôi**.
   - Dây cấp `2×2.5mm² + E`, CB nhánh ổ cắm bếp `20A` (có RCBO chống giật `30mA`).

### 2.3. Nhóm Cấp – Thoát Nước Chậu Rửa (Gộp 1 tim khoang chậu)
- **Vị trí:** Gộp gọn theo **1 tim trục `X`** trong lòng khoang Chậu rửa (`CAP_NUOC_NONG_LANH` + `THOAT_NUOC_CHAU`).
- **Thông số thi công chuẩn:**
  - **Cấp nước nóng & lạnh:** 2 đầu chờ ren trong **`Ø21`**, cao độ **`Z = 500mm`**, khoảng cách 2 tim `100–150mm` (bên trái nóng, bên phải lạnh). Nếu có **Máy lọc nước** hoặc **Máy rửa bát**, lắp sẵn van chia T `Ø21` từ nhánh nước lạnh.
  - **Thoát nước chậu:** Ống nhựa PVC **`Ø48` hoặc `Ø60`** đặt cao độ **`Z = 400mm`** (hoặc thoát sàn có co chuyển sát tường); lắp nhánh chữ Y nếu dùng chung thoát Máy rửa bát.

### 2.4. Nhóm Hút Mùi, Ống Thoát D150 & Nguồn LED Gầm (`Tầng trên`)
1. **Dây chờ hút mùi (`O_CAM_HUT_MUI`):**
   - **Vị trí:** Đúng tâm khoang hút mùi (`X = center_x`), cao độ **`Z = đáy_tủ_trên + 400mm`** (mặc định **`≈ 1900mm`**).
   - **Chi tiết:** Ra đầu **dây chờ `2×1.5mm²`** (được cấp từ công tắc hút mùi trên cụm mặt kính ốp `Z = 1150mm`) để đấu trực tiếp máy hút mùi âm tủ.
2. **Ống nhựa chờ hút mùi `D150` (`ONG_HUT_MUI_D150`):**
   - **Vị trí:** Đúng tâm khoang hút mùi (`X = center_x`), đục thẳng xuyên nóc tủ trên / tủ kho lên hộp kỹ thuật hoặc trần thạch cao.
   - **Chi tiết:** Ống nhựa PVC cứng **`Ø150`** (tối thiểu `Ø110` nếu hộp kỹ thuật hẹp, dùng côn thu `150→110` ngay trên nóc tủ).
3. **Dây chờ LED gầm (`DAY_CHO_LED_GAM`):**
   - **Vị trí:** Kéo dây chờ **`2×1.5mm²`** từ công tắc LED (tại cụm kính ốp `Z = 1150mm`) đi âm tường lên **nóc tủ trên** (hoặc trong khoang hút mùi) để giấu **Driver nguồn 12V** — dễ thay thế khi bảo trì, không giấu chết sau vách kính.

---

## 3. Quy Chuẩn Thể Hiện Bản Vẽ Bổ Điện Nước (CAD 2D)

Khi xuất tờ **Bản Vẽ Bổ Điện Nước (MEP)** cho thợ điện nước thi công, bắt buộc thể hiện đủ:
1. **Mặt đứng nét mảnh kỹ thuật** của từng nhánh tủ (Nhánh 1 & Nhánh 2 với bếp chữ L).
2. **Ký hiệu rõ ràng** phân biệt:
   - Ổ cắm đôi (`▭`), Cụm 2 mặt ghép đôi AT + Công tắc + Ổ cắm (`▭▭`), Dây chờ hút mùi (`⊙`), Ống chờ `D150` xuyên trần (ống đứng), Tim Cấp–Thoát nước.
3. **Đủ 3 chuỗi kích thước (Dim) ngang + Dim cao độ từ sàn:**
   - **Chuỗi Dim 1 (đáy):** Khoảng cách từng điểm điện tầng dưới từ mép trái + đường dim riêng tới **tim Cấp thoát nước**.
   - **Chuỗi Dim 2 (kính ốp):** Khoảng cách liên tiếp giữa các ổ cắm đôi và Cụm AT/Công tắc trên kính ốp tới mép phải.
   - **Chuỗi Dim 3 (đỉnh):** Khoảng cách từ mép gần nhất tới tâm **Ống nhựa chờ hút mùi D150**.
   - **Dim cao độ đứng:** Hiển thị trực tiếp cao độ `580`, `1150`, `1900` từ cốt sàn hoàn thiện.
4. **Bảng thống kê kỹ thuật** đi kèm: Ký hiệu, Hệ (Điện/Nước/Thông gió), Mã kỹ thuật, Nhánh, Tọa độ X, Cao độ Z, Quy cách dây/ống & Lưu ý thi công.
