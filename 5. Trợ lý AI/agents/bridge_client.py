"""Async HTTP RPC client for SketchUp 2023 (:8081) and 3ds Max 2023 (:8082)."""
from __future__ import annotations

import os
from typing import Any, Literal, Optional

import httpx

from config.schemas.models import BridgeResponse


class BridgeClient:
    def __init__(
        self,
        sketchup_url: Optional[str] = None,
        max_url: Optional[str] = None,
        timeout: float = 15.0,
    ) -> None:
        self.sketchup_url = (sketchup_url or os.getenv("SKETCHUP_BRIDGE_URL", "http://127.0.0.1:8081")).rstrip("/")
        self.max_url = (max_url or os.getenv("MAX_BRIDGE_URL", "http://127.0.0.1:8082")).rstrip("/")
        self.bridge_token = os.getenv("BRIDGE_AUTH_TOKEN", "").strip()
        self.timeout = timeout

    async def _request(
        self,
        bridge: Literal["sketchup", "3dsmax"],
        method: str,
        path: str,
        payload: Optional[dict[str, Any]] = None,
    ) -> BridgeResponse:
        base = self.sketchup_url if bridge == "sketchup" else self.max_url
        url = f"{base}{path}"
        headers = {"X-Bridge-Token": self.bridge_token} if self.bridge_token else {}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, headers=headers) as client:
                if method == "GET":
                    resp = await client.get(url)
                else:
                    resp = await client.post(url, json=payload or {})
                data = resp.json()
                return BridgeResponse(
                    ok=bool(data.get("ok", resp.status_code == 200)),
                    bridge=bridge,
                    action=data.get("action", path.lstrip("/")),
                    message=data.get("message", ""),
                    data=data.get("data", {}),
                    error=data.get("error"),
                )
        except (httpx.ConnectError, httpx.TimeoutException):
            app_name = "SketchUp 2023" if bridge == "sketchup" else "3ds Max 2023"
            return BridgeResponse(
                ok=False,
                bridge=bridge,
                action=path.lstrip("/"),
                error=f"{app_name} chưa mở hoặc Bridge ({base}) chưa được nạp.",
            )
        except Exception as exc:
            return BridgeResponse(
                ok=False,
                bridge=bridge,
                action=path.lstrip("/"),
                error=str(exc) or exc.__class__.__name__,
            )

    async def ping(self, bridge: Literal["sketchup", "3dsmax"]) -> BridgeResponse:
        return await self._request(bridge, "GET", "/ping")

    async def status_all(self) -> dict[str, dict[str, Any]]:
        su = await self.ping("sketchup")
        mx = await self.ping("3dsmax")
        try:
            from bridges.autocad_bridge import ping_autocad
            acad = ping_autocad()
        except Exception as exc:
            acad = {"ok": False, "bridge": "autocad", "action": "ping", "error": str(exc)}
        return {"autocad": acad, "sketchup": su.model_dump(), "3dsmax": mx.model_dump()}

    async def create_box(
        self,
        bridge: Literal["sketchup", "3dsmax"],
        width_mm: float,
        depth_mm: float,
        height_mm: float,
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        z_mm: float = 0.0,
        name: Optional[str] = None,
        tag: Optional[str] = None,
    ) -> BridgeResponse:
        payload: dict[str, Any] = {
            "width_mm": width_mm,
            "depth_mm": depth_mm,
            "height_mm": height_mm,
            "x_mm": x_mm,
            "y_mm": y_mm,
            "z_mm": z_mm,
        }
        if name:
            payload["name"] = name
        if tag:
            payload["tag"] = tag
        return await self._request(bridge, "POST", "/create_box", payload)

    async def get_sketchup_selection(self) -> BridgeResponse:
        return await self._request("sketchup", "GET", "/selection")

    async def build_sketchup_layout(self, layout_payload: dict[str, Any]) -> BridgeResponse:
        return await self._request("sketchup", "POST", "/build_layout", layout_payload)

    async def exec_ruby(self, code: str, operation_name: str = "Antigravity Ruby") -> BridgeResponse:
        return await self._request("sketchup", "POST", "/exec_ruby", {"code": code, "operation_name": operation_name})

    async def get_max_scene_state(self) -> BridgeResponse:
        return await self._request("3dsmax", "GET", "/scene_state")

    async def replace_max_proxies(self, replacements: list[dict[str, str]]) -> BridgeResponse:
        return await self._request("3dsmax", "POST", "/replace_proxies", {"replacements": replacements})

    async def setup_corona(self, camera_pos_mm: list[float] | None = None) -> BridgeResponse:
        payload = {"camera_pos_mm": camera_pos_mm} if camera_pos_mm else {}
        return await self._request("3dsmax", "POST", "/setup_corona", payload)

    async def capture_viewport(
        self,
        bridge: Literal["sketchup", "3dsmax"],
        output_path: str,
        camera_view: str = "current",
        width: int = 1280,
        height: int = 720,
    ) -> BridgeResponse:
        return await self._request(
            bridge,
            "POST",
            "/capture_viewport",
            {"output_path": output_path, "camera_view": camera_view, "width": width, "height": height},
        )

    async def undo_sketchup(self) -> BridgeResponse:
        return await self._request("sketchup", "POST", "/undo", {})

    async def extract_skp(self, skp_path: str, output_json: Optional[str] = None) -> BridgeResponse:
        payload: dict[str, Any] = {"skp_path": skp_path}
        if output_json:
            payload["output_json"] = output_json
        return await self._request("sketchup", "POST", "/extract_skp", payload)
