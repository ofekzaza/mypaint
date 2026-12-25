from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from mypaint.services.theme_service import theme

TOOL_SIZES = [1, 2, 3, 4, 5, 8, 12, 16, 24, 32, 48, 64]
DOT_SIZE = 18


def _dot_icon(size: int) -> QIcon:
    """A dot as thick as the size, as far as that fits."""
    icon = QIcon()
    diameter = min(size, DOT_SIZE)
    for mode, color in (
        (QIcon.Mode.Normal, theme().text),
        (QIcon.Mode.Selected, theme().on_accent),
    ):
        for scale in (1, 2, 3):
            pixmap = QPixmap(DOT_SIZE * scale, DOT_SIZE * scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(scale, scale)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(DOT_SIZE / 2, DOT_SIZE / 2), diameter / 2, diameter / 2)
            painter.end()
            icon.addPixmap(pixmap, mode)
    return icon


class SizeSelector(QWidget):
    size_changed = Signal(int)
    picked = Signal()  # chosen from the list, even if it is the same size again

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setToolTip("Size ([ and ] to change)")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(6)
        layout.addWidget(QLabel("Size"))

        self._combo = QComboBox()
        self._combo.setIconSize(QSize(DOT_SIZE, DOT_SIZE))
        self._combo.addItems([f"{size} px" for size in TOOL_SIZES])
        self._combo.setMaxVisibleItems(len(TOOL_SIZES))
        self._combo.setAccessibleName("Size")
        self._combo.currentIndexChanged.connect(lambda idx: self.size_changed.emit(TOOL_SIZES[idx]))
        self._combo.activated.connect(lambda: self.picked.emit())
        layout.addWidget(self._combo)

        self._draw_icons()
        theme().changed.connect(self._draw_icons)

    def _draw_icons(self) -> None:
        for index, size in enumerate(TOOL_SIZES):
            self._combo.setItemIcon(index, _dot_icon(size))

    def current_size(self) -> int:
        return TOOL_SIZES[self._combo.currentIndex()]

    def set_size(self, size: int) -> None:
        self._combo.setCurrentIndex(TOOL_SIZES.index(size))

    def step(self, direction: int) -> None:
        """Go to the next larger (1) or smaller (-1) size."""
        index = self._combo.currentIndex() + direction
        if 0 <= index < len(TOOL_SIZES):
            self._combo.setCurrentIndex(index)
