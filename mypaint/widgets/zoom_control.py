from bisect import bisect_right

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QToolButton, QWidget

from mypaint.widgets.icons import set_icon


class ZoomControl(QWidget):
    """Zoom level with a slider, at the end of the status bar."""

    zoom_picked = Signal(float)
    fit_requested = Signal()

    def __init__(self, levels: list[int], parent=None):
        super().__init__(parent)
        self._levels = levels
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(2)

        fit = self._button("fit", "Fit to window (Ctrl+9)")
        fit.clicked.connect(self.fit_requested)
        self.label = QLabel("100%")
        self.label.setMinimumWidth(self.label.fontMetrics().horizontalAdvance("3200%") + 8)
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        smaller = self._button("minus", "Zoom out (Ctrl+-)")
        smaller.clicked.connect(lambda: self.slider.setValue(self.slider.value() - 1))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, len(levels) - 1)
        self.slider.setPageStep(1)
        self.slider.setFixedWidth(110)
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.setAccessibleName("Zoom")
        self.slider.valueChanged.connect(lambda i: self.zoom_picked.emit(self._levels[i]))
        larger = self._button("add", "Zoom in (Ctrl++)")
        larger.clicked.connect(lambda: self.slider.setValue(self.slider.value() + 1))
        for widget in (fit, self.label, smaller, self.slider, larger):
            layout.addWidget(widget)

    def _button(self, icon: str, tip: str) -> QToolButton:
        button = QToolButton()
        button.setIconSize(QSize(14, 14))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolTip(tip)
        set_icon(button, icon)
        return button

    def show_zoom(self, zoom: float) -> None:
        self.label.setText(f"{round(zoom)}%")
        self.slider.blockSignals(True)
        self.slider.setValue(max(0, bisect_right(self._levels, zoom) - 1))
        self.slider.blockSignals(False)
