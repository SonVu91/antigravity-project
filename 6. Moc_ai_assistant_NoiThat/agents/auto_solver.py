"""Bộ tự chia phương án & cân tim kiến trúc MỘC v6 — Auto-Solver (0 token).

Sinh ra 2 phương án `CabinetSpec` hoàn chỉnh cho Tủ Bếp chữ I và Tủ Áo:
- `PA1_BALANCED`: Chuẩn công năng, đầy đủ phụ kiện, cân tim tuyệt đối trên-dưới.
- `PA2_WIDE_BAYS`: Tối ưu ít vách hồi / khoang rộng thoáng mặt đứng.

Hỗ trợ cơ chế bấm-sửa-khóa (`rebalance_on_width_edit`): khi sửa chiều rộng 1 khoang,
tự động bù trừ vào khoang mở khóa để giữ nguyên tổng rộng tường 0.01mm và giữ nguyên
cân tim Bếp từ <-> Hút mùi, Chậu rửa <-> Giá bát.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from agents.catalog_loader import find_best_item, get_item_by_code
from agents.config_loader import load_standards
from agents.schemas import (
    CabinetOverrides,
    CabinetSpec,
    CutoutSpec,
    ModuleSpec,
    PlacementSpec,
    SegmentSpec,
)

MIN_KITCHEN_MODULE_W = 200.0
MIN_WARDROBE_DOOR_W = 400.0
MAX_WARDROBE_DOOR_W = 480.0
IDEAL_WARDROBE_DOOR_W = 440.0


def _round_mm(val: float) -> float:
    return round(float(val), 2)


def _attach_catalog_code(
    mod: ModuleSpec,
    brand: str,
    custom_items: Optional[Dict[str, str]] = None,
    base_dir: Optional[Path] = None,
) -> ModuleSpec:
    """Gán mã Catalog phù hợp nhất theo role & width (ưu tiên `custom_items` rồi đến `brand`)."""
    role_u = str(mod.role or "").strip().upper()
    if custom_items and role_u in custom_items:
        mod.hardware_code = custom_items[role_u]
        return mod

    lookup_role = role_u
    if role_u in {"CORNER_BLIND", "CORNER_LAZY_SUSAN"}:
        lookup_role = "CORNER_UNIT"
    elif role_u == "OVEN_TOWER":
        lookup_role = "OVEN"
    elif role_u == "TALL_PANTRY" and str((mod.module_overrides or {}).get("pantry_interior", "")).upper() == "SHELVES_5":
        return mod

    if lookup_role in {
        "SINK",
        "COOKTOP",
        "HOOD",
        "DISHWASHER",
        "DISH_RACK",
        "POT_DRAWER",
        "KNIFE_BOARD",
        "PULLOUT_SPICE",
        "RICE_BIN",
        "TRASH_BIN",
        "TROUSER_RACK",
        "CORNER_UNIT",
        "TALL_PANTRY",
        "OVEN",
        "FRIDGE",
        "TV",
        "SOUNDBAR",
        "VANITY_BASIN",
        "LED_MIRROR",
    }:
        item = find_best_item(
            role=lookup_role,
            cabinet_w=mod.width,
            brand=brand,
            base_dir=base_dir,
        )
        if item is not None:
            mod.hardware_code = item.code
            if item.cutout_mm is not None and mod.cutout is None:
                mod.cutout = CutoutSpec(w=item.cutout_mm.w, d=item.cutout_mm.d)
    return mod


# ---------------------------------------------------------------------------
# 1. Tủ Bếp chữ I — Chia BASE & Cân tim tuyệt đối UPPER
# ---------------------------------------------------------------------------

def _split_upper_span(
    span_w: float,
    start_idx: int,
    segment_id: str,
    wide_mode: bool = False,
) -> List[ModuleSpec]:
    """Chia 1 khoảng trống trên tủ bếp trên thành các khoang không vụn (>=200mm), cánh 350–450mm."""
    if span_w <= 1e-3:
        return []
    if span_w <= 520.0:
        return [
            ModuleSpec(
                id=f"U_{start_idx}",
                segment_id=segment_id,
                tier="UPPER",
                role="UPPER_STORAGE",
                width=_round_mm(span_w),
                door_count=1,
            )
        ]
    max_single_bay = 1000.0 if wide_mode else 920.0
    if span_w <= max_single_bay:
        return [
            ModuleSpec(
                id=f"U_{start_idx}",
                segment_id=segment_id,
                tier="UPPER",
                role="UPPER_STORAGE",
                width=_round_mm(span_w),
                door_count=2,
            )
        ]
    target_bay = 850.0 if wide_mode else 780.0
    n_bays = max(2, int(round(span_w / target_bay)))
    while span_w / n_bays < MIN_KITCHEN_MODULE_W and n_bays > 1:
        n_bays -= 1
    bay_w = _round_mm(span_w / n_bays)
    mods: List[ModuleSpec] = []
    acc = 0.0
    for i in range(n_bays):
        w = _round_mm(span_w - acc) if i == n_bays - 1 else bay_w
        acc += w
        mods.append(
            ModuleSpec(
                id=f"U_{start_idx + i}",
                segment_id=segment_id,
                tier="UPPER",
                role="UPPER_STORAGE",
                width=w,
                door_count=2 if w >= 550.0 else 1,
            )
        )
    return mods


def _build_aligned_upper_modules(
    base_modules: List[ModuleSpec],
    total_width: float,
    segment_id: str,
    brand: str,
    wide_mode: bool = False,
    custom_items: Optional[Dict[str, str]] = None,
    base_dir: Optional[Path] = None,
    base_offset_x: float = 0.0,
    upper_offset_x: float = 0.0,
    id_prefix: str = "",
) -> List[ModuleSpec]:
    """Sinh dãy bếp trên khóa trùng tim ±0.0mm với SINK (DISH_RACK) và COOKTOP (HOOD)."""
    cursor = float(base_offset_x) - float(upper_offset_x)
    sink_bounds: Optional[Tuple[float, float, ModuleSpec]] = None
    cooktop_bounds: Optional[Tuple[float, float, ModuleSpec]] = None

    for m in base_modules:
        x0 = cursor
        x1 = cursor + float(m.width)
        cursor = x1
        role_u = str(m.role or "").strip().upper()
        if role_u == "SINK" and sink_bounds is None:
            sink_bounds = (x0, x1, m)
        elif role_u == "COOKTOP" and cooktop_bounds is None:
            cooktop_bounds = (x0, x1, m)

    # Danh sách neo (x0, x1, role, align_to_id)
    anchors: List[Tuple[float, float, str, str]] = []

    if sink_bounds is not None:
        sx0, sx1, smod = sink_bounds
        if sx0 >= -1e-6 and sx1 <= total_width + 1e-6:
            anchors.append((sx0, sx1, "DISH_RACK", smod.id))

    if cooktop_bounds is not None:
        cx0, cx1, cmod = cooktop_bounds
        c_center = 0.5 * (cx0 + cx1)
        c_w = cx1 - cx0

        chosen_hx0, chosen_hx1 = max(0.0, cx0), min(total_width, cx1)
        for cand_w in (700.0, c_w, 900.0):
            hx0 = c_center - 0.5 * cand_w
            hx1 = c_center + 0.5 * cand_w
            if hx0 < -1e-6 or hx1 > total_width + 1e-6:
                continue
            left_wall_gap = hx0
            right_wall_gap = total_width - hx1
            if (0.0 < left_wall_gap < MIN_KITCHEN_MODULE_W) or (
                0.0 < right_wall_gap < MIN_KITCHEN_MODULE_W
            ):
                continue
            conflict = False
            for ax0, ax1, _, _ in anchors:
                if min(hx1, ax1) - max(hx0, ax0) > 1e-6:
                    conflict = True
                    break
                gap = max(hx0 - ax1, ax0 - hx1)
                if 0.0 < gap < MIN_KITCHEN_MODULE_W:
                    conflict = True
                    break
            if not conflict:
                chosen_hx0, chosen_hx1 = hx0, hx1
                break

        anchors.append((chosen_hx0, chosen_hx1, "HOOD", cmod.id))

    anchors.sort(key=lambda a: a[0])

    upper_mods: List[ModuleSpec] = []
    pos = 0.0
    seq = 1

    for ax0, ax1, role, align_id in anchors:
        gap = ax0 - pos
        if gap > 1e-3:
            fillers = _split_upper_span(gap, seq, segment_id=segment_id, wide_mode=wide_mode)
            if id_prefix:
                for fm in fillers:
                    fm.id = f"{id_prefix}{fm.id}"
            upper_mods.extend(fillers)
            seq += len(fillers)
        aw = _round_mm(ax1 - ax0)
        mod = ModuleSpec(
            id=f"{id_prefix}U_{role}_{seq}",
            segment_id=segment_id,
            tier="UPPER",
            role=role,
            width=aw,
            door_count=2 if aw >= 550.0 else 1,
            align_to_module_id=align_id,
        )
        _attach_catalog_code(mod, brand=brand, custom_items=custom_items, base_dir=base_dir)
        upper_mods.append(mod)
        seq += 1
        pos = ax1

    tail = total_width - pos
    if tail > 1e-3:
        fillers = _split_upper_span(tail, seq, segment_id=segment_id, wide_mode=wide_mode)
        if id_prefix:
            for fm in fillers:
                fm.id = f"{id_prefix}{fm.id}"
        upper_mods.extend(fillers)

    diff = _round_mm(total_width - sum(m.width for m in upper_mods))
    if abs(diff) > 1e-6 and upper_mods:
        for m in reversed(upper_mods):
            if m.role == "UPPER_STORAGE":
                m.width = _round_mm(m.width + diff)
                break
        else:
            upper_mods[-1].width = _round_mm(upper_mods[-1].width + diff)

    return upper_mods


def _plan_kitchen_base(
    total_width: float,
    features: List[str],
    locked_widths: Dict[str, float],
    wide_mode: bool,
    segment_id: str,
    brand: str,
    custom_items: Optional[Dict[str, str]] = None,
    base_dir: Optional[Path] = None,
    oven_width: Optional[float] = None,
    oven_height: Optional[float] = None,
) -> List[ModuleSpec]:
    """Lập dãy khoang bếp dưới không khoang vụn (<200mm), tổng khớp chính xác total_width."""
    feat_set = {f.strip().upper() for f in features}
    has_dw = "DISHWASHER" in feat_set
    has_sink = "SINK" in feat_set or True
    has_cooktop = "COOKTOP" in feat_set or True
    has_knife = "KNIFE_BOARD" in feat_set
    has_spice = "PULLOUT_SPICE" in feat_set
    has_rice = "RICE_BIN" in feat_set
    has_trash = "TRASH_BIN" in feat_set
    has_oven_base = "OVEN_BASE" in feat_set

    def _w(role: str, default: float) -> float:
        if role in locked_widths:
            return float(locked_widths[role])
        return float(default)

    # Kích thước khởi tạo hợp lý theo tổng dài tường
    compact = total_width < 2600.0
    # Máy rửa bát ở đầu hồi ngoài cùng: 620mm (gồm hồi đỡ đá 17mm + hốc lọt 603mm)
    dw_w = _w("DISHWASHER", 620.0) if has_dw else 0.0
    sink_default = 700.0 if compact else (900.0 if (wide_mode and total_width >= 3200.0) else 800.0)
    cook_default = 700.0 if compact else 800.0
    sink_w = _w("SINK", sink_default)
    cook_w = _w("COOKTOP", cook_default)
    oven_w_pref = _w("OVEN_BASE", float(oven_width) if oven_width else 600.0)
    oven_w = oven_w_pref if (has_oven_base and total_width - (dw_w + sink_w + cook_w) >= oven_w_pref) else 0.0

    # Lõi bắt buộc: [DISHWASHER?] + [SINK] + [BUFFER?] + [COOKTOP] + [OVEN_BASE?]
    core_w = dw_w + sink_w + cook_w + oven_w
    rem = total_width - core_w

    # Khoang đệm thao tác giữa Chậu và Bếp từ (ưu tiên KNIFE_BOARD 300-400mm)
    buffer_role: Optional[str] = None
    buffer_w = 0.0
    if has_knife and rem >= 300.0:
        pref_k = _w("KNIFE_BOARD", 350.0 if rem >= 350.0 else 300.0)
        if rem - pref_k >= 0.0:
            buffer_role = "KNIFE_BOARD"
            buffer_w = pref_k
            rem -= buffer_w
    elif rem >= 350.0:
        buffer_role = "PREP"
        buffer_w = 400.0 if rem >= 400.0 else 350.0
        rem -= buffer_w

    # Phụ kiện phụ (PA1 ưu tiên đủ phụ kiện; PA2 ưu tiên gộp thành khoang rộng ít vách hồi)
    extra_left: List[Tuple[str, float]] = []
    extra_right: List[Tuple[str, float]] = []

    if not wide_mode:
        if has_rice and rem >= 300.0:
            rw = _w("RICE_BIN", 300.0)
            if rem >= rw and (rem - rw == 0.0 or rem - rw >= MIN_KITCHEN_MODULE_W):
                extra_right.append(("RICE_BIN", rw))
                rem -= rw
        if has_spice and rem >= 300.0:
            sw = _w("PULLOUT_SPICE", 300.0)
            if rem >= sw and (rem - sw == 0.0 or rem - sw >= MIN_KITCHEN_MODULE_W):
                extra_right.append(("PULLOUT_SPICE", sw))
                rem -= sw
        if has_trash and rem >= 300.0:
            tw = _w("TRASH_BIN", 300.0)
            if rem >= tw and (rem - tw == 0.0 or rem - tw >= MIN_KITCHEN_MODULE_W):
                extra_left.append(("TRASH_BIN", tw))
                rem -= tw
    else:
        # PA2: vẫn giữ RICE_BIN nếu được khóa hoặc còn dư nhiều, còn lại ưu tiên khoang rộng
        if has_rice and "RICE_BIN" in locked_widths and rem >= locked_widths["RICE_BIN"]:
            rw = float(locked_widths["RICE_BIN"])
            extra_right.append(("RICE_BIN", rw))
            rem -= rw

    # Xử lý phần dư `rem` — tuyệt đối không sinh khoang vụn < 200mm
    if rem >= MIN_KITCHEN_MODULE_W:
        if not wide_mode and rem > 900.0:
            w1 = _round_mm(rem / 2.0)
            w2 = _round_mm(rem - w1)
            extra_left.append(("BASE_STORAGE", w1))
            extra_right.append(("BASE_STORAGE", w2))
        else:
            extra_right.append(("BASE_STORAGE", _round_mm(rem)))
        rem = 0.0
    elif rem > 1e-3:
        # Dư vụn < 200mm: cộng bù vào khoang mở khóa ưu tiên (buffer -> extra -> sink -> cooktop)
        if buffer_role and buffer_role not in locked_widths:
            buffer_w += rem
        elif extra_right and extra_right[-1][0] not in locked_widths:
            r_name, r_val = extra_right[-1]
            extra_right[-1] = (r_name, r_val + rem)
        elif "SINK" not in locked_widths:
            sink_w += rem
        elif "COOKTOP" not in locked_widths:
            cook_w += rem
        else:
            buffer_role = buffer_role or "PREP"
            buffer_w += rem
        rem = 0.0
    elif rem < -1e-3:
        # Thiếu chỗ: co nhẹ sink/cooktop (không khóa)
        deficit = -rem
        if "SINK" not in locked_widths and sink_w - deficit >= 600.0:
            sink_w -= deficit
        elif "COOKTOP" not in locked_widths and cook_w - deficit >= 600.0:
            cook_w -= deficit

    # Ghép trình tự công năng chuẩn: [extra_left] -> [DISHWASHER?] -> [SINK] -> [BUFFER] -> [COOKTOP] -> [OVEN_BASE?] -> [extra_right]
    ordered: List[Tuple[str, float]] = []
    ordered.extend(extra_left)
    if has_dw:
        ordered.append(("DISHWASHER", dw_w))
    if has_sink:
        ordered.append(("SINK", sink_w))
    if buffer_role and buffer_w >= MIN_KITCHEN_MODULE_W:
        ordered.append((buffer_role, buffer_w))
    if has_cooktop:
        ordered.append(("COOKTOP", cook_w))
    if oven_w > 0.0:
        ordered.append(("OVEN_BASE", oven_w))
    ordered.extend(extra_right)

    # Khóa chính xác tổng rộng == total_width
    raw_sum = sum(w for _, w in ordered)
    adj = _round_mm(total_width - raw_sum)
    if abs(adj) > 1e-6 and ordered:
        for idx in range(len(ordered) - 1, -1, -1):
            r_name, r_val = ordered[idx]
            if r_name not in locked_widths and r_name != "OVEN_BASE" and r_val + adj >= MIN_KITCHEN_MODULE_W:
                ordered[idx] = (r_name, _round_mm(r_val + adj))
                break
        else:
            r_name, r_val = ordered[-1]
            ordered[-1] = (r_name, _round_mm(r_val + adj))

    oven_h_val = float(oven_height) if (oven_height is not None and float(oven_height) > 0.0) else 380.0
    modules: List[ModuleSpec] = []
    for idx, (role, w) in enumerate(ordered, start=1):
        w_clean = _round_mm(w)
        ov: Dict[str, Any] = {}
        if role == "OVEN_BASE":
            ov["oven_height"] = oven_h_val
        mod = ModuleSpec(
            id=f"B_{role}_{idx}",
            segment_id=segment_id,
            tier="BASE",
            role=role,
            width=w_clean,
            door_count=0 if role in {"DISHWASHER", "COOKTOP", "POT_DRAWER", "KNIFE_BOARD", "PULLOUT_SPICE", "OVEN_BASE"} else (2 if w_clean >= 550.0 else 1),
            drawer_count=2 if role in {"COOKTOP", "POT_DRAWER"} else (1 if role in {"KNIFE_BOARD", "PULLOUT_SPICE", "OVEN_BASE"} else 0),
            module_overrides=ov,
        )
        _attach_catalog_code(mod, brand=brand, custom_items=custom_items, base_dir=base_dir)
        modules.append(mod)

    return modules


def _make_pantry_module(
    mod_id: str,
    segment_id: str,
    width: float,
    brand: str,
    custom_items: Optional[Dict[str, str]],
    base_dir: Optional[Path],
    pantry_depth: Optional[float] = None,
    pantry_door_style: str = "SOLID",
    pantry_interior: str = "SHELVES_5",
) -> ModuleSpec:
    w_clean = _round_mm(width)
    d_val = float(pantry_depth) if (pantry_depth is not None and float(pantry_depth) > 0.0) else 600.0
    door_style = "GLASS_FRAME_80" if str(pantry_door_style or "SOLID").strip().upper() == "GLASS_FRAME_80" else "SOLID"
    interior = "PULLOUT_6_TIER" if str(pantry_interior or "SHELVES_5").strip().upper() == "PULLOUT_6_TIER" else "SHELVES_5"
    mod = ModuleSpec(
        id=mod_id,
        segment_id=segment_id,
        tier="TALL",
        role="TALL_PANTRY",
        width=w_clean,
        door_count=2 if w_clean >= 700.0 else 1,
        module_overrides={
            "pantry_depth": d_val,
            "pantry_door_style": door_style,
            "pantry_interior": interior,
        },
    )
    _attach_catalog_code(mod, brand=brand, custom_items=custom_items, base_dir=base_dir)
    return mod


def _compute_fridge_module_width(
    board_t: float = 17.0,
    fridge_width: Optional[float] = None,
    fridge_is_cavity: bool = False,
) -> float:
    """Tính bề rộng phủ bì khối tủ lạnh Side-by-Side tiêu chuẩn (mặc định lọt lòng 1000mm + 2*t)."""
    if fridge_width is not None and float(fridge_width) > 0.0:
        inner_w = float(fridge_width) if fridge_is_cavity else (float(fridge_width) + 80.0)
    else:
        inner_w = 1000.0
    return _round_mm(inner_w + 2.0 * float(board_t))


def _make_fridge_module(
    mod_id: str,
    segment_id: str,
    width: float,
    brand: str,
    custom_items: Optional[Dict[str, str]],
    base_dir: Optional[Path],
    fridge_height: Optional[float] = None,
    fridge_depth: Optional[float] = None,
    fridge_is_cavity: bool = False,
) -> ModuleSpec:
    ov: Dict[str, Any] = {}
    if fridge_height is not None and float(fridge_height) > 0.0:
        ov["fridge_height"] = float(fridge_height)
    if fridge_depth is not None and float(fridge_depth) > 0.0:
        ov["fridge_depth"] = float(fridge_depth)
    if fridge_is_cavity:
        ov["fridge_is_cavity"] = True
    mod = ModuleSpec(
        id=mod_id,
        segment_id=segment_id,
        tier="TALL",
        role="FRIDGE",
        width=_round_mm(width),
        door_count=0,
        module_overrides=ov,
    )
    _attach_catalog_code(mod, brand=brand, custom_items=custom_items, base_dir=base_dir)
    return mod


def _solve_kitchen(
    total_width: float,
    base_depth: float,
    upper_depth: float,
    height: float,
    brand: str,
    required_features: Optional[List[str]],
    locked_widths: Optional[Dict[str, float]],
    custom_items: Optional[Dict[str, str]],
    base_dir: Optional[Path],
    upper_ceiling_depth: Optional[float] = None,
    kitchen_handle_mode: str = "HANDLELESS",
    include_3d_appliances: bool = True,
    fridge_position: str = "LEFT",
    fridge_width: Optional[float] = None,
    fridge_height: Optional[float] = None,
    fridge_depth: Optional[float] = None,
    fridge_is_cavity: bool = False,
    pantry_position: str = "AUTO",
    pantry_width: Optional[float] = None,
    pantry_depth: Optional[float] = None,
    pantry_door_style: str = "SOLID",
    pantry_interior: str = "SHELVES_5",
    oven_placement: str = "BASE",
    oven_width: Optional[float] = None,
    oven_height: Optional[float] = None,
    wardrobe_door_style: str = "WOOD_HINGED",
    wardrobe_led_mode: str = "HORIZONTAL",
    wardrobe_end_shelf_side: str = "NONE",
    wardrobe_end_shelf_width: float = 350.0,
    wardrobe_end_shelf_levels: int = 5,
    wardrobe_lower_handle_mode: str = "HANDLE",
    wardrobe_door_type: str = "HINGED",
    wardrobe_full_height: bool = True,
    wardrobe_upper_door_style: str = "BEVELED_45",
    wardrobe_rounded_style: str = "OPEN_CURVED",
    wardrobe_rounded_radius: float = 120.0,
    wardrobe_rounded_lower_height: float = 850.0,
    wardrobe_rounded_lower_mode: str = "HINGED_BEVELED",
    left_wall_filler: float = 0.0,
    right_wall_filler: float = 0.0,
    wardrobe_preset: Optional[str] = None,
) -> Dict[str, CabinetSpec]:
    features = list(required_features) if required_features else [
        "SINK",
        "COOKTOP",
        "KNIFE_BOARD",
        "PULLOUT_SPICE",
        "RICE_BIN",
    ]
    feat_set = {f.strip().upper() for f in features}
    locked = {k.strip().upper(): float(v) for k, v in (locked_widths or {}).items()}
    has_dw = "DISHWASHER" in feat_set
    has_fridge = "FRIDGE" in feat_set
    has_pantry = "TALL_PANTRY" in feat_set
    oven_place = "TOWER" if str(oven_placement or "BASE").strip().upper() == "TOWER" else "BASE"
    has_oven_tower = ("OVEN_TOWER" in feat_set) or (oven_place == "TOWER" and ("OVEN" in feat_set or "OVEN_BASE" in feat_set))
    has_oven_base = ("OVEN_BASE" in feat_set or ("OVEN" in feat_set and oven_place == "BASE")) and not has_oven_tower
    if has_oven_base and "OVEN_BASE" not in feat_set:
        features.append("OVEN_BASE")
        feat_set.add("OVEN_BASE")

    fridge_pos = "RIGHT" if str(fridge_position or "LEFT").strip().upper() == "RIGHT" else "LEFT"
    pantry_pos_raw = str(pantry_position or "AUTO").strip().upper()
    kitchen_std = (load_standards(base_dir=base_dir).get("kitchen") or {})
    board_t = float((load_standards(base_dir=base_dir).get("general") or {}).get("board_thickness", 17.0))
    counter_h = (
        float(kitchen_std.get("counter_height_dishwasher", 890.0))
        if has_dw
        else float(kitchen_std.get("counter_height", 860.0))
    )
    seg_id = "SEG_1"

    default_fr_w = _compute_fridge_module_width(
        board_t=board_t,
        fridge_width=fridge_width,
        fridge_is_cavity=fridge_is_cavity,
    )
    fridge_w = locked.get("FRIDGE", default_fr_w) if has_fridge else 0.0
    if has_fridge and (total_width - fridge_w) < 1200.0:
        has_fridge = False
        fridge_w = 0.0

    pantry_w_pref = locked.get("TALL_PANTRY", float(pantry_width) if (pantry_width is not None and float(pantry_width) > 0.0) else 450.0)
    pantry_w = pantry_w_pref if (has_pantry and (total_width - fridge_w - pantry_w_pref) >= 1200.0) else 0.0
    if pantry_w <= 0.0:
        has_pantry = False

    oven_tower_w_pref = locked.get("OVEN_TOWER", float(oven_width) if (oven_width is not None and float(oven_width) > 0.0) else 600.0)
    oven_tower_w = oven_tower_w_pref if (has_oven_tower and (total_width - fridge_w - pantry_w - oven_tower_w_pref) >= 1200.0) else 0.0
    if oven_tower_w <= 0.0:
        has_oven_tower = False

    # Xác định đầu đặt TALL_PANTRY: LEFT hay RIGHT (nếu BESIDE_FRIDGE thì cùng phía tủ lạnh, kề trong sát bàn bếp)
    if pantry_pos_raw == "BESIDE_FRIDGE" and has_fridge:
        pantry_side = fridge_pos
    elif pantry_pos_raw in ("LEFT", "RIGHT"):
        pantry_side = pantry_pos_raw
    else:
        # AUTO: đầu đối diện tủ lạnh (nếu không có tủ lạnh thì đầu phải)
        pantry_side = "RIGHT" if (not has_fridge or fridge_pos == "LEFT") else "LEFT"

    usable_base_w = _round_mm(total_width - fridge_w - pantry_w - oven_tower_w)

    results: Dict[str, CabinetSpec] = {}
    for variant, wide_mode in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        base_mods = _plan_kitchen_base(
            total_width=usable_base_w,
            features=features,
            locked_widths=locked,
            wide_mode=wide_mode,
            segment_id=seg_id,
            brand=brand,
            custom_items=custom_items,
            base_dir=base_dir,
            oven_width=oven_width,
            oven_height=oven_height,
        )
        upper_mods = _build_aligned_upper_modules(
            base_modules=base_mods,
            total_width=usable_base_w,
            segment_id=seg_id,
            brand=brand,
            wide_mode=wide_mode,
            custom_items=custom_items,
            base_dir=base_dir,
        )
        leading_tall: List[ModuleSpec] = []
        trailing_tall: List[ModuleSpec] = []

        fr_mod: Optional[ModuleSpec] = None
        if has_fridge:
            fr_mod = _make_fridge_module(
                mod_id="T_FRIDGE_1",
                segment_id=seg_id,
                width=fridge_w,
                brand=brand,
                custom_items=custom_items,
                base_dir=base_dir,
                fridge_height=fridge_height,
                fridge_depth=fridge_depth,
                fridge_is_cavity=fridge_is_cavity,
            )
        pantry_mod: Optional[ModuleSpec] = None
        if has_pantry:
            pantry_mod = _make_pantry_module(
                mod_id="T_TALL_PANTRY_1",
                segment_id=seg_id,
                width=pantry_w,
                brand=brand,
                custom_items=custom_items,
                base_dir=base_dir,
                pantry_depth=pantry_depth,
                pantry_door_style=pantry_door_style,
                pantry_interior=pantry_interior,
            )
        oven_t_mod: Optional[ModuleSpec] = None
        if has_oven_tower:
            oven_t_mod = ModuleSpec(
                id="T_OVEN_TOWER_1",
                segment_id=seg_id,
                tier="TALL",
                role="OVEN_TOWER",
                width=_round_mm(oven_tower_w),
                door_count=1,
            )
            _attach_catalog_code(oven_t_mod, brand=brand, custom_items=custom_items, base_dir=base_dir)

        # Thứ tự đầu trái: [FRIDGE ngoài cùng] -> [TALL_PANTRY kề trong]
        if fr_mod is not None and fridge_pos == "LEFT":
            leading_tall.append(fr_mod)
        if pantry_mod is not None and pantry_side == "LEFT":
            leading_tall.append(pantry_mod)

        # Thứ tự đầu phải: [OVEN_TOWER?] -> [TALL_PANTRY kề trong] -> [FRIDGE ngoài cùng]
        if oven_t_mod is not None:
            trailing_tall.append(oven_t_mod)
        if pantry_mod is not None and pantry_side == "RIGHT":
            trailing_tall.append(pantry_mod)
        if fr_mod is not None and fridge_pos == "RIGHT":
            trailing_tall.append(fr_mod)

        base_mods = leading_tall + base_mods + trailing_tall
        results[variant] = CabinetSpec(
            moc_cabinet_id=f"KITCHEN_{variant}_{int(round(total_width))}",
            cabinet_type="kitchen",
            room_name="Phòng Bếp",
            ceiling_height=float(height),
            placement=PlacementSpec(
                shape="I_SHAPE",
                wall_polyline=[(0.0, 0.0), (float(total_width), 0.0)],
                segments=[
                    SegmentSpec(
                        id=seg_id,
                        length=float(total_width),
                        base_depth=float(base_depth),
                        upper_depth=float(upper_depth),
                    )
                ],
            ),
            overrides=CabinetOverrides(
                counter_height=counter_h,
                upper_ceiling_depth=upper_ceiling_depth,
                kitchen_handle_mode="HANDLES" if str(kitchen_handle_mode).upper() == "HANDLES" else "HANDLELESS",
                include_3d_appliances=bool(include_3d_appliances),
            ),
            modules=base_mods + upper_mods,
        )
    return results


# ---------------------------------------------------------------------------
# 2. Tủ Áo — Chia đều cánh 400–480mm, thẳng mạch đứng 100%
# ---------------------------------------------------------------------------

def _choose_wardrobe_door_count(total_width: float, prefer_even: bool = False) -> int:
    """Chọn số cánh N sao cho bề rộng mỗi cánh nằm trong dải đẹp 400–480mm."""
    min_n = max(1, int(total_width // MAX_WARDROBE_DOOR_W))
    max_n = max(min_n, int(total_width // MIN_WARDROBE_DOOR_W) + 1)
    candidates: List[int] = []
    for n in range(min_n, max_n + 1):
        dw = total_width / n
        if MIN_WARDROBE_DOOR_W - 1e-6 <= dw <= MAX_WARDROBE_DOOR_W + 1e-6:
            candidates.append(n)
    if not candidates:
        return max(1, int(round(total_width / IDEAL_WARDROBE_DOOR_W)))
    if prefer_even:
        even_cands = [n for n in candidates if n % 2 == 0]
        if even_cands:
            even_cands.sort(key=lambda n: abs(total_width / n - IDEAL_WARDROBE_DOOR_W))
            return even_cands[0]
    candidates.sort(key=lambda n: abs(total_width / n - IDEAL_WARDROBE_DOOR_W))
    return candidates[0]


WARDROBE_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("STD_3BAY", "3 khoang tiêu chuẩn (Treo dài + Treo 2 tầng + Đợt)"),
    ("GLASS_3BAY", "3 khoang + 1 khoang cánh kính"),
    ("MASTER_4BAY", "4 khoang Master (2 treo + 1 đợt + 1 cánh kính)"),
    ("SLIDING_2BAY", "2 khoang cánh lùa hiện đại"),
    ("OUTER_DRW_3BAY", "3 khoang + Ngăn kéo ngoài"),
    ("SHOWROOM_4BAY", "Mẫu phòng ngủ: Hộc hở trái + 2 khoang gỗ/kính + Bo cong phải"),
)


def _rebuild_wardrobe_upper_modules(spec: CabinetSpec) -> None:
    """Đồng bộ lại dải khoang UPPER Tủ Áo thẳng mạch với dải BASE (nếu wardrobe_full_height=True)."""
    if spec.cabinet_type != "wardrobe":
        return
    if not getattr(spec.overrides, "wardrobe_full_height", True):
        spec.modules = [m for m in spec.modules if m.tier != "UPPER"]
        return
    base_mods = [m for m in spec.modules if m.tier in ("BASE", "FULL")]
    existing_upper_by_align = {
        m.align_to_module_id: m for m in spec.modules if m.tier == "UPPER" and m.align_to_module_id
    }
    new_uppers: List[ModuleSpec] = []
    for idx, bm in enumerate(base_mods, start=1):
        role_u = str(bm.role or "").strip().upper()
        old_u = existing_upper_by_align.get(bm.id)
        if role_u in {"END_CURVED_SHELF", "ROUNDED_END_SHELF"}:
            u_role = "END_CURVED_SHELF"
            u_dc = 0
        elif role_u == "OPEN_SHELF":
            u_role = "OPEN_SHELF"
            u_dc = 1 if bm.width < 550.0 else 2
        else:
            u_role = "UPPER_STORAGE"
            u_dc = bm.door_count if bm.door_count is not None else (2 if bm.width >= 550.0 else 1)
        new_uppers.append(
            ModuleSpec(
                id=old_u.id if old_u is not None else f"W_UPPER_{idx}",
                segment_id=bm.segment_id,
                tier="UPPER",
                role=u_role,
                width=float(bm.width),
                door_count=u_dc,
                align_to_module_id=bm.id,
                module_overrides=dict(bm.module_overrides) if u_role == "END_CURVED_SHELF" else {},
            )
        )
    spec.modules = base_mods + new_uppers


def flip_wardrobe_spec(spec: CabinetSpec) -> CabinetSpec:
    """Đảo vế Trái ↔ Phải toàn bộ dải khoang Tủ Áo (kèm nẹp tường & hướng bo cong đầu hồi)."""
    new_spec = copy.deepcopy(spec)
    base_mods = [m for m in new_spec.modules if m.tier in ("BASE", "FULL")]
    base_mods.reverse()
    for m in base_mods:
        ov = dict(m.module_overrides or {})
        cs = str(ov.get("curved_side") or "").strip().upper()
        if cs == "LEFT":
            ov["curved_side"] = "RIGHT"
        elif cs == "RIGHT":
            ov["curved_side"] = "LEFT"
        m.module_overrides = ov
    lwf = float(new_spec.overrides.left_wall_filler or 0.0)
    rwf = float(new_spec.overrides.right_wall_filler or 0.0)
    new_spec.overrides.left_wall_filler = rwf
    new_spec.overrides.right_wall_filler = lwf
    es = str(new_spec.overrides.wardrobe_end_shelf_side or "NONE").strip().upper()
    if es == "LEFT":
        new_spec.overrides.wardrobe_end_shelf_side = "RIGHT"
    elif es == "RIGHT":
        new_spec.overrides.wardrobe_end_shelf_side = "LEFT"
    new_spec.modules = base_mods + [m for m in new_spec.modules if m.tier == "UPPER"]
    _rebuild_wardrobe_upper_modules(new_spec)
    return new_spec


def _build_wardrobe_preset_spec(
    preset_id: str,
    total_width: float,
    depth: float,
    height: float,
    brand: str,
    base_dir: Optional[Path],
    wardrobe_door_style: str = "WOOD_HINGED",
    wardrobe_led_mode: str = "HORIZONTAL",
    wardrobe_lower_handle_mode: str = "HANDLE",
    wardrobe_full_height: bool = True,
    wardrobe_upper_door_style: str = "BEVELED_45",
    wardrobe_rounded_style: str = "CUTOUT_MID",
    wardrobe_rounded_radius: float = 120.0,
    wardrobe_rounded_lower_height: float = 850.0,
    wardrobe_rounded_lower_mode: str = "HINGED_BEVELED",
    wardrobe_end_shelf_levels: int = 5,
    left_wall_filler: float = 0.0,
    right_wall_filler: float = 0.0,
) -> CabinetSpec:
    """Dựng CabinetSpec Tủ Áo theo 1 trong 6 Preset mẫu chuẩn từ 3ds Max."""
    pid = str(preset_id or "STD_3BAY").strip().upper()
    seg_id = "SEG_1"
    lwf = max(0.0, float(left_wall_filler or 0.0))
    rwf = max(0.0, float(right_wall_filler or 0.0))
    usable_w = max(800.0, float(total_width) - lwf - rwf)

    door_type: str = "SLIDING" if pid == "SLIDING_2BAY" else "HINGED"
    eff_depth = max(650.0, float(depth)) if door_type == "SLIDING" else float(depth)
    glass_style = wardrobe_door_style if wardrobe_door_style in {"GLASS_ALUMINUM_20", "GLASS_FRAME_80"} else "GLASS_ALUMINUM_20"

    base_mods: List[ModuleSpec] = []
    end_side = "NONE"
    end_w = 350.0

    def _split_w(weights: List[float]) -> List[float]:
        tw = sum(weights) or 1.0
        out: List[float] = []
        acc = 0.0
        for i, wt in enumerate(weights):
            if i == len(weights) - 1:
                out.append(_round_mm(usable_w - acc))
            else:
                val = _round_mm(usable_w * wt / tw)
                out.append(val)
                acc += val
        return out

    if pid == "SLIDING_2BAY":
        n_bays = 3 if usable_w >= 2600.0 else 2
        ws = _split_w([1.0] * n_bays)
        roles = ["HANGING_LONG", "HANGING_DOUBLE", "FOLDING"][:n_bays]
        for idx, (w, rl) in enumerate(zip(ws, roles), start=1):
            base_mods.append(
                ModuleSpec(
                    id=f"W_BASE_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=rl,
                    width=w,
                    door_count=1,
                    inner_drawers=2 if rl in {"HANGING_DOUBLE", "FOLDING"} else 0,
                    module_overrides={"door_type": "SLIDING"},
                )
            )
    elif pid == "GLASS_3BAY":
        ws = _split_w([1.0, 1.0, 1.0])
        cfg = [
            ("HANGING_LONG", None, 0, 0),
            ("HANGING_LONG", "CANH_KINH", 2, 0),
            ("FOLDING", None, 2, 0),
        ]
        for idx, (w, (rl, dm, idrw, odrw)) in enumerate(zip(ws, cfg), start=1):
            ov = {"door_style": glass_style} if dm == "CANH_KINH" else {}
            base_mods.append(
                ModuleSpec(
                    id=f"W_BASE_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=rl,
                    width=w,
                    door_count=2 if w >= 550.0 else 1,
                    door_material=dm,
                    inner_drawers=idrw,
                    drawer_count=odrw,
                    module_overrides=ov,
                )
            )
    elif pid == "MASTER_4BAY":
        ws = _split_w([1.0, 1.0, 1.0, 1.0])
        cfg = [
            ("HANGING_LONG", None, 0, 0),
            ("HANGING_DOUBLE", None, 2, 0),
            ("FOLDING", None, 2, 0),
            ("HANGING_LONG", "CANH_KINH", 2, 0),
        ]
        for idx, (w, (rl, dm, idrw, odrw)) in enumerate(zip(ws, cfg), start=1):
            ov = {"door_style": glass_style} if dm == "CANH_KINH" else {}
            base_mods.append(
                ModuleSpec(
                    id=f"W_BASE_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=rl,
                    width=w,
                    door_count=2 if w >= 550.0 else 1,
                    door_material=dm,
                    inner_drawers=idrw,
                    drawer_count=odrw,
                    module_overrides=ov,
                )
            )
    elif pid == "OUTER_DRW_3BAY":
        ws = _split_w([1.0, 1.0, 1.0])
        cfg = [
            ("HANGING_LONG", None, 0, 0),
            ("HANGING_DOUBLE", None, 0, 3),
            ("FOLDING", None, 0, 2),
        ]
        for idx, (w, (rl, dm, idrw, odrw)) in enumerate(zip(ws, cfg), start=1):
            base_mods.append(
                ModuleSpec(
                    id=f"W_BASE_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=rl,
                    width=w,
                    door_count=2 if w >= 550.0 else 1,
                    door_material=dm,
                    inner_drawers=idrw,
                    drawer_count=odrw,
                )
            )
    elif pid == "SHOWROOM_4BAY":
        left_open_w = _round_mm(min(400.0, max(300.0, usable_w * 0.15)))
        right_curv_w = _round_mm(min(350.0, max(280.0, usable_w * 0.14)))
        mid_w = max(800.0, usable_w - left_open_w - right_curv_w)
        # Chia đều 50/50 tuyệt đối để 4 cánh (2 gỗ + 2 kính) bằng nhau tăm tắp (0mm lệch)
        m1_w = _round_mm(mid_w * 0.5)
        m2_w = _round_mm(mid_w - m1_w)
        end_side = "RIGHT"
        end_w = right_curv_w
        base_mods = [
            ModuleSpec(
                id="W_BASE_OPEN_L",
                segment_id=seg_id,
                tier="BASE",
                role="OPEN_SHELF",
                width=left_open_w,
                door_count=0,
                module_overrides={"levels": wardrobe_end_shelf_levels},
            ),
            ModuleSpec(
                id="W_BASE_1",
                segment_id=seg_id,
                tier="BASE",
                role="HANGING_LONG",
                width=m1_w,
                door_count=2 if m1_w >= 550.0 else 1,
                inner_drawers=0,
            ),
            ModuleSpec(
                id="W_BASE_2",
                segment_id=seg_id,
                tier="BASE",
                role="HANGING_LONG",
                width=m2_w,
                door_count=2 if m2_w >= 550.0 else 1,
                door_material="CANH_KINH",
                inner_drawers=2,
                module_overrides={"door_style": glass_style},
            ),
            ModuleSpec(
                id="W_BASE_END_R",
                segment_id=seg_id,
                tier="BASE",
                role="END_CURVED_SHELF",
                width=right_curv_w,
                door_count=0,
                module_overrides={
                    "levels": wardrobe_end_shelf_levels,
                    "curved_side": "RIGHT",
                    "rounded_style": wardrobe_rounded_style,
                    "rounded_radius": float(wardrobe_rounded_radius),
                    "rounded_lower_height": float(wardrobe_rounded_lower_height),
                    "rounded_lower_mode": wardrobe_rounded_lower_mode,
                },
            ),
        ]
    else:
        ws = _split_w([1.0, 1.0, 1.0])
        cfg = [
            ("HANGING_LONG", None, 0, 0),
            ("HANGING_DOUBLE", None, 2, 0),
            ("FOLDING", None, 2, 0),
        ]
        for idx, (w, (rl, dm, idrw, odrw)) in enumerate(zip(ws, cfg), start=1):
            base_mods.append(
                ModuleSpec(
                    id=f"W_BASE_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=rl,
                    width=w,
                    door_count=2 if w >= 550.0 else 1,
                    door_material=dm,
                    inner_drawers=idrw,
                    drawer_count=odrw,
                )
            )

    spec = CabinetSpec(
        moc_cabinet_id=f"WARDROBE_{pid}_{int(round(total_width))}",
        cabinet_type="wardrobe",
        room_name="Phòng Ngủ",
        ceiling_height=float(height),
        placement=PlacementSpec(
            shape="I_SHAPE",
            wall_polyline=[(0.0, 0.0), (float(total_width), 0.0)],
            segments=[
                SegmentSpec(
                    id=seg_id,
                    length=float(total_width),
                    base_depth=eff_depth,
                    upper_depth=eff_depth,
                )
            ],
        ),
        overrides=CabinetOverrides(
            total_height=float(height),
            door_type=door_type,  # type: ignore[arg-type]
            wardrobe_door_style=wardrobe_door_style,  # type: ignore[arg-type]
            wardrobe_led_mode=wardrobe_led_mode,  # type: ignore[arg-type]
            wardrobe_end_shelf_side=end_side,  # type: ignore[arg-type]
            wardrobe_end_shelf_width=end_w,
            wardrobe_end_shelf_levels=wardrobe_end_shelf_levels,
            wardrobe_lower_handle_mode=wardrobe_lower_handle_mode,  # type: ignore[arg-type]
            wardrobe_full_height=bool(wardrobe_full_height),
            wardrobe_upper_door_style=wardrobe_upper_door_style,  # type: ignore[arg-type]
            wardrobe_rounded_style=wardrobe_rounded_style,  # type: ignore[arg-type]
            wardrobe_rounded_radius=float(wardrobe_rounded_radius),
            wardrobe_rounded_lower_height=float(wardrobe_rounded_lower_height),
            wardrobe_rounded_lower_mode=wardrobe_rounded_lower_mode,  # type: ignore[arg-type]
            left_wall_filler=lwf,
            right_wall_filler=rwf,
        ),
        modules=base_mods,
    )
    _rebuild_wardrobe_upper_modules(spec)
    return spec


def build_wardrobe_quick_combo(
    total_width: float,
    depth: float = 600.0,
    height: float = 2700.0,
    door_type: str = "HINGED",
    left_end_type: str = "NONE",
    left_end_width: float = 350.0,
    center_bays: int = 3,
    glass_count: int = 0,
    right_end_type: str = "NONE",
    right_end_width: float = 350.0,
    wardrobe_door_style: str = "WOOD_HINGED",
    wardrobe_led_mode: str = "HORIZONTAL",
    wardrobe_lower_handle_mode: str = "HANDLE",
    wardrobe_full_height: bool = True,
    wardrobe_upper_door_style: str = "BEVELED_45",
    wardrobe_rounded_style: str = "CUTOUT_MID",
    wardrobe_rounded_radius: float = 120.0,
    wardrobe_rounded_lower_height: float = 850.0,
    wardrobe_rounded_lower_mode: str = "HINGED_BEVELED",
    wardrobe_end_shelf_levels: int = 5,
    left_wall_filler: float = 0.0,
    right_wall_filler: float = 0.0,
    room_name: str = "Phòng Ngủ",
) -> CabinetSpec:
    """Tạo tổ hợp nhanh 1 dòng giống 3ds Max: Đầu trái + Giữa (N khoang, K kính) + Đầu phải."""
    seg_id = "SEG_1"
    lwf = max(0.0, float(left_wall_filler or 0.0))
    rwf = max(0.0, float(right_wall_filler or 0.0))
    dt = "SLIDING" if str(door_type or "HINGED").strip().upper() == "SLIDING" else "HINGED"
    eff_depth = max(650.0, float(depth)) if dt == "SLIDING" else float(depth)

    l_type = str(left_end_type or "NONE").strip().upper()
    r_type = str(right_end_type or "NONE").strip().upper()
    lw = _round_mm(max(200.0, min(500.0, float(left_end_width or 350.0)))) if l_type != "NONE" else 0.0
    rw = _round_mm(max(200.0, min(500.0, float(right_end_width or 350.0)))) if r_type != "NONE" else 0.0

    usable_w = max(800.0, float(total_width) - lwf - rwf)
    main_w = max(450.0, usable_w - lw - rw)
    n_bays = max(1, min(8, int(center_bays or 2)))
    n_glass = max(0, min(n_bays, int(glass_count or 0)))
    glass_style = wardrobe_door_style if wardrobe_door_style in {"GLASS_ALUMINUM_20", "GLASS_FRAME_80"} else "GLASS_ALUMINUM_20"

    base_mods: List[ModuleSpec] = []
    if l_type in {"OPEN_SHELF", "END_CURVED_SHELF"} and lw > 0.0:
        ov_l: Dict[str, Any] = {"levels": wardrobe_end_shelf_levels}
        if l_type == "END_CURVED_SHELF":
            ov_l.update(
                {
                    "curved_side": "LEFT",
                    "rounded_style": wardrobe_rounded_style,
                    "rounded_radius": float(wardrobe_rounded_radius),
                    "rounded_lower_height": float(wardrobe_rounded_lower_height),
                    "rounded_lower_mode": wardrobe_rounded_lower_mode,
                }
            )
        base_mods.append(
            ModuleSpec(
                id="W_BASE_END_L",
                segment_id=seg_id,
                tier="BASE",
                role=l_type,
                width=lw,
                door_count=0,
                module_overrides=ov_l,
            )
        )

    roles_cycle = ["HANGING_LONG", "HANGING_DOUBLE", "FOLDING", "HANGING_LONG", "FOLDING", "HANGING_DOUBLE"]
    acc = 0.0
    for idx in range(1, n_bays + 1):
        bw = _round_mm(main_w - acc) if idx == n_bays else _round_mm(main_w / n_bays)
        acc += bw
        rl = roles_cycle[(idx - 1) % len(roles_cycle)]
        is_glass = idx > (n_bays - n_glass)
        ov: Dict[str, Any] = {}
        if dt == "SLIDING":
            ov["door_type"] = "SLIDING"
        if is_glass:
            ov["door_style"] = glass_style
        base_mods.append(
            ModuleSpec(
                id=f"W_BASE_{idx}",
                segment_id=seg_id,
                tier="BASE",
                role=rl,
                width=bw,
                door_count=1 if dt == "SLIDING" else (2 if bw >= 550.0 else 1),
                door_material="CANH_KINH" if is_glass else None,
                inner_drawers=2 if rl in {"HANGING_DOUBLE", "FOLDING"} and bw >= 450.0 else 0,
                module_overrides=ov,
            )
        )

    if r_type in {"OPEN_SHELF", "END_CURVED_SHELF"} and rw > 0.0:
        ov_r: Dict[str, Any] = {"levels": wardrobe_end_shelf_levels}
        if r_type == "END_CURVED_SHELF":
            ov_r.update(
                {
                    "curved_side": "RIGHT",
                    "rounded_style": wardrobe_rounded_style,
                    "rounded_radius": float(wardrobe_rounded_radius),
                    "rounded_lower_height": float(wardrobe_rounded_lower_height),
                    "rounded_lower_mode": wardrobe_rounded_lower_mode,
                }
            )
        base_mods.append(
            ModuleSpec(
                id="W_BASE_END_R",
                segment_id=seg_id,
                tier="BASE",
                role=r_type,
                width=rw,
                door_count=0,
                module_overrides=ov_r,
            )
        )

    if l_type == "END_CURVED_SHELF" and r_type == "END_CURVED_SHELF":
        end_side = "BOTH"
    elif l_type == "END_CURVED_SHELF":
        end_side = "LEFT"
    elif r_type == "END_CURVED_SHELF":
        end_side = "RIGHT"
    else:
        end_side = "NONE"

    spec = CabinetSpec(
        moc_cabinet_id=f"WARDROBE_COMBO_{int(round(total_width))}",
        cabinet_type="wardrobe",
        room_name=room_name or "Phòng Ngủ",
        ceiling_height=float(height),
        placement=PlacementSpec(
            shape="I_SHAPE",
            wall_polyline=[(0.0, 0.0), (float(total_width), 0.0)],
            segments=[
                SegmentSpec(
                    id=seg_id,
                    length=float(total_width),
                    base_depth=eff_depth,
                    upper_depth=eff_depth,
                )
            ],
        ),
        overrides=CabinetOverrides(
            total_height=float(height),
            door_type=dt,  # type: ignore[arg-type]
            wardrobe_door_style=wardrobe_door_style,  # type: ignore[arg-type]
            wardrobe_led_mode=wardrobe_led_mode,  # type: ignore[arg-type]
            wardrobe_end_shelf_side=end_side,  # type: ignore[arg-type]
            wardrobe_end_shelf_width=max(200.0, lw or rw or 350.0),
            wardrobe_end_shelf_levels=wardrobe_end_shelf_levels,
            wardrobe_lower_handle_mode=wardrobe_lower_handle_mode,  # type: ignore[arg-type]
            wardrobe_full_height=bool(wardrobe_full_height),
            wardrobe_upper_door_style=wardrobe_upper_door_style,  # type: ignore[arg-type]
            wardrobe_rounded_style=wardrobe_rounded_style,  # type: ignore[arg-type]
            wardrobe_rounded_radius=float(wardrobe_rounded_radius),
            wardrobe_rounded_lower_height=float(wardrobe_rounded_lower_height),
            wardrobe_rounded_lower_mode=wardrobe_rounded_lower_mode,  # type: ignore[arg-type]
            left_wall_filler=lwf,
            right_wall_filler=rwf,
        ),
        modules=base_mods,
    )
    _rebuild_wardrobe_upper_modules(spec)
    return spec


def _solve_wardrobe(
    total_width: float,
    depth: float,
    height: float,
    brand: str,
    required_features: Optional[List[str]],
    custom_items: Optional[Dict[str, str]],
    base_dir: Optional[Path],
    wardrobe_door_style: str = "WOOD_HINGED",
    wardrobe_led_mode: str = "HORIZONTAL",
    wardrobe_end_shelf_side: str = "NONE",
    wardrobe_end_shelf_width: float = 350.0,
    wardrobe_end_shelf_levels: int = 5,
    wardrobe_lower_handle_mode: str = "HANDLE",
    wardrobe_door_type: str = "HINGED",
    wardrobe_full_height: bool = True,
    wardrobe_upper_door_style: str = "BEVELED_45",
    wardrobe_rounded_style: str = "OPEN_CURVED",
    wardrobe_rounded_radius: float = 120.0,
    wardrobe_rounded_lower_height: float = 850.0,
    wardrobe_rounded_lower_mode: str = "HINGED_BEVELED",
    left_wall_filler: float = 0.0,
    right_wall_filler: float = 0.0,
    wardrobe_preset: Optional[str] = None,
) -> Dict[str, CabinetSpec]:
    feat_set = {f.strip().upper() for f in (required_features or [])}
    seg_id = "SEG_1"
    results: Dict[str, CabinetSpec] = {}

    door_style = str(wardrobe_door_style or "WOOD_HINGED").strip().upper()
    if door_style == "WOOD_HINGED" and "GLASS_DOOR" in feat_set:
        door_style = "GLASS_ALUMINUM_20"
    if door_style not in {"WOOD_HINGED", "GLASS_ALUMINUM_20", "GLASS_FRAME_80"}:
        door_style = "WOOD_HINGED"

    door_type_u = str(wardrobe_door_type or "HINGED").strip().upper()
    if door_type_u not in {"HINGED", "SLIDING"}:
        door_type_u = "HINGED"
    eff_depth = max(650.0, float(depth)) if door_type_u == "SLIDING" else float(depth)

    rounded_style_u = str(wardrobe_rounded_style or "OPEN_CURVED").strip().upper()
    if rounded_style_u not in {"OPEN_CURVED", "SOLID_FULL", "CUTOUT_MID"}:
        rounded_style_u = "OPEN_CURVED"
    rounded_lower_mode_u = str(wardrobe_rounded_lower_mode or "HINGED_BEVELED").strip().upper()
    if rounded_lower_mode_u not in {"HINGED_BEVELED", "DRAWERS_3"}:
        rounded_lower_mode_u = "HINGED_BEVELED"
    upper_door_style_u = str(wardrobe_upper_door_style or "BEVELED_45").strip().upper()
    if upper_door_style_u not in {"BEVELED_45", "HANDLE"}:
        upper_door_style_u = "BEVELED_45"
    rounded_r = max(30.0, min(300.0, float(wardrobe_rounded_radius or 120.0)))
    rounded_lh = max(400.0, min(1400.0, float(wardrobe_rounded_lower_height or 850.0)))
    lwf = max(0.0, float(left_wall_filler or 0.0))
    rwf = max(0.0, float(right_wall_filler or 0.0))

    led_mode = str(wardrobe_led_mode or "HORIZONTAL").strip().upper()
    if led_mode not in {"NONE", "HORIZONTAL", "VERTICAL", "BOTH"}:
        led_mode = "HORIZONTAL"
    handle_mode = str(wardrobe_lower_handle_mode or "HANDLE").strip().upper()
    if handle_mode not in {"HANDLE", "BEVELED_45"}:
        handle_mode = "HANDLE"
    shelf_levels = max(3, min(7, int(wardrobe_end_shelf_levels or 5)))

    if wardrobe_preset:
        preset_spec = _build_wardrobe_preset_spec(
            preset_id=wardrobe_preset,
            total_width=total_width,
            depth=eff_depth,
            height=height,
            brand=brand,
            base_dir=base_dir,
            wardrobe_door_style=door_style,
            wardrobe_led_mode=led_mode,
            wardrobe_lower_handle_mode=handle_mode,
            wardrobe_full_height=wardrobe_full_height,
            wardrobe_upper_door_style=upper_door_style_u,
            wardrobe_rounded_style=rounded_style_u,
            wardrobe_rounded_radius=rounded_r,
            wardrobe_rounded_lower_height=rounded_lh,
            wardrobe_rounded_lower_mode=rounded_lower_mode_u,
            wardrobe_end_shelf_levels=shelf_levels,
            left_wall_filler=lwf,
            right_wall_filler=rwf,
        )
        alt_spec = flip_wardrobe_spec(preset_spec)
        alt_spec.moc_cabinet_id = f"{preset_spec.moc_cabinet_id}_FLIP"
        return {"PA1_BALANCED": preset_spec, "PA2_WIDE_BAYS": alt_spec}

    end_side = str(wardrobe_end_shelf_side or "NONE").strip().upper()
    if end_side == "NONE" and "END_CURVED_SHELF" in feat_set:
        end_side = "RIGHT"
    if end_side not in {"NONE", "LEFT", "RIGHT", "BOTH"}:
        end_side = "NONE"

    usable_w = max(800.0, float(total_width) - lwf - rwf)
    shelf_w = _round_mm(max(200.0, min(500.0, float(wardrobe_end_shelf_width or 350.0))))
    has_left_shelf = end_side in {"LEFT", "BOTH"} and usable_w >= shelf_w + 800.0
    has_right_shelf = end_side in {"RIGHT", "BOTH"} and usable_w >= (2 * shelf_w if has_left_shelf else shelf_w) + 800.0
    main_w = usable_w - (shelf_w if has_left_shelf else 0.0) - (shelf_w if has_right_shelf else 0.0)

    for variant, prefer_even in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        if door_type_u == "SLIDING":
            n_bays = 3 if (main_w >= 2400.0 and not prefer_even) else (2 if main_w < 2600.0 else 3)
            bay_doors = [1] * n_bays
            door_w = main_w / n_bays
        else:
            n_doors = _choose_wardrobe_door_count(main_w, prefer_even=prefer_even)
            door_w = main_w / n_doors
            bay_doors = []
            rem_d = n_doors
            while rem_d >= 2:
                bay_doors.append(2)
                rem_d -= 2
            if rem_d == 1:
                bay_doors.append(1)

        base_mods: List[ModuleSpec] = []
        upper_mods: List[ModuleSpec] = []

        if has_left_shelf:
            curved_ov_l = {
                "levels": shelf_levels,
                "curved_side": "LEFT",
                "rounded_style": rounded_style_u,
                "rounded_radius": rounded_r,
                "rounded_lower_height": rounded_lh,
                "rounded_lower_mode": rounded_lower_mode_u,
            }
            base_mods.append(
                ModuleSpec(
                    id="W_BASE_END_L",
                    segment_id=seg_id,
                    tier="BASE",
                    role="END_CURVED_SHELF",
                    width=shelf_w,
                    door_count=0,
                    module_overrides=curved_ov_l,
                )
            )
            if wardrobe_full_height:
                upper_mods.append(
                    ModuleSpec(
                        id="W_UPPER_END_L",
                        segment_id=seg_id,
                        tier="UPPER",
                        role="END_CURVED_SHELF",
                        width=shelf_w,
                        door_count=0,
                        align_to_module_id="W_BASE_END_L",
                        module_overrides=dict(curved_ov_l),
                    )
                )

        acc_w = 0.0
        for idx, dc in enumerate(bay_doors, start=1):
            w = _round_mm(main_w - acc_w) if idx == len(bay_doors) else _round_mm(dc * door_w)
            acc_w += w

            if idx == 1:
                role = "HANGING_LONG"
                inner_drw = 0
            elif idx == 2:
                role = "TROUSER_RACK" if "TROUSER_RACK" in feat_set else "HANGING_DOUBLE"
                inner_drw = 0 if role == "TROUSER_RACK" else 2
            elif dc == 1 or idx == len(bay_doors):
                role = "FOLDING"
                inner_drw = 2 if w >= 450.0 else 0
            else:
                role = "HANGING_LONG"
                inner_drw = 0

            hw_code: Optional[str] = None
            if "TROUSER_RACK" in feat_set and idx == 2:
                item = find_best_item("TROUSER_RACK", cabinet_w=w, brand=brand, base_dir=base_dir)
                if item is not None:
                    hw_code = item.code

            mod_ov_i: Dict[str, Any] = {}
            if door_type_u == "SLIDING":
                mod_ov_i["door_type"] = "SLIDING"

            base_mods.append(
                ModuleSpec(
                    id=f"W_BASE_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=role,
                    width=w,
                    door_count=dc,
                    inner_drawers=inner_drw,
                    hardware_code=hw_code,
                    door_material="CANH_KINH" if door_style != "WOOD_HINGED" else None,
                    module_overrides=mod_ov_i,
                )
            )
            if wardrobe_full_height:
                upper_mods.append(
                    ModuleSpec(
                        id=f"W_UPPER_{idx}",
                        segment_id=seg_id,
                        tier="UPPER",
                        role="UPPER_STORAGE",
                        width=w,
                        door_count=dc,
                        align_to_module_id=f"W_BASE_{idx}",
                    )
                )

        if has_right_shelf:
            curved_ov_r = {
                "levels": shelf_levels,
                "curved_side": "RIGHT",
                "rounded_style": rounded_style_u,
                "rounded_radius": rounded_r,
                "rounded_lower_height": rounded_lh,
                "rounded_lower_mode": rounded_lower_mode_u,
            }
            base_mods.append(
                ModuleSpec(
                    id="W_BASE_END_R",
                    segment_id=seg_id,
                    tier="BASE",
                    role="END_CURVED_SHELF",
                    width=shelf_w,
                    door_count=0,
                    module_overrides=curved_ov_r,
                )
            )
            if wardrobe_full_height:
                upper_mods.append(
                    ModuleSpec(
                        id="W_UPPER_END_R",
                        segment_id=seg_id,
                        tier="UPPER",
                        role="END_CURVED_SHELF",
                        width=shelf_w,
                        door_count=0,
                        align_to_module_id="W_BASE_END_R",
                        module_overrides=dict(curved_ov_r),
                    )
                )

        results[variant] = CabinetSpec(
            moc_cabinet_id=f"WARDROBE_{variant}_{int(round(total_width))}",
            cabinet_type="wardrobe",
            room_name="Phòng Ngủ",
            ceiling_height=float(height),
            placement=PlacementSpec(
                shape="I_SHAPE",
                wall_polyline=[(0.0, 0.0), (float(total_width), 0.0)],
                segments=[
                    SegmentSpec(
                        id=seg_id,
                        length=float(total_width),
                        base_depth=eff_depth,
                        upper_depth=eff_depth,
                    )
                ],
            ),
            overrides=CabinetOverrides(
                total_height=float(height),
                door_type=door_type_u,  # type: ignore[arg-type]
                wardrobe_door_style=door_style,  # type: ignore[arg-type]
                wardrobe_led_mode=led_mode,  # type: ignore[arg-type]
                wardrobe_end_shelf_side=end_side,  # type: ignore[arg-type]
                wardrobe_end_shelf_width=shelf_w,
                wardrobe_end_shelf_levels=shelf_levels,
                wardrobe_lower_handle_mode=handle_mode,  # type: ignore[arg-type]
                wardrobe_full_height=bool(wardrobe_full_height),
                wardrobe_upper_door_style=upper_door_style_u,  # type: ignore[arg-type]
                wardrobe_rounded_style=rounded_style_u,  # type: ignore[arg-type]
                wardrobe_rounded_radius=rounded_r,
                wardrobe_rounded_lower_height=rounded_lh,
                wardrobe_rounded_lower_mode=rounded_lower_mode_u,  # type: ignore[arg-type]
                left_wall_filler=lwf,
                right_wall_filler=rwf,
            ),
            modules=base_mods + upper_mods,
        )

    return results


# ---------------------------------------------------------------------------
# 2B. Tủ Bếp chữ L — Tách Chậu & Bếp từ 2 nhánh, nẹp góc + tủ cao
# ---------------------------------------------------------------------------

def _plan_segment_base_generic(
    usable_width: float,
    items: List[Tuple[str, float]],
    locked_widths: Dict[str, float],
    segment_id: str,
    brand: str,
    id_prefix: str,
    wide_mode: bool,
    custom_items: Optional[Dict[str, str]] = None,
    base_dir: Optional[Path] = None,
    oven_height: Optional[float] = None,
    corner_blind_w: float = 0.0,
) -> List[ModuleSpec]:
    """Lấp đầy 1 đoạn bếp dưới từ danh sách (role, width) sao cho tổng == usable_width và không vụn < 200mm."""
    ordered = [(r, float(w)) for r, w in items]
    used = sum(w for _, w in ordered)
    rem = _round_mm(usable_width - used)

    if rem >= MIN_KITCHEN_MODULE_W:
        if not wide_mode and rem > 900.0:
            w1 = _round_mm(rem / 2.0)
            w2 = _round_mm(rem - w1)
            ordered.append(("BASE_STORAGE", w1))
            ordered.append(("BASE_STORAGE", w2))
        else:
            ordered.append(("BASE_STORAGE", rem))
    elif rem > 1e-3:
        # Bù phần dư vụn vào khoang mở khóa ưu tiên cuối cùng (không làm lệch khoang khóa)
        for idx in range(len(ordered) - 1, -1, -1):
            r_name, r_val = ordered[idx]
            if r_name not in locked_widths:
                ordered[idx] = (r_name, _round_mm(r_val + rem))
                break
        else:
            if ordered:
                r_name, r_val = ordered[-1]
                ordered[-1] = (r_name, _round_mm(r_val + rem))
            else:
                ordered.append(("BASE_STORAGE", _round_mm(usable_width)))
    elif rem < -1e-3 and ordered:
        # Co nhẹ khoang mở khóa rộng nhất
        deficit = -rem
        for idx in range(len(ordered) - 1, -1, -1):
            r_name, r_val = ordered[idx]
            if r_name not in locked_widths and r_val - deficit >= MIN_KITCHEN_MODULE_W:
                ordered[idx] = (r_name, _round_mm(r_val - deficit))
                deficit = 0.0
                break
        if deficit > 1e-3:
            r_name, r_val = ordered[-1]
            ordered[-1] = (r_name, _round_mm(max(MIN_KITCHEN_MODULE_W, r_val - deficit)))

    # Khóa chính xác tổng == usable_width
    adj = _round_mm(usable_width - sum(w for _, w in ordered))
    if abs(adj) > 1e-6 and ordered:
        r_name, r_val = ordered[-1]
        ordered[-1] = (r_name, _round_mm(r_val + adj))

    oven_h_val = float(oven_height) if (oven_height is not None and float(oven_height) > 0.0) else 380.0
    mods: List[ModuleSpec] = []
    for idx, (role, w) in enumerate(ordered, start=1):
        w_clean = _round_mm(w)
        ov: Dict[str, Any] = {}
        if role == "OVEN_BASE":
            ov["oven_height"] = oven_h_val
        if role in {"DISHWASHER", "COOKTOP", "POT_DRAWER", "KNIFE_BOARD", "PULLOUT_SPICE", "OVEN_BASE"}:
            d_cnt = 0
        elif role in {"CORNER_BLIND", "CORNER_LAZY_SUSAN", "CORNER_UNIT"} and corner_blind_w > 0.0:
            open_w = max(0.0, w_clean - corner_blind_w)
            d_cnt = 2 if open_w >= 550.0 else 1
        else:
            d_cnt = 2 if w_clean >= 550.0 else 1
        mod = ModuleSpec(
            id=f"{id_prefix}B_{role}_{idx}",
            segment_id=segment_id,
            tier="BASE",
            role=role,
            width=w_clean,
            door_count=d_cnt,
            drawer_count=(
                2
                if role in {"COOKTOP", "POT_DRAWER"}
                else (1 if role in {"KNIFE_BOARD", "PULLOUT_SPICE", "OVEN_BASE"} else 0)
            ),
            module_overrides=ov,
        )
        _attach_catalog_code(mod, brand=brand, custom_items=custom_items, base_dir=base_dir)
        mods.append(mod)
    return mods


def _solve_kitchen_l_shape(
    seg1_width: float,
    seg2_width: float,
    base_depth: float,
    upper_depth: float,
    height: float,
    brand: str,
    required_features: Optional[List[str]],
    locked_widths: Optional[Dict[str, float]],
    custom_items: Optional[Dict[str, str]],
    base_dir: Optional[Path],
    l_direction: str = "RIGHT",
    upper_ceiling_depth: Optional[float] = None,
    kitchen_handle_mode: str = "HANDLELESS",
    include_3d_appliances: bool = True,
    corner_filler_mm: Optional[float] = None,
    fridge_position: str = "LEFT",
    fridge_width: Optional[float] = None,
    fridge_height: Optional[float] = None,
    fridge_depth: Optional[float] = None,
    fridge_is_cavity: bool = False,
    pantry_position: str = "AUTO",
    pantry_width: Optional[float] = None,
    pantry_depth: Optional[float] = None,
    pantry_door_style: str = "SOLID",
    pantry_interior: str = "SHELVES_5",
    oven_placement: str = "BASE",
    oven_width: Optional[float] = None,
    oven_height: Optional[float] = None,
    wardrobe_door_style: str = "WOOD_HINGED",
    wardrobe_led_mode: str = "HORIZONTAL",
    wardrobe_end_shelf_side: str = "NONE",
    wardrobe_end_shelf_width: float = 350.0,
    wardrobe_end_shelf_levels: int = 5,
    wardrobe_lower_handle_mode: str = "HANDLE",
    wardrobe_door_type: str = "HINGED",
    wardrobe_full_height: bool = True,
    wardrobe_upper_door_style: str = "BEVELED_45",
    wardrobe_rounded_style: str = "OPEN_CURVED",
    wardrobe_rounded_radius: float = 120.0,
    wardrobe_rounded_lower_height: float = 850.0,
    wardrobe_rounded_lower_mode: str = "HINGED_BEVELED",
    left_wall_filler: float = 0.0,
    right_wall_filler: float = 0.0,
    wardrobe_preset: Optional[str] = None,
) -> Dict[str, CabinetSpec]:
    """Sinh 2 phương án Tủ Bếp chữ L: tách Chậu rửa (SEG_1) và Bếp từ (SEG_2), chừa nẹp góc + tủ cao."""
    features = list(required_features) if required_features else [
        "SINK",
        "COOKTOP",
        "KNIFE_BOARD",
        "PULLOUT_SPICE",
        "CORNER_LAZY_SUSAN",
    ]
    feat_set = {f.strip().upper() for f in features}
    locked = {k.strip().upper(): float(v) for k, v in (locked_widths or {}).items()}
    dir_u = "LEFT" if str(l_direction or "RIGHT").strip().upper() == "LEFT" else "RIGHT"
    handle_mode = "HANDLES" if str(kitchen_handle_mode).upper() == "HANDLES" else "HANDLELESS"

    has_dw = "DISHWASHER" in feat_set
    has_knife = "KNIFE_BOARD" in feat_set
    has_spice = "PULLOUT_SPICE" in feat_set
    has_rice = "RICE_BIN" in feat_set
    has_trash = "TRASH_BIN" in feat_set
    has_fridge = "FRIDGE" in feat_set
    has_pantry = "TALL_PANTRY" in feat_set
    oven_place = "TOWER" if str(oven_placement or "BASE").strip().upper() == "TOWER" else "BASE"
    has_oven_tower = ("OVEN_TOWER" in feat_set) or (oven_place == "TOWER" and ("OVEN" in feat_set or "OVEN_BASE" in feat_set))
    has_oven_base = ("OVEN_BASE" in feat_set or ("OVEN" in feat_set and oven_place == "BASE")) and not has_oven_tower

    kitchen_std = (load_standards(base_dir=base_dir).get("kitchen") or {})
    counter_h = (
        float(kitchen_std.get("counter_height_dishwasher", 890.0))
        if has_dw
        else float(kitchen_std.get("counter_height", 860.0))
    )
    cf_base = float(
        corner_filler_mm
        if corner_filler_mm is not None
        else kitchen_std.get("corner_filler_base", 25.0)
    )
    # Tủ bếp trên T1 + Tầng kịch trần T2: không dùng nẹp góc (cánh 2 nhánh giao góc sát nhau chừa khe mở 3mm)
    cf_upper = 0.0

    l1 = float(seg1_width)
    l2 = float(seg2_width)
    if l1 < 1600.0 or l2 < 1400.0:
        raise ValueError(
            f"Tủ Bếp chữ L yêu cầu Cạnh 1 >= 1600mm và Cạnh 2 >= 1400mm (nhận L1={l1}, L2={l2})."
        )

    l2_base_usable = _round_mm(l2 - base_depth - cf_base)
    l2_upper_usable = _round_mm(l2 - upper_depth - cf_upper)
    if l2_base_usable < 700.0:
        raise ValueError(
            f"Cạnh 2 ({l2}mm) quá ngắn sau khi trừ góc ({base_depth + cf_base}mm); cần >= 1400mm."
        )

    fridge_pos = "RIGHT" if str(fridge_position or "LEFT").strip().upper() == "RIGHT" else "LEFT"
    board_t = float((load_standards(base_dir=base_dir).get("general") or {}).get("board_thickness", 17.0))
    default_fr_w = _compute_fridge_module_width(
        board_t=board_t,
        fridge_width=fridge_width,
        fridge_is_cavity=fridge_is_cavity,
    )
    fridge_w_std = locked.get("FRIDGE", default_fr_w)
    fridge_on_seg1 = has_fridge and fridge_pos == "LEFT" and (l1 - fridge_w_std) >= 1500.0
    fridge_on_seg2 = has_fridge and not fridge_on_seg1

    pantry_w_std = locked.get("TALL_PANTRY", float(pantry_width) if (pantry_width is not None and float(pantry_width) > 0.0) else 450.0)
    pantry_pos_raw = str(pantry_position or "AUTO").strip().upper()
    if not has_pantry:
        pantry_on_seg1 = False
        pantry_on_seg2 = False
    elif pantry_pos_raw == "BESIDE_FRIDGE" and has_fridge:
        if fridge_on_seg1 and (l1 - fridge_w_std - pantry_w_std) >= 1400.0:
            pantry_on_seg1, pantry_on_seg2 = True, False
        else:
            pantry_on_seg1, pantry_on_seg2 = False, True
    elif pantry_pos_raw == "LEFT":
        need_s1 = (fridge_w_std if fridge_on_seg1 else 0.0) + pantry_w_std
        if (l1 - need_s1) >= 1400.0:
            pantry_on_seg1, pantry_on_seg2 = True, False
        else:
            pantry_on_seg1, pantry_on_seg2 = False, True
    else:
        # AUTO hoặc RIGHT: mặc định đặt cuối SEG_2 (đầu đối diện tủ lạnh)
        pantry_on_seg1, pantry_on_seg2 = False, True

    seg1_tall_w = (fridge_w_std if fridge_on_seg1 else 0.0) + (pantry_w_std if pantry_on_seg1 else 0.0)

    results: Dict[str, CabinetSpec] = {}
    for variant, wide_mode in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        # ---- NHÁNH 1 (SEG_1): [Tủ lạnh?] + [Tủ đồ khô?] + Chậu rửa + Máy rửa bát + Khoang góc ----
        seg1_items: List[Tuple[str, float]] = []
        seg1_usable = _round_mm(l1 - seg1_tall_w)
        rem1 = seg1_usable
        corner_role = "CORNER_LAZY_SUSAN" if ("CORNER_LAZY_SUSAN" in feat_set or "CORNER_UNIT" in feat_set) else "CORNER_BLIND"
        corner_w = locked.get(corner_role, 900.0 if seg1_usable >= 2400.0 else max(800.0, base_depth + 200.0))
        sink_w = locked.get("SINK", 900.0 if (wide_mode and seg1_usable >= 3000.0) else 800.0)
        # Máy rửa bát nằm biên ngoài cùng: rộng 620mm (gồm hồi đỡ đá 17mm + hốc lọt 603mm)
        dw_w = locked.get("DISHWASHER", 620.0) if has_dw else 0.0

        rem1 -= (corner_w + sink_w + dw_w)
        if has_dw:
            seg1_items.append(("DISHWASHER", dw_w))
        seg1_items.append(("SINK", sink_w))
        if not wide_mode and has_trash and rem1 >= 300.0:
            tw = locked.get("TRASH_BIN", 300.0)
            if rem1 - tw == 0.0 or rem1 - tw >= MIN_KITCHEN_MODULE_W:
                seg1_items.append(("TRASH_BIN", tw))
                rem1 -= tw
        if not wide_mode and has_knife and rem1 >= 350.0:
            kw = locked.get("KNIFE_BOARD", 350.0)
            if rem1 - kw == 0.0 or rem1 - kw >= MIN_KITCHEN_MODULE_W:
                seg1_items.append(("KNIFE_BOARD", kw))
                rem1 -= kw
        # Khoang góc luôn nằm cuối SEG_1 (sát góc chữ L):
        # Nếu phần dư sát khoang góc nhỏ (< 450mm) và gộp vào khoang góc <= 1350mm -> gộp thành 1 khoang góc lớn 2 cánh mở đẹp
        if 0.0 < rem1 < 450.0 and corner_role not in locked and (corner_w + rem1) <= 1350.0:
            corner_w = _round_mm(corner_w + rem1)
            rem1 = 0.0
        elif rem1 >= MIN_KITCHEN_MODULE_W:
            seg1_items.append(("BASE_STORAGE", _round_mm(rem1)))
            rem1 = 0.0
        seg1_items.append((corner_role, corner_w))

        seg1_base = _plan_segment_base_generic(
            usable_width=seg1_usable,
            items=seg1_items,
            locked_widths=locked,
            segment_id="SEG_1",
            brand=brand,
            id_prefix="S1_",
            wide_mode=wide_mode,
            custom_items=custom_items,
            base_dir=base_dir,
            corner_blind_w=base_depth + cf_base,
        )
        seg1_upper = _build_aligned_upper_modules(
            base_modules=seg1_base,
            total_width=seg1_usable,
            segment_id="SEG_1",
            brand=brand,
            wide_mode=wide_mode,
            custom_items=custom_items,
            base_dir=base_dir,
            id_prefix="S1_",
        )
        seg1_leading_tall: List[ModuleSpec] = []
        if fridge_on_seg1:
            seg1_leading_tall.append(
                _make_fridge_module(
                    mod_id="S1_T_FRIDGE_1",
                    segment_id="SEG_1",
                    width=fridge_w_std,
                    brand=brand,
                    custom_items=custom_items,
                    base_dir=base_dir,
                    fridge_height=fridge_height,
                    fridge_depth=fridge_depth,
                    fridge_is_cavity=fridge_is_cavity,
                )
            )
        if pantry_on_seg1:
            seg1_leading_tall.append(
                _make_pantry_module(
                    mod_id="S1_T_TALL_PANTRY_1",
                    segment_id="SEG_1",
                    width=pantry_w_std,
                    brand=brand,
                    custom_items=custom_items,
                    base_dir=base_dir,
                    pantry_depth=pantry_depth,
                    pantry_door_style=pantry_door_style,
                    pantry_interior=pantry_interior,
                )
            )
        if seg1_leading_tall:
            seg1_base = seg1_leading_tall + seg1_base

        # ---- NHÁNH 2 (SEG_2): Bếp từ + [Lò nướng đặt tủ dưới?] + Gia vị/Gạo + Khối Tủ Cao (nếu có) ----
        tall_mods: List[ModuleSpec] = []
        tall_total_w = 0.0
        tall_candidates: List[Tuple[str, float]] = []
        if has_oven_tower:
            tall_candidates.append(("OVEN_TOWER", locked.get("OVEN_TOWER", float(oven_width) if oven_width else 600.0)))
        if pantry_on_seg2:
            tall_candidates.append(("TALL_PANTRY", pantry_w_std))
        if fridge_on_seg2:
            cand_fw = fridge_w_std if (l2_base_usable - fridge_w_std >= 700.0) else (780.0 if (l2_base_usable - 780.0 >= 700.0) else 740.0)
            tall_candidates.append(("FRIDGE", cand_fw))

        # Đảm bảo chừa ít nhất 700mm cho khoang bếp từ trên nhánh 2
        for t_idx, (t_role, t_w) in enumerate(tall_candidates, start=1):
            if l2_base_usable - (tall_total_w + t_w) >= 700.0:
                if t_role == "FRIDGE":
                    tmod = _make_fridge_module(
                        mod_id=f"S2_T_FRIDGE_{t_idx}",
                        segment_id="SEG_2",
                        width=t_w,
                        brand=brand,
                        custom_items=custom_items,
                        base_dir=base_dir,
                        fridge_height=fridge_height,
                        fridge_depth=fridge_depth,
                        fridge_is_cavity=fridge_is_cavity,
                    )
                elif t_role == "TALL_PANTRY":
                    tmod = _make_pantry_module(
                        mod_id=f"S2_T_TALL_PANTRY_{t_idx}",
                        segment_id="SEG_2",
                        width=t_w,
                        brand=brand,
                        custom_items=custom_items,
                        base_dir=base_dir,
                        pantry_depth=pantry_depth,
                        pantry_door_style=pantry_door_style,
                        pantry_interior=pantry_interior,
                    )
                else:
                    tmod = ModuleSpec(
                        id=f"S2_T_{t_role}_{t_idx}",
                        segment_id="SEG_2",
                        tier="TALL",
                        role=t_role,
                        width=_round_mm(t_w),
                        door_count=1,
                    )
                    _attach_catalog_code(tmod, brand=brand, custom_items=custom_items, base_dir=base_dir)
                tall_mods.append(tmod)
                tall_total_w += t_w

        seg2_base_span = _round_mm(l2_base_usable - tall_total_w)
        oven_w_pref = locked.get("OVEN_BASE", float(oven_width) if (oven_width is not None and float(oven_width) > 0.0) else 600.0)
        cook_w = locked.get("COOKTOP", 800.0 if seg2_base_span >= 1100.0 else min(700.0, seg2_base_span))
        oven_base_w = oven_w_pref if (has_oven_base and seg2_base_span - cook_w >= oven_w_pref) else 0.0
        if has_oven_base and oven_base_w == 0.0 and "COOKTOP" not in locked and seg2_base_span >= 700.0 + oven_w_pref:
            cook_w = 700.0
            oven_base_w = oven_w_pref
        seg2_items: List[Tuple[str, float]] = []
        rem2 = _round_mm(seg2_base_span - cook_w - oven_base_w)

        if not wide_mode and has_spice and rem2 >= 300.0:
            sw = locked.get("PULLOUT_SPICE", 300.0)
            if rem2 - sw == 0.0 or rem2 - sw >= MIN_KITCHEN_MODULE_W:
                seg2_items.append(("PULLOUT_SPICE", sw))
                rem2 -= sw
        seg2_items.append(("COOKTOP", cook_w))
        if oven_base_w > 0.0:
            seg2_items.append(("OVEN_BASE", oven_base_w))
        if not wide_mode and has_rice and rem2 >= 300.0:
            rw = locked.get("RICE_BIN", 300.0)
            if rem2 - rw == 0.0 or rem2 - rw >= MIN_KITCHEN_MODULE_W:
                seg2_items.append(("RICE_BIN", rw))
                rem2 -= rw

        seg2_base = _plan_segment_base_generic(
            usable_width=seg2_base_span,
            items=seg2_items,
            locked_widths=locked,
            segment_id="SEG_2",
            brand=brand,
            id_prefix="S2_",
            wide_mode=wide_mode,
            custom_items=custom_items,
            base_dir=base_dir,
            oven_height=oven_height,
        )

        # Tủ bếp trên SEG_2 chỉ phủ phần không có TALL, khóa cân tim HOOD <-> COOKTOP
        seg2_upper_span = _round_mm(l2_upper_usable - tall_total_w)
        seg2_upper = _build_aligned_upper_modules(
            base_modules=seg2_base,
            total_width=seg2_upper_span,
            segment_id="SEG_2",
            brand=brand,
            wide_mode=wide_mode,
            custom_items=custom_items,
            base_dir=base_dir,
            base_offset_x=base_depth + cf_base,
            upper_offset_x=upper_depth + cf_upper,
            id_prefix="S2_",
        )

        wall_poly = (
            [(0.0, l1), (0.0, 0.0), (l2, 0.0)]
            if dir_u == "LEFT"
            else [(0.0, 0.0), (l1, 0.0), (l1, l2)]
        )

        results[variant] = CabinetSpec(
            moc_cabinet_id=f"KITCHEN_L_{variant}_{int(round(l1))}x{int(round(l2))}",
            cabinet_type="kitchen",
            room_name="Phòng Bếp",
            ceiling_height=float(height),
            placement=PlacementSpec(
                shape="L_SHAPE",
                wall_polyline=wall_poly,
                segments=[
                    SegmentSpec(
                        id="SEG_1",
                        length=l1,
                        base_depth=float(base_depth),
                        upper_depth=float(upper_depth),
                    ),
                    SegmentSpec(
                        id="SEG_2",
                        length=l2,
                        base_depth=float(base_depth),
                        upper_depth=float(upper_depth),
                    ),
                ],
            ),
            overrides=CabinetOverrides(
                counter_height=counter_h,
                corner_filler_base=cf_base,
                corner_filler_upper=cf_upper,
                upper_ceiling_depth=upper_ceiling_depth,
                kitchen_handle_mode=handle_mode,
                include_3d_appliances=bool(include_3d_appliances),
                l_direction=dir_u,
            ),
            modules=seg1_base + seg1_upper + seg2_base + tall_mods + seg2_upper,
        )
    return results


# ---------------------------------------------------------------------------
# 3. Kệ TV / Vách TV — Đối xứng 4/6 khoang cân tim TV 43"–85"
# ---------------------------------------------------------------------------

def _solve_tv_unit(
    total_width: float,
    depth: float,
    height: float,
    tv_code: str = "TV-65",
    include_soundbar: bool = False,
    base_dir: Optional[Path] = None,
) -> Dict[str, CabinetSpec]:
    """Sinh 2 phương án Kệ TV / Vách TV cân tim tuyệt đối qua trục W/2."""
    w_tot = float(total_width)
    if w_tot < 1200.0:
        raise ValueError(f"Kệ TV yêu cầu chiều rộng >= 1200mm (nhận {w_tot}mm).")

    tv_item = get_item_by_code(tv_code, base_dir=base_dir) or get_item_by_code("TV-65", base_dir=base_dir)
    resolved_tv_code = tv_item.code if tv_item is not None else tv_code
    tv_outer_w = float(tv_item.carcass_rules.get("outer_w", 1450.0)) if tv_item is not None else 1450.0

    n_bays = 4 if w_tot <= 2600.0 else 6
    bay_w = _round_mm(w_tot / n_bays)
    mid_indices = {n_bays // 2, (n_bays // 2) + 1}
    seg_id = "SEG_1"
    results: Dict[str, CabinetSpec] = {}

    for variant, wide_mode in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        base_mods: List[ModuleSpec] = []
        acc = 0.0
        for idx in range(1, n_bays + 1):
            bw = _round_mm(w_tot - acc) if idx == n_bays else bay_w
            acc += bw
            if not wide_mode:
                role = "TV_MEDIA_OPEN" if idx in mid_indices else "TV_DRAWER"
                drw = 0 if role == "TV_MEDIA_OPEN" else 1
                dc = 0
            else:
                role = "TV_FLAP"
                drw = 0
                dc = 1
            base_mods.append(
                ModuleSpec(
                    id=f"TV_B_{idx}",
                    segment_id=seg_id,
                    tier="BASE",
                    role=role,
                    width=bw,
                    door_count=dc,
                    drawer_count=drw,
                )
            )

        upper_mods: List[ModuleSpec] = [
            ModuleSpec(
                id="TV_SCREEN_1",
                segment_id=seg_id,
                tier="UPPER",
                role="TV",
                width=_round_mm(min(tv_outer_w, w_tot)),
                door_count=0,
                hardware_code=resolved_tv_code,
                module_overrides={"center_x": _round_mm(w_tot * 0.5), "center_z": 1100.0},
            )
        ]
        if include_soundbar:
            sb_item = get_item_by_code("SOUNDBAR-1000", base_dir=base_dir)
            sb_w = float(sb_item.carcass_rules.get("outer_w", 1000.0)) if sb_item is not None else 1000.0
            upper_mods.append(
                ModuleSpec(
                    id="TV_SOUNDBAR_1",
                    segment_id=seg_id,
                    tier="UPPER",
                    role="SOUNDBAR",
                    width=_round_mm(min(sb_w, w_tot)),
                    door_count=0,
                    hardware_code="SOUNDBAR-1000",
                    module_overrides={"center_x": _round_mm(w_tot * 0.5)},
                )
            )

        results[variant] = CabinetSpec(
            moc_cabinet_id=f"TV_UNIT_{variant}_{int(round(w_tot))}",
            cabinet_type="tv_unit",
            room_name="Phòng Khách",
            ceiling_height=float(height),
            placement=PlacementSpec(
                shape="I_SHAPE",
                base_z=220.0,
                wall_polyline=[(0.0, 0.0), (w_tot, 0.0)],
                segments=[
                    SegmentSpec(
                        id=seg_id,
                        length=w_tot,
                        base_depth=float(depth),
                        upper_depth=100.0,
                    )
                ],
            ),
            overrides=CabinetOverrides(counter_height=320.0, include_wall_panel=True),
            modules=base_mods + upper_mods,
        )
    return results


# ---------------------------------------------------------------------------
# 4. Tủ Lavabo — 100% thùng nhựa WPB, cân tim Chậu rửa <-> Gương LED
# ---------------------------------------------------------------------------

def _solve_vanity(
    total_width: float,
    depth: float,
    height: float,
    basin_code: str = "TOTO-LT548",
    include_mirror: bool = True,
    base_dir: Optional[Path] = None,
) -> Dict[str, CabinetSpec]:
    """Sinh 2 phương án Tủ Lavabo 100% nhựa WPB, chậu đúng tim khoang 2 cánh và gương LED."""
    w_tot = float(total_width)
    if w_tot < 650.0:
        raise ValueError(f"Tủ Lavabo yêu cầu chiều rộng >= 650mm (nhận {w_tot}mm).")

    basin_item = get_item_by_code(basin_code, base_dir=base_dir) or get_item_by_code("TOTO-LT548", base_dir=base_dir)
    resolved_basin = basin_item.code if basin_item is not None else basin_code
    cutout = (
        CutoutSpec(w=basin_item.cutout_mm.w, d=basin_item.cutout_mm.d)
        if (basin_item is not None and basin_item.cutout_mm is not None)
        else CutoutSpec(w=520.0, d=350.0)
    )
    seg_id = "SEG_1"
    results: Dict[str, CabinetSpec] = {}

    for variant, asym_mode in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        base_mods: List[ModuleSpec] = []
        if not asym_mode:
            if w_tot <= 1000.0:
                base_mods.append(
                    ModuleSpec(
                        id="V_BASIN_1",
                        segment_id=seg_id,
                        tier="BASE",
                        role="VANITY_BASIN",
                        width=_round_mm(w_tot),
                        door_count=2,
                        cutout=cutout,
                        hardware_code=resolved_basin,
                        module_overrides={"material_group": "WPB_THUNG"},
                    )
                )
            else:
                basin_w = _round_mm(min(800.0, max(700.0, w_tot - 400.0)))
                side_w = _round_mm((w_tot - basin_w) * 0.5)
                right_w = _round_mm(w_tot - basin_w - side_w)
                base_mods.extend(
                    [
                        ModuleSpec(
                            id="V_DRW_L",
                            segment_id=seg_id,
                            tier="BASE",
                            role="VANITY_DRAWER",
                            width=side_w,
                            door_count=0,
                            drawer_count=2,
                            module_overrides={"material_group": "WPB_THUNG"},
                        ),
                        ModuleSpec(
                            id="V_BASIN_1",
                            segment_id=seg_id,
                            tier="BASE",
                            role="VANITY_BASIN",
                            width=basin_w,
                            door_count=2,
                            cutout=cutout,
                            hardware_code=resolved_basin,
                            module_overrides={"material_group": "WPB_THUNG"},
                        ),
                        ModuleSpec(
                            id="V_DRW_R",
                            segment_id=seg_id,
                            tier="BASE",
                            role="VANITY_DRAWER",
                            width=right_w,
                            door_count=0,
                            drawer_count=2,
                            module_overrides={"material_group": "WPB_THUNG"},
                        ),
                    ]
                )
        else:
            if w_tot >= 1100.0:
                basin_w = _round_mm(max(700.0, min(800.0, w_tot - 400.0)))
                drw_w = _round_mm(w_tot - basin_w)
                base_mods.extend(
                    [
                        ModuleSpec(
                            id="V_BASIN_1",
                            segment_id=seg_id,
                            tier="BASE",
                            role="VANITY_BASIN",
                            width=basin_w,
                            door_count=2,
                            cutout=cutout,
                            hardware_code=resolved_basin,
                            module_overrides={"material_group": "WPB_THUNG"},
                        ),
                        ModuleSpec(
                            id="V_DRW_R",
                            segment_id=seg_id,
                            tier="BASE",
                            role="VANITY_DRAWER",
                            width=drw_w,
                            door_count=0,
                            drawer_count=2,
                            module_overrides={"material_group": "WPB_THUNG"},
                        ),
                    ]
                )
            else:
                base_mods.append(
                    ModuleSpec(
                        id="V_BASIN_1",
                        segment_id=seg_id,
                        tier="BASE",
                        role="VANITY_BASIN",
                        width=_round_mm(w_tot),
                        door_count=2,
                        cutout=cutout,
                        hardware_code=resolved_basin,
                        module_overrides={"material_group": "WPB_THUNG"},
                    )
                )

        upper_mods: List[ModuleSpec] = []
        if include_mirror:
            mirror_item = get_item_by_code("LED-MIRROR-800", base_dir=base_dir)
            mw = float(mirror_item.carcass_rules.get("outer_w", 800.0)) if mirror_item is not None else 800.0
            upper_mods.append(
                ModuleSpec(
                    id="V_MIRROR_1",
                    segment_id=seg_id,
                    tier="UPPER",
                    role="LED_MIRROR",
                    width=_round_mm(min(mw, w_tot)),
                    door_count=0,
                    hardware_code="LED-MIRROR-800",
                    align_to_module_id="V_BASIN_1",
                )
            )

        results[variant] = CabinetSpec(
            moc_cabinet_id=f"VANITY_{variant}_{int(round(w_tot))}",
            cabinet_type="vanity",
            room_name="Phòng Tắm",
            ceiling_height=float(height),
            placement=PlacementSpec(
                shape="I_SHAPE",
                base_z=280.0,
                wall_polyline=[(0.0, 0.0), (w_tot, 0.0)],
                segments=[
                    SegmentSpec(
                        id=seg_id,
                        length=w_tot,
                        base_depth=float(depth),
                        upper_depth=40.0,
                    )
                ],
            ),
            overrides=CabinetOverrides(counter_height=820.0),
            modules=base_mods + upper_mods,
        )
    return results


# ---------------------------------------------------------------------------
# API Công khai: solve_layout & rebalance_on_width_edit
# ---------------------------------------------------------------------------

def solve_layout(
    cabinet_type: str,
    total_width: float,
    depth: Optional[float] = None,
    height: float = 2700.0,
    brand: str = "Eurogold",
    required_features: Optional[List[str]] = None,
    locked_widths: Optional[Dict[str, float]] = None,
    custom_items: Optional[Dict[str, str]] = None,
    base_dir: Optional[Path] = None,
    shape: str = "I_SHAPE",
    segment2_width: Optional[float] = None,
    tv_code: Optional[str] = None,
    include_soundbar: bool = False,
    basin_code: Optional[str] = None,
    include_mirror: bool = True,
    l_direction: str = "RIGHT",
    upper_ceiling_depth: Optional[float] = None,
    kitchen_handle_mode: str = "HANDLELESS",
    include_3d_appliances: bool = True,
    corner_filler_mm: Optional[float] = None,
    fridge_position: str = "LEFT",
    fridge_width: Optional[float] = None,
    fridge_height: Optional[float] = None,
    fridge_depth: Optional[float] = None,
    fridge_is_cavity: bool = False,
    pantry_position: str = "AUTO",
    pantry_width: Optional[float] = None,
    pantry_depth: Optional[float] = None,
    pantry_door_style: str = "SOLID",
    pantry_interior: str = "SHELVES_5",
    oven_placement: str = "BASE",
    oven_width: Optional[float] = None,
    oven_height: Optional[float] = None,
    wardrobe_door_style: str = "WOOD_HINGED",
    wardrobe_led_mode: str = "HORIZONTAL",
    wardrobe_end_shelf_side: str = "NONE",
    wardrobe_end_shelf_width: float = 350.0,
    wardrobe_end_shelf_levels: int = 5,
    wardrobe_lower_handle_mode: str = "HANDLE",
    wardrobe_door_type: str = "HINGED",
    wardrobe_full_height: bool = True,
    wardrobe_upper_door_style: str = "BEVELED_45",
    wardrobe_rounded_style: str = "OPEN_CURVED",
    wardrobe_rounded_radius: float = 120.0,
    wardrobe_rounded_lower_height: float = 850.0,
    wardrobe_rounded_lower_mode: str = "HINGED_BEVELED",
    left_wall_filler: float = 0.0,
    right_wall_filler: float = 0.0,
    wardrobe_preset: Optional[str] = None,
) -> Dict[str, CabinetSpec]:
    """Sinh 2 phương án `CabinetSpec` (`PA1_BALANCED`, `PA2_WIDE_BAYS`) cân tim cho đủ 4 hệ tủ xưởng."""
    ctype = str(cabinet_type).strip().lower()
    if ctype == "kitchen":
        kitchen_std = (load_standards(base_dir=base_dir).get("kitchen") or {})
        has_dw_req = any(str(f).strip().upper() == "DISHWASHER" for f in (required_features or []))
        carcass_base_d = float(kitchen_std.get("base_depth", 560.0))
        # seg.base_depth là phủ bì cả cánh (= thùng 560 + khe 2.5 + cánh 17.5 = 580mm); có MRB tối thiểu 600mm
        default_base_d = max(600.0, carcass_base_d + 20.0) if has_dw_req else max(580.0, carcass_base_d + 20.0)
        default_upper_d = float(kitchen_std.get("upper_depth", 350.0))
        if str(shape).strip().upper() == "L_SHAPE":
            seg2_w = float(segment2_width) if segment2_width is not None else max(1800.0, float(total_width) * 0.7)
            return _solve_kitchen_l_shape(
                seg1_width=float(total_width),
                seg2_width=seg2_w,
                base_depth=float(depth) if depth is not None else default_base_d,
                upper_depth=default_upper_d,
                height=float(height),
                brand=brand,
                required_features=required_features,
                locked_widths=locked_widths,
                custom_items=custom_items,
                base_dir=base_dir,
                l_direction=l_direction,
                upper_ceiling_depth=upper_ceiling_depth,
                kitchen_handle_mode=kitchen_handle_mode,
                include_3d_appliances=include_3d_appliances,
                corner_filler_mm=corner_filler_mm,
                fridge_position=fridge_position,
                fridge_width=fridge_width,
                fridge_height=fridge_height,
                fridge_depth=fridge_depth,
                fridge_is_cavity=fridge_is_cavity,
                pantry_position=pantry_position,
                pantry_width=pantry_width,
                pantry_depth=pantry_depth,
                pantry_door_style=pantry_door_style,
                pantry_interior=pantry_interior,
                oven_placement=oven_placement,
                oven_width=oven_width,
                oven_height=oven_height,
            )
        return _solve_kitchen(
            total_width=float(total_width),
            base_depth=float(depth) if depth is not None else default_base_d,
            upper_depth=default_upper_d,
            height=float(height),
            brand=brand,
            required_features=required_features,
            locked_widths=locked_widths,
            custom_items=custom_items,
            base_dir=base_dir,
            upper_ceiling_depth=upper_ceiling_depth,
            kitchen_handle_mode=kitchen_handle_mode,
            include_3d_appliances=include_3d_appliances,
            fridge_position=fridge_position,
            fridge_width=fridge_width,
            fridge_height=fridge_height,
            fridge_depth=fridge_depth,
            fridge_is_cavity=fridge_is_cavity,
            pantry_position=pantry_position,
            pantry_width=pantry_width,
            pantry_depth=pantry_depth,
            pantry_door_style=pantry_door_style,
            pantry_interior=pantry_interior,
            oven_placement=oven_placement,
            oven_width=oven_width,
            oven_height=oven_height,
        )
    if ctype == "wardrobe":
        return _solve_wardrobe(
            total_width=float(total_width),
            depth=float(depth) if depth is not None else (650.0 if str(wardrobe_door_type).upper() == "SLIDING" else 600.0),
            height=float(height),
            brand=brand,
            required_features=required_features,
            custom_items=custom_items,
            base_dir=base_dir,
            wardrobe_door_style=wardrobe_door_style,
            wardrobe_led_mode=wardrobe_led_mode,
            wardrobe_end_shelf_side=wardrobe_end_shelf_side,
            wardrobe_end_shelf_width=wardrobe_end_shelf_width,
            wardrobe_end_shelf_levels=wardrobe_end_shelf_levels,
            wardrobe_lower_handle_mode=wardrobe_lower_handle_mode,
            wardrobe_door_type=wardrobe_door_type,
            wardrobe_full_height=wardrobe_full_height,
            wardrobe_upper_door_style=wardrobe_upper_door_style,
            wardrobe_rounded_style=wardrobe_rounded_style,
            wardrobe_rounded_radius=wardrobe_rounded_radius,
            wardrobe_rounded_lower_height=wardrobe_rounded_lower_height,
            wardrobe_rounded_lower_mode=wardrobe_rounded_lower_mode,
            left_wall_filler=left_wall_filler,
            right_wall_filler=right_wall_filler,
            wardrobe_preset=wardrobe_preset,
        )
    if ctype == "tv_unit":
        return _solve_tv_unit(
            total_width=float(total_width),
            depth=float(depth) if depth is not None else 380.0,
            height=float(height),
            tv_code=tv_code or "TV-65",
            include_soundbar=bool(include_soundbar),
            base_dir=base_dir,
        )
    if ctype == "vanity":
        return _solve_vanity(
            total_width=float(total_width),
            depth=float(depth) if depth is not None else 500.0,
            height=float(height),
            basin_code=basin_code or "TOTO-LT548",
            include_mirror=bool(include_mirror),
            base_dir=base_dir,
        )
    raise ValueError(
        f"Auto-Solver hỗ trợ 'kitchen', 'wardrobe', 'tv_unit', 'vanity' (nhận: {cabinet_type!r})."
    )


def rebalance_on_width_edit(
    spec: CabinetSpec,
    module_id: str,
    new_width: float,
    locked_ids: Optional[Iterable[str]] = None,
    brand: str = "Eurogold",
    base_dir: Optional[Path] = None,
) -> CabinetSpec:
    """Khi người dùng sửa 1 khoang, tự bù trừ vào khoang mở khóa để giữ nguyên tổng tường & cân tim."""
    new_spec = copy.deepcopy(spec)
    target = next((m for m in new_spec.modules if m.id == module_id), None)
    if target is None:
        raise KeyError(f"Không tìm thấy module '{module_id}' trong CabinetSpec.")

    min_w = MIN_KITCHEN_MODULE_W if new_spec.cabinet_type == "kitchen" else 350.0
    if float(new_width) < min_w:
        raise ValueError(f"Chiều rộng mới {new_width}mm nhỏ hơn mức tối thiểu {min_w}mm.")

    delta = _round_mm(float(new_width) - float(target.width))
    if abs(delta) < 1e-6:
        return new_spec

    locked_set = set(locked_ids or []) | {module_id}
    tier_mods = [
        m for m in new_spec.modules
        if m.tier == target.tier and m.segment_id == target.segment_id
    ]
    donors = [m for m in tier_mods if m.id not in locked_set]

    # Ưu tiên rút/bù từ khoang thường trước, sau đó khoang rộng nhất
    def _donor_priority(m: ModuleSpec) -> Tuple[int, float]:
        r = str(m.role or "").upper()
        is_generic = 0 if r in {"BASE_STORAGE", "PREP", "UPPER_STORAGE", "FOLDING"} else 1
        return (is_generic, -float(m.width))

    donors.sort(key=_donor_priority)

    need_to_absorb = delta  # > 0 nghĩa là phải trừ bớt từ donors; < 0 nghĩa là cộng thêm cho donors
    if need_to_absorb > 0.0:
        avail = sum(max(0.0, float(m.width) - min_w) for m in donors)
        if avail + 1e-6 < need_to_absorb:
            raise ValueError(
                f"Không đủ không gian mở khóa để tăng {module_id} thêm {need_to_absorb:.1f}mm "
                f"(chỉ còn bù được tối đa {avail:.1f}mm; cần mở khóa thêm khoang)."
            )
        remaining = need_to_absorb
        for d in donors:
            if remaining <= 1e-6:
                break
            can_give = max(0.0, float(d.width) - min_w)
            take = min(can_give, remaining)
            d.width = _round_mm(float(d.width) - take)
            remaining = _round_mm(remaining - take)
    else:
        # Thu nhỏ target -> cộng phần dư vào donor ưu tiên nhất
        if not donors:
            raise ValueError("Không có khoang mở khóa nào để nhận phần chiều rộng dư.")
        donors[0].width = _round_mm(float(donors[0].width) - need_to_absorb)

    target.width = _round_mm(float(new_width))
    # Cập nhật lại mã catalog & số cánh cho các khoang vừa thay đổi
    for m in tier_mods:
        if m.id == target.id or m in donors:
            m.door_count = _auto_door_count_for_module(new_spec, m)
            _attach_catalog_code(m, brand=brand, base_dir=base_dir)

    if new_spec.cabinet_type == "kitchen" and target.tier == "BASE":
        _rebuild_kitchen_upper_for_segment(new_spec, target.segment_id, brand=brand, base_dir=base_dir)
    elif new_spec.cabinet_type == "wardrobe" and target.tier == "BASE":
        base_mods = [m for m in new_spec.modules if m.tier == "BASE"]
        upper_mods = [m for m in new_spec.modules if m.tier == "UPPER"]
        for bm, um in zip(base_mods, upper_mods):
            um.width = bm.width
            um.door_count = bm.door_count

    return new_spec


def _rebuild_kitchen_upper_for_segment(
    spec: CabinetSpec,
    target_seg_id: str,
    brand: str = "Eurogold",
    base_dir: Optional[Path] = None,
) -> None:
    """Đồng bộ lại dãy tủ bếp trên (`UPPER`) cho 1 nhánh sau khi chỉnh/xóa/gộp khoang dưới."""
    seg_obj = next((s for s in spec.placement.segments if s.id == target_seg_id), spec.placement.segments[0])
    seg_idx = next((i for i, s in enumerate(spec.placement.segments) if s.id == target_seg_id), 0)
    is_l = spec.placement.shape == "L_SHAPE" and len(spec.placement.segments) >= 2
    seg_base_mods = [m for m in spec.modules if m.tier == "BASE" and m.segment_id == target_seg_id]
    seg_tall_w = sum(float(m.width) for m in spec.modules if m.tier == "TALL" and m.segment_id == target_seg_id)
    if is_l and seg_idx > 0:
        prev_seg = spec.placement.segments[seg_idx - 1]
        cf_b = float(spec.overrides.corner_filler_base if spec.overrides.corner_filler_base is not None else 25.0)
        cf_u = float(spec.overrides.corner_filler_upper if spec.overrides.corner_filler_upper is not None else 25.0)
        upper_span = _round_mm(float(seg_obj.length) - float(prev_seg.upper_depth) - cf_u - seg_tall_w)
        b_off = float(prev_seg.base_depth) + cf_b
        u_off = float(prev_seg.upper_depth) + cf_u
        prefix = f"S{seg_idx + 1}_"
    else:
        upper_span = _round_mm(float(seg_obj.length) - seg_tall_w)
        b_off = 0.0
        u_off = 0.0
        prefix = f"S{seg_idx + 1}_" if is_l else ""
    rebuilt_upper = _build_aligned_upper_modules(
        base_modules=seg_base_mods,
        total_width=upper_span,
        segment_id=target_seg_id,
        brand=brand,
        wide_mode=False,
        base_dir=base_dir,
        base_offset_x=b_off,
        upper_offset_x=u_off,
        id_prefix=prefix,
    )
    other_mods = [m for m in spec.modules if not (m.tier == "UPPER" and m.segment_id == target_seg_id)]
    spec.modules = other_mods + rebuilt_upper


def _auto_door_count_for_module(spec: CabinetSpec, mod: ModuleSpec) -> Optional[int]:
    """Tính số cánh tự động cho khoang (hỗ trợ riêng khoang góc chữ L theo mặt thoáng mở cửa)."""
    role_u = str(mod.role or "").strip().upper()
    if spec.cabinet_type == "kitchen":
        if role_u in {"DISHWASHER", "COOKTOP", "POT_DRAWER", "KNIFE_BOARD", "PULLOUT_SPICE", "FRIDGE"}:
            return mod.door_count
        if role_u in {"CORNER_BLIND", "CORNER_LAZY_SUSAN", "CORNER_UNIT"}:
            segs = spec.placement.segments
            seg2_d = float(segs[1].base_depth) if len(segs) >= 2 else 600.0
            cf_b = float(spec.overrides.corner_filler_base if spec.overrides.corner_filler_base is not None else 25.0)
            open_w = max(0.0, float(mod.width) - (seg2_d + cf_b))
            return 2 if open_w >= 550.0 else 1
        return 2 if float(mod.width) >= 550.0 else 1
    if spec.cabinet_type == "wardrobe":
        return 2 if float(mod.width) >= 650.0 else 1
    return mod.door_count


def delete_or_merge_module(
    spec: CabinetSpec,
    module_id: str,
    mode: str = "delete_rebalance",
    locked_ids: Optional[Iterable[str]] = None,
    brand: str = "Eurogold",
    base_dir: Optional[Path] = None,
) -> Tuple[CabinetSpec, Optional[str]]:
    """Xóa 1 khoang và gộp chiều rộng sang trái, sang phải, hoặc bù đều các khoang mở khóa.

    Trả về `(updated_spec, focus_module_id)` trong đó `focus_module_id` là khoang nhận kích thước
    để UI tự chọn lại khoang sau khi gộp.
    """
    new_spec = copy.deepcopy(spec)
    target = next((m for m in new_spec.modules if m.id == module_id), None)
    if target is None:
        raise KeyError(f"Không tìm thấy module '{module_id}' trong CabinetSpec.")

    tier_mods = [
        m for m in new_spec.modules
        if m.tier == target.tier and m.segment_id == target.segment_id
    ]
    if len(tier_mods) <= 1:
        raise ValueError("Không thể xóa khoang cuối cùng trong cùng tầng/nhánh.")

    pos = next(i for i, m in enumerate(tier_mods) if m.id == module_id)
    delta_w = _round_mm(float(target.width))
    affected: List[ModuleSpec] = []
    focus_id: Optional[str] = None

    if mode == "merge_left":
        if pos <= 0:
            raise ValueError("Không có khoang bên trái để gộp.")
        recipient = tier_mods[pos - 1]
        recipient.width = _round_mm(float(recipient.width) + delta_w)
        affected.append(recipient)
        focus_id = recipient.id
    elif mode == "merge_right":
        if pos >= len(tier_mods) - 1:
            raise ValueError("Không có khoang bên phải để gộp.")
        recipient = tier_mods[pos + 1]
        recipient.width = _round_mm(float(recipient.width) + delta_w)
        affected.append(recipient)
        focus_id = recipient.id
    elif mode == "delete_rebalance":
        locked_set = set(locked_ids or []) | {module_id}
        remaining_mods = [m for m in tier_mods if m.id != module_id]
        recipients = [m for m in remaining_mods if m.id not in locked_set]
        if not recipients:
            # Nếu tất cả khoang còn lại đều đang khóa, ưu tiên gộp vào khoang kề bên (phải rồi trái)
            neighbor = tier_mods[pos + 1] if pos + 1 < len(tier_mods) else tier_mods[pos - 1]
            recipients = [neighbor]
        share = _round_mm(delta_w / len(recipients))
        acc = 0.0
        for idx, rec in enumerate(recipients):
            add_w = _round_mm(delta_w - acc) if idx == len(recipients) - 1 else share
            rec.width = _round_mm(float(rec.width) + add_w)
            acc = _round_mm(acc + add_w)
            affected.append(rec)
        focus_id = recipients[0].id
    else:
        raise ValueError(f"Chế độ xóa/gộp không hợp lệ: '{mode}'.")

    # Xóa target khỏi danh sách modules
    new_spec.modules = [m for m in new_spec.modules if m.id != module_id]

    for m in affected:
        m.door_count = _auto_door_count_for_module(new_spec, m)
        _attach_catalog_code(m, brand=brand, base_dir=base_dir)

    if new_spec.cabinet_type == "kitchen" and target.tier == "BASE":
        _rebuild_kitchen_upper_for_segment(new_spec, target.segment_id, brand=brand, base_dir=base_dir)
    elif new_spec.cabinet_type == "wardrobe" and target.tier == "BASE":
        base_mods = [m for m in new_spec.modules if m.tier == "BASE" and m.segment_id == target.segment_id]
        other_mods = [m for m in new_spec.modules if not (m.tier == "UPPER" and m.segment_id == target.segment_id)]
        rebuilt_upper = [
            ModuleSpec(
                id=f"U_{i + 1}",
                segment_id=bm.segment_id,
                tier="UPPER",
                role="UPPER_STORAGE",
                width=bm.width,
                door_count=bm.door_count,
            )
            for i, bm in enumerate(base_mods)
        ]
        new_spec.modules = other_mods + rebuilt_upper

    return new_spec, focus_id


def _shrink_segment_modules(
    mods: List[ModuleSpec],
    need_mm: float,
    locked_set: Set[str],
    prefer_id: Optional[str] = None,
) -> Tuple[List[ModuleSpec], float]:
    """Thu hẹp / xóa khoang rỗng mở khóa trong `mods` để giải phóng đúng `need_mm` mm."""
    rem = _round_mm(float(need_mm))
    out = list(mods)
    if rem <= 1e-3:
        return out, 0.0

    # 1. Nếu prefer_id là khoang rỗng (BASE_STORAGE/PREP) không khóa: ưu tiên trừ/thay thế trước
    if prefer_id:
        for i, m in enumerate(out):
            if m.id == prefer_id and m.id not in locked_set and str(m.role or "").upper() in {"BASE_STORAGE", "PREP"}:
                w = float(m.width)
                if w <= rem + MIN_KITCHEN_MODULE_W - 1.0:
                    # Xóa luôn khoang rỗng này để tránh tạo khoang vụn < 200mm
                    out.pop(i)
                    rem = _round_mm(rem - w)
                else:
                    m.width = _round_mm(w - rem)
                    rem = 0.0
                break

    # 2. Nếu rem < 0 (do vừa xóa khoang rỗng hơi rộng hơn need_mm), cộng bù phần thừa lại vào 1 khoang mở khóa
    if rem < -1e-3 and out:
        surplus = -rem
        cands = [m for m in out if m.id not in locked_set and m.tier == "BASE"]
        target_m = cands[-1] if cands else out[-1]
        target_m.width = _round_mm(float(target_m.width) + surplus)
        return out, 0.0

    # 3. Tiếp tục trừ vào các khoang rỗng khác, rồi các khoang mở khóa rộng nhất (giữ tối thiểu MIN_KITCHEN_MODULE_W)
    for pass_only_storage in (True, False):
        if rem <= 1e-3:
            break
        idx = 0
        while idx < len(out) and rem > 1e-3:
            m = out[idx]
            r_u = str(m.role or "").upper()
            if m.id in locked_set or m.tier == "TALL":
                idx += 1
                continue
            if pass_only_storage and r_u not in {"BASE_STORAGE", "PREP"}:
                idx += 1
                continue
            min_w = 600.0 if r_u in {"SINK", "COOKTOP", "DISHWASHER"} else (900.0 if r_u in {"CORNER_LAZY_SUSAN", "CORNER_UNIT"} else (800.0 if r_u == "CORNER_BLIND" else MIN_KITCHEN_MODULE_W))
            avail = max(0.0, float(m.width) - min_w)
            if r_u in {"BASE_STORAGE", "PREP"} and float(m.width) <= rem + MIN_KITCHEN_MODULE_W - 1.0 and len(out) > 1:
                w = float(m.width)
                out.pop(idx)
                rem = _round_mm(rem - w)
                continue
            if avail > 1e-3:
                take = min(avail, rem)
                m.width = _round_mm(float(m.width) - take)
                rem = _round_mm(rem - take)
            idx += 1

    if rem < -1e-3 and out:
        surplus = -rem
        cands = [m for m in out if m.id not in locked_set and m.tier == "BASE"]
        target_m = cands[-1] if cands else out[-1]
        target_m.width = _round_mm(float(target_m.width) + surplus)
        rem = 0.0

    return out, rem


def move_module_in_spec(
    spec: CabinetSpec,
    source_id: str,
    target_id: str,
    locked_ids: Optional[Iterable[str]] = None,
    brand: str = "Eurogold",
    base_dir: Optional[Path] = None,
) -> Tuple[CabinetSpec, str]:
    """Kéo thả khoang thông minh: cùng nhánh -> đổi chỗ; khác nhánh (SEG_1 <-> SEG_2) -> chuyển hẳn sang nhánh đích + tự bù trừ."""
    if source_id == target_id:
        return copy.deepcopy(spec), source_id

    new_spec = copy.deepcopy(spec)
    src = next((m for m in new_spec.modules if m.id == source_id), None)
    dst = next((m for m in new_spec.modules if m.id == target_id), None)
    if src is None or dst is None:
        raise KeyError(f"Không tìm thấy khoang '{source_id}' hoặc '{target_id}'.")

    # Chỉ hỗ trợ kéo trong cùng nhóm tầng (BASE/TALL với nhau, hoặc UPPER với UPPER)
    src_group = "UPPER" if src.tier == "UPPER" else "BASE_TALL"
    dst_group = "UPPER" if dst.tier == "UPPER" else "BASE_TALL"
    if src_group != dst_group:
        raise ValueError("Chỉ hỗ trợ kéo thả giữa các khoang cùng tầng (dưới/cao với nhau hoặc trên với nhau).")

    if src.segment_id == dst.segment_id:
        # Cùng nhánh: đổi chỗ trực tiếp 2 khoang
        i_src = new_spec.modules.index(src)
        i_dst = new_spec.modules.index(dst)
        new_spec.modules[i_src], new_spec.modules[i_dst] = new_spec.modules[i_dst], new_spec.modules[i_src]
        if new_spec.cabinet_type == "kitchen" and src_group == "BASE_TALL":
            _rebuild_kitchen_upper_for_segment(new_spec, src.segment_id, brand=brand, base_dir=base_dir)
        return new_spec, src.id

    # Khác nhánh (SEG_1 <-> SEG_2): chuyển hẳn `src` sang nhánh đích tại vị trí `dst`
    src_seg = src.segment_id
    dst_seg = dst.segment_id
    locked_set = set(locked_ids or []) | {src.id}
    w_src = _round_mm(float(src.width))

    src_seg_mods = [m for m in new_spec.modules if m.segment_id == src_seg and (("UPPER" if m.tier == "UPPER" else "BASE_TALL") == src_group)]
    dst_seg_mods = [m for m in new_spec.modules if m.segment_id == dst_seg and (("UPPER" if m.tier == "UPPER" else "BASE_TALL") == dst_group)]
    other_mods = [m for m in new_spec.modules if m not in src_seg_mods and m not in dst_seg_mods]

    # 1. Rút `src` khỏi nhánh cũ và bù `w_src` cho khoang mở khóa nhánh cũ
    src_rem_mods = [m for m in src_seg_mods if m.id != src.id]
    if not src_rem_mods:
        src_rem_mods = [
            ModuleSpec(
                id=f"{src_seg}_B_STORAGE_FILL",
                segment_id=src_seg,
                tier="BASE" if src_group == "BASE_TALL" else "UPPER",
                role="BASE_STORAGE" if src_group == "BASE_TALL" else "UPPER_STORAGE",
                width=w_src,
                door_count=2 if w_src >= 550.0 else 1,
            )
        ]
    else:
        recs = [m for m in src_rem_mods if m.id not in locked_set and m.tier != "TALL"]
        if not recs:
            recs = [m for m in src_rem_mods if m.tier != "TALL"] or src_rem_mods
        # Ưu tiên bù vào khoang BASE_STORAGE nếu có
        storage_recs = [m for m in recs if str(m.role or "").upper() in {"BASE_STORAGE", "PREP"}]
        use_recs = storage_recs if storage_recs else recs
        share = _round_mm(w_src / len(use_recs))
        acc = 0.0
        for idx, rec in enumerate(use_recs):
            add_w = _round_mm(w_src - acc) if idx == len(use_recs) - 1 else share
            rec.width = _round_mm(float(rec.width) + add_w)
            acc = _round_mm(acc + add_w)

    # 2. Giải phóng `w_src` trên nhánh đích và chèn `src` vào vị trí `dst`
    dst_pos = next(i for i, m in enumerate(dst_seg_mods) if m.id == dst.id)
    shrunk_dst, leftover = _shrink_segment_modules(copy.deepcopy(dst_seg_mods), need_mm=w_src, locked_set=locked_set, prefer_id=dst.id)
    if leftover > 1.0 and dst.id not in locked_set and dst.tier != "TALL":
        # Fallback thông minh: nếu nhánh đích không đủ chỗ để CHÈN thêm, tự động HOÁN ĐỔI `src` <-> `dst` giữa 2 nhánh
        w_dst = _round_mm(float(dst.width))
        diff_w = _round_mm(w_src - w_dst)
        dst_wo_target = [m for m in copy.deepcopy(dst_seg_mods) if m.id != dst.id]
        src_wo_source = [m for m in copy.deepcopy(src_seg_mods) if m.id != src.id]
        if diff_w > 0.0:
            shrunk_dst_sw, lo_sw = _shrink_segment_modules(dst_wo_target, need_mm=diff_w, locked_set=locked_set)
            if lo_sw <= 1.0:
                dst_moved = copy.deepcopy(dst)
                dst_moved.segment_id = src_seg
                src_pos = next(i for i, m in enumerate(src_seg_mods) if m.id == src.id)
                # Nhánh cũ dư diff_w -> bù vào khoang mở khóa nhánh cũ
                recs_s = [m for m in src_wo_source if m.id not in locked_set and m.tier != "TALL"] or src_wo_source
                if recs_s:
                    recs_s[-1].width = _round_mm(float(recs_s[-1].width) + diff_w)
                src_wo_source.insert(min(src_pos, len(src_wo_source)), dst_moved)
                src.segment_id = dst_seg
                shrunk_dst_sw.insert(min(dst_pos, len(shrunk_dst_sw)), src)
                new_spec.modules = other_mods + src_wo_source + shrunk_dst_sw
                for m in src_wo_source + shrunk_dst_sw:
                    m.door_count = _auto_door_count_for_module(new_spec, m)
                    _attach_catalog_code(m, brand=brand, base_dir=base_dir)
                if new_spec.cabinet_type == "kitchen" and src_group == "BASE_TALL":
                    _rebuild_kitchen_upper_for_segment(new_spec, src_seg, brand=brand, base_dir=base_dir)
                    _rebuild_kitchen_upper_for_segment(new_spec, dst_seg, brand=brand, base_dir=base_dir)
                return new_spec, src.id
    if leftover > 1.0:
        raise ValueError(
            f"Nhánh đích ({dst_seg}) không đủ khoảng trống để chuyển khoang {src.role} ({int(round(w_src))}mm) sang "
            f"(thiếu {int(round(leftover))}mm — hãy mở khóa hoặc giảm bớt khoang ở nhánh đích)."
        )

    src.segment_id = dst_seg
    insert_idx = min(dst_pos, len(shrunk_dst))
    shrunk_dst.insert(insert_idx, src)

    new_spec.modules = other_mods + src_rem_mods + shrunk_dst

    for m in src_rem_mods + shrunk_dst:
        m.door_count = _auto_door_count_for_module(new_spec, m)
        _attach_catalog_code(m, brand=brand, base_dir=base_dir)

    if new_spec.cabinet_type == "kitchen" and src_group == "BASE_TALL":
        _rebuild_kitchen_upper_for_segment(new_spec, src_seg, brand=brand, base_dir=base_dir)
        _rebuild_kitchen_upper_for_segment(new_spec, dst_seg, brand=brand, base_dir=base_dir)

    return new_spec, src.id


def add_module_in_spec(
    spec: CabinetSpec,
    anchor_module_id: str,
    role: str = "BASE_STORAGE",
    width: float = 450.0,
    position: str = "AFTER",
    locked_ids: Optional[Iterable[str]] = None,
    brand: str = "Eurogold",
    base_dir: Optional[Path] = None,
    oven_height: float = 380.0,
    pantry_depth: float = 600.0,
    pantry_door_style: str = "SOLID",
    pantry_interior: str = "SHELVES_5",
) -> Tuple[CabinetSpec, str]:
    """Thêm 1 khoang mới cạnh `anchor_module_id`, tự co khoang mở khóa trên cùng nhánh cho vừa khít."""
    new_spec = copy.deepcopy(spec)
    anchor = next((m for m in new_spec.modules if m.id == anchor_module_id), None)
    if anchor is None:
        raise KeyError(f"Không tìm thấy khoang mốc '{anchor_module_id}'.")

    role_u = str(role or "BASE_STORAGE").strip().upper()
    w_add = _round_mm(max(MIN_KITCHEN_MODULE_W, float(width)))
    seg_id = anchor.segment_id
    is_upper_add = role_u in {"UPPER_STORAGE", "DISH_RACK", "HOOD"} or anchor.tier == "UPPER"
    tier_new = "UPPER" if is_upper_add else ("TALL" if role_u in {"TALL_PANTRY", "OVEN_TOWER", "FRIDGE"} else "BASE")
    grp_key = "UPPER" if is_upper_add else "BASE_TALL"

    seg_mods = [m for m in new_spec.modules if m.segment_id == seg_id and (("UPPER" if m.tier == "UPPER" else "BASE_TALL") == grp_key)]
    other_mods = [m for m in new_spec.modules if m not in seg_mods]
    anchor_pos = next(i for i, m in enumerate(seg_mods) if m.id == anchor_module_id)

    locked_set = set(locked_ids or [])
    shrunk, leftover = _shrink_segment_modules(seg_mods, need_mm=w_add, locked_set=locked_set, prefer_id=None)
    if leftover > 1.0:
        raise ValueError(
            f"Nhánh {seg_id} không đủ khoảng trống để thêm khoang {role_u} ({int(round(w_add))}mm) "
            f"(thiếu {int(round(leftover))}mm — hãy mở khóa bớt khoang hoặc giảm rộng khoang mới)."
        )

    existing_ids = {m.id for m in new_spec.modules}
    seq = 1
    new_id = f"{seg_id}_{tier_new[0]}_{role_u}_ADD_{seq}"
    while new_id in existing_ids:
        seq += 1
        new_id = f"{seg_id}_{tier_new[0]}_{role_u}_ADD_{seq}"

    ov: Dict[str, Any] = {}
    if role_u == "OVEN_BASE":
        ov["oven_height"] = float(oven_height or 380.0)
    elif role_u == "TALL_PANTRY":
        ov = {
            "pantry_depth": float(pantry_depth or 600.0),
            "pantry_door_style": str(pantry_door_style or "SOLID").upper(),
            "pantry_interior": str(pantry_interior or "SHELVES_5").upper(),
        }

    new_mod = ModuleSpec(
        id=new_id,
        segment_id=seg_id,
        tier=tier_new,
        role=role_u,
        width=w_add,
        door_count=(
            0
            if role_u in {"DISHWASHER", "COOKTOP", "POT_DRAWER", "KNIFE_BOARD", "PULLOUT_SPICE", "OVEN_BASE", "FRIDGE", "OPEN_SHELF", "END_CURVED_SHELF"}
            else (2 if (w_add >= 700.0 if role_u == "TALL_PANTRY" else w_add >= 550.0) else 1)
        ),
        drawer_count=(
            2 if role_u in {"COOKTOP", "POT_DRAWER"}
            else (1 if role_u in {"KNIFE_BOARD", "PULLOUT_SPICE", "OVEN_BASE"} else 0)
        ),
        module_overrides=ov,
    )
    _attach_catalog_code(new_mod, brand=brand, base_dir=base_dir)

    ins_idx = min(len(shrunk), anchor_pos + (0 if str(position).upper() == "BEFORE" else 1))
    shrunk.insert(ins_idx, new_mod)
    new_spec.modules = other_mods + shrunk

    for m in shrunk:
        m.door_count = _auto_door_count_for_module(new_spec, m)
        _attach_catalog_code(m, brand=brand, base_dir=base_dir)

    if new_spec.cabinet_type == "kitchen" and grp_key == "BASE_TALL":
        _rebuild_kitchen_upper_for_segment(new_spec, seg_id, brand=brand, base_dir=base_dir)
    elif new_spec.cabinet_type == "wardrobe" and grp_key == "BASE_TALL":
        _rebuild_wardrobe_upper_modules(new_spec)

    return new_spec, new_id
