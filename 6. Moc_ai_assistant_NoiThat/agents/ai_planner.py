"""AI Planner GĐ 1: nhận tiếng Việt + ảnh mẫu + Box, tự sửa lỗi tối đa 2 vòng."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable, Literal, Optional, Tuple

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec, CompiledCabinet, WorldTransform

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class BoxInput(BaseModel):
    width: float = Field(..., gt=0.0)
    depth: float = Field(..., gt=0.0)
    height: float = Field(..., gt=0.0)
    base_z: float = 0.0
    world_transform: WorldTransform = Field(default_factory=WorldTransform)
    ceiling_height: Optional[float] = None


class AIPlanRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    box: BoxInput
    cabinet_type: Literal["wardrobe"] = "wardrobe"
    room_name: str = "PN_MASTER"
    factory_profile: str = "xuong_mac_dinh"
    image_base64: Optional[str] = None
    image_mime_type: str = "image/jpeg"


class MissingAPIKeyError(RuntimeError):
    """Không tìm thấy GEMINI_API_KEY trong biến môi trường."""


class AIProviderError(RuntimeError):
    """Lỗi giao tiếp hoặc phản hồi lỗi HTTP từ nhà cung cấp AI (Gemini API)."""


class AIPlanValidationError(ValueError):
    """Hết số vòng retry nhưng AI vẫn không sinh được CabinetSpec hợp lệ không BLOCK."""

    def __init__(self, message: str, last_error: str, attempts: int) -> None:
        super().__init__(message)
        self.last_error = last_error
        self.attempts = attempts


def _extract_json_text(raw_text: str) -> str:
    """Bóc chuỗi JSON sạch từ phản hồi LLM (hỗ trợ cả khối ```json ... ```)."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return text


def _call_gemini_api(
    prompt_text: str,
    image_base64: Optional[str] = None,
    image_mime_type: str = "image/jpeg",
) -> str:
    """Gọi trực tiếp Gemini REST API qua httpx (không phụ thuộc SDK ngoài)."""
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise MissingAPIKeyError("Thiếu biến môi trường GEMINI_API_KEY để gọi AI Planner.")

    primary_model = (
        os.getenv("GEMINI_PLANNER_MODEL", DEFAULT_GEMINI_MODEL).strip()
        or DEFAULT_GEMINI_MODEL
    )
    candidate_models = [primary_model]
    for fallback_model in FALLBACK_GEMINI_MODELS:
        if fallback_model not in candidate_models:
            candidate_models.append(fallback_model)

    parts = [{"text": prompt_text}]
    if image_base64:
        parts.append(
            {
                "inlineData": {
                    "mimeType": image_mime_type,
                    "data": image_base64,
                }
            }
        )

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }

    response: Optional[httpx.Response] = None
    for idx, model in enumerate(candidate_models):
        url = f"{GEMINI_API_BASE}/{model}:generateContent?key={api_key}"
        try:
            response = httpx.post(url, json=payload, timeout=30.0)
            response.raise_for_status()
            break
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            msg = exc.response.text.strip()
            try:
                err_body = exc.response.json()
                if isinstance(err_body, dict) and isinstance(err_body.get("error"), dict):
                    msg = str(err_body["error"].get("message") or msg)
            except Exception:
                pass
            if status == 404 and idx + 1 < len(candidate_models):
                continue
            raise AIProviderError(f"Gemini API lỗi HTTP {status}: {msg}") from exc
        except httpx.RequestError as exc:
            raise AIProviderError(f"Không kết nối được Gemini API: {exc}") from exc

    assert response is not None
    body = response.json()
    try:
        return str(body["candidates"][0]["content"]["parts"][0]["text"])
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"Phản hồi Gemini không hợp lệ: {body}") from exc


def _build_planner_prompt(req: AIPlanRequest, last_error: Optional[str], attempt: int) -> str:
    ceiling_h = (
        req.box.ceiling_height
        if req.box.ceiling_height is not None
        else max(2700.0, req.box.base_z + req.box.height)
    )
    box_info = {
        "cabinet_type": req.cabinet_type,
        "room_name": req.room_name,
        "factory_profile": req.factory_profile,
        "width": req.box.width,
        "depth": req.box.depth,
        "height": req.box.height,
        "base_z": req.box.base_z,
        "ceiling_height": ceiling_h,
        "world_transform": req.box.world_transform.model_dump(),
    }

    base_prompt = (
        "Bạn là kiến trúc sư nội thất hệ MỘC. Hãy trả về DUY NHẤT 1 JSON hợp lệ theo schema "
        "CabinetSpec v5.5.1 (không thêm giải thích ngoài JSON).\n"
        f"Yêu cầu người dùng: {req.prompt}\n"
        f"Thông số Box cố định (mm): {json.dumps(box_info, ensure_ascii=False)}\n"
        "Ràng buộc bắt buộc:\n"
        "- schema_version = '5.5.1'\n"
        "- cabinet_type = 'wardrobe'\n"
        f"- moc_cabinet_id chuẩn: 'TA01_{req.room_name}_AI' (định dạng 'TA01_<ROOM>_AI').\n"
        "- placement.shape = 'I_SHAPE', wall_polyline = [[0.0, 0.0], [width, 0.0]], "
        "segments = [{'id': 'SEG_A', 'length': width, 'base_depth': depth, 'upper_depth': depth}]\n"
        "- Tổng width các module + left_wall_filler + right_wall_filler <= width (ưu tiên bằng đúng width).\n"
        "- Với cánh mở (HINGED), mỗi cánh nên <= 600mm để không bị lỗi BLOCK (ví dụ khoang 800mm dùng door_count=2).\n"
        "- Các giá trị CabinetOverrides & ModuleSpec hợp lệ:\n"
        "  * overrides: door_type ('HINGED' | 'SLIDING'), total_height, upper_cabinet_height, plinth_height, top_filler, left_wall_filler, right_wall_filler, left_exposed.\n"
        "  * Bắt buộc overrides.total_height = đúng chiều cao height của Box đầu vào (không tự giảm chiều cao).\n"
        "  * module: id ('M1', 'M2', ...), segment_id ('SEG_A'), role ('HANGING_LONG' | 'HANGING_SHORT' | 'SHELVES' | 'OPEN_SHELF' | 'ROUNDED_END_SHELF'), "
        "tier ('FULL'), width, door_count, door_material ('WOOD' | 'GLASS'), inner_drawers (int >= 0), "
        "module_overrides (hỗ trợ {'outer_drawers': <số nguyên>} cho ngăn kéo ngoài ở đáy khoang).\n"
        "  * Quy tắc phân biệt hộc hở, kệ bo cong và nẹp tường:\n"
        "    - OPEN_SHELF: hộc tủ / kệ trang trí đợt hở không cánh (door_count = 0, vd: 'hộc tủ 400 bên trái').\n"
        "    - ROUNDED_END_SHELF: hộc đợt bo cong đầu hồi không cánh (door_count = 0, vd: 'hộc đợt bo cong 250 bên phải').\n"
        "    - TUYỆT ĐỐI KHÔNG đưa hộc tủ trang trí hay kệ bo cong vào left_wall_filler / right_wall_filler. "
        "Nẹp tường (wall_filler) chỉ dùng cho khe bù tường hẹp (<= 120mm) khi người dùng yêu cầu rõ 'nẹp tường'.\n"
        "- Quy chuẩn kỹ thuật tủ áo mặc định:\n"
        "  * Khối tủ dưới ưu tiên 2200–2300mm (khi total_height >= 2600, đặt upper_cabinet_height = total_height - plinth_height - top_filler - 2200).\n"
        "  * Cánh trên ưu tiên vát chéo 45° (không tay nắm nổi); cánh dưới dùng tay nắm dọc.\n"
        "  * Ngăn kéo không tay nắm, khe móc 25mm; ngăn kéo trong cánh mở (HINGED) tự động có nẹp chặn bản lề 60mm hai bên.\n"
    )
    if attempt > 0 and last_error:
        base_prompt += (
            f"\nLỖI Ở LẦN THỬ TRƯỚC (lần {attempt}):\n{last_error}\n"
            "Hãy sửa triệt để lỗi trên và trả về lại JSON CabinetSpec hoàn chỉnh.\n"
        )
    return base_prompt


def plan_cabinet_with_ai(
    req: AIPlanRequest,
    max_retries: int = 2,
    llm_callable: Optional[Callable[[str, Optional[str], str], str]] = None,
    base_dir: Optional[Path] = None,
) -> Tuple[CabinetSpec, CompiledCabinet, int]:
    """Lập kế hoạch `CabinetSpec` bằng AI với vòng tự sửa tối đa `max_retries` lần."""
    caller = llm_callable if llm_callable is not None else _call_gemini_api
    last_error = ""
    total_attempts = max_retries + 1

    for attempt in range(total_attempts):
        prompt_text = _build_planner_prompt(req, last_error or None, attempt)
        raw_response = caller(prompt_text, req.image_base64, req.image_mime_type)

        try:
            clean_json = _extract_json_text(raw_response)
            data = json.loads(clean_json)
            spec = CabinetSpec.model_validate(data)
            spec.placement.base_z = float(req.box.base_z)
            spec.placement.world_transform = req.box.world_transform.model_copy()
            spec.placement.segments[0].length = float(req.box.width)
            spec.placement.segments[0].base_depth = float(req.box.depth)
            spec.placement.segments[0].upper_depth = float(req.box.depth)
            spec.placement.wall_polyline = [(0.0, 0.0), (float(req.box.width), 0.0)]
            spec.overrides.total_height = float(req.box.height)
            spec.ceiling_height = max(
                float(spec.ceiling_height),
                float(req.box.base_z + req.box.height),
            )
            compiled = compile_cabinet(spec, base_dir=base_dir)
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            continue

        if compiled.audit_report.status == "BLOCK":
            block_messages = [
                f"{item.code}: {item.message}"
                for item in compiled.audit_report.items
                if item.level == "BLOCK"
            ]
            last_error = "Audit BLOCK: " + "; ".join(block_messages or ["Không rõ nguyên nhân BLOCK."])
            continue

        return spec, compiled, attempt

    raise AIPlanValidationError(
        f"AI Planner không thể sinh CabinetSpec hợp lệ sau {total_attempts} lần thử. Lỗi cuối: {last_error}",
        last_error=last_error,
        attempts=total_attempts,
    )
