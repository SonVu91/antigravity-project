"""Preflight verification script for MỘC v6.

Checks:
1. Schema version & key workshop standard consistency across config/*.json.
2. JavaScript syntax check (`node --check`) for inline <script> blocks in UI HTML files.
3. Full pytest suite (`pytest -q`).

Usage:
    .venv\\Scripts\\python.exe scripts/preflight_check.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check_config_consistency() -> list[str]:
    errors: list[str] = []
    standards_path = ROOT / "config" / "furniture_standards.json"
    profile_path = ROOT / "config" / "factory_profiles" / "xuong_mac_dinh.json"
    boss_path = ROOT / "config" / "boss_style_rules.json"

    standards = json.loads(standards_path.read_text(encoding="utf-8"))
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    boss = json.loads(boss_path.read_text(encoding="utf-8"))

    v_std = standards.get("schema_version")
    v_prof = profile.get("schema_version")
    v_boss = boss.get("schema_version")
    if not (v_std == v_prof == v_boss):
        errors.append(
            f"schema_version mismatch: furniture_standards={v_std!r}, "
            f"xuong_mac_dinh={v_prof!r}, boss_style_rules={v_boss!r}"
        )

    kitchen = standards.get("kitchen", {})
    wardrobe = standards.get("wardrobe", {})
    if kitchen.get("top_filler") != wardrobe.get("top_filler"):
        errors.append(
            f"top_filler mismatch: kitchen={kitchen.get('top_filler')}, "
            f"wardrobe={wardrobe.get('top_filler')}"
        )
    if kitchen.get("top_filler") != profile.get("default_top_filler"):
        errors.append(
            f"default_top_filler mismatch: standards={kitchen.get('top_filler')}, "
            f"profile={profile.get('default_top_filler')}"
        )
    if kitchen.get("corner_filler_base") != profile.get("corner_filler_base"):
        errors.append(
            f"corner_filler_base mismatch: standards={kitchen.get('corner_filler_base')}, "
            f"profile={profile.get('corner_filler_base')}"
        )
    if kitchen.get("corner_filler_upper") != profile.get("corner_filler_upper"):
        errors.append(
            f"corner_filler_upper mismatch: standards={kitchen.get('corner_filler_upper')}, "
            f"profile={profile.get('corner_filler_upper')}"
        )

    return errors


def check_html_js_syntax() -> list[str]:
    errors: list[str] = []
    node_bin = shutil.which("node")
    if not node_bin:
        return ["'node' not found in PATH — cannot verify inline JS syntax"]

    ui_dir = ROOT / "moc_sketchup_plugin" / "moc_studio" / "ui"
    html_files = [ui_dir / "index.html", ui_dir / "agent.html"]
    script_re = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)

    for html_path in html_files:
        if not html_path.exists():
            continue
        text = html_path.read_text(encoding="utf-8")
        blocks = script_re.findall(text)
        if not blocks:
            continue
        combined_js = "\n;\n".join(blocks)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".js", encoding="utf-8", delete=False
        ) as tmp:
            tmp.write(combined_js)
            tmp_path = Path(tmp.name)
        try:
            proc = subprocess.run(
                [node_bin, "--check", str(tmp_path)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                errors.append(
                    f"JS syntax error in {html_path.relative_to(ROOT)}:\n"
                    f"{proc.stderr.strip() or proc.stdout.strip()}"
                )
        finally:
            tmp_path.unlink(missing_ok=True)
    return errors


def run_pytest() -> int:
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=str(ROOT))
    return proc.returncode


def main() -> int:
    print("[1/3] Checking config & schema consistency...")
    cfg_errors = check_config_consistency()
    if cfg_errors:
        for e in cfg_errors:
            print(f"  FAIL: {e}")
        return 1
    print("  PASS: config schemas and workshop standards aligned.")

    print("[2/3] Checking inline JS syntax (node --check)...")
    js_errors = check_html_js_syntax()
    if js_errors:
        for e in js_errors:
            print(f"  FAIL: {e}")
        return 1
    print("  PASS: UI HTML inline JS syntax clean.")

    print("[3/3] Running pytest -q...")
    rc = run_pytest()
    if rc != 0:
        print(f"  FAIL: pytest exited with code {rc}")
        return rc

    print("ALL PREFLIGHT CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
