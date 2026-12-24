import subprocess

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from mypaint.services.file_service import FileService, can_open


class ClipboardService:
    def __init__(self):
        self._clipboard = QApplication.clipboard()
        self._wayland_fallback = False

    def copy_image(self, image: QImage) -> bool:
        success = self._clipboard.setImage(image)
        if not success:
            self._wayland_copy_fallback(image)
        return True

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
        if self._wayland_fallback:
            return self._wayland_paste_fallback()
        return None

    def copy_text(self, text: str) -> None:
        self._clipboard.setText(text)

    def paste_text(self) -> str:
        return self._clipboard.text()

    def _wayland_copy_fallback(self, image: QImage) -> None:
        try:
            byte_array = QByteArray()
            from PySide6.QtCore import QBuffer

            buffer = QBuffer(byte_array)
            buffer.open(QBuffer.OpenModeFlag.WriteOnly)
            image.save(buffer, "PNG")
            buffer.close()
            proc = subprocess.Popen(
                ["wl-copy", "--type", "image/png"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc.communicate(input=bytes(byte_array.data()))
            self._wayland_fallback = True
        except FileNotFoundError:
            pass

    def _wayland_paste_fallback(self) -> QImage | None:
        try:
            result = subprocess.run(
                ["wl-paste", "--no-newline"],
                capture_output=True,
                timeout=5,
            )
            if result.returncode == 0 and result.stdout:
                image = QImage()
                image.loadFromData(result.stdout)
                if not image.isNull():
                    return image
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        return None

    def has_image(self) -> bool:
        mime = self._clipboard.mimeData()
        return mime is not None and mime.hasImage()
