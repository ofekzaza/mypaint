"""The app's icons: line drawings in the theme's own text colour, sharp at every scale."""

import weakref
from functools import cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton
from shiboken6 import isValid

from mypaint.services.theme_service import mix, theme
from mypaint.tools.shape_paths import SHAPE_PATHS

SIZES = (16, 20, 24, 32, 40, 60)
LINE_WIDTH = 1.7

ICON_FOLDER = Path(__file__).parent.parent / "assets" / "icons"


@cache
def _drawing(name: str) -> str | None:
    """The SVG file of an icon, drawn on a 24 x 24 grid in "currentColor"."""
    path = ICON_FOLDER / f"{name}.svg"
    return path.read_text(encoding="utf-8") if path.exists() else None


def _paint(painter: QPainter, name: str, size: float, color: QColor) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    drawing = _drawing(name)
    if drawing is not None:
        svg = drawing.replace("currentColor", color.name())
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size, size))
        return
    # Shapes are drawn with the very outline the tool uses
    pen = QPen(color, LINE_WIDTH)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.scale(size / 24, size / 24)
    painter.drawPath(SHAPE_PATHS[name](QRectF(3.5, 3.5, 17, 17)))


def make_icon(name: str) -> QIcon:
    colors = theme()
    icon = QIcon()
    for mode, state, color in (
        (QIcon.Mode.Normal, QIcon.State.Off, colors.text),
        (QIcon.Mode.Normal, QIcon.State.On, colors.on_accent),
        (QIcon.Mode.Disabled, QIcon.State.Off, mix(colors.window, colors.text, 0.38)),
    ):
        for size in SIZES:
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            _paint(painter, name, size, color)
            painter.end()
            icon.addPixmap(pixmap, mode, state)
    return icon


_owners: "weakref.WeakKeyDictionary[QAbstractButton | QAction, str]" = weakref.WeakKeyDictionary()
_following = None


def set_icon(owner: QAbstractButton | QAction, name: str) -> None:
    """Give a button or menu entry an icon that changes along with the theme."""
    global _following
    if _following is not theme():
        _following = theme()
        _following.changed.connect(_refresh)
    _owners[owner] = name
    owner.setIcon(make_icon(name))


def _refresh() -> None:
    for owner, name in list(_owners.items()):
        if isValid(owner):
            owner.setIcon(make_icon(name))
