import os
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import mypaint
from mypaint.services.theme_service import Theme, theme, use_theme

ICON_PATH = Path(__file__).parent / "assets" / "mypaint.svg"


def use_desktop_dialogs() -> None:
    """Let the desktop show the file dialogs.

    PySide6 from PyPI brings its own Qt, which cannot load the platform theme the desktop names
    in QT_QPA_PLATFORMTHEME and would fall back to Qt's plain dialogs. It does bring the plugin
    for the desktop portal. A Qt from the system's packages is left alone.
    """
    plugins = QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)
    if not plugins.startswith("/usr/lib") and os.environ.get("QT_QPA_PLATFORMTHEME") != "gtk3":
        os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"


def create_app(theme_folder: Path | None = None) -> QApplication:
    """`theme_folder` replaces the desktop's own theme, for tests."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    # Qt tells the desktop portal who we are as it starts, and only once
    QApplication.setDesktopFileName("mypaint")
    app = QApplication(sys.argv)
    app.setApplicationName("mypaint")
    app.setApplicationVersion(mypaint.__version__)
    app.setOrganizationName("Omarchy")
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    app.setStyle("Fusion")
    if theme_folder is not None:
        use_theme(Theme(theme_folder, follow_hyprland=False))
    theme().apply(app)
    return app
