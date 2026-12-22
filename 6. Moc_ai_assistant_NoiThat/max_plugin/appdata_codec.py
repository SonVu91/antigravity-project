"""Mã hóa AppData slot 73001, chống trùng ID/Instance và Sync Drift Guard cho 3ds Max 2023.

Thuần Python 3.9 stdlib (0 thư viện ngoài).
"""

from __future__ import annotations

import base64
import json
import math
import zlib
from typing import Any, Dict, List, Optional, Set, Tuple

MOC_APPDATA_SLOT: int = 73001


def encode_appdata(payload: Dict[str, Any]) -> str:
    """Mã hóa dict -> JSON UTF-8 compact -> zlib(level=6) -> Base64 ASCII."""
    if not isinstance(payload, dict):
        raise ValueError("Payload AppData phải là dict.")
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = zlib.compress(raw_json, level=6)
    return base64.b64encode(compressed).decode("ascii")


def decode_appdata(raw: str) -> Dict[str, Any]:
    """Giải mã chuỗi Base64 ASCII -> zlib -> JSON UTF-8 dict."""
    if not isinstance(raw, str):
        raise ValueError("Dữ liệu AppData phải là chuỗi Base64.")
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Dữ liệu AppData rỗng.")
    try:
        compressed = base64.b64decode(cleaned.encode("ascii"), validate=True)
        raw_json = zlib.decompress(compressed)
        data = json.loads(raw_json.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Không thể giải mã AppData slot {MOC_APPDATA_SLOT}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Dữ liệu AppData sau giải mã không phải dict.")
    return data


def save_node_appdata(rt: Any, node: Any, payload: Dict[str, Any]) -> str:
    """Ghi payload đã mã hóa vào AppData slot 73001 của node 3ds Max."""
    encoded = encode_appdata(payload)
    rt.setAppData(node, MOC_APPDATA_SLOT, encoded)
    return encoded


def load_node_appdata(rt: Any, node: Any) -> Optional[Dict[str, Any]]:
    """Đọc và giải mã AppData slot 73001 của node. Trả None nếu slot rỗng/undefined."""
    raw = rt.getAppData(node, MOC_APPDATA_SLOT)
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() == "undefined":
        return None
    return decode_appdata(text)


def _extract_cabinet_id(payload: Dict[str, Any]) -> Optional[str]:
    compiled = payload.get("compiled")
    if isinstance(compiled, dict):
        cid = compiled.get("moc_cabinet_id")
        if isinstance(cid, str) and cid.strip():
            return cid.strip()
    cid_top = payload.get("moc_cabinet_id")
    if isinstance(cid_top, str) and cid_top.strip():
        return cid_top.strip()
    return None


def _collect_existing_ids(rt: Any, moc_root: Any) -> Set[str]:
    ids: Set[str] = set()
    objects = getattr(rt, "objects", None)
    if not objects:
        return ids
    for obj in objects:
        if obj is moc_root:
            continue
        name = str(getattr(obj, "name", ""))
        if not name.startswith("MOC_ROOT_"):
            continue
        suffix = name[len("MOC_ROOT_"):].strip()
        if suffix:
            ids.add(suffix)
        try:
            other_payload = load_node_appdata(rt, obj)
            if other_payload:
                other_cid = _extract_cabinet_id(other_payload)
                if other_cid:
                    ids.add(other_cid)
        except ValueError:
            continue
    return ids


def _update_payload_cabinet_id(payload: Dict[str, Any], new_cid: str) -> None:
    if isinstance(payload.get("compiled"), dict):
        payload["compiled"]["moc_cabinet_id"] = new_cid
    if isinstance(payload.get("spec"), dict):
        payload["spec"]["moc_cabinet_id"] = new_cid
    if "moc_cabinet_id" in payload:
        payload["moc_cabinet_id"] = new_cid


def _make_hierarchy_unique(rt: Any, moc_root: Any) -> None:
    instance_mgr = getattr(rt, "InstanceMgr", None)
    if instance_mgr is None:
        return
    make_unique = getattr(instance_mgr, "MakeObjectsUnique", None)
    if make_unique is None:
        return
    children = list(getattr(moc_root, "children", None) or [])
    nodes = [moc_root] + children
    can_make_unique = getattr(instance_mgr, "CanMakeObjectsUnique", None)
    mode = rt.name("individual") if hasattr(rt, "name") else "individual"
    try:
        if can_make_unique is not None and not can_make_unique(nodes):
            return
        make_unique(nodes, mode)
    except TypeError:
        make_unique(nodes)


def ensure_unique_cabinet_root(
    rt: Any,
    moc_root: Any,
    existing_ids: Optional[Set[str]] = None,
) -> Tuple[str, bool]:
    """Đảm bảo moc_cabinet_id duy nhất và tách Instance sau khi Shift+Drag."""
    payload = load_node_appdata(rt, moc_root)
    if payload is None:
        raise ValueError(f"Node '{getattr(moc_root, 'name', '')}' không có AppData slot {MOC_APPDATA_SLOT}.")

    cid = _extract_cabinet_id(payload)
    if not cid:
        raise ValueError("AppData không chứa moc_cabinet_id hợp lệ.")

    used_ids: Set[str] = set(existing_ids) if existing_ids is not None else _collect_existing_ids(rt, moc_root)

    changed = False
    final_cid = cid
    if cid in used_ids:
        copy_idx = 1
        while f"{cid}_COPY{copy_idx}" in used_ids:
            copy_idx += 1
        final_cid = f"{cid}_COPY{copy_idx}"
        _update_payload_cabinet_id(payload, final_cid)
        save_node_appdata(rt, moc_root, payload)
        moc_root.name = f"MOC_ROOT_{final_cid}"
        changed = True

    _make_hierarchy_unique(rt, moc_root)
    return final_cid, changed


def _extract_node_xyz(node: Any) -> Tuple[float, float, float]:
    pos = getattr(node, "pos", None)
    if pos is None:
        return 0.0, 0.0, 0.0
    return float(pos.x), float(pos.y), float(pos.z)


def _extract_root_rotation_z_deg(moc_root: Any) -> float:
    rot = getattr(moc_root, "rotation_z", None)
    if rot is not None:
        return float(rot)
    return 0.0


def _world_to_local_pos(
    node_xyz: Tuple[float, float, float],
    root_xyz: Tuple[float, float, float],
    root_rot_z_deg: float,
) -> Tuple[float, float, float]:
    dx = node_xyz[0] - root_xyz[0]
    dy = node_xyz[1] - root_xyz[1]
    dz = node_xyz[2] - root_xyz[2]
    if abs(root_rot_z_deg) <= 1e-9:
        return dx, dy, dz
    rad = math.radians(-root_rot_z_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    return dx * cos_a - dy * sin_a, dx * sin_a + dy * cos_a, dz


def _expected_part_local_pos(part: Dict[str, Any]) -> Tuple[float, float, float]:
    origin = part.get("origin") or {}
    ox = float(origin.get("x", 0.0))
    oy = float(origin.get("y", 0.0))
    oz = float(origin.get("z", 0.0))
    geom_type = str(part.get("geom_type", "BOX")).upper()
    if geom_type != "BOX":
        return ox, oy, oz
    size = part.get("size") or {}
    dx = float(size.get("w", 0.0)) / 2.0
    dy = float(size.get("d", 0.0)) / 2.0
    rad = math.radians(float(part.get("rotation_z", 0.0)))
    return (
        ox + dx * math.cos(rad) - dy * math.sin(rad),
        oy + dx * math.sin(rad) + dy * math.cos(rad),
        oz,
    )


def _get_root_children(rt: Any, moc_root: Any) -> List[Any]:
    children = getattr(moc_root, "children", None)
    if children is not None:
        return list(children)
    objects = getattr(rt, "objects", None) or []
    return [obj for obj in objects if getattr(obj, "parent", None) is moc_root]


def check_sync_drift(
    rt: Any,
    moc_root: Any,
    expected_parts: List[Dict[str, Any]],
    tolerance_mm: float = 1.0,
) -> Dict[str, Any]:
    """Kiểm tra scale của MOC_ROOT và sai lệch vị trí cục bộ các node con."""
    scale = getattr(moc_root, "scale", None)
    if scale is None:
        scale_ok = True
    else:
        sx, sy, sz = float(scale.x), float(scale.y), float(scale.z)
        scale_ok = all(abs(v - 1.0) <= 1e-3 for v in (sx, sy, sz))

    root_xyz = _extract_node_xyz(moc_root)
    root_rot_z = _extract_root_rotation_z_deg(moc_root)
    children = _get_root_children(rt, moc_root)

    child_map: Dict[str, Any] = {}
    has_get_user_prop = hasattr(rt, "getUserProp")
    for child in children:
        part_id: Optional[str] = None
        if has_get_user_prop:
            raw_prop = rt.getUserProp(child, "moc_part_id")
            if raw_prop is not None:
                prop_text = str(raw_prop).strip()
                if prop_text and prop_text.lower() != "undefined":
                    part_id = prop_text
        if not part_id:
            part_id = str(getattr(child, "name", ""))
        child_map[part_id] = child

    drifted_parts: List[Dict[str, Any]] = []
    for part in expected_parts:
        part_id = str(part.get("id", ""))
        child = child_map.get(part_id)
        if child is None:
            drifted_parts.append({
                "part_id": part_id,
                "reason": "MISSING",
                "delta_mm": None,
            })
            continue
        expected_xyz = _expected_part_local_pos(part)
        actual_local_xyz = _world_to_local_pos(_extract_node_xyz(child), root_xyz, root_rot_z)
        delta = math.sqrt(
            (actual_local_xyz[0] - expected_xyz[0]) ** 2
            + (actual_local_xyz[1] - expected_xyz[1]) ** 2
            + (actual_local_xyz[2] - expected_xyz[2]) ** 2
        )
        if delta > tolerance_mm:
            drifted_parts.append({
                "part_id": part_id,
                "reason": "POSITION_DRIFT",
                "expected": [expected_xyz[0], expected_xyz[1], expected_xyz[2]],
                "actual": [actual_local_xyz[0], actual_local_xyz[1], actual_local_xyz[2]],
                "delta_mm": round(delta, 4),
            })

    return {
        "ok": scale_ok and len(drifted_parts) == 0,
        "scale_ok": scale_ok,
        "drifted_parts": drifted_parts,
    }
