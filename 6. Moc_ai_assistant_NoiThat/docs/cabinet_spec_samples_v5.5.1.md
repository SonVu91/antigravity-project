# MẪU `CabinetSpec` JSON CHUẨN TOÁN (`v5.5.1`) — FIXTURE CHO GĐ 0–1

Hai mẫu JSON dưới đây đã được kiểm tra cộng dồn **sai số `0.0mm`**, dùng trực tiếp để tạo `tests/fixtures/golden_ir_kitchen_L.json` và `tests/fixtures/golden_ir_wardrobe.json`.

---

## 1. Mẫu Tủ Bếp Chữ L (`TB01_BEP_20261217`)

### Bảng kiểm chứng toán học (`0.0mm` sai số)
* **`SEG_A` (Tổng `3200.0mm`, `base_depth = 650.0`, `upper_depth = 350.0`):**
  * Tầng `TALL` + `BASE`: Khả dụng = $3200 - 600\text{ (độ sâu SEG\_B)} - 50\text{ (nẹp góc)} = \mathbf{2550.0\text{mm}}$.
    * Khoang: `M1 (950)` + `M2 (850)` + `M3 (600)` + `M4 (150)` = **`2550.0mm`**.
  * Tầng `UPPER`: Khả dụng = $3200 - 350\text{ (tủ trên SEG\_B)} - 50\text{ (nẹp góc)} - 950\text{ (M1 TALL)} = \mathbf{1850.0\text{mm}}$.
    * Khoang: `M5 (850, neo theo M2)` + `M6 (1000)` = **`1850.0mm`**.
* **`SEG_B` (Tổng `1850.0mm`, `base_depth = 600.0`, `upper_depth = 350.0`, `right_wall_filler = 40.0`):**
  * Tầng `BASE`: Khả dụng = $1850 - 650\text{ (độ sâu SEG\_A)} - 50\text{ (nẹp góc)} - 40\text{ (nẹp tường)} = \mathbf{1110.0\text{mm}}$.
    * Khoang: `M7 (800)` + `M8 (310)` = **`1110.0mm`**.
  * Tầng `UPPER`: Khả dụng = $1850 - 350\text{ (tủ trên SEG\_A)} - 50\text{ (nẹp góc)} - 40\text{ (nẹp tường)} = \mathbf{1410.0\text{mm}}$.
    * Khoang: `M9 (300)` + `M10 (800, neo theo M7)` + `M11 (310)` = **`1410.0mm`**.
* **Kiểm tra máy rửa bát `M3`:** `counter_height = 850.0`, `stone_thickness = 20.0` $\rightarrow$ lọt lòng dưới mặt đá = **`830.0mm`** ($\ge 815\text{mm}$, đạt chuẩn).

```json
{
  "schema_version": "5.5.1",
  "moc_cabinet_id": "TB01_BEP_20261217",
  "cabinet_type": "kitchen",
  "room_name": "BEP",
  "factory_profile": "xuong_mac_dinh",
  "ceiling_height": 2700.0,
  "placement": {
    "shape": "L_SHAPE",
    "base_z": 0.0,
    "world_transform": { "x": 1200.0, "y": 3500.0, "z": 0.0, "rotation_z": 0.0 },
    "wall_polyline": [[0.0, 0.0], [3200.0, 0.0], [3200.0, 1850.0]],
    "flip_wall_side": false,
    "segments": [
      { "id": "SEG_A", "length": 3200.0, "base_depth": 650.0, "upper_depth": 350.0 },
      { "id": "SEG_B", "length": 1850.0, "base_depth": 600.0, "upper_depth": 350.0 }
    ]
  },
  "overrides": {
    "counter_height": 850.0,
    "plinth_height": 100.0,
    "top_filler": 50.0,
    "stone_thickness": 20.0,
    "stone_apron_height": 0.0,
    "stone_front_overhang": 15.0,
    "corner_filler_base": 50.0,
    "corner_filler_upper": 50.0,
    "left_exposed": true,
    "right_exposed": false,
    "exposed_panel_mode": "REPLACE_SIDE",
    "left_wall_filler": 0.0,
    "right_wall_filler": 40.0,
    "is_client_custom": true
  },
  "modules": [
    { "id": "M1",  "segment_id": "SEG_A", "tier": "TALL",  "role": "FRIDGE",        "width": 950.0,  "door_count": 2, "module_overrides": { "base_depth": 700.0, "appliance_height": 1850.0 } },
    { "id": "M2",  "segment_id": "SEG_A", "tier": "BASE",  "role": "SINK",          "width": 850.0,  "door_count": 2, "cutout": { "w": 780.0, "d": 460.0 } },
    { "id": "M3",  "segment_id": "SEG_A", "tier": "BASE",  "role": "DISHWASHER",    "width": 600.0,  "door_count": 1 },
    { "id": "M4",  "segment_id": "SEG_A", "tier": "BASE",  "role": "PULLOUT_SPICE", "width": 150.0,  "door_count": 1 },
    { "id": "M5",  "segment_id": "SEG_A", "tier": "UPPER", "role": "DISH_RACK",     "width": 850.0,  "door_count": 2, "align_to_module_id": "M2" },
    { "id": "M6",  "segment_id": "SEG_A", "tier": "UPPER", "role": "STANDARD",      "width": 1000.0, "door_count": 2 },
    { "id": "M7",  "segment_id": "SEG_B", "tier": "BASE",  "role": "COOKTOP",       "width": 800.0,  "door_count": 2, "cutout": { "w": 680.0, "d": 380.0 } },
    { "id": "M8",  "segment_id": "SEG_B", "tier": "BASE",  "role": "DRAWER_BANK",   "width": 310.0,  "drawer_count": 3 },
    { "id": "M9",  "segment_id": "SEG_B", "tier": "UPPER", "role": "STANDARD",      "width": 300.0,  "door_count": 1 },
    { "id": "M10", "segment_id": "SEG_B", "tier": "UPPER", "role": "HOOD",          "width": 800.0,  "door_count": 2, "align_to_module_id": "M7" },
    { "id": "M11", "segment_id": "SEG_B", "tier": "UPPER", "role": "STANDARD",      "width": 310.0,  "door_count": 1 }
  ],
  "confirmed_warnings": []
}
```

---

## 2. Mẫu Tủ Áo Cánh Mở Kịch Trần (`TA01_PN_MASTER_20261217`)

### Bảng kiểm chứng toán học (`0.0mm` sai số)
* **Chiều rộng tổng:** `2400.0mm`, `left_wall_filler = 30.0`, `right_wall_filler = 30.0` $\rightarrow$ khả dụng = **`2340.0mm`**.
  * Khoang: `M1 (800)` + `M2 (800)` + `M3 (740)` = **`2340.0mm`**.
* **Chiều sâu lọt lòng (`HINGED`):** `D_inner = 600.0 - 38.0 = 562.0mm` ($\ge 520\text{mm}$, đạt chuẩn).
* **Chiều cao:** `2700.0mm` (chân `80.0` + phào trần `50.0` + tủ dưới `2070.0` + tủ kịch trần `500.0` = **`2700.0mm`**). Cánh chính cao `2070mm > 2000mm` $\rightarrow$ tự ghi chú thanh chống cong cánh trong BOM.

```json
{
  "schema_version": "5.5.1",
  "moc_cabinet_id": "TA01_PN_MASTER_20261217",
  "cabinet_type": "wardrobe",
  "room_name": "PN_MASTER",
  "factory_profile": "xuong_mac_dinh",
  "ceiling_height": 2700.0,
  "placement": {
    "shape": "I_SHAPE",
    "base_z": 0.0,
    "world_transform": { "x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0 },
    "wall_polyline": [[0.0, 0.0], [2400.0, 0.0]],
    "flip_wall_side": false,
    "segments": [
      { "id": "SEG_A", "length": 2400.0, "base_depth": 600.0, "upper_depth": 600.0 }
    ]
  },
  "overrides": {
    "door_type": "HINGED",
    "total_height": 2700.0,
    "upper_cabinet_height": 500.0,
    "plinth_height": 80.0,
    "top_filler": 50.0,
    "left_exposed": false,
    "right_exposed": false,
    "exposed_panel_mode": "REPLACE_SIDE",
    "left_wall_filler": 30.0,
    "right_wall_filler": 30.0,
    "is_client_custom": false
  },
  "modules": [
    { "id": "M1", "segment_id": "SEG_A", "tier": "FULL", "role": "HANGING_LONG",  "width": 800.0, "door_count": 2, "door_material": "WOOD",  "inner_drawers": 0 },
    { "id": "M2", "segment_id": "SEG_A", "tier": "FULL", "role": "HANGING_SHORT", "width": 800.0, "door_count": 2, "door_material": "GLASS", "inner_drawers": 2 },
    { "id": "M3", "segment_id": "SEG_A", "tier": "FULL", "role": "SHELVES",       "width": 740.0, "door_count": 2, "door_material": "WOOD",  "inner_drawers": 3 }
  ],
  "confirmed_warnings": []
}
```