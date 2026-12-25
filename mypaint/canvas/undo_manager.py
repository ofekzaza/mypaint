from PySide6.QtGui import QImage

DEFAULT_MAX_BYTES = 512 * 1024 * 1024
MIN_STATES = 5


class UndoManager:
    """Snapshot based undo history.

    `push_state` must be called with the image as it was *before* a change. Every distinct
    image state has a revision id, which is what makes "is this the version on disk?" reliable
    across undo, redo and new edits made after an undo.
    """

    def __init__(self, max_bytes: int = DEFAULT_MAX_BYTES):
        self._undo_stack: list[tuple[QImage, int]] = []
        self._redo_stack: list[tuple[QImage, int]] = []
        self._max_bytes = max_bytes
        self._last_revision = 0
        self._revision = 0
        self._saved_revision = 0

    def push_state(self, image: QImage) -> None:
        self._undo_stack.append((image.copy(), self._revision))
        self._redo_stack.clear()
        self._last_revision += 1
        self._revision = self._last_revision
        self._trim()

    def revision(self) -> int:
        """Changes with every edit, and comes back with undo and redo."""
        return self._revision

    def _trim(self) -> None:
        total = sum(image.sizeInBytes() for image, _ in self._undo_stack)
        while total > self._max_bytes and len(self._undo_stack) > MIN_STATES:
            total -= self._undo_stack.pop(0)[0].sizeInBytes()

    def undo(self, current_image: QImage) -> QImage | None:
        if not self._undo_stack:
            return None
        self._redo_stack.append((current_image.copy(), self._revision))
        image, self._revision = self._undo_stack.pop()
        return image

    def redo(self, current_image: QImage) -> QImage | None:
        if not self._redo_stack:
            return None
        self._undo_stack.append((current_image.copy(), self._revision))
        image, self._revision = self._redo_stack.pop()
        return image

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def clear(self) -> None:
        """Forget all history and treat the current image as saved."""
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._last_revision += 1
        self._revision = self._last_revision
        self._saved_revision = self._revision

    def mark_saved(self) -> None:
        self._saved_revision = self._revision

    def mark_unsaved(self) -> None:
        """No version of this picture is on disk."""
        self._saved_revision = -1

    def is_dirty(self) -> bool:
        return self._revision != self._saved_revision
