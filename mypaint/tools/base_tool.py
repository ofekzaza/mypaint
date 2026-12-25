import math
from collections.abc import Iterable

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QWheelEvent,
)

from mypaint.services.theme_service import theme

# Screen pixels
HANDLE_SIZE = 8
HANDLE_REACH = 2  # extra room around a handle that still grabs it

HANDLE_CURSORS = {
    0: Qt.CursorShape.SizeFDiagCursor,
    1: Qt.CursorShape.SizeBDiagCursor,
    2: Qt.CursorShape.SizeFDiagCursor,
    3: Qt.CursorShape.SizeBDiagCursor,
    4: Qt.CursorShape.SizeVerCursor,
    5: Qt.CursorShape.SizeHorCursor,
    6: Qt.CursorShape.SizeVerCursor,
    7: Qt.CursorShape.SizeHorCursor,
}


def rect_handles(rect: QRectF) -> list[QPointF]:
    """Corners clockwise from top-left (0-3), then top, right, bottom and left edges (4-7)."""
    c = rect.center()
    return [
        rect.topLeft(),
        rect.topRight(),
        rect.bottomRight(),
        rect.bottomLeft(),
        QPointF(c.x(), rect.top()),
        QPointF(rect.right(), c.y()),
        QPointF(c.x(), rect.bottom()),
        QPointF(rect.left(), c.y()),
    ]


def handle_points(rect: QRectF, px: float) -> dict[int, QPointF]:
    """Where to put the handles of `rect`, `px` being one screen pixel in image units.

    On sides that are short on screen the handles move outside the box, so that they never
    leave it without room to grab and move it. Edge handles with no room are left out.
    """
    reach = (HANDLE_SIZE / 2 + HANDLE_REACH) * px

    def pad(side: float) -> float:
        if side >= 4 * HANDLE_SIZE * px:
            return 0
        # The corners of the box itself still grab, unless that would cover all of it
        return HANDLE_SIZE / 2 * px if side >= 2 * reach else reach

    pad_x, pad_y = pad(rect.width()), pad(rect.height())
    padded = rect.adjusted(-pad_x, -pad_y, pad_x, pad_y)
    points = dict(enumerate(rect_handles(padded)))
    if padded.width() < 4 * reach:
        del points[4], points[6]
    if padded.height() < 4 * reach:
        del points[5], points[7]
    return points


def drag_rect_handle(rect: QRectF, handle: int, delta: QPointF) -> QRectF:
    """`rect` with `handle` moved by `delta`. Dragging past the opposite side flips it."""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    if handle in (0, 3, 7):
        left += delta.x()
    if handle in (1, 2, 5):
        right += delta.x()
    if handle in (0, 1, 4):
        top += delta.y()
    if handle in (2, 3, 6):
        bottom += delta.y()
    return QRectF(QPointF(left, top), QPointF(right, bottom)).normalized()


def snap_to_45(start: QPointF, pos: QPointF) -> QPointF:
    """`pos` moved so that the line from `start` is horizontal, vertical or diagonal."""
    dx, dy = pos.x() - start.x(), pos.y() - start.y()
    if abs(dx) > 2 * abs(dy):
        return QPointF(pos.x(), start.y())
    if abs(dy) > 2 * abs(dx):
        return QPointF(start.x(), pos.y())
    side = max(abs(dx), abs(dy))
    return start + QPointF(math.copysign(side, dx), math.copysign(side, dy))


class BaseTool(QObject):
    def __init__(self, canvas_widget):
        super().__init__()
        self.canvas = canvas_widget
        self._active = False
        self._start_pos = None
        self._current_pos = None

    def name(self) -> str:
        raise NotImplementedError

    def activate(self) -> None:
        self._active = True
        self.canvas.setCursor(self.cursor())

    def deactivate(self) -> None:
        self.commit_pending()
        self._active = False

    def cursor(self) -> QCursor:
        return QCursor(Qt.CursorShape.CrossCursor)

    def commit_pending(self) -> None:
        """Draw anything still floating (shape, text, selection...) onto the image."""

    def undo_pending(self) -> bool:
        """Undo the latest step of anything still floating. False if there was nothing to undo."""
        return False

    def redo_pending(self) -> bool:
        """Redo inside something still floating. True if the tool handled it."""
        return False

    def can_redo(self) -> bool:
        """Whether redo_pending() has something to redo."""
        return False

    def has_pending(self) -> bool:
        """Whether commit_pending() would change the image."""
        return self.has_overlay()

    def has_handle_at(self, event: QMouseEvent) -> bool:
        """Whether the mouse is on one of the tool's handles, which win over the canvas edges."""
        return False

    def captures_tab(self) -> bool:
        """Whether Tab should reach the tool instead of moving the keyboard focus."""
        return False

    def has_overlay(self) -> bool:
        """Whether paint_overlay() currently has anything to paint."""
        return False

    def overrides_shortcut(self, event: QKeyEvent) -> bool:
        """Whether the tool wants this key even though it is also a menu shortcut."""
        return False

    def selection_size(self) -> QSize:
        """Size shown in the status bar while selecting or drawing a shape."""
        return QSize()

    def mouse_press_event(self, event: QMouseEvent) -> None:
        self._start_pos = self.canvas.map_scene_to_image(event.position())
        self._current_pos = self._start_pos

    def mouse_move_event(self, event: QMouseEvent) -> None:
        self._current_pos = self.canvas.map_scene_to_image(event.position())

    def mouse_release_event(self, event: QMouseEvent) -> None:
        self._start_pos = None
        self._current_pos = None

    def mouse_double_click_event(self, event: QMouseEvent) -> None:
        # Qt sends this *instead of* the second press, so quick clicks must not get lost.
        self.mouse_press_event(event)

    def key_press_event(self, event: QKeyEvent) -> None:
        """Call event.accept() if the key was used; otherwise it falls through to the window."""

    def key_release_event(self, event: QKeyEvent) -> None:
        pass

    def wheel_event(self, event: QWheelEvent) -> None:
        pass

    def paint_overlay(self, painter: QPainter) -> None:
        """Paint floating content at image resolution, exactly as it will be committed."""

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        """Paint frames and handles on top of the view. `px` is one screen pixel in image units."""

    def _handle_hit(self, points: dict[int, QPointF], event: QMouseEvent) -> int:
        """Index of the handle under the mouse, or -1.

        Uses the exact mouse position: zoomed in, an image pixel is larger than a handle.
        """
        pos = self.canvas.map_to_image(event.position())
        reach = (HANDLE_SIZE / 2 + HANDLE_REACH) * self.canvas.pixel_size()
        for idx, pt in points.items():
            if abs(pt.x() - pos.x()) <= reach and abs(pt.y() - pos.y()) <= reach:
                return idx
        return -1

    def _rect_handle_at(self, rect: QRectF, event: QMouseEvent) -> int:
        return self._handle_hit(handle_points(rect, self.canvas.pixel_size()), event)

    def _paint_frame(self, painter: QPainter, rect: QRectF) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(Qt.GlobalColor.white, 0))
        painter.drawRect(rect)
        painter.setPen(QPen(theme().accent, 0, Qt.PenStyle.DashLine))
        painter.drawRect(rect)

    def _paint_handles(self, painter: QPainter, points: Iterable[QPointF], px: float) -> None:
        painter.setPen(QPen(Qt.GlobalColor.white, 0))
        painter.setBrush(QBrush(theme().accent))
        size = HANDLE_SIZE * px
        for pt in points:
            painter.drawRect(QRectF(pt.x() - size / 2, pt.y() - size / 2, size, size))


class StrokeTool(BaseTool):
    """Freehand tools: draw on the preview layer while dragging, commit on release."""

    def __init__(self, canvas_widget, size: int = 1):
        super().__init__(canvas_widget)
        self._size = size
        self._first_point = QPoint()
        self._last_point = QPoint()
        self._drawing = False
        self._straight = False  # Shift was held when the stroke began
        self._button = Qt.MouseButton.NoButton

    def set_size(self, size: int) -> None:
        self._size = max(1, size)
        self.canvas.viewport().update()

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        if self._drawing or event.button() not in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.RightButton,
        ):
            return
        self._drawing = True
        # Move events do not say which button started the drag, so remember it.
        self._button = event.button()
        self._straight = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._first_point = self._last_point = self._current_pos
        self._stroke(self._last_point, self._last_point)

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        if not self._drawing:
            return
        if self._straight:
            start = self._first_point
            self._last_point = snap_to_45(QPointF(start), QPointF(self._current_pos)).toPoint()
            self.canvas.clear_preview()
            self._stroke(start, self._last_point)
            return
        self._stroke(self._last_point, self._current_pos)
        self._last_point = self._current_pos

    def mouse_release_event(self, event: QMouseEvent) -> None:
        if self._drawing and event.button() == self._button:
            self.commit_pending()
        super().mouse_release_event(event)

    def commit_pending(self) -> None:
        if self._drawing:
            self._drawing = False
            self.canvas.commit_drawing()

    def has_pending(self) -> bool:
        return self._drawing

    def undo_pending(self) -> bool:
        if not self._drawing:
            return False
        self._drawing = False
        self.canvas.clear_preview()
        return True

    def _color(self) -> QColor:
        if self._button == Qt.MouseButton.RightButton:
            return QColor(self.canvas.color2)
        return QColor(self.canvas.color1)

    def _stroke(self, p1, p2) -> None:
        painter = QPainter(self.canvas.preview_pixmap)
        self._paint_stroke(painter, p1, p2)
        painter.end()
        self.canvas.update_preview()

    def _paint_stroke(self, painter: QPainter, p1, p2) -> None:
        color = self._color()
        if p1 == p2 and self._size > 1:
            # Neither drawPoint() nor drawEllipse() gives a dot as large as the line's width
            dot = QPainterPath()
            dot.addEllipse(self._tip_center(p1), self._size / 2, self._size / 2)
            painter.fillPath(dot, color)
            return
        painter.setPen(
            QPen(
                color,
                self._size,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        if p1 == p2:
            painter.drawPoint(p1)
        else:
            painter.drawLine(p1, p2)

    def _tip_center(self, pos) -> QPointF:
        """Odd sizes are centred on the pixel, even sizes on its top left corner."""
        offset = (self._size % 2) / 2
        return QPointF(pos.x() + offset, pos.y() + offset)

    def _tip_radius(self) -> float:
        return self._size / 2

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        """Outline of the tip, once it is big enough on screen to be useful."""
        pos = self.canvas.hover_pos()
        radius = self._tip_radius()
        if pos is None or radius < 3 * px:
            return
        center = self._tip_center(pos)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 200), 0))
        painter.drawEllipse(center, radius + px, radius + px)
        painter.setPen(QPen(QColor(0, 0, 0, 200), 0))
        painter.drawEllipse(center, radius, radius)
