"""Dynamic Skill Registry with Static Security Scanner & Hot-Reload.

All user/AI-synthesized skills live exclusively in `skills/custom/<skill_name>/`
and NEVER modify core engine files (`agents/`, `bridges/`, `main.py`).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import shutil
from pathlib import Path
from typing import Any

from config.schemas.models import SkillManifest

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CUSTOM_DIR = BASE_DIR / "skills" / "custom"

_FORBIDDEN_IMPORTS = {"subprocess", "shutil", "ctypes", "winreg", "socket", "pty", "importlib", "builtins"}
_FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "__import__", "system", "popen",
    "remove", "unlink", "rmdir", "rmtree", "getattr", "setattr", "delattr", "globals", "locals", "vars",
}
_FORBIDDEN_SUBSTRINGS = (".env", "os.environ", "os.getenv", "__subclasses__", "__builtins__", "__globals__")
_SKILL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
_FORBIDDEN_RUBY_PATTERNS = [
    r"\bsystem\s*\(",
    r"`[^`]+`",
    r"%x\[",
    r"File\.delete",
    r"FileUtils\.rm",
    r"Open3\.",
    r"\.env\b",
    r"ENV\[",
]


def scan_skill_security(code: str, skill_type: str) -> list[str]:
    """Static security check blocking dangerous OS/shell/secret-access/sandbox-escape operations."""
    violations: list[str] = []
    for bad in _FORBIDDEN_SUBSTRINGS:
        if bad in code:
            violations.append(f"Cấm truy cập mẫu bị chặn vì bảo mật: `{bad}`.")

    if skill_type in ("python_tool", "max_pymxs"):
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return [f"Lỗi cú pháp Python: {exc}"]

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in _FORBIDDEN_IMPORTS:
                        violations.append(f"Cấm import module nguy hiểm: `{root}`.")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root = node.module.split(".")[0]
                    if root in _FORBIDDEN_IMPORTS:
                        violations.append(f"Cấm import từ module nguy hiểm: `{root}`.")
            elif isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name in _FORBIDDEN_CALLS:
                    violations.append(f"Cấm gọi hàm nguy hiểm: `{func_name}`.")
    elif skill_type == "sketchup_ruby":
        for pat in _FORBIDDEN_RUBY_PATTERNS:
            if re.search(pat, code):
                violations.append(f"Cấm lệnh Ruby nguy hiểm khớp mẫu `{pat}`.")

    return violations


class SkillRegistry:
    def __init__(self, custom_dir: Path | str = DEFAULT_CUSTOM_DIR) -> None:
        self.custom_dir = Path(custom_dir)
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        self._loaded: dict[str, tuple[SkillManifest, Any]] = {}
        self.reload()

    def list_skills(self) -> list[SkillManifest]:
        manifests: list[SkillManifest] = []
        for sub in sorted(self.custom_dir.iterdir()):
            mpath = sub / "manifest.json"
            if sub.is_dir() and mpath.exists():
                try:
                    manifests.append(SkillManifest.model_validate_json(mpath.read_text(encoding="utf-8")))
                except Exception:
                    continue
        return manifests

    def reload(self) -> int:
        """Hot-reload all enabled skills from skills/custom/."""
        self._loaded.clear()
        for manifest in self.list_skills():
            if not manifest.enabled:
                continue
            skill_dir = self.custom_dir / manifest.name
            entry_file = skill_dir / manifest.entrypoint
            if not entry_file.exists():
                continue
            code = entry_file.read_text(encoding="utf-8")
            if scan_skill_security(code, manifest.skill_type):
                continue

            if manifest.skill_type == "python_tool":
                spec = importlib.util.spec_from_file_location(f"custom_skill_{manifest.name}", str(entry_file))
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    self._loaded[manifest.name] = (manifest, mod)
            else:
                self._loaded[manifest.name] = (manifest, code)
        return len(self._loaded)

    def _safe_skill_dir(self, name: str) -> Path:
        if not _SKILL_NAME_RE.fullmatch(name or ""):
            raise ValueError(f"Tên skill không hợp lệ: '{name}'")
        target = (self.custom_dir / name).resolve()
        if not target.is_relative_to(self.custom_dir.resolve()):
            raise ValueError("Phát hiện lỗi Path Traversal ngoài thư mục skills/custom/.")
        return target

    def get_skill_code(self, name: str) -> str:
        sdir = self._safe_skill_dir(name)
        mpath = sdir / "manifest.json"
        if not mpath.exists():
            raise FileNotFoundError(f"Skill '{name}' không tồn tại.")
        manifest = SkillManifest.model_validate_json(mpath.read_text(encoding="utf-8"))
        return (sdir / manifest.entrypoint).read_text(encoding="utf-8")

    def set_enabled(self, name: str, enabled: bool) -> bool:
        sdir = self._safe_skill_dir(name)
        mpath = sdir / "manifest.json"
        if not mpath.exists():
            return False
        manifest = SkillManifest.model_validate_json(mpath.read_text(encoding="utf-8"))
        if enabled:
            code = (sdir / manifest.entrypoint).read_text(encoding="utf-8")
            violations = scan_skill_security(code, manifest.skill_type)
            if violations:
                raise ValueError("Skill không đạt kiểm tra bảo mật: " + "; ".join(violations))
        manifest.enabled = enabled
        mpath.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        self.reload()
        return True

    def delete_skill(self, name: str) -> bool:
        target = self._safe_skill_dir(name)
        if not target.exists():
            return False
        shutil.rmtree(target)
        self.reload()
        return True

    def execute_python_skill(self, name: str, params: dict[str, Any] | None = None) -> Any:
        if name not in self._loaded:
            self.reload()
        if name not in self._loaded:
            raise KeyError(f"Skill '{name}' chưa được kích hoạt hoặc không tồn tại.")
        manifest, target = self._loaded[name]
        if manifest.skill_type != "python_tool":
            raise TypeError(f"Skill '{name}' là loại {manifest.skill_type}, không phải python_tool.")
        if not hasattr(target, "run"):
            raise AttributeError(f"Skill '{name}' thiếu hàm `run(params)`.")
        return target.run(params or {})
