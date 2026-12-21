"""Test cứng SketchUp 2023 chạy ngầm xuất ép VERSION_2020 qua SUCCESS.flag (GĐ 0).

Quy chuẩn ANTIGRAVITY_RULES.md §4.4:
- Mỗi job chạy trong thư mục riêng C:\\Temp\\moc_skp_job\\<job_id>\\ (ASCII sạch).
- Ruby lưu ép Sketchup::Model::VERSION_2020 -> kiểm tra size > 0 -> ghi SUCCESS.flag.tmp -> rename SUCCESS.flag.
- Python chờ tối đa 2s sau SUCCESS.flag; nếu chưa thoát thì kill đúng PID vừa spawn.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

DEFAULT_SKETCHUP_EXE = r"C:\Program Files\SketchUp\SketchUp 2023\SketchUp.exe"
DEFAULT_TEMPLATE_SKP = r"C:\Program Files\SketchUp\SketchUp 2023\Resources\en-US\Templates\Temp01a - Simple.skp"
DEFAULT_JOB_ROOT = r"C:\Temp\moc_skp_job"
TEMPLATE_RB = Path(__file__).resolve().parent / "skp_probe_test.rb"


def check_skp_version_header(skp_path: Path) -> str:
    """Đọc header nhị phân đầu file .skp (UTF-16LE chứa chuỗi phiên bản SketchUp)."""
    raw = skp_path.read_bytes()[:256]
    decoded = raw.decode("utf-16le", errors="ignore")
    for token in ("2020", "{20.", "20."):
        if token in decoded:
            return decoded.strip()
    return decoded[:80].strip()


def run_skp_probe(
    sketchup_exe: str = DEFAULT_SKETCHUP_EXE,
    job_root: str = DEFAULT_JOB_ROOT,
    timeout_sec: float = 60.0,
) -> dict:
    if not Path(sketchup_exe).exists():
        raise FileNotFoundError(f"Không tìm thấy SketchUp 2023 tại: {sketchup_exe}")

    job_id = f"probe_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_dir = Path(job_root) / job_id
    os.makedirs(job_dir, exist_ok=True)

    # Render Ruby script vào thư mục job ASCII sạch (dùng forward slash cho Ruby)
    rb_template = TEMPLATE_RB.read_text(encoding="utf-8")
    rb_rendered = rb_template.replace("__JOB_DIR__", job_dir.as_posix())
    job_rb_path = job_dir / "skp_probe_test.rb"
    job_rb_path.write_text(rb_rendered, encoding="utf-8")

    flag_path = job_dir / "SUCCESS.flag"
    err_path = job_dir / "ERROR.log"
    out_skp_path = job_dir / "probe_box_v2020.skp"

    start_ts = time.time()
    cmd = [sketchup_exe]
    if Path(DEFAULT_TEMPLATE_SKP).exists():
        seed_skp = job_dir / "seed.skp"
        shutil.copy2(DEFAULT_TEMPLATE_SKP, seed_skp)
        cmd.append(str(seed_skp))
    cmd.extend(["-RubyStartup", str(job_rb_path)])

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
    if not out_skp_path.exists() or out_skp_path.stat().st_size <= 0:
        raise RuntimeError(f"File SKP không tồn tại hoặc rỗng: {out_skp_path}")

    header_preview = check_skp_version_header(out_skp_path)
    return {
        "status": "PASS",
        "job_dir": str(job_dir),
        "out_skp": str(out_skp_path),
        "size_bytes": out_skp_path.stat().st_size,
        "flag_content": flag_path.read_text(encoding="utf-8").strip(),
        "skp_header": header_preview,
        "spawned_pid": spawned_pid,
        "killed_spawned_pid": killed_pid,
        "elapsed_sec": elapsed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Test cứng SketchUp 2023 -> .skp VERSION_2020")
    parser.add_argument("--sketchup-exe", default=os.environ.get("SKETCHUP_EXE", DEFAULT_SKETCHUP_EXE))
    parser.add_argument("--job-root", default=os.environ.get("SKP_JOB_ROOT", DEFAULT_JOB_ROOT))
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args()

    try:
        result = run_skp_probe(args.sketchup_exe, args.job_root, args.timeout)
        print("SKP_HEADLESS_PROBE_PASS:", result)
        return 0
    except Exception as exc:
        print(f"SKP_HEADLESS_PROBE_FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
