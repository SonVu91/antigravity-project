"""Unit tests for Unified Hybrid LLM Router & VRAM Guardrails."""
from __future__ import annotations

import pytest

from agents.llm_router import GPUStatus, UnifiedLLMRouter, _extract_json_block


@pytest.mark.asyncio
async def test_low_vram_gpu_routes_to_cloud():
    router = UnifiedLLMRouter()
    router.llm_mode = "auto"
    gtx1060 = GPUStatus(available=True, name="NVIDIA GeForce GTX 1060 3GB", total_vram_mb=3072, used_vram_mb=500)
    route = await router.resolve_route("orchestrator", gpu=gtx1060, ollama_online=True)
    assert route["provider"] == "cloud"
    assert "3.0GB" in route["reason"]


@pytest.mark.asyncio
async def test_16gb_gpu_routes_to_local_ollama():
    router = UnifiedLLMRouter()
    router.llm_mode = "auto"
    rtx5070ti = GPUStatus(available=True, name="NVIDIA GeForce RTX 5070 Ti", total_vram_mb=16384, used_vram_mb=2048)
    route = await router.resolve_route("coder_3d", gpu=rtx5070ti, ollama_online=True)
    assert route["provider"] == "ollama"
    assert "qwen" in route["model"].lower()


@pytest.mark.asyncio
async def test_16gb_gpu_busy_rendering_triggers_vram_guardrail():
    router = UnifiedLLMRouter()
    router.llm_mode = "auto"
    router.cloud_api_key = ""  # Force local fast_guardrail downgrade
    router.free_pool = []
    busy_gpu = GPUStatus(available=True, name="NVIDIA GeForce RTX 5070 Ti", total_vram_mb=16384, used_vram_mb=15000)
    route = await router.resolve_route("orchestrator", gpu=busy_gpu, ollama_online=True)
    assert route["provider"] == "ollama"
    assert "fast_guardrail" in route["reason"]


def test_extract_json_block_strips_fences():
    raw = "```json\n{\"ok\": true, \"count\": 2}\n```"
    assert _extract_json_block(raw) == '{"ok": true, "count": 2}'
