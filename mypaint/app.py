import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication


def create_app() -> QApplication:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("mypaint")
    app.setOrganizationName("Omarchy")
    app.setDesktopFileName("mypaint")
    app.setWindowIcon(QIcon.fromTheme("mypaint"))
    app.setStyle("Fusion")

    return app
