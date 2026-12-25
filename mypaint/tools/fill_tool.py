from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QCursor, QImage, QMouseEvent, QPainter

from .base_tool import BaseTool


def _similar_pixels(image: QImage, target: int, tolerance: int) -> bytearray:
    """One byte per pixel: 0 where every channel is within `tolerance` of `target`, else 1.

    `image` has to be ARGB32. Works on whole channels at once, not pixel by pixel.
    """
    data = bytes(image.constBits())
    different = 0
    for channel in range(4):
        wanted = (target >> (8 * channel)) & 255
        table = bytes(0 if abs(value - wanted) <= tolerance else 1 for value in range(256))
        different |= int.from_bytes(data[channel::4].translate(table), "little")
    return bytearray(different.to_bytes(len(data) // 4, "little"))


def flood_fill(image: QImage, x: int, y: int, color: QColor, tolerance: int = 0) -> QImage | None:
    """Return `image` with the area around (x, y) filled, or None if nothing would change.

    `tolerance` is how far each channel (0-255) may be from the clicked colour. The fill works
    on whole horizontal runs with bytes.find(), so it needs no per-pixel Python.
    """
    if not image.valid(x, y):
        return None
    source = image.convertToFormat(QImage.Format.Format_ARGB32)
    target = source.pixel(x, y)
    if target == color.rgba() and not tolerance:
        return None

    w, h = source.width(), source.height()
    # Zero bytes are pixels still to be filled.
    todo = _similar_pixels(source, target, tolerance)
    stride, wanted, other = w, 0, 1

    result = image.copy()
    painter = QPainter(result)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)

    stack = [(x, y)]
    while stack:
        cx, cy = stack.pop()
        row = cy * stride
        if todo[row + cx] != wanted:
            continue
        left = todo.rfind(other, row, row + cx) + 1 or row
        right = todo.find(other, row + cx, row + w)
        if right < 0:
            right = row + w
        length = right - left
        todo[left:right] = bytes([other]) * length
        painter.fillRect(QRect(left - row, cy, length, 1), color)

        for ny in (cy - 1, cy + 1):
            if not 0 <= ny < h:
                continue
            offset = (ny - cy) * stride
            pos, end = left + offset, right + offset
            while (pos := todo.find(wanted, pos, end)) >= 0:
                stack.append((pos - ny * stride, ny))
                pos = todo.find(other, pos, end)
                if pos < 0:
                    break
    painter.end()
    return None if result == image else result


class FillTool(BaseTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget)
        self._tolerance = 0

    def set_tolerance(self, percent: int) -> None:
        self._tolerance = round(percent * 2.55)

    def name(self) -> str:
        return "Fill"

    def cursor(self) -> QCursor:
        return QCursor(Qt.CursorShape.CrossCursor)

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        if event.button() == Qt.MouseButton.LeftButton:
            color = QColor(self.canvas.color1)
        elif event.button() == Qt.MouseButton.RightButton:
            color = QColor(self.canvas.color2)
        else:
            return
        pos = self._current_pos
        result = flood_fill(self.canvas.image(), pos.x(), pos.y(), color, self._tolerance)
        if result is not None:
            self.canvas.apply_image(result)
