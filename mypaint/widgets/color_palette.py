from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QToolButton,
    QWidget,
)

from mypaint.services.theme_service import theme
from mypaint.widgets.icons import set_icon

# The colours of the Windows 7 to 11 versions, dark ones above light ones
DEFAULT_COLORS = [
    ("Black", "#000000"),
    ("Gray", "#7f7f7f"),
    ("Dark red", "#880015"),
    ("Red", "#ed1c24"),
    ("Orange", "#ff7f27"),
    ("Yellow", "#fff200"),
    ("Green", "#22b14c"),
    ("Turquoise", "#00a2e8"),
    ("Indigo", "#3f48cc"),
    ("Purple", "#a349a4"),
    ("White", "#ffffff"),
    ("Light gray", "#c3c3c3"),
    ("Brown", "#b97a57"),
    ("Rose", "#ffaec9"),
    ("Gold", "#ffc90e"),
    ("Light yellow", "#efe4b0"),
    ("Lime", "#b5e61d"),
    ("Light turquoise", "#99d9ea"),
    ("Blue-gray", "#7092be"),
    ("Lavender", "#c8bfe7"),
]

SWATCH_SIZE = 20
ROWS = 2
CUSTOM_COUNT = 10


class ColorSwatch(QWidget):
    clicked = Signal(QColor, Qt.MouseButton)

    def __init__(self, color: QColor | None = None, name: str = "", parent=None):
        super().__init__(parent)
        self.setFixedSize(SWATCH_SIZE, SWATCH_SIZE)
        self.set_color(color, name)

    def set_color(self, color: QColor | None, name: str = "") -> None:
        """None makes it an empty place for a colour still to come."""
        self._color = color
        if color is None:
            self.setToolTip("Colors you mix with Edit Colors appear here")
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setToolTip(f"{name} ({color.name()})" if name else color.name())
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(self.toolTip())
        self.update()

    def color(self) -> QColor | None:
        return self._color

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, theme().radius > 0)
        hovered = self._color is not None and self.underMouse()
        pen = QPen(theme().accent if hovered else theme().border, 2 if hovered else 1)
        if self._color is None:
            pen.setStyle(Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.setBrush(self._color or Qt.BrushStyle.NoBrush)
        inset = 1 if hovered else 0
        rect = QRect(inset, inset, self.width() - 1 - inset, self.height() - 1 - inset)
        painter.drawRoundedRect(rect, min(4, theme().radius), min(4, theme().radius))

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._color is not None:
            self.clicked.emit(self._color, event.button())


class CurrentColors(QWidget):
    """Color 1 in front of color 2, as they are used by the left and right mouse button."""

    edit_requested = Signal(int)

    SQUARE = 28
    FRONT = QRect(0, 0, SQUARE, SQUARE)
    BACK = QRect(15, 15, SQUARE, SQUARE)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(QSize(44, 44))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._colors = [QColor("black"), QColor("white")]
        self._describe()

    def set_color(self, number: int, color: QColor) -> None:
        self._colors[number - 1] = color
        self._describe()
        self.update()

    def _describe(self) -> None:
        self.setToolTip(
            f"Color 1, left button: {self._colors[0].name()}\n"
            f"Color 2, right button: {self._colors[1].name()}\n"
            "Click one to change it"
        )
        self.setAccessibleName(self.toolTip())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        for rect, color in ((self.BACK, self._colors[1]), (self.FRONT, self._colors[0])):
            # A gap in the bar's own colour, so that equal colours can be told apart
            painter.fillRect(rect.adjusted(-1, -1, 1, 1), theme().window)
            painter.fillRect(rect, theme().text)
            painter.fillRect(rect.adjusted(1, 1, -1, -1), color)

    def number_at(self, pos: QPoint) -> int | None:
        if self.FRONT.contains(pos):
            return 1
        return 2 if self.BACK.contains(pos) else None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        number = self.number_at(event.position().toPoint())
        if number:
            self.edit_requested.emit(number)


class ColorPalette(QWidget):
    color1_changed = Signal(QColor)
    color2_changed = Signal(QColor)
    custom_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color1 = QColor("black")
        self._color2 = QColor("white")
        self._custom: list[QColor] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(6)

        self._current = CurrentColors()
        self._current.edit_requested.connect(self.edit_color)
        layout.addWidget(self._current)

        self._swap_button = QToolButton()
        self._swap_button.setToolTip("Swap color 1 and color 2 (X)")
        self._swap_button.clicked.connect(self.swap)
        set_icon(self._swap_button, "swap")
        layout.addWidget(self._swap_button)
        layout.addSpacing(4)

        standard = [ColorSwatch(QColor(value), name) for name, value in DEFAULT_COLORS]
        layout.addWidget(self._group(standard))

        self._theme_swatches = [ColorSwatch() for _ in range(CUSTOM_COUNT)]
        self._theme_group = self._group(self._theme_swatches)
        layout.addWidget(self._theme_group)

        self._custom_swatches = [ColorSwatch() for _ in range(CUSTOM_COUNT)]
        self._custom_group = self._group(self._custom_swatches)
        layout.addWidget(self._custom_group)

        self._edit_button = QToolButton()
        self._edit_button.setText("Edit Colors\u2026")
        self._edit_button.setToolTip("Mix a new color 1")
        self._edit_button.clicked.connect(lambda: self.edit_color(1))
        layout.addWidget(self._edit_button)
        layout.addStretch()

        self._show_theme_colors()
        theme().changed.connect(self._show_theme_colors)

    def _group(self, swatches: list[ColorSwatch]) -> QWidget:
        group = QWidget()
        grid = QGridLayout(group)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setSpacing(3)
        columns = len(swatches) // ROWS
        for i, swatch in enumerate(swatches):
            swatch.clicked.connect(self._on_swatch_clicked)
            grid.addWidget(swatch, i // columns, i % columns)
        return group

    def _show_theme_colors(self) -> None:
        colors = theme().swatches()
        for i, swatch in enumerate(self._theme_swatches):
            name, color = colors[i] if i < len(colors) else ("", None)
            swatch.set_color(color, f"Theme {name}")
            swatch.setVisible(color is not None)
        self._fit()

    # --- Small windows -------------------------------------------------------------------

    def minimumSizeHint(self) -> QSize:
        # A tiled window can be narrow; the extra groups step aside for that
        return QSize(200, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Show as many groups as there is room for, the most useful first."""
        spacing = self.layout().spacing()
        always = [self._current, self._swap_button, self._edit_button]
        room = self.width() - sum(w.sizeHint().width() + spacing for w in always) - 24
        room -= len(DEFAULT_COLORS) // ROWS * (SWATCH_SIZE + 3) + spacing
        width = CUSTOM_COUNT // ROWS * (SWATCH_SIZE + 3) + 6 + spacing
        wanted = {self._custom_group: True, self._theme_group: bool(theme().swatches())}
        for group, useful in wanted.items():
            show = useful and room >= width
            if show:
                room -= width
            group.setVisible(show)

    # --- Colours -------------------------------------------------------------------------

    @property
    def color1(self) -> QColor:
        return self._color1

    @color1.setter
    def color1(self, color: QColor) -> None:
        if self._color1 != color:
            self._color1 = QColor(color)
            self._current.set_color(1, self._color1)
            self.color1_changed.emit(self._color1)

    @property
    def color2(self) -> QColor:
        return self._color2

    @color2.setter
    def color2(self, color: QColor) -> None:
        if self._color2 != color:
            self._color2 = QColor(color)
            self._current.set_color(2, self._color2)
            self.color2_changed.emit(self._color2)

    def swap(self) -> None:
        self.color1, self.color2 = self._color2, self._color1

    def custom_colors(self) -> list[QColor]:
        """The user's own colours, newest first."""
        return list(self._custom)

    def set_custom_colors(self, colors: list[QColor]) -> None:
        self._custom = colors[:CUSTOM_COUNT]
        for i, swatch in enumerate(self._custom_swatches):
            swatch.set_color(self._custom[i] if i < len(self._custom) else None)

    def _on_swatch_clicked(self, color: QColor, button: Qt.MouseButton) -> None:
        if button == Qt.MouseButton.LeftButton:
            self.color1 = color
        elif button == Qt.MouseButton.RightButton:
            self.color2 = color

    def edit_color(self, number: int = 1) -> None:
        current = self._color1 if number == 1 else self._color2
        color = QColorDialog.getColor(current, self.window(), f"Edit Color {number}")
        if not color.isValid():
            return
        if number == 1:
            self.color1 = color
        else:
            self.color2 = color
        self.set_custom_colors([color] + [c for c in self._custom if c != color])
        self.custom_changed.emit()
