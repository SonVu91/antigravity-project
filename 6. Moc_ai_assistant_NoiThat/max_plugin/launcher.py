r"""Điểm vào khởi chạy MỘC Builder Panel trong 3ds Max 2023.

Chạy 1 dòng trong MAXScript Listener:
    python.ExecuteFile @"E:\Antigravity\6. Moc_ai_assistant_NoiThat\max_plugin\launcher.py"
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_PROJECT_ROOT_STR = str(PROJECT_ROOT)
if _PROJECT_ROOT_STR not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT_STR)

from max_plugin.panel_ui import DEFAULT_SERVER_URL, show_moc_panel

_RELOAD_ORDER = (
    "max_plugin.appdata_codec",
    "max_plugin.corona_materials",
    "max_plugin.max_builder",
    "max_plugin.smart_resize",
    "max_plugin.api_client",
    "max_plugin.elevation_view",
    "max_plugin.panel_ui",
)


def _reload_plugin_modules() -> None:
    """Đóng panel cũ (nếu có) và nạp lại các module max_plugin.* theo đúng thứ tự phụ thuộc."""
    panel_mod = sys.modules.get("max_plugin.panel_ui")
    if panel_mod is not None:
        old_panel = getattr(panel_mod, "_PANEL_INSTANCE", None)
        if old_panel is not None:
            try:
                if hasattr(old_panel, "close"):
                    old_panel.close()
                if hasattr(old_panel, "deleteLater"):
                    old_panel.deleteLater()
            except Exception:
                pass
            setattr(panel_mod, "_PANEL_INSTANCE", None)

    for mod_name in _RELOAD_ORDER:
        mod = sys.modules.get(mod_name)
        if mod is not None:
            importlib.reload(mod)


def launch(server_url: str = DEFAULT_SERVER_URL, reload_modules: bool = True) -> Any:
    """Khởi chạy cửa sổ Panel MỘC (singleton gắn GetQMaxMainWindow)."""
    if reload_modules:
        _reload_plugin_modules()
        panel_mod = sys.modules.get("max_plugin.panel_ui")
        if panel_mod is not None:
            return panel_mod.show_moc_panel(server_url=server_url)
    return show_moc_panel(server_url=server_url)


if __name__ == "__main__":
    launch()
