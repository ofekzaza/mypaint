import math

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

RULER_SIZE = 20
MIN_LABEL_SPACING = 50  # screen pixels
INTERVALS = [5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000]


class Ruler(QWidget):
    def __init__(self, orientation: Qt.Orientation, parent=None):
        super().__init__(parent)
        self._orientation = orientation
        self._origin = 0.0
        self._scale = 1.0
        self._length = 0
        if orientation == Qt.Orientation.Horizontal:
            self.setFixedHeight(RULER_SIZE)
        else:
            self.setFixedWidth(RULER_SIZE)

    def set_params(self, origin: float, scale: float, length: int) -> None:
        """`origin`: where image pixel 0 is on screen. `length`: image size in pixels."""
        self._origin = origin
        self._scale = scale
        self._length = length
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(RULER_SIZE, RULER_SIZE)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(240, 240, 240))
        painter.setFont(QFont("Sans", 7))

        horizontal = self._orientation == Qt.Orientation.Horizontal
        extent = self.width() if horizontal else self.height()
        interval = next(
            (i for i in INTERVALS if i * self._scale >= MIN_LABEL_SPACING), INTERVALS[-1]
        )
        tick = interval // 5

        first = max(0, math.floor(-self._origin / self._scale / tick) * tick)
        last = min(self._length, math.ceil((extent - self._origin) / self._scale))
        painter.setPen(QPen(QColor(80, 80, 80), 1))
        for value in range(first, last + 1, tick):
            at = round(self._origin + value * self._scale)
            major = value % interval == 0
            size = 8 if major else 3
            if horizontal:
                painter.drawLine(at, RULER_SIZE, at, RULER_SIZE - size)
                if major:
                    painter.drawText(at + 2, 10, str(value))
            else:
                painter.drawLine(RULER_SIZE, at, RULER_SIZE - size, at)
                if major:
                    painter.save()
                    painter.translate(10, at - 2)
                    painter.rotate(-90)
                    painter.drawText(0, 0, str(value))
                    painter.restore()

        painter.setPen(QPen(QColor(128, 128, 128), 1))
        if horizontal:
            painter.drawLine(0, RULER_SIZE - 1, extent, RULER_SIZE - 1)
        else:
            painter.drawLine(RULER_SIZE - 1, 0, RULER_SIZE - 1, extent)


class HRuler(Ruler):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)


class VRuler(Ruler):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
