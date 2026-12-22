r"""Điểm vào khởi chạy MỘC Builder Panel trong 3ds Max 2023.

Chạy 1 dòng trong MAXScript Listener:
    python.ExecuteFile @"E:\Antigravity\6. Moc_ai_assistant_NoiThat\max_plugin\launcher.py"
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_PROJECT_ROOT_STR = str(PROJECT_ROOT)
if _PROJECT_ROOT_STR not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT_STR)

from max_plugin.panel_ui import DEFAULT_SERVER_URL, show_moc_panel


def launch(server_url: str = DEFAULT_SERVER_URL) -> Any:
    """Khởi chạy cửa sổ Panel MỘC (singleton gắn GetQMaxMainWindow)."""
    return show_moc_panel(server_url=server_url)


if __name__ == "__main__":
    launch()
