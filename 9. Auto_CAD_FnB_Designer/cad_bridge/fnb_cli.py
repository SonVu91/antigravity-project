"""Thin CLI bridge between AutoCAD 2022 (AutoLISP) and the local FnB Designer server (port 8190)."""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path
from typing import Callable, Optional

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.autocad_bridge import open_in_autocad

DEFAULT_SERVER = "http://127.0.0.1:8190"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "output" / "cad_bridge"


def _check_server_health(client: httpx.Client, server: str) -> bool:
    try:
        resp = client.get(f"{server.rstrip('/')}/api/health", timeout=5.0)
        return resp.status_code == 200
    except Exception:
        return False


def _download_file(client: httpx.Client, server: str, url_path: str, dest_dir: Path) -> Path:
    full_url = f"{server.rstrip('/')}{url_path}"
    resp = client.get(full_url, timeout=60.0)
    resp.raise_for_status()
    filename = Path(url_path).name or "output.bin"
    out_path = dest_dir / filename
    out_path.write_bytes(resp.content)
    return out_path


def run_plan(
    dxf_path: Path,
    server: str = DEFAULT_SERVER,
    brand: str = "pho_ly_quoc_su",
    project: str = "du_an_cad",
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    open_cad: bool = False,
    open_ui: bool = False,
    transport: Optional[httpx.BaseTransport] = None,
    opener: Callable[[Path], str] = open_in_autocad,
) -> int:
    """Upload a site DXF to POST /api/plan, download PA #1, and optionally open in AutoCAD/Web UI."""
    dxf_path = Path(dxf_path).resolve()
    if not dxf_path.is_file():
        print(f"[FNB_PLAN] Khong tim thay file DXF: {dxf_path}", file=sys.stderr)
        return 1

    with httpx.Client(transport=transport, timeout=180.0) as client:
        if not _check_server_health(client, server):
            print(
                f"[FNB_PLAN] Server chua chay tai {server}. "
                "Vui long mo run_studio.bat truoc khi go lenh FNB_PLAN.",
                file=sys.stderr,
            )
            return 1

        with dxf_path.open("rb") as fh:
            resp = client.post(
                f"{server.rstrip('/')}/api/plan",
                data={
                    "brand_id": brand,
                    "project_name": project,
                    "floor_mode": "GROUND_FULL",
                    "kitchen_counter_mode": "AUTO",
                },
                files={"site_file": (dxf_path.name, fh.read(), "application/octet-stream")},
            )

        if resp.status_code != 200:
            print(f"[FNB_PLAN] Loi API /api/plan ({resp.status_code}): {resp.text}", file=sys.stderr)
            return 1

        data = resp.json()
        sid = data.get("session_id", "session")
        plans = data.get("plans") or []
        if not plans:
            print("[FNB_PLAN] Khong co phuong an nao duoc sinh.", file=sys.stderr)
            return 1

        dest_dir = Path(output_root) / sid
        dest_dir.mkdir(parents=True, exist_ok=True)

        print(f"[FNB_PLAN] Da sinh {len(plans)} phuong an (session: {sid}):")
        pa1_local: Optional[Path] = None
        for idx, item in enumerate(plans, start=1):
            plan = item.get("plan") or {}
            sc = item.get("scorecard") or {}
            print(
                f"  #{idx} {plan.get('plan_id', '?')} | {plan.get('total_seats', 0)} ghe "
                f"| Scorecard: {sc.get('score', 0)}/100 ({sc.get('overall_flag', '-')})"
            )
            if idx == 1 and item.get("download_url"):
                pa1_local = _download_file(client, server, item["download_url"], dest_dir)
                print(f"      -> Da tai PA #1: {pa1_local}")

    if open_ui:
        webbrowser.open(server)
    if open_cad and pa1_local is not None:
        try:
            mode = opener(pa1_local)
            print(f"[FNB_PLAN] Da mo PA #1 trong AutoCAD ({mode}): {pa1_local}")
        except Exception as exc:
            print(f"[FNB_PLAN] Khong mo tu dong duoc trong AutoCAD: {exc}", file=sys.stderr)
    return 0


def run_deploy(
    dxf_path: Path,
    server: str = DEFAULT_SERVER,
    brand: str = "pho_ly_quoc_su",
    project: str = "du_an_cad",
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    open_cad: bool = False,
    transport: Optional[httpx.BaseTransport] = None,
    opener: Callable[[Path], str] = open_in_autocad,
) -> int:
    """Upload an architect-edited layout DXF to POST /api/deploy and download KT-01..KT-10 (10 A3 sheets) + PDF + BOQ."""
    dxf_path = Path(dxf_path).resolve()
    if not dxf_path.is_file():
        print(f"[FNB_DEPLOY] Khong tim thay file DXF: {dxf_path}", file=sys.stderr)
        return 1

    with httpx.Client(transport=transport, timeout=240.0) as client:
        if not _check_server_health(client, server):
            print(
                f"[FNB_DEPLOY] Server chua chay tai {server}. "
                "Vui long mo run_studio.bat truoc khi go lenh FNB_DEPLOY.",
                file=sys.stderr,
            )
            return 1

        with dxf_path.open("rb") as fh:
            resp = client.post(
                f"{server.rstrip('/')}/api/deploy",
                data={
                    "brand_id": brand,
                    "project_name": project,
                },
                files={"approved_file": (dxf_path.name, fh.read(), "application/octet-stream")},
            )

        if resp.status_code != 200:
            print(f"[FNB_DEPLOY] Loi API /api/deploy ({resp.status_code}): {resp.text}", file=sys.stderr)
            return 1

        data = resp.json()
        sid = data.get("session_id", "session")
        sc = data.get("scorecard") or {}
        dest_dir = Path(output_root) / sid
        dest_dir.mkdir(parents=True, exist_ok=True)

        dxf_local: Optional[Path] = None
        pdf_local: Optional[Path] = None
        boq_local: Optional[Path] = None

        if data.get("dxf_download_url"):
            dxf_local = _download_file(client, server, data["dxf_download_url"], dest_dir)
        if data.get("pdf_download_url"):
            pdf_local = _download_file(client, server, data["pdf_download_url"], dest_dir)
        if data.get("boq_download_url"):
            boq_local = _download_file(client, server, data["boq_download_url"], dest_dir)

        print(
            f"[FNB_DEPLOY] Hoan tat ho so 10 to KT-01..KT-10 (session: {sid}) "
            f"| Scorecard: {sc.get('score', 0)}/100 ({sc.get('overall_flag', '-')})"
        )
        if dxf_local:
            print(f"  - DXF : {dxf_local}")
        if pdf_local:
            print(f"  - PDF : {pdf_local}")
        if boq_local:
            print(f"  - BOQ : {boq_local}")

    if open_cad and dxf_local is not None:
        try:
            mode = opener(dxf_local)
            print(f"[FNB_DEPLOY] Da mo ho so 10 to KT-01..KT-10 trong AutoCAD ({mode}): {dxf_local}")
        except Exception as exc:
            print(f"[FNB_DEPLOY] Khong mo tu dong duoc trong AutoCAD: {exc}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fnb_cli",
        description="AutoCAD 2022 thin CLI bridge for Auto CAD FnB Designer (port 8190).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("plan", help="Gui mat bang hien trang .dxf len /api/plan va tai PA #1.")
    p_plan.add_argument("dxf_path", type=Path, help="Duong dan file .dxf hien trang.")
    p_plan.add_argument("--server", default=DEFAULT_SERVER, help="URL server FnB Designer.")
    p_plan.add_argument("--brand", default="pho_ly_quoc_su", help="Ma thuong hieu.")
    p_plan.add_argument("--project", default="du_an_cad", help="Ten du an.")
    p_plan.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_ROOT, help="Thu muc luu ket qua.")
    p_plan.add_argument("--open-cad", action="store_true", help="Tu dong mo PA #1 trong AutoCAD.")
    p_plan.add_argument("--open-ui", action="store_true", help="Mo Web UI 8190 tren trinh duyet.")

    p_dep = sub.add_parser("deploy", help="Gui mat bang da chinh tay .dxf len /api/deploy.")
    p_dep.add_argument("dxf_path", type=Path, help="Duong dan file .dxf mat bang da chot.")
    p_dep.add_argument("--server", default=DEFAULT_SERVER, help="URL server FnB Designer.")
    p_dep.add_argument("--brand", default="pho_ly_quoc_su", help="Ma thuong hieu.")
    p_dep.add_argument("--project", default="du_an_cad", help="Ten du an.")
    p_dep.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_ROOT, help="Thu muc luu ket qua.")
    p_dep.add_argument("--open-cad", action="store_true", help="Tu dong mo file KT-01..KT-10 (.dxf) trong AutoCAD.")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "plan":
        return run_plan(
            dxf_path=args.dxf_path,
            server=args.server,
            brand=args.brand,
            project=args.project,
            output_root=args.output_dir,
            open_cad=args.open_cad,
            open_ui=args.open_ui,
        )
    if args.command == "deploy":
        return run_deploy(
            dxf_path=args.dxf_path,
            server=args.server,
            brand=args.brand,
            project=args.project,
            output_root=args.output_dir,
            open_cad=args.open_cad,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
