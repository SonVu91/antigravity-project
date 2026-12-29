"""Smart Router bảo vệ ABF & Dual-Brain Orchestrator cho MỘC v6.5 — GĐ C.

3 luồng định tuyến thông minh:
1. `tier1_abf_protected` : Bảo vệ tuyệt đối chuẩn ABF/BOM/MEP khi chọn tủ MỘC Tầng 1
   hoặc yêu cầu dựng 4 hệ tủ phẳng chuẩn xưởng (Bếp, Tủ áo, Kệ TV, Lavabo).
2. `skill_library`       : Ưu tiên gọi lại Hàm Xưởng đã duyệt trong `library/ruby_skills/`
   (< 1 giây, 0 tốn token) kèm tự trích kích thước từ prompt & Selection.
3. `tier2_agentic_ruby`  : Dual-Brain (`gemini_api` mặc định hoặc `antigravity_bridge` không tốn API),
   sử dụng `MocGeo` SDK + vòng lặp tự vá lỗi Ruby (tối đa 2 lần) + tùy chọn `Tự soi ảnh REV.02`.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional

import httpx
from dotenv import load_dotenv

from agents.auto_solver import solve_layout
from agents.bridge_hub import BridgeEnqueueRequest, bridge_hub, validate_ruby_code_safety
from agents.moc_geo_catalog import build_moc_geo_prompt_reference
from agents.ruby_skill_store import (
    extract_skill_param_overrides,
    match_skill,
    normalize_vi_text,
    render_skill_ruby,
)
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from agents.universal_engine import check_aabb_overlaps, compile_universal
from agents.v6_nl_planner import parse_vietnamese_command

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_AGENT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_AGENT_MODELS = ("gemini-3.5-flash", "gemini-flash-latest")
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _sanitize_error_text(text: str) -> str:
    """Che giấu tham số ?key=... trong thông báo lỗi HTTP để không lộ GEMINI_API_KEY."""
    return re.sub(r"([?&]key=)[^&\s'\"]+", r"\1***", str(text or ""))


def _post_gemini_with_fallback(
    api_key: str,
    primary_model: str,
    payload: Dict[str, Any],
    timeout: float = 60.0,
) -> Dict[str, Any]:
    """Gọi Gemini generateContent, tự lùi sang model dự phòng khi gặp 404/503/429 hoặc timeout."""
    candidates: List[str] = [primary_model]
    for fb in FALLBACK_AGENT_MODELS:
        if fb not in candidates:
            candidates.append(fb)

    last_exc: Optional[Exception] = None
    with httpx.Client(timeout=timeout) as client:
        for idx, mdl in enumerate(candidates):
            url = f"{GEMINI_API_BASE}/{mdl}:generateContent?key={api_key}"
            try:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                return resp.json()
            except httpx.TimeoutException as exc:
                last_exc = exc
                if idx + 1 < len(candidates):
                    continue
                raise RuntimeError(f"Gemini API quá thời gian phản hồi ({int(timeout)}s): {_sanitize_error_text(str(exc))}") from exc
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                status = exc.response.status_code if exc.response is not None else 0
                if status in (404, 429, 503) and idx + 1 < len(candidates):
                    continue
                raise RuntimeError(_sanitize_error_text(str(exc))) from exc
            except Exception as exc:
                last_exc = exc
                raise RuntimeError(_sanitize_error_text(str(exc))) from exc
    raise RuntimeError(_sanitize_error_text(str(last_exc or "Gemini API error")))

RouteKind = Literal["tier1_abf_protected", "skill_library", "tier2_agentic_ruby"]
BrainMode = Literal["gemini_api", "antigravity_bridge"]

# Từ khóa đặc trưng đồ kiến trúc / nội thất Tầng 2 (không thuộc 4 hệ tủ phẳng Tầng 1)
_TIER2_KEYWORDS = (
    "vach bo cong",
    "vach cong",
    "bo cong",
    "giat cap",
    "lam go",
    "nan go",
    "lam song",
    "phao chi",
    "phao tran",
    "phao chan tuong",
    "khung chi",
    "chi tuong",
    "nep inox",
    "tran thach cao",
    "tran giat cap",
    "khe hat sang",
    "cau thang",
    "lan can",
    "tay vin",
    "chieu nghi",
    "tuong xay",
    "vach ngan",
    "cua vom",
    "vom go",
    "tro cua",
    "cad 2d",
    "ban dao bo cong",
    "quay bar",
    "tan co dien",
    "cot tron",
)

# Từ khóa 4 hệ tủ sản xuất Tầng 1
_TIER1_CABINET_KEYWORDS = (
    "tu bep",
    "bep chu i",
    "bep chu l",
    "tu ao",
    "tu quan ao",
    "ke tv",
    "ke tivi",
    "vach tv",
    "vach tivi",
    "tu lavabo",
    "tu chau",
    "lavabo",
)

RubyGenCallable = Callable[[str, Optional[Dict[str, Any]], Optional[str], Optional[str]], Dict[str, Any]]
VisualReviewCallable = Callable[[str, str, str, Optional[str]], Dict[str, Any]]


def _is_tier1_selection(selection_context: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(selection_context, dict):
        return False
    if selection_context.get("selection_kind") == "moc_tier1_cabinet":
        return True
    meta = selection_context.get("moc_tier1")
    return isinstance(meta, dict) and meta.get("is_abf_protected", True) is True


def classify_route(
    prompt: str,
    selection_context: Optional[Dict[str, Any]] = None,
    prefer_skill: bool = True,
    force_tier2: bool = False,
    skills_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Phân luồng thông minh 3 nhánh: Tầng 1 ABF -> Kho Skill -> Tầng 2 Agentic."""
    norm = normalize_vi_text(prompt)

    # Nhánh 1A: Người dùng đang chọn trực tiếp tủ MỘC Tầng 1 trong SketchUp -> Bảo vệ chuẩn ABF
    if not force_tier2 and _is_tier1_selection(selection_context):
        tier1_meta = (selection_context or {}).get("moc_tier1") or {}
        return {
            "route": "tier1_abf_protected",
            "reason": (
                f"Dang chon tu MOC Tang 1 ({tier1_meta.get('cabinet_id') or 'ABF'}) — "
                "dinh tuyen ve loi Parametric de giu 100% chuan ABF/BOM/MEP."
            ),
            "tier1_protected": True,
            "matched_skill": None,
            "extracted_params": {},
        }

    has_tier2_kw = any(kw in norm for kw in _TIER2_KEYWORDS)
    has_tier1_kw = any(kw in norm for kw in _TIER1_CABINET_KEYWORDS)

    # Nhánh 1B: Câu lệnh dựng mới rõ ràng 4 hệ tủ chuẩn xưởng (không pha đồ kiến trúc Tầng 2)
    if not force_tier2 and has_tier1_kw and not has_tier2_kw:
        return {
            "route": "tier1_abf_protected",
            "reason": "Yeu cau thuoc 4 he tu san xuat chuan xuong (Bep/Ao/TV/Lavabo) -> chay loi Tang 1 ABF.",
            "tier1_protected": True,
            "matched_skill": None,
            "extracted_params": {},
        }

    # Nhánh 2: Khớp Hàm Xưởng có sẵn trong library/ruby_skills/ (< 1s, 0 token)
    if prefer_skill:
        matched = match_skill(prompt, skills_dir=skills_dir, min_score=1.0)
        if matched is not None:
            skill_meta = matched["skill"]
            extracted = extract_skill_param_overrides(prompt, skill_meta, selection_context=selection_context)
            return {
                "route": "skill_library",
                "reason": (
                    f"Khop ham xuong co san '{skill_meta['name_vi']}' "
                    f"(diem={matched['score']}) — dung tuc thi <1s, 0 ton token."
                ),
                "tier1_protected": False,
                "matched_skill": skill_meta,
                "match_score": matched["score"],
                "extracted_params": extracted,
            }

    # Nhánh 3: Đồ kiến trúc / trang trí tự do / sửa khối ngoài Tầng 1
    return {
        "route": "tier2_agentic_ruby",
        "reason": "Yeu cau kien truc/noi that tu do hoac chinh sua Selection ngoai Tang 1 -> chay Tang 2 Agentic + MocGeo SDK.",
        "tier1_protected": False,
        "matched_skill": None,
        "extracted_params": {},
    }


def _strip_code_fences(raw_text: str) -> str:
    txt = str(raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    return txt.strip()


def _parse_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = _strip_code_fences(raw_text)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if m:
        data = json.loads(m.group(0))
        if isinstance(data, dict):
            return data
    raise ValueError("Khong phan tich duoc JSON tra ve tu AI.")


def _resolve_gemini_key_and_model() -> tuple[str, str]:
    load_dotenv(BASE_DIR / ".env", override=False)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("MOC_AGENT_MODEL", DEFAULT_AGENT_MODEL).strip() or DEFAULT_AGENT_MODEL
    return api_key, model


def _build_gemini_ruby_system_prompt() -> str:
    sdk_ref = build_moc_geo_prompt_reference()
    return (
        "Bạn là kỹ sư kiến trúc & nội thất SketchUp 2023 Ruby của hệ thống MỘC v6.5.\n"
        "NHIỆM VỤ: Chuyển yêu cầu tiếng Việt (và ảnh mẫu / ngữ cảnh Selection nếu có) thành mã Ruby sạch "
        "chạy bên trong `MocStudioV6::RubySandbox`.\n\n"
        "BIẾN CÓ SẴN TRONG SANDBOX:\n"
        "- `geo` (hoặc `MocGeo`): MocGeo Ruby SDK (ưu tiên gọi hàm SDK thay vì viết toán 3D từ đầu!).\n"
        "- `entities`, `model`, `selection`, `selection_context`, `layers`, `materials`, `result`, `log(msg)`.\n"
        "- `pt(x_mm, y_mm, z_mm)` trả về `Geom::Point3d`, `create_decor_group(name)` tạo group Tầng 2 chuẩn layer.\n\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Mọi kích thước tính bằng `mm` (gọi `.mm` khi tạo `Geom::Point3d`/`pushpull`, còn hàm `geo.*` nhận trực tiếp số `mm`).\n"
        "2. TUYỆT ĐỐI KHÔNG gọi `system`, backticks, `exec`, `File.delete/write`, `Net::HTTP`, `model.save`, `entities.clear!`, `exit`.\n"
        "3. Không gọi `model.start_operation` / `commit_operation` vì Sandbox đã bọc 1 bước Ctrl+Z.\n"
        "4. Trả về DUY NHẤT 1 đối tượng JSON có đúng 3 khóa:\n"
        '   {"explanation_vi": "giải thích ngắn", "operation_name": "MOC ...", "ruby_code": "..."}'
        f"\n\n{sdk_ref}"
    )


def call_gemini_generate_ruby(
    prompt: str,
    selection_context: Optional[Dict[str, Any]] = None,
    reference_image_base64: Optional[str] = None,
    error_feedback: Optional[str] = None,
) -> Dict[str, Any]:
    """Gọi Gemini API để sinh mã Ruby dùng MocGeo SDK."""
    api_key, model = _resolve_gemini_key_and_model()
    if not api_key:
        raise RuntimeError(
            "Chua cau hinh GEMINI_API_KEY trong .env. Hay them GEMINI_API_KEY hoac chuyen sang brain_mode='antigravity_bridge'."
        )

    user_sections = [f"YÊU CẦU NGƯỜI DÙNG:\n{prompt}"]
    if selection_context:
        sel_json = json.dumps(selection_context, ensure_ascii=False)[:3500]
        user_sections.append(f"NGỮ CẢNH SELECTION ĐANG CHỌN TRONG SKETCHUP:\n{sel_json}")
    if error_feedback:
        user_sections.append(
            f"LỖI Ở LẦN CHẠY TRƯỚC (HÃY SỬA DỨT ĐIỂM VÀ TRẢ LẠI TOÀN BỘ MÃ RUBY ĐÚNG):\n{error_feedback}"
        )

    parts: List[Dict[str, Any]] = [{"text": "\n\n".join(user_sections)}]
    if reference_image_base64:
        b64 = reference_image_base64.split(",", 1)[-1] if reference_image_base64.startswith("data:") else reference_image_base64
        parts.append({"inline_data": {"mime_type": "image/png", "data": b64}})

    payload = {
        "system_instruction": {"parts": [{"text": _build_gemini_ruby_system_prompt()}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    body = _post_gemini_with_fallback(api_key, model, payload, timeout=60.0)

    text = body["candidates"][0]["content"]["parts"][0]["text"]
    parsed = _parse_json_object(text)
    if not str(parsed.get("ruby_code") or "").strip():
        raise ValueError("Gemini tra ve thieu khoa `ruby_code`.")
    return {
        "explanation_vi": str(parsed.get("explanation_vi") or "Da sinh ma Ruby dung hinh."),
        "operation_name": str(parsed.get("operation_name") or "MOC Agent Build"),
        "ruby_code": str(parsed["ruby_code"]),
    }


def call_gemini_visual_review(
    prompt: str,
    viewport_base64: str,
    current_ruby_code: str,
    reference_image_base64: Optional[str] = None,
) -> Dict[str, Any]:
    """Gọi Gemini Vision tự soi ảnh viewport `REV.01` và đề xuất `REV.02` nếu chưa đạt."""
    api_key, model = _resolve_gemini_key_and_model()
    if not api_key:
        return {"approved": True, "critique_vi": "Bo qua tu soi anh (chua co GEMINI_API_KEY).", "ruby_code": ""}

    review_instruction = (
        "Bạn là giám sát thiết kế 3D SketchUp. Hãy xem ảnh chụp viewport kết quả REV.01 vừa dựng "
        "so với yêu cầu gốc của người dùng (và ảnh mẫu nếu có).\n"
        "Nếu hình khối đã hợp lý, đúng tỷ lệ, không lệch/rời rạc -> trả về `approved: true`.\n"
        "Nếu cần chỉnh sửa đẹp hơn -> trả về `approved: false`, ghi rõ `critique_vi`, và viết lại toàn bộ `ruby_code` REV.02 dùng `geo.*`.\n"
        'Trả về DUY NHẤT 1 JSON: {"approved": true|false, "critique_vi": "...", "operation_name": "MOC REV.02", "ruby_code": "..."}'
    )
    vp_b64 = viewport_base64.split(",", 1)[-1] if viewport_base64.startswith("data:") else viewport_base64
    parts: List[Dict[str, Any]] = [
        {
            "text": (
                f"YÊU CẦU GỐC:\n{prompt}\n\n"
                f"MÃ RUBY REV.01 ĐÃ CHẠY:\n```ruby\n{current_ruby_code}\n```"
            )
        },
        {"inline_data": {"mime_type": "image/png", "data": vp_b64}},
    ]
    if reference_image_base64:
        ref_b64 = reference_image_base64.split(",", 1)[-1] if reference_image_base64.startswith("data:") else reference_image_base64
        parts.append({"inline_data": {"mime_type": "image/png", "data": ref_b64}})

    payload = {
        "system_instruction": {"parts": [{"text": review_instruction}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    body = _post_gemini_with_fallback(api_key, model, payload, timeout=60.0)

    text = body["candidates"][0]["content"]["parts"][0]["text"]
    parsed = _parse_json_object(text)
    return {
        "approved": bool(parsed.get("approved", True)),
        "critique_vi": str(parsed.get("critique_vi") or ""),
        "operation_name": str(parsed.get("operation_name") or "MOC Agent REV.02"),
        "ruby_code": str(parsed.get("ruby_code") or ""),
    }


def _execute_ruby_via_bridge(
    code: str,
    operation_name: str,
    capture_after: bool,
    session_id: Optional[str],
    wait_timeout_s: float,
) -> Dict[str, Any]:
    rec, _timed_out = bridge_hub.enqueue(
        BridgeEnqueueRequest(
            action="exec_ruby",
            params={
                "code": code,
                "operation_name": operation_name,
                "capture_after": capture_after,
                "viewport_width": 1280,
                "viewport_height": 720,
            },
            session_id=session_id,
            source="moc_agent",
            wait_timeout_s=wait_timeout_s,
        )
    )
    return rec.to_dict(include_viewport=True)


def _handle_tier1_abf_route(
    prompt: str,
    selection_context: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Xử lý an toàn qua lõi Tầng 1 MỘC v6 (100% chuẩn ABF + AABB Gate, 0 đụng chạm Ruby thô)."""
    parsed = parse_vietnamese_command(prompt, use_ai=False, base_dir=BASE_DIR)

    # Nếu đang chọn tủ Tầng 1 có spec ẩn, giữ nguyên cabinet_type & các thông số gốc mà user không yêu cầu đổi
    tier1_meta = (selection_context or {}).get("moc_tier1") if isinstance(selection_context, dict) else None
    existing_spec = tier1_meta.get("spec") if isinstance(tier1_meta, dict) else None
    replace_in_place = isinstance(tier1_meta, dict) and bool(tier1_meta.get("is_abf_protected", True))
    replace_origin: Optional[Dict[str, float]] = None
    if replace_in_place and isinstance(selection_context, dict):
        b = selection_context.get("bounds")
        if isinstance(b, dict) and all(k in b for k in ("x", "y", "z")):
            replace_origin = {"x": float(b["x"]), "y": float(b["y"]), "z": float(b["z"])}

    total_width = float(parsed.get("width") or parsed.get("total_width") or 3200.0)
    depth = parsed.get("depth")
    height = float(parsed.get("height") or 2700.0)
    brand = parsed.get("brand", "Eurogold")
    shape = parsed.get("shape", "I_SHAPE")
    segment2_width = parsed.get("segment2_width")
    req_features = list(parsed.get("features") or parsed.get("required_features") or [])

    if isinstance(existing_spec, dict):
        norm = normalize_vi_text(prompt)
        if not any(kw in norm for kw in _TIER1_CABINET_KEYWORDS):
            parsed["cabinet_type"] = existing_spec.get("cabinet_type", parsed["cabinet_type"])

        placement = existing_spec.get("placement") or {}
        segs = placement.get("segments") or []
        has_explicit_width = bool(re.search(r"\b(?:dai|rong|ngang)\s*(?:len|xuong|thanh|la|khoang)?\s*\d", norm))
        height_match = re.search(r"\b(?:cao|tran)\s*(?:len|xuong|thanh|la|khoang)?\s*(\d+\s*m\s*\d{1,3}|\d+(?:[.,]\d+)?\s*m\b|\d{3,5}\s*mm\b|\d{3,5}\b)", norm)
        depth_match = re.search(r"\b(?:sau)\s*(?:len|xuong|thanh|la|khoang)?\s*(\d+\s*m\s*\d{1,3}|\d+(?:[.,]\d+)?\s*m\b|\d{3,5}\s*mm\b|\d{3,5}\b)", norm)

        if segs and (not has_explicit_width) and (height_match or depth_match or not re.search(r"\b\d+\s*m\s*\d+|\b\d{3,5}\s*mm", norm)):
            total_width = float(segs[0].get("length", total_width))
        if len(segs) >= 2 and segment2_width is None and not re.search(r"chu\s*i\b", norm):
            shape = placement.get("shape") or "L_SHAPE"
            segment2_width = float(segs[1].get("length", 0.0)) or None

        existing_h = existing_spec.get("total_height") or existing_spec.get("height")
        if height_match:
            from agents.ruby_skill_store import _parse_dim_mm
            parsed_h = _parse_dim_mm(height_match.group(1))
            if parsed_h and parsed_h >= 600.0:
                height = parsed_h
        elif existing_h:
            height = float(existing_h)

        existing_d = existing_spec.get("depth")
        if depth_match:
            from agents.ruby_skill_store import _parse_dim_mm
            parsed_d = _parse_dim_mm(depth_match.group(1))
            if parsed_d and parsed_d >= 200.0:
                depth = parsed_d
        elif existing_d and depth is None:
            depth = float(existing_d)

        existing_brand = existing_spec.get("hardware_brand") or existing_spec.get("brand")
        if existing_brand and not any(b_kw in norm for b_kw in ("eurogold", "hafele", "blum", "cariny", "gariss")):
            brand = str(existing_brand)

        # Hợp nhất danh sách tính năng cũ + tính năng mới người dùng vừa yêu cầu thêm
        existing_feats = existing_spec.get("required_features") or []
        if isinstance(existing_feats, list):
            merged = list(existing_feats)
            for f in req_features:
                if f not in merged:
                    merged.append(f)
            req_features = merged

    plans = solve_layout(
        cabinet_type=parsed["cabinet_type"],
        total_width=total_width,
        depth=depth,
        height=height,
        brand=brand,
        required_features=req_features or None,
        shape=shape,
        segment2_width=segment2_width,
        tv_code=parsed.get("tv_code"),
        include_soundbar=bool(parsed.get("include_soundbar", False)),
        basin_code=parsed.get("basin_code"),
        include_mirror=bool(parsed.get("include_mirror", True)),
        base_dir=BASE_DIR,
    )
    pa1_spec = plans["PA1_BALANCED"]
    compiled = compile_universal(pa1_spec, base_dir=BASE_DIR)
    overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
    payload = build_abf_export_payload(compiled=compiled, spec=pa1_spec)
    abf_errors = validate_abf_payload(payload)
    payload["moc_v6_spec"] = pa1_spec.model_dump(mode="json")

    mode_note = (
        f"Sẵn sàng thay thế tại chỗ tủ cũ tại ({replace_origin['x']:.0f}, {replace_origin['y']:.0f}, {replace_origin['z']:.0f}) trong 1 bước Ctrl+Z."
        if replace_in_place and replace_origin
        else "Sẵn sàng dựng mới chuẩn ABF vào SketchUp."
    )
    return {
        "ok": len(overlaps) == 0 and len(abf_errors) == 0,
        "route": "tier1_abf_protected",
        "tier1_protected": True,
        "replace_in_place": replace_in_place,
        "replace_origin": replace_origin,
        "explanation_vi": (
            f"Đã định tuyến qua Lõi Tầng 1 MỘC v6 ({parsed['cabinet_type']}, rộng {total_width:.0f}mm, cao {height:.0f}mm) "
            f"— giữ nguyên 100% chuẩn ABF CNC ({payload.get('board_count', 0)} tấm ván, 0 giao cắt). {mode_note}"
        ),
        "parsed_intent": parsed,
        "spec": pa1_spec.model_dump(mode="json"),
        "build_payload": payload,
        "aabb_overlaps": overlaps,
        "abf_errors": abf_errors,
        "can_save_as_skill": False,
        "revisions": [],
    }


def handle_agent_chat(
    prompt: str,
    selection_context: Optional[Dict[str, Any]] = None,
    reference_image_base64: Optional[str] = None,
    brain_mode: BrainMode = "gemini_api",
    prefer_skill: bool = True,
    force_tier2: bool = False,
    visual_review: bool = False,
    execute_in_sketchup: bool = True,
    max_code_retries: int = 2,
    session_id: Optional[str] = None,
    bridge_timeout_s: float = 20.0,
    skills_dir: Optional[Path] = None,
    ruby_gen_fn: Optional[RubyGenCallable] = None,
    visual_review_fn: Optional[VisualReviewCallable] = None,
) -> Dict[str, Any]:
    """Điểm vào thống nhất của MỘC Agent (Smart Router + Skill Store + Dual-Brain + REV.02)."""
    bridge_status = bridge_hub.get_status()
    sketchup_online = bool(bridge_status.get("connected"))

    # Nếu chưa truyền selection_context và SketchUp đang online -> tự đọc Selection sâu mới nhất
    effective_selection = selection_context
    if effective_selection is None and execute_in_sketchup and sketchup_online:
        sel_rec, _ = bridge_hub.enqueue(
            BridgeEnqueueRequest(
                action="get_selection_context",
                params={},
                session_id=session_id,
                source="moc_agent",
                wait_timeout_s=min(bridge_timeout_s, 6.0),
            )
        )
        if sel_rec.ok and isinstance(sel_rec.result, dict):
            effective_selection = sel_rec.result

    decision = classify_route(
        prompt=prompt,
        selection_context=effective_selection,
        prefer_skill=prefer_skill,
        force_tier2=force_tier2,
        skills_dir=skills_dir,
    )
    route: RouteKind = decision["route"]

    # ------------------------------------------------------------------
    # LUỒNG 1: Tầng 1 Bảo vệ ABF
    # ------------------------------------------------------------------
    if route == "tier1_abf_protected":
        res = _handle_tier1_abf_route(prompt, effective_selection)
        res["route_reason"] = decision["reason"]
        return res

    # ------------------------------------------------------------------
    # LUỒNG 2: Gọi thẳng Hàm Xưởng có sẵn trong library/ruby_skills/
    # ------------------------------------------------------------------
    if route == "skill_library":
        skill_meta = decision["matched_skill"]
        rendered = render_skill_ruby(
            skill_meta["skill_id"],
            overrides=decision.get("extracted_params") or {},
            skills_dir=skills_dir,
        )
        exec_res: Optional[Dict[str, Any]] = None
        viewport_b64: Optional[str] = None
        if execute_in_sketchup and sketchup_online:
            exec_res = _execute_ruby_via_bridge(
                code=rendered["ruby_code"],
                operation_name=f"MOC Skill: {skill_meta['name_vi']}",
                capture_after=True,
                session_id=session_id,
                wait_timeout_s=bridge_timeout_s,
            )
            viewport_b64 = exec_res.get("viewport_base64")

        ok = True if exec_res is None else bool(exec_res.get("ok"))
        return {
            "ok": ok,
            "route": "skill_library",
            "route_reason": decision["reason"],
            "tier1_protected": False,
            "explanation_vi": (
                f"Đã gọi hàm xưởng `{skill_meta['skill_id']}` (0 tốn token) với thông số: "
                f"{json.dumps(rendered['resolved_params'], ensure_ascii=False)}."
            ),
            "skill_id": skill_meta["skill_id"],
            "resolved_params": rendered["resolved_params"],
            "ruby_code": rendered["ruby_code"],
            "executed_in_sketchup": exec_res is not None,
            "execution": exec_res,
            "viewport_base64": viewport_b64,
            "can_save_as_skill": False,
            "revisions": [
                {
                    "rev": "SKILL",
                    "ok": ok,
                    "operation_name": f"MOC Skill: {skill_meta['name_vi']}",
                    "error": exec_res.get("error") if exec_res else None,
                }
            ],
        }

    # ------------------------------------------------------------------
    # LUỒNG 3A: Dual-Brain — Antigravity Bridge Handoff (0 tốn API ngoài)
    # ------------------------------------------------------------------
    if brain_mode == "antigravity_bridge":
        return {
            "ok": True,
            "route": "tier2_agentic_ruby",
            "route_reason": decision["reason"],
            "brain_mode": "antigravity_bridge",
            "tier1_protected": False,
            "explanation_vi": (
                "Đã đóng gói yêu cầu sang chế độ Antigravity Live Bridge (0 tốn Gemini API). "
                "Anh có thể nhắn trực tiếp cho Antigravity dùng `scripts/su_bridge.py` để dựng và tự soi ảnh."
            ),
            "sketchup_online": sketchup_online,
            "handoff_brief": {
                "prompt": prompt,
                "selection_context": effective_selection,
                "has_reference_image": bool(reference_image_base64),
                "recommended_cli": "python scripts/su_bridge.py exec --file <script.rb> --capture output/view.png",
                "sdk_reference": build_moc_geo_prompt_reference(),
            },
            "ruby_code": None,
            "viewport_base64": None,
            "can_save_as_skill": False,
            "revisions": [],
        }

    # ------------------------------------------------------------------
    # LUỒNG 3B: Dual-Brain — Gemini API + Self-Heal (<= 2 lần) + Tùy chọn REV.02
    # ------------------------------------------------------------------
    gen_fn = ruby_gen_fn or call_gemini_generate_ruby
    review_fn = visual_review_fn or call_gemini_visual_review

    revisions: List[Dict[str, Any]] = []
    retries_limit = max(0, min(int(max_code_retries), 2))
    error_feedback: Optional[str] = None
    final_code = ""
    final_explanation = ""
    final_op = "MOC Agent Build"
    final_exec: Optional[Dict[str, Any]] = None
    final_viewport: Optional[str] = None
    rev1_ok = False

    for attempt in range(retries_limit + 1):
        rev_label = "REV.01" if attempt == 0 else f"REV.01_FIX{attempt}"
        try:
            gen = gen_fn(prompt, effective_selection, reference_image_base64, error_feedback)
        except Exception as exc:
            revisions.append({"rev": rev_label, "ok": False, "error": str(exc)})
            return {
                "ok": False,
                "route": "tier2_agentic_ruby",
                "route_reason": decision["reason"],
                "brain_mode": "gemini_api",
                "tier1_protected": False,
                "explanation_vi": f"Lỗi gọi Gemini API: {exc}",
                "ruby_code": final_code or None,
                "viewport_base64": None,
                "can_save_as_skill": False,
                "revisions": revisions,
            }

        final_code = str(gen.get("ruby_code") or "")
        final_explanation = str(gen.get("explanation_vi") or "")
        final_op = str(gen.get("operation_name") or "MOC Agent Build")

        # Kiểm tra Sandbox Lớp 1 trước khi gửi sang SketchUp
        violations = validate_ruby_code_safety(final_code)
        if violations:
            error_feedback = "SANDBOX_VIOLATION: " + "; ".join(violations)
            revisions.append({"rev": rev_label, "ok": False, "error": error_feedback, "operation_name": final_op})
            continue

        if not (execute_in_sketchup and sketchup_online):
            rev1_ok = True
            revisions.append(
                {
                    "rev": rev_label,
                    "ok": True,
                    "operation_name": final_op,
                    "note": "Da sinh ma Ruby hop le (chua ket noi SketchUp de chay truc tiep).",
                }
            )
            break

        exec_res = _execute_ruby_via_bridge(
            code=final_code,
            operation_name=final_op,
            capture_after=True,
            session_id=session_id,
            wait_timeout_s=bridge_timeout_s,
        )
        final_exec = exec_res
        if exec_res.get("ok") is True:
            rev1_ok = True
            final_viewport = exec_res.get("viewport_base64")
            revisions.append(
                {
                    "rev": rev_label,
                    "ok": True,
                    "operation_name": final_op,
                    "entities_delta": (exec_res.get("result") or {}).get("entities_delta"),
                }
            )
            break

        tb_lines = exec_res.get("traceback") or []
        error_feedback = f"{exec_res.get('error')}\nTraceback:\n" + "\n".join(tb_lines[:8])
        revisions.append({"rev": rev_label, "ok": False, "operation_name": final_op, "error": exec_res.get("error")})

    # Tùy chọn bật "AI tự soi ảnh & chỉnh REV.02"
    visual_critique = ""
    if rev1_ok and visual_review and final_viewport and execute_in_sketchup and sketchup_online:
        try:
            review = review_fn(prompt, final_viewport, final_code, reference_image_base64)
            visual_critique = str(review.get("critique_vi") or "")
            rev2_code = str(review.get("ruby_code") or "").strip()
            if review.get("approved") is False and rev2_code:
                rev2_violations = validate_ruby_code_safety(rev2_code)
                if not rev2_violations:
                    # Hoàn tác sạch REV.01 trong đúng 1 bước Ctrl+Z trước khi dựng REV.02
                    bridge_hub.enqueue(
                        BridgeEnqueueRequest(
                            action="undo_last",
                            params={},
                            session_id=session_id,
                            source="moc_agent",
                            wait_timeout_s=min(bridge_timeout_s, 5.0),
                        )
                    )
                    rev2_op = str(review.get("operation_name") or "MOC Agent REV.02")
                    rev2_exec = _execute_ruby_via_bridge(
                        code=rev2_code,
                        operation_name=rev2_op,
                        capture_after=True,
                        session_id=session_id,
                        wait_timeout_s=bridge_timeout_s,
                    )
                    if rev2_exec.get("ok") is True:
                        final_code = rev2_code
                        final_op = rev2_op
                        final_exec = rev2_exec
                        final_viewport = rev2_exec.get("viewport_base64") or final_viewport
                        final_explanation = visual_critique or final_explanation
                        revisions.append(
                            {
                                "rev": "REV.02",
                                "ok": True,
                                "operation_name": rev2_op,
                                "critique_vi": visual_critique,
                            }
                        )
                    else:
                        revisions.append(
                            {
                                "rev": "REV.02",
                                "ok": False,
                                "operation_name": rev2_op,
                                "error": rev2_exec.get("error"),
                                "critique_vi": visual_critique,
                            }
                        )
                else:
                    revisions.append(
                        {
                            "rev": "REV.02",
                            "ok": False,
                            "error": "SANDBOX_VIOLATION: " + "; ".join(rev2_violations),
                        }
                    )
            else:
                revisions.append(
                    {
                        "rev": "VISUAL_CHECK",
                        "ok": True,
                        "approved": True,
                        "critique_vi": visual_critique or "Anh REV.01 da dat yeu cau.",
                    }
                )
        except Exception as exc:
            revisions.append({"rev": "VISUAL_CHECK", "ok": False, "error": str(exc)})

    return {
        "ok": rev1_ok,
        "route": "tier2_agentic_ruby",
        "route_reason": decision["reason"],
        "brain_mode": "gemini_api",
        "tier1_protected": False,
        "explanation_vi": final_explanation,
        "visual_critique_vi": visual_critique,
        "operation_name": final_op,
        "ruby_code": final_code,
        "executed_in_sketchup": final_exec is not None,
        "execution": final_exec,
        "viewport_base64": final_viewport,
        "can_save_as_skill": rev1_ok and bool(final_code.strip()),
        "revisions": revisions,
    }
