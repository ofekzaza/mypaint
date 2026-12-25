import json
import math
import os

from PySide6.QtCore import QEvent, QPointF, QSettings, QSize, QStandardPaths, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontInfo,
    QImage,
    QKeyEvent,
    QKeySequence,
    QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFontComboBox,
    QGridLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSpinBox,
    QToolBar,
    QToolButton,
    QWidget,
)

import mypaint
from mypaint.canvas.canvas_widget import ZOOM_LEVELS, CanvasWidget
from mypaint.dialogs.properties_dialog import PropertiesDialog
from mypaint.dialogs.resize_dialog import ResizeDialog
from mypaint.dialogs.shortcuts_dialog import ShortcutsDialog
from mypaint.services.clipboard_service import ClipboardService
from mypaint.services.file_service import FileService, can_save, flattened
from mypaint.services.wallpaper_service import WallpaperService
from mypaint.tools.brush_tool import (
    BRUSH_AIRBRUSH,
    BRUSH_CALLIGRAPHY,
    BRUSH_MARKER,
    BRUSH_ROUND,
    BrushTool,
)
from mypaint.tools.color_picker_tool import ColorPickerTool
from mypaint.tools.eraser_tool import EraserTool
from mypaint.tools.fill_tool import FillTool
from mypaint.tools.magnifier_tool import MagnifierTool
from mypaint.tools.pencil_tool import PencilTool
from mypaint.tools.selection_tool import SelectionTool
from mypaint.tools.shape_tools import (
    FILL_BOTH,
    FILL_FILL,
    FILL_OUTLINE,
    STROKE_DASHED,
    STROKE_DOTTED,
    STROKE_SOLID,
    CurveTool,
    EllipseTool,
    GalleryTool,
    LineTool,
    PolygonTool,
    RectangleTool,
    RoundedRectTool,
)
from mypaint.tools.text_tool import TextTool
from mypaint.widgets.color_palette import ColorPalette
from mypaint.widgets.elided_label import ElidedLabel
from mypaint.widgets.icons import make_icon, set_icon
from mypaint.widgets.rulers import HRuler, VRuler
from mypaint.widgets.size_selector import TOOL_SIZES, SizeSelector
from mypaint.widgets.thumbnail_window import ThumbnailWindow
from mypaint.widgets.tool_palette import GALLERY_NAMES, TOOL_KEYS, ToolPalette, tool_hint
from mypaint.widgets.zoom_control import ZoomControl

SHAPE_TOOLS = {
    "line",
    "curve",
    "rectangle",
    "ellipse",
    "rounded_rect",
    "polygon",
    *GALLERY_NAMES,
}
FILLED_TOOLS = SHAPE_TOOLS - {"line", "curve"}
SIZE_TOOLS = {"pencil", "brush", "eraser"} | SHAPE_TOOLS
SELECT_TOOLS = {"select_rect", "select_freeform"}
SMOOTH_TOOLS = {"brush"} | SHAPE_TOOLS

BRUSHES = [
    ("Brush", BRUSH_ROUND, "brush"),
    ("Calligraphy", BRUSH_CALLIGRAPHY, "calligraphy"),
    ("Marker", BRUSH_MARKER, "marker"),
    ("Airbrush", BRUSH_AIRBRUSH, "airbrush"),
]
FILL_MODES = [("Outline", FILL_OUTLINE), ("Fill", FILL_FILL), ("Outline + Fill", FILL_BOTH)]
STROKE_STYLES = [("Solid", STROKE_SOLID), ("Dashed", STROKE_DASHED), ("Dotted", STROKE_DOTTED)]

MAX_RECENT_FILES = 8
MESSAGE_TIME = 4000  # milliseconds

# XKB key codes, the same on Wayland and X11
QWERTY_SCAN_CODES = {
    code: letter
    for first, row in ((24, "QWERTYUIOP"), (38, "ASDFGHJKL"), (52, "ZXCVBNM"))
    for code, letter in enumerate(row, first)
}


def _inverted(image: QImage) -> QImage:
    result = image.copy()
    result.invertPixels(QImage.InvertMode.InvertRgb)
    return result


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("mypaint")
        self.resize(1280, 800)

        self._file_service = FileService()
        self._clipboard_service = ClipboardService()
        self._wallpaper_service = WallpaperService(self)
        self._wallpaper_service.finished.connect(self._on_wallpaper_set)

        recent = QSettings().value("recentFiles", [])
        # QSettings returns a one-item list as a plain string
        self._recent_files: list[str] = [recent] if isinstance(recent, str) else list(recent or [])
        self._canvas_only = False  # F11: full screen without menu, status and tool bars
        self._hidden_bars: list[QWidget] = []

        # Every tool remembers its own size; all shapes share one
        self._tool_sizes = {"pencil": 1, "brush": 5, "eraser": 16, "shapes": 2}

        self._thumbnail_window: ThumbnailWindow | None = None
        self._message_timer = QTimer(self, singleShot=True, interval=MESSAGE_TIME)
        self._message_timer.timeout.connect(self._show_hint)

        self._setup_canvas()
        self._setup_tools()
        self._setup_widgets()
        self._setup_menus()
        self._setup_bars()
        self._setup_statusbar()

        self.canvas.status_coords.connect(self._update_status)
        self.canvas.image_changed.connect(self._on_image_changed)
        self.canvas.view_changed.connect(self._on_view_changed)
        self.canvas.mouse_moved.connect(self._on_mouse_moved)
        self.canvas.file_dropped.connect(self._on_file_dropped)
        self._restore_options()
        self._on_tool_selected(self._tool_palette.active_tool)
        self._on_zoom_changed(self.canvas.zoom_level())
        self._on_image_changed()

    # --- Setting up ----------------------------------------------------------------------

    def _setup_canvas(self) -> None:
        self.canvas = CanvasWidget()
        self.canvas.color1_changed.connect(self._on_color1_changed)
        self.canvas.color2_changed.connect(self._on_color2_changed)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)

        self._h_ruler = HRuler()
        self._v_ruler = VRuler()

        layout = QGridLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._h_ruler, 0, 1)
        layout.addWidget(self._v_ruler, 1, 0)
        layout.addWidget(self.canvas, 1, 1)
        self._h_ruler.setVisible(False)
        self._v_ruler.setVisible(False)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

    def _setup_tools(self) -> None:
        canvas = self.canvas
        self._brush_tool = BrushTool(canvas)
        self._fill_tool = FillTool(canvas)
        self._text_tool = TextTool(canvas)
        self._select_rect_tool = SelectionTool(canvas, SelectionTool.MODE_RECT)
        self._select_free_tool = SelectionTool(canvas, SelectionTool.MODE_FREEFORM)
        tools = {
            "pencil": PencilTool(canvas),
            "brush": self._brush_tool,
            "eraser": EraserTool(canvas),
            "fill": self._fill_tool,
            "picker": ColorPickerTool(canvas),
            "magnifier": MagnifierTool(canvas),
            "select_rect": self._select_rect_tool,
            "select_freeform": self._select_free_tool,
            "text": self._text_tool,
            "line": LineTool(canvas),
            "curve": CurveTool(canvas),
            "rectangle": RectangleTool(canvas),
            "ellipse": EllipseTool(canvas),
            "rounded_rect": RoundedRectTool(canvas),
            "polygon": PolygonTool(canvas),
            **{name: GalleryTool(canvas, name) for name in GALLERY_NAMES},
        }
        for name, tool in tools.items():
            canvas.register_tool(name, tool)
        canvas.set_active_tool("pencil")

    def _combo(self, items: list[str], tip: str, on_change) -> QComboBox:
        combo = QComboBox()
        combo.addItems(items)
        combo.setToolTip(tip)
        combo.setAccessibleName(tip)
        combo.currentIndexChanged.connect(on_change)
        combo.activated.connect(lambda: self.canvas.setFocus())
        return combo

    def _setup_widgets(self) -> None:
        self._tool_palette = ToolPalette()
        self._tool_palette.tool_selected.connect(self._on_tool_selected)

        self._color_palette = ColorPalette()
        self._color_palette.color1_changed.connect(lambda c: setattr(self.canvas, "color1", c))
        self._color_palette.color2_changed.connect(lambda c: setattr(self.canvas, "color2", c))
        self._color_palette.custom_changed.connect(self._save_options)

        self._size_selector = SizeSelector()
        self._size_selector.size_changed.connect(self._on_size_changed)
        self._size_selector.picked.connect(self.canvas.setFocus)

        self._brush_combo = self._combo(
            [name for name, _, _ in BRUSHES], "Kind of brush", self._on_brush_changed
        )
        self._draw_brush_icons()
        self._fill_mode_combo = self._combo(
            [name for name, _ in FILL_MODES],
            "Outline in color 1, fill in color 2",
            self._apply_shape_options,
        )
        self._stroke_style_combo = self._combo(
            [name for name, _ in STROKE_STYLES], "Outline style", self._apply_shape_options
        )

        self._smooth_check = QCheckBox("Smooth edges")
        self._smooth_check.setChecked(True)
        self._smooth_check.setToolTip("Soften the edges of brush strokes and shapes")
        self._smooth_check.toggled.connect(self._apply_shape_options)

        self._tolerance_spin = QSpinBox()
        self._tolerance_spin.setRange(0, 100)
        self._tolerance_spin.setSuffix("%")
        self._tolerance_spin.setPrefix("Tolerance ")
        self._tolerance_spin.setKeyboardTracking(False)
        self._tolerance_spin.setToolTip("How different a color may be and still get filled")
        self._tolerance_spin.valueChanged.connect(self._on_tolerance_changed)
        self._tolerance_spin.setValue(10)

        self._transparent_select_check = QCheckBox("Transparent")
        self._transparent_select_check.setToolTip("Leave out color 2 when moving a selection")
        self._transparent_select_check.toggled.connect(self._on_transparent_select_toggled)

        self._setup_text_widgets()

    def _setup_text_widgets(self) -> None:
        self._text_font_combo = QFontComboBox()
        self._text_font_combo.setEditable(False)
        self._text_font_combo.setFixedWidth(180)
        self._text_font_combo.setToolTip("Font")
        self._text_font_combo.setAccessibleName("Font")
        self._text_font_combo.setCurrentFont(QFont(QFontInfo(self._text_tool.font()).family()))
        self._text_font_combo.currentFontChanged.connect(self._on_text_font_changed)
        self._text_font_combo.activated.connect(lambda: self.canvas.setFocus())

        self._text_size_spin = QSpinBox()
        self._text_size_spin.setRange(1, 400)
        self._text_size_spin.setValue(self._text_tool.font().pointSize())
        self._text_size_spin.setToolTip("Font size")
        self._text_size_spin.setAccessibleName("Font size")
        # Otherwise typing "24" already applies (and moves the focus to the canvas) at "2"
        self._text_size_spin.setKeyboardTracking(False)
        self._text_size_spin.valueChanged.connect(self._on_text_font_changed)

        def style_button(name: str, tip: str, apply) -> QToolButton:
            button = QToolButton()
            button.setCheckable(True)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.toggled.connect(apply)
            set_icon(button, name)
            return button

        tool = self._text_tool
        self._text_bold_btn = style_button("bold", "Bold (Ctrl+B)", tool.set_bold)
        self._text_italic_btn = style_button("italic", "Italic (Ctrl+I)", tool.set_italic)
        self._text_underline_btn = style_button(
            "underline", "Underline (Ctrl+U)", tool.set_underline
        )
        self._text_strikeout_btn = style_button("strikeout", "Strikethrough", tool.set_strikeout)

        self._text_bg_check = QCheckBox("Transparent")
        self._text_bg_check.setToolTip("Turn off to put color 2 behind the text")
        self._text_bg_check.setChecked(True)
        self._text_bg_check.toggled.connect(self._on_text_bg_mode)

    def _setup_menus(self) -> None:
        menubar = self.menuBar()

        menu = self._file_menu = menubar.addMenu("&File")
        self._new_action = self._add_action(menu, "&New", "Ctrl+N", self._file_new, "new")
        self._open_action = self._add_action(menu, "&Open...", "Ctrl+O", self._file_open, "open")
        self._recent_menu = menu.addMenu("Recent &Files")
        self._update_recent_menu()
        menu.addSeparator()
        self._save_action = self._add_action(menu, "&Save", "Ctrl+S", self._file_save, "save")
        self._add_action(menu, "Save &As...", ["Ctrl+Shift+S", "F12"], self._file_save_as)
        menu.addSeparator()
        if WallpaperService.available():
            self._add_action(menu, "Set as Desktop &Background", None, self._set_wallpaper)
            menu.addSeparator()
        self._add_action(menu, "&Quit", "Ctrl+Q", self.close)

        menu = self._edit_menu = menubar.addMenu("&Edit")
        self._undo_action = self._add_action(menu, "&Undo", "Ctrl+Z", self._edit_undo, "undo")
        self._redo_action = self._add_action(
            menu, "&Redo", ["Ctrl+Y", "Ctrl+Shift+Z"], self._edit_redo, "redo"
        )
        menu.addSeparator()
        self._cut_action = self._add_action(menu, "Cu&t", "Ctrl+X", self._edit_cut)
        self._add_action(menu, "&Copy", "Ctrl+C", self._edit_copy)
        self._add_action(menu, "&Paste", "Ctrl+V", self._edit_paste)
        self._add_action(menu, "Paste &From File...", None, self._edit_paste_from_file)
        menu.addSeparator()
        self._add_action(menu, "Select &All", "Ctrl+A", self._edit_select_all)
        self._add_action(menu, "&Invert Selection", None, self._edit_invert_selection)
        self._delete_action = self._add_action(menu, "&Delete", "Delete", self._edit_delete)

        menu = self._view_menu = menubar.addMenu("&View")
        self._add_action(menu, "Zoom &In", ["Ctrl++", "Ctrl+=", "Ctrl+PgUp"], self.canvas.zoom_in)
        self._add_action(menu, "Zoom &Out", ["Ctrl+-", "Ctrl+PgDown"], self.canvas.zoom_out)
        self._add_action(menu, "Actual &Pixels", "Ctrl+0", self.canvas.actual_pixels)
        self._add_action(menu, "Fit to &Window", "Ctrl+9", self.canvas.fit_to_window)
        menu.addSeparator()
        self._rulers_action = self._add_toggle(menu, "&Rulers", "Ctrl+R", self._show_rulers)
        self._grid_action = self._add_toggle(
            menu, "Pixel &Grid From 800%", "Ctrl+G", self.canvas.set_grid_visible
        )
        self._grid_action.setChecked(True)
        self._thumbnail_action = self._add_toggle(menu, "&Thumbnail", None, self._show_thumbnail)
        self._bars_menu = menu.addMenu("Tool&bars")
        menu.addSeparator()
        self._add_action(menu, "&Full Screen", "F11", self._toggle_fullscreen)

        menu = self._image_menu = menubar.addMenu("&Image")
        self._crop_action = self._add_action(
            menu, "&Crop to Selection", "Ctrl+Shift+X", self._image_crop, "crop"
        )
        self._resize_action = self._add_action(
            menu, "&Resize and Skew...", "Ctrl+W", self._image_resize, "resize"
        )
        menu.addSeparator()
        self._rotate_actions = [
            self._add_action(menu, "Rotate Ri&ght 90\xb0", None, self._image_rotate_cw),
            self._add_action(menu, "Rotate &Left 90\xb0", None, self._image_rotate_ccw),
            self._add_action(menu, "Rotate &180\xb0", None, self._image_rotate_180),
        ]
        menu.addSeparator()
        self._flip_actions = [
            self._add_action(menu, "Flip &Horizontal", None, self._image_flip_h),
            self._add_action(menu, "Flip &Vertical", None, self._image_flip_v),
        ]
        menu.addSeparator()
        self._add_action(menu, "&Invert Colors", "Ctrl+Shift+I", self._image_invert)
        self._add_action(menu, "&Properties...", "Ctrl+E", self._image_properties)

        menu = self._colors_menu = menubar.addMenu("&Colors")
        self._add_action(menu, "Edit Color &1...", None, lambda: self._color_palette.edit_color(1))
        self._add_action(menu, "Edit Color &2...", None, lambda: self._color_palette.edit_color(2))
        self._add_action(menu, "&Swap Colors (X)", None, self._swap_colors)

        menu = self._help_menu = menubar.addMenu("&Help")
        self._add_action(menu, "&Keyboard Shortcuts", ["F1", "Ctrl+?"], self._show_shortcuts)
        self._add_action(menu, "&About mypaint", None, self._show_about)

        # Only while typing, so they are not in a menu
        self._text_actions = []
        for key, button in (
            ("Ctrl+B", self._text_bold_btn),
            ("Ctrl+I", self._text_italic_btn),
            ("Ctrl+U", self._text_underline_btn),
        ):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(button.toggle)
            self.addAction(action)
            self._text_actions.append(action)

    def _add_action(
        self,
        menu: QMenu,
        text: str,
        shortcut: str | list[str] | None,
        callback=None,
        icon: str | None = None,
    ) -> QAction:
        action = QAction(text, self)
        name = text.replace("&", "").rstrip(".")
        if shortcut:
            shortcuts = [shortcut] if isinstance(shortcut, str) else shortcut
            action.setShortcuts([QKeySequence(s) for s in shortcuts])
            name += f" ({shortcuts[0]})"
        action.setToolTip(name)
        if icon:
            set_icon(action, icon)
            action.setIconVisibleInMenu(False)
        if callback:
            action.triggered.connect(lambda: callback())
        menu.addAction(action)
        # Shortcuts that only live in the menu bar stop working while it is hidden (full screen)
        self.addAction(action)
        return action

    def _add_toggle(self, menu: QMenu, text: str, shortcut: str | None, callback) -> QAction:
        action = self._add_action(menu, text, shortcut)
        action.setCheckable(True)
        action.toggled.connect(callback)
        return action

    def _new_bar(self, name: str, title: str, area: Qt.ToolBarArea) -> QToolBar:
        bar = QToolBar(title)
        bar.setObjectName(name)
        bar.setMovable(False)
        bar.setIconSize(QSize(18, 18))
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(area, bar)
        self._bars_menu.addAction(bar.toggleViewAction())
        return bar

    def _menu_button(self, icon: str, tip: str, actions: list[QAction]) -> QToolButton:
        button = QToolButton()
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        menu.addActions(actions)
        button.setMenu(menu)
        set_icon(button, icon)
        return button

    def _setup_bars(self) -> None:
        area = Qt.ToolBarArea
        # The top and bottom bars run along the whole window, the tools between them
        bar = self._options_bar = self._new_bar("options_bar", "Options", area.TopToolBarArea)
        bar.addActions([self._new_action, self._open_action, self._save_action])
        bar.addSeparator()
        bar.addActions([self._undo_action, self._redo_action])
        bar.addSeparator()

        # What the active tool can be set to. Shown and hidden by _show_options().
        text = {"text"}
        self._options = [
            (bar.addWidget(widget), tools)
            for widget, tools in (
                (self._size_selector, SIZE_TOOLS),
                (self._brush_combo, {"brush"}),
                (self._fill_mode_combo, FILLED_TOOLS),
                (self._stroke_style_combo, SHAPE_TOOLS),
                (self._smooth_check, SMOOTH_TOOLS),
                (self._tolerance_spin, {"fill"}),
                (self._transparent_select_check, SELECT_TOOLS),
                (self._text_font_combo, text),
                (self._text_size_spin, text),
                (self._text_bold_btn, text),
                (self._text_italic_btn, text),
                (self._text_underline_btn, text),
                (self._text_strikeout_btn, text),
                (self._text_bg_check, text),
            )
        ]
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(space)
        bar.addSeparator()
        bar.addActions([self._crop_action, self._resize_action])
        bar.addWidget(self._menu_button("rotate", "Rotate", self._rotate_actions))
        bar.addWidget(self._menu_button("flip", "Flip", self._flip_actions))
        # The same for every tool, so that the picture stays put when switching
        bar.setFixedHeight(self._text_font_combo.sizeHint().height() + 12)

        bar = self._colors_bar = self._new_bar("colors_bar", "Colors", area.BottomToolBarArea)
        self._color_palette.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        bar.addWidget(self._color_palette)

        bar = self._tools_bar = self._new_bar("tools_bar", "Tools", area.LeftToolBarArea)
        bar.addWidget(self._tool_palette)

    def _setup_statusbar(self) -> None:
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self._coords_label = QLabel()
        self._coords_label.setMinimumWidth(
            self._coords_label.fontMetrics().horizontalAdvance("88888, 88888") + 12
        )
        self._selection_label = QLabel()
        self._hint_label = ElidedLabel()
        self._size_label = QLabel()
        self._zoom_control = ZoomControl(ZOOM_LEVELS)
        self._zoom_control.zoom_picked.connect(self.canvas.set_zoom)
        self._zoom_control.fit_requested.connect(self.canvas.fit_to_window)
        self._zoom_label = self._zoom_control.label
        sb.addWidget(self._coords_label)
        sb.addWidget(self._selection_label)
        sb.addWidget(self._hint_label, 1)
        sb.addPermanentWidget(self._size_label)
        sb.addPermanentWidget(self._zoom_control)

    # --- Remembered options --------------------------------------------------------------

    def _save_options(self) -> None:
        font = self._text_tool.font()
        options = {
            "sizes": self._tool_sizes,
            "brush": self._brush_combo.currentIndex(),
            "fill_mode": self._fill_mode_combo.currentIndex(),
            "stroke_style": self._stroke_style_combo.currentIndex(),
            "smooth": self._smooth_check.isChecked(),
            "tolerance": self._tolerance_spin.value(),
            "font": font.family(),
            "font_size": font.pointSize(),
            "rulers": self._rulers_action.isChecked(),
            "grid": self._grid_action.isChecked(),
            "custom_colors": [c.name() for c in self._color_palette.custom_colors()],
        }
        if not self.isFullScreen() and not self.isMaximized():
            options["window"] = [self.width(), self.height()]
        QSettings().setValue("options", json.dumps(options))

    def _restore_options(self) -> None:
        """Bring back the options of last time. Anything missing or damaged is skipped."""
        try:
            saved = json.loads(QSettings().value("options", "{}"))
        except (TypeError, ValueError):
            return
        if not isinstance(saved, dict):
            return

        def restore(key: str, apply) -> None:
            if key in saved:
                try:
                    apply(saved[key])
                except (TypeError, ValueError, LookupError, AttributeError, OverflowError):
                    pass

        def sizes(values: dict) -> None:
            for tool, size in values.items():
                if tool in self._tool_sizes and size in TOOL_SIZES:
                    self._tool_sizes[tool] = size

        def index(combo: QComboBox):
            return lambda i: combo.setCurrentIndex(i) if 0 <= i < combo.count() else None

        def colors(names: list) -> None:
            self._color_palette.set_custom_colors([QColor(n) for n in names if QColor(n).isValid()])

        restore("sizes", sizes)
        restore("brush", index(self._brush_combo))
        restore("fill_mode", index(self._fill_mode_combo))
        restore("stroke_style", index(self._stroke_style_combo))
        restore("smooth", self._smooth_check.setChecked)
        restore("tolerance", self._tolerance_spin.setValue)
        restore("font", lambda name: self._text_font_combo.setCurrentFont(QFont(str(name))))
        restore("font_size", self._text_size_spin.setValue)
        restore("rulers", self._rulers_action.setChecked)
        restore("grid", self._grid_action.setChecked)
        restore("custom_colors", colors)
        restore("window", lambda size: self.resize(max(320, size[0]), max(240, size[1])))

    # --- Tools and their options ---------------------------------------------------------

    def _select_tool(self, tool_name: str) -> None:
        self._tool_palette.set_active_tool(tool_name)

    @staticmethod
    def _size_key(tool_name: str) -> str:
        return "shapes" if tool_name in SHAPE_TOOLS else tool_name

    def _on_tool_selected(self, tool_name: str) -> None:
        self.canvas.set_active_tool(tool_name)
        for action, tools in self._options:
            action.setVisible(tool_name in tools)
        for action in self._text_actions:
            action.setEnabled(tool_name == "text")

        # Hand the current settings to the newly selected tool
        if tool_name in SIZE_TOOLS:
            size = self._tool_sizes[self._size_key(tool_name)]
            self._size_selector.set_size(size)
            self.canvas.active_tool().set_size(size)
        self._apply_shape_options()
        self._show_hint()
        self._update_actions()
        self.canvas.setFocus()

    def _apply_shape_options(self) -> None:
        tool_name, tool = self._tool_palette.active_tool, self.canvas.active_tool()
        if tool_name in SHAPE_TOOLS:
            tool.set_fill_mode(FILL_MODES[self._fill_mode_combo.currentIndex()][1])
            tool.set_stroke_style(STROKE_STYLES[self._stroke_style_combo.currentIndex()][1])
        if tool_name in SMOOTH_TOOLS:
            tool.set_smooth(self._smooth_check.isChecked())
        self.canvas.setFocus()

    def _on_size_changed(self, size: int) -> None:
        tool_name = self._tool_palette.active_tool
        if tool_name in SIZE_TOOLS:
            self._tool_sizes[self._size_key(tool_name)] = size
            self.canvas.active_tool().set_size(size)
        self.canvas.setFocus()

    def _draw_brush_icons(self) -> None:
        for index, (_, _, icon) in enumerate(BRUSHES):
            self._brush_combo.setItemIcon(index, make_icon(icon))

    def _on_brush_changed(self, index: int) -> None:
        self._brush_tool.set_brush_type(BRUSHES[index][1])
        self.canvas.setFocus()

    def _on_tolerance_changed(self, percent: int) -> None:
        self._fill_tool.set_tolerance(percent)
        self.canvas.setFocus()

    def _on_text_font_changed(self) -> None:
        font = QFont(self._text_font_combo.currentFont().family(), self._text_size_spin.value())
        self._text_tool.set_font(font)
        self.canvas.setFocus()

    def _on_transparent_select_toggled(self, checked: bool) -> None:
        self._select_rect_tool.set_transparent(checked)
        self._select_free_tool.set_transparent(checked)
        self.canvas.setFocus()

    def _on_text_bg_mode(self, checked: bool) -> None:
        self._text_tool.set_background_mode("transparent" if checked else "opaque")
        self.canvas.setFocus()

    def _on_color1_changed(self, color: QColor) -> None:
        self._color_palette.color1 = color

    def _on_color2_changed(self, color: QColor) -> None:
        self._color_palette.color2 = color

    def _swap_colors(self) -> None:
        self._color_palette.swap()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Single key shortcuts. Only reached when the canvas and its tool did not use the key."""
        if event.text() == "?":
            self._show_shortcuts()
            return
        if event.modifiers() == Qt.KeyboardModifier.NoModifier:
            if event.key() == Qt.Key.Key_BracketLeft:
                self._size_selector.step(-1)
                return
            if event.key() == Qt.Key.Key_BracketRight:
                self._size_selector.step(1)
                return
            typed = event.text().upper()
            if not typed.isascii():
                # Hebrew, Cyrillic...: go by where the key is on a QWERTY keyboard
                typed = QWERTY_SCAN_CODES.get(event.nativeScanCode(), "")
            if typed == "X":
                self._swap_colors()
                return
            for tool_name, key in TOOL_KEYS.items():
                if typed == key:
                    self._select_tool(tool_name)
                    return
        super().keyPressEvent(event)

    # --- Keeping the window up to date ---------------------------------------------------

    def _show_hint(self) -> None:
        self._message_timer.stop()
        self._hint_label.set_text(tool_hint(self._tool_palette.active_tool))

    def _show_message(self, text: str) -> None:
        """Tell something in passing, in the place of the tool's hint."""
        self._hint_label.set_text(text)
        self._message_timer.start()

    def _update_status(self, x: int, y: int, sel_w: int, sel_h: int) -> None:
        self._coords_label.setText(f"{x}, {y}")
        if sel_w > 0 and sel_h > 0:
            self._selection_label.setText(f"{sel_w}\xd7{sel_h}")
        else:
            self._selection_label.setText("")
        self.setWindowModified(self.canvas.has_unsaved_work())
        self._update_actions()

    def _update_actions(self) -> None:
        """Grey out what would do nothing."""
        selected = self._selection_tool() is not None
        self._undo_action.setEnabled(self.canvas.can_undo())
        self._redo_action.setEnabled(self.canvas.can_redo())
        self._cut_action.setEnabled(selected or self._text_tool.is_editing())
        self._delete_action.setEnabled(selected)
        self._crop_action.setEnabled(selected)

    def _on_zoom_changed(self, zoom: float) -> None:
        self._zoom_control.show_zoom(zoom)

    def _on_image_changed(self) -> None:
        image = self.canvas.image()
        self._size_label.setText(f"{image.width()}\xd7{image.height()} px")
        path = self.canvas.file_path()
        name = os.path.basename(path) if path else "Untitled"
        self.setWindowTitle(f"{name}[*] - mypaint")
        self.setWindowModified(self.canvas.has_unsaved_work())
        self._update_actions()
        if self._thumbnail_window and self._thumbnail_window.isVisible():
            self._thumbnail_window.set_image(image)
        self._on_view_changed()

    def _on_view_changed(self) -> None:
        if self._h_ruler.isVisible():
            scale = self.canvas.zoom_level() / 100.0
            origin = self.canvas.mapFromScene(0, 0)
            image = self.canvas.image()
            self._h_ruler.set_params(origin.x(), scale, image.width())
            self._v_ruler.set_params(origin.y(), scale, image.height())
        if self._thumbnail_window and self._thumbnail_window.isVisible():
            self._thumbnail_window.set_viewport(self.canvas.visible_image_rect())

    def _on_mouse_moved(self, pos: QPointF | None) -> None:
        self._h_ruler.set_marker(None if pos is None else pos.x())
        self._v_ruler.set_marker(None if pos is None else pos.y())

    def _toggle_fullscreen(self) -> None:
        """F11. Full screen from the window manager (Super+F) keeps the tools visible."""
        self._canvas_only = not self.isFullScreen()
        self.setWindowState(self.windowState() ^ Qt.WindowState.WindowFullScreen)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_brush_combo"):
            self._draw_brush_icons()
        if event.type() != QEvent.Type.WindowStateChange:
            return
        # The window manager can also end full screen, without asking us
        if not self.isFullScreen():
            self._canvas_only = False
        if self._canvas_only and not self._hidden_bars:
            bars = [self.menuBar(), self.statusBar()]
            bars += [self._options_bar, self._tools_bar, self._colors_bar]
            self._hidden_bars = [bar for bar in bars if bar.isVisible()]
            for bar in self._hidden_bars:
                bar.hide()
        elif not self._canvas_only:
            for bar in self._hidden_bars:
                bar.show()
            self._hidden_bars = []

    def _show_thumbnail(self, visible: bool) -> None:
        if self._thumbnail_window is None:
            self._thumbnail_window = ThumbnailWindow(self)
            self._thumbnail_window.closed.connect(lambda: self._thumbnail_action.setChecked(False))
            self._thumbnail_window.position_picked.connect(self.canvas.center_on)
        self._thumbnail_window.setVisible(visible)
        self._on_image_changed()

    def _show_rulers(self, visible: bool) -> None:
        self._h_ruler.setVisible(visible)
        self._v_ruler.setVisible(visible)
        self._on_view_changed()

    # --- File ----------------------------------------------------------------------------

    def _directory(self) -> str:
        """Where file dialogs start: next to the current or the most recent file."""
        path = self.canvas.file_path() or (self._recent_files[0] if self._recent_files else "")
        pictures = QStandardPaths.StandardLocation.PicturesLocation
        return os.path.dirname(path) or QStandardPaths.writableLocation(pictures)

    def _load(self, path: str) -> None:
        image = self._file_service.load_image(path, self)
        if image is not None:
            self.canvas.load_image(image, path)
            self._add_recent_file(path)
        elif path in self._recent_files:
            self._recent_files.remove(path)
            self._save_recent_files()

    def open_path(self, path: str) -> None:
        if self._maybe_save():
            self._load(os.path.abspath(path))

    def open_or_create(self, path: str) -> None:
        """Open a file, or start a new picture that will be saved under that name."""
        path = os.path.abspath(path)
        if os.path.exists(path) or not can_save(path):
            self.open_path(path)
        elif self._maybe_save():
            self.canvas.new_image()
            self.canvas.set_file_path(path)

    def open_data(self, data: bytes) -> None:
        """Open a picture that is not a file, such as a screenshot from a pipe."""
        image = QImage.fromData(data)
        if image.isNull():
            QMessageBox.warning(self, "Error", "What came in is not a picture mypaint can read.")
        elif self._maybe_save():
            image.setDevicePixelRatio(1)
            self.canvas.load_image(image, saved=False)

    def _file_new(self) -> None:
        if self._maybe_save():
            self.canvas.new_image()

    def _file_open(self) -> None:
        if self._maybe_save():
            path = self._file_service.ask_open_path(self, self._directory())
            if path:
                self._load(path)

    def _on_file_dropped(self, path: str) -> None:
        msg = QMessageBox(self)
        msg.setWindowTitle("Open Image")
        msg.setText(f"Open {os.path.basename(path)}?")
        msg.setInformativeText("Choose an action:")
        open_btn = msg.addButton("Open", QMessageBox.ButtonRole.ActionRole)
        insert_btn = msg.addButton("Insert into canvas", QMessageBox.ButtonRole.ActionRole)
        msg.addButton(QMessageBox.StandardButton.Cancel)
        msg.exec()
        if msg.clickedButton() == open_btn:
            self.open_path(path)
        elif msg.clickedButton() == insert_btn:
            self._paste(self._file_service.load_image(path, self))

    def _save_to(self, path: str) -> bool:
        if not self._file_service.save_image(self.canvas.image(), path, self):
            return False
        self.canvas.mark_saved(path)
        self._add_recent_file(path)
        self._show_message(f"Saved {os.path.basename(path)}")
        return True

    def _file_save(self) -> bool:
        path = self.canvas.file_path()
        if not path or not can_save(path):
            return self._file_save_as()
        self.canvas.commit_pending()
        return self._save_to(path)

    def _file_save_as(self) -> bool:
        self.canvas.commit_pending()
        path = self.canvas.file_path()
        name = os.path.splitext(os.path.basename(path))[0] if path else "Untitled"
        if path and can_save(path):
            suggestion = path
        else:
            suggestion = os.path.join(self._directory(), name + ".png")
        path = self._file_service.ask_save_path(self, suggestion)
        return bool(path) and self._save_to(path)

    def _set_wallpaper(self) -> None:
        self.canvas.commit_pending()
        self._wallpaper_service.set_wallpaper(self.canvas.image())

    def _on_wallpaper_set(self, error: str) -> None:
        if error:
            QMessageBox.warning(self, "Error", f"Could not set the desktop background.\n{error}")
        else:
            self._show_message("This picture is now your desktop background")

    # --- Edit ----------------------------------------------------------------------------

    def _selection_tool(self) -> SelectionTool | None:
        """The active tool, if it is a selection tool with something selected."""
        tool = self.canvas.active_tool()
        if isinstance(tool, SelectionTool) and tool.has_selection():
            return tool
        return None

    def _edit_undo(self) -> None:
        self.canvas.undo()

    def _edit_redo(self) -> None:
        self.canvas.redo()

    def _edit_copy(self) -> None:
        if self._text_tool.is_editing():
            self._clipboard_service.copy_text(self._text_tool.text())
            return
        selection = self._selection_tool()
        if selection:
            image = selection.copy_selection()
        else:
            self.canvas.commit_pending()
            image = self.canvas.image().copy()
        self._clipboard_service.copy_image(image)

    def _edit_cut(self) -> None:
        if self._text_tool.is_editing():
            self._clipboard_service.copy_text(self._text_tool.cut_text())
            return
        selection = self._selection_tool()
        if selection:
            self._clipboard_service.copy_image(selection.cut_selection())

    def _paste(self, image: QImage | None) -> None:
        """Float `image` as a new selection."""
        if image is None:
            self._show_message("There is no picture on the clipboard")
            return
        self._select_tool("select_rect")
        self._select_rect_tool.paste_selection(image)

    def _edit_paste(self) -> None:
        if self._text_tool.is_editing():
            self._text_tool.insert_text(self._clipboard_service.paste_text())
        else:
            self._paste(self._clipboard_service.paste_image())

    def _edit_paste_from_file(self) -> None:
        path = self._file_service.ask_open_path(self, self._directory())
        if path:
            self._paste(self._file_service.load_image(path, self))

    def _edit_select_all(self) -> None:
        if self._text_tool.is_editing():
            self._text_tool.select_all()
            return
        self._select_tool("select_rect")
        self._select_rect_tool.select_all()

    def _edit_invert_selection(self) -> None:
        if not self._selection_tool():
            self._select_tool("select_rect")
        self.canvas.active_tool().invert_selection()

    def _edit_delete(self) -> None:
        selection = self._selection_tool()
        if selection:
            selection.delete_selection()

    # --- Image ---------------------------------------------------------------------------

    def _transform(self, operation) -> None:
        """Apply `operation` to the selection if there is one, otherwise to the whole image."""
        selection = self._selection_tool()
        if selection:
            selection.transform_selection(operation)
        else:
            self.canvas.commit_pending()
            self.canvas.apply_image(operation(self.canvas.image()))

    def _image_flip_h(self) -> None:
        self._transform(lambda img: img.flipped(Qt.Orientation.Horizontal))

    def _image_flip_v(self) -> None:
        self._transform(lambda img: img.flipped(Qt.Orientation.Vertical))

    def _image_rotate_cw(self) -> None:
        self._transform(lambda img: img.transformed(QTransform().rotate(90)))

    def _image_rotate_ccw(self) -> None:
        self._transform(lambda img: img.transformed(QTransform().rotate(-90)))

    def _image_rotate_180(self) -> None:
        self._transform(lambda img: img.transformed(QTransform().rotate(180)))

    def _image_invert(self) -> None:
        self._transform(_inverted)

    def _image_resize(self) -> None:
        self.canvas.commit_pending()
        image = self.canvas.image()
        dialog = ResizeDialog(image.width(), image.height(), self)
        if not dialog.exec():
            return
        data = dialog.result_data()
        size = QSize(data["width"], data["height"])
        skew_h, skew_v = data["skew_h"], data["skew_v"]
        if size == image.size() and not skew_h and not skew_v:
            return

        smooth = Qt.TransformationMode.SmoothTransformation
        if size != image.size():
            image = image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        # One after the other: a combined 45/45 degree shear would flatten the picture to a line
        for shear in ((skew_h, 0), (0, skew_v)):
            if any(shear):
                x, y = (math.tan(math.radians(angle)) for angle in shear)
                image = flattened(image.transformed(QTransform().shear(x, y), smooth))
        self.canvas.apply_image(image)

    def _image_crop(self) -> None:
        selection = self._selection_tool()
        if selection:
            rect = selection.selection_rect()
            before = self.canvas.revision()
            selection.commit_pending()
            placed = self.canvas.revision()
            # Placing a moved selection first is part of the same step
            self.canvas.crop_image(rect, join=placed if placed != before else None)
        else:
            QMessageBox.information(self, "Crop", "No selection to crop.")

    def _image_properties(self) -> None:
        self.canvas.commit_pending()
        size = self.canvas.image().size()
        dialog = PropertiesDialog(size.width(), size.height(), self.canvas.file_path(), self)
        if not dialog.exec():
            return
        data = dialog.result_data()
        new_size = QSize(data["width"], data["height"])
        if data["black_and_white"]:
            image = flattened(self.canvas.image(), new_size)
            self.canvas.apply_image(
                image.convertToFormat(
                    QImage.Format.Format_Mono, Qt.ImageConversionFlag.ThresholdDither
                )
            )
        elif new_size != size:
            self.canvas.resize_canvas(new_size.width(), new_size.height())

    # --- Help and window -----------------------------------------------------------------

    def _show_shortcuts(self) -> None:
        menus = [
            self._file_menu,
            self._edit_menu,
            self._view_menu,
            self._image_menu,
            self._help_menu,
        ]
        ShortcutsDialog(menus, self).exec()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About mypaint",
            f"<h3>mypaint {mypaint.__version__}</h3>"
            "<p>A simple paint program for Linux, in the spirit of MS Paint<br>"
            "and at home on Omarchy.</p>"
            "<p>Free software under the MIT license.</p>",
        )

    def _add_recent_file(self, path: str) -> None:
        if path in self._recent_files:
            self._recent_files.remove(path)
        self._recent_files.insert(0, path)
        del self._recent_files[MAX_RECENT_FILES:]
        self._save_recent_files()

    def _save_recent_files(self) -> None:
        QSettings().setValue("recentFiles", self._recent_files)
        self._update_recent_menu()

    def _update_recent_menu(self) -> None:
        self._recent_menu.clear()
        for path in self._recent_files:
            # A single & would turn into a mnemonic
            action = self._recent_menu.addAction(path.replace("&", "&&"))
            action.triggered.connect(lambda checked=False, p=path: self.open_path(p))
        if not self._recent_files:
            self._recent_menu.addAction("(No recent files)").setEnabled(False)

    def _maybe_save(self) -> bool:
        """Offer to save changes. False if the user wants to stay with the current image."""
        if not self.canvas.has_unsaved_work():
            return True
        msg = QMessageBox(self)
        msg.setWindowTitle("mypaint")
        msg.setText("Do you want to save changes?")
        msg.setInformativeText("Your changes will be lost if you don't save them.")
        msg.setStandardButtons(
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        msg.setDefaultButton(QMessageBox.StandardButton.Save)
        result = msg.exec()

        if result == QMessageBox.StandardButton.Save:
            return self._file_save()
        return result == QMessageBox.StandardButton.Discard

    def closeEvent(self, event) -> None:
        if self._maybe_save():
            self._save_options()
            event.accept()
        else:
            event.ignore()
