import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QStandardPaths, Signal
from PySide6.QtGui import QImage

from mypaint.services.file_service import FileService

COMMAND = "omarchy-theme-bg-set"


class WallpaperService(QObject):
    """Makes the picture the desktop background, through Omarchy."""

    finished = Signal(str)  # what went wrong, or an empty string

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = QProcess(self)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)

    @staticmethod
    def available() -> bool:
        return shutil.which(COMMAND) is not None

    @staticmethod
    def folder() -> Path:
        location = QStandardPaths.StandardLocation.AppLocalDataLocation
        return Path(QStandardPaths.writableLocation(location)) / "backgrounds"

    def set_wallpaper(self, image: QImage) -> None:
        """Omarchy keeps pointing at the file, so it gets a copy of its own under a new name."""
        if self._process.state() != QProcess.ProcessState.NotRunning:
            return
        path = self.folder() / f"{datetime.now():%Y-%m-%d-%H%M%S}.png"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.finished.emit(str(error))
            return
        error = FileService.write_image(image, str(path))
        if error:
            self.finished.emit(error)
            return
        self._process.start(COMMAND, [str(path)])

    def _on_finished(self, code: int) -> None:
        output = bytes(self._process.readAllStandardError().data()).decode(errors="replace")
        self.finished.emit("" if code == 0 else output.strip() or f"{COMMAND} failed")

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.finished.emit(self._process.errorString())
