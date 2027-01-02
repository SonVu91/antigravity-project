"""Bridge to local AutoCAD installation (accoreconsole.exe & COM Automation)."""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple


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
            cwd=str(tmp_dir_path),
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


def open_in_autocad(file_path: Path) -> str:
    """Open a DWG/DXF file in AutoCAD (thread-safe COM with os.startfile fallback).

    Returns:
        'autocad_com' if opened in a running AutoCAD instance via COM,
        'os_startfile' if launched via Windows default CAD file association.
    """
    resolved = Path(file_path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"File not found: {resolved}")

    # 1. Try COM Automation in worker-thread-safe CoInitialize context
    com_err: Optional[Exception] = None
    try:
        import pythoncom  # type: ignore

        pythoncom.CoInitialize()
        try:
            app = get_active_autocad()
            app.Visible = True
            app.Documents.Open(str(resolved))
            return "autocad_com"
        finally:
            pythoncom.CoUninitialize()
    except Exception as exc:
        com_err = exc

    # 2. Fallback: launch via Windows Shell file association (opens AutoCAD even if not yet running)
    if hasattr(os, "startfile"):
        try:
            os.startfile(str(resolved))  # type: ignore[attr-defined]
            return "os_startfile"
        except Exception as start_err:
            raise RuntimeError(f"COM: {com_err} | Shell open: {start_err}") from start_err

    raise RuntimeError(str(com_err))


def _plot_dxf_sheets_via_accoreconsole(
    dxf_path: Path,
    pdf_path: Path,
    sheet_windows: List[Tuple[float, float, float, float]],
    console: Path,
    ctb_name: str = "monochrome.ctb",
    timeout_sec: int = 120,
) -> Optional[Path]:
    """Plot multiple Model Space windows to A3 Landscape PDFs in one accoreconsole run and merge."""
    from pypdf import PdfWriter

    with tempfile.TemporaryDirectory(prefix="acad_pdf_") as tmp_dir:
        tmp_dir_path = Path(tmp_dir)
        scr_lines: List[str] = []
        sheet_pdfs: List[Path] = []

        for idx, (x1, y1, x2, y2) in enumerate(sheet_windows):
            sheet_pdf = tmp_dir_path / f"sheet_{idx}.pdf"
            sheet_pdfs.append(sheet_pdf)
            scr_lines.extend(
                [
                    "-PLOT",
                    "Y",
                    "Model",
                    "DWG To PDF.pc3",
                    "ISO full bleed A3 (420.00 x 297.00 MM)",
                    "Millimeters",
                    "Landscape",
                    "No",
                    "Window",
                    f"{x1:.3f},{y1:.3f}",
                    f"{x2:.3f},{y2:.3f}",
                    "Fit",
                    "Center",
                    "Yes",
                    ctb_name,
                    "Yes",
                    "A",
                    str(sheet_pdf),
                    "No",
                    "Yes",
                ]
            )

        scr_lines.extend(["_QUIT", "Y", ""])
        scr_file = tmp_dir_path / "plot_all.scr"
        scr_file.write_text("\n".join(scr_lines), encoding="ascii")

        cmd = [
            str(console),
            "/i",
            str(dxf_path),
            "/s",
            str(scr_file),
            "/l",
            "en-US",
        ]
        subprocess.run(
            cmd,
            cwd=str(tmp_dir_path),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )

        valid_pdfs = [p for p in sheet_pdfs if p.is_file() and p.stat().st_size > 0]
        if len(valid_pdfs) != len(sheet_windows):
            return None

        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        writer = PdfWriter()
        for sp in valid_pdfs:
            writer.append(str(sp))
        with pdf_path.open("wb") as fh:
            writer.write(fh)
        writer.close()

    return pdf_path if pdf_path.is_file() and pdf_path.stat().st_size > 0 else None


def _plot_dxf_sheets_fallback_pdfpages(
    dxf_path: Path,
    pdf_path: Path,
    sheet_windows: List[Tuple[float, float, float, float]],
) -> Optional[Path]:
    """Fallback A3 Landscape multi-page PDF renderer using matplotlib PdfPages + ezdxf."""
    import ezdxf
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from matplotlib.backends.backend_pdf import PdfPages

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    ctx = RenderContext(doc)

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(str(pdf_path)) as pdf:
        for x1, y1, x2, y2 in sheet_windows:
            fig = plt.figure(figsize=(16.535, 11.693))
            ax = fig.add_axes([0.02, 0.02, 0.96, 0.96])
            out = MatplotlibBackend(ax)
            Frontend(ctx, out).draw_layout(msp, finalize=True)
            ax.set_xlim(x1, x2)
            ax.set_ylim(y1, y2)
            ax.set_aspect("equal")
            ax.axis("off")
            pdf.savefig(fig, dpi=150)
            plt.close(fig)

    return pdf_path if pdf_path.is_file() and pdf_path.stat().st_size > 0 else None


def plot_dxf_sheets_to_pdf(
    dxf_path: Path,
    pdf_path: Path,
    sheet_windows: List[Tuple[float, float, float, float]],
    ctb_name: str = "monochrome.ctb",
    timeout_sec: int = 120,
    accoreconsole_path: Optional[Path] = None,
) -> Optional[Path]:
    """Plot Model Space sheet windows to a multi-page A3 Landscape PDF.

    Primary path uses AutoCAD accoreconsole.exe (-PLOT with CTB lineweights) and
    merges pages via pypdf. Falls back safely to matplotlib PdfPages if AutoCAD is
    unavailable or fails, and never raises so DXF/BOQ export cannot be disrupted.
    """
    try:
        dxf_path = Path(dxf_path).resolve()
        pdf_path = Path(pdf_path).resolve()
        if not dxf_path.is_file() or not sheet_windows:
            return None

        console = accoreconsole_path if accoreconsole_path is not None else find_accoreconsole()
        if console is not None and Path(console).is_file():
            try:
                res = _plot_dxf_sheets_via_accoreconsole(
                    dxf_path=dxf_path,
                    pdf_path=pdf_path,
                    sheet_windows=sheet_windows,
                    console=Path(console),
                    ctb_name=ctb_name,
                    timeout_sec=timeout_sec,
                )
                if res is not None:
                    return res
            except Exception:
                pass

        return _plot_dxf_sheets_fallback_pdfpages(
            dxf_path=dxf_path,
            pdf_path=pdf_path,
            sheet_windows=sheet_windows,
        )
    except Exception:
        return None
