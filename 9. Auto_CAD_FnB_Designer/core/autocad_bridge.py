"""Bridge to local AutoCAD installation (accoreconsole.exe & COM Automation)."""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional


def find_accoreconsole() -> Optional[Path]:
    """Locate AutoCAD's headless accoreconsole.exe on Windows."""
    env_path = os.environ.get("AUTOCAD_CORE_CONSOLE")
    if env_path and Path(env_path).is_file():
        return Path(env_path)

    candidates = sorted(
        glob.glob(r"C:\Program Files\Autodesk\AutoCAD *\accoreconsole.exe"),
        reverse=True,
    )
    for c in candidates:
        p = Path(c)
        if p.is_file():
            return p
    return None


def convert_dwg_to_dxf(
    dwg_path: Path,
    dxf_path: Path,
    dxf_version: str = "2018",
    overwrite: bool = True,
    timeout_sec: int = 180,
    accoreconsole_path: Optional[Path] = None,
) -> Path:
    """Convert a .dwg file to .dxf (R2018 by default) using accoreconsole.exe.

    Source .dwg is never modified. Conversion writes to a space-free temporary
    path first so AutoCAD script parsing never splits on whitespace.
    """
    dwg_path = Path(dwg_path).resolve()
    dxf_path = Path(dxf_path).resolve()

    if not dwg_path.is_file():
        raise FileNotFoundError(f"Source DWG not found: {dwg_path}")

    if dxf_path.exists() and not overwrite:
        return dxf_path

    console = accoreconsole_path or find_accoreconsole()
    if console is None or not Path(console).is_file():
        raise RuntimeError(
            "accoreconsole.exe not found. Install AutoCAD or set AUTOCAD_CORE_CONSOLE."
        )

    dxf_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="acad_dxf_") as tmp_dir:
        tmp_dir_path = Path(tmp_dir)
        tmp_dxf = tmp_dir_path / "converted.dxf"
        scr_file = tmp_dir_path / "export_dxf.scr"

        # AutoCAD script: DXFOUT -> filename -> Version -> 2018 -> 16 decimal places
        scr_content = (
            "_DXFOUT\n"
            f"{tmp_dxf}\n"
            "V\n"
            f"{dxf_version}\n"
            "16\n"
            "_QUIT\n"
            "Y\n"
        )
        scr_file.write_text(scr_content, encoding="ascii")

        cmd = [
            str(console),
            "/i",
            str(dwg_path),
            "/s",
            str(scr_file),
            "/l",
            "en-US",
        ]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )

        if not tmp_dxf.is_file() or tmp_dxf.stat().st_size == 0:
            raise RuntimeError(
                f"AutoCAD accoreconsole failed to produce DXF (exit={result.returncode}).\n"
                f"STDOUT:\n{result.stdout[-1500:]}\n"
                f"STDERR:\n{result.stderr[-500:]}"
            )

        if dxf_path.exists():
            dxf_path.unlink()
        shutil.move(str(tmp_dxf), str(dxf_path))

    return dxf_path


def get_active_autocad():
    """Attach to a running AutoCAD COM instance (requires pywin32)."""
    import win32com.client  # type: ignore

    return win32com.client.GetActiveObject("AutoCAD.Application")


def open_in_autocad(file_path: Path) -> None:
    """Open a DWG/DXF file in a running AutoCAD instance via COM."""
    app = get_active_autocad()
    app.Documents.Open(str(Path(file_path).resolve()))
