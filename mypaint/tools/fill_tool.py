from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QCursor, QImage, QMouseEvent, QPainter

from .base_tool import BaseTool


def flood_fill(image: QImage, x: int, y: int, color: QColor) -> QImage | None:
    """Return `image` with the area around (x, y) filled, or None if nothing would change.

    Qt marks every pixel of the clicked colour in one go, giving one byte per pixel. The fill
    then works on whole horizontal runs with bytes.find(), so it needs no per-pixel Python.
    """
    if not image.valid(x, y):
        return None
    source = image.convertToFormat(QImage.Format.Format_ARGB32)
    target = source.pixel(x, y)
    if target == color.rgba():
        return None

    w, h = source.width(), source.height()
    mask = source.createMaskFromColor(target, Qt.MaskMode.MaskInColor).convertToFormat(
        QImage.Format.Format_Grayscale8
    )
    stride = mask.bytesPerLine()
    # Non-zero bytes are pixels still to be filled.
    todo = bytearray(mask.constBits())
    wanted = todo[y * stride + x]
    other = 255 - wanted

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
    return result


class FillTool(BaseTool):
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
        result = flood_fill(self.canvas.image(), pos.x(), pos.y(), color)
        if result is not None:
            self.canvas.apply_image(result)
