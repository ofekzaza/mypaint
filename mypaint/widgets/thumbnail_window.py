from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from mypaint.services.theme_service import theme


class ThumbnailWindow(QWidget):
    """The whole picture, with a frame around the part shown in the main window."""

    closed = Signal()
    position_picked = Signal(QPointF)  # image position to bring to the middle of the view

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thumbnail")
        self.setWindowFlags(Qt.WindowType.Tool)
        self.setFixedSize(256, 256)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._image_size = None
        self._scaled = QPixmap()
        self._viewport_rect: QRect = QRect()

    def set_image(self, image: QImage) -> None:
        self._image_size = image.size()
        ratio = self.devicePixelRatioF()
        self._scaled = QPixmap.fromImage(
            image.scaled(
                self.size() * ratio,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self._scaled.setDevicePixelRatio(ratio)
        self.update()

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        self.closed.emit()

    def set_viewport(self, rect: QRect) -> None:
        """Part of the image visible in the main window, in image pixels."""
        self._viewport_rect = rect
        self.update()

    def _picture_rect(self) -> QRectF:
        rect = QRectF(QPointF(), self._scaled.deviceIndependentSize())
        rect.moveCenter(QRectF(self.rect()).center())
        return rect

    def _pick(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and not self._scaled.isNull():
            rect = self._picture_rect()
            offset = event.position() - rect.topLeft()
            self.position_picked.emit(
                QPointF(
                    offset.x() / rect.width() * self._image_size.width(),
                    offset.y() / rect.height() * self._image_size.height(),
                )
            )

    mousePressEvent = mouseMoveEvent = _pick

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme().workspace)
        if self._scaled.isNull():
            return
        rect = self._picture_rect()
        painter.fillRect(rect, Qt.GlobalColor.white)
        painter.drawPixmap(rect.topLeft(), self._scaled)

        if not self._viewport_rect.isEmpty():
            sx = rect.width() / self._image_size.width()
            sy = rect.height() / self._image_size.height()
            view = QRectF(
                rect.x() + self._viewport_rect.x() * sx,
                rect.y() + self._viewport_rect.y() * sy,
                self._viewport_rect.width() * sx,
                self._viewport_rect.height() * sy,
            )
            painter.setPen(QPen(theme().accent, 2))
            painter.drawRect(view.adjusted(1, 1, -1, -1))
