import os

from PySide6.QtCore import QIODevice, QSaveFile, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QImageWriter, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFileDialog, QMessageBox

OPEN_EXTENSIONS = ("png", "jpg", "jpeg", "bmp", "gif", "webp", "svg")

SUPPORTED_OPEN_FORMATS = [
    f"All Images ({' '.join('*.' + ext for ext in OPEN_EXTENSIONS)})",
    "PNG (*.png)",
    "BMP (*.bmp)",
    "JPEG (*.jpg *.jpeg)",
    "WebP (*.webp)",
    "GIF (*.gif)",
    "SVG (*.svg)",
    "All Files (*)",
]

SUPPORTED_SAVE_FORMATS: dict[str, str] = {
    "PNG (*.png)": "png",
    "BMP (*.bmp)": "bmp",
    "JPEG (*.jpg *.jpeg)": "jpg",
    "WebP (*.webp)": "webp",
}

SAVE_EXTENSIONS = ("png", "bmp", "jpg", "jpeg", "webp")
TRANSPARENT_EXTENSIONS = ("png", "webp")
QUALITY = {"jpg": 95, "jpeg": 95, "webp": 100}  # 100 makes WebP lossless


def _extension(path: str) -> str:
    return os.path.splitext(path)[1].lstrip(".").lower()


def can_open(path: str) -> bool:
    return _extension(path) in OPEN_EXTENSIONS


def can_save(path: str) -> bool:
    return _extension(path) in SAVE_EXTENSIONS


def flattened(image: QImage, size: QSize | None = None) -> QImage:
    """`image` on a white background, for formats without transparency."""
    result = QImage(size or image.size(), QImage.Format.Format_RGB32)
    result.fill(Qt.GlobalColor.white)
    painter = QPainter(result)
    painter.drawImage(0, 0, image)
    painter.end()
    return result


class FileService:
    @staticmethod
    def ask_open_path(parent=None, directory: str = "") -> str | None:
        file_path, _ = QFileDialog.getOpenFileName(
            parent, "Open Image", directory, ";;".join(SUPPORTED_OPEN_FORMATS)
        )
        return file_path or None

    @staticmethod
    def load_image(file_path: str, parent=None) -> QImage | None:
        """Read an image, telling the user if that fails."""
        if _extension(file_path) == "svg":
            return FileService._load_svg(file_path, parent)

        reader = QImageReader(file_path)
        reader.setAutoTransform(True)  # photos may be stored rotated
        reader.setDecideFormatFromContent(True)
        image = reader.read()
        if image.isNull():
            QMessageBox.warning(
                parent, "Error", f"Could not load image: {file_path}\n{reader.errorString()}"
            )
            return None
        # Qt sets this to 2 for names like icon@2x.png, which would shift all drawing
        image.setDevicePixelRatio(1)
        return image

    @staticmethod
    def _load_svg(file_path: str, parent=None) -> QImage | None:
        renderer = QSvgRenderer(file_path)
        if not renderer.isValid():
            QMessageBox.warning(parent, "Error", f"Could not load SVG: {file_path}")
            return None
        size = renderer.defaultSize()
        if size.isEmpty() or size.width() <= 0 or size.height() <= 0:
            size = QSize(800, 600)
        image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        return image

    @staticmethod
    def ask_save_path(parent=None, suggestion: str = "") -> str | None:
        file_path, selected_filter = QFileDialog.getSaveFileName(
            parent, "Save Image", suggestion, ";;".join(SUPPORTED_SAVE_FORMATS)
        )
        if not file_path:
            return None
        if can_save(file_path):
            return file_path

        file_path += "." + SUPPORTED_SAVE_FORMATS.get(selected_filter, "png")
        # The dialog only asked about the name without the extension
        if os.path.exists(file_path):
            answer = QMessageBox.question(
                parent,
                "Save Image",
                f"{os.path.basename(file_path)} already exists.\nDo you want to replace it?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
        return file_path

    @staticmethod
    def save_image(image: QImage, file_path: str, parent=None) -> bool:
        """Write an image, telling the user if that fails."""
        error = FileService.write_image(image, file_path)
        if error:
            QMessageBox.warning(parent, "Error", f"Could not save image: {file_path}\n{error}")
        return not error

    @staticmethod
    def write_image(image: QImage, file_path: str) -> str:
        """Write an image and return what went wrong, or an empty string.

        A file that is already there is only replaced once the new one is complete, so running
        out of space or power does not cost the old picture.
        """
        extension = _extension(file_path)
        if extension not in TRANSPARENT_EXTENSIONS:
            image = flattened(image)
        file = QSaveFile(file_path)
        file.setDirectWriteFallback(False)
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            return file.errorString()
        writer = QImageWriter(file, extension.encode())
        if extension in QUALITY:
            writer.setQuality(QUALITY[extension])
        if not writer.write(image):
            error = writer.errorString()
            file.cancelWriting()
            file.commit()
            return error
        return "" if file.commit() else file.errorString()
