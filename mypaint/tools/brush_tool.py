import math
import random

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen

from .base_tool import StrokeTool

BRUSH_ROUND = "round"
BRUSH_CALLIGRAPHY = "calligraphy"
BRUSH_MARKER = "marker"
BRUSH_AIRBRUSH = "airbrush"
BRUSH_TYPES = (BRUSH_ROUND, BRUSH_CALLIGRAPHY, BRUSH_MARKER, BRUSH_AIRBRUSH)

MARKER_ALPHA = 110
SPRAY_INTERVAL = 25  # milliseconds, while the button is held
CURVE_STEPS = 4
PIECES_PER_CHUNK = 8


class BrushTool(StrokeTool):
    """Soft edged brushes.

    Except for the airbrush, a stroke is one path that is drawn again around the mouse with
    every move. Adding piece by piece instead would harden its edges, and show every joint of
    the see-through marker. The path is kept in chunks, so that only the ones near the mouse
    have to be drawn, however long the stroke gets.
    """

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget, size=5)
        self._brush_type = BRUSH_ROUND
        self._smooth = True
        self._points: list[QPointF] = []
        self._chunks: list[tuple[QPainterPath, QRectF]] = []  # each with the area it covers
        self._chunk_pieces = 0
        self._spray_timer = QTimer(self, interval=SPRAY_INTERVAL)
        self._spray_timer.timeout.connect(self._keep_spraying)

    def name(self) -> str:
        return "Brush"

    def brush_type(self) -> str:
        return self._brush_type

    def set_brush_type(self, brush_type: str) -> None:
        self._brush_type = brush_type
        self.canvas.viewport().update()

    def set_smooth(self, smooth: bool) -> None:
        self._smooth = smooth

    def _tip_radius(self) -> float:
        if self._brush_type == BRUSH_AIRBRUSH:
            return max(5, self._size * 2)
        return super()._tip_radius()

    def _color(self) -> QColor:
        color = super()._color()
        if self._brush_type == BRUSH_MARKER:
            color.setAlpha(MARKER_ALPHA)
        return color

    # --- Input ---------------------------------------------------------------------------

    def mouse_press_event(self, event: QMouseEvent) -> None:
        if not self._drawing:
            self._points = []
        super().mouse_press_event(event)
        if self._drawing and self._brush_type == BRUSH_AIRBRUSH:
            self._spray_timer.start()

    def _keep_spraying(self) -> None:
        if self._drawing:
            self._stroke(self._last_point, self._last_point)
        else:
            self._spray_timer.stop()

    # --- Painting ------------------------------------------------------------------------

    def _paint_stroke(self, painter: QPainter, p1: QPoint, p2: QPoint) -> None:
        if self._brush_type == BRUSH_AIRBRUSH:
            self._paint_spray(painter, p1, p2)
            return
        if not self._points or self._straight:
            self._points = [self._tip_center(p1)]
            self._chunks = []
        if p2 != p1:
            self._points.append(self._tip_center(p2))
            self._extend_path()

        # The last corner gets rounded once the next point is known, so it changes as well
        recent = self._points[-3:]
        margin = self._size / 2 + 2
        xs, ys = [p.x() for p in recent], [p.y() for p in recent]
        area = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
        area = area.adjusted(-margin, -margin, margin, margin).toAlignedRect()
        painter.setClipRect(area)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(area, Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, self._smooth)
        if self._brush_type == BRUSH_CALLIGRAPHY:
            self._paint_nib_path(painter, QRectF(area))
        else:
            self._paint_round_path(painter, QRectF(area))

    def _extend_path(self) -> None:
        """Add the newest finished piece, up to the middle between the last two points."""
        if len(self._points) == 2:
            start, control = self._points
            control = (start + control) / 2
            end = control
        else:
            a, control, c = self._points[-3:]
            start, end = (a + control) / 2, (control + c) / 2

        if not self._chunks or self._chunk_pieces == PIECES_PER_CHUNK:
            self._chunks.append((QPainterPath(start), QRectF()))
            self._chunk_pieces = 0
        self._chunk_pieces += 1
        path, _ = self._chunks[-1]
        if self._brush_type != BRUSH_CALLIGRAPHY:
            path.quadTo(control, end)
        else:
            previous = start
            for step in range(1, CURVE_STEPS + 1):
                t = step / CURVE_STEPS
                point = start * (1 - t) ** 2 + control * (2 * t * (1 - t)) + end * t**2
                self._add_nib_piece(path, previous, point)
                previous = point
        margin = self._size
        bounds = path.controlPointRect().adjusted(-margin, -margin, margin, margin)
        self._chunks[-1] = path, bounds

    def _path_near(self, area: QRectF) -> QPainterPath:
        """The stroke so far, without the parts that cannot touch `area`."""
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        for chunk, bounds in self._chunks:
            if bounds.intersects(area):
                path.addPath(chunk)
        return path

    def _last_finished(self) -> QPointF:
        """Where the finished part of the stroke ends."""
        last = self._points[-1]
        return last if len(self._points) == 1 else (self._points[-2] + last) / 2

    def _paint_round_path(self, painter: QPainter, area: QRectF) -> None:
        color, last = self._color(), self._points[-1]
        if len(self._points) == 1 and self._size == 1:
            painter.fillRect(QRectF(last.x() - 0.5, last.y() - 0.5, 1, 1), color)
            return
        if len(self._points) == 1:
            dot = QPainterPath()
            dot.addEllipse(last, self._size / 2, self._size / 2)
            painter.fillPath(dot, color)
            return
        path = self._path_near(area)
        path.moveTo(self._last_finished())
        path.lineTo(last)
        cap, join = Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        painter.strokePath(path, QPen(color, self._size, Qt.PenStyle.SolidLine, cap, join))

    def _add_nib_piece(self, path: QPainterPath, a: QPointF, b: QPointF) -> None:
        """What a slanted, slightly thick nib covers on the way from `a` to `b`."""
        length = self._size / 2 * math.sqrt(0.5)
        thickness = max(0.5, length * 0.15)
        move = b - a
        for nib in (QPointF(length, -length), QPointF(thickness, thickness)):
            if move.x() * nib.y() - move.y() * nib.x() < 0:
                nib = -nib  # all pieces turn the same way, so overlaps do not cancel out
            path.moveTo(a + nib)
            for corner in (b + nib, b - nib, a - nib):
                path.lineTo(corner)
            path.closeSubpath()

    def _paint_nib_path(self, painter: QPainter, area: QRectF) -> None:
        path = self._path_near(area)
        last = self._points[-1]
        if len(self._points) == 1:
            # Standing still covers nothing, so a click moves the nib just a little
            step = QPointF(0.5, 0.5)
            self._add_nib_piece(path, last - step, last + step)
        else:
            self._add_nib_piece(path, self._last_finished(), last)
        painter.fillPath(path, self._color())

    def _paint_spray(self, painter: QPainter, p1: QPoint, p2: QPoint) -> None:
        radius = self._tip_radius()
        way = QPointF(p2 - p1)
        steps = max(1, round(math.hypot(way.x(), way.y()) / (radius / 2)))
        painter.setPen(QPen(self._color(), 1))
        for step in range(1, steps + 1):
            center = QPointF(p1) + way * (step / steps)
            for _ in range(round(radius * 2)):
                angle = random.uniform(0, 2 * math.pi)
                distance = random.uniform(0, radius)
                painter.drawPoint(
                    round(center.x() + distance * math.cos(angle)),
                    round(center.y() + distance * math.sin(angle)),
                )
