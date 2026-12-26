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

from agents.catalog_loader import find_best_item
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
    if role_u == "COOKTOP":
        # Khoang bếp từ dưới dùng mã bếp từ cho lỗ khoét; phụ kiện dưới là 2 ngăn kéo xoong nồi
        lookup_role = "COOKTOP"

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
) -> List[ModuleSpec]:
    """Sinh dãy bếp trên khóa trùng tim ±0.0mm với SINK (DISH_RACK) và COOKTOP (HOOD)."""
    cursor = 0.0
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
        # Giá bát ưu tiên rộng đúng bằng chậu rửa để thẳng mạch cánh đứng & trùng tim 0.0mm
        anchors.append((sx0, sx1, "DISH_RACK", smod.id))

    if cooktop_bounds is not None:
        cx0, cx1, cmod = cooktop_bounds
        c_center = 0.5 * (cx0 + cx1)
        c_w = cx1 - cx0

        # Chọn bề rộng khoang hút mùi sao cho: trùng tim c_center, không đụng anchor khác,
        # và không tạo khe vụn < 200mm ở hai bên.
        chosen_hx0, chosen_hx1 = cx0, cx1
        for cand_w in (700.0, c_w, 900.0):
            hx0 = c_center - 0.5 * cand_w
            hx1 = c_center + 0.5 * cand_w
            if hx0 < -1e-6 or hx1 > total_width + 1e-6:
                continue
            # Kiểm tra khe trái/phải mép tường
            left_wall_gap = hx0
            right_wall_gap = total_width - hx1
            if (0.0 < left_wall_gap < MIN_KITCHEN_MODULE_W) or (
                0.0 < right_wall_gap < MIN_KITCHEN_MODULE_W
            ):
                continue
            # Kiểm tra va chạm / khe vụn với DISH_RACK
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
            upper_mods.extend(fillers)
            seq += len(fillers)
        aw = _round_mm(ax1 - ax0)
        mod = ModuleSpec(
            id=f"U_{role}_{seq}",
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
        upper_mods.extend(fillers)

    # Khóa chính xác tổng rộng == total_width (0.01mm) trên khoang UPPER_STORAGE gần nhất (không làm lệch tim neo)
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

    def _w(role: str, default: float) -> float:
        if role in locked_widths:
            return float(locked_widths[role])
        return float(default)

    # Kích thước khởi tạo hợp lý theo tổng dài tường
    compact = total_width < 2600.0
    dw_w = _w("DISHWASHER", 600.0) if has_dw else 0.0
    sink_default = 700.0 if compact else (900.0 if (wide_mode and total_width >= 3200.0) else 800.0)
    cook_default = 700.0 if compact else 800.0
    sink_w = _w("SINK", sink_default)
    cook_w = _w("COOKTOP", cook_default)

    # Lõi bắt buộc: [DISHWASHER?] + [SINK] + [BUFFER?] + [COOKTOP]
    core_w = dw_w + sink_w + cook_w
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

    # Ghép trình tự công năng chuẩn: [extra_left] -> [DISHWASHER?] -> [SINK] -> [BUFFER] -> [COOKTOP] -> [extra_right]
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
    ordered.extend(extra_right)

    # Khóa chính xác tổng rộng == total_width
    raw_sum = sum(w for _, w in ordered)
    adj = _round_mm(total_width - raw_sum)
    if abs(adj) > 1e-6 and ordered:
        for idx in range(len(ordered) - 1, -1, -1):
            r_name, r_val = ordered[idx]
            if r_name not in locked_widths and r_val + adj >= MIN_KITCHEN_MODULE_W:
                ordered[idx] = (r_name, _round_mm(r_val + adj))
                break
        else:
            r_name, r_val = ordered[-1]
            ordered[-1] = (r_name, _round_mm(r_val + adj))

    modules: List[ModuleSpec] = []
    for idx, (role, w) in enumerate(ordered, start=1):
        w_clean = _round_mm(w)
        mod = ModuleSpec(
            id=f"B_{role}_{idx}",
            segment_id=segment_id,
            tier="BASE",
            role=role,
            width=w_clean,
            door_count=0 if role in {"DISHWASHER", "COOKTOP", "POT_DRAWER", "KNIFE_BOARD", "PULLOUT_SPICE"} else (2 if w_clean >= 550.0 else 1),
            drawer_count=2 if role in {"COOKTOP", "POT_DRAWER"} else (1 if role in {"KNIFE_BOARD", "PULLOUT_SPICE"} else 0),
        )
        _attach_catalog_code(mod, brand=brand, custom_items=custom_items, base_dir=base_dir)
        modules.append(mod)

    return modules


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
) -> Dict[str, CabinetSpec]:
    features = list(required_features) if required_features else [
        "SINK",
        "COOKTOP",
        "KNIFE_BOARD",
        "PULLOUT_SPICE",
        "RICE_BIN",
    ]
    locked = {k.strip().upper(): float(v) for k, v in (locked_widths or {}).items()}
    has_dw = any(f.strip().upper() == "DISHWASHER" for f in features)
    counter_h = 850.0 if has_dw else 820.0
    seg_id = "SEG_1"

    results: Dict[str, CabinetSpec] = {}
    for variant, wide_mode in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        base_mods = _plan_kitchen_base(
            total_width=total_width,
            features=features,
            locked_widths=locked,
            wide_mode=wide_mode,
            segment_id=seg_id,
            brand=brand,
            custom_items=custom_items,
            base_dir=base_dir,
        )
        upper_mods = _build_aligned_upper_modules(
            base_modules=base_mods,
            total_width=total_width,
            segment_id=seg_id,
            brand=brand,
            wide_mode=wide_mode,
            custom_items=custom_items,
            base_dir=base_dir,
        )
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
            overrides=CabinetOverrides(counter_height=counter_h),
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


def _solve_wardrobe(
    total_width: float,
    depth: float,
    height: float,
    brand: str,
    required_features: Optional[List[str]],
    custom_items: Optional[Dict[str, str]],
    base_dir: Optional[Path],
) -> Dict[str, CabinetSpec]:
    feat_set = {f.strip().upper() for f in (required_features or [])}
    seg_id = "SEG_1"
    results: Dict[str, CabinetSpec] = {}

    for variant, prefer_even in (("PA1_BALANCED", False), ("PA2_WIDE_BAYS", True)):
        n_doors = _choose_wardrobe_door_count(total_width, prefer_even=prefer_even)
        door_w = total_width / n_doors

        # Gom cánh thành các khoang 2 cánh + tối đa 1 khoang 1 cánh nếu lẻ
        bay_doors: List[int] = []
        rem_d = n_doors
        while rem_d >= 2:
            bay_doors.append(2)
            rem_d -= 2
        if rem_d == 1:
            bay_doors.append(1)

        base_mods: List[ModuleSpec] = []
        upper_mods: List[ModuleSpec] = []
        acc_w = 0.0
        for idx, dc in enumerate(bay_doors, start=1):
            w = _round_mm(total_width - acc_w) if idx == len(bay_doors) else _round_mm(dc * door_w)
            acc_w += w

            if idx == 1:
                role = "HANGING_LONG"
                inner_drw = 0
            elif idx == 2:
                role = "HANGING_DOUBLE"
                inner_drw = 2
            elif dc == 1 or idx == len(bay_doors):
                role = "FOLDING"
                inner_drw = 0
            else:
                role = "HANGING_LONG"
                inner_drw = 0

            hw_code: Optional[str] = None
            if "TROUSER_RACK" in feat_set and idx == 2:
                item = find_best_item("TROUSER_RACK", cabinet_w=w, brand=brand, base_dir=base_dir)
                if item is not None:
                    hw_code = item.code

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
                )
            )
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
                        base_depth=float(depth),
                        upper_depth=float(depth),
                    )
                ],
            ),
            overrides=CabinetOverrides(total_height=float(height)),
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
) -> Dict[str, CabinetSpec]:
    """Sinh 2 phương án `CabinetSpec` (`PA1_BALANCED`, `PA2_WIDE_BAYS`) cân tim cho Tủ Bếp hoặc Tủ Áo."""
    ctype = str(cabinet_type).strip().lower()
    if ctype == "kitchen":
        return _solve_kitchen(
            total_width=float(total_width),
            base_depth=float(depth) if depth is not None else 600.0,
            upper_depth=350.0,
            height=float(height),
            brand=brand,
            required_features=required_features,
            locked_widths=locked_widths,
            custom_items=custom_items,
            base_dir=base_dir,
        )
    if ctype == "wardrobe":
        return _solve_wardrobe(
            total_width=float(total_width),
            depth=float(depth) if depth is not None else 600.0,
            height=float(height),
            brand=brand,
            required_features=required_features,
            custom_items=custom_items,
            base_dir=base_dir,
        )
    raise ValueError(f"Auto-Solver GĐ 1 hỗ trợ 'kitchen' và 'wardrobe' (nhận: {cabinet_type!r}).")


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
    tier_mods = [m for m in new_spec.modules if m.tier == target.tier]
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
            if new_spec.cabinet_type == "kitchen" and m.role not in {
                "DISHWASHER",
                "COOKTOP",
                "POT_DRAWER",
                "KNIFE_BOARD",
                "PULLOUT_SPICE",
            }:
                m.door_count = 2 if m.width >= 550.0 else 1
            _attach_catalog_code(m, brand=brand, base_dir=base_dir)

    total_w = float(new_spec.placement.segments[0].length)
    seg_id = new_spec.placement.segments[0].id

    if new_spec.cabinet_type == "kitchen" and target.tier == "BASE":
        base_mods = [m for m in new_spec.modules if m.tier == "BASE"]
        new_upper = _build_aligned_upper_modules(
            base_modules=base_mods,
            total_width=total_w,
            segment_id=seg_id,
            brand=brand,
            wide_mode=False,
            base_dir=base_dir,
        )
        new_spec.modules = base_mods + new_upper
    elif new_spec.cabinet_type == "wardrobe" and target.tier == "BASE":
        base_mods = [m for m in new_spec.modules if m.tier == "BASE"]
        upper_mods = [m for m in new_spec.modules if m.tier == "UPPER"]
        for bm, um in zip(base_mods, upper_mods):
            um.width = bm.width
            um.door_count = bm.door_count

    return new_spec
