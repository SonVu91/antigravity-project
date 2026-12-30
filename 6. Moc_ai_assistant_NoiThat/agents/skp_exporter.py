"""Bộ xuất SketchUp .skp (v2020) chuẩn ABF xưởng thực tế (Task 19 + Task 21 — GĐ 2).

Chuẩn hóa dữ liệu từ CompiledCabinet + CabinetSpec sang bộ tiêu chuẩn ABF thực tế:
- Ván MDF thùng/cánh 17.0mm, hậu tủ & đáy ngăn kéo quy đổi 8.0mm (khớp rãnh ABF_Soi8.5).
- 6 Layer/Tag chuẩn xưởng: Layer0, 2. Canh, 3. ngan keo, TAM BO CONG, phao, 9. Phu kien.
- Material tách tờ ván khi nesting: Mdf Thung 17mm, Mdf Canh 17mm, Mdf Hau 6mm, Canh Kinh, Nhom Khung, Inox Phu Kien.
- Cổng tự kiểm định Pre-Flight Validator chặn mọi khối sai độ dày/phụ kiện lọt Layer0 trước khi gọi SketchUp.
- Điều phối SketchUp 2023 chạy headless qua seed.skp + C:\\Temp\\moc_skp_job\\<job_id>
  + STARTED.log + SUCCESS.flag + kill đúng PID vừa spawn.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from agents.schemas import CabinetSpec, CompiledCabinet, PartIR
from agents.text_utils import normalize_vi

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_RB = PROJECT_ROOT / "bridges" / "skp_export_script.rb"
DEFAULT_EXPORTS_DIR = PROJECT_ROOT / "memory" / "exports"

DEFAULT_SKETCHUP_EXE = r"C:\Program Files\SketchUp\SketchUp 2023\SketchUp.exe"
DEFAULT_TEMPLATE_SKP = (
    r"C:\Program Files\SketchUp\SketchUp 2023\Resources\en-US\Templates\Temp01a - Simple.skp"
)
DEFAULT_JOB_ROOT = r"C:\Temp\moc_skp_job"

# Các vai trò kết cấu dùng chung luôn giữ lại khi lọc bỏ khung placeholder module
_SHARED_STRUCTURAL_ROLES: Set[str] = {
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "WALL_FILLER",
    "AUTO_FILLER",
    "CLAD_PANEL_LEFT",
    "CLAD_PANEL_RIGHT",
    "PLINTH",
    "TOP_FILLER",
}

# Phụ kiện & vật liệu phi-ván không phải tấm ván ABF
_NON_BOARD_ROLES: Set[str] = {
    "HANGING_ROD",
    "DOOR_HANDLE",
    "COUNTERTOP",
    "BACKSPLASH",
    "TV",
    "SOUNDBAR",
    "LED_MIRROR",
    "APPLIANCE_SINK",
    "APPLIANCE_FAUCET",
    "APPLIANCE_COOKTOP",
    "APPLIANCE_HOOD",
    "APPLIANCE_DISHWASHER",
    "APPLIANCE_FRIDGE",
    "HARDWARE_DISH_RACK",
    "HARDWARE_POT_RACK",
    "HARDWARE_CORNER_RACK",
    "LED_STRIP_UNDER",
}

_NON_BOARD_MATERIALS: Set[str] = {
    "CANH_KINH",
    "NHOM_KHUNG",
    "KIM_LOAI",
    "INOX_PHU_KIEN",
    "DA_MAT_BEP",
    "KINH_OP_BEP",
    "THIET_BI_DEN",
    "THIET_BI_INOX",
    "THIET_BI_TU_LANH",
    "LED_GAM_TU",
}

_WALL_FILLER_ROLES: Set[str] = {
    "WALL_FILLER_LEFT",
    "WALL_FILLER_RIGHT",
    "WALL_FILLER",
    "AUTO_FILLER",
}

# Ánh xạ Layer/Tag chuẩn 12 file sản xuất thực tế
_LAYER_PHU_KIEN_ROLES: Set[str] = {
    "DOOR_HANDLE",
    "HANGING_ROD",
    "TV",
    "SOUNDBAR",
    "LED_MIRROR",
    "APPLIANCE_SINK",
    "APPLIANCE_FAUCET",
    "APPLIANCE_COOKTOP",
    "APPLIANCE_HOOD",
    "APPLIANCE_DISHWASHER",
    "APPLIANCE_FRIDGE",
    "HARDWARE_DISH_RACK",
    "HARDWARE_POT_RACK",
    "HARDWARE_CORNER_RACK",
}
_LAYER_CANH_ROLES: Set[str] = {
    "DOOR_WOOD",
    "DOOR_BEVELED_45",
    "DOOR_GLASS_FRAME",
    "DOOR_GLASS_PANE",
    "SLIDING_DOOR",
    "OPEN_SHELF_LOWER_COVER",
    "ROUNDED_LOWER_COVER",
    "ROUNDED_TOP_COVER",
}

_LAYER_NGAN_KEO_ROLES: Set[str] = {
    "INNER_DRAWER_BOX",
    "OUTER_DRAWER_BOX",
    "DRAWER_SIDE_L",
    "DRAWER_SIDE_R",
    "DRAWER_BACK",
    "DRAWER_SUBFRONT",
    "DRAWER_BOTTOM",
    "DRAWER_HINGE_SPACER",
}

_LAYER_BO_CONG_ROLES: Set[str] = {
    "ROUNDED_FRONT_POST",
}

_LAYER_PHAO_ROLES: Set[str] = {
    "TOP_FILLER",
}

# Ánh xạ cấu hình dán nẹp ABF
_ALL_4_EDGES_ROLES: Set[str] = {
    "DOOR_WOOD",
    "SLIDING_DOOR",
    "OPEN_SHELF_LOWER_COVER",
    "ROUNDED_LOWER_COVER",
    "ROUNDED_TOP_COVER",
    "INNER_DRAWER_BOX",
    "OUTER_DRAWER_BOX",
    "TOP_FILLER",
}

_BACK_ROLES: Set[str] = {
    "BACK_PANEL",
    "DRAWER_BOTTOM",
}

_FRONT_AND_SIDE_ROLES: Set[str] = {
    "ROUNDED_SIDE_CLAMP",
    "ROUNDED_CURVE_BACKING",
}

# Hằng kiểm định Pre-Flight ABF (Task 21)
_VALID_BOARD_THICKNESSES = (8.0, 17.0, 17.5, 18.0)
_BOARD_THICKNESS_TOLERANCE = 0.15
_CURVED_SHELL_ROLES: Set[str] = {
    "ROUNDED_FRONT_POST",
    "TOP_FILLER",
    "PLINTH",
}
_WOOD_MATERIAL_NAMES: Set[str] = {
    "Mdf Thung 17mm",
    "Mdf Canh 17mm",
    "Mdf Hau 6mm",
    "Nhua WPB 17mm",
}


def sanitize_ascii_filename(name: str, fallback: str = "MOC_CABINET") -> str:
    """Chuyển tên tủ/file sang chuỗi ASCII sạch an toàn cho đường dẫn Windows & Ruby."""
    ascii_text = normalize_vi(str(name or "").strip())
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", ascii_text)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or fallback


def _select_export_parts(parts: List[PartIR]) -> List[PartIR]:
    """Chọn đúng danh sách tấm chi tiết (bỏ các khối placeholder module tổng khi đã có max_only)."""
    has_max_only = any(p.max_only is True for p in parts)
    if not has_max_only:
        return list(parts)
    return [
        p
        for p in parts
        if p.max_only is True
        or p.module_id is None
        or p.role in _SHARED_STRUCTURAL_ROLES
    ]


def _map_layer_tag(role: str) -> str:
    role_u = str(role or "").strip().upper()
    if role_u == "LED_STRIP_UNDER":
        return "ABF_LED7"
    if role_u == "COUNTERTOP":
        return "6. Da mat bep"
    if role_u == "BACKSPLASH":
        return "6. Kinh op bep"
    if role_u in _LAYER_PHU_KIEN_ROLES:
        return "9. Phu kien"
    if role_u in _LAYER_CANH_ROLES:
        return "2. Canh"
    if role_u in _LAYER_NGAN_KEO_ROLES:
        return "3. ngan keo"
    if role_u in _LAYER_BO_CONG_ROLES:
        return "TAM BO CONG"
    if role_u in _LAYER_PHAO_ROLES:
        return "phao"
    return "Layer0"


def _map_material_name(role: str, material_group: str) -> str:
    role_u = str(role or "").strip().upper()
    mat_u = str(material_group or "").strip().upper()
    if role_u == "COUNTERTOP" or mat_u == "DA_MAT_BEP":
        return "Da Mat Bep"
    if role_u == "BACKSPLASH" or mat_u == "KINH_OP_BEP":
        return "Kinh Op Bep"
    if mat_u == "THIET_BI_DEN":
        return "Thiet Bi Den"
    if mat_u == "THIET_BI_TU_LANH":
        return "Thiet Bi Tu Lanh"
    if mat_u == "LED_GAM_TU":
        return "Den LED Gam Tu"
    if mat_u in ("INOX_PHU_KIEN", "THIET_BI_INOX") or role_u == "HANGING_ROD":
        return "Inox Phu Kien"
    if role_u in _BACK_ROLES:
        return "Mdf Hau 6mm"
    if mat_u == "WPB_THUNG":
        return "Nhua WPB 17mm"
    if mat_u == "MDF_CANH":
        return "Mdf Canh 17mm"
    if mat_u == "MDF_THUNG":
        return "Mdf Thung 17mm"
    if mat_u == "CANH_KINH":
        return "Canh Kinh"
    if mat_u in ("NHOM_KHUNG", "KIM_LOAI"):
        return "Nhom Khung"
    return "Mdf Thung 17mm"


def _map_edge_band_profile(
    role: str,
    is_board: bool,
    module_role: Optional[str] = None,
) -> str:
    role_u = str(role or "").strip().upper()
    mod_role_u = str(module_role or "").strip().upper()
    if not is_board or role_u in _BACK_ROLES:
        return "NONE"
    if role_u == "DOOR_BEVELED_45":
        return "BEVELED_45"
    if role_u in _ALL_4_EDGES_ROLES:
        return "ALL_4_EDGES"
    if role_u in _FRONT_AND_SIDE_ROLES or (
        mod_role_u in {"ROUNDED_END_SHELF", "OPEN_SHELF"}
        and role_u in {"SHELF", "BOTTOM_PANEL", "TOP_PANEL"}
    ):
        return "FRONT_AND_SIDE_EDGES"
    return "FRONT_EDGE"


def _is_valid_board_thickness(val: Optional[float]) -> bool:
    if val is None:
        return False
    fval = float(val)
    return any(abs(fval - v) <= _BOARD_THICKNESS_TOLERANCE for v in _VALID_BOARD_THICKNESSES)


def validate_abf_payload(payload: Dict[str, Any]) -> List[str]:
    """Cổng tự kiểm định ABF Pre-Flight Validator trước khi xuất sang SketchUp.

    3 cổng kiểm định:
    - Gate 1: Độ dày ván sản xuất khớp _VALID_BOARD_THICKNESSES (±0.15mm) cho mọi is_board=True.
    - Gate 2: Phụ kiện (DOOR_HANDLE, HANGING_ROD) bắt buộc is_board=False, tag '9. Phu kien', không mang vật liệu gỗ.
    - Gate 3: Chỉ số board_index tăng liên tục 1..board_count; phi ván có board_index=None.
    """
    errors: List[str] = []
    parts = payload.get("parts", [])
    if not isinstance(parts, list):
        return ["Payload khong hop le: truong 'parts' phai la list."]

    board_indices: List[Any] = []

    for idx, p in enumerate(parts):
        pid = str(p.get("id", f"<part_{idx}>"))
        role = str(p.get("role", "")).strip().upper()
        is_board = p.get("is_board")
        geom_type = str(p.get("geom_type", "")).strip().upper()

        # Gate 1: Độ dày ván sản xuất
        if is_board is True:
            if geom_type == "BOX":
                size = p.get("size") or {}
                w = float(size.get("w", 0.0))
                d = float(size.get("d", 0.0))
                h = float(size.get("h", 0.0))
                min_dim = min(w, d, h)
                if not _is_valid_board_thickness(min_dim):
                    errors.append(
                        f"Gate 1 [BOX]: {pid} (role={role}) co size={size} "
                        f"(min_dim={min_dim:.2f}mm) khong khop do day van chuan {_VALID_BOARD_THICKNESSES}."
                    )
            elif geom_type == "EXTRUDED_POLY":
                thick = p.get("thickness")
                size = p.get("size") or {}
                min_dim = min(
                    float(size.get("w", 0.0) or 0.0),
                    float(size.get("d", 0.0) or 0.0),
                    float(size.get("h", 0.0) or 0.0),
                )
                is_beveled_board = role in {"DOOR_BEVELED_45", "OUTER_DRAWER_BOX"} and _is_valid_board_thickness(min_dim)
                if not _is_valid_board_thickness(thick) and not is_beveled_board and role not in _CURVED_SHELL_ROLES:
                    errors.append(
                        f"Gate 1 [EXTRUDED_POLY]: {pid} (role={role}) co thickness={thick} "
                        f"khong khop do day van chuan {_VALID_BOARD_THICKNESSES}."
                    )

        # Gate 2: Sạch phụ kiện & đúng Tag/Material
        if role in _LAYER_PHU_KIEN_ROLES:
            if is_board is not False:
                errors.append(
                    f"Gate 2 [Phu kien]: {pid} (role={role}) phai co is_board=False (hien tai={is_board!r})."
                )
            layer_tag = p.get("layer_tag")
            if layer_tag != "9. Phu kien":
                errors.append(
                    f"Gate 2 [Phu kien]: {pid} (role={role}) phai o tag '9. Phu kien' (hien tai={layer_tag!r})."
                )
            mat_name = p.get("material_name")
            if mat_name in _WOOD_MATERIAL_NAMES:
                errors.append(
                    f"Gate 2 [Phu kien]: {pid} (role={role}) khong duoc mang vat lieu go ({mat_name!r})."
                )

        # Gate 3: Thu thập kiểm tra board_index
        b_idx = p.get("board_index")
        if is_board is True:
            board_indices.append(b_idx)
        else:
            if b_idx is not None:
                errors.append(
                    f"Gate 3 [board_index]: {pid} (role={role}) co is_board={is_board!r} "
                    f"nhung board_index={b_idx!r} (phai la None)."
                )

    expected_board_count = payload.get("board_count")
    expected_seq = list(range(1, len(board_indices) + 1))
    if expected_board_count != len(board_indices):
        errors.append(
            f"Gate 3 [board_count]: board_count={expected_board_count!r} "
            f"khong khop so tam is_board=True ({len(board_indices)})."
        )
    if board_indices != expected_seq:
        errors.append(
            f"Gate 3 [board_index]: chi so board_index khong lien tuc 1..{len(board_indices)}: "
            f"{board_indices[:10]}{'...' if len(board_indices) > 10 else ''}."
        )

    return errors


def check_skp_version_header(skp_path: Path) -> str:
    """Đọc 256 byte đầu của file .skp (UTF-16LE) để xác nhận header VERSION_2020."""
    raw = skp_path.read_bytes()[:256]
    decoded = raw.decode("utf-16le", errors="ignore")
    clean = "".join(ch for ch in decoded if ch.isprintable()).strip()
    return clean[:120]


def build_abf_export_payload(
    compiled: CompiledCabinet,
    spec: CabinetSpec,
    back_thickness_mm: float = 8.0,
) -> Dict[str, Any]:
    """Chuẩn hóa CompiledCabinet + CabinetSpec thành payload JSON chuẩn ABF xưởng."""
    selected_parts = _select_export_parts(compiled.parts)
    back_t = float(back_thickness_mm)
    module_role_map: Dict[str, str] = {
        m.id: str(m.role or "").strip().upper() for m in spec.modules
    }

    export_parts: List[Dict[str, Any]] = []
    board_counter = 0

    for part in selected_parts:
        role_u = str(part.role or "").strip().upper()
        mat_u = str(part.material_group or "").strip().upper()

        is_board = (role_u not in _NON_BOARD_ROLES) and (mat_u not in _NON_BOARD_MATERIALS)
        if is_board:
            board_counter += 1
            board_index: Optional[int] = board_counter
        else:
            board_index = None

        ox = float(part.origin.x)
        oy = float(part.origin.y)
        oz = float(part.origin.z)
        w = float(part.size.w)
        d = float(part.size.d)
        h = float(part.size.h)

        # Quy đổi độ dày hậu tủ & đáy ngăn kéo sang chuẩn xưởng (mặc định 8.0mm)
        if role_u == "BACK_PANEL" and d <= w and d <= h:
            d = back_t
        elif role_u == "DRAWER_BOTTOM" and h <= w and h <= d:
            h = back_t
        # Chuẩn hóa nẹp tường (WALL_FILLER_*) thành tấm nẹp mặt trước dày 17.0mm
        elif (
            role_u in _WALL_FILLER_ROLES
            and str(part.geom_type).strip().upper() == "BOX"
            and d > 17.0
            and not _is_valid_board_thickness(min(w, d, h))
        ):
            oy = oy + (d - 17.0)
            d = 17.0

        layer_tag = _map_layer_tag(role_u)
        material_name = _map_material_name(role_u, mat_u)
        module_role = module_role_map.get(part.module_id) if part.module_id else None
        edge_band_profile = (
            "BEVELED_45"
            if (is_board and role_u == "OUTER_DRAWER_BOX" and str(part.geom_type).strip().upper() == "EXTRUDED_POLY")
            else _map_edge_band_profile(
                role_u,
                is_board=is_board,
                module_role=module_role,
            )
        )

        rot_z = float(part.rotation_z)
        geom_u = str(part.geom_type).strip().upper()
        plane_u = str(part.extrude_plane or "").strip().upper()
        raw_outer = (
            [[float(pt[0]), float(pt[1])] for pt in part.outer_2d]
            if part.outer_2d
            else None
        )
        raw_holes = (
            [[[float(pt[0]), float(pt[1])] for pt in hole] for hole in part.holes_2d]
            if part.holes_2d
            else []
        )

        # Chuẩn hóa sang hệ tọa độ SketchUp Front View (lưng tường phía sau +Y, mặt cánh hướng -Y,
        # trục +X đi từ trái sang phải) để 3D khớp 100% Trái/Phải và L-Trái/L-Phải với bản vẽ 2D.
        # Phép ánh xạ đẳng cự (x, y) -> (x, -y) giữ nguyên kích thước dương (w, d, h > 0) và chuẩn ABF.
        rad = math.radians(rot_z)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)
        ox_skp = round(ox - d * sin_r, 4)
        oy_skp = round(-(oy + d * cos_r), 4)
        rot_skp = round(-rot_z, 4)
        if abs(rot_skp) <= 1e-6:
            rot_skp = 0.0

        if geom_u == "EXTRUDED_POLY":
            if plane_u == "XY":
                if raw_outer:
                    raw_outer = [[pt[0], round(d - pt[1], 4)] for pt in raw_outer]
                if raw_holes:
                    raw_holes = [
                        [[pt[0], round(d - pt[1], 4)] for pt in hole]
                        for hole in raw_holes
                    ]
            elif plane_u == "YZ":
                if raw_outer:
                    raw_outer = [[round(d - pt[0], 4), pt[1]] for pt in raw_outer]
                if raw_holes:
                    raw_holes = [
                        [[round(d - pt[0], 4), pt[1]] for pt in hole]
                        for hole in raw_holes
                    ]

        part_entry: Dict[str, Any] = {
            "id": str(part.id),
            "module_id": part.module_id,
            "role": role_u,
            "material_group": mat_u,
            "layer_tag": layer_tag,
            "material_name": material_name,
            "is_board": is_board,
            "board_index": board_index,
            "edge_band_profile": edge_band_profile,
            "geom_type": str(part.geom_type),
            "origin": {
                "x": ox_skp,
                "y": oy_skp,
                "z": oz,
            },
            "size": {
                "w": w,
                "d": d,
                "h": h,
            },
            "rotation_z": rot_skp,
            "extrude_plane": part.extrude_plane,
            "outer_2d": raw_outer,
            "holes_2d": raw_holes,
            "thickness": float(part.thickness) if part.thickness is not None else None,
        }
        export_parts.append(part_entry)

    safe_cabinet_id = sanitize_ascii_filename(compiled.moc_cabinet_id or spec.moc_cabinet_id)
    return {
        "schema_version": "moc_skp_abf_v1",
        "cabinet_id": safe_cabinet_id,
        "raw_cabinet_id": compiled.moc_cabinet_id,
        "room_name": spec.room_name,
        "factory_profile": spec.factory_profile,
        "back_thickness_mm": back_t,
        "board_count": board_counter,
        "total_parts": len(export_parts),
        "parts": export_parts,
    }


def export_skp_abf(
    compiled: CompiledCabinet,
    spec: CabinetSpec,
    out_dir: Optional[Union[str, Path]] = None,
    back_thickness_mm: float = 8.0,
    timeout_sec: float = 90.0,
    sketchup_exe: str = DEFAULT_SKETCHUP_EXE,
    template_skp: str = DEFAULT_TEMPLATE_SKP,
    job_root: str = DEFAULT_JOB_ROOT,
) -> Dict[str, Any]:
    """Chạy SketchUp 2023 Headless xuất file .skp VERSION_2020 chuẩn ABF."""
    payload = build_abf_export_payload(
        compiled=compiled,
        spec=spec,
        back_thickness_mm=back_thickness_mm,
    )
    preflight_errors = validate_abf_payload(payload)
    if preflight_errors:
        raise ValueError(
            "ABF Pre-Flight Validator chan xuat SKP ("
            f"{len(preflight_errors)} loi): " + "; ".join(preflight_errors)
        )

    exe_path = Path(sketchup_exe)
    tpl_path = Path(template_skp)
    if not exe_path.exists():
        raise FileNotFoundError(f"Khong tim thay SketchUp 2023 tai: {exe_path}")
    if not tpl_path.exists():
        raise FileNotFoundError(f"Khong tim thay template SketchUp sach tai: {tpl_path}")
    if not TEMPLATE_RB.exists():
        raise FileNotFoundError(f"Khong tim thay script Ruby tai: {TEMPLATE_RB}")

    safe_cabinet_id = payload["cabinet_id"]

    job_id = f"exp_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_dir = Path(job_root) / job_id
    os.makedirs(job_dir, exist_ok=True)

    seed_skp = job_dir / "seed.skp"
    shutil.copy2(tpl_path, seed_skp)

    job_payload_path = job_dir / "export_payload.json"
    job_payload_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Lưu ý bài học Task 18b: CHỈ thay __JOB_DIR__ ở đúng dòng gán hằng,
    # tuyệt đối không thay trong biểu thức guard.
    rb_template = TEMPLATE_RB.read_text(encoding="utf-8")
    rb_rendered = rb_template.replace(
        'JOB_DIR = "__JOB_DIR__"',
        f'JOB_DIR = "{job_dir.as_posix()}"',
        1,
    )
    job_rb_path = job_dir / "skp_export_run.rb"
    job_rb_path.write_text(rb_rendered, encoding="utf-8")

    flag_path = job_dir / "SUCCESS.flag"
    err_path = job_dir / "ERROR.log"
    started_path = job_dir / "STARTED.log"
    job_out_skp = job_dir / "output_v2020.skp"

    start_ts = time.time()
    cmd = [str(exe_path), str(seed_skp), "-RubyStartup", str(job_rb_path)]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    spawned_pid = proc.pid

    success = False
    error_msg: Optional[str] = None
    while time.time() - start_ts < float(timeout_sec):
        if flag_path.exists():
            success = True
            break
        if err_path.exists():
            error_msg = err_path.read_text(encoding="utf-8", errors="replace")
            break
        time.sleep(0.25)

    # Chờ tối đa 2s sau SUCCESS.flag để SketchUp tự thoát; nếu chưa thoát thì kill đúng PID
    killed_pid = False
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["taskkill", "/PID", str(spawned_pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        killed_pid = True
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            pass

    elapsed = round(time.time() - start_ts, 2)
    started_exists = started_path.exists()

    if error_msg:
        raise RuntimeError(
            f"SketchUp Ruby bao loi ({elapsed}s, STARTED.log={'FOUND' if started_exists else 'MISSING'}): {error_msg}"
        )
    if not success:
        hint = "STARTED.log=FOUND" if started_exists else "STARTED.log=MISSING"
        raise TimeoutError(
            f"Qua thoi gian {timeout_sec}s khong thay SUCCESS.flag tai {job_dir} ({hint})"
        )
    if not job_out_skp.exists() or job_out_skp.stat().st_size <= 0:
        raise RuntimeError(f"File SKP dau ra khong ton tai hoac rong: {job_out_skp}")

    header = check_skp_version_header(job_out_skp)
    if ("20." not in header) and ("2020" not in header):
        raise RuntimeError(
            f"Header file .skp khong xac nhan duoc VERSION_2020: {header!r}"
        )

    target_dir = Path(out_dir) if out_dir is not None else (DEFAULT_EXPORTS_DIR / safe_cabinet_id)
    target_dir.mkdir(parents=True, exist_ok=True)

    final_skp_path = target_dir / f"{safe_cabinet_id}_ABF_v2020.skp"
    final_spec_path = target_dir / "final_spec.json"
    final_payload_path = target_dir / "export_payload.json"

    shutil.copy2(job_out_skp, final_skp_path)
    final_spec_path.write_text(
        json.dumps(spec.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    shutil.copy2(job_payload_path, final_payload_path)

    return {
        "status": "PASS",
        "cabinet_id": safe_cabinet_id,
        "skp_path": str(final_skp_path),
        "spec_path": str(final_spec_path),
        "payload_path": str(final_payload_path),
        "size_bytes": final_skp_path.stat().st_size,
        "board_count": payload["board_count"],
        "total_parts": payload["total_parts"],
        "back_thickness_mm": float(back_thickness_mm),
        "skp_version_header": header,
        "spawned_pid": spawned_pid,
        "killed_spawned_pid": killed_pid,
        "elapsed_sec": elapsed,
        "job_dir": str(job_dir),
    }
