"""Unified Hybrid LLM Router (Auto-Local Ollama + Zero-Cost Free-Tier Cloud Pool).

Optimized for Xeon 28T / 64GB RAM / GTX 1060 3GB (Cloud Free-Tier Pool 0đ)
and future 16GB+ VRAM workstations (Local Ollama 0đ unlimited):
- Automatically rotates across configured Free-Tier OpenAI-compatible providers
  (Gemini AI Studio Free -> Groq Free -> OpenRouter :free) on HTTP 429 rate limits
  with exponential backoff so continuous Maker-Critic loops never incur cost.
- Supports Groq Whisper Large-v3-Turbo Free API for Vietnamese voice notes.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, Type, TypeVar

import httpx
import yaml
from dotenv import load_dotenv
from openai import AsyncOpenAI, NotFoundError, RateLimitError
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

T = TypeVar("T", bound=BaseModel)


@dataclass
class GPUStatus:
    available: bool
    name: str = "Unknown"
    total_vram_mb: int = 0
    used_vram_mb: int = 0

    @property
    def total_vram_gb(self) -> float:
        return round(self.total_vram_mb / 1024.0, 2)

    @property
    def used_pct(self) -> float:
        if self.total_vram_mb <= 0:
            return 0.0
        return round((self.used_vram_mb / self.total_vram_mb) * 100.0, 1)


@dataclass
class FreeProviderSlot:
    name: str
    base_url: str
    api_key: str
    model_smart: str
    model_fast: str
    model_vision: str
    supports_vision: bool = True
    cooldown_until: float = 0.0


def probe_gpu_status() -> GPUStatus:
    """Query local NVIDIA GPU VRAM via nvidia-smi."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        if not out:
            return GPUStatus(available=False)
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return GPUStatus(
            available=True,
            name=parts[0],
            total_vram_mb=int(float(parts[1])),
            used_vram_mb=int(float(parts[2])),
        )
    except Exception:
        return GPUStatus(available=False)


def _is_real_key(val: str) -> bool:
    v = (val or "").strip()
    return bool(v and not v.startswith("your_") and v != "none")


def _parse_retry_after_seconds(err_text: str) -> Optional[float]:
    """Extract provider hint like 'Please try again in 13.8225s' from Groq/OpenAI 429 errors."""
    m = re.search(r"try\s+again\s+in\s+(\d+(?:\.\d+)?)\s*s", err_text or "", flags=re.IGNORECASE)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


class UnifiedLLMRouter:
    """Routes LLM calls across Local Ollama and a rotating Zero-Cost Free-Tier Cloud Pool."""

    def __init__(self, config_path: Path | str | None = None) -> None:
        self.config_path = Path(config_path) if config_path else BASE_DIR / "config" / "models.yaml"
        with open(self.config_path, "r", encoding="utf-8") as f:
            self.config: dict[str, Any] = yaml.safe_load(f)

        self.llm_mode: str = os.getenv("LLM_MODE", "auto").strip().lower()
        guard = self.config.get("vram_guardrails", {})
        self.min_local_vram_gb: float = float(
            os.getenv("VRAM_MIN_LOCAL_GB", guard.get("min_local_vram_gb", 12))
        )
        self.render_vram_threshold_pct: float = float(
            os.getenv("VRAM_RENDER_THRESHOLD_PCT", guard.get("render_vram_threshold_pct", 85))
        )

        self.ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
        self.cloud_base_url: str = os.getenv(
            "CLOUD_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
        )
        self.cloud_api_key: str = os.getenv("CLOUD_API_KEY", "").strip()
        self.cloud_models: dict[str, str] = {
            "smart": os.getenv("CLOUD_MODEL_SMART", "gemini-2.5-flash"),
            "fast": os.getenv("CLOUD_MODEL_FAST", "gemini-2.5-flash"),
            "vision": os.getenv("CLOUD_MODEL_VISION", "gemini-2.5-flash"),
        }
        self.groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        self.groq_whisper_model: str = os.getenv("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo")

        self.free_pool: list[FreeProviderSlot] = self._build_free_pool()
        self.supervisor_slot: Optional[FreeProviderSlot] = self._build_supervisor_slot()
        self._pool_cursor: int = 0
        self._quota_alert_cb: Optional[Callable[[dict[str, Any]], Awaitable[None]]] = None
        self._quota_alert_last_sent: dict[str, float] = {}
        self.quota_alert_cooldown_sec: float = 1800.0  # 30 minutes anti-spam
        self._quota_events: list[dict[str, Any]] = []

    def set_quota_alert_callback(
        self, cb: Optional[Callable[[dict[str, Any]], Awaitable[None]]]
    ) -> None:
        """Register async callback invoked when a flagship/free model hits 429 or 404."""
        self._quota_alert_cb = cb

    def get_quota_status(self) -> dict[str, Any]:
        now = time.time()
        sup = self.supervisor_slot
        sup_info = None
        if sup is not None:
            rem = max(0, int(sup.cooldown_until - now))
            sup_info = {
                "slot": sup.name,
                "model": sup.model_smart,
                "limited": rem > 0,
                "cooldown_remaining_sec": rem,
            }
        pool_info = [
            {
                "slot": s.name,
                "model_smart": s.model_smart,
                "limited": s.cooldown_until > now,
                "cooldown_remaining_sec": max(0, int(s.cooldown_until - now)),
            }
            for s in self.free_pool
        ]
        return {
            "supervisor": sup_info,
            "free_pool": pool_info,
            "recent_alerts": self._quota_events[-5:],
        }

    async def _emit_quota_alert(
        self,
        slot_name: str,
        model: str,
        error_code: str,
        fallback_model: str,
    ) -> None:
        now = time.time()
        key = f"{slot_name}:{model}:{error_code}"
        event = {
            "slot": slot_name,
            "model": model,
            "error_code": error_code,
            "fallback_model": fallback_model,
            "timestamp": now,
        }
        self._quota_events.append(event)
        if len(self._quota_events) > 20:
            self._quota_events = self._quota_events[-20:]

        last = self._quota_alert_last_sent.get(key, 0.0)
        if now - last < self.quota_alert_cooldown_sec:
            return
        self._quota_alert_last_sent[key] = now
        if self._quota_alert_cb is not None:
            try:
                await self._quota_alert_cb(event)
            except Exception:
                pass

    def _build_supervisor_slot(self) -> Optional[FreeProviderSlot]:
        """Dedicated Supervisor slot: optional paid API override, or Gemini 3.1 Pro Preview."""
        sup_key = os.getenv("SUPERVISOR_API_KEY", "").strip()
        sup_model = os.getenv("SUPERVISOR_MODEL", "gemini-3.1-pro-preview").strip() or "gemini-3.1-pro-preview"
        if _is_real_key(sup_key):
            sup_url = os.getenv("SUPERVISOR_BASE_URL", self.cloud_base_url).strip() or self.cloud_base_url
            return FreeProviderSlot(
                name="supervisor_custom",
                base_url=sup_url,
                api_key=sup_key,
                model_smart=sup_model,
                model_fast=sup_model,
                model_vision=sup_model,
                supports_vision=True,
            )
        if _is_real_key(self.cloud_api_key):
            return FreeProviderSlot(
                name="supervisor_gemini_free",
                base_url=self.cloud_base_url,
                api_key=self.cloud_api_key,
                model_smart=sup_model,
                model_fast=self.cloud_models["fast"],
                model_vision=sup_model,
                supports_vision=True,
            )
        return None

    def _build_free_pool(self) -> list[FreeProviderSlot]:
        pool: list[FreeProviderSlot] = []
        # Prefer Groq 120B flagship for fast/deep text reasoning; Gemini 3 Flash for Vision & rotation
        if _is_real_key(self.groq_api_key):
            pool.append(
                FreeProviderSlot(
                    name="groq_free",
                    base_url=self.groq_base_url,
                    api_key=self.groq_api_key,
                    model_smart=os.getenv("GROQ_MODEL_SMART", "openai/gpt-oss-120b"),
                    model_fast=os.getenv("GROQ_MODEL_FAST", "qwen/qwen3.8-27b"),
                    model_vision=os.getenv("GROQ_MODEL_SMART", "openai/gpt-oss-120b"),
                    supports_vision=False,
                )
            )
        if _is_real_key(self.cloud_api_key):
            pool.append(
                FreeProviderSlot(
                    name="gemini_free",
                    base_url=self.cloud_base_url,
                    api_key=self.cloud_api_key,
                    model_smart=self.cloud_models["smart"],
                    model_fast=self.cloud_models["fast"],
                    model_vision=self.cloud_models["vision"],
                    supports_vision=True,
                )
            )
        or_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if _is_real_key(or_key):
            or_model = os.getenv("OPENROUTER_MODEL_FREE", "openrouter/free")
            pool.append(
                FreeProviderSlot(
                    name="openrouter_free",
                    base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
                    api_key=or_key,
                    model_smart=or_model,
                    model_fast=or_model,
                    model_vision=or_model,
                    supports_vision=True,
                )
            )
        cerebras_key = os.getenv("CEREBRAS_API_KEY", "").strip()
        if _is_real_key(cerebras_key):
            cb_smart = os.getenv("CEREBRAS_MODEL_SMART", "llama-3.3-70b")
            cb_fast = os.getenv("CEREBRAS_MODEL_FAST", "llama3.1-8b")
            pool.append(
                FreeProviderSlot(
                    name="cerebras_free",
                    base_url=os.getenv("CEREBRAS_BASE_URL", "https://api.cerebras.ai/v1"),
                    api_key=cerebras_key,
                    model_smart=cb_smart,
                    model_fast=cb_fast,
                    model_vision=cb_smart,
                    supports_vision=False,
                )
            )
        samba_key = os.getenv("SAMBANOVA_API_KEY", "").strip()
        if _is_real_key(samba_key):
            sn_smart = os.getenv("SAMBANOVA_MODEL_SMART", "Meta-Llama-3.3-70B-Instruct")
            sn_fast = os.getenv("SAMBANOVA_MODEL_FAST", "Meta-Llama-3.1-8B-Instruct")
            pool.append(
                FreeProviderSlot(
                    name="sambanova_free",
                    base_url=os.getenv("SAMBANOVA_BASE_URL", "https://api.sambanova.ai/v1"),
                    api_key=samba_key,
                    model_smart=sn_smart,
                    model_fast=sn_fast,
                    model_vision=sn_smart,
                    supports_vision=False,
                )
            )
        mistral_key = os.getenv("MISTRAL_API_KEY", "").strip()
        if _is_real_key(mistral_key):
            ms_smart = os.getenv("MISTRAL_MODEL_SMART", "mistral-large-latest")
            ms_fast = os.getenv("MISTRAL_MODEL_FAST", "mistral-small-latest")
            pool.append(
                FreeProviderSlot(
                    name="mistral_free",
                    base_url=os.getenv("MISTRAL_BASE_URL", "https://api.mistral.ai/v1"),
                    api_key=mistral_key,
                    model_smart=ms_smart,
                    model_fast=ms_fast,
                    model_vision=ms_smart,
                    supports_vision=False,
                )
            )
        return pool

    def has_valid_cloud_key(self) -> bool:
        has_custom_sup = self.supervisor_slot is not None and self.supervisor_slot.name == "supervisor_custom"
        return len(self.free_pool) > 0 or has_custom_sup

    def pick_free_slot(self, tier: str = "smart", need_vision: bool = False) -> Optional[FreeProviderSlot]:
        """Select next available (non-cooled-down) provider slot (prioritizes supervisor_slot for supervisor tier)."""
        now = time.time()
        if tier == "supervisor" and self.supervisor_slot is not None:
            if (not need_vision or self.supervisor_slot.supports_vision) and self.supervisor_slot.cooldown_until <= now:
                return self.supervisor_slot

        candidates = [s for s in self.free_pool if (not need_vision or s.supports_vision)]
        if not candidates:
            if tier == "supervisor" and self.supervisor_slot is not None and (not need_vision or self.supervisor_slot.supports_vision):
                return self.supervisor_slot
            return None
        ready = [s for s in candidates if s.cooldown_until <= now]
        if ready:
            slot = ready[self._pool_cursor % len(ready)]
            self._pool_cursor += 1
            return slot
        # All in cooldown -> pick one whose cooldown ends soonest
        candidates.sort(key=lambda s: s.cooldown_until)
        return candidates[0]

    def mark_slot_rate_limited(self, slot_name: str, cooldown_seconds: float = 20.0) -> None:
        if self.supervisor_slot is not None and self.supervisor_slot.name == slot_name:
            self.supervisor_slot.cooldown_until = time.time() + cooldown_seconds
        for slot in self.free_pool:
            if slot.name == slot_name:
                slot.cooldown_until = time.time() + cooldown_seconds

    async def is_ollama_online(self) -> bool:
        root_url = self.ollama_base_url.rstrip("/")
        if root_url.endswith("/v1"):
            root_url = root_url[:-3]
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{root_url}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    async def resolve_route(
        self,
        agent_name: str,
        gpu: Optional[GPUStatus] = None,
        ollama_online: Optional[bool] = None,
        need_vision: bool = False,
    ) -> dict[str, Any]:
        agents_cfg = self.config.get("agents", {})
        agent_cfg = agents_cfg.get(agent_name, agents_cfg.get("orchestrator", {}))
        cloud_tier = agent_cfg.get("cloud_tier", "smart")
        local_model = agent_cfg.get("local_model", "gemma3:12b")
        temperature = float(agent_cfg.get("temperature", 0.2))

        gpu_info = gpu if gpu is not None else probe_gpu_status()
        has_ollama = ollama_online if ollama_online is not None else await self.is_ollama_online()

        def _cloud_route(reason: str) -> dict[str, Any]:
            slot = self.pick_free_slot(tier=cloud_tier, need_vision=need_vision)
            if slot:
                model = getattr(slot, f"model_{cloud_tier}", slot.model_smart)
                return {
                    "provider": "cloud",
                    "slot_name": slot.name,
                    "base_url": slot.base_url,
                    "api_key": slot.api_key,
                    "model": model,
                    "temperature": temperature,
                    "reason": f"{reason} -> {slot.name}",
                }
            return {
                "provider": "cloud",
                "slot_name": "unconfigured",
                "base_url": self.cloud_base_url,
                "api_key": self.cloud_api_key,
                "model": self.cloud_models.get(cloud_tier, self.cloud_models["smart"]),
                "temperature": temperature,
                "reason": reason,
            }

        if self.llm_mode == "cloud":
            return _cloud_route("LLM_MODE=cloud")

        can_run_local = (
            has_ollama
            and gpu_info.available
            and gpu_info.total_vram_gb >= self.min_local_vram_gb
        )

        if can_run_local:
            if gpu_info.used_pct >= self.render_vram_threshold_pct:
                if self.has_valid_cloud_key():
                    return _cloud_route(f"VRAM busy ({gpu_info.used_pct}% >= {self.render_vram_threshold_pct}%)")
                fast_model = agents_cfg.get("fast_guardrail", {}).get("local_model", "qwen2.5:3b")
                return {
                    "provider": "ollama",
                    "slot_name": "ollama_fast",
                    "base_url": self.ollama_base_url,
                    "api_key": "ollama",
                    "model": fast_model,
                    "temperature": temperature,
                    "reason": f"VRAM busy ({gpu_info.used_pct}%), downgraded to fast_guardrail",
                }
            return {
                "provider": "ollama",
                "slot_name": "ollama_local",
                "base_url": self.ollama_base_url,
                "api_key": "ollama",
                "model": local_model,
                "temperature": temperature,
                "reason": f"Local GPU ready ({gpu_info.name}, {gpu_info.total_vram_gb}GB VRAM)",
            }

        reason = (
            f"VRAM {gpu_info.total_vram_gb}GB < {self.min_local_vram_gb}GB"
            if gpu_info.available
            else "No local NVIDIA GPU / Ollama offline"
        )
        if not has_ollama and gpu_info.available and gpu_info.total_vram_gb >= self.min_local_vram_gb:
            reason = "Ollama offline"
        return _cloud_route(reason)

    async def get_runtime_status(self) -> dict[str, Any]:
        gpu = probe_gpu_status()
        ollama = await self.is_ollama_online()
        route = await self.resolve_route("orchestrator", gpu=gpu, ollama_online=ollama)
        return {
            "llm_mode": self.llm_mode,
            "gpu": {
                "available": gpu.available,
                "name": gpu.name,
                "total_vram_gb": gpu.total_vram_gb,
                "used_pct": gpu.used_pct,
            },
            "ollama_online": ollama,
            "cloud_configured": self.has_valid_cloud_key(),
            "free_pool_providers": [s.name for s in self.free_pool],
            "groq_whisper_ready": _is_real_key(self.groq_api_key),
            "active_route": {
                "provider": route["provider"],
                "slot": route.get("slot_name", ""),
                "model": route["model"],
                "reason": route["reason"],
            },
        }

    def _build_client(self, route: dict[str, Any]) -> AsyncOpenAI:
        if route["provider"] == "cloud" and not self.has_valid_cloud_key():
            raise RuntimeError(
                "Chưa cấu hình API key miễn phí nào (CLOUD_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY) trong .env."
            )
        # Disable SDK's rapid internal retries so our Free-Tier Pool handles 429 cooldown cleanly
        return AsyncOpenAI(base_url=route["base_url"], api_key=route["api_key"] or "none", max_retries=0)

    async def chat_text(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        image_paths: Optional[list[str]] = None,
        max_retries: int = 3,
    ) -> str:
        need_vision = bool(image_paths)
        user_content: Any = user_prompt
        if image_paths:
            from io import BytesIO
            from PIL import Image

            parts: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            for p in image_paths:
                path_obj = Path(p)
                if path_obj.exists():
                    try:
                        with Image.open(path_obj) as im:
                            im = im.convert("RGB")
                            im.thumbnail((1024, 1024))
                            buf = BytesIO()
                            im.save(buf, format="JPEG", quality=80)
                            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                            mime = "image/jpeg"
                    except Exception:
                        b64 = base64.b64encode(path_obj.read_bytes()).decode("ascii")
                        mime = "image/png" if path_obj.suffix.lower() == ".png" else "image/jpeg"
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
            user_content = parts

        last_err: Optional[Exception] = None
        attempts = max(max_retries, 4)
        for attempt in range(attempts):
            route = await self.resolve_route(agent_name, need_vision=need_vision)
            client = self._build_client(route)
            try:
                resp = await client.chat.completions.create(
                    model=route["model"],
                    temperature=route["temperature"],
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                )
                return (resp.choices[0].message.content or "").strip()
            except Exception as exc:
                last_err = exc
                err_s = str(exc)
                is_rate_or_missing = isinstance(exc, (RateLimitError, NotFoundError)) or "429" in err_s or "404" in err_s
                if not is_rate_or_missing:
                    raise
                slot_name = route.get("slot_name", "")
                err_code = "404" if (isinstance(exc, NotFoundError) or "404" in err_s) else "429"
                retry_hint = _parse_retry_after_seconds(err_s) if err_code == "429" else None
                is_gemini_exhausted = slot_name.startswith("supervisor_") or "gemini" in slot_name.lower()

                if retry_hint is not None and retry_hint <= 45.0 and not is_gemini_exhausted:
                    # Short TPM window (e.g. Groq 8000 TPM 'try again in 13.8s'): sleep exact window + 1.5s & retry!
                    wait_sec = min(retry_hint + 1.5, 46.0)
                    await asyncio.sleep(wait_sec)
                    continue

                cd = 600.0 if is_gemini_exhausted else (20.0 * (attempt + 1))
                self.mark_slot_rate_limited(slot_name, cooldown_seconds=cd)
                next_slot = self.pick_free_slot(tier="smart", need_vision=need_vision)
                fb_label = f"{next_slot.name} ({next_slot.model_smart})" if next_slot else "Free Pool"
                await self._emit_quota_alert(slot_name, route.get("model", ""), err_code, fb_label)
                if not is_gemini_exhausted:
                    await asyncio.sleep(min(2.0 * (attempt + 1), 6.0))
        raise RuntimeError(f"Tất cả Free-Tier providers đang chạm giới hạn tốc độ: {last_err}")

    async def chat_structured(
        self,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        image_paths: Optional[list[str]] = None,
    ) -> T:
        schema_str = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        strict_system = (
            f"{system_prompt}\n\n"
            "BẮT BUỘC trả về DUY NHẤT một đối tượng JSON hợp lệ khớp đúng JSON Schema sau "
            "(không giải thích thêm, không bọc markdown):\n"
            f"{schema_str}"
        )
        raw = await self.chat_text(
            agent_name=agent_name,
            system_prompt=strict_system,
            user_prompt=user_prompt,
            image_paths=image_paths,
        )
        cleaned = _extract_json_block(raw).replace("\u2011", "-").replace("\u202f", " ").replace("\u00a0", " ")
        try:
            return response_model.model_validate_json(cleaned)
        except Exception as first_err:
            # Auto-repair malformed JSON once so DebateEngine never crashes mid-run
            repair_raw = await self.chat_text(
                agent_name="zalo_watcher",
                system_prompt=(
                    "Bạn là bộ sửa lỗi JSON. Chỉ trả về DUY NHẤT 1 đối tượng JSON hợp lệ khớp đúng schema sau, "
                    f"không thêm chữ nào khác:\n{schema_str}"
                ),
                user_prompt=f"Sửa lỗi JSON ({first_err}):\n{cleaned[:3500]}",
            )
            repaired = _extract_json_block(repair_raw).replace("\u2011", "-").replace("\u202f", " ").replace("\u00a0", " ")
            return response_model.model_validate_json(repaired)

    async def transcribe_audio_groq(self, audio_path: str | Path, language: str = "vi") -> str:
        """Zero-cost Vietnamese speech-to-text via Groq Whisper Large-v3-Turbo Free API."""
        if not _is_real_key(self.groq_api_key):
            raise RuntimeError("Chưa cấu hình GROQ_API_KEY miễn phí để nhận diện giọng nói.")
        client = AsyncOpenAI(base_url=self.groq_base_url, api_key=self.groq_api_key)
        with open(audio_path, "rb") as f:
            res = await client.audio.transcriptions.create(
                model=self.groq_whisper_model,
                file=f,
                language=language,
            )
        return (res.text or "").strip()


def _extract_json_block(text: str) -> str:
    text = text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, flags=re.DOTALL)
    if match:
        return match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text
