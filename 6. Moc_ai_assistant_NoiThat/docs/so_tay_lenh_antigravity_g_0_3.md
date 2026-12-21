# SỔ TAY CÂU LỆNH ANTIGRAVITY — DỰ ÁN MỘC (`v5.5.1`)

> **Nguyên tắc vàng (2 nhịp):** Luôn bắt Antigravity đọc tài liệu và báo kế hoạch trước, anh gật đầu duyệt rồi mới cho gõ code. Xong giai đoạn nào chạy test PASS và Commit Git ngay giai đoạn đó.

---

## 0. Chuẩn bị thư mục trước khi mở Antigravity

Tạo thư mục sạch **`E:\Antigravity\moc_ai_assistant\`** và chép 5 file vào đúng vị trí:

```text
E:\Antigravity\moc_ai_assistant\
├── ANTIGRAVITY_RULES.md                 # Bản cập nhật đợt 2 (GĐ 0+)
├── tech-document-v5.5.1.md              # Bản cập nhật đợt 2 (GĐ 0+)
├── config\
│   └── hardware_catalog.json            # Chỉ dùng ở GĐ 2–3
└── docs\
    ├── cabinet_spec_samples_v5.5.1.md   # Bộ fixture chuẩn toán (GĐ 0+)
    └── proposal_sheet_addon.md          # Chỉ dùng ở GĐ 2–3
```

*(Mẹo: Có thể cất tạm `proposal_sheet_addon.md` và `hardware_catalog.json` ra ngoài Desktop trong lúc làm GĐ 0–1 để AI không tò mò đọc sớm; sang GĐ 2 mới chép vào.)*

---

## 1. Bộ câu lệnh GĐ 0 (Khởi tạo & Test môi trường)

### Lệnh 0A — Bắt AI đọc tài liệu & lập kế hoạch (chưa cho code)
```text
Hãy đọc kỹ 3 file sau trong workspace theo đúng thứ tự:
1. ANTIGRAVITY_RULES.md
2. tech-document-v5.5.1.md
3. docs/cabinet_spec_samples_v5.5.1.md

LƯU Ý KHÓA PHẠM VI:
- TUYỆT ĐỐI KHÔNG đọc hay triển khai docs/proposal_sheet_addon.md, config/hardware_catalog.json (của GĐ 2-3) và Mục 7 Tự học/Telegram (của GĐ 4).
- Ở lượt này CHƯA viết code và CHƯA tạo file.

Hãy trả lời ngắn gọn bằng tiếng Việt 3 ý sau để tôi duyệt:
1. Liệt kê chính xác các file bạn sẽ tạo trong GĐ 0.
2. Xác nhận 5 chốt kỹ thuật bắt buộc (Python 3.9 thuần cho max_plugin, hệ tọa độ + pivot MIN_CORNER, extrude_plane, SketchUp 2023 xuất ép VERSION_2020 qua SUCCESS.flag, tách requirements-moc.txt).
3. Các bước bạn sẽ chạy để kiểm chứng nghiệm thu GĐ 0 trên máy PC này (3ds Max 2023, Corona 9, SketchUp 2023).
```

### Lệnh 0B — Duyệt kế hoạch & triển khai GĐ 0
```text
Đồng ý kế hoạch. Hãy bắt đầu triển khai GĐ 0 từng bước gọn gàng:
1. Tạo cấu trúc thư mục cơ bản, .gitignore, .env.example, requirements-moc.txt và khởi tạo môi trường ảo .venv.
2. Tạo và chạy scripts/probe_max_env.py để kiểm tra đường dẫn và thông số 3ds Max 2023, Corona 9, PySide2, SketchUp 2023 trên máy này.
3. Tạo config/schemas.py (khớp 100% PartList IR v5.5.1), 2 file fixture golden_ir (tủ áo & bếp chữ L từ docs/cabinet_spec_samples_v5.5.1.md), tests/test_max_plugin_compat.py và tests/test_ir_invariants.py.
4. Tạo script test tối giản cho SketchUp 2023: dựng thử 1 khối mặt đá có 1 lỗ khoét chậu rửa, xuất ép về VERSION_2020, ghi SUCCESS.flag và tự thoát sạch (test cả 2 trường hợp: chưa mở SketchUp và đang mở sẵn 1 cửa sổ SketchUp khác).
5. Tạo main.py tối giản với endpoint GET /health và start_builder.bat (kiểm tra cổng 8000 tránh mở trùng).

Sau mỗi bước hãy tự chạy test (pytest / chạy script thực tế), báo rõ kết quả ĐẠT hay LỖI và chỉ dừng lại báo cáo khi toàn bộ tiêu chí nghiệm thu GĐ 0 đã PASS.
```

---

## 2. Bộ câu lệnh GĐ 1 – GĐ 3

### Lệnh mở đầu GĐ 1 (Tủ áo + Panel 3ds Max + Corona 9)
```text
GĐ 0 đã nghiệm thu xong. Hãy đọc lại ANTIGRAVITY_RULES.md và tech-document-v5.5.1.md, lập kế hoạch ngắn rồi triển khai GĐ 1:
- Chỉ làm hệ Tủ áo (wardrobe) + Tháp kế thừa 4 tầng + agents/cabinet_compiler.py + agents/design_auditor.py + max_plugin/ (PySide2 QGraphicsView + Dummy MOC_ROOT + Corona 9 + 1-step Undo).
- Tuân thủ tuyệt đối: QThread KHÔNG gọi pymxs, mọi import trong max_plugin chỉ dùng Python 3.9 chuẩn.
- Không đụng GĐ 2-4. Lập kế hoạch trước để tôi duyệt.
```

### Lệnh mở đầu GĐ 2 (Xuất SketchUp v2020 + DXF + BOM + Tờ chốt 2D)
```text
GĐ 1 đã dựng tủ áo ngon trong 3ds Max. Nay chuyển sang GĐ 2:
- Hãy đọc thêm docs/proposal_sheet_addon.md để nắm bố cục ảnh 2D chốt phương án (dùng Pillow, KHÔNG cài cairosvg).
- Triển khai: agents/text_utils.py (nhớ xử lý đ/Đ), bridges/skp_export_script.rb (Phương án A khối/khoang -> VERSION_2020), agents/skp_exporter.py, agents/dxf_exporter.py (1:1 mm, $INSUNITS=4), agents/bom_estimator.py, và lưu sẵn cặp initial_spec.json / final_spec.json khi xuất.
- Chưa làm bếp chữ L/Lavabo/TV (GĐ 3) và chưa làm Telegram/tự học (GĐ 4). Lập kế hoạch trước để tôi duyệt.
```

### Lệnh mở đầu GĐ 3 (Lavabo, Kệ TV, Tủ bếp L/U + Phụ kiện)
```text
GĐ 2 đã xuất chuẩn .skp v2020, .dxf và BOM. Nay chuyển sang GĐ 3:
- Đọc thêm config/hardware_catalog.json và docs/proposal_sheet_addon.md (phần 2 mặt cắt A-A chậu, B-B bếp và khung CHỜ CHỐT).
- Bổ sung lần lượt từng hệ theo thứ tự: (1) Lavabo -> (2) Kệ TV -> (3) Tủ bếp chữ I/L/U (có tier, shapely gộp mặt đá, MEP máy rửa bát đẩy sang khoang chậu). Làm xong và test PASS từng hệ rồi mới sang hệ kế tiếp.
- Vẫn KHÓA GĐ 4. Lập kế hoạch cho hệ Lavabo trước.
```

---

## 3. Ba câu lệnh "cứu hộ" hay dùng nhất

### Khi gặp lỗi (tránh AI sửa lan sang file khác)
```text
Đang bị lỗi như log bên dưới. Hãy:
1. Chỉ rõ nguyên nhân gốc trong 2-3 dòng (dễ hiểu).
2. Chỉ sửa đúng file gây lỗi, KHÔNG thay đổi kiến trúc trong tech-document-v5.5.1.md và KHÔNG thêm thư viện ngoài vào max_plugin/.
3. Chạy lại test để chứng minh hết lỗi rồi báo kết quả.
[Dán đoạn lỗi hoặc chụp màn hình vào đây]
```

### Khi mở phiên chat mới trong Antigravity
```text
Phiên làm việc mới. Trước khi làm việc, hãy đọc lại ANTIGRAVITY_RULES.md, kiểm tra git status / các file hiện có và tóm tắt ngắn trong 5 dòng xem dự án đang làm xong tới đâu rồi.
```

### Khi thấy AI tự sáng tạo / code lệch đặc tả
```text
Dừng lại. Đoạn này đang lệch khỏi ANTIGRAVITY_RULES.md và tech-document-v5.5.1.md ở chỗ [nêu ngắn chỗ thấy lạ]. Hãy hoàn tác thay đổi vừa rồi, đối chiếu lại đúng đặc tả và đề xuất lại cách sửa gọn nhất.
```

---

## 4. Bốn mẹo nhỏ giúp ít phải sửa lại code

1. **Giao đúng 1 cụm việc nhỏ mỗi lần:** Không gộp 2 giai đoạn vào cùng 1 câu lệnh.
2. **Commit Git ngay khi xong mốc:** Xong mỗi giai đoạn thì bảo AI *"Commit Git với ghi chú `Hoàn thành GĐ X`"* để có điểm quay lui an toàn.
3. **Bắt AI chạy test thật:** Luôn yêu cầu *"Hãy tự chạy pytest và cho tôi xem log PASS thực tế"* thay vì tin lời báo xong.
4. **Chụp ảnh + ghi số đo khi báo lỗi:** Khi thấy lệch trên 3ds Max / SketchUp, chụp ảnh màn hình kèm số đo thực tế rồi dán vào mẫu lệnh cứu hộ.