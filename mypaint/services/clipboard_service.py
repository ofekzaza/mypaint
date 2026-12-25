import subprocess

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from mypaint.services.file_service import FileService, can_open


class ClipboardService:
    def __init__(self):
        self._clipboard = QApplication.clipboard()

    def copy_image(self, image: QImage) -> None:
        self._clipboard.setImage(image)
        # On Wayland that is gone once this app closes, while wl-copy goes on offering it
        self._wayland_copy_fallback(image)

    def paste_image(self) -> QImage | None:
        mime = self._clipboard.mimeData()
        if mime is None:
            return None
        if mime.hasImage():
            image = self._clipboard.image()
            if not image.isNull():
                return image
        # An image file copied in a file manager
        for url in mime.urls():
            if can_open(url.toLocalFile()):
                return FileService.load_image(url.toLocalFile())
        return None

    def copy_text(self, text: str) -> None:
        self._clipboard.setText(text)

    def paste_text(self) -> str:
        return self._clipboard.text()

    @staticmethod
    def _wayland_copy_fallback(image: QImage) -> None:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        try:
            subprocess.run(
                ["wl-copy", "--type", "image/png"],
                input=bytes(buffer.data().data()),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass

    def has_image(self) -> bool:
        mime = self._clipboard.mimeData()
        return mime is not None and mime.hasImage()
