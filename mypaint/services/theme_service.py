"""Colours, corners and font of the desktop, followed live.

On Omarchy they come from the current theme's colors.toml, from Hyprland and from the settings
Omarchy writes for Qt. Anywhere else the app falls back to a neutral light or dark palette.
"""

import json
import os
import re
import tempfile
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication

OMARCHY_CURRENT = Path.home() / ".local/state/omarchy/current"
QT_SETTINGS = Path.home() / ".config/qtengine/config.json"

FALLBACK = {
    "dark": {"background": "#1e1e22", "foreground": "#d8d8dc", "accent": "#5b9cf5"},
    "light": {"background": "#f3f3f5", "foreground": "#26262a", "accent": "#1a66d6"},
}

# Hand-made themes sometimes only name the terminal colours
ALIASES = {
    "background": ("bg", "color0"),
    "foreground": ("fg", "color7"),
    "accent": ("blue", "color4"),
    "red": ("color1",),
    "green": ("color2",),
    "yellow": ("color3",),
    "blue": ("color4",),
    "magenta": ("purple", "color5"),
    "cyan": ("color6",),
    "orange": ("yellow", "color3"),
}

# The ones offered for drawing, in the colour box
SWATCH_NAMES = (
    "background",
    "foreground",
    "accent",
    "red",
    "orange",
    "yellow",
    "green",
    "cyan",
    "blue",
    "magenta",
)

_ENTRY = re.compile(r"""^\s*(\w+)\s*=\s*(["']?)(#[0-9a-fA-F]{6}|light|dark)\2\s*(#.*)?$""")


def read_theme_colors(path: Path) -> tuple[dict[str, QColor], bool | None]:
    """The colours in a colors.toml, and whether it is a light theme (None if it is empty)."""
    colors: dict[str, QColor] = {}
    mode = None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return {}, None
    for line in lines:
        match = _ENTRY.match(line)
        if not match:
            continue
        key, value = match[1], match[3]
        if value.startswith("#"):
            colors[key] = QColor(value)
        elif key in ("mode", "theme_type"):
            mode = value
    for name, others in ALIASES.items():
        found = next((colors[other] for other in others if other in colors), None)
        if name not in colors and found is not None:
            colors[name] = found
    if "background" not in colors or "foreground" not in colors:
        return {}, None
    if mode is None:
        if (path.parent / "light.mode").exists():
            mode = "light"
        else:
            mode = "light" if _luminance(colors["background"]) > 0.18 else "dark"
    return colors, mode == "light"


def _luminance(color: QColor) -> float:
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * linear(color.redF())
        + 0.7152 * linear(color.greenF())
        + 0.0722 * linear(color.blueF())
    )


def mix(a: QColor, b: QColor, amount: float) -> QColor:
    """`a` with `amount` (0 to 1) of `b` in it."""
    return QColor(
        *(round(x + (y - x) * amount) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True))
    )


class Theme(QObject):
    changed = Signal()

    def __init__(self, directory: Path | None = None, follow_hyprland: bool = True):
        super().__init__()
        self._directory = directory or OMARCHY_CURRENT
        self._colors: dict[str, QColor] = {}
        self._light = False
        self._radius = 0
        self._arrows = tempfile.TemporaryDirectory(prefix="mypaint-")

        # Switching themes replaces several files, so wait until it has settled
        self._settle = QTimer(self, singleShot=True, interval=80)
        self._settle.timeout.connect(self._reload)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda: self._settle.start())
        self._watcher.fileChanged.connect(lambda: self._settle.start())
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda: self._settle.start())

        self._events = QLocalSocket(self)
        self._rounding = QProcess(self)
        if follow_hyprland:
            self._follow_hyprland()
        self._reload(first=True)

    # --- Colours -------------------------------------------------------------------------

    def from_omarchy(self) -> bool:
        return bool(self._colors)

    def is_light(self) -> bool:
        return self._light

    def color(self, name: str) -> QColor:
        if name not in self._colors:
            name = name if name in FALLBACK["dark"] else "foreground"
            if name not in self._colors:
                return QColor(FALLBACK["light" if self._light else "dark"][name])
        return QColor(self._colors[name])

    @property
    def accent(self) -> QColor:
        return self.color("accent")

    @property
    def on_accent(self) -> QColor:
        """Black or white, whichever reads better on the accent colour."""
        return QColor("black" if _luminance(self.accent) > 0.179 else "white")

    @property
    def window(self) -> QColor:
        return self.color("background")

    @property
    def text(self) -> QColor:
        return self.color("foreground")

    @property
    def muted(self) -> QColor:
        return mix(self.window, self.text, 0.65)

    @property
    def field(self) -> QColor:
        return mix(self.window, self.text, 0.07)

    @property
    def hover(self) -> QColor:
        return mix(self.window, self.text, 0.14)

    @property
    def border(self) -> QColor:
        return mix(self.window, self.text, 0.2)

    @property
    def workspace(self) -> QColor:
        """Behind the picture: different enough from the bars and from white paper."""
        if self._light:
            return mix(self.window, self.text, 0.16)
        if _luminance(self.window) < 0.005:
            return mix(self.window, self.text, 0.08)
        return mix(self.window, QColor("black"), 0.35)

    @property
    def radius(self) -> int:
        """Corners as round as Hyprland's windows, within what small controls can take."""
        return min(6, self._radius)

    def swatches(self) -> list[tuple[str, QColor]]:
        """Named colours of the Omarchy theme, for drawing with. Empty without Omarchy."""
        return [(name, self.color(name)) for name in SWATCH_NAMES if name in self._colors]

    # --- Following the desktop -----------------------------------------------------------

    def _reload(self, first: bool = False) -> None:
        watched = self._watcher.files() + self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        # The parents too, since a theme switch replaces the whole folder
        folder = self._directory
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        paths = {folder, folder.parent, self._directory / "theme"}
        paths.add(self._directory / "theme" / "colors.toml")
        self._watcher.addPaths([str(path) for path in paths if path.exists()])

        colors, light = read_theme_colors(self._directory / "theme" / "colors.toml")
        if light is None:
            light = QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Dark
        if first or colors != self._colors or light != self._light:
            self._colors, self._light = colors, light
            self.changed.emit()

    def _follow_hyprland(self) -> None:
        instance = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
        if not instance:
            return
        self._rounding.finished.connect(self._read_rounding)
        self._events.connected.connect(self._ask_rounding)
        self._events.readyRead.connect(self._read_events)
        runtime = os.environ.get("XDG_RUNTIME_DIR", "")
        self._events.connectToServer(f"{runtime}/hypr/{instance}/.socket2.sock")

    def _read_events(self) -> None:
        while self._events.canReadLine():
            if bytes(self._events.readLine().data()).startswith(b"configreloaded>>"):
                self._ask_rounding()

    def _ask_rounding(self) -> None:
        if self._rounding.state() == QProcess.ProcessState.NotRunning:
            self._rounding.start("hyprctl", ["-j", "getoption", "decoration:rounding"])

    def _read_rounding(self) -> None:
        try:
            radius = int(json.loads(bytes(self._rounding.readAllStandardOutput().data()))["int"])
        except (ValueError, KeyError, TypeError):
            return
        if radius != self._radius:
            self._radius = max(0, radius)
            self.changed.emit()

    # --- Applying it ---------------------------------------------------------------------

    def apply(self, app: QApplication) -> None:
        """Give the whole application these colours, now and whenever they change."""
        font = desktop_font()
        if font is not None:
            app.setFont(font)
        self._apply_colors(app)
        self.changed.connect(lambda: self._apply_colors(app))

    def _apply_colors(self, app: QApplication) -> None:
        app.setPalette(self.palette())
        app.setStyleSheet(self._style_sheet())

    def palette(self) -> QPalette:
        role = QPalette.ColorRole
        palette = QPalette()
        for name, color in (
            (role.Window, self.window),
            (role.WindowText, self.text),
            (role.Base, self.field),
            (role.AlternateBase, self.hover),
            (role.Text, self.text),
            (role.Button, self.field),
            (role.ButtonText, self.text),
            (role.BrightText, self.color("red")),
            (role.ToolTipBase, self.field),
            (role.ToolTipText, self.text),
            (role.PlaceholderText, self.muted),
            (role.Highlight, self.accent),
            (role.HighlightedText, self.on_accent),
            (role.Accent, self.accent),
            (role.Link, self.accent),
            (role.Light, mix(self.window, self.text, 0.25)),
            (role.Midlight, self.hover),
            (role.Mid, self.border),
            (role.Dark, mix(self.window, QColor("black"), 0.4)),
        ):
            palette.setColor(name, color)
        faint = mix(self.window, self.text, 0.38)
        for name in (role.WindowText, role.Text, role.ButtonText):
            palette.setColor(QPalette.ColorGroup.Disabled, name, faint)
        return palette

    def _arrow(self, name: str, points: str, color: QColor) -> str:
        """Style sheets can only show an image from a file."""
        path = Path(self._arrows.name) / f"{name}-{color.name()[1:]}.svg"
        if not path.exists():
            path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12">'
                f'<polyline points="{points}" fill="none" stroke="{color.name()}" '
                'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            )
        return path.as_posix()

    def _style_sheet(self) -> str:
        values = {
            "window": self.window.name(),
            "text": self.text.name(),
            "muted": self.muted.name(),
            "faint": mix(self.window, self.text, 0.38).name(),
            "field": self.field.name(),
            "hover": self.hover.name(),
            "border": self.border.name(),
            "accent": self.accent.name(),
            "accent_hover": mix(self.accent, self.on_accent, 0.12).name(),
            "on_accent": self.on_accent.name(),
            "scroll": mix(self.window, self.text, 0.28).name(),
            "workspace": self.workspace.name(),
            "radius": f"{self.radius}px",
            "small_radius": f"{min(4, self.radius)}px",
            "down": self._arrow("down", "3,4.5 6,7.5 9,4.5", self.text),
            "up": self._arrow("up", "3,7.5 6,4.5 9,7.5", self.text),
            "check": self._arrow("check", "2.5,6.2 5,8.7 9.5,3.5", self.on_accent),
            "menu_check": self._arrow("check", "2.5,6.2 5,8.7 9.5,3.5", self.text),
            "more": self._arrow("more", "2.5,3 5.5,6 2.5,9 5.5,6 2.5,3", self.text),
        }
        sheet = STYLE_SHEET
        for name, value in values.items():
            sheet = sheet.replace(f"@{name}@", value)
        return sheet


def desktop_font() -> QFont | None:
    """The interface font Omarchy sets for Qt apps, which a bundled Qt does not pick up."""
    try:
        font = json.loads(QT_SETTINGS.read_text(encoding="utf-8"))["theme"]["font"]
        size = float(font["size"])
        if size <= 0:
            return None
        result = QFont(str(font["family"]))
        result.setPointSizeF(size)
        return result
    except (OSError, ValueError, KeyError, TypeError):
        return None


STYLE_SHEET = """
QToolBar { background: @window@; border: 0; spacing: 4px; padding: 4px 6px; }
QToolBar#options_bar { border-bottom: 1px solid @border@; }
QToolBar#tools_bar { border-right: 1px solid @border@; padding: 4px; }
QToolBar#colors_bar { border-top: 1px solid @border@; }
QToolBar::separator { background: @border@; width: 1px; height: 1px; margin: 5px 4px; }
QToolBar#tools_bar::separator { margin: 4px 5px; }

QMenuBar { background: @window@; padding: 2px 4px; border-bottom: 1px solid @border@; }
QMenuBar::item { padding: 4px 9px; background: transparent; border-radius: @small_radius@; }
QMenuBar::item:selected { background: @hover@; }
QMenu { background: @window@; border: 1px solid @border@; padding: 4px; }
QMenu::item { padding: 6px 28px 6px 26px; border-radius: @small_radius@; }
QMenu::item:selected { background: @accent@; color: @on_accent@; }
QMenu::item:disabled { background: transparent; color: @faint@; }
QMenu::separator { height: 1px; background: @border@; margin: 4px 6px; }
QMenu::icon { padding-left: 6px; }
QMenu::indicator { width: 12px; height: 12px; left: 7px; }
QMenu::indicator:checked { image: url("@menu_check@"); }
QMenu::indicator:checked:selected { image: url("@check@"); }

QStatusBar { background: @window@; border-top: 1px solid @border@; color: @muted@; }
QStatusBar::item { border: 0; }
QStatusBar QLabel { color: @muted@; padding: 0 4px; }

QToolButton { background: transparent; border: 1px solid transparent; padding: 3px;
              border-radius: @radius@; }
QToolButton:hover { background: @hover@; }
QToolButton:pressed { background: @border@; }
QToolButton:checked { background: @accent@; color: @on_accent@; }
QToolButton:checked:hover { background: @accent_hover@; }
QToolButton:focus { border-color: @accent@; }
QToolButton:disabled { color: @faint@; }
QToolButton::menu-indicator { image: none; }
QToolButton#qt_toolbar_ext_button { image: url("@more@"); min-width: 14px; }

QPushButton { background: @field@; border: 1px solid @border@; border-radius: @radius@;
              padding: 6px 16px; min-width: 56px; }
QPushButton:hover { background: @hover@; }
QPushButton:pressed { background: @border@; }
QPushButton:focus { border-color: @accent@; }
QPushButton:default { background: @accent@; border-color: @accent@; color: @on_accent@; }
QPushButton:default:hover { background: @accent_hover@; }
QPushButton:disabled { color: @faint@; }

QComboBox, QSpinBox, QLineEdit { background: @field@; border: 1px solid @border@;
    border-radius: @radius@; padding: 3px 6px; min-height: 20px;
    selection-background-color: @accent@; selection-color: @on_accent@; }
QComboBox:hover, QSpinBox:hover, QLineEdit:hover { background: @hover@; }
QComboBox:focus, QSpinBox:focus, QLineEdit:focus { border-color: @accent@; }
QComboBox::drop-down { border: 0; width: 20px; }
QComboBox::down-arrow { image: url("@down@"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: @window@; border: 1px solid @border@; outline: 0;
    selection-background-color: @accent@; selection-color: @on_accent@; }
QSpinBox { padding-right: 20px; }
QSpinBox::up-button, QSpinBox::down-button { background: transparent; border: 0; width: 18px; }
QSpinBox::up-arrow { image: url("@up@"); width: 10px; height: 10px; }
QSpinBox::down-arrow { image: url("@down@"); width: 10px; height: 10px; }

QCheckBox, QRadioButton { spacing: 6px; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid @muted@;
                       border-radius: @small_radius@; background: @field@; }
QCheckBox::indicator:hover, QCheckBox:focus::indicator { border-color: @accent@; }
QCheckBox::indicator:checked { background: @accent@; border-color: @accent@;
                               image: url("@check@"); }

QRadioButton::indicator { width: 12px; height: 12px; border: 1px solid @muted@;
                          border-radius: 7px; background: @field@; }
QRadioButton::indicator:hover, QRadioButton:focus::indicator { border-color: @accent@; }
QRadioButton::indicator:checked { width: 6px; height: 6px; border: 4px solid @accent@;
                                  background: @on_accent@; }

QGroupBox { border: 1px solid @border@; border-radius: @radius@; margin-top: 9px;
            padding: 12px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: @muted@; }

QSlider::groove:horizontal { height: 4px; background: @border@; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent@; border-radius: 2px; }
QSlider::handle:horizontal { background: @text@; width: 12px; height: 12px; margin: -4px 0;
                             border-radius: 6px; }
QSlider::handle:horizontal:hover { background: @accent@; }

QScrollBar { background: @workspace@; border: 0; }
QScrollBar:vertical { width: 12px; }
QScrollBar:horizontal { height: 12px; }
QScrollBar::handle { background: @scroll@; border-radius: 3px; margin: 3px; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::handle:hover { background: @muted@; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QAbstractScrollArea::corner { background: @workspace@; }

QToolTip { background: @field@; color: @text@; border: 1px solid @border@; padding: 4px 6px; }
"""

_theme: Theme | None = None


def theme() -> Theme:
    """The theme shared by the whole application."""
    global _theme
    if _theme is None:
        _theme = Theme()
    return _theme


def use_theme(new_theme: Theme) -> None:
    global _theme
    _theme = new_theme
