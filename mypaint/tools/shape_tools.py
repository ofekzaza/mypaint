import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from .base_tool import ACCENT, HANDLE_CURSORS, BaseTool, drag_rect_handle, handle_points

FILL_OUTLINE = "outline"
FILL_FILL = "fill"
FILL_BOTH = "both"

STROKE_SOLID = Qt.PenStyle.SolidLine
STROKE_DASHED = Qt.PenStyle.DashLine
STROKE_DOTTED = Qt.PenStyle.DotLine

ARROW_KEYS = {
    Qt.Key.Key_Left: QPointF(-1, 0),
    Qt.Key.Key_Right: QPointF(1, 0),
    Qt.Key.Key_Up: QPointF(0, -1),
    Qt.Key.Key_Down: QPointF(0, 1),
}


class StyledTool(BaseTool):
    """Shared size / stroke / fill settings of everything that draws outlines."""

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget)
        self._size = 1
        self._fill_mode = FILL_OUTLINE
        self._stroke_style = STROKE_SOLID
        self._pressed_button = Qt.MouseButton.LeftButton

    def set_size(self, size: int) -> None:
        self._size = max(1, size)
        self.canvas.update_selection_overlay()

    def set_fill_mode(self, mode: str) -> None:
        self._fill_mode = mode
        self.canvas.update_selection_overlay()

    def set_stroke_style(self, style: Qt.PenStyle) -> None:
        self._stroke_style = style
        self.canvas.update_selection_overlay()

    def _image_pos(self, event: QMouseEvent) -> QPointF:
        return QPointF(self.canvas.map_scene_to_image(event.position()))

    def _colors(self) -> tuple[QColor, QColor]:
        """Outline and fill colour. Drawing with the right button swaps them."""
        if self._pressed_button == Qt.MouseButton.RightButton:
            return QColor(self.canvas.color2), QColor(self.canvas.color1)
        return QColor(self.canvas.color1), QColor(self.canvas.color2)

    def _make_pen(self) -> QPen:
        return QPen(
            self._colors()[0],
            self._size,
            self._stroke_style,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )

    def _apply_style(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen if self._fill_mode == FILL_FILL else self._make_pen())
        painter.setBrush(
            Qt.BrushStyle.NoBrush
            if self._fill_mode == FILL_OUTLINE
            else QBrush(self._colors()[1])
        )

    def _commit(self) -> None:
        painter = QPainter(self.canvas.preview_pixmap)
        self.paint_overlay(painter)
        painter.end()
        self.canvas.commit_drawing()


class ShapeTool(StyledTool):
    """Drag out a shape, then move / resize it until it is committed.

    Committed by clicking elsewhere, Enter, right click or switching tools.
    """

    def __init__(self, canvas_widget, shape_name: str):
        super().__init__(canvas_widget)
        self._shape_name = shape_name
        self._p1 = QPointF()
        self._p2 = QPointF()
        self._drawing = False
        self._floating = False
        self._raw_pos = QPointF()  # mouse position before the Shift constraint

        self._moving = False
        self._resize_handle = -1
        self._drag_start = QPointF()
        self._drag_p1 = QPointF()
        self._drag_p2 = QPointF()

    def name(self) -> str:
        return self._shape_name.capitalize()

    def _reset(self) -> None:
        self._drawing = False
        self._floating = False
        self._moving = False
        self._resize_handle = -1
        self.canvas.update_selection_overlay()

    def commit_pending(self) -> None:
        if self._drawing or self._floating:
            if self._p1 != self._p2:
                self._commit()
            self._reset()

    def undo_pending(self) -> bool:
        pending = self._drawing or self._floating
        self._reset()
        return pending

    def _rect(self) -> QRectF:
        return QRectF(self._p1, self._p2).normalized()

    def selection_size(self) -> QSize:
        if self._drawing or self._floating:
            return self._rect().size().toSize()
        return QSize()

    # Overridden by LineTool, which has two end points rather than a box

    def _constrain(self, start: QPointF, pos: QPointF) -> QPointF:
        """End point used while Shift is held."""
        dx = pos.x() - start.x()
        dy = pos.y() - start.y()
        side = max(abs(dx), abs(dy))
        return start + QPointF(math.copysign(side, dx), math.copysign(side, dy))

    def _handles(self) -> dict[int, QPointF]:
        return handle_points(self._rect(), self.canvas.pixel_size())

    def _handle_cursor(self, handle: int) -> Qt.CursorShape:
        return HANDLE_CURSORS[handle]

    def _body_contains(self, pos: QPointF) -> bool:
        return self._rect().contains(pos)

    def _drag_handle(self, delta: QPointF) -> None:
        box = QRectF(self._drag_p1, self._drag_p2).normalized()
        rect = drag_rect_handle(box, self._resize_handle, delta)
        self._p1, self._p2 = rect.topLeft(), rect.bottomRight()

    def has_handle_at(self, event: QMouseEvent) -> bool:
        return self._floating and self._handle_hit(self._handles(), event) >= 0

    # Input

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        button = event.button()
        if self._drawing or button not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return
        pos = self._image_pos(event)

        if self._floating:
            if button == Qt.MouseButton.RightButton:
                self.commit_pending()
                return
            self._drag_start = pos
            self._drag_p1, self._drag_p2 = QPointF(self._p1), QPointF(self._p2)
            self._resize_handle = self._handle_hit(self._handles(), event)
            if self._resize_handle >= 0:
                return
            if self._body_contains(pos):
                self._moving = True
                return
            self.commit_pending()

        self._pressed_button = button
        self._drawing = True
        self._p1 = pos
        self._p2 = pos
        self._raw_pos = pos

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        pos = self._image_pos(event)

        if self._drawing:
            self._raw_pos = pos
            self._update_end(bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        elif self._resize_handle >= 0:
            self._drag_handle(pos - self._drag_start)
            self.canvas.update_selection_overlay()
        elif self._moving:
            delta = pos - self._drag_start
            self._p1 = self._drag_p1 + delta
            self._p2 = self._drag_p2 + delta
            self.canvas.update_selection_overlay()
        elif self._floating:
            handle = self._handle_hit(self._handles(), event)
            if handle >= 0:
                self.canvas.setCursor(self._handle_cursor(handle))
            elif self._body_contains(pos):
                self.canvas.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
            else:
                self.canvas.setCursor(self.cursor())

    def _update_end(self, constrain: bool) -> None:
        self._p2 = self._constrain(self._p1, self._raw_pos) if constrain else self._raw_pos
        self.canvas.update_selection_overlay()

    def mouse_release_event(self, event: QMouseEvent) -> None:
        super().mouse_release_event(event)
        if self._drawing:
            if event.button() == self._pressed_button:
                self._drawing = False
                self._floating = self._p1 != self._p2  # a plain click draws nothing
        elif event.button() == Qt.MouseButton.LeftButton:
            self._moving = False
            self._resize_handle = -1

    def key_press_event(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Shift and self._drawing:
            self._update_end(True)
        elif not (self._drawing or self._floating):
            return
        elif key in (Qt.Key.Key_Escape, Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._reset()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._floating:
            self.commit_pending()
        elif key in ARROW_KEYS and self._floating:
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self._p1 = self._p1 + ARROW_KEYS[key] * step
            self._p2 = self._p2 + ARROW_KEYS[key] * step
        else:
            return
        event.accept()

    def overrides_shortcut(self, event: QKeyEvent) -> bool:
        return self._floating and event.key() == Qt.Key.Key_Delete

    def key_release_event(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Shift and self._drawing:
            self._update_end(False)

    # Painting

    def has_overlay(self) -> bool:
        return (self._drawing or self._floating) and self._p1 != self._p2

    def paint_overlay(self, painter: QPainter) -> None:
        self._apply_style(painter)
        self._draw_shape(painter, self._rect())

    def _draw_shape(self, painter: QPainter, rect: QRectF) -> None:
        raise NotImplementedError

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        if self._floating:
            self._paint_frame(painter, self._rect())
            self._paint_handles(painter, self._handles().values(), px)


class LineTool(ShapeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "line")

    def _constrain(self, start: QPointF, pos: QPointF) -> QPointF:
        """Snap to the nearest multiple of 45 degrees."""
        dx = pos.x() - start.x()
        dy = pos.y() - start.y()
        if abs(dx) > 2 * abs(dy):
            return QPointF(pos.x(), start.y())
        if abs(dy) > 2 * abs(dx):
            return QPointF(start.x(), pos.y())
        return super()._constrain(start, pos)

    def _handles(self) -> dict[int, QPointF]:
        return {0: self._p1, 1: self._p2}

    def _handle_cursor(self, handle: int) -> Qt.CursorShape:
        return Qt.CursorShape.PointingHandCursor

    def _body_contains(self, pos: QPointF) -> bool:
        line = self._p2 - self._p1
        rel = pos - self._p1
        length_sq = QPointF.dotProduct(line, line)
        t = max(0.0, min(1.0, QPointF.dotProduct(rel, line) / length_sq)) if length_sq else 0.0
        off = rel - line * t
        return math.hypot(off.x(), off.y()) <= max(self._size / 2, 5 * self.canvas.pixel_size())

    def _drag_handle(self, delta: QPointF) -> None:
        if self._resize_handle == 0:
            self._p1 = self._drag_p1 + delta
        else:
            self._p2 = self._drag_p2 + delta

    def paint_overlay(self, painter: QPainter) -> None:
        painter.setPen(self._make_pen())
        painter.drawLine(self._p1, self._p2)

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        if self._floating:
            self._paint_handles(painter, self._handles().values(), px)


class RectangleTool(ShapeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "rectangle")

    def _draw_shape(self, painter: QPainter, rect: QRectF) -> None:
        painter.drawRect(rect)


class EllipseTool(ShapeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "ellipse")

    def _draw_shape(self, painter: QPainter, rect: QRectF) -> None:
        painter.drawEllipse(rect)


class RoundedRectTool(ShapeTool):
    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "rounded_rect")

    def _draw_shape(self, painter: QPainter, rect: QRectF) -> None:
        radius = min(rect.width(), rect.height()) * 0.2
        painter.drawRoundedRect(rect, radius, radius)


class ArrowTool(ShapeTool):
    """Block arrow filling the box, pointing along DIRECTION."""

    DIRECTION = (1, 0)

    def _draw_shape(self, painter: QPainter, rect: QRectF) -> None:
        dx, dy = self.DIRECTION
        length, breadth = rect.width(), rect.height()
        if dy:
            length, breadth = breadth, length
        head = length / 2 - min(breadth * 0.4, length)
        outline = [
            (-length / 2, -breadth * 0.15),
            (head, -breadth * 0.15),
            (head, -breadth / 2),
            (length / 2, 0),
            (head, breadth / 2),
            (head, breadth * 0.15),
            (-length / 2, breadth * 0.15),
        ]
        center = rect.center()
        painter.drawPolygon(
            QPolygonF(
                [
                    center + QPointF(along * dx - across * dy, along * dy + across * dx)
                    for along, across in outline
                ]
            )
        )


class ArrowRightTool(ArrowTool):
    DIRECTION = (1, 0)

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "arrow_right")


class ArrowLeftTool(ArrowTool):
    DIRECTION = (-1, 0)

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "arrow_left")


class ArrowUpTool(ArrowTool):
    DIRECTION = (0, -1)

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "arrow_up")


class ArrowDownTool(ArrowTool):
    DIRECTION = (0, 1)

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, "arrow_down")


class CurveTool(StyledTool):
    """Drag a line, then click twice to bend it."""

    STATE_LINE = 0  # drawing initial straight line
    STATE_BEND1 = 1  # waiting for first bend click
    STATE_BEND2 = 2  # waiting for second bend click (finalizes)

    MIN_DRAG_DIST = 3  # minimum pixels to count as a real line

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget)
        self._state = self.STATE_LINE
        self._drawing = False
        self._start_point = QPointF()
        self._end_point = QPointF()
        self._bends: list[QPointF] = []  # clicked bend points
        self._hover: QPointF | None = None

    def name(self) -> str:
        return "Curve"

    def _reset(self) -> None:
        self._state = self.STATE_LINE
        self._drawing = False
        self._bends = []
        self._hover = None
        self.canvas.update_selection_overlay()

    def commit_pending(self) -> None:
        """Finish with the bends clicked so far."""
        self._hover = None
        if self.has_overlay():
            self._commit()
        self._reset()

    def _finish(self) -> None:
        """Commit exactly what is previewed, including the bend under the mouse."""
        self._bends = self._control_points()
        self.commit_pending()

    def undo_pending(self) -> bool:
        if self._state == self.STATE_BEND2:
            self._bends = []
            self._state = self.STATE_BEND1
            return True
        pending = self._drawing or self._state != self.STATE_LINE
        self._reset()
        return pending

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        if event.button() == Qt.MouseButton.RightButton:
            self._finish()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = self._image_pos(event)

        if self._state == self.STATE_LINE:
            self._start_point = pos
            self._end_point = pos
            self._drawing = True
        elif self._state == self.STATE_BEND1:
            self._bends = [pos]
            self._state = self.STATE_BEND2
        else:
            self._bends.append(pos)
            self.commit_pending()

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        if self._drawing:
            self._end_point = self._image_pos(event)
        elif self._state != self.STATE_LINE:
            self._hover = self._image_pos(event)
        else:
            return
        self.canvas.update_selection_overlay()

    def mouse_release_event(self, event: QMouseEvent) -> None:
        super().mouse_release_event(event)
        if self._drawing and event.button() == Qt.MouseButton.LeftButton:
            self._drawing = False
            line = self._end_point - self._start_point
            if line.manhattanLength() < self.MIN_DRAG_DIST:
                self._reset()
            else:
                self._state = self.STATE_BEND1

    def key_press_event(self, event: QKeyEvent) -> None:
        if not self.has_overlay():
            return
        if event.key() == Qt.Key.Key_Escape:
            self._reset()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._finish()
        else:
            return
        event.accept()

    def _control_points(self) -> list[QPointF]:
        points = list(self._bends)
        if self._hover is not None and len(points) < 2:
            points.append(self._hover)
        return points

    def has_overlay(self) -> bool:
        return self._drawing or self._state != self.STATE_LINE

    def paint_overlay(self, painter: QPainter) -> None:
        points = self._control_points()
        path = QPainterPath(self._start_point)
        if points:
            path.cubicTo(points[0], points[-1], self._end_point)
        else:
            path.lineTo(self._end_point)
        painter.setPen(self._make_pen())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        if self._state != self.STATE_LINE:
            self._paint_handles(painter, self._control_points(), px)


class PolygonTool(StyledTool):
    """Click corners. Double click, Enter, right click or the first corner closes the shape."""

    CLOSE_DIST = 10  # screen pixels

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget)
        self._vertices: list[QPointF] = []
        self._hover: QPointF | None = None

    def name(self) -> str:
        return "Polygon"

    def _reset(self) -> None:
        self._vertices = []
        self._hover = None
        self.canvas.update_selection_overlay()

    def commit_pending(self) -> None:
        self._hover = None
        if len(self._vertices) >= 3:
            painter = QPainter(self.canvas.preview_pixmap)
            self._apply_style(painter)
            painter.drawPolygon(QPolygonF(self._vertices))
            painter.end()
            self.canvas.commit_drawing()
        self._reset()

    def undo_pending(self) -> bool:
        if not self._vertices:
            return False
        self._vertices.pop()
        return True

    def _near_start(self, pos: QPointF | None) -> bool:
        if pos is None or len(self._vertices) < 3:
            return False
        off = pos - self._vertices[0]
        return math.hypot(off.x(), off.y()) <= self.CLOSE_DIST * self.canvas.pixel_size()

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        if event.button() == Qt.MouseButton.RightButton:
            self.commit_pending()
        elif event.button() == Qt.MouseButton.LeftButton:
            pos = self._image_pos(event)
            if self._near_start(pos):
                self.commit_pending()
            else:
                self._vertices.append(pos)

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        if self._vertices:
            self._hover = self._image_pos(event)
            self.canvas.update_selection_overlay()

    def mouse_double_click_event(self, event: QMouseEvent) -> None:
        # The first click of the pair already added its corner, or closed the polygon.
        if self._vertices:
            self.commit_pending()

    def key_press_event(self, event: QKeyEvent) -> None:
        if not self._vertices:
            return
        if event.key() == Qt.Key.Key_Escape:
            self._reset()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit_pending()
        else:
            return
        event.accept()

    def has_overlay(self) -> bool:
        return bool(self._vertices)

    def has_pending(self) -> bool:
        return len(self._vertices) >= 3

    def paint_overlay(self, painter: QPainter) -> None:
        points = list(self._vertices)
        if self._near_start(self._hover):
            points.append(self._vertices[0])
        elif self._hover is not None:
            points.append(self._hover)
        if self._fill_mode != FILL_OUTLINE:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._colors()[1])
            painter.drawPolygon(QPolygonF(points))
        if self._fill_mode != FILL_FILL:
            painter.setPen(self._make_pen())
            painter.drawPolyline(QPolygonF(points))

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        corners = self._vertices + ([self._hover] if self._hover is not None else [])
        painter.setPen(QPen(ACCENT, 0, Qt.PenStyle.DashLine))
        painter.drawPolyline(QPolygonF(corners))
        closing = self._near_start(self._hover)
        for i, vertex in enumerate(self._vertices):
            highlight = closing and i == 0
            painter.setPen(QPen(QColor(0, 160, 0) if highlight else ACCENT, 0))
            painter.setBrush(QColor(0, 200, 0) if highlight else Qt.GlobalColor.white)
            radius = (5 if highlight else 3) * px
            painter.drawEllipse(vertex, radius, radius)
