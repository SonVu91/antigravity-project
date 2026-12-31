"""Preflight verification script: runs pytest + validates real brand standards & master blocks."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ezdxf

from core.schemas import BrandStandards


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("[Preflight 1/3] Checking real brand standards & master_blocks.dxf ...")
    std_path = ROOT / "brands" / "pho_ly_quoc_su" / "brand_standards.json"
    mb_path = ROOT / "brands" / "pho_ly_quoc_su" / "blocks" / "master_blocks.dxf"
    tpl_path = ROOT / "brands" / "shared" / "site_template.dxf"

    assert std_path.is_file(), f"Missing {std_path}"
    assert mb_path.is_file(), f"Missing {mb_path}"
    assert tpl_path.is_file(), f"Missing {tpl_path}"

    std = BrandStandards.model_validate_json(std_path.read_text(encoding="utf-8"))
    mb_doc = ezdxf.readfile(str(mb_path))
    for role, bspec in std.blocks_catalog.items():
        assert bspec.block_name in mb_doc.blocks, f"Missing block {bspec.block_name} ({role})"
    print(f"  OK: {std.brand_name} ({std.source_project_count} projects, {len(std.blocks_catalog)} blocks)")

    print("[Preflight 2/3] Checking site_template.dxf ...")
    tpl_doc = ezdxf.readfile(str(tpl_path))
    assert tpl_doc.header.get("$INSUNITS") == 4
    print("  OK: site_template.dxf valid R2018 mm")

    print("[Preflight 3/3] Running full pytest suite ...")
    pytest_exe = ROOT / ".venv" / "Scripts" / "pytest.exe"
    cmd = [str(pytest_exe) if pytest_exe.is_file() else sys.executable, "-m", "pytest", "-v"]
    if pytest_exe.is_file():
        cmd = [str(pytest_exe), "-v"]
    res = subprocess.run(cmd, cwd=str(ROOT), check=False)
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
