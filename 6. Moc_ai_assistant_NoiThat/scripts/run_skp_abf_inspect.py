"""CLI chạy SketchUp 2023 Headless để quét thuộc tính ABF từ file .skp thực tế (Task 18 — GĐ 2).

Quy chuẩn theo scripts/test_skp_headless.py:
- Sao chép file .skp nguồn sang C:\\Temp\\moc_skp_job\\abf_<timestamp>_<hex6>\\input.skp (ASCII sạch).
- Render scripts/inspect_skp_abf.rb vào job_dir/inspect_run.rb.
- Chờ SUCCESS.flag hoặc ERROR.log, sau đó chờ tối đa 2s rồi taskkill đúng PID vừa spawn nếu cần.
- Lưu <stem>_abf_dump.json và <stem>_abf_summary.md vào --out-dir (mặc định library/production_samples).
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
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.abf_profile_extractor import (  # noqa: E402
    extract_abf_standards,
    render_abf_summary_markdown,
)

DEFAULT_SKETCHUP_EXE = r"C:\Program Files\SketchUp\SketchUp 2023\SketchUp.exe"
DEFAULT_JOB_ROOT = r"C:\Temp\moc_skp_job"
DEFAULT_OUT_DIR = PROJECT_ROOT / "library" / "production_samples"
TEMPLATE_RB = Path(__file__).resolve().parent / "inspect_skp_abf.rb"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Quét cấu trúc & thuộc tính ABF từ file SketchUp (.skp) thực tế (Read-only Headless)."
    )
    parser.add_argument(
        "skp_file",
        help="Đường dẫn tới file .skp mẫu của xưởng (hỗ trợ dấu cách và tiếng Việt).",
    )
    parser.add_argument(
        "--mode",
        choices=["abf_only", "all"],
        default="abf_only",
        help="Chế độ lọc tấm: abf_only (mặc định) hoặc all.",
    )
    parser.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT_DIR),
        help="Thư mục lưu JSON dump & báo cáo Markdown (mặc định: library/production_samples).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=90.0,
        help="Thời gian chờ tối đa (giây) cho SketchUp headless (mặc định: 90.0).",
    )
    parser.add_argument(
        "--sketchup-exe",
        default=os.environ.get("SKETCHUP_EXE", DEFAULT_SKETCHUP_EXE),
        help="Đường dẫn SketchUp.exe (mặc định SketchUp 2023).",
    )
    parser.add_argument(
        "--job-root",
        default=os.environ.get("SKP_JOB_ROOT", DEFAULT_JOB_ROOT),
        help="Thư mục tạm ASCII cho job SketchUp (mặc định: C:\\Temp\\moc_skp_job).",
    )
    return parser


def run_skp_abf_inspect(
    skp_file: str | Path,
    mode: str = "abf_only",
    out_dir: str | Path = DEFAULT_OUT_DIR,
    timeout_sec: float = 90.0,
    sketchup_exe: str = DEFAULT_SKETCHUP_EXE,
    job_root: str = DEFAULT_JOB_ROOT,
) -> Dict[str, Any]:
    src_skp = Path(skp_file).resolve()
    if not src_skp.exists():
        raise FileNotFoundError(f"Không tìm thấy file .skp nguồn: {src_skp}")
    if not Path(sketchup_exe).exists():
        raise FileNotFoundError(f"Không tìm thấy SketchUp 2023 tại: {sketchup_exe}")
    if not TEMPLATE_RB.exists():
        raise FileNotFoundError(f"Không tìm thấy template Ruby tại: {TEMPLATE_RB}")

    job_id = f"abf_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_dir = Path(job_root) / job_id
    os.makedirs(job_dir, exist_ok=True)

    # Copy file .skp nguồn sang tên ASCII sạch trong job_dir
    input_skp = job_dir / "input.skp"
    shutil.copy2(src_skp, input_skp)

    # Render Ruby script với đường dẫn forward-slash cho Ruby
    rb_template = TEMPLATE_RB.read_text(encoding="utf-8")
    rb_rendered = rb_template.replace("__JOB_DIR__", job_dir.as_posix()).replace(
        "__INSPECT_MODE__", mode
    )
    job_rb_path = job_dir / "inspect_run.rb"
    job_rb_path.write_text(rb_rendered, encoding="utf-8")

    flag_path = job_dir / "SUCCESS.flag"
    err_path = job_dir / "ERROR.log"
    job_dump_path = job_dir / "abf_dump.json"

    start_ts = time.time()
    cmd = [sketchup_exe, str(input_skp), "-RubyStartup", str(job_rb_path)]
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

    if error_msg:
        raise RuntimeError(f"SketchUp Ruby báo lỗi ({elapsed}s): {error_msg}")
    if not success:
        raise TimeoutError(f"Quá thời gian {timeout_sec}s không thấy SUCCESS.flag tại {job_dir}")
    if not job_dump_path.exists() or job_dump_path.stat().st_size <= 0:
        raise RuntimeError(f"File abf_dump.json không tồn tại hoặc rỗng: {job_dump_path}")

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = src_skp.stem
    out_json_path = target_dir / f"{stem}_abf_dump.json"
    out_md_path = target_dir / f"{stem}_abf_summary.md"

    shutil.copy2(job_dump_path, out_json_path)
    dump_data = json.loads(out_json_path.read_text(encoding="utf-8"))
    standards = extract_abf_standards(dump_data)
    md_report = render_abf_summary_markdown(standards, source_name=src_skp.name)
    out_md_path.write_text(md_report, encoding="utf-8")

    return {
        "status": "PASS",
        "source_skp": str(src_skp),
        "job_dir": str(job_dir),
        "out_json": str(out_json_path),
        "out_md": str(out_md_path),
        "board_count": standards["board_count"],
        "primary_board_thickness_mm": standards["primary_board_thickness_mm"],
        "back_board_thickness_mm": standards["back_board_thickness_mm"],
        "diff_status": standards["diff_against_gd1"]["overall_status"],
        "spawned_pid": spawned_pid,
        "killed_spawned_pid": killed_pid,
        "elapsed_sec": elapsed,
    }


def main(argv: list[str] | None = None) -> int:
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
        )
        print("SKP_ABF_INSPECT_PASS:")
        print(f"  - Source:   {result['source_skp']}")
        print(f"  - JSON:     {result['out_json']}")
        print(f"  - Markdown: {result['out_md']}")
        print(
            f"  - Boards:   {result['board_count']} | "
            f"Primary={result['primary_board_thickness_mm']}mm | "
            f"Back={result['back_board_thickness_mm']}mm | "
            f"GD1 Diff={result['diff_status']}"
        )
        return 0
    except Exception as exc:
        print(f"SKP_ABF_INSPECT_FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
