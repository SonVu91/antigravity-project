"""Động cơ AI Render MỘC v6 cho Tab 2 "MỘC Render" trong Plugin SketchUp 2023.

Hỗ trợ 2 chế độ làm việc song song:
1. `mode="gemini_api"`: Gọi Gemini Image Generation REST API (qua `httpx.Client`, timeout 60s)
   với ảnh SketchUp Viewport (+ ảnh tham chiếu tùy chọn), lưu kết quả PNG vào `output/renders/`.
   Nếu thiếu `GEMINI_API_KEY`, trả về lỗi có cấu trúc `MISSING_API_KEY` kèm `prompt_used` để
   người dùng chuyển nhanh 1-click sang Google Flow.
2. `mode="flow_handoff"`: Tối ưu cho gói Google AI Pro trên web (0 tốn phí API) — lưu ảnh
   Viewport ra `output/renders/viewport_<timestamp>.png` và trả `prompt_used` chuẩn kiến trúc
   để người dùng Copy Prompt & kéo thả ảnh vào Google Flow / Gemini Web.
"""

from __future__ import annotations

import base64
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RENDERS_DIR = BASE_DIR / "output" / "renders"
DEFAULT_GEMINI_IMAGE_MODEL = "gemini-2.5-flash-image"
FALLBACK_GEMINI_IMAGE_MODELS = ("gemini-3.1-flash-image", "gemini-3.1-flash-lite-image")


def _sanitize_error_text(text: str) -> str:
    """Che giấu tham số ?key=... trong thông báo lỗi HTTP để không lộ GEMINI_API_KEY."""
    return re.sub(r"([?&]key=)[^&\s'\"]+", r"\1***", str(text or ""))

# 4 phong cách nội thất xưởng phổ thông
RENDER_STYLE_PRESETS: List[Dict[str, str]] = [
    {
        "id": "modern_warm",
        "name_vi": "Hiện đại ấm áp (Modern Warm)",
        "description": "Gỗ sồi ấm kết hợp cánh trắng/be mờ, đá thạch anh vân mây nhẹ, ánh sáng ấm cúng.",
        "prompt_fragment": (
            "Modern warm Vietnamese interior design, matte warm white and natural oak wood grain "
            "cabinetry, subtle Calacatta quartz countertop, clean minimalist hardware, warm refined ambiance"
        ),
    },
    {
        "id": "japandi_minimal",
        "name_vi": "Japandi tối giản (Japandi Minimal)",
        "description": "Tông gỗ sồi sáng, màu kem greige, bề mặt mờ mịn, không gian tối giản thanh lịch.",
        "prompt_fragment": (
            "Japandi minimalist interior architecture, pale ash wood and soft greige matte laminate "
            "panels, honed travertine stone texture, serene uncluttered styling, soft organic textiles"
        ),
    },
    {
        "id": "luxury_marble",
        "name_vi": "Sang trọng đá vân mây (Luxury Marble)",
        "description": "Gỗ óc chó tối kết hợp Acrylic bóng gương, đá marble vân mây nổi bật, nẹp kim loại.",
        "prompt_fragment": (
            "Contemporary luxury interior design, rich dark walnut wood veneer paired with high-gloss "
            "acrylic fronts, dramatic bookmatched white marble stone, brushed champagne brass accents"
        ),
    },
    {
        "id": "neo_classic_light",
        "name_vi": "Tân cổ điển nhẹ (Neo-Classic Light)",
        "description": "Tông trắng kem thanh lịch, ánh sáng mềm mại, cảm giác sang trọng trang nhã.",
        "prompt_fragment": (
            "Light neo-classic contemporary interior, creamy off-white satin lacquer cabinetry, "
            "refined stone countertop, subtle warm gold metallic accents, timeless elegant atmosphere"
        ),
    },
]

# 3 chế độ ánh sáng kiến trúc
LIGHTING_PRESETS: List[Dict[str, str]] = [
    {
        "id": "daylight_natural",
        "name_vi": "Ánh sáng tự nhiên ban ngày",
        "description": "Ánh nắng gián tiếp qua cửa sổ lớn, bóng đổ mềm tự nhiên, màu vật liệu trung thực.",
        "prompt_fragment": (
            "Soft natural morning daylight streaming from side windows, gentle realistic shadows, "
            "balanced neutral white balance, crisp architectural photography"
        ),
    },
    {
        "id": "warm_led_evening",
        "name_vi": "Đèn LED hắt ấm buổi tối (3000K)",
        "description": "Ánh sáng LED gầm tủ bếp/kệ TV 3000K kết hợp đèn trần dịu mắt, nổi khối sang trọng.",
        "prompt_fragment": (
            "Cozy evening architectural lighting, 3000K warm under-cabinet LED strip glow highlighting "
            "backsplash and stone texture, soft recessed ceiling downlights, inviting twilight mood"
        ),
    },
    {
        "id": "studio_soft",
        "name_vi": "Ánh sáng Studio mềm trung tính",
        "description": "Ánh sáng đều không cháy sáng, tối ưu cho ảnh chốt phương án kỹ thuật với khách hàng.",
        "prompt_fragment": (
            "Even softbox architectural studio lighting, zero harsh glare, clean true-to-life wood "
            "and stone material colors, high-clarity client presentation render"
        ),
    },
]

_STYLE_MAP: Dict[str, Dict[str, str]] = {p["id"]: p for p in RENDER_STYLE_PRESETS}
_LIGHTING_MAP: Dict[str, Dict[str, str]] = {p["id"]: p for p in LIGHTING_PRESETS}


def _strip_data_url_prefix(b64_str: str) -> str:
    raw = str(b64_str or "").strip()
    if "," in raw and raw.lower().startswith("data:"):
        return raw.split(",", 1)[1].strip()
    return raw


def _decode_base64_image(b64_str: str) -> bytes:
    clean = _strip_data_url_prefix(b64_str)
    if not clean:
        raise ValueError("Dữ liệu ảnh Base64 đang rỗng.")
    try:
        return base64.b64decode(clean, validate=False)
    except Exception as exc:
        raise ValueError(f"Chuỗi Base64 ảnh không hợp lệ: {exc}") from exc


def _resolve_gemini_api_key(base_dir: Optional[Path] = None) -> str:
    """Đọc `GEMINI_API_KEY` từ biến môi trường, fallback đọc tệp `.env` ở gốc dự án."""
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key

    root = Path(base_dir) if base_dir is not None else BASE_DIR
    env_file = root / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            k, v = stripped.split("=", 1)
            if k.strip() == "GEMINI_API_KEY":
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
    return ""


def build_render_prompt(
    style_id: str = "modern_warm",
    lighting_id: str = "daylight_natural",
    cabinet_summary: str = "",
    user_notes: str = "",
    preserve_geometry: bool = True,
) -> str:
    """Sinh prompt kiến trúc nội thất chuẩn giữ nguyên 100% bố cục, tỷ lệ & đường chia cánh SketchUp."""
    style = _STYLE_MAP.get(style_id, RENDER_STYLE_PRESETS[0])
    lighting = _LIGHTING_MAP.get(lighting_id, LIGHTING_PRESETS[0])

    parts: List[str] = [
        "Photorealistic architectural interior visualization rendered from the provided SketchUp 3D viewport.",
    ]
    if preserve_geometry:
        parts.append(
            "STRICT GEOMETRY LOCK: Preserve 100% of the exact camera angle, perspective, cabinet layout, "
            "module proportions, door/drawer split lines, handle positions, sink/cooktop/TV/mirror placements, "
            "and spatial boundaries shown in the input viewport. Do NOT add, remove, or relocate cabinetry."
        )
    parts.append(f"Design style & materials: {style['prompt_fragment']}.")
    parts.append(f"Lighting & atmosphere: {lighting['prompt_fragment']}.")

    summary_clean = str(cabinet_summary or "").strip()
    if summary_clean:
        parts.append(f"Cabinetry context: {summary_clean}.")

    notes_clean = str(user_notes or "").strip()
    if notes_clean:
        parts.append(f"Additional client notes: {notes_clean}.")

    parts.append(
        "Shot on 24mm architectural tilt-shift lens, ultra-clean reflections, realistic ambient occlusion, "
        "8k interior photography, no text, no watermark."
    )
    return " ".join(parts)


def _call_gemini_image_api(
    api_key: str,
    prompt: str,
    viewport_base64: str,
    reference_base64: Optional[str] = None,
    model: str = DEFAULT_GEMINI_IMAGE_MODEL,
    timeout_sec: float = 60.0,
) -> bytes:
    """Gọi Gemini Image Generation REST API (tách riêng để dễ mock trong unit test)."""
    req_parts: List[Dict[str, Any]] = [
        {"text": prompt},
        {
            "inline_data": {
                "mime_type": "image/png",
                "data": _strip_data_url_prefix(viewport_base64),
            }
        },
    ]
    if reference_base64 and _strip_data_url_prefix(reference_base64):
        req_parts.append(
            {
                "inline_data": {
                    "mime_type": "image/png",
                    "data": _strip_data_url_prefix(reference_base64),
                }
            }
        )

    body: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": req_parts}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }

    primary_model = os.getenv("GEMINI_IMAGE_MODEL", model).strip() or model
    candidates: List[str] = [primary_model]
    for fb in FALLBACK_GEMINI_IMAGE_MODELS:
        if fb not in candidates:
            candidates.append(fb)

    data: Optional[Dict[str, Any]] = None
    with httpx.Client(timeout=timeout_sec) as client:
        for idx, mdl in enumerate(candidates):
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{mdl}:generateContent?key={api_key}"
            )
            try:
                resp = client.post(url, json=body)
                resp.raise_for_status()
                data = resp.json()
                break
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                if status == 404 and idx + 1 < len(candidates):
                    continue
                raise

    if not isinstance(data, dict):
        raise RuntimeError("Gemini Image API không trả về phản hồi hợp lệ.")

    candidates = data.get("candidates") or []
    for cand in candidates:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                return base64.b64decode(inline["data"])

    raise RuntimeError("Gemini API không trả về dữ liệu ảnh hợp lệ trong candidates.")


def render_viewport(
    viewport_base64: str,
    style_id: str = "modern_warm",
    lighting_id: str = "daylight_natural",
    mode: str = "gemini_api",
    reference_base64: Optional[str] = None,
    cabinet_summary: str = "",
    user_notes: str = "",
    preserve_geometry: bool = True,
    output_dir: Optional[str] = None,
    base_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Thực thi AI Render cho ảnh SketchUp Viewport theo 2 chế độ `gemini_api` hoặc `flow_handoff`."""
    prompt_used = build_render_prompt(
        style_id=style_id,
        lighting_id=lighting_id,
        cabinet_summary=cabinet_summary,
        user_notes=user_notes,
        preserve_geometry=preserve_geometry,
    )
    out_dir = Path(output_dir) if output_dir else (
        (Path(base_dir) / "output" / "renders") if base_dir is not None else DEFAULT_RENDERS_DIR
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:18]
    mode_norm = str(mode or "gemini_api").strip().lower()

    # Giải mã kiểm tra ảnh đầu vào
    vp_bytes = _decode_base64_image(viewport_base64)

    if mode_norm == "flow_handoff":
        vp_path = out_dir / f"viewport_{ts}.png"
        vp_path.write_bytes(vp_bytes)
        return {
            "ok": True,
            "mode": "flow_handoff",
            "viewport_path": str(vp_path),
            "output_dir": str(out_dir),
            "prompt_used": prompt_used,
            "message": "Đã lưu ảnh Viewport và tạo Prompt tối ưu cho Google Flow / Gemini Web (AI Pro).",
        }

    if mode_norm == "gemini_api":
        api_key = _resolve_gemini_api_key(base_dir=base_dir)
        if not api_key:
            vp_path = out_dir / f"viewport_{ts}.png"
            vp_path.write_bytes(vp_bytes)
            return {
                "ok": False,
                "mode": "gemini_api",
                "error_code": "MISSING_API_KEY",
                "message": (
                    "Chưa cấu hình GEMINI_API_KEY trong biến môi trường hoặc tệp .env. "
                    "Hãy chuyển sang chế độ 'Google Flow (AI Pro)' và bấm Copy Prompt để render miễn phí bằng gói AI Pro."
                ),
                "viewport_path": str(vp_path),
                "output_dir": str(out_dir),
                "prompt_used": prompt_used,
            }

        try:
            rendered_bytes = _call_gemini_image_api(
                api_key=api_key,
                prompt=prompt_used,
                viewport_base64=viewport_base64,
                reference_base64=reference_base64,
            )
            render_path = out_dir / f"render_{ts}.png"
            render_path.write_bytes(rendered_bytes)
            render_b64 = base64.b64encode(rendered_bytes).decode("ascii")
            return {
                "ok": True,
                "mode": "gemini_api",
                "render_path": str(render_path),
                "output_dir": str(out_dir),
                "image_base64": render_b64,
                "prompt_used": prompt_used,
                "message": f"Đã AI Render thành công và lưu tại {render_path.name}.",
            }
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            if status == 429:
                vp_path = out_dir / f"viewport_{ts}.png"
                vp_path.write_bytes(vp_bytes)
                return {
                    "ok": False,
                    "mode": "gemini_api",
                    "error_code": "QUOTA_EXCEEDED",
                    "message": (
                        "API Key hiện tại đang hết hạn mức tạo ảnh (HTTP 429 — gói Free AI Studio chưa cấp quota Image). "
                        "Đã lưu sẵn ảnh Viewport; anh hãy bấm chuyển sang 'Google Flow (AI Pro)' rồi Copy Prompt để render miễn phí, "
                        "hoặc bật Billing trên Google AI Studio."
                    ),
                    "viewport_path": str(vp_path),
                    "output_dir": str(out_dir),
                    "prompt_used": prompt_used,
                }
            return {
                "ok": False,
                "mode": "gemini_api",
                "error_code": "GEMINI_API_ERROR",
                "message": f"Lỗi gọi Gemini Image API: {_sanitize_error_text(str(exc))}",
                "output_dir": str(out_dir),
                "prompt_used": prompt_used,
            }
        except Exception as exc:
            return {
                "ok": False,
                "mode": "gemini_api",
                "error_code": "GEMINI_API_ERROR",
                "message": f"Lỗi gọi Gemini Image API: {_sanitize_error_text(str(exc))}",
                "output_dir": str(out_dir),
                "prompt_used": prompt_used,
            }

    return {
        "ok": False,
        "mode": mode_norm,
        "error_code": "UNSUPPORTED_MODE",
        "message": f"Chế độ render không hỗ trợ: {mode!r} (chỉ dùng 'gemini_api' hoặc 'flow_handoff').",
        "prompt_used": prompt_used,
    }
