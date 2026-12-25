from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QColor, QImage, QPainter, Qt


class ImageBuffer:
    """The picture being edited, always in the format Qt draws on fastest."""

    def __init__(self, width: int = 800, height: int = 600):
        self._image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        self._image.fill(Qt.GlobalColor.white)

    @property
    def image(self) -> QImage:
        return self._image

    @image.setter
    def image(self, new_image: QImage) -> None:
        self._image = new_image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    def width(self) -> int:
        return self._image.width()

    def height(self) -> int:
        return self._image.height()

    def size(self) -> QSize:
        return self._image.size()

    def rect(self) -> QRect:
        return self._image.rect()

    def set_bounds(self, rect: QRect, background: QColor) -> None:
        """Cut off what is outside `rect`, and fill what is new with `background`."""
        image = QImage(rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(background)
        painter = QPainter(image)
        # The old picture replaces the background, also where it is see-through
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.drawImage(-rect.topLeft(), self._image)
        painter.end()
        self._image = image
