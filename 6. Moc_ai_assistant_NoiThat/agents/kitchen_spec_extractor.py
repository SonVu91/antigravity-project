"""Trích xuất quy cách sản xuất tủ bếp từ JSON dump SketchUp ABF (phân tích hình học 3D).

Hỗ trợ phân tích từng file bếp và gộp nhiều file bếp sản xuất để rút ra quy cách chung của xưởng:
1. Cao độ & kích thước tổng thể từng tầng (kèm quy đổi mặt đá 20mm + lợi giả đá 40mm + hạ cánh 30mm).
2. Cách chia khoang & kết cấu thùng (hồi đơn/hồi kép, hậu soi rãnh/ốp sau, xà giằng, vật liệu chống nước).
3. Quy cách cánh, ngăn kéo & khe hở (rộng cánh, cao cánh, khe hở 3D, vát cạnh ABF, ngăn kéo).
4. Góc chữ L, nẹp tường (filler), hồi lộ & khoang thiết bị (tủ lạnh, hút mùi, khoang chậu rửa).

Nguyên tắc bất biến:
- Chỉ đọc và đối chiếu không xâm lấn; KHÔNG tự động ghi đè config/furniture_standards.json.
- Mọi thông số lệch chuẩn GĐ 1 đều gắn cờ DIFF_NEED_APPROVAL để người dùng duyệt trước.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class StoneConvention:
    """Quy ước mặt đá & lợi giả đá không vẽ trong file sản xuất .skp."""

    stone_thickness_mm: float = 20.0
    stone_apron_height_mm: float = 40.0
    door_drop_below_apron_mm: float = 30.0

    @property
    def apron_overlap_carcass_mm(self) -> float:
        return max(0.0, self.stone_apron_height_mm - self.stone_thickness_mm)

    @property
    def expected_door_drop_below_carcass_mm(self) -> float:
        return self.apron_overlap_carcass_mm + self.door_drop_below_apron_mm

    @property
    def expected_door_drop_below_stone_top_mm(self) -> float:
        return self.stone_apron_height_mm + self.door_drop_below_apron_mm


DEFAULT_STONE_CONVENTION = StoneConvention()

_IGNORE_LAYER_KEYWORDS = ("tuong", "abf_soi", "abf_led")
_IGNORE_BOARD_NAMES = ("_abf_intersect", "abf_led7")
_WATERPROOF_MAT_KEYWORDS = ("nhua", "picomat", "wpb", "pvc")


def _round_half(val: float) -> float:
    return round(float(val) * 2.0) / 2.0


def _round_1(val: float) -> float:
    return round(float(val), 1)


def _mode_value(values: List[float], step: float = 1.0) -> Optional[float]:
    if not values:
        return None
    buckets = Counter(round(float(v) / step) * step for v in values)
    top_val, _ = sorted(buckets.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    return round(top_val, 1)


def _zone_of(board: Dict[str, Any]) -> str:
    candidates = [board.get("name", ""), board.get("definition_name", "")] + list(
        board.get("parent_path") or []
    )
    for raw in candidates:
        m = re.match(r"^__\d+\.\s*(.+)$", str(raw).strip())
        if m:
            return m.group(1).strip()
    return "<unlabeled>"


def _board_geom(board: Dict[str, Any]) -> Tuple[str, float, float, float, float, List[float]]:
    bb = [float(x) for x in board["world_bbox_mm"]]
    dx = max(0.0, bb[3] - bb[0])
    dy = max(0.0, bb[4] - bb[1])
    dz = max(0.0, bb[5] - bb[2])
    dims = sorted([("X", dx), ("Y", dy), ("Z", dz)], key=lambda item: item[1])
    normal_axis, thickness = dims[0]
    return normal_axis, round(thickness, 1), round(dx, 1), round(dy, 1), round(dz, 1), bb


def _is_ignored_board(board: Dict[str, Any]) -> bool:
    pp = " ".join(str(p) for p in (board.get("parent_path") or []))
    if "__ABF_Nesting" in pp:
        return True
    lt = str(board.get("layer_tag") or "").lower()
    nm = str(board.get("name") or "").lower()
    if any(k in lt for k in _IGNORE_LAYER_KEYWORDS):
        return True
    if nm in _IGNORE_BOARD_NAMES:
        return True
    bb = board.get("world_bbox_mm")
    if not isinstance(bb, list) or len(bb) != 6:
        return True
    return False


def _is_kitchen_zone(zone: str) -> bool:
    zl = zone.lower()
    if "an đào" in zl or "an dao" in zl:
        return False
    return any(
        k in zl
        for k in (
            "bep duoi",
            "bếp dưới",
            "bep tren",
            "bếp trên",
            "tu lanh",
            "tủ lạnh",
            "tu kho",
            "tủ kho",
            "ban dao",
            "bàn đảo",
        )
    )


def _classify_zone(zone: str) -> str:
    zl = zone.lower()
    if "an đào" in zl or "an dao" in zl:
        return "other"
    if "bep tren" in zl or "bếp trên" in zl:
        return "upper"
    if "bep duoi" in zl or "bếp dưới" in zl:
        return "base"
    if "tu lanh" in zl or "tủ lạnh" in zl or "tu kho" in zl or "tủ kho" in zl:
        return "fridge_tall"
    if "ban dao" in zl or "bàn đảo" in zl:
        return "island"
    if zl == "canh":
        return "door_shared"
    return "other"


def _bbox_xy_distance(bb1: List[float], bb2: List[float]) -> float:
    dx = max(0.0, bb1[0] - bb2[3], bb2[0] - bb1[3])
    dy = max(0.0, bb1[1] - bb2[4], bb2[1] - bb1[4])
    return (dx * dx + dy * dy) ** 0.5


def _merge_bbox(boards: List[Dict[str, Any]]) -> Optional[List[float]]:
    if not boards:
        return None
    xs0 = [float(b["world_bbox_mm"][0]) for b in boards]
    ys0 = [float(b["world_bbox_mm"][1]) for b in boards]
    zs0 = [float(b["world_bbox_mm"][2]) for b in boards]
    xs1 = [float(b["world_bbox_mm"][3]) for b in boards]
    ys1 = [float(b["world_bbox_mm"][4]) for b in boards]
    zs1 = [float(b["world_bbox_mm"][5]) for b in boards]
    return [min(xs0), min(ys0), min(zs0), max(xs1), max(ys1), max(zs1)]


def _extract_edge_band_styles(boards: List[Dict[str, Any]]) -> List[str]:
    styles: Counter[str] = Counter()
    for b in boards:
        for attr_key in ("instance_attrs", "definition_attrs"):
            ad = b.get(attr_key) or {}
            abf = ad.get("ABF") if isinstance(ad, dict) else None
            if isinstance(abf, dict):
                eb = abf.get("edge-band-types")
                if isinstance(eb, list):
                    for item in eb:
                        if isinstance(item, str) and not item.startswith("#") and item.strip():
                            styles[item.strip()] += 1
    return [k for k, _ in styles.most_common(5)]


def _analyze_dividers_and_compartments(
    boards: List[Dict[str, Any]],
    z_min_filter: float,
    z_max_filter: float,
    min_height: float,
    max_height: float,
    min_depth: float = 200.0,
) -> Dict[str, Any]:
    """Phân tích vách đứng chia khoang trong một dải cao độ Z."""
    dividers: List[Tuple[str, List[float], float, float]] = []
    for b in boards:
        ax, t, dx, dy, dz, bb = _board_geom(b)
        if ax not in ("X", "Y"):
            continue
        if not (10.0 <= t <= 26.0):
            continue
        if not (min_height <= dz <= max_height):
            continue
        z_mid = (bb[2] + bb[5]) * 0.5
        if not (z_min_filter <= z_mid <= z_max_filter):
            continue
        depth = dy if ax == "X" else dx
        if depth < min_depth:
            continue
        dividers.append((ax, bb, depth, dz))

    single_gaps: List[float] = []
    double_pairs = 0
    depths: List[float] = []

    for axis in ("X", "Y"):
        sub = [dv for dv in dividers if dv[0] == axis]
        if not sub:
            continue
        for dv in sub:
            depths.append(dv[2])
        idx = 0 if axis == "X" else 1
        other = 1 - idx
        sub.sort(key=lambda dv: dv[1][idx])
        for i in range(len(sub) - 1):
            b1 = sub[i][1]
            b2 = sub[i + 1][1]
            ov_other = min(b1[other + 3], b2[other + 3]) - max(b1[other], b2[other])
            ov_z = min(b1[5], b2[5]) - max(b1[2], b2[2])
            if ov_other >= 120.0 and ov_z >= min_height * 0.5:
                g = _round_1(b2[idx] - b1[idx + 3])
                if -1.5 <= g <= 3.5:
                    double_pairs += 1
                elif 120.0 <= g <= 1400.0:
                    single_gaps.append(g)

    total_pairs = len(single_gaps) + double_pairs
    if total_pairs == 0:
        carcass_style = "UNKNOWN"
    elif double_pairs == 0 or double_pairs <= max(1, int(total_pairs * 0.2)):
        carcass_style = "SINGLE_DIVIDER_CONTINUOUS"  # Thùng liền / hồi đơn
    elif double_pairs >= total_pairs * 0.5:
        carcass_style = "DOUBLE_DIVIDER_MODULAR"  # Thùng rời module / hồi kép
    else:
        carcass_style = "HYBRID"

    return {
        "divider_count": len(dividers),
        "double_side_pairs": double_pairs,
        "carcass_style": carcass_style,
        "depth_mode_mm": _mode_value(depths, step=5.0),
        "depths_mm": sorted({round(d) for d in depths}),
        "clear_compartment_widths_mm": sorted(single_gaps),
    }


def _analyze_door_band(doors: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Phân tích chiều rộng, chiều cao, khe hở giữa các cánh trong 1 tầng."""
    if not doors:
        return {
            "count": 0,
            "widths_mm": [],
            "width_min_mm": None,
            "width_max_mm": None,
            "width_mode_mm": None,
            "height_mode_mm": None,
            "z_min_mode_mm": None,
            "z_max_mode_mm": None,
            "gaps_3d_mm": [],
            "gap_3d_mode_mm": None,
        }

    widths: List[float] = []
    heights: List[float] = []
    zmins: List[float] = []
    zmaxs: List[float] = []
    by_axis: Dict[str, List[Tuple[List[float], float]]] = defaultdict(list)

    for b in doors:
        ax, t, dx, dy, dz, bb = _board_geom(b)
        if ax not in ("X", "Y"):
            continue
        w = dy if ax == "X" else dx
        if w < 120.0:
            continue
        widths.append(_round_1(w))
        heights.append(_round_1(dz))
        zmins.append(_round_1(bb[2]))
        zmaxs.append(_round_1(bb[5]))
        by_axis[ax].append((bb, w))

    gaps: List[float] = []
    for ax, items in by_axis.items():
        coord_idx = 1 if ax == "X" else 0
        plane_idx = 0 if ax == "X" else 1
        # Gom các cánh cùng mặt phẳng cửa (sai số <= 40mm)
        items.sort(key=lambda it: it[0][coord_idx])
        for i in range(len(items)):
            bb1 = items[i][0]
            # Tìm cánh gần nhất tiếp theo trên cùng mặt phẳng và cùng dải Z
            best_gap: Optional[float] = None
            for j in range(i + 1, len(items)):
                bb2 = items[j][0]
                if abs(bb2[plane_idx] - bb1[plane_idx]) > 40.0:
                    continue
                ov_z = min(bb1[5], bb2[5]) - max(bb1[2], bb2[2])
                if ov_z < 80.0:
                    continue
                g = _round_1(bb2[coord_idx] - bb1[coord_idx + 3])
                if -1.0 <= g <= 15.0:
                    if best_gap is None or g < best_gap:
                        best_gap = g
            if best_gap is not None:
                gaps.append(max(0.0, best_gap))

    return {
        "count": len(widths),
        "widths_mm": sorted(widths),
        "width_min_mm": min(widths) if widths else None,
        "width_max_mm": max(widths) if widths else None,
        "width_mode_mm": _mode_value(widths, step=5.0),
        "height_mode_mm": _mode_value(heights, step=1.0),
        "z_min_mode_mm": _mode_value(zmins, step=1.0),
        "z_max_mode_mm": _mode_value(zmaxs, step=1.0),
        "gaps_3d_mm": sorted(gaps),
        "gap_3d_mode_mm": _mode_value(gaps, step=0.5),
    }


def analyze_kitchen_dump(
    dump_data: Dict[str, Any],
    source_name: str,
    stone: StoneConvention = DEFAULT_STONE_CONVENTION,
) -> Dict[str, Any]:
    """Phân tích toàn diện quy cách sản xuất từ 1 JSON dump bếp."""
    raw_boards = list(dump_data.get("boards") or [])

    # Kiểm tra dấu hiệu soi rãnh hậu & rãnh LED từ toàn bộ file
    has_soi_groove = any(
        "abf_soi" in str(b.get("layer_tag") or "").lower() for b in raw_boards
    )
    has_led_groove = any(
        "abf_led" in str(b.get("layer_tag") or "").lower()
        or str(b.get("name") or "").lower() == "abf_led7"
        for b in raw_boards
    )

    clean_boards = [b for b in raw_boards if not _is_ignored_board(b)]

    # Phân loại ván theo zone bếp
    base_boards: List[Dict[str, Any]] = []
    upper_boards: List[Dict[str, Any]] = []
    fridge_boards: List[Dict[str, Any]] = []
    door_candidates: List[Dict[str, Any]] = []
    drawer_boards: List[Dict[str, Any]] = []

    for b in clean_boards:
        z = _zone_of(b)
        cat = _classify_zone(z)
        lt = str(b.get("layer_tag") or "").lower()

        if "ngan keo" in lt:
            drawer_boards.append(b)
            continue

        is_door_layer = "canh" in lt or cat == "door_shared"
        if is_door_layer:
            door_candidates.append(b)
            continue

        if cat == "base":
            base_boards.append(b)
        elif cat == "upper":
            upper_boards.append(b)
        elif cat == "fridge_tall":
            fridge_boards.append(b)

    # Bounding box bếp chính để lọc các cánh/ngăn kéo thuộc cụm bếp (loại tủ phòng khách/tủ rượu xa bếp)
    kitchen_anchor_bbox = _merge_bbox(base_boards + upper_boards + fridge_boards)
    kitchen_doors: List[Dict[str, Any]] = []
    if kitchen_anchor_bbox is not None:
        for b in door_candidates:
            if _bbox_xy_distance(b["world_bbox_mm"], kitchen_anchor_bbox) <= 250.0:
                kitchen_doors.append(b)
    else:
        kitchen_doors = door_candidates

    kitchen_drawers: List[Dict[str, Any]] = []
    if kitchen_anchor_bbox is not None:
        for b in drawer_boards:
            if _bbox_xy_distance(b["world_bbox_mm"], kitchen_anchor_bbox) <= 250.0:
                kitchen_drawers.append(b)
    else:
        kitchen_drawers = drawer_boards

    # 1. Độ dày ván & vật liệu trong cụm bếp
    all_kitchen_boards = base_boards + upper_boards + fridge_boards + kitchen_doors + kitchen_drawers
    thickness_counter: Counter[float] = Counter()
    waterproof_boards = 0
    for b in all_kitchen_boards:
        sdims = b.get("sorted_dims_mm")
        if isinstance(sdims, list) and sdims:
            thickness_counter[_round_half(float(sdims[0]))] += 1
        mat = str(b.get("material_name") or "").lower()
        if any(k in mat for k in _WATERPROOF_MAT_KEYWORDS):
            waterproof_boards += 1

    primary_t = None
    back_t = None
    for t_val, _cnt in thickness_counter.most_common():
        if primary_t is None and 15.0 <= t_val <= 20.0:
            primary_t = t_val
        if back_t is None and 5.0 <= t_val <= 12.0:
            back_t = t_val

    # 2. Cao độ bếp dưới (Floor, Plinth, Carcass Top, Stone conversion)
    base_zmins = [float(b["world_bbox_mm"][2]) for b in base_boards if float(b["world_bbox_mm"][2]) <= 50.0]
    floor_z = _mode_value(base_zmins, step=1.0) or 0.0

    # Đỉnh thùng dưới: lấy mode của zmax trong dải 750..920mm (tương đối theo floor_z)
    base_top_candidates = [
        float(b["world_bbox_mm"][5]) - floor_z
        for b in base_boards
        if 750.0 <= (float(b["world_bbox_mm"][5]) - floor_z) <= 920.0
    ]
    base_carcass_height = _mode_value(base_top_candidates, step=1.0)

    # Len chân (plinth): tìm đáy thùng ngang lớn hoặc tấm len đứng ở z0 ≈ floor_z và z1 trong 45..140mm
    plinth_candidates: List[float] = []
    for b in base_boards:
        ax, t, dx, dy, dz, bb = _board_geom(b)
        z0 = bb[2] - floor_z
        z1 = bb[5] - floor_z
        if ax == "Z" and 45.0 <= z0 <= 140.0 and max(dx, dy) >= 250.0:
            plinth_candidates.append(z0)
        elif ax in ("X", "Y") and abs(z0) <= 5.0 and 45.0 <= z1 <= 140.0 and max(dx, dy) >= 200.0:
            plinth_candidates.append(z1)
    plinth_height = _mode_value(plinth_candidates, step=1.0)

    # Xà giằng đỉnh thùng dưới (top rails)
    top_rail_heights: List[float] = []
    if base_carcass_height is not None:
        for b in base_boards:
            ax, t, dx, dy, dz, bb = _board_geom(b)
            z1 = bb[5] - floor_z
            if ax in ("X", "Y") and abs(z1 - base_carcass_height) <= 10.0 and 40.0 <= dz <= 120.0:
                top_rail_heights.append(dz)

    # Quy đổi mặt đá 20mm + lợi giả đá 40mm + hạ cánh 30mm
    finished_counter_h = (
        _round_1(base_carcass_height + stone.stone_thickness_mm)
        if base_carcass_height is not None
        else None
    )
    apron_bottom_h = (
        _round_1(finished_counter_h - stone.stone_apron_height_mm)
        if finished_counter_h is not None
        else None
    )
    expected_base_door_top = (
        _round_1(apron_bottom_h - stone.door_drop_below_apron_mm)
        if apron_bottom_h is not None
        else None
    )

    # 3. Cao độ tủ trên tầng 1 & tầng 2 (kịch trần) — ưu tiên tấm ngang ngoài (ax == "Z") để không bị lệch độ dày ván 17mm
    upper_t1_bot_horiz = [
        float(b["world_bbox_mm"][2]) - floor_z
        for b in upper_boards
        if _board_geom(b)[0] == "Z"
        and min(_board_geom(b)[2], _board_geom(b)[3]) >= 200.0
        and 1250.0 <= (float(b["world_bbox_mm"][2]) - floor_z) <= 1650.0
    ]
    if not upper_t1_bot_horiz:
        upper_t1_bot_horiz = [
            float(b["world_bbox_mm"][2]) - floor_z
            for b in upper_boards
            if 1250.0 <= (float(b["world_bbox_mm"][2]) - floor_z) <= 1650.0
        ]
    upper_t1_bottom = _round_1(min(upper_t1_bot_horiz)) if upper_t1_bot_horiz else None

    # Đỉnh tầng 1: ưu tiên tấm ngang trên cùng của tầng 1 (sâu <= 420mm, z1 trong 2050..2400mm)
    upper_t1_top_horiz = [
        float(b["world_bbox_mm"][5]) - floor_z
        for b in upper_boards
        if _board_geom(b)[0] == "Z"
        and 200.0 <= min(_board_geom(b)[2], _board_geom(b)[3]) <= 430.0
        and 2050.0 <= (float(b["world_bbox_mm"][5]) - floor_z) <= 2400.0
    ]
    if not upper_t1_top_horiz:
        upper_t1_top_horiz = [
            float(b["world_bbox_mm"][5]) - floor_z
            for b in upper_boards
            if 2050.0 <= (float(b["world_bbox_mm"][5]) - floor_z) <= 2400.0
        ]
    upper_t1_top = _mode_value(upper_t1_top_horiz, step=5.0)
    upper_t1_height = (
        _round_1(upper_t1_top - upper_t1_bottom)
        if (upper_t1_top is not None and upper_t1_bottom is not None)
        else None
    )

    # Tầng 2 (kịch trần) & phào trần (top filler)
    upper_t2_top_cands: List[float] = []
    upper_max_z = max(
        ((float(b["world_bbox_mm"][5]) - floor_z) for b in upper_boards),
        default=None,
    )
    if upper_t1_top is not None:
        # Lọc các vách đứng/đỉnh thùng tầng 2 (trừ phào nhỏ sát trần)
        for b in upper_boards:
            ax, t, dx, dy, dz, bb = _board_geom(b)
            z0 = bb[2] - floor_z
            z1 = bb[5] - floor_z
            if z0 >= upper_t1_top - 25.0 and z1 > upper_t1_top + 150.0:
                if ax == "Z" and min(dx, dy) >= 250.0:
                    upper_t2_top_cands.append(z1)
    upper_t2_top = _mode_value(upper_t2_top_cands, step=5.0)
    upper_t2_height = (
        _round_1(upper_t2_top - upper_t1_top)
        if (upper_t2_top is not None and upper_t1_top is not None)
        else None
    )
    top_filler_h = (
        _round_1(upper_max_z - upper_t2_top)
        if (upper_max_z is not None and upper_t2_top is not None and upper_max_z - upper_t2_top >= 10.0)
        else 0.0
    )

    # Khoảng hở kính bếp (tính từ mặt đá hoàn thiện lên đáy tủ trên tầng 1)
    backsplash_h = (
        _round_1(upper_t1_bottom - finished_counter_h)
        if (upper_t1_bottom is not None and finished_counter_h is not None)
        else None
    )

    # 4. Chiều sâu & chia khoang từng tầng
    base_comp = _analyze_dividers_and_compartments(
        base_boards,
        z_min_filter=floor_z,
        z_max_filter=floor_z + (base_carcass_height or 900.0) + 20.0,
        min_height=450.0,
        max_height=920.0,
        min_depth=350.0,
    )
    upper_t1_comp = _analyze_dividers_and_compartments(
        upper_boards,
        z_min_filter=floor_z + (upper_t1_bottom or 1400.0) - 20.0,
        z_max_filter=floor_z + (upper_t1_top or 2350.0) + 20.0,
        min_height=450.0,
        max_height=1000.0,
        min_depth=250.0,
    )
    upper_t2_comp = _analyze_dividers_and_compartments(
        upper_boards,
        z_min_filter=floor_z + (upper_t1_top or 2200.0) - 20.0,
        z_max_filter=floor_z + (upper_max_z or 3200.0) + 20.0,
        min_height=200.0,
        max_height=900.0,
        min_depth=350.0,
    )

    # 5. Phân loại cánh theo tầng (cánh bếp dưới, cánh tầng 1, cánh tầng 2, cánh ngăn kéo, hút mùi)
    base_doors_full: List[Dict[str, Any]] = []
    base_drawer_fronts: List[Dict[str, Any]] = []
    upper_t1_doors: List[Dict[str, Any]] = []
    upper_t2_doors: List[Dict[str, Any]] = []
    hood_doors: List[Dict[str, Any]] = []
    filler_strips: List[float] = []

    for b in kitchen_doors:
        ax, t, dx, dy, dz, bb = _board_geom(b)
        if ax not in ("X", "Y"):
            continue
        w = dy if ax == "X" else dx
        z0 = bb[2] - floor_z
        z1 = bb[5] - floor_z
        # Nẹp góc / filler (hẹp 35..100mm, cao >= 500mm)
        if 35.0 <= w <= 100.0 and dz >= 500.0:
            filler_strips.append(_round_1(w))
            continue
        # Bỏ qua len chân/giằng nằm nhầm layer cánh (dz <= 100mm)
        if dz <= 100.0:
            continue

        if base_carcass_height is not None and z1 <= base_carcass_height + 15.0 and z0 >= 30.0:
            if dz >= 550.0:
                base_doors_full.append(b)
            elif 120.0 <= dz <= 420.0:
                base_drawer_fronts.append(b)
        elif upper_t1_bottom is not None and upper_t1_top is not None:
            if z0 >= upper_t1_bottom - 30.0 and z1 <= upper_t1_top + 20.0:
                # Kiểm tra cánh hút mùi: đáy cao hơn đáy tủ trên >= 40mm nhưng đỉnh ngang đỉnh tầng 1
                if (z0 - upper_t1_bottom) >= 40.0 and abs(z1 - upper_t1_top) <= 25.0 and dz >= 450.0:
                    hood_doors.append(b)
                elif dz >= 300.0:
                    upper_t1_doors.append(b)
            elif z0 >= upper_t1_top - 25.0 and z1 > upper_t1_top + 150.0:
                upper_t2_doors.append(b)

    base_door_stats = _analyze_door_band(base_doors_full)
    upper_t1_door_stats = _analyze_door_band(upper_t1_doors)
    upper_t2_door_stats = _analyze_door_band(upper_t2_doors)

    measured_base_door_top = (
        _round_1(base_door_stats["z_max_mode_mm"] - floor_z)
        if base_door_stats["z_max_mode_mm"] is not None
        else None
    )
    measured_base_door_bottom = (
        _round_1(base_door_stats["z_min_mode_mm"] - floor_z)
        if base_door_stats["z_min_mode_mm"] is not None
        else None
    )
    actual_drop_below_carcass = (
        _round_1(base_carcass_height - measured_base_door_top)
        if (base_carcass_height is not None and measured_base_door_top is not None)
        else None
    )
    actual_drop_below_apron = (
        _round_1(apron_bottom_h - measured_base_door_top)
        if (apron_bottom_h is not None and measured_base_door_top is not None)
        else None
    )

    # Phân tích mặt ngăn kéo (chiều cao & khe dọc giữa 2 mặt ngăn kéo)
    drawer_front_heights = sorted(
        {_round_1(b["world_bbox_mm"][5] - b["world_bbox_mm"][2]) for b in base_drawer_fronts}
    )
    drawer_v_gaps: List[float] = []
    # Ghép các mặt ngăn kéo chồng nhau trên cùng cột X/Y
    for i in range(len(base_drawer_fronts)):
        b1 = base_drawer_fronts[i]["world_bbox_mm"]
        for j in range(i + 1, len(base_drawer_fronts)):
            b2 = base_drawer_fronts[j]["world_bbox_mm"]
            ov_x = min(b1[3], b2[3]) - max(b1[0], b2[0])
            ov_y = min(b1[4], b2[4]) - max(b1[1], b2[1])
            if ov_x >= 100.0 and ov_y >= 10.0 or ov_y >= 100.0 and ov_x >= 10.0:
                g = min(abs(b2[2] - b1[5]), abs(b1[2] - b2[5]))
                if 0.0 <= g <= 45.0:
                    drawer_v_gaps.append(_round_1(g))

    # Hút mùi: độ nâng đáy khoang hút mùi so với đáy tủ trên tầng 1
    hood_lift_mm = None
    if hood_doors and upper_t1_bottom is not None:
        lifts = [_round_1((b["world_bbox_mm"][2] - floor_z) - upper_t1_bottom) for b in hood_doors]
        hood_lift_mm = _mode_value(lifts, step=5.0)

    # Khoang tủ lạnh
    fridge_clear_width = None
    fridge_depth = None
    fridge_clear_height = None
    tall_sides = []
    for b in fridge_boards:
        ax, t, dx, dy, dz, bb = _board_geom(b)
        if ax in ("X", "Y") and dz >= 1800.0 and 12.0 <= t <= 30.0:
            depth = dy if ax == "X" else dx
            if depth >= 500.0:
                tall_sides.append((ax, bb, depth))
    for ax in ("X", "Y"):
        sub = [ts for ts in tall_sides if ts[0] == ax]
        if len(sub) >= 2:
            idx = 0 if ax == "X" else 1
            sub.sort(key=lambda ts: ts[1][idx])
            for i in range(len(sub) - 1):
                span = _round_1(sub[i + 1][1][idx] - sub[i][1][idx + 3])
                if 650.0 <= span <= 1100.0:
                    fridge_clear_width = span
                    fridge_depth = _round_1(max(sub[i][2], sub[i + 1][2]))
                    break
    # Chiều cao lọt lòng tủ lạnh: tìm đáy ngang tủ trên tủ lạnh (1750..2350mm)
    fridge_shelf_zs = [
        _round_1(b["world_bbox_mm"][2] - floor_z)
        for b in fridge_boards
        if _board_geom(b)[0] == "Z" and 1750.0 <= (b["world_bbox_mm"][2] - floor_z) <= 2350.0
    ]
    if fridge_shelf_zs:
        fridge_clear_height = min(fridge_shelf_zs)

    # Kiểu bố cục (chữ L hay chữ I)
    door_axes = {_board_geom(b)[0] for b in (base_doors_full + upper_t1_doors) if _board_geom(b)[0] in ("X", "Y")}
    layout_shape = "L_OR_U_SHAPE" if len(door_axes) >= 2 else ("I_SHAPE" if len(door_axes) == 1 else "UNKNOWN")

    all_gaps = (
        base_door_stats["gaps_3d_mm"]
        + upper_t1_door_stats["gaps_3d_mm"]
        + upper_t2_door_stats["gaps_3d_mm"]
    )

    return {
        "source_name": source_name,
        "board_count_kitchen": len(all_kitchen_boards),
        "primary_board_thickness_mm": primary_t,
        "back_board_thickness_mm": back_t,
        "edge_band_styles": _extract_edge_band_styles(all_kitchen_boards),
        "stone_convention": {
            "stone_thickness_mm": stone.stone_thickness_mm,
            "stone_apron_height_mm": stone.stone_apron_height_mm,
            "door_drop_below_apron_mm": stone.door_drop_below_apron_mm,
            "expected_door_drop_below_carcass_mm": stone.expected_door_drop_below_carcass_mm,
        },
        "elevations_and_dimensions": {
            "floor_z_mm": floor_z,
            "plinth_height_mm": plinth_height,
            "base_carcass_height_mm": base_carcass_height,
            "finished_counter_height_mm": finished_counter_h,
            "apron_bottom_height_mm": apron_bottom_h,
            "measured_base_door_bottom_mm": measured_base_door_bottom,
            "measured_base_door_top_mm": measured_base_door_top,
            "expected_base_door_top_mm": expected_base_door_top,
            "actual_drop_below_carcass_mm": actual_drop_below_carcass,
            "actual_drop_below_apron_mm": actual_drop_below_apron,
            "backsplash_height_mm": backsplash_h,
            "upper_t1_bottom_mm": upper_t1_bottom,
            "upper_t1_top_mm": upper_t1_top,
            "upper_t1_height_mm": upper_t1_height,
            "upper_t2_height_mm": upper_t2_height,
            "top_filler_height_mm": top_filler_h,
            "total_height_mm": _round_1(upper_max_z) if upper_max_z is not None else None,
            "base_depth_mm": base_comp["depth_mode_mm"],
            "upper_t1_depth_mm": upper_t1_comp["depth_mode_mm"],
            "upper_t2_depth_mm": upper_t2_comp["depth_mode_mm"],
        },
        "carcass_and_compartments": {
            "base_carcass_style": base_comp["carcass_style"],
            "base_double_side_pairs": base_comp["double_side_pairs"],
            "base_clear_compartments_mm": base_comp["clear_compartment_widths_mm"],
            "upper_t1_carcass_style": upper_t1_comp["carcass_style"],
            "upper_t1_clear_compartments_mm": upper_t1_comp["clear_compartment_widths_mm"],
            "upper_t2_clear_compartments_mm": upper_t2_comp["clear_compartment_widths_mm"],
            "back_panel_construction": "GROOVED_ABF_SOI" if has_soi_groove else "SURFACE_MOUNTED",
            "has_led_groove": has_led_groove,
            "top_rail_height_mode_mm": _mode_value(top_rail_heights, step=5.0),
            "waterproof_board_count": waterproof_boards,
        },
        "doors_drawers_and_gaps": {
            "base_doors": base_door_stats,
            "upper_t1_doors": upper_t1_door_stats,
            "upper_t2_doors": upper_t2_door_stats,
            "overall_door_gap_3d_mode_mm": _mode_value(all_gaps, step=0.5),
            "drawer_front_heights_mm": drawer_front_heights,
            "drawer_vertical_gap_mode_mm": _mode_value(drawer_v_gaps, step=0.5),
        },
        "corners_fillers_and_appliances": {
            "layout_shape": layout_shape,
            "filler_widths_mm": sorted(set(filler_strips)),
            "filler_width_mode_mm": _mode_value(filler_strips, step=5.0),
            "hood_recess_lift_mm": hood_lift_mm,
            "fridge_clear_width_mm": fridge_clear_width,
            "fridge_depth_mm": fridge_depth,
            "fridge_clear_height_mm": fridge_clear_height,
        },
    }


def _extract_metric_path(report: Dict[str, Any], path: str) -> Any:
    cur: Any = report
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def aggregate_kitchen_specs(
    per_file_reports: List[Dict[str, Any]],
    gd1_standards: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Gộp nhiều báo cáo bếp: tính mode, dải min-max, chi tiết từng file và đối chiếu chuẩn GĐ 1."""
    gd1_global = (gd1_standards or {}).get("global") or {}
    gd1_kitchen = (gd1_standards or {}).get("kitchen") or {}

    metric_defs = [
        ("primary_board_thickness_mm", "Độ dày ván chính (mm)", 0.5, gd1_global.get("board_thickness")),
        ("back_board_thickness_mm", "Độ dày hậu tủ (mm)", 0.5, gd1_global.get("back_panel_thickness")),
        ("elevations_and_dimensions.plinth_height_mm", "Chiều cao len chân (mm)", 5.0, gd1_kitchen.get("plinth_height")),
        ("elevations_and_dimensions.base_carcass_height_mm", "Chiều cao thùng dưới (chưa đá) (mm)", 5.0, None),
        ("elevations_and_dimensions.finished_counter_height_mm", "Cao độ mặt đá hoàn thiện (+20mm đá) (mm)", 5.0, gd1_kitchen.get("counter_height")),
        ("elevations_and_dimensions.actual_drop_below_apron_mm", "Độ hạ cánh dưới so với đáy lợi đá 40mm (mm)", 1.0, 30.0),
        ("elevations_and_dimensions.actual_drop_below_carcass_mm", "Độ hạ cánh dưới so với đỉnh thùng dưới (mm)", 1.0, 50.0),
        ("elevations_and_dimensions.backsplash_height_mm", "Khoảng hở kính bếp (từ mặt đá lên tủ trên) (mm)", 5.0, gd1_kitchen.get("backsplash_height")),
        ("elevations_and_dimensions.upper_t1_height_mm", "Chiều cao tủ trên tầng 1 (mm)", 5.0, gd1_kitchen.get("upper_height")),
        ("elevations_and_dimensions.upper_t2_height_mm", "Chiều cao tủ trên tầng 2 kịch trần (mm)", 5.0, None),
        ("elevations_and_dimensions.top_filler_height_mm", "Chiều cao phào trần (mm)", 5.0, gd1_kitchen.get("top_filler")),
        ("elevations_and_dimensions.base_depth_mm", "Chiều sâu thùng dưới (mm)", 5.0, gd1_kitchen.get("base_depth")),
        ("elevations_and_dimensions.upper_t1_depth_mm", "Chiều sâu tủ trên tầng 1 (mm)", 5.0, gd1_kitchen.get("upper_depth")),
        ("elevations_and_dimensions.upper_t2_depth_mm", "Chiều sâu tủ trên tầng 2 (mm)", 5.0, None),
        ("doors_drawers_and_gaps.overall_door_gap_3d_mode_mm", "Khe hở cánh đo 3D (mm)", 0.5, gd1_kitchen.get("door_gap", gd1_global.get("door_gap"))),
        ("doors_drawers_and_gaps.base_doors.width_mode_mm", "Rộng cánh bếp dưới phổ biến (mm)", 5.0, None),
        ("doors_drawers_and_gaps.upper_t1_doors.width_mode_mm", "Rộng cánh tủ trên T1 phổ biến (mm)", 5.0, None),
        ("doors_drawers_and_gaps.drawer_vertical_gap_mode_mm", "Khe dọc giữa các mặt ngăn kéo / khe móc tay (mm)", 0.5, None),
        ("corners_fillers_and_appliances.filler_width_mode_mm", "Rộng nẹp góc / filler (mm)", 5.0, gd1_kitchen.get("corner_filler_base")),
        ("corners_fillers_and_appliances.hood_recess_lift_mm", "Độ nâng đáy khoang hút mùi (mm)", 5.0, None),
        ("corners_fillers_and_appliances.fridge_clear_width_mm", "Rộng lọt lòng khoang tủ lạnh (mm)", 10.0, None),
        ("corners_fillers_and_appliances.fridge_depth_mm", "Chiều sâu tủ lạnh (mm)", 5.0, None),
    ]

    aggregated_metrics: List[Dict[str, Any]] = []
    diff_count = 0

    for key_path, label, step, gd1_val in metric_defs:
        per_file: Dict[str, Any] = {}
        numeric_vals: List[float] = []
        for rep in per_file_reports:
            val = _extract_metric_path(rep, key_path)
            per_file[rep["source_name"]] = val
            if isinstance(val, (int, float)):
                numeric_vals.append(float(val))

        proposed_mode = _mode_value(numeric_vals, step=step) if numeric_vals else None
        min_v = _round_1(min(numeric_vals)) if numeric_vals else None
        max_v = _round_1(max(numeric_vals)) if numeric_vals else None

        tol = 0.05 if "thickness" in key_path else 1.0
        if gd1_val is None:
            status = "NEW_PROPOSAL" if proposed_mode is not None else "MISSING"
        elif proposed_mode is None:
            status = "MISSING"
        elif abs(float(proposed_mode) - float(gd1_val)) <= tol:
            status = "MATCH"
        else:
            status = "DIFF_NEED_APPROVAL"
            diff_count += 1

        aggregated_metrics.append(
            {
                "key": key_path,
                "label": label,
                "proposed_mode_mm": proposed_mode,
                "min_mm": min_v,
                "max_mm": max_v,
                "gd1_standard_mm": gd1_val,
                "status": status,
                "per_file": per_file,
            }
        )

    # Tổng hợp kết cấu phi số
    base_styles = Counter(
        r["carcass_and_compartments"]["base_carcass_style"] for r in per_file_reports
    )
    back_styles = Counter(
        r["carcass_and_compartments"]["back_panel_construction"] for r in per_file_reports
    )

    return {
        "file_count": len(per_file_reports),
        "files": [r["source_name"] for r in per_file_reports],
        "diff_need_approval_count": diff_count,
        "structural_summary": {
            "base_carcass_style_mode": base_styles.most_common(1)[0][0] if base_styles else "UNKNOWN",
            "back_panel_construction_mode": back_styles.most_common(1)[0][0] if back_styles else "UNKNOWN",
            "waterproof_used_in_files": [
                r["source_name"]
                for r in per_file_reports
                if r["carcass_and_compartments"]["waterproof_board_count"] > 0
            ],
            "led_groove_used_in_files": [
                r["source_name"]
                for r in per_file_reports
                if r["carcass_and_compartments"]["has_led_groove"]
            ],
        },
        "metrics": aggregated_metrics,
        "per_file_reports": per_file_reports,
    }


def render_kitchen_spec_markdown(aggregated: Dict[str, Any]) -> str:
    """Sinh báo cáo Markdown đối chiếu quy cách sản xuất bếp chờ người dùng duyệt."""
    files = aggregated.get("files") or []
    lines: List[str] = [
        "# Báo Cáo Phân Tích Quy Cách Sản Xuất Tủ Bếp (Từ File `.skp` Thực Tế)",
        "",
        f"- **Số file bếp phân tích:** {aggregated.get('file_count', 0)} ({', '.join(files)})",
        "- **Quy ước mặt đá áp dụng:** Đá dày `20mm` + Lợi giả đá nhìn dày `40mm` (che `20mm` đỉnh thùng dưới) + Cánh dưới hạ `30mm` dưới đáy lợi đá (`= 50mm` dưới đỉnh thùng dưới / `70mm` dưới mặt đá hoàn thiện).",
        f"- **Số thông số lệch chuẩn GĐ 1 cần duyệt (`DIFF_NEED_APPROVAL`):** `{aggregated.get('diff_need_approval_count', 0)}`",
        "- **Trạng thái áp dụng:** *Chưa ghi đè vào `config/furniture_standards.json` — chờ anh duyệt từng mục.*",
        "",
        "## 1. Bảng Tổng Hợp Đề Xuất Chuẩn Xưởng (Mode + Dải Min–Max + Đối Chiếu GĐ 1)",
        "",
    ]

    header = "| Hạng mục | Đề xuất (Mode) | Dải Min–Max | Chuẩn GĐ 1 | Trạng thái | " + " | ".join(files) + " |"
    sep = "|---|---:|---:|---:|---|" + "|".join(["---:" for _ in files]) + "|"
    lines.extend([header, sep])

    for m in aggregated.get("metrics") or []:
        mode_s = f"**{m['proposed_mode_mm']}**" if m["proposed_mode_mm"] is not None else "—"
        range_s = (
            f"{m['min_mm']}–{m['max_mm']}"
            if m["min_mm"] is not None and m["max_mm"] is not None
            else "—"
        )
        gd1_s = f"{m['gd1_standard_mm']}" if m["gd1_standard_mm"] is not None else "—"
        per_vals = [
            f"{m['per_file'].get(fn)}" if m["per_file"].get(fn) is not None else "—"
            for fn in files
        ]
        lines.append(
            f"| {m['label']} | {mode_s} | {range_s} | {gd1_s} | `{m['status']}` | "
            + " | ".join(per_vals)
            + " |"
        )

    st = aggregated.get("structural_summary") or {}
    lines.extend(
        [
            "",
            "## 2. Kết Cấu Thùng, Hậu & Vật Liệu Chung",
            "",
            f"- **Kiểu chia thùng bếp dưới:** `{st.get('base_carcass_style_mode')}` (Hồi đơn / thùng liền dùng chung vách ngăn; chỉ tách hồi kép ở điểm nối khoang nhựa chống nước hoặc góc).",
            f"- **Kết cấu hậu tủ:** `{st.get('back_panel_construction_mode')}` (Soi rãnh hậu `ABF_Soi8.5` cho ván hậu `8mm`).",
            f"- **Có dùng ván nhựa chống nước (Picomat / Nhựa 17–18mm):** {', '.join(st.get('waterproof_used_in_files') or ['Không phát hiện'])}.",
            f"- **Có soi rãnh LED (`ABF_LED7`):** {', '.join(st.get('led_groove_used_in_files') or ['Không phát hiện'])}.",
            "",
            "## 3. Chi Tiết Chia Khoang & Cánh Từng File",
            "",
        ]
    )

    for rep in aggregated.get("per_file_reports") or []:
        ed = rep["elevations_and_dimensions"]
        cc = rep["carcass_and_compartments"]
        dd = rep["doors_drawers_and_gaps"]
        cf = rep["corners_fillers_and_appliances"]
        lines.extend(
            [
                f"### {rep['source_name']}",
                f"- **Bố cục:** `{cf['layout_shape']}` | **Ván chính / Hậu:** `{rep['primary_board_thickness_mm']}mm` / `{rep['back_board_thickness_mm']}mm` | **Kiểu vát/nẹp ABF:** `{rep['edge_band_styles'] or ['Mặc định']}`",
                f"- **Cao độ hoàn thiện:** Len `{ed['plinth_height_mm']}mm` → Đỉnh thùng dưới `{ed['base_carcass_height_mm']}mm` → Mặt đá `(+20mm) = {ed['finished_counter_height_mm']}mm` → Đáy lợi đá `(-40mm) = {ed['apron_bottom_height_mm']}mm` → Mép trên cánh dưới `{ed['measured_base_door_top_mm']}mm` (hạ `{ed['actual_drop_below_apron_mm']}mm` dưới lợi đá).",
                f"- **Tủ trên:** Kính bếp `{ed['backsplash_height_mm']}mm` → Tầng 1 cao `{ed['upper_t1_height_mm']}mm` (sâu `{ed['upper_t1_depth_mm']}mm`, hút mùi nâng `{cf['hood_recess_lift_mm']}mm`) → Tầng 2 cao `{ed['upper_t2_height_mm']}mm` (sâu `{ed['upper_t2_depth_mm']}mm`) → Phào trần `{ed['top_filler_height_mm']}mm`.",
                f"- **Lọt lòng khoang bếp dưới (mm):** `{cc['base_clear_compartments_mm']}` (hồi kép: `{cc['base_double_side_pairs']}` cặp).",
                f"- **Rộng cánh bếp dưới (mm):** `{dd['base_doors']['widths_mm']}` (khe 3D: `{dd['base_doors']['gap_3d_mode_mm']}mm`).",
                f"- **Rộng cánh tủ trên T1 (mm):** `{dd['upper_t1_doors']['widths_mm']}` (khe 3D: `{dd['upper_t1_doors']['gap_3d_mode_mm']}mm`).",
                f"- **Mặt ngăn kéo (cao mm):** `{dd['drawer_front_heights_mm']}` (khe dọc: `{dd['drawer_vertical_gap_mode_mm']}mm`).",
                f"- **Tủ lạnh:** Rộng lọt lòng `{cf['fridge_clear_width_mm']}mm` × Sâu `{cf['fridge_depth_mm']}mm` × Cao lọt lòng `{cf['fridge_clear_height_mm']}mm`.",
                "",
            ]
        )

    return "\n".join(lines).strip() + "\n"
