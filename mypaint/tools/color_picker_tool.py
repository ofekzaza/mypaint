from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QCursor, QMouseEvent

from .base_tool import BaseTool


class ColorPickerTool(BaseTool):
    def name(self) -> str:
        return "Color Picker"

    def cursor(self) -> QCursor:
        return QCursor(Qt.CursorShape.CrossCursor)

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        self._pick(event.button())

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        for button in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            if event.buttons() & button:
                self._pick(button)

    def _pick(self, button: Qt.MouseButton) -> None:
        image = self.canvas.image()
        if not image.valid(self._current_pos):
            return
        # See-through pixels look white-ish on screen, so pick what is visible
        pixel = image.pixelColor(self._current_pos)
        alpha = pixel.alphaF()
        channels = (pixel.red(), pixel.green(), pixel.blue())
        color = QColor(*(round(c * alpha + 255 * (1 - alpha)) for c in channels))
        if button == Qt.MouseButton.RightButton:
            self.canvas.color2 = color
        elif button == Qt.MouseButton.LeftButton:
            self.canvas.color1 = color
