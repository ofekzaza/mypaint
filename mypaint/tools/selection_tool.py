from collections.abc import Callable

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from mypaint.services.theme_service import theme

from .base_tool import HANDLE_CURSORS, BaseTool, drag_rect_handle, handle_points

ARROW_KEYS = {
    Qt.Key.Key_Left: QPoint(-1, 0),
    Qt.Key.Key_Right: QPoint(1, 0),
    Qt.Key.Key_Up: QPoint(0, -1),
    Qt.Key.Key_Down: QPoint(0, 1),
}


def _rect_path(rect: QRect) -> QPainterPath:
    path = QPainterPath()
    path.addRect(QRectF(rect))
    return path


class SelectionTool(BaseTool):
    """Rectangular / free-form selection.

    The image is left alone while a selection floats: the selected pixels are copied out, and
    only commit_pending() clears the place they came from and draws them where they are now.
    Selecting something and then deselecting it is therefore never a change.
    """

    MODE_RECT = "rect"
    MODE_FREEFORM = "freeform"

    def __init__(self, canvas_widget, mode: str = MODE_RECT):
        super().__init__(canvas_widget)
        self._mode = mode
        self._transparent_select = False

        self._selecting = False
        self._start_point = QPoint()
        self._current_point = QPoint()
        self._freeform_path: list[QPoint] = []

        self._has_selection = False
        self._selection_rect = QRect()
        # Selected pixels: as picked up, and stretched to the size of _selection_rect
        self._source: QImage | None = None
        self._content: QImage | None = None
        self._rendered: QImage | None = None
        self._rendered_without = QColor()  # the color made see-through in _rendered
        # Area of the image the selection was taken from. None for pasted content.
        self._origin_path: QPainterPath | None = None
        self._origin_rect = QRect()
        self._transformed = False
        # Set while the last change to the image was made just to fit this selection
        self._joined_revision: int | None = None

        self._moving = False
        self._resize_handle = -1
        self._drag_start = QPoint()
        self._drag_rect = QRect()

    def name(self) -> str:
        return f"Selection ({self._mode})"

    def set_transparent(self, enabled: bool) -> None:
        self._transparent_select = enabled
        self._rendered = None
        self.canvas.update_selection_overlay()

    def has_selection(self) -> bool:
        return self._has_selection

    def selection_rect(self) -> QRect:
        return QRect(self._selection_rect)

    def selection_size(self) -> QSize:
        if self._selecting:
            return self._marquee_rect().size()
        return self._selection_rect.size() if self._has_selection else QSize()

    # --- Selection state -----------------------------------------------------------------

    def reset_selection(self) -> None:
        self._selecting = False
        self._freeform_path = []
        self._has_selection = False
        self._selection_rect = QRect()
        self._source = self._content = self._rendered = None
        self._origin_path = None
        self._joined_revision = None
        self._transformed = False
        self._moving = False
        self._resize_handle = -1
        self.canvas.update_selection_overlay()

    def _float(self, image: QImage, rect: QRect, origin: QPainterPath | None) -> None:
        self.reset_selection()
        self._source = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        self._content = self._source
        self._selection_rect = QRect(rect)
        self._origin_path = origin
        self._origin_rect = QRect(rect)
        self._has_selection = True
        self.canvas.update_selection_overlay()

    def _select_path(self, path: QPainterPath) -> None:
        """Select the pixels of the image inside `path`."""
        image = self.canvas.image()
        rect = path.boundingRect().toAlignedRect().intersected(image.rect())
        if rect.isEmpty():
            self.reset_selection()
            return
        content = QImage(rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
        content.fill(Qt.GlobalColor.transparent)
        painter = QPainter(content)
        painter.translate(-rect.topLeft())
        painter.setClipPath(path)
        painter.drawImage(0, 0, image)
        painter.end()
        self._float(content, rect, path)

    def _is_changed(self) -> bool:
        return self._has_selection and (
            self._origin_path is None
            or self._transformed
            or self._selection_rect != self._origin_rect
        )

    def _clear_origin(self, painter: QPainter) -> None:
        if self._origin_path is None:
            return
        painter.save()
        painter.setClipPath(self._origin_path)
        painter.fillRect(self._origin_rect, self.canvas.color2)
        painter.restore()

    def _rendered_content(self) -> QImage:
        """The floating pixels, with color 2 made see-through for transparent selections."""
        if not self._transparent_select:
            return self._content
        if self._rendered is None or self._rendered_without != self.canvas.color2:
            size = self._content.size()
            self._rendered_without = QColor(self.canvas.color2)
            keep = QImage(size, QImage.Format.Format_ARGB32)
            keep.fill(Qt.GlobalColor.black)
            without = self._rendered_without.rgba()
            argb = self._content.convertToFormat(QImage.Format.Format_ARGB32)
            keep.setAlphaChannel(argb.createMaskFromColor(without, Qt.MaskMode.MaskOutColor))
            self._rendered = self._content.copy()
            painter = QPainter(self._rendered)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            painter.drawImage(0, 0, keep)
            painter.end()
        return self._rendered

    def _paint_moved(self, painter: QPainter) -> None:
        self._clear_origin(painter)
        painter.drawImage(self._selection_rect.topLeft(), self._rendered_content())

    def commit_pending(self) -> None:
        if self._is_changed():
            self.canvas.push_undo(self._joined_revision)
            painter = QPainter(self.canvas.image())
            self._paint_moved(painter)
            painter.end()
            self.canvas.update_image_item()
        if self._has_selection or self._selecting:
            self.reset_selection()

    def undo_pending(self) -> bool:
        undone = self._selecting or self._is_changed()
        if self._grew_canvas():
            undone = False  # goes on to undo that as well
        self.reset_selection()
        return undone

    def _grew_canvas(self) -> bool:
        joined = self._joined_revision
        return joined is not None and joined == self.canvas.revision()

    # --- Commands ------------------------------------------------------------------------

    def select_all(self) -> None:
        self.commit_pending()
        self._select_path(_rect_path(self.canvas.image().rect()))

    def invert_selection(self) -> None:
        selected = QPainterPath()
        if self._has_selection:
            selected = _rect_path(self._selection_rect)
            if self._origin_path is not None and not self._is_changed():
                selected = self._origin_path
        self.commit_pending()
        self._select_path(_rect_path(self.canvas.image().rect()).subtracted(selected))

    def copy_selection(self) -> QImage | None:
        return self._content.copy() if self._has_selection else None

    def cut_selection(self) -> QImage | None:
        content = self.copy_selection()
        self.delete_selection()
        return content

    def delete_selection(self) -> None:
        if not self._has_selection:
            return
        if self._origin_path is not None:
            self.canvas.push_undo()
            painter = QPainter(self.canvas.image())
            self._clear_origin(painter)
            painter.end()
            self.canvas.update_image_item()
        self._drop()

    def _drop(self) -> None:
        """Forget what is floating, and the room made for it."""
        if self._grew_canvas():
            self.canvas.undo()
        else:
            self.reset_selection()

    def paste_selection(self, image: QImage) -> None:
        """Float `image` in the middle of the visible part of the canvas, growing it to fit."""
        self.commit_pending()
        size = self.canvas.image().size()
        needed = size.expandedTo(image.size())
        if needed != size:
            self.canvas.resize_canvas(needed.width(), needed.height())
        bounds = self.canvas.image().rect()
        visible = self.canvas.visible_image_rect()
        center = (bounds if visible.isEmpty() else visible).center()
        rect = QRect(QPoint(), image.size())
        rect.moveCenter(center)
        rect.moveLeft(max(0, min(rect.left(), bounds.width() - rect.width())))
        rect.moveTop(max(0, min(rect.top(), bounds.height() - rect.height())))
        self._float(image, rect, None)
        if needed != size:
            self._joined_revision = self.canvas.revision()

    def transform_selection(self, operation: Callable[[QImage], QImage]) -> None:
        """Flip or rotate just the selected pixels around their centre."""
        if not self._has_selection:
            return
        center = self._selection_rect.center()
        self._source = operation(self._source)
        rect = QRect(QPoint(), operation(self._content).size())
        rect.moveCenter(center)
        self._selection_rect = rect
        self._transformed = True
        self._rescale()

    def _rescale(self) -> None:
        # Always from the source, so resizing back and forth does not degrade the picture
        size = self._selection_rect.size()
        if self._source.size() == size:
            self._content = self._source
        else:
            mode = (
                Qt.TransformationMode.FastTransformation
                if self._transparent_select
                else Qt.TransformationMode.SmoothTransformation
            )
            self._content = self._source.scaled(
                size, Qt.AspectRatioMode.IgnoreAspectRatio, mode
            ).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        self._rendered = None
        self.canvas.update_selection_overlay()

    # --- Input ---------------------------------------------------------------------------

    def has_handle_at(self, event: QMouseEvent) -> bool:
        return self._has_selection and self._handle_at(event) >= 0

    def _handle_at(self, event: QMouseEvent) -> int:
        return self._rect_handle_at(QRectF(self._selection_rect), event)

    def _marquee_rect(self) -> QRect:
        a, b = self._start_point, self._current_point
        return QRect(
            QPoint(min(a.x(), b.x()), min(a.y(), b.y())),
            QPoint(max(a.x(), b.x()), max(a.y(), b.y())),
        ).intersected(self.canvas.image().rect())

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        pos = self._current_pos

        if event.button() == Qt.MouseButton.RightButton:
            self.commit_pending()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self._has_selection:
            self._drag_start = pos
            self._drag_rect = QRect(self._selection_rect)
            self._resize_handle = self._handle_at(event)
            if self._resize_handle >= 0:
                return
            if self._selection_rect.contains(pos):
                self._moving = True
                return
            self.commit_pending()

        self._selecting = True
        self._start_point = pos
        self._current_point = pos
        self._freeform_path = [pos]

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        pos = self._current_pos

        if self._resize_handle >= 0:
            delta = QPointF(pos - self._drag_start)
            new_rect = drag_rect_handle(QRectF(self._drag_rect), self._resize_handle, delta)
            rect = new_rect.toRect()
            rect.setSize(rect.size().expandedTo(QSize(1, 1)))
            if rect != self._selection_rect:
                self._selection_rect = rect
                self._rescale()
        elif self._moving:
            self._selection_rect = self._drag_rect.translated(pos - self._drag_start)
            self.canvas.update_selection_overlay()
        elif self._selecting:
            self._current_point = pos
            self._freeform_path.append(pos)
        elif self._has_selection:
            handle = self._handle_at(event)
            if handle >= 0:
                self.canvas.setCursor(HANDLE_CURSORS[handle])
            elif self._selection_rect.contains(pos):
                self.canvas.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
            else:
                self.canvas.setCursor(self.cursor())

    def mouse_release_event(self, event: QMouseEvent) -> None:
        super().mouse_release_event(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._moving = False
        self._resize_handle = -1
        if not self._selecting:
            return

        self._selecting = False
        if self._mode == self.MODE_RECT:
            if self._start_point != self._current_point:
                self._select_path(_rect_path(self._marquee_rect()))
        elif len(self._freeform_path) >= 3:
            path = QPainterPath()
            path.addPolygon(QPolygonF([QPointF(p) for p in self._freeform_path]))
            path.closeSubpath()
            self._select_path(path)
        self._freeform_path = []

    def key_press_event(self, event: QKeyEvent) -> None:
        key = event.key()
        if self._selecting and key == Qt.Key.Key_Escape:
            self.reset_selection()
            event.accept()
        if not self._has_selection:
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selection()
        elif key == Qt.Key.Key_Escape:
            self._drop()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit_pending()
        elif key in ARROW_KEYS:
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self._selection_rect.translate(ARROW_KEYS[key] * step)
        else:
            return
        event.accept()

    # --- Painting ------------------------------------------------------------------------

    def has_overlay(self) -> bool:
        return self._is_changed()

    def paint_overlay(self, painter: QPainter) -> None:
        self._paint_moved(painter)

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        if self._selecting:
            if self._mode == self.MODE_RECT:
                self._paint_frame(painter, QRectF(self._marquee_rect()))
            else:
                inside = theme().accent
                inside.setAlpha(30)
                painter.setPen(QPen(theme().accent, 0, Qt.PenStyle.DashLine))
                painter.setBrush(QBrush(inside))
                painter.drawPolygon(QPolygonF([QPointF(p) for p in self._freeform_path]))
        elif self._has_selection:
            if self._origin_path is not None and not self._is_changed():
                painter.setPen(QPen(theme().accent, 0, Qt.PenStyle.DashLine))
                painter.drawPath(self._origin_path)
            rect = QRectF(self._selection_rect)
            self._paint_frame(painter, rect)
            self._paint_handles(painter, handle_points(rect, px).values(), px)
