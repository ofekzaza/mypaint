from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

# The picture grows without bound as this gets closer to 90 degrees
MAX_SKEW = 60
MAX_SIZE = 10000


class ResizeDialog(QDialog):
    def __init__(self, image_width: int, image_height: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resize and Skew")
        self.setWindowFlags(
            self.windowFlags() & ~Qt.WindowContextHelpButtonHint | Qt.WindowType.Dialog
        )
        self._original_width = image_width
        self._original_height = image_height
        self._max_size = max(MAX_SIZE, image_width, image_height)
        self._result = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        resize_group = QGroupBox("Resize")
        resize_layout = QVBoxLayout(resize_group)

        method_layout = QHBoxLayout()
        self._percentage_radio = QRadioButton("Percentage")
        self._pixels_radio = QRadioButton("Pixels")
        self._pixels_radio.setChecked(True)
        method_group = QButtonGroup(self)
        method_group.addButton(self._percentage_radio)
        method_group.addButton(self._pixels_radio)
        method_layout.addWidget(self._percentage_radio)
        method_layout.addWidget(self._pixels_radio)
        method_layout.addStretch()
        resize_layout.addLayout(method_layout)

        self._pixels_widget = QWidget()
        dims_layout = QHBoxLayout(self._pixels_widget)
        dims_layout.addWidget(QLabel("Horizontal:"))
        self._width_spin = QSpinBox()
        self._width_spin.setRange(1, self._max_size)
        self._width_spin.setValue(self._original_width)
        dims_layout.addWidget(self._width_spin)

        dims_layout.addWidget(QLabel("Vertical:"))
        self._height_spin = QSpinBox()
        self._height_spin.setRange(1, self._max_size)
        self._height_spin.setValue(self._original_height)
        dims_layout.addWidget(self._height_spin)
        resize_layout.addWidget(self._pixels_widget)

        self._aspect_ratio = QCheckBox("Maintain aspect ratio")
        self._aspect_ratio.setChecked(True)
        resize_layout.addWidget(self._aspect_ratio)

        self._percentage_width = QSpinBox()
        self._percentage_width.setRange(1, 500)
        self._percentage_width.setValue(100)
        self._percentage_width.setSuffix("%")
        self._percentage_height = QSpinBox()
        self._percentage_height.setRange(1, 500)
        self._percentage_height.setValue(100)
        self._percentage_height.setSuffix("%")

        pct_layout = QHBoxLayout()
        pct_layout.addWidget(QLabel("Horizontal:"))
        pct_layout.addWidget(self._percentage_width)
        pct_layout.addWidget(QLabel("Vertical:"))
        pct_layout.addWidget(self._percentage_height)
        pct_layout.addStretch()

        self._percentage_widget = QWidget()
        self._percentage_widget.setLayout(pct_layout)
        self._percentage_widget.setVisible(False)
        resize_layout.addWidget(self._percentage_widget)

        layout.addWidget(resize_group)

        skew_group = QGroupBox("Skew (Degrees)")
        skew_layout = QHBoxLayout(skew_group)

        skew_layout.addWidget(QLabel("Horizontal:"))
        self._skew_horizontal = QSlider(Qt.Orientation.Horizontal)
        self._skew_horizontal.setRange(-MAX_SKEW, MAX_SKEW)
        self._skew_horizontal.setValue(0)
        self._skew_horizontal.setTickPosition(QSlider.TickPosition.TicksBelow)
        skew_layout.addWidget(self._skew_horizontal)
        self._skew_h_label = QLabel("0°")
        skew_layout.addWidget(self._skew_h_label)

        skew_layout.addWidget(QLabel("Vertical:"))
        self._skew_vertical = QSlider(Qt.Orientation.Horizontal)
        self._skew_vertical.setRange(-MAX_SKEW, MAX_SKEW)
        self._skew_vertical.setValue(0)
        self._skew_vertical.setTickPosition(QSlider.TickPosition.TicksBelow)
        skew_layout.addWidget(self._skew_vertical)
        self._skew_v_label = QLabel("0°")
        skew_layout.addWidget(self._skew_v_label)

        layout.addWidget(skew_group)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._percentage_radio.toggled.connect(self._on_method_changed)
        self._aspect_ratio.toggled.connect(self._on_aspect_toggled)
        self._width_spin.valueChanged.connect(self._on_width_changed)
        self._height_spin.valueChanged.connect(self._on_height_changed)
        self._skew_horizontal.valueChanged.connect(lambda v: self._skew_h_label.setText(f"{v}°"))
        self._skew_vertical.valueChanged.connect(lambda v: self._skew_v_label.setText(f"{v}°"))

        self._percentage_width.valueChanged.connect(self._on_pct_width_changed)
        self._percentage_height.valueChanged.connect(self._on_pct_height_changed)

    @staticmethod
    def _set_silently(spin: QSpinBox, value: float) -> None:
        spin.blockSignals(True)
        spin.setValue(max(1, round(value)))
        spin.blockSignals(False)

    # The pixel fields always hold the size to use; percentages are only a way to enter it.

    def _set_size(self, width: float, height: float) -> bool:
        """Put a size in the pixel fields. False if it had to be made smaller to be allowed."""
        fits = width <= self._max_size and height <= self._max_size
        if not fits and self._aspect_ratio.isChecked():
            shrink = self._max_size / max(width, height)
            width, height = width * shrink, height * shrink
        self._set_silently(self._width_spin, width)
        self._set_silently(self._height_spin, height)
        return fits

    def _show_percentages(self) -> None:
        self._set_silently(
            self._percentage_width, 100 * self._width_spin.value() / self._original_width
        )
        self._set_silently(
            self._percentage_height, 100 * self._height_spin.value() / self._original_height
        )

    def _on_method_changed(self, percentage: bool) -> None:
        if percentage:
            self._show_percentages()
        self._percentage_widget.setVisible(percentage)
        self._pixels_widget.setVisible(not percentage)

    def _on_aspect_toggled(self, checked: bool) -> None:
        if checked:
            self._on_width_changed(self._width_spin.value())
            self._show_percentages()

    def _on_width_changed(self, value: int) -> None:
        if self._aspect_ratio.isChecked():
            self._set_size(value, value * self._original_height / self._original_width)

    def _on_height_changed(self, value: int) -> None:
        if self._aspect_ratio.isChecked():
            self._set_size(value * self._original_width / self._original_height, value)

    def _on_pct_width_changed(self, value: int) -> None:
        if self._aspect_ratio.isChecked():
            self._set_silently(self._percentage_height, value)
        self._on_percentage_changed()

    def _on_pct_height_changed(self, value: int) -> None:
        if self._aspect_ratio.isChecked():
            self._set_silently(self._percentage_width, value)
        self._on_percentage_changed()

    def _on_percentage_changed(self) -> None:
        fits = self._set_size(
            self._original_width * self._percentage_width.value() / 100,
            self._original_height * self._percentage_height.value() / 100,
        )
        if not fits:
            self._show_percentages()

    def _accept(self) -> None:
        skew_h = self._skew_horizontal.value()
        skew_v = self._skew_vertical.value()
        self._result = {
            "width": self._width_spin.value(),
            "height": self._height_spin.value(),
            "skew_h": skew_h,
            "skew_v": skew_v,
        }
        self.accept()

    def result_data(self) -> dict | None:
        return self._result
