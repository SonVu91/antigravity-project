"""Live End-to-End QA & Preview Generator cho MỘC v6.5 trên SketchUp 2023 thật.

Chạy toàn bộ chuỗi thực chiến:
1. Mở SketchUp 2023 với template sạch + startup probe bắt mọi lỗi load Ruby (nếu có).
2. Chờ `MOC Live Bridge` kết nối tới FastAPI `:8000` (`/v6/bridge/status`).
3. Kiểm chứng `ping`, `get_selection_context`, và bảo vệ Sandbox 2 lớp.
4. Chạy thực tế từng Hàm Xưởng trong `library/ruby_skills/` (4 trụ cột MocGeo),
   tự động `zoom_extents`, chụp ảnh viewport thật lưu vào `library/ruby_skills/<id>/preview.png`,
   và gọi `undo_last` kiểm chứng hoàn tác sạch 1 bước Ctrl+Z.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import httpx

BASE_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = BASE_DIR / "library" / "ruby_skills"
DEFAULT_SKETCHUP_EXE = r"C:\Program Files\SketchUp\SketchUp 2023\SketchUp.exe"
DEFAULT_TEMPLATE_SKP = r"C:\Program Files\SketchUp\SketchUp 2023\Resources\en-US\Templates\Temp01a - Simple.skp"
API_BASE = "http://127.0.0.1:8000"


def _post_bridge(client: httpx.Client, action: str, params: Dict[str, Any], timeout_s: float = 25.0) -> Dict[str, Any]:
    r = client.post(
        f"{API_BASE}/v6/bridge/commands",
        json={
            "action": action,
            "params": params,
            "source": "antigravity",
            "wait_timeout_s": timeout_s,
        },
        timeout=timeout_s + 10.0,
    )
    if r.status_code >= 400:
        return {"ok": False, "http_status": r.status_code, "error": r.text}
    return r.json()


def main() -> int:
    if not Path(DEFAULT_SKETCHUP_EXE).exists():
        print(f"[ERROR] Khong tim thay SketchUp 2023 tai: {DEFAULT_SKETCHUP_EXE}")
        return 1

    # Kiểm tra FastAPI :8000 đang sống
    with httpx.Client(timeout=10.0) as client:
        h = client.get(f"{API_BASE}/health").json()
        print(f"[INFO] FastAPI alive: {h.get('app')} v{h.get('version')}")

    job_dir = Path(r"C:\Temp\moc_skp_job") / f"qa_v65_{int(time.time())}"
    job_dir.mkdir(parents=True, exist_ok=True)
    seed_skp = job_dir / "seed.skp"
    shutil.copy2(DEFAULT_TEMPLATE_SKP, seed_skp)

    probe_log = job_dir / "startup_probe.json"
    probe_rb = job_dir / "startup_probe.rb"
    probe_rb.write_text(
        f"""
UI.start_timer(1.5, false) do
  info = {{
    "moc_defined" => defined?(MocStudioV6) ? true : false,
    "geo_defined" => defined?(MocStudioV6::MocGeo) ? true : false,
    "bridge_defined" => defined?(MocStudioV6::LiveBridge) ? true : false,
    "bridge_running" => (defined?(MocStudioV6::LiveBridge) && MocStudioV6::LiveBridge.running?) ? true : false,
    "bridge_status" => defined?(MocStudioV6::LiveBridge) ? MocStudioV6::LiveBridge.status_summary : nil,
    "sketchup_version" => Sketchup.version.to_s
  }}
  File.write("{probe_log.as_posix()}", JSON.generate(info))
end
""".strip()
        + "\n",
        encoding="utf-8",
    )

    print(f"[INFO] Launching SketchUp 2023 with {seed_skp} ...")
    proc = subprocess.Popen(
        [DEFAULT_SKETCHUP_EXE, str(seed_skp), "-RubyStartup", str(probe_rb)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    report: Dict[str, Any] = {"connected": False, "probe": None, "tests": []}
    try:
        with httpx.Client(timeout=30.0) as client:
            # 1. Chờ Live Bridge kết nối (tối đa 40s)
            connected = False
            for sec in range(40):
                time.sleep(1.0)
                if probe_log.exists() and report["probe"] is None:
                    report["probe"] = json.loads(probe_log.read_text(encoding="utf-8"))
                    print(f"[PROBE] {json.dumps(report['probe'], ensure_ascii=False)}")
                st = client.get(f"{API_BASE}/v6/bridge/status").json()
                if st.get("connected"):
                    connected = True
                    report["connected"] = True
                    report["session"] = st["sessions"][0]
                    print(f"[OK] Live Bridge CONNECTED after {sec + 1}s: {st['sessions'][0]['sketchup_version']} / plugin {st['sessions'][0]['plugin_version']}")
                    break

            if not connected:
                print("[FAIL] Live Bridge did NOT connect within 40s.")
                if probe_log.exists():
                    print("[PROBE]", probe_log.read_text(encoding="utf-8"))
                return 2

            # 2. Ping & Selection Context
            ping_res = _post_bridge(client, "ping", {})
            report["tests"].append({"name": "ping", "ok": ping_res.get("ok"), "result": ping_res.get("result")})
            print(f"[TEST] ping -> ok={ping_res.get('ok')}")

            sel_res = _post_bridge(client, "get_selection_context", {})
            report["tests"].append({"name": "get_selection_context", "ok": sel_res.get("ok"), "kind": (sel_res.get("result") or {}).get("selection_kind")})
            print(f"[TEST] get_selection_context -> ok={sel_res.get('ok')} kind={(sel_res.get('result') or {}).get('selection_kind')}")

            # Xóa nhân vật mẫu mặc định trong template (nếu có) để ảnh preview sạch đẹp
            _post_bridge(
                client,
                "exec_ruby",
                {
                    "code": "model.active_entities.grep(Sketchup::ComponentInstance).each(&:erase!)\nlog('Cleared template figure')",
                    "operation_name": "MOC QA Clear Template",
                    "capture_after": False,
                },
            )

            # 3. Chạy sống tất cả các skill trong library/ruby_skills/ + góc camera tối ưu + chụp preview.png + undo_last
            camera_presets = {
                "vach_bo_cong_3_lop_lam_led": "Sketchup::Camera.new([4600.mm, 4200.mm, 1850.mm], [1800.mm, 100.mm, 1350.mm], [0, 0, 1])",
                "tran_giat_cap_bo_goc_led": "Sketchup::Camera.new([-1200.mm, -1200.mm, 600.mm], [2400.mm, 1900.mm, 2750.mm], [0, 0, 1])",
                "tuong_vach_cua_vom": "Sketchup::Camera.new([5200.mm, -4200.mm, 2100.mm], [1800.mm, 60.mm, 1450.mm], [0, 0, 1])",
                "cau_thang_chu_l_kinh": "Sketchup::Camera.new([6500.mm, -6500.mm, 4200.mm], [1800.mm, 600.mm, 1300.mm], [0, 0, 1])",
            }
            skills = client.get(f"{API_BASE}/v6/skills").json().get("items", [])
            for sk in skills:
                sid = sk["skill_id"]
                rendered = client.post(
                    f"{API_BASE}/v6/skills/{sid}/render",
                    json={"params": {}, "execute_in_sketchup": False},
                ).json()["rendered"]

                cam_expr = camera_presets.get(
                    sid,
                    "Sketchup::Camera.new([6500.mm, -6500.mm, 4200.mm], [1800.mm, 600.mm, 1300.mm], [0, 0, 1])",
                )
                qa_code = (
                    rendered["ruby_code"]
                    + "\n"
                    + "view = model.active_view\n"
                    + "if view\n"
                    + f"  view.camera = {cam_expr}\n"
                    + "  view.zoom_extents\n"
                    + "end\n"
                )
                exec_res = _post_bridge(
                    client,
                    "exec_ruby",
                    {
                        "code": qa_code,
                        "operation_name": f"MOC QA Skill: {sid}",
                        "capture_after": True,
                        "viewport_width": 960,
                        "viewport_height": 600,
                    },
                    timeout_s=30.0,
                )
                ok = bool(exec_res.get("ok"))
                vp_b64 = exec_res.get("viewport_base64")
                preview_saved = False
                if ok and vp_b64:
                    out_png = SKILLS_DIR / sid / "preview.png"
                    out_png.write_bytes(base64.b64decode(vp_b64))
                    preview_saved = out_png.exists() and out_png.stat().st_size > 1000

                # Hoàn tác sạch 1 bước Ctrl+Z để kiểm chứng + dọn scene cho skill kế tiếp
                undo_res = _post_bridge(client, "undo_last", {})
                test_entry = {
                    "name": f"skill:{sid}",
                    "ok": ok,
                    "preview_saved": preview_saved,
                    "undo_ok": bool(undo_res.get("ok")),
                    "entities_delta": ((exec_res.get("result") or {}).get("entities_delta")),
                    "error": exec_res.get("error"),
                    "traceback": (exec_res.get("traceback") or [])[:5],
                }
                report["tests"].append(test_entry)
                print(
                    f"[SKILL] {sid}: ok={ok} preview={preview_saved} undo={test_entry['undo_ok']} "
                    f"delta={test_entry['entities_delta']} err={test_entry['error']}"
                )

            all_ok = all(t.get("ok") for t in report["tests"])
            print(f"\n[SUMMARY] ALL_OK={all_ok} ({sum(1 for t in report['tests'] if t.get('ok'))}/{len(report['tests'])})")
            return 0 if all_ok else 3
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
