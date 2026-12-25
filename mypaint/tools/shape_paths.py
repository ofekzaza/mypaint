"""Outlines of the shapes in the gallery, each filling the box it is given."""

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath, QPolygonF

Points = list[tuple[float, float]]


def _polygon(rect: QRectF, points: Points) -> QPainterPath:
    """Points from (0, 0), the top left corner of the box, to (1, 1), the bottom right one."""
    path = QPainterPath()
    path.addPolygon(
        QPolygonF(
            [QPointF(rect.x() + x * rect.width(), rect.y() + y * rect.height()) for x, y in points]
        )
    )
    path.closeSubpath()
    return path


def _stretched(points: Points) -> Points:
    """The same points, scaled to touch all four sides of the box."""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    return [((x - min(xs)) / width, (y - min(ys)) / height) for x, y in points]


def _regular(corners: int, start: float = -90) -> Points:
    angles = [math.radians(start + 360 * i / corners) for i in range(corners)]
    return _stretched([(math.cos(a), math.sin(a)) for a in angles])


def _star(tips: int, inner: float) -> Points:
    points = []
    for i in range(tips * 2):
        angle = math.radians(-90 + 180 * i / tips)
        radius = inner if i % 2 else 1.0
        points.append((radius * math.cos(angle), radius * math.sin(angle)))
    return _stretched(points)


POLYGONS: dict[str, Points] = {
    "triangle": [(0.5, 0), (1, 1), (0, 1)],
    "right_triangle": [(0, 0), (1, 1), (0, 1)],
    "diamond": [(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)],
    "pentagon": _regular(5),
    "hexagon": _regular(6, 0),
    "star4": _star(4, 0.38),
    "star5": _star(5, 0.382),
    "star6": _star(6, 0.577),
    "lightning": [
        (0.39, 0),
        (0.60, 0.28),
        (0.51, 0.32),
        (0.77, 0.55),
        (0.68, 0.60),
        (1, 1),
        (0.46, 0.69),
        (0.56, 0.63),
        (0.23, 0.45),
        (0.35, 0.38),
        (0, 0.18),
    ],
}


def _arrow(rect: QRectF, dx: int, dy: int) -> QPainterPath:
    """Block arrow. Its head keeps its angle instead of being stretched with the box."""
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
    path = QPainterPath()
    path.addPolygon(
        QPolygonF(
            [
                center + QPointF(along * dx - across * dy, along * dy + across * dx)
                for along, across in outline
            ]
        )
    )
    path.closeSubpath()
    return path


def _heart(rect: QRectF) -> QPainterPath:
    def at(x: float, y: float) -> QPointF:
        return QPointF(rect.x() + x * rect.width(), rect.y() + y * rect.height())

    path = QPainterPath(at(0.5, 0.22))
    path.cubicTo(at(0.42, 0.06), at(0.33, 0), at(0.25, 0))
    path.cubicTo(at(0.1, 0), at(0, 0.13), at(0, 0.3))
    path.cubicTo(at(0, 0.58), at(0.3, 0.76), at(0.5, 1))
    path.cubicTo(at(0.7, 0.76), at(1, 0.58), at(1, 0.3))
    path.cubicTo(at(1, 0.13), at(0.9, 0), at(0.75, 0))
    path.cubicTo(at(0.67, 0), at(0.58, 0.06), at(0.5, 0.22))
    path.closeSubpath()
    return path


def _callout(rect: QRectF, oval: bool) -> QPainterPath:
    """Speech bubble with its tail at the bottom left."""
    body = QRectF(rect.x(), rect.y(), rect.width(), rect.height() * 0.78)
    bubble = QPainterPath()
    if oval:
        bubble.addEllipse(body)
    else:
        radius = min(body.width(), body.height()) * 0.2
        bubble.addRoundedRect(body, radius, radius)
    tail = _polygon(rect, [(0.24, 0.6), (0.5, 0.6), (0.16, 1)])
    return bubble.united(tail)


SHAPE_PATHS: dict[str, Callable[[QRectF], QPainterPath]] = {
    **{
        name: lambda rect, points=points: _polygon(rect, points)
        for name, points in POLYGONS.items()
    },
    "arrow_right": lambda rect: _arrow(rect, 1, 0),
    "arrow_left": lambda rect: _arrow(rect, -1, 0),
    "arrow_up": lambda rect: _arrow(rect, 0, -1),
    "arrow_down": lambda rect: _arrow(rect, 0, 1),
    "heart": _heart,
    "callout": lambda rect: _callout(rect, oval=False),
    "callout_oval": lambda rect: _callout(rect, oval=True),
}
