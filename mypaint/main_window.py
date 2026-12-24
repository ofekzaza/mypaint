import math
import os

from PySide6.QtCore import QEvent, QSettings, QSize, Qt
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontDatabase,
    QFontInfo,
    QImage,
    QKeyEvent,
    QKeySequence,
    QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSpinBox,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from mypaint.canvas.canvas_widget import CanvasWidget
from mypaint.dialogs.properties_dialog import PropertiesDialog
from mypaint.dialogs.resize_dialog import ResizeDialog
from mypaint.services.clipboard_service import ClipboardService
from mypaint.services.file_service import FileService, can_save, flattened
from mypaint.tools.brush_tool import BrushTool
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
    ArrowDownTool,
    ArrowLeftTool,
    ArrowRightTool,
    ArrowUpTool,
    CurveTool,
    EllipseTool,
    LineTool,
    PolygonTool,
    RectangleTool,
    RoundedRectTool,
)
from mypaint.tools.text_tool import TextTool
from mypaint.widgets.color_palette import ColorPalette
from mypaint.widgets.rulers import HRuler, VRuler
from mypaint.widgets.size_selector import SizeSelector
from mypaint.widgets.thumbnail_window import ThumbnailWindow
from mypaint.widgets.tool_palette import TOOL_KEYS, ToolPalette

SHAPE_TOOLS = {
    "line",
    "curve",
    "rectangle",
    "ellipse",
    "rounded_rect",
    "polygon",
    "arrow_right",
    "arrow_left",
    "arrow_up",
    "arrow_down",
}
FILLED_TOOLS = SHAPE_TOOLS - {"line", "curve"}
SIZE_TOOLS = {"pencil", "brush", "eraser"} | SHAPE_TOOLS
SELECT_TOOLS = {"select_rect", "select_freeform"}

MAX_RECENT_FILES = 8

# XKB key codes, the same on Wayland and X11
QWERTY_SCAN_CODES = {
    code: letter
    for first, row in ((24, "QWERTYUIOP"), (38, "ASDFGHJKL"), (52, "ZXCVBNM"))
    for code, letter in enumerate(row, first)
}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("mypaint")
        self.resize(1280, 800)

        self._file_service = FileService()
        self._clipboard_service = ClipboardService()

        recent = QSettings().value("recentFiles", [])
        # QSettings returns a one-item list as a plain string
        self._recent_files: list[str] = [recent] if isinstance(recent, str) else list(recent or [])
        self._canvas_only = False  # F11: full screen without menu, status and tool bar
        self._chrome_hidden = False
        self._toolbar_was_visible = True

        # Every tool remembers its own size; all shapes share one
        self._tool_sizes = {"pencil": 1, "brush": 5, "eraser": 16, "shapes": 1}

        self._thumbnail_window: ThumbnailWindow | None = None
        self._active_shape_fill = FILL_OUTLINE
        self._active_stroke_style = STROKE_SOLID

        self._setup_canvas()
        self._setup_tools()
        self._setup_widgets()
        self._setup_menus()
        self._setup_toolbar()
        self._setup_toolbar_menu()
        self._setup_statusbar()

        self.canvas.status_coords.connect(self._update_status)
        self.canvas.image_changed.connect(self._on_image_changed)
        self.canvas.view_changed.connect(self._on_view_changed)
        self.canvas.file_dropped.connect(self._on_file_dropped)
        self._on_tool_selected(self._tool_palette.active_tool)
        self._on_image_changed()

    def _setup_canvas(self) -> None:
        self.canvas = CanvasWidget()
        self.canvas.color1_changed.connect(self._on_color1_changed)
        self.canvas.color2_changed.connect(self._on_color2_changed)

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

        self.canvas.zoom_changed.connect(self._on_zoom_changed)

    def _setup_tools(self) -> None:
        pencil = PencilTool(self.canvas)
        brush = BrushTool(self.canvas)
        eraser = EraserTool(self.canvas)
        fill = FillTool(self.canvas)
        picker = ColorPickerTool(self.canvas)
        magnifier = MagnifierTool(self.canvas)
        select_rect = SelectionTool(self.canvas, SelectionTool.MODE_RECT)
        select_free = SelectionTool(self.canvas, SelectionTool.MODE_FREEFORM)
        text = TextTool(self.canvas)
        line = LineTool(self.canvas)
        curve = CurveTool(self.canvas)
        rect = RectangleTool(self.canvas)
        ellipse = EllipseTool(self.canvas)
        rounded_rect = RoundedRectTool(self.canvas)
        polygon = PolygonTool(self.canvas)
        arrow_right = ArrowRightTool(self.canvas)
        arrow_left = ArrowLeftTool(self.canvas)
        arrow_up = ArrowUpTool(self.canvas)
        arrow_down = ArrowDownTool(self.canvas)

        tools = {
            "pencil": pencil,
            "brush": brush,
            "eraser": eraser,
            "fill": fill,
            "picker": picker,
            "magnifier": magnifier,
            "select_rect": select_rect,
            "select_freeform": select_free,
            "text": text,
            "line": line,
            "curve": curve,
            "rectangle": rect,
            "ellipse": ellipse,
            "rounded_rect": rounded_rect,
            "polygon": polygon,
            "arrow_right": arrow_right,
            "arrow_left": arrow_left,
            "arrow_up": arrow_up,
            "arrow_down": arrow_down,
        }

        for name, tool in tools.items():
            self.canvas.register_tool(name, tool)

        self.canvas.set_active_tool("pencil")

        self._select_rect_tool = select_rect
        self._select_free_tool = select_free
        self._text_tool = text

    def _setup_widgets(self) -> None:
        self._tool_palette = ToolPalette()
        self._tool_palette.tool_selected.connect(self._on_tool_selected)
        self._tool_palette.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self._color_palette = ColorPalette()
        self._color_palette.color1_changed.connect(lambda c: setattr(self.canvas, "color1", c))
        self._color_palette.color2_changed.connect(lambda c: setattr(self.canvas, "color2", c))
        self._color_palette.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

        self._size_selector = SizeSelector()
        self._size_selector.size_changed.connect(self._on_size_changed)
        self._size_selector.picked.connect(self.canvas.setFocus)

        self._stroke_style_combo = QComboBox()
        self._stroke_style_combo.addItem("Solid")
        self._stroke_style_combo.addItem("Dashed")
        self._stroke_style_combo.addItem("Dotted")
        self._stroke_style_combo.currentIndexChanged.connect(self._on_stroke_style_changed)

        self._fill_mode_combo = QComboBox()
        self._fill_mode_combo.addItem("Outline")
        self._fill_mode_combo.addItem("Fill")
        self._fill_mode_combo.addItem("Outline + Fill")
        self._fill_mode_combo.currentIndexChanged.connect(self._on_fill_mode_changed)

    def _select_tool(self, tool_name: str) -> None:
        self._tool_palette.set_active_tool(tool_name)

    @staticmethod
    def _size_key(tool_name: str) -> str:
        return "shapes" if tool_name in SHAPE_TOOLS else tool_name

    def _on_tool_selected(self, tool_name: str) -> None:
        self.canvas.set_active_tool(tool_name)

        options = [
            (self._size_selector, tool_name in SIZE_TOOLS),
            (self._fill_mode_combo, tool_name in FILLED_TOOLS),
            (self._stroke_style_combo, tool_name in SHAPE_TOOLS),
            (self._transparent_select_check, tool_name in SELECT_TOOLS),
            (self._text_inline_frame, tool_name == "text"),
        ]
        # Hide first: old and new options together would make the toolbar jump
        for widget, visible in sorted(options, key=lambda option: option[1]):
            widget.setVisible(visible)

        # Hand the current settings to the newly selected tool
        tool = self.canvas.active_tool()
        if tool_name in SIZE_TOOLS:
            size = self._tool_sizes[self._size_key(tool_name)]
            self._size_selector.set_size(size)
            tool.set_size(size)
        if tool_name in SHAPE_TOOLS:
            tool.set_fill_mode(self._active_shape_fill)
            tool.set_stroke_style(self._active_stroke_style)
        self.canvas.setFocus()

    def _on_size_changed(self, size: int) -> None:
        tool_name = self._tool_palette.active_tool
        if tool_name in SIZE_TOOLS:
            self._tool_sizes[self._size_key(tool_name)] = size
            self.canvas.active_tool().set_size(size)
        self.canvas.setFocus()

    def _on_stroke_style_changed(self, index: int) -> None:
        self._active_stroke_style = [STROKE_SOLID, STROKE_DASHED, STROKE_DOTTED][index]
        self.canvas.active_tool().set_stroke_style(self._active_stroke_style)
        self.canvas.setFocus()

    def _on_fill_mode_changed(self, index: int) -> None:
        self._active_shape_fill = [FILL_OUTLINE, FILL_FILL, FILL_BOTH][index]
        self.canvas.active_tool().set_fill_mode(self._active_shape_fill)
        self.canvas.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Single key shortcuts. Only reached when the canvas and its tool did not use the key."""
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

    def _setup_menus(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&File")
        self._add_action(file_menu, "&New", "Ctrl+N", self._file_new)
        self._add_action(file_menu, "&Open...", "Ctrl+O", self._file_open)
        file_menu.addSeparator()
        self._add_action(file_menu, "&Save", "Ctrl+S", self._file_save)
        self._add_action(file_menu, "Save &As...", "Ctrl+Shift+S", self._file_save_as)
        file_menu.addSeparator()

        self._recent_menu = file_menu.addMenu("Recent Files")
        self._update_recent_menu()

        file_menu.addSeparator()
        self._add_action(file_menu, "E&xit", None, self.close)

        edit_menu = menubar.addMenu("&Edit")
        self._add_action(edit_menu, "&Undo", "Ctrl+Z", self._edit_undo)
        self._add_action(edit_menu, "&Redo", ["Ctrl+Y", "Ctrl+Shift+Z"], self._edit_redo)
        edit_menu.addSeparator()
        self._add_action(edit_menu, "&Copy", "Ctrl+C", self._edit_copy)
        self._add_action(edit_menu, "Cu&t", "Ctrl+X", self._edit_cut)
        self._add_action(edit_menu, "&Paste", "Ctrl+V", self._edit_paste)
        self._add_action(edit_menu, "Paste From File...", None, self._edit_paste_from_file)
        edit_menu.addSeparator()
        self._add_action(edit_menu, "Select &All", "Ctrl+A", self._edit_select_all)
        self._add_action(edit_menu, "&Invert Selection", None, self._edit_invert_selection)
        self._add_action(edit_menu, "&Delete", "Delete", self._edit_delete)

        self._view_menu = menubar.addMenu("&View")
        self._add_action(self._view_menu, "Zoom &In", ["Ctrl++", "Ctrl+="], self.canvas.zoom_in)
        self._add_action(self._view_menu, "Zoom &Out", "Ctrl+-", self.canvas.zoom_out)
        self._add_action(self._view_menu, "Actual &Pixels", "Ctrl+0", self.canvas.actual_pixels)
        self._add_action(self._view_menu, "Fit to &Window", "Ctrl+9", self.canvas.fit_to_window)
        self._view_menu.addSeparator()
        self._add_action(self._view_menu, "&Full Screen", "F11", self._toggle_fullscreen)
        self._view_menu.addSeparator()
        self._thumbnail_action = self._add_action(self._view_menu, "&Thumbnail", None)
        self._thumbnail_action.setCheckable(True)
        self._thumbnail_action.toggled.connect(self._show_thumbnail)
        rulers_action = self._add_action(self._view_menu, "&Rulers", None)
        rulers_action.setCheckable(True)
        rulers_action.toggled.connect(self._show_rulers)

        image_menu = menubar.addMenu("&Image")
        self._add_action(image_menu, "&Flip Horizontal", None, self._image_flip_h)
        self._add_action(image_menu, "Flip &Vertical", None, self._image_flip_v)
        image_menu.addSeparator()
        self._add_action(image_menu, "&Rotate 90\xb0 CW", None, self._image_rotate_cw)
        self._add_action(image_menu, "Rotate 90\xb0 C&CW", None, self._image_rotate_ccw)
        self._add_action(image_menu, "Rotate &180\xb0", None, self._image_rotate_180)
        image_menu.addSeparator()
        self._add_action(image_menu, "&Resize/Skew...", "Ctrl+W", self._image_resize)
        self._add_action(image_menu, "&Crop", None, self._image_crop)
        image_menu.addSeparator()
        self._add_action(image_menu, "&Properties...", "Ctrl+E", self._image_properties)

        colors_menu = menubar.addMenu("&Colors")
        self._add_action(colors_menu, "Edit Colors...", None, self._color_edit)
        self._add_action(colors_menu, "&Swap Colors (X)", None, self._swap_colors)

        help_menu = menubar.addMenu("&Help")
        self._add_action(help_menu, "&About Paint", None, self._show_about)

    def _add_action(
        self, menu: QMenu, text: str, shortcut: str | list[str] | None, callback=None
    ) -> QAction:
        action = QAction(text, self)
        if shortcut:
            shortcuts = [shortcut] if isinstance(shortcut, str) else shortcut
            action.setShortcuts([QKeySequence(s) for s in shortcuts])
        if callback:
            action.triggered.connect(lambda: callback())
        menu.addAction(action)
        # Shortcuts that only live in the menu bar stop working while it is hidden (full screen)
        self.addAction(action)
        return action

    def _update_status(self, x: int, y: int, sel_w: int, sel_h: int) -> None:
        self._coords_label.setText(f"{x:4d},{y:4d}")
        if sel_w > 0 and sel_h > 0:
            self._selection_label.setText(f"  {sel_w}\xd7{sel_h}")
        else:
            self._selection_label.setText("")
        self.setWindowModified(self.canvas.has_unsaved_work())

    def _on_zoom_changed(self, zoom: float) -> None:
        self._zoom_label.setText(f"  {round(zoom)}%")

    def _on_image_changed(self) -> None:
        image = self.canvas.image()
        self._size_label.setText(f"  {image.width()}\xd7{image.height()}")
        path = self.canvas.file_path()
        name = os.path.basename(path) if path else "Untitled"
        self.setWindowTitle(f"{name}[*] - mypaint")
        self.setWindowModified(self.canvas.has_unsaved_work())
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

    def _on_color1_changed(self, color: QColor) -> None:
        self._color_palette.color1 = color

    def _on_color2_changed(self, color: QColor) -> None:
        self._color_palette.color2 = color

    def _setup_toolbar(self) -> None:
        tb = QToolBar("Tools")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self._main_toolbar = tb

        layout = QHBoxLayout()
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(8)

        # Undo / Redo buttons
        self._undo_btn = QToolButton()
        self._undo_btn.setText("\u21a9")
        self._undo_btn.setToolTip("Undo (Ctrl+Z)")
        self._undo_btn.clicked.connect(self._edit_undo)
        layout.addWidget(self._undo_btn)

        self._redo_btn = QToolButton()
        self._redo_btn.setText("\u21aa")
        self._redo_btn.setToolTip("Redo (Ctrl+Y)")
        self._redo_btn.clicked.connect(self._edit_redo)
        layout.addWidget(self._redo_btn)

        sep_ur = QFrame()
        sep_ur.setFrameShape(QFrame.Shape.VLine)
        sep_ur.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(sep_ur)

        layout.addWidget(self._tool_palette)

        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.VLine)
        sep1.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(sep1)

        opts_frame = QWidget()
        opts_layout = QVBoxLayout(opts_frame)
        opts_layout.setContentsMargins(0, 0, 0, 0)
        opts_layout.setSpacing(2)

        self._size_selector.setFixedWidth(80)
        opts_layout.addWidget(self._size_selector)

        # Inline text toolbar — shown for the text tool (replaces size selector)
        self._text_inline_frame = QFrame()
        self._text_inline_frame.setVisible(False)
        text_grid = QGridLayout(self._text_inline_frame)
        text_grid.setContentsMargins(0, 0, 0, 0)
        text_grid.setSpacing(4)

        self._text_font_combo = QComboBox()
        self._text_font_combo.addItems(QFontDatabase.families())
        self._text_font_combo.setCurrentText(QFontInfo(self._text_tool.font()).family())
        self._text_font_combo.setMaximumWidth(220)
        self._text_font_combo.currentTextChanged.connect(self._on_text_font_changed)
        text_grid.addWidget(self._text_font_combo, 0, 0, 1, 4)

        size_label = QLabel("Size:")
        text_grid.addWidget(size_label, 1, 0)
        self._text_size_spin = QSpinBox()
        self._text_size_spin.setRange(1, 200)
        self._text_size_spin.setValue(self._text_tool.font().pointSize())
        # Otherwise typing "24" already applies (and moves the focus to the canvas) at "2"
        self._text_size_spin.setKeyboardTracking(False)
        self._text_size_spin.valueChanged.connect(self._on_text_font_changed)
        text_grid.addWidget(self._text_size_spin, 1, 1, 1, 3)

        style_row = QHBoxLayout()
        self._text_bold_btn = QToolButton()
        self._text_bold_btn.setText("B")
        self._text_bold_btn.setCheckable(True)
        self._text_bold_btn.setToolTip("Bold")
        self._text_bold_btn.toggled.connect(self._text_tool.set_bold)
        style_row.addWidget(self._text_bold_btn)

        self._text_italic_btn = QToolButton()
        self._text_italic_btn.setText("I")
        self._text_italic_btn.setCheckable(True)
        self._text_italic_btn.setToolTip("Italic")
        self._text_italic_btn.toggled.connect(self._text_tool.set_italic)
        style_row.addWidget(self._text_italic_btn)

        self._text_underline_btn = QToolButton()
        self._text_underline_btn.setText("U")
        self._text_underline_btn.setCheckable(True)
        self._text_underline_btn.setToolTip("Underline")
        self._text_underline_btn.toggled.connect(self._text_tool.set_underline)
        style_row.addWidget(self._text_underline_btn)

        self._text_strikeout_btn = QToolButton()
        self._text_strikeout_btn.setText("S")
        self._text_strikeout_btn.setCheckable(True)
        self._text_strikeout_btn.setToolTip("Strikeout")
        self._text_strikeout_btn.toggled.connect(self._text_tool.set_strikeout)
        style_row.addWidget(self._text_strikeout_btn)

        style_row.addStretch()
        text_grid.addLayout(style_row, 2, 0, 1, 4)

        self._text_bg_check = QCheckBox("Transparent")
        self._text_bg_check.setChecked(True)
        self._text_bg_check.toggled.connect(self._on_text_bg_mode)
        text_grid.addWidget(self._text_bg_check, 3, 0, 1, 4)

        opts_layout.addWidget(self._text_inline_frame)

        self._fill_mode_combo.setFixedWidth(100)
        opts_layout.addWidget(self._fill_mode_combo)
        self._stroke_style_combo.setFixedWidth(80)
        opts_layout.addWidget(self._stroke_style_combo)
        self._fill_mode_combo.setVisible(False)
        self._stroke_style_combo.setVisible(False)

        # Transparent selection checkbox — shown only when a selection tool is active
        self._transparent_select_check = QCheckBox("Transparent selection")
        self._transparent_select_check.setVisible(False)
        self._transparent_select_check.toggled.connect(self._on_transparent_select_toggled)
        opts_layout.addWidget(self._transparent_select_check)

        opts_layout.addStretch()
        layout.addWidget(opts_frame)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.VLine)
        sep2.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(sep2)

        layout.addStretch()

        layout.addWidget(self._color_palette)

        container = QWidget()
        container.setLayout(layout)
        tb.addWidget(container)

    def _setup_toolbar_menu(self) -> None:
        toolbars_menu = self._view_menu.addMenu("Toolbars")
        toolbars_menu.addAction(self._main_toolbar.toggleViewAction())

    def _setup_statusbar(self) -> None:
        sb = self.statusBar()
        self._coords_label = QLabel("     0,   0")
        self._selection_label = QLabel("")
        self._size_label = QLabel("  800\xd7600")
        self._zoom_label = QLabel("  100%")
        sb.addWidget(self._coords_label)
        sb.addWidget(self._selection_label)
        sb.addPermanentWidget(self._size_label)
        sb.addPermanentWidget(self._zoom_label)

    def _on_text_font_changed(self) -> None:
        font = QFont(self._text_font_combo.currentText(), self._text_size_spin.value())
        self._text_tool.set_font(font)
        self.canvas.setFocus()

    def _on_transparent_select_toggled(self, checked: bool) -> None:
        self._select_rect_tool.set_transparent(checked)
        self._select_free_tool.set_transparent(checked)
        self.canvas.setFocus()

    def _on_text_bg_mode(self, checked: bool) -> None:
        self._text_tool.set_background_mode("transparent" if checked else "opaque")
        self.canvas.setFocus()

    def _toggle_fullscreen(self) -> None:
        """F11. Full screen from the window manager (Super+F) keeps the tools visible."""
        self._canvas_only = not self.isFullScreen()
        self.setWindowState(self.windowState() ^ Qt.WindowState.WindowFullScreen)

    def changeEvent(self, event: QEvent) -> None:
        # The window manager can also end full screen, without asking us
        super().changeEvent(event)
        if event.type() != QEvent.Type.WindowStateChange:
            return
        if not self.isFullScreen():
            self._canvas_only = False
        hide = self._canvas_only
        if hide == self._chrome_hidden:
            return
        self._chrome_hidden = hide
        if hide:
            self._toolbar_was_visible = self._main_toolbar.isVisible()
        self.menuBar().setVisible(not hide)
        self.statusBar().setVisible(not hide)
        self._main_toolbar.setVisible(not hide and self._toolbar_was_visible)

    def _show_thumbnail(self, visible: bool) -> None:
        if self._thumbnail_window is None:
            self._thumbnail_window = ThumbnailWindow(self)
            self._thumbnail_window.closed.connect(lambda: self._thumbnail_action.setChecked(False))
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
        return os.path.dirname(path)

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
        """Float `image` as a new selection, growing the canvas if it does not fit."""
        if image is None:
            return
        self._select_tool("select_rect")
        canvas_size = self.canvas.image().size()
        needed = canvas_size.expandedTo(image.size())
        if needed != canvas_size:
            self.canvas.resize_canvas(needed.width(), needed.height())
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
            selection.commit_pending()
            self.canvas.crop_image(rect)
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

    def _color_edit(self) -> None:
        color = QColorDialog.getColor(self.canvas.color1, self, "Edit Color")
        if color.isValid():
            self.canvas.color1 = color

    def _swap_colors(self) -> None:
        color1, color2 = self.canvas.color1, self.canvas.color2
        self.canvas.color1, self.canvas.color2 = color2, color1

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About Paint",
            "Paint for Omarchy Linux\n"
            "A classic MS Paint clone for Hyprland/Wayland.\n\n"
            "PySide6 \xb7 Python \xb7 Wayland Native",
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
            event.accept()
        else:
            event.ignore()
