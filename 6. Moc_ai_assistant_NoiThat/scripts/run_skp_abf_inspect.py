"""CLI chạy SketchUp 2023 Headless để quét thuộc tính ABF từ 1 file .skp hoặc cả thư mục (Task 18b — GĐ 2).

Quy chuẩn chống treo popup SketchUp Headless:
- Khởi động SketchUp 2023 bằng file template sạch `seed.skp` (copy từ DEFAULT_TEMPLATE_SKP),
  KHÔNG truyền trực tiếp file `.skp` công trình lên dòng lệnh.
- Copy từng file `.skp` nguồn sang tên ASCII sạch `job_dir/inputs/item_001.skp`, `item_002.skp`, ...
  và ghi danh sách vào `job_dir/manifest.json`.
- Ruby nạp im lặng từng file qua `model.definitions.load(path)` + `model.definitions.purge_unused`,
  ghi `STARTED.log`, `batch_result.json` và `SUCCESS.flag`.
- Python chờ tối đa 2s sau `SUCCESS.flag`, nếu chưa thoát thì `taskkill` đúng PID vừa spawn.
- Với mỗi file quét thành công, lưu `<stem>_abf_dump.json` và `<stem>_abf_summary.md` vào `--out-dir`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.abf_profile_extractor import (  # noqa: E402
    extract_abf_standards,
    render_abf_summary_markdown,
)

DEFAULT_SKETCHUP_EXE = r"C:\Program Files\SketchUp\SketchUp 2023\SketchUp.exe"
DEFAULT_TEMPLATE_SKP = (
    r"C:\Program Files\SketchUp\SketchUp 2023\Resources\en-US\Templates\Temp01a - Simple.skp"
)
DEFAULT_JOB_ROOT = r"C:\Temp\moc_skp_job"
DEFAULT_OUT_DIR = PROJECT_ROOT / "library" / "production_samples"
TEMPLATE_RB = Path(__file__).resolve().parent / "inspect_skp_abf.rb"


def _configure_console_utf8() -> None:
    """Đảm bảo stdout/stderr dùng UTF-8 an toàn trên Windows PowerShell."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _safe_print(msg: str, stream: Any = None) -> None:
    """In log an toàn trên PowerShell Windows, không lỗi encoding hay vỡ ký tự."""
    target = stream if stream is not None else sys.stdout
    try:
        print(msg, file=target, flush=True)
    except UnicodeEncodeError:
        encoded = msg.encode("ascii", errors="replace").decode("ascii")
        print(encoded, file=target, flush=True)


def collect_skp_inputs(skp_target: str | Path) -> List[Path]:
    """Nhận đường dẫn 1 file .skp HOẶC 1 thư mục chứa các file .skp."""
    src = Path(skp_target).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Khong tim thay file/thu muc .skp nguon: {src}")

    if src.is_file():
        return [src]

    if src.is_dir():
        files = sorted(p for p in src.rglob("*.skp") if p.is_file())
        if not files:
            raise FileNotFoundError(f"Khong tim thay file .skp nao trong thu muc: {src}")
        return files

    raise FileNotFoundError(f"Duong dan khong hop le: {src}")


def prepare_inspection_job(
    skp_target: str | Path,
    mode: str = "abf_only",
    job_root: str | Path = DEFAULT_JOB_ROOT,
    template_skp: str | Path = DEFAULT_TEMPLATE_SKP,
) -> Dict[str, Any]:
    """Chuẩn bị thư mục job ASCII sạch gồm seed.skp, inputs/item_XXX.skp, manifest.json và inspect_run.rb."""
    skp_files = collect_skp_inputs(skp_target)
    template_path = Path(template_skp)
    if not template_path.exists():
        raise FileNotFoundError(f"Khong tim thay SketchUp template sach tai: {template_path}")
    if not TEMPLATE_RB.exists():
        raise FileNotFoundError(f"Khong tim thay template Ruby tai: {TEMPLATE_RB}")

    job_id = f"abf_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_dir = Path(job_root) / job_id
    inputs_dir = job_dir / "inputs"
    outputs_dir = job_dir / "outputs"
    os.makedirs(inputs_dir, exist_ok=True)
    os.makedirs(outputs_dir, exist_ok=True)

    # Luôn dùng template sạch làm seed.skp để tránh popup phiên bản cũ / Validity Check
    seed_skp = job_dir / "seed.skp"
    shutil.copy2(template_path, seed_skp)

    manifest_items: List[Dict[str, Any]] = []
    source_meta_by_out_json: Dict[str, Dict[str, Any]] = {}

    for idx, src_skp in enumerate(skp_files, start=1):
        clean_input = inputs_dir / f"item_{idx:03d}.skp"
        clean_out_json = outputs_dir / f"item_{idx:03d}_abf_dump.json"
        shutil.copy2(src_skp, clean_input)

        entry = {
            "index": idx,
            "source_name": src_skp.name,
            "input_skp": clean_input.as_posix(),
            "out_json": clean_out_json.as_posix(),
        }
        manifest_items.append(entry)
        source_meta_by_out_json[clean_out_json.as_posix()] = {
            "index": idx,
            "source_path": src_skp,
            "source_name": src_skp.name,
            "stem": src_skp.stem,
            "job_out_json": clean_out_json,
        }

    manifest_path = job_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest_items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    rb_template = TEMPLATE_RB.read_text(encoding="utf-8")
    rb_rendered = rb_template.replace(
        'JOB_DIR = "__JOB_DIR__"', f'JOB_DIR = "{job_dir.as_posix()}"', 1
    ).replace(
        'INSPECT_MODE = "__INSPECT_MODE__"', f'INSPECT_MODE = "{mode}"', 1
    )
    job_rb_path = job_dir / "inspect_run.rb"
    job_rb_path.write_text(rb_rendered, encoding="utf-8")

    return {
        "job_dir": job_dir,
        "seed_skp": seed_skp,
        "manifest_path": manifest_path,
        "job_rb_path": job_rb_path,
        "manifest_items": manifest_items,
        "source_meta_by_out_json": source_meta_by_out_json,
        "skp_files": skp_files,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Quet cau truc & thuoc tinh ABF tu 1 file .skp hoac ca thu muc SketchUp (Read-only Headless)."
    )
    parser.add_argument(
        "skp_file",
        help="Duong dan toi 1 file .skp hoac 1 thu muc chua cac file .skp (ho tro dau cach va tieng Viet).",
    )
    parser.add_argument(
        "--mode",
        choices=["abf_only", "all"],
        default="abf_only",
        help="Che do loc tam: abf_only (mac dinh) hoac all.",
    )
    parser.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT_DIR),
        help="Thu muc luu JSON dump & bao cao Markdown (mac dinh: library/production_samples).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="Thoi gian cho toi da (giay) cho SketchUp headless (mac dinh: 180.0).",
    )
    parser.add_argument(
        "--sketchup-exe",
        default=os.environ.get("SKETCHUP_EXE", DEFAULT_SKETCHUP_EXE),
        help="Duong dan SketchUp.exe (mac dinh SketchUp 2023).",
    )
    parser.add_argument(
        "--template-skp",
        default=os.environ.get("SKP_TEMPLATE_SKP", DEFAULT_TEMPLATE_SKP),
        help="Duong dan file template SketchUp sach de tao seed.skp.",
    )
    parser.add_argument(
        "--job-root",
        default=os.environ.get("SKP_JOB_ROOT", DEFAULT_JOB_ROOT),
        help="Thu muc tam ASCII cho job SketchUp (mac dinh: C:\\Temp\\moc_skp_job).",
    )
    return parser


def run_skp_abf_inspect(
    skp_file: str | Path,
    mode: str = "abf_only",
    out_dir: str | Path = DEFAULT_OUT_DIR,
    timeout_sec: float = 180.0,
    sketchup_exe: str = DEFAULT_SKETCHUP_EXE,
    job_root: str = DEFAULT_JOB_ROOT,
    template_skp: str = DEFAULT_TEMPLATE_SKP,
) -> Dict[str, Any]:
    _configure_console_utf8()

    if not Path(sketchup_exe).exists():
        raise FileNotFoundError(f"Khong tim thay SketchUp 2023 tai: {sketchup_exe}")

    job_info = prepare_inspection_job(
        skp_target=skp_file,
        mode=mode,
        job_root=job_root,
        template_skp=template_skp,
    )
    job_dir: Path = job_info["job_dir"]
    seed_skp: Path = job_info["seed_skp"]
    job_rb_path: Path = job_info["job_rb_path"]
    source_meta_by_out_json: Dict[str, Dict[str, Any]] = job_info["source_meta_by_out_json"]
    total_files = len(job_info["manifest_items"])

    flag_path = job_dir / "SUCCESS.flag"
    err_path = job_dir / "ERROR.log"
    started_path = job_dir / "STARTED.log"
    batch_result_path = job_dir / "batch_result.json"

    _safe_print(
        f"[SKP-ABF] Khoi dong SketchUp 2023 headless voi seed.skp | files={total_files} | mode={mode}"
    )

    start_ts = time.time()
    cmd = [sketchup_exe, str(seed_skp), "-RubyStartup", str(job_rb_path)]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    spawned_pid = proc.pid

    success = False
    error_msg = None
    while time.time() - start_ts < timeout_sec:
        if flag_path.exists():
            success = True
            break
        if err_path.exists():
            error_msg = err_path.read_text(encoding="utf-8", errors="replace")
            break
        time.sleep(0.25)

    # Chờ tối đa 2s sau SUCCESS.flag để SketchUp tự thoát; nếu chưa thoát thì kill đúng PID vừa spawn
    killed_pid = False
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["taskkill", "/PID", str(spawned_pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        killed_pid = True
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            pass

    elapsed = round(time.time() - start_ts, 2)
    started_exists = started_path.exists()
    started_detail = (
        started_path.read_text(encoding="utf-8", errors="replace").strip()
        if started_exists
        else "NOT_FOUND"
    )

    if error_msg:
        raise RuntimeError(
            f"SketchUp Ruby bao loi ({elapsed}s, STARTED.log={'FOUND' if started_exists else 'MISSING'}): {error_msg}"
        )
    if not success:
        started_hint = (
            f"STARTED.log=FOUND ({started_detail})"
            if started_exists
            else "STARTED.log=MISSING (RubyStartup chua duoc SketchUp nap hoac bi chan truoc khi chay)"
        )
        raise TimeoutError(
            f"Qua thoi gian {timeout_sec}s khong thay SUCCESS.flag tai {job_dir} | {started_hint}"
        )
    if not batch_result_path.exists() or batch_result_path.stat().st_size <= 0:
        raise RuntimeError(f"File batch_result.json khong ton tai hoac rong: {batch_result_path}")

    batch_data = json.loads(batch_result_path.read_text(encoding="utf-8"))
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    processed_results: List[Dict[str, Any]] = []
    succeeded_count = 0
    failed_count = 0

    for idx, item_res in enumerate(batch_data.get("results", []), start=1):
        out_json_key = str(item_res.get("out_json", ""))
        meta = source_meta_by_out_json.get(out_json_key)
        source_name = meta["source_name"] if meta else str(item_res.get("source_name", f"item_{idx:03d}.skp"))
        stem = meta["stem"] if meta else Path(source_name).stem
        source_path = str(meta["source_path"]) if meta else source_name
        job_out_json = Path(out_json_key)

        if item_res.get("status") != "OK" or not job_out_json.exists() or job_out_json.stat().st_size <= 0:
            failed_count += 1
            err_text = item_res.get("error") or "File JSON dump rong hoac khong ton tai"
            _safe_print(f"  [{idx}/{total_files}] FAIL  | {source_name} | {err_text}")
            processed_results.append(
                {
                    "status": "FAIL",
                    "source_skp": source_path,
                    "source_name": source_name,
                    "error": err_text,
                }
            )
            continue

        out_json_path = target_dir / f"{stem}_abf_dump.json"
        out_md_path = target_dir / f"{stem}_abf_summary.md"
        shutil.copy2(job_out_json, out_json_path)

        dump_data = json.loads(out_json_path.read_text(encoding="utf-8"))
        standards = extract_abf_standards(dump_data)
        md_report = render_abf_summary_markdown(standards, source_name=source_name)
        out_md_path.write_text(md_report, encoding="utf-8")

        succeeded_count += 1
        board_count = standards["board_count"]
        primary_t = standards["primary_board_thickness_mm"]
        back_t = standards["back_board_thickness_mm"]
        diff_status = standards["diff_against_gd1"]["overall_status"]

        _safe_print(
            f"  [{idx}/{total_files}] OK    | {source_name} | "
            f"boards={board_count} | primary={primary_t}mm | back={back_t}mm | gd1={diff_status}"
        )

        processed_results.append(
            {
                "status": "PASS",
                "source_skp": source_path,
                "source_name": source_name,
                "out_json": str(out_json_path),
                "out_md": str(out_md_path),
                "board_count": board_count,
                "primary_board_thickness_mm": primary_t,
                "back_board_thickness_mm": back_t,
                "diff_status": diff_status,
            }
        )

    overall_status = "PASS" if failed_count == 0 and succeeded_count > 0 else (
        "PARTIAL" if succeeded_count > 0 else "FAIL"
    )

    summary: Dict[str, Any] = {
        "status": overall_status,
        "source_target": str(Path(skp_file).resolve()),
        "job_dir": str(job_dir),
        "started_log_found": started_exists,
        "total_files": total_files,
        "succeeded": succeeded_count,
        "failed": failed_count,
        "results": processed_results,
        "spawned_pid": spawned_pid,
        "killed_spawned_pid": killed_pid,
        "elapsed_sec": elapsed,
    }

    if total_files == 1 and succeeded_count == 1:
        first = processed_results[0]
        summary.update(
            {
                "source_skp": first["source_skp"],
                "out_json": first["out_json"],
                "out_md": first["out_md"],
                "board_count": first["board_count"],
                "primary_board_thickness_mm": first["primary_board_thickness_mm"],
                "back_board_thickness_mm": first["back_board_thickness_mm"],
                "diff_status": first["diff_status"],
            }
        )

    return summary


def main(argv: list[str] | None = None) -> int:
    _configure_console_utf8()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        result = run_skp_abf_inspect(
            skp_file=args.skp_file,
            mode=args.mode,
            out_dir=args.out_dir,
            timeout_sec=args.timeout,
            sketchup_exe=args.sketchup_exe,
            job_root=args.job_root,
            template_skp=args.template_skp,
        )
        _safe_print(
            f"SKP_ABF_INSPECT_{result['status']}: "
            f"total={result['total_files']} | succeeded={result['succeeded']} | "
            f"failed={result['failed']} | elapsed={result['elapsed_sec']}s"
        )
        return 0 if result["succeeded"] > 0 else 1
    except Exception as exc:
        _safe_print(f"SKP_ABF_INSPECT_FAIL: {exc}", stream=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
