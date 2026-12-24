from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from .base_tool import StrokeTool


class EraserTool(StrokeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, size=16)

    def name(self) -> str:
        return "Eraser"

    def _color(self) -> QColor:
        return QColor(Qt.GlobalColor.white)
