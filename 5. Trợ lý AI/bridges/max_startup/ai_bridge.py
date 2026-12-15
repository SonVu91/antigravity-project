"""Antigravity AI Bridge for 3ds Max 2021–2026 (Local HTTP RPC on 127.0.0.1:8082).

Runs a lightweight ThreadingHTTPServer in a background thread and safely dispatches
all pymxs scene mutations onto 3ds Max's Main UI Thread via PySide6 (2025–2026) or
PySide2 (2021–2024) QTimer.
Includes automatic mm unit conversion, Chaos Corona 6–12+ support, graceful multi-window
port handling, and 1-step Undo.
"""
from __future__ import annotations

import errno
import json
import os
import queue
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

try:
    import pymxs
    from pymxs import runtime as rt
except ImportError:
    pymxs = None
    rt = None

_QT_BACKEND = "none"
try:
    from PySide6 import QtCore  # 3ds Max 2025+ (Qt6)
    _QT_BACKEND = "PySide6"
except ImportError:
    try:
        from PySide2 import QtCore  # 3ds Max 2021–2024 (Qt5)
        _QT_BACKEND = "PySide2"
    except ImportError:
        QtCore = None

PORT = 8082
_TASK_QUEUE: "queue.Queue[tuple[Callable[[], Any], threading.Event, dict[str, Any]]]" = queue.Queue()
_SERVER: ThreadingHTTPServer | None = None
_TIMER = None


def _mm_scale_factor() -> float:
    """Return multiplier to convert mm into current 3ds Max system units."""
    if rt is None:
        return 1.0
    unit_type = str(rt.units.SystemType).lower()
    mapping = {
        "millimeters": 1.0,
        "centimeters": 0.1,
        "meters": 0.001,
        "inches": 1.0 / 25.4,
        "feet": 1.0 / 304.8,
    }
    return mapping.get(unit_type, 1.0)


def _to_mm_factor() -> float:
    scale = _mm_scale_factor()
    return 1.0 / scale if scale else 1.0


def parse_max_release_label(max_ver: Any) -> str:
    """Convert rt.maxVersion() tuple/array (e.g. #(27000, 62, 0)) into '3ds Max 2025'."""
    try:
        major = int(max_ver[0]) if hasattr(max_ver, "__getitem__") else int(max_ver)
        if major >= 10000:
            year = 1998 + (major // 1000)
            return f"3ds Max {year}"
    except Exception:
        pass
    return "3ds Max"


def _detect_max_release() -> str:
    if rt is None:
        return "3ds Max"
    try:
        return parse_max_release_label(rt.maxVersion())
    except Exception:
        return "3ds Max"


def _corona_material_class() -> tuple[str, Any]:
    """Return the preferred Chaos Corona material constructor across Corona 6–12+."""
    if rt is None:
        return ("", None)
    for cls_name in ("CoronaPhysicalMtl", "CoronaLegacyMtl", "CoronaMtl"):
        try:
            if hasattr(rt, cls_name):
                ctor = getattr(rt, cls_name)
                if ctor is not None:
                    return (cls_name, ctor)
        except Exception:
            continue
    return ("", None)


def _has_corona() -> bool:
    cls_name, _ = _corona_material_class()
    return bool(cls_name)


def _create_corona_camera(cam_pos: list[float], cam_target: list[float], scale: float) -> str:
    """Create a CoronaCam if available, falling back to Physical or Targetcamera."""
    pos_pt = rt.Point3(cam_pos[0] * scale, cam_pos[1] * scale, cam_pos[2] * scale)
    tgt_pt = rt.Point3(cam_target[0] * scale, cam_target[1] * scale, cam_target[2] * scale)
    if hasattr(rt, "CoronaCam"):
        cam = rt.CoronaCam(name="Antigravity_CoronaCam_01", pos=pos_pt)
        cam.targeted = True
        cam.target.pos = tgt_pt
        return "CoronaCam"
    if hasattr(rt, "Physical"):
        cam = rt.Physical(name="Antigravity_PhysicalCam_01", pos=pos_pt)
        cam.targeted = True
        cam.target.pos = tgt_pt
        return "Physical"
    if hasattr(rt, "Targetcamera"):
        tgt = rt.Targetobject(pos=tgt_pt)
        rt.Targetcamera(name="Antigravity_TargetCam_01", pos=pos_pt, target=tgt)
        return "Targetcamera"
    return "none"


def _run_on_main_thread(fn: Callable[[], Any], timeout: float = 30.0) -> Any:
    if QtCore is None:
        return fn()
    done = threading.Event()
    box: dict[str, Any] = {}
    _TASK_QUEUE.put((fn, done, box))
    if not done.wait(timeout):
        raise TimeoutError("3ds Max main thread did not respond in time")
    if "error" in box:
        raise box["error"]
    return box.get("result")


def _drain_queue() -> None:
    while not _TASK_QUEUE.empty():
        try:
            fn, done, box = _TASK_QUEUE.get_nowait()
        except queue.Empty:
            break
        try:
            box["result"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()


def _handle_action(method: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    if rt is None or pymxs is None:
        return {"ok": False, "bridge": "3dsmax", "action": path, "error": "pymxs not available outside 3ds Max"}

    scale = _mm_scale_factor()
    to_mm = _to_mm_factor()

    if method == "GET" and path == "/ping":
        release_label = _detect_max_release()
        corona_cls, _ = _corona_material_class()
        return {
            "ok": True,
            "bridge": "3dsmax",
            "action": "ping",
            "message": f"{release_label} Bridge Online",
            "data": {
                "max_release": release_label,
                "max_version": str(rt.maxVersion()),
                "qt_backend": _QT_BACKEND,
                "scene_file": str(rt.maxFileName) or "Untitled.max",
                "system_units": str(rt.units.SystemType),
                "corona_available": bool(corona_cls),
                "corona_material_class": corona_cls or None,
                "object_count": len(rt.objects),
            },
        }

    if method == "GET" and path == "/scene_state":
        nodes = []
        for obj in rt.objects:
            try:
                bb_min = obj.min
                bb_max = obj.max
                mat_name = str(obj.material.name) if obj.material else None
                name = str(obj.name)
                nodes.append(
                    {
                        "name": name,
                        "class": str(rt.classOf(obj)),
                        "is_proxy": name.startswith("PROXY__"),
                        "material": mat_name,
                        "bbox": {
                            "min_pt": {
                                "x": round(float(bb_min.x) * to_mm, 2),
                                "y": round(float(bb_min.y) * to_mm, 2),
                                "z": round(float(bb_min.z) * to_mm, 2),
                            },
                            "max_pt": {
                                "x": round(float(bb_max.x) * to_mm, 2),
                                "y": round(float(bb_max.y) * to_mm, 2),
                                "z": round(float(bb_max.z) * to_mm, 2),
                            },
                        },
                    }
                )
            except Exception:
                continue
        return {"ok": True, "bridge": "3dsmax", "action": "scene_state", "data": {"nodes": nodes, "count": len(nodes)}}

    if method == "POST" and path == "/create_box":
        w = float(payload.get("width_mm", 1000))
        d = float(payload.get("depth_mm", 600))
        h = float(payload.get("height_mm", 810))
        x = float(payload.get("x_mm", 0))
        y = float(payload.get("y_mm", 0))
        z = float(payload.get("z_mm", 0))
        name = str(payload.get("name") or f"Box_{int(w)}x{int(d)}x{int(h)}")

        with pymxs.undo(True, "Antigravity Create Box"):
            box = rt.Box(
                length=d * scale,
                width=w * scale,
                height=h * scale,
                pos=rt.Point3((x + w / 2.0) * scale, (y + d / 2.0) * scale, z * scale),
                name=name,
            )
            rt.redrawViews()
        return {
            "ok": True,
            "bridge": "3dsmax",
            "action": "create_box",
            "message": f"Created {box.name}",
            "data": {"name": str(box.name), "width_mm": w, "depth_mm": d, "height_mm": h},
        }

    if method == "POST" and path == "/import_sketchup":
        file_path = str(payload.get("file_path", ""))
        if not file_path or not os.path.exists(file_path):
            return {"ok": False, "bridge": "3dsmax", "action": "import_sketchup", "error": f"File not found: {file_path}"}
        with pymxs.undo(True, "Antigravity Import SketchUp"):
            ok = bool(rt.importFile(file_path, rt.name("noPrompt")))
            rt.redrawViews()
        return {"ok": ok, "bridge": "3dsmax", "action": "import_sketchup", "data": {"file_path": file_path}}

    if method == "POST" and path == "/replace_proxies":
        replacements = payload.get("replacements", [])
        replaced = []
        with pymxs.undo(True, "Antigravity Replace Smart Proxies"):
            for rep in replacements:
                proxy_name = rep.get("proxy_name")
                max_file = rep.get("max_file_path")
                if not proxy_name or not max_file or not os.path.exists(max_file):
                    continue
                proxy_node = rt.getNodeByName(proxy_name)
                if not proxy_node:
                    continue
                before_set = set(rt.objects)
                rt.mergeMAXFile(max_file, rt.name("autoRenameDups"), rt.name("useMergedMtlDups"), rt.name("noRedraw"))
                merged_nodes = [o for o in rt.objects if o not in before_set]
                if merged_nodes:
                    grp = rt.group(merged_nodes, name=f"MERGED_{proxy_name}")
                    grp.pos = proxy_node.center
                    grp.pos.z = proxy_node.min.z
                    proxy_node.isHidden = True
                    replaced.append({"proxy": proxy_name, "merged_from": max_file})
            rt.redrawViews()
        return {"ok": True, "bridge": "3dsmax", "action": "replace_proxies", "data": {"replaced": replaced}}

    if method == "POST" and path == "/setup_corona":
        corona_cls, corona_ctor = _corona_material_class()
        if not corona_ctor:
            return {"ok": False, "bridge": "3dsmax", "action": "setup_corona", "error": "Chaos Corona is not installed"}
        converted = []
        with pymxs.undo(True, "Antigravity Setup Chaos Corona"):
            for obj in rt.objects:
                mat = obj.material
                if mat and str(mat.name).startswith("MAT_") and not str(rt.classOf(mat)).startswith("Corona"):
                    cmat = corona_ctor(name=f"CORONA_{mat.name}")
                    obj.material = cmat
                    converted.append(str(cmat.name))
            cam_pos = payload.get("camera_pos_mm", [0, -3500, 1200])
            cam_target = payload.get("camera_target_mm", [0, 0, 1100])
            cam_type = _create_corona_camera(cam_pos, cam_target, scale)
            rt.redrawViews()
        return {
            "ok": True,
            "bridge": "3dsmax",
            "action": "setup_corona",
            "data": {
                "converted_materials": converted,
                "material_class": corona_cls,
                "camera_class": cam_type,
            },
        }

    if method == "POST" and path == "/exec_maxscript":
        if os.environ.get("BRIDGE_ALLOW_RAW_EXEC", "false").lower() != "true":
            return {"ok": False, "bridge": "3dsmax", "action": "exec_maxscript", "error": "Raw MAXScript execution disabled (set BRIDGE_ALLOW_RAW_EXEC=true)."}
        code = str(payload.get("code", ""))
        op_name = str(payload.get("operation_name") or "Antigravity MAXScript")
        with pymxs.undo(True, op_name):
            res = rt.execute(code)
            rt.redrawViews()
        return {"ok": True, "bridge": "3dsmax", "action": "exec_maxscript", "data": {"result": str(res)}}

    if method == "POST" and path == "/exec_python":
        if os.environ.get("BRIDGE_ALLOW_RAW_EXEC", "false").lower() != "true":
            return {"ok": False, "bridge": "3dsmax", "action": "exec_python", "error": "Raw Python execution disabled (set BRIDGE_ALLOW_RAW_EXEC=true)."}
        code = str(payload.get("code", ""))
        op_name = str(payload.get("operation_name") or "Antigravity Python")
        local_ns: dict[str, Any] = {"rt": rt, "pymxs": pymxs, "mm_scale": scale}
        with pymxs.undo(True, op_name):
            exec(code, local_ns)  # noqa: S102
            rt.redrawViews()
        return {"ok": True, "bridge": "3dsmax", "action": "exec_python", "data": {"result": str(local_ns.get("result", "ok"))}}

    if method == "POST" and path == "/capture_viewport":
        out_path = str(payload.get("output_path") or os.path.join(tempfile.gettempdir(), f"max_vp_{int(time.time())}.png"))
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        dib = rt.gw.getViewportDib()
        dib.filename = out_path
        rt.save(dib)
        rt.close(dib)
        return {"ok": True, "bridge": "3dsmax", "action": "capture_viewport", "data": {"output_path": out_path}}

    return {"ok": False, "bridge": "3dsmax", "action": path, "error": f"Unsupported route {method} {path}"}


class _BridgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(self, code: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _check_auth(self) -> bool:
        expected = os.environ.get("BRIDGE_AUTH_TOKEN", "").strip()
        if expected and self.headers.get("X-Bridge-Token", "") != expected:
            self._send(401, {"ok": False, "bridge": "3dsmax", "action": self.path, "error": "Unauthorized: invalid X-Bridge-Token"})
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        if not self._check_auth():
            return
        try:
            res = _run_on_main_thread(lambda: _handle_action("GET", self.path, {}))
            self._send(200, res)
        except Exception as exc:
            self._send(500, {"ok": False, "bridge": "3dsmax", "action": self.path, "error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        if not self._check_auth():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            payload = json.loads(raw) if raw.strip() else {}
            res = _run_on_main_thread(lambda: _handle_action("POST", self.path, payload))
            self._send(200, res)
        except Exception as exc:
            self._send(500, {"ok": False, "bridge": "3dsmax", "action": self.path, "error": str(exc)})


def start_bridge(port: int = PORT) -> bool:
    """Start local HTTP RPC server. Returns False gracefully if another 3ds Max window holds the port."""
    global _SERVER, _TIMER
    if _SERVER is not None:
        return True
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), _BridgeHandler)
    except OSError as exc:
        if exc.errno in (errno.EADDRINUSE, 10048):
            print(
                f"[Antigravity] Port {port} already held by primary 3ds Max window — "
                "secondary window running without bridge (no error)."
            )
            return False
        print(f"[Antigravity] Could not bind 3ds Max Bridge on port {port}: {exc}")
        return False

    _SERVER = server
    if QtCore is not None:
        _TIMER = QtCore.QTimer()
        _TIMER.timeout.connect(_drain_queue)
        _TIMER.start(50)
    t = threading.Thread(target=_SERVER.serve_forever, daemon=True)
    t.start()
    release_label = _detect_max_release()
    print(f"[Antigravity] {release_label} Bridge ({_QT_BACKEND}) listening on http://127.0.0.1:{port}")
    return True


if __name__ == "__main__" or rt is not None:
    if rt is not None:
        start_bridge()
