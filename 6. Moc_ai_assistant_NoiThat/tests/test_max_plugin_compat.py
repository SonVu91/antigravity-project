"""Kiểm thử tương thích Python 3.9.7 thuần & cấm import ngoài cho max_plugin/ và probe_max_env.py.

Tuân thủ ANTIGRAVITY_RULES.md §2.2 & §5.1:
- 0 thư viện ngoài trong max_plugin/ (chỉ stdlib + pymxs + PySide2 + qtmax + nội bộ max_plugin).
- Cấm import requests, pydantic, shapely, ezdxf, openpyxl, PIL, agents.*.
- Cấm cú pháp Python 3.10+ (match/case, typing.Self, int | str không có from __future__ import annotations).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import List, Set

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
MAX_PLUGIN_DIR = ROOT_DIR / "max_plugin"
PROBE_SCRIPT = ROOT_DIR / "probe_max_env.py"

# Các module đặc thù 3ds Max 2023 + nội bộ plugin được phép import
ALLOWED_EXTRA_ROOTS: Set[str] = {
    "pymxs",
    "PySide2",
    "qtmax",
    "max_plugin",
}

# Danh sách đen tường minh theo ANTIGRAVITY_RULES.md §2.2
FORBIDDEN_ROOTS: Set[str] = {
    "requests",
    "pydantic",
    "shapely",
    "ezdxf",
    "openpyxl",
    "PIL",
    "agents",
    "fastapi",
    "uvicorn",
    "httpx",
    "cairosvg",
}

# Tập stdlib chuẩn (hỗ trợ cả Python 3.9 và 3.10+)
STDLIB_ROOTS: Set[str] = set(getattr(sys, "stdlib_module_names", set())) | {
    "abc", "ast", "base64", "collections", "contextlib", "copy", "dataclasses",
    "datetime", "enum", "functools", "hashlib", "http", "importlib", "io",
    "itertools", "json", "logging", "math", "os", "pathlib", "re", "shutil",
    "socket", "ssl", "string", "struct", "subprocess", "sys", "tempfile",
    "threading", "time", "traceback", "typing", "unicodedata", "urllib",
    "uuid", "warnings", "zlib", "__future__",
}


def _collect_target_files() -> List[Path]:
    files: List[Path] = []
    if MAX_PLUGIN_DIR.exists():
        files.extend(sorted(MAX_PLUGIN_DIR.rglob("*.py")))
    if PROBE_SCRIPT.exists():
        files.append(PROBE_SCRIPT)
    return files


def _has_future_annotations(tree: ast.Module) -> bool:
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            if any(alias.name == "annotations" for alias in node.names):
                return True
    return False


def _contains_bitor_in_annotation(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.BinOp) and isinstance(child.op, ast.BitOr):
            return True
    return False


def test_max_plugin_directory_has_python_files() -> None:
    files = _collect_target_files()
    assert len(files) >= 1, "Phải có ít nhất 1 file Python trong max_plugin/ hoặc probe_max_env.py."


@pytest.mark.parametrize("py_file", _collect_target_files(), ids=lambda p: str(p.relative_to(ROOT_DIR)))
def test_max_plugin_python39_ast_and_imports(py_file: Path) -> None:
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))
    has_future_ann = _has_future_annotations(tree)

    for node in ast.walk(tree):
        # 1. Cấm match/case (Python 3.10+)
        if type(node).__name__ == "Match":
            pytest.fail(f"{py_file.name}: Cấm cú pháp Python 3.10+ match/case.")

        # 2. Kiểm tra Import / ImportFrom
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                assert root not in FORBIDDEN_ROOTS, f"{py_file.name}: Cấm import '{alias.name}'."
                assert root in STDLIB_ROOTS or root in ALLOWED_EXTRA_ROOTS, (
                    f"{py_file.name}: Import ngoài không được phép: '{alias.name}'."
                )

        elif isinstance(node, ast.ImportFrom):
            # Import tương đối trong max_plugin/ là hợp lệ
            if node.level > 0:
                continue
            if node.module:
                root = node.module.split(".")[0]
                assert root not in FORBIDDEN_ROOTS, f"{py_file.name}: Cấm import từ '{node.module}'."
                assert root in STDLIB_ROOTS or root in ALLOWED_EXTRA_ROOTS, (
                    f"{py_file.name}: Import ngoài không được phép từ '{node.module}'."
                )
                if root == "typing":
                    for alias in node.names:
                        assert alias.name != "Self", f"{py_file.name}: Cấm typing.Self (Python 3.11+)."

        # 3. Cấm X | Y trong type annotation nếu thiếu `from __future__ import annotations`
        if not has_future_ann:
            if isinstance(node, ast.AnnAssign) and node.annotation is not None:
                assert not _contains_bitor_in_annotation(node.annotation), (
                    f"{py_file.name}: Dùng toán tử '|' trong annotation nhưng thiếu 'from __future__ import annotations'."
                )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                annotations = [
                    arg.annotation
                    for arg in (
                        node.args.posonlyargs + node.args.args + node.args.kwonlyargs
                    )
                    if arg.annotation is not None
                ]
                if node.args.vararg and node.args.vararg.annotation:
                    annotations.append(node.args.vararg.annotation)
                if node.args.kwarg and node.args.kwarg.annotation:
                    annotations.append(node.args.kwarg.annotation)
                if node.returns is not None:
                    annotations.append(node.returns)
                for ann in annotations:
                    assert not _contains_bitor_in_annotation(ann), (
                        f"{py_file.name}: Dùng toán tử '|' trong chữ ký hàm nhưng thiếu 'from __future__ import annotations'."
                    )
