from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QVBoxLayout

TOOL_SIZES = [1, 2, 3, 4, 5, 8, 12, 16, 24, 32, 48, 64]


class SizeSelector(QFrame):
    size_changed = Signal(int)
    picked = Signal()  # chosen from the list, even if it is the same size again

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setToolTip("Size ([ and ] to change)")
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        layout.addWidget(QLabel("Size:"))

        self._combo = QComboBox()
        self._combo.addItems([str(s) for s in TOOL_SIZES])
        self._combo.currentIndexChanged.connect(
            lambda idx: self.size_changed.emit(TOOL_SIZES[idx])
        )
        self._combo.activated.connect(lambda: self.picked.emit())
        layout.addWidget(self._combo)
        layout.addStretch()

    def current_size(self) -> int:
        return TOOL_SIZES[self._combo.currentIndex()]

    def set_size(self, size: int) -> None:
        self._combo.setCurrentIndex(TOOL_SIZES.index(size))

    def step(self, direction: int) -> None:
        """Go to the next larger (1) or smaller (-1) size."""
        index = self._combo.currentIndex() + direction
        if 0 <= index < len(TOOL_SIZES):
            self._combo.setCurrentIndex(index)
