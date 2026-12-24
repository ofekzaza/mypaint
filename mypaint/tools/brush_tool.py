import math
import random

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from .base_tool import StrokeTool

BRUSH_ROUND = "round"
BRUSH_MARKER = "marker"
BRUSH_AIRBRUSH = "airbrush"


class BrushTool(StrokeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, size=5)
        self._brush_type = BRUSH_ROUND
        self._airbrush_density = 30
        self._airbrush_radius = 20

    def name(self) -> str:
        return "Brush"

    def set_size(self, size: int) -> None:
        super().set_size(size)
        self._airbrush_radius = max(5, size * 2)

    def set_brush_type(self, brush_type: str) -> None:
        self._brush_type = brush_type

    def _paint_stroke(self, painter: QPainter, p1: QPoint, p2: QPoint) -> None:
        if self._brush_type != BRUSH_AIRBRUSH:
            super()._paint_stroke(painter, p1, p2)
            return
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        steps = max(int(math.hypot(dx, dy) / 2.0), 1)
        for i in range(steps + 1):
            t = i / steps
            self._spray(QPoint(int(p1.x() + dx * t), int(p1.y() + dy * t)), painter)

    def _spray(self, pos: QPoint, painter: QPainter) -> None:
        color = self._color()
        color.setAlpha(160)
        painter.setPen(QPen(QColor(color), 1, Qt.PenStyle.SolidLine))
        for _ in range(self._airbrush_density):
            angle = random.uniform(0, 2 * math.pi)
            r = random.uniform(0, self._airbrush_radius)
            painter.drawPoint(
                int(pos.x() + r * math.cos(angle)), int(pos.y() + r * math.sin(angle))
            )
