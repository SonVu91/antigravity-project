"""Strict-Whitelist Windows C: Temp & 3D Cache Cleaner for PC Worker.

Security & Safety Invariants:
1. HARDCODED WHITELIST ONLY: Never accepts arbitrary paths from LLM/prompts.
   Allowed targets:
   - %LOCALAPPDATA%\\Temp
   - C:\\Windows\\Temp
   - SketchUp temp/working cache folders (never AutoSave or .skp)
   - 3ds Max temp/vfb_history cache folders (never autoback/AutoBackup or .max)
2. AGE GUARD: Only deletes files older than `min_age_hours` (default 24h).
3. PROTECTED TOKENS & DRIVES: Never touches D:\\2026, autoback, autosave, .skp, .max,
   .dwg, .dxf, .env, .skey, root.xprv, or Antigravity folders.
4. GRACEFUL SKIP: Locked/in-use files are skipped cleanly via try/except without crashing.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

_PROTECTED_SUBSTRINGS = (
    "autoback",
    "autosave",
    "auto_save",
    "antigravity",
    ".env",
    ".skey",
    "root.xprv",
)
_PROTECTED_EXTENSIONS = frozenset({".skp", ".skb", ".max", ".dwg", ".dxf", ".skey", ".xprv"})


@dataclass(frozen=True)
class WhitelistTarget:
    label: str
    path: Path


def get_allowed_temp_roots(
    local_app_data: Optional[str] = None,
    windows_temp: str = r"C:\Windows\Temp",
) -> list[WhitelistTarget]:
    """Build the strict hardcoded whitelist of safe temp/cache directories on drive C:."""
    targets: list[WhitelistTarget] = []
    local_base = (local_app_data or os.getenv("LOCALAPPDATA", "") or os.getenv("TEMP", "")).strip()

    # 1. User %LOCALAPPDATA%\Temp
    if local_app_data or os.getenv("LOCALAPPDATA", "").strip():
        lad = Path(local_app_data or os.getenv("LOCALAPPDATA", "").strip())
        user_temp = lad / "Temp"
        targets.append(WhitelistTarget("User Temp (%LOCALAPPDATA%\\Temp)", user_temp))

        # 2. SketchUp temp/working cache (strictly excluding AutoSave/Plugins/Materials)
        su_root = lad / "SketchUp"
        if su_root.is_dir():
            for ver_dir in sorted(su_root.glob("SketchUp *")):
                for sub_name in ("Temp", "working", "WebCache", "GPUCache"):
                    cand = ver_dir / "SketchUp" / sub_name
                    if cand.is_dir():
                        targets.append(WhitelistTarget(f"SketchUp Cache ({ver_dir.name}/{sub_name})", cand))

        # 3. 3ds Max temp/vfb cache (strictly excluding autoback/AutoBackup/scripts)
        max_root = lad / "Autodesk" / "3dsMax"
        if max_root.is_dir():
            for ver_dir in sorted(max_root.iterdir()):
                if not ver_dir.is_dir():
                    continue
                for loc_dir in sorted(ver_dir.iterdir()):
                    if not loc_dir.is_dir():
                        continue
                    for sub_name in ("temp", "vfb_history"):
                        cand = loc_dir / sub_name
                        if cand.is_dir():
                            targets.append(WhitelistTarget(f"3ds Max Cache ({ver_dir.name}/{loc_dir.name}/{sub_name})", cand))
    elif local_base:
        targets.append(WhitelistTarget("User Temp", Path(local_base)))

    # 4. System C:\Windows\Temp
    win_temp_path = Path(windows_temp)
    targets.append(WhitelistTarget("Windows Temp (C:\\Windows\\Temp)", win_temp_path))

    # Deduplicate by resolved lowercase path
    deduped: list[WhitelistTarget] = []
    seen: set[str] = set()
    for t in targets:
        try:
            key = str(t.path.resolve()).lower()
        except OSError:
            key = str(t.path).lower()
        if key not in seen:
            seen.add(key)
            deduped.append(t)
    return deduped


def is_path_strictly_allowed(candidate: Path, allowed_root: Path) -> bool:
    """Verify candidate is inside allowed_root and does not match any protected drive/name/ext."""
    try:
        resolved_cand = candidate.resolve()
        resolved_root = allowed_root.resolve()
    except OSError:
        return False

    cand_str = str(resolved_cand).lower()
    # Hard block D:\2026 and any D:\ drive project paths
    if cand_str.startswith("d:\\") or cand_str.startswith("d:/") or "\\2026\\" in cand_str or "/2026/" in cand_str:
        return False

    try:
        resolved_cand.relative_to(resolved_root)
    except ValueError:
        return False

    if resolved_cand == resolved_root:
        return False

    if any(tok in cand_str for tok in _PROTECTED_SUBSTRINGS):
        return False

    if resolved_cand.suffix.lower() in _PROTECTED_EXTENSIONS:
        return False

    return True


def format_size_human(num_bytes: int) -> str:
    mb = num_bytes / (1024.0 * 1024.0)
    if mb >= 1024.0:
        return f"{mb / 1024.0:.2f} GB ({mb:.1f} MB)"
    return f"{mb:.2f} MB"


def clean_whitelisted_temp_dirs(
    targets: Optional[list[WhitelistTarget]] = None,
    min_age_hours: float = 24.0,
    now_ts: Optional[float] = None,
) -> dict[str, Any]:
    """Safely delete expired temp files inside whitelisted directories and report freed space."""
    resolved_targets = targets if targets is not None else get_allowed_temp_roots()
    now = now_ts if now_ts is not None else time.time()
    cutoff_ts = now - max(0.0, float(min_age_hours)) * 3600.0

    total_freed_bytes = 0
    total_deleted_files = 0
    total_skipped_locked = 0
    total_skipped_recent = 0
    total_skipped_protected = 0
    folder_reports: list[dict[str, Any]] = []

    for target in resolved_targets:
        root = target.path
        if not root.exists() or not root.is_dir():
            continue

        freed_bytes = 0
        deleted_files = 0
        skipped_locked = 0

        # Walk bottom-up so empty temp subdirectories can also be tidied safely
        for dirpath, dirnames, filenames in os.walk(root, topdown=False, followlinks=False):
            current_dir = Path(dirpath)
            # Never descend into protected directories
            for fname in filenames:
                fpath = current_dir / fname
                if not is_path_strictly_allowed(fpath, root):
                    total_skipped_protected += 1
                    continue
                try:
                    st = fpath.stat()
                except (PermissionError, OSError):
                    skipped_locked += 1
                    continue

                if st.st_mtime > cutoff_ts:
                    total_skipped_recent += 1
                    continue

                try:
                    fpath.unlink()
                    freed_bytes += st.st_size
                    deleted_files += 1
                except (PermissionError, OSError):
                    skipped_locked += 1

            for dname in dirnames:
                dpath = current_dir / dname
                if not is_path_strictly_allowed(dpath, root):
                    continue
                try:
                    # Only removes if directory is completely empty
                    dpath.rmdir()
                except (PermissionError, OSError):
                    pass

        total_freed_bytes += freed_bytes
        total_deleted_files += deleted_files
        total_skipped_locked += skipped_locked
        folder_reports.append(
            {
                "label": target.label,
                "path": str(root),
                "deleted_files": deleted_files,
                "freed_bytes": freed_bytes,
                "skipped_locked": skipped_locked,
            }
        )

    freed_mb = round(total_freed_bytes / (1024.0 * 1024.0), 2)
    freed_gb = round(total_freed_bytes / (1024.0 * 1024.0 * 1024.0), 3)

    lines = [
        f"🧹 **ĐÃ DỌN DẸP FILE TẠM Ổ C AN TOÀN** (chỉ xóa file > {int(min_age_hours)}h trong Whitelist)",
        f"• Dung lượng đã giải phóng: **{format_size_human(total_freed_bytes)}**",
        f"• Số file đã xóa: **{total_deleted_files}** | Bỏ qua (đang khóa/dùng): **{total_skipped_locked}** | Giữ lại (mới < {int(min_age_hours)}h): **{total_skipped_recent}**",
        "• Bảo vệ tuyệt đối: `autoback` / `AutoSave` / `.skp` / `.max` / `D:\\2026` (0 file bị đụng).",
    ]
    active_folders = [f for f in folder_reports if f["deleted_files"] > 0 or f["skipped_locked"] > 0]
    if active_folders:
        lines.append("• Chi tiết từng thư mục:")
        for f in active_folders[:6]:
            lines.append(
                f"  - {f['label']}: xóa {f['deleted_files']} file ({format_size_human(f['freed_bytes'])}), khóa {f['skipped_locked']}"
            )

    return {
        "ok": True,
        "freed_bytes": total_freed_bytes,
        "freed_mb": freed_mb,
        "freed_gb": freed_gb,
        "deleted_files": total_deleted_files,
        "skipped_locked": total_skipped_locked,
        "skipped_recent": total_skipped_recent,
        "skipped_protected": total_skipped_protected,
        "folders": folder_reports,
        "summary": "\n".join(lines),
    }
