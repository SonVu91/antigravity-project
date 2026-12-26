"""Bộ đọc Mặt Bằng 2D DXF & PDF cho MỘC v6 (Giai đoạn 4).

- `parse_dxf_floorplan`: Dùng `ezdxf` đọc DXF (LINE / LWPOLYLINE / POLYLINE), tự quy đổi
  đơn vị `$INSUNITS` sang mm, chấm điểm layer tường (`WALL`, `TUONG`, `ARCH`, `A-WALL`),
  trả tối đa 20 tường dài nhất (`wall_candidates`) và tự dò các cặp góc vuông 85°..95°
  cho tủ bếp chữ L (`l_shape_candidates`).
- `parse_pdf_floorplan`: Dùng `pypdfium2` render trang PDF ra ảnh PNG Base64 preview
  kèm tự trích nhanh các số kích thước tiềm năng (`detected_dimensions_mm`).
- `compute_wall_from_calibration`: Tính chiều dài tường thực (mm) từ 2 điểm chuẩn + 2 điểm đo.
- `parse_floorplan_file`: Điều phối chung theo đuôi `.dxf` / `.pdf`.
"""

from __future__ import annotations

import base64
import io
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

WALL_LAYER_KEYWORDS: Tuple[str, ...] = ("A-WALL", "WALL", "TUONG", "ARCH")

# Bảng quy đổi AutoCAD $INSUNITS -> mm
INSUNITS_TO_MM: Dict[int, float] = {
    1: 25.4,     # Inches
    2: 304.8,    # Feet
    4: 1.0,      # Millimeters
    5: 10.0,     # Centimeters
    6: 1000.0,   # Meters
}


def _dist_2d(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    return math.hypot(float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1]))


def _is_wall_layer(layer_name: str) -> bool:
    upper = str(layer_name or "").upper()
    return any(kw in upper for kw in WALL_LAYER_KEYWORDS)


def _load_dxf_document(file_bytes: bytes) -> Any:
    """Đọc file DXF từ bytes bằng ezdxf (ưu tiên StringIO, fallback file tạm)."""
    import ezdxf

    if not file_bytes:
        raise ValueError("File DXF rỗng.")

    # Thử đọc dạng text stream trước (chuẩn hóa \r\n -> \n để ezdxf.read hoạt động chuẩn trên Windows)
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = file_bytes.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
            return ezdxf.read(io.StringIO(text))
        except Exception:
            continue

    # Fallback cho DXF nhị phân hoặc encoding đặc biệt
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name
        return ezdxf.readfile(tmp_path)
    except Exception as exc:
        raise ValueError(f"Không đọc được file DXF hợp lệ: {exc}") from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _extract_raw_segments(msp: Any) -> List[Tuple[Tuple[float, float], Tuple[float, float], str]]:
    """Trích toàn bộ đoạn thẳng 2D (p1, p2, layer) từ LINE, LWPOLYLINE, POLYLINE."""
    segments: List[Tuple[Tuple[float, float], Tuple[float, float], str]] = []

    for entity in msp:
        etype = entity.dxftype()
        layer = str(getattr(entity.dxf, "layer", "0") or "0")

        if etype == "LINE":
            start = entity.dxf.start
            end = entity.dxf.end
            segments.append(((float(start.x), float(start.y)), (float(end.x), float(end.y)), layer))
        elif etype == "LWPOLYLINE":
            pts = [(float(p[0]), float(p[1])) for p in entity.get_points("xy")]
            if len(pts) >= 2:
                for i in range(len(pts) - 1):
                    segments.append((pts[i], pts[i + 1], layer))
                if getattr(entity, "closed", False) or getattr(entity, "is_closed", False):
                    segments.append((pts[-1], pts[0], layer))
        elif etype == "POLYLINE":
            try:
                pts = [
                    (float(v.dxf.location.x), float(v.dxf.location.y))
                    for v in entity.vertices
                ]
            except Exception:
                pts = []
            if len(pts) >= 2:
                for i in range(len(pts) - 1):
                    segments.append((pts[i], pts[i + 1], layer))
                if getattr(entity, "is_closed", False):
                    segments.append((pts[-1], pts[0], layer))

    return segments


def _detect_l_shape_candidates(
    wall_candidates: List[Dict[str, Any]],
    endpoint_tol_mm: float = 50.0,
    angle_min_deg: float = 85.0,
    angle_max_deg: float = 95.0,
) -> List[Dict[str, Any]]:
    """Tự dò các cặp tường chung đỉnh (<= 50mm) có góc giao trong [85°, 95°]."""
    l_candidates: List[Dict[str, Any]] = []
    n = len(wall_candidates)

    for i in range(n):
        w1 = wall_candidates[i]
        p1_ends = [tuple(w1["start_xy"]), tuple(w1["end_xy"])]
        for j in range(i + 1, n):
            w2 = wall_candidates[j]
            p2_ends = [tuple(w2["start_xy"]), tuple(w2["end_xy"])]

            best_pair = None
            best_dist = float("inf")
            for idx1, a in enumerate(p1_ends):
                for idx2, b in enumerate(p2_ends):
                    d = _dist_2d(a, b)
                    if d < best_dist:
                        best_dist = d
                        best_pair = (idx1, idx2, a, b)

            if best_pair is None or best_dist > endpoint_tol_mm:
                continue

            idx1, idx2, corner_a, corner_b = best_pair
            other1 = p1_ends[1 - idx1]
            other2 = p2_ends[1 - idx2]

            v1 = (other1[0] - corner_a[0], other1[1] - corner_a[1])
            v2 = (other2[0] - corner_b[0], other2[1] - corner_b[1])
            norm1 = math.hypot(v1[0], v1[1])
            norm2 = math.hypot(v2[0], v2[1])
            if norm1 < 1e-6 or norm2 < 1e-6:
                continue

            cos_theta = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (norm1 * norm2)))
            angle_deg = math.degrees(math.acos(cos_theta))
            if not (angle_min_deg <= angle_deg <= angle_max_deg):
                continue

            # Đặt cạnh dài hơn làm wall_1
            if float(w1["length_mm"]) >= float(w2["length_mm"]):
                first, second = w1, w2
            else:
                first, second = w2, w1

            corner_xy = [
                round(0.5 * (corner_a[0] + corner_b[0]), 1),
                round(0.5 * (corner_a[1] + corner_b[1]), 1),
            ]
            l_candidates.append(
                {
                    "wall_1_id": first["wall_id"],
                    "wall_2_id": second["wall_id"],
                    "length_1_mm": round(float(first["length_mm"]), 1),
                    "length_2_mm": round(float(second["length_mm"]), 1),
                    "corner_xy": corner_xy,
                    "angle_deg": round(angle_deg, 1),
                }
            )

    l_candidates.sort(
        key=lambda item: float(item["length_1_mm"]) + float(item["length_2_mm"]),
        reverse=True,
    )
    return l_candidates[:10]


def parse_dxf_floorplan(
    file_bytes: bytes,
    min_wall_mm: float = 600.0,
) -> Dict[str, Any]:
    """Đọc mặt bằng DXF và trả danh sách tường chữ I (`wall_candidates`) & góc chữ L (`l_shape_candidates`)."""
    doc = _load_dxf_document(file_bytes)
    msp = doc.modelspace()
    raw_segments = _extract_raw_segments(msp)

    insunits_raw = doc.header.get("$INSUNITS", 0)
    try:
        insunits = int(insunits_raw)
    except (TypeError, ValueError):
        insunits = 0

    if insunits in INSUNITS_TO_MM:
        unit_scale = INSUNITS_TO_MM[insunits]
    else:
        unit_scale = 1.0
        # Heuristic: nếu không khai báo đơn vị và chiều dài tối đa < 50 -> coi là đơn vị mét (x1000)
        if raw_segments:
            max_raw_len = max(_dist_2d(p1, p2) for p1, p2, _ in raw_segments)
            if 0.0 < max_raw_len < 50.0:
                unit_scale = 1000.0

    scored: List[Dict[str, Any]] = []
    for p1, p2, layer in raw_segments:
        s1 = (p1[0] * unit_scale, p1[1] * unit_scale)
        s2 = (p2[0] * unit_scale, p2[1] * unit_scale)
        length_mm = _dist_2d(s1, s2)
        if length_mm + 1e-6 < float(min_wall_mm):
            continue

        dx = s2[0] - s1[0]
        dy = s2[1] - s1[1]
        angle = math.degrees(math.atan2(dy, dx)) % 180.0
        scored.append(
            {
                "length_mm": round(length_mm, 1),
                "start_xy": [round(s1[0], 1), round(s1[1], 1)],
                "end_xy": [round(s2[0], 1), round(s2[1], 1)],
                "angle_deg": round(angle, 1),
                "layer": layer,
                "is_wall_layer": _is_wall_layer(layer),
            }
        )

    # Ưu tiên layer tường trước, sau đó theo chiều dài giảm dần
    scored.sort(key=lambda item: (1 if item["is_wall_layer"] else 0, item["length_mm"]), reverse=True)
    top_walls = scored[:20]

    wall_candidates: List[Dict[str, Any]] = []
    for idx, item in enumerate(top_walls, start=1):
        wall_candidates.append({"wall_id": f"W{idx}", **item})

    l_shape_candidates = _detect_l_shape_candidates(wall_candidates)

    return {
        "file_type": "dxf",
        "unit_scale_to_mm": unit_scale,
        "wall_candidates": wall_candidates,
        "l_shape_candidates": l_shape_candidates,
        "preview_base64": None,
        "detected_dimensions_mm": [],
    }


def _extract_dimensions_from_text(text: str) -> List[float]:
    """Trích nhanh các chuỗi kích thước tiềm năng (mm) từ text layer của PDF."""
    if not text:
        return []

    dims: set[float] = set()

    # Dạng 3m2, 2m15
    for m in re.finditer(r"\b(\d+)\s*m\s*(\d{1,3})\b", text, flags=re.IGNORECASE):
        meters = int(m.group(1))
        frac = m.group(2).ljust(3, "0")[:3]
        val = float(meters * 1000 + int(frac))
        if 600.0 <= val <= 15000.0:
            dims.add(round(val, 1))

    # Dạng 3.2m, 2,1m
    for m in re.finditer(r"\b(\d+(?:[.,]\d+)?)\s*m\b", text, flags=re.IGNORECASE):
        val = float(m.group(1).replace(",", ".")) * 1000.0
        if 600.0 <= val <= 15000.0:
            dims.add(round(val, 1))

    # Dạng 3200, 2400, 3200mm
    for m in re.finditer(r"\b(\d{3,5})(?:\s*mm)?\b", text, flags=re.IGNORECASE):
        val = float(m.group(1))
        if 600.0 <= val <= 15000.0:
            dims.add(round(val, 1))

    return sorted(dims, reverse=True)[:20]


def parse_pdf_floorplan(
    file_bytes: bytes,
    page_index: int = 0,
    render_scale: float = 1.5,
) -> Dict[str, Any]:
    """Dùng `pypdfium2` render trang PDF ra ảnh PNG Base64 và trích nhanh kích thước từ text layer."""
    import pypdfium2 as pdfium

    if not file_bytes:
        raise ValueError("File PDF rỗng.")

    try:
        pdf = pdfium.PdfDocument(file_bytes)
    except Exception as exc:
        raise ValueError(f"Không mở được file PDF hợp lệ: {exc}") from exc

    try:
        page_count = len(pdf)
        if page_count <= 0:
            raise ValueError("File PDF không có trang nào.")
        if page_index < 0 or page_index >= page_count:
            raise ValueError(f"page_index={page_index} nằm ngoài phạm vi 0..{page_count - 1}.")

        page = pdf[page_index]
        try:
            bitmap = page.render(scale=float(render_scale))
            pil_image = bitmap.to_pil()
            width_px, height_px = pil_image.size

            buf = io.BytesIO()
            pil_image.save(buf, format="PNG")
            preview_base64 = base64.b64encode(buf.getvalue()).decode("ascii")

            detected_dims: List[float] = []
            try:
                textpage = page.get_textpage()
                try:
                    raw_text = textpage.get_text_bounded()
                    detected_dims = _extract_dimensions_from_text(raw_text)
                finally:
                    textpage.close()
            except Exception:
                detected_dims = []
        finally:
            page.close()
    finally:
        pdf.close()

    return {
        "file_type": "pdf",
        "page_count": page_count,
        "page_index": page_index,
        "width_px": width_px,
        "height_px": height_px,
        "preview_base64": preview_base64,
        "detected_dimensions_mm": detected_dims,
        "wall_candidates": [],
        "l_shape_candidates": [],
    }


def compute_wall_from_calibration(
    cal_p1: Sequence[float],
    cal_p2: Sequence[float],
    cal_real_mm: float,
    target_p1: Sequence[float],
    target_p2: Sequence[float],
) -> float:
    """Tính chiều dài tường thực (mm) từ 2 điểm chuẩn (`cal_p1 -> cal_p2 = cal_real_mm`) và 2 điểm đo."""
    if float(cal_real_mm) <= 0.0:
        raise ValueError("Chiều dài chuẩn cal_real_mm phải lớn hơn 0.")

    cal_px = _dist_2d((float(cal_p1[0]), float(cal_p1[1])), (float(cal_p2[0]), float(cal_p2[1])))
    if cal_px <= 1e-6:
        raise ValueError("Hai điểm chuẩn cal_p1 và cal_p2 không được trùng nhau.")

    target_px = _dist_2d(
        (float(target_p1[0]), float(target_p1[1])),
        (float(target_p2[0]), float(target_p2[1])),
    )
    mm_per_px = float(cal_real_mm) / cal_px
    return round(target_px * mm_per_px, 1)


def parse_floorplan_file(
    filename: str,
    file_bytes: bytes,
    min_wall_mm: float = 600.0,
    page_index: int = 0,
    render_scale: float = 1.5,
) -> Dict[str, Any]:
    """Tự phân nhánh đọc mặt bằng `.dxf` hoặc `.pdf` theo đuôi file."""
    ext = Path(str(filename or "")).suffix.lower()
    if ext == ".dxf":
        return parse_dxf_floorplan(file_bytes=file_bytes, min_wall_mm=min_wall_mm)
    if ext == ".pdf":
        return parse_pdf_floorplan(
            file_bytes=file_bytes,
            page_index=page_index,
            render_scale=render_scale,
        )
    raise ValueError(
        f"Định dạng mặt bằng không được hỗ trợ: {filename!r}. Chỉ hỗ trợ tệp .dxf và .pdf."
    )
