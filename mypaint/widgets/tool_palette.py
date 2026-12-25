from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPolygonF
from PySide6.QtWidgets import QGridLayout, QMenu, QToolButton, QWidget, QWidgetAction

from mypaint.services.theme_service import theme
from mypaint.widgets.icons import set_icon

# Two columns, in reading order. The last place is for the gallery.
TOOL_NAMES = [
    "select_rect",
    "select_freeform",
    "pencil",
    "brush",
    "eraser",
    "fill",
    "picker",
    "magnifier",
    "text",
    "line",
    "curve",
    "polygon",
    "rectangle",
    "rounded_rect",
    "ellipse",
]

GALLERY_NAMES = [
    "triangle",
    "right_triangle",
    "diamond",
    "pentagon",
    "hexagon",
    "arrow_right",
    "arrow_left",
    "arrow_up",
    "arrow_down",
    "star4",
    "star5",
    "star6",
    "callout",
    "callout_oval",
    "heart",
    "lightning",
]

TOOL_LABELS = {
    "select_rect": "Select",
    "select_freeform": "Free-form select",
    "pencil": "Pencil",
    "brush": "Brush",
    "eraser": "Eraser",
    "fill": "Fill with color",
    "picker": "Pick color",
    "magnifier": "Magnifier",
    "text": "Text",
    "line": "Line",
    "curve": "Curve",
    "polygon": "Polygon",
    "rectangle": "Rectangle",
    "rounded_rect": "Rounded rectangle",
    "ellipse": "Ellipse",
    "triangle": "Triangle",
    "right_triangle": "Right triangle",
    "diamond": "Diamond",
    "pentagon": "Pentagon",
    "hexagon": "Hexagon",
    "arrow_right": "Right arrow",
    "arrow_left": "Left arrow",
    "arrow_up": "Up arrow",
    "arrow_down": "Down arrow",
    "star4": "Four-point star",
    "star5": "Five-point star",
    "star6": "Six-point star",
    "callout": "Speech bubble",
    "callout_oval": "Oval speech bubble",
    "heart": "Heart",
    "lightning": "Lightning",
}

# Single key shortcuts, handled by the main window
TOOL_KEYS = {
    "select_rect": "S",
    "select_freeform": "W",
    "pencil": "P",
    "brush": "B",
    "eraser": "E",
    "fill": "F",
    "picker": "I",
    "magnifier": "Z",
    "text": "T",
    "line": "L",
    "curve": "C",
    "polygon": "G",
    "rectangle": "R",
    "rounded_rect": "U",
    "ellipse": "O",
    "arrow_right": "A",
}

# Shown in the status bar while the tool is active
_SHAPE_HINT = (
    "Drag to draw, Shift keeps it even. Then move or resize it, and click elsewhere to place it."
)
TOOL_HINTS = {
    "select_rect": "Drag around a part of the picture, then move, resize or copy it.",
    "select_freeform": "Draw around a part of the picture, then move, resize or copy it.",
    "pencil": "Drag to draw. Hold Shift for a straight line.",
    "brush": "Drag to paint. The right button paints with color 2.",
    "eraser": "Drag to erase to color 2.",
    "fill": "Click an area to fill it. The right button fills with color 2.",
    "picker": "Click a color in the picture to use it.",
    "magnifier": "Click to zoom in, right-click to zoom out.",
    "text": "Click or drag a box, then type. Click elsewhere to place it.",
    "line": "Drag a line. Shift snaps it to 45\xb0.",
    "curve": "Drag a line, then click twice to bend it. Enter finishes it early.",
    "polygon": "Click the corners. Double-click or Enter closes the shape.",
}

BUTTON_SIZE = 34
COLUMNS = 2
GALLERY_COLUMNS = 4


def tool_hint(tool_name: str) -> str:
    return TOOL_HINTS.get(tool_name, _SHAPE_HINT)


class ToolButton(QToolButton):
    def __init__(self, tool_name: str, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(BUTTON_SIZE, BUTTON_SIZE)
        self.setIconSize(QSize(20, 20))
        self.show_tool(tool_name)

    def show_tool(self, tool_name: str) -> None:
        set_icon(self, tool_name)
        label = TOOL_LABELS[tool_name]
        self.setAccessibleName(label)
        if tool_name in TOOL_KEYS:
            label += f" ({TOOL_KEYS[tool_name]})"
        self.setToolTip(label)


class GalleryButton(ToolButton):
    """The last used shape of the gallery, with a corner mark that says there are more."""

    def show_tool(self, tool_name: str) -> None:
        super().show_tool(tool_name)
        self.setToolTip("More shapes")

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme().on_accent if self.isChecked() else theme().text)
        x, y = self.width() - 4, self.height() - 4
        painter.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x - 5, y), QPointF(x, y - 5)]))


class ToolPalette(QWidget):
    tool_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._buttons: dict[str, ToolButton] = {}
        self._active_tool = "pencil"

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        for i, tool_name in enumerate(TOOL_NAMES):
            button = ToolButton(tool_name)
            button.clicked.connect(lambda checked, n=tool_name: self._select_tool(n))
            self._buttons[tool_name] = button
            layout.addWidget(button, i // COLUMNS, i % COLUMNS)

        self._gallery_button = GalleryButton(GALLERY_NAMES[0])
        self._gallery_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._gallery_button.setMenu(self._make_gallery())
        layout.addWidget(
            self._gallery_button, len(TOOL_NAMES) // COLUMNS, len(TOOL_NAMES) % COLUMNS
        )

        self._show_active()

    def _make_gallery(self) -> QMenu:
        menu = QMenu(self)
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setSpacing(2)
        for i, tool_name in enumerate(GALLERY_NAMES):
            button = ToolButton(tool_name)
            button.clicked.connect(lambda checked, n=tool_name: self._pick_from_gallery(n))
            self._buttons[tool_name] = button
            grid.addWidget(button, i // GALLERY_COLUMNS, i % GALLERY_COLUMNS)
        action = QWidgetAction(menu)
        action.setDefaultWidget(page)
        menu.addAction(action)
        # Clicking the button checks it, whether or not a shape is picked
        menu.aboutToHide.connect(self._show_active)
        return menu

    def _pick_from_gallery(self, tool_name: str) -> None:
        self._gallery_button.menu().hide()
        self._select_tool(tool_name)

    def _show_active(self) -> None:
        for name, button in self._buttons.items():
            button.setChecked(name == self._active_tool)
        self._gallery_button.setChecked(self._active_tool in GALLERY_NAMES)

    def _select_tool(self, tool_name: str) -> None:
        self._active_tool = tool_name
        if tool_name in GALLERY_NAMES:
            self._gallery_button.show_tool(tool_name)
        self._show_active()
        self.tool_selected.emit(tool_name)

    @property
    def active_tool(self) -> str:
        return self._active_tool

    def set_active_tool(self, tool_name: str) -> None:
        if tool_name in self._buttons:
            self._select_tool(tool_name)
