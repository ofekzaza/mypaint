import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QResizeEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QScrollBar,
)

from mypaint.canvas.image_buffer import ImageBuffer
from mypaint.canvas.undo_manager import UndoManager
from mypaint.services.file_service import can_open
from mypaint.services.theme_service import theme

ZOOM_LEVELS = [10, 25, 50, 100, 200, 400, 800, 1600, 3200]
PIXEL_GRID_ZOOM = 800
WHEEL_NOTCH = 120

# Screen pixels
CANVAS_HANDLE_SIZE = 8
CANVAS_HANDLE_GAP = 6
CANVAS_HANDLE_REACH = 3  # extra room around a handle that still grabs it
CANVAS_MARGIN = 18

PAPER = QColor(255, 255, 255)  # shows through see-through parts of the picture


class QuietScrollBar(QScrollBar):
    """Keeps its place but shows nothing while there is nothing to scroll."""

    def paintEvent(self, event) -> None:
        if self.minimum() == self.maximum():
            QPainter(self).fillRect(self.rect(), theme().workspace)
        else:
            super().paintEvent(event)


class CanvasWidget(QGraphicsView):
    color1_changed = Signal(QColor)
    color2_changed = Signal(QColor)
    status_coords = Signal(int, int, int, int)  # x, y, selection width, selection height
    zoom_changed = Signal(float)
    image_changed = Signal()  # pixels, size, file path or saved state changed
    view_changed = Signal()  # scrolled, zoomed or resized
    file_dropped = Signal(str)
    mouse_moved = Signal(object)  # position in the viewport, None when the mouse left

    def __init__(self, parent=None):
        super().__init__(parent)

        self._buffer = ImageBuffer(800, 600)
        self._undo = UndoManager()

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self._image_item = QGraphicsPixmapItem()
        self._image_item.setZValue(0)
        self._scene.addItem(self._image_item)

        self._preview_pixmap = QPixmap()
        self._preview_item = QGraphicsPixmapItem()
        self._preview_item.setZValue(2)
        self._scene.addItem(self._preview_item)

        self._selection_overlay_item = QGraphicsPixmapItem()
        self._selection_overlay_item.setZValue(3)
        self._scene.addItem(self._selection_overlay_item)

        self._color1 = QColor(0, 0, 0)
        self._color2 = QColor(255, 255, 255)
        self._zoom_level = 100.0
        self._fit_to_window = False
        self._file_path: str | None = None

        self._panning = False
        self._space_held = False
        self._show_grid = True
        self._pan_start = QPoint()
        self._status_pos = QPoint()
        self._mouse_pos: QPointF | None = None  # viewport position, None when outside
        self._wheel_delta = 0

        self._active_tool = None
        self._tools: dict[str, object] = {}

        # Canvas edge handles
        self._resize_hover: str | None = None
        self._resize_drag_handle: str | None = None
        self._resize_drag_start = QPointF()
        self._resize_preview_rect: QRect | None = None

        self.setup_view()
        self._image_replaced()

    def setup_view(self) -> None:
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        # set_zoom() does its own anchoring
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.setOptimizationFlag(QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing, True)

        # Always there: bars that come and go would move the picture while it is resized
        self.setHorizontalScrollBar(QuietScrollBar(Qt.Orientation.Horizontal))
        self.setVerticalScrollBar(QuietScrollBar(Qt.Orientation.Vertical))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._update_background()
        theme().changed.connect(self._update_background)

    def _update_background(self) -> None:
        self.setBackgroundBrush(QBrush(theme().workspace))

    # --- Tools ---------------------------------------------------------------------------

    def register_tool(self, name: str, tool) -> None:
        self._tools[name] = tool

    def set_active_tool(self, name: str) -> None:
        if self._active_tool:
            self._active_tool.deactivate()
        self._active_tool = self._tools.get(name)
        if self._active_tool:
            self._active_tool.activate()
        self.update_selection_overlay()

    def active_tool(self):
        return self._active_tool

    def commit_pending(self) -> None:
        """Make the image match what is on screen (floating shapes, text, selections)."""
        if self._active_tool:
            self._active_tool.commit_pending()

    def _reset_cursor(self) -> None:
        if self._space_held:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif self._active_tool:
            self.setCursor(self._active_tool.cursor())
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    @property
    def color1(self) -> QColor:
        return self._color1

    @color1.setter
    def color1(self, color: QColor) -> None:
        new_c = QColor(color)
        if self._color1 == new_c:
            return
        self._color1 = new_c
        self.color1_changed.emit(self._color1)
        self.update_selection_overlay()

    @property
    def color2(self) -> QColor:
        return self._color2

    @color2.setter
    def color2(self, color: QColor) -> None:
        new_c = QColor(color)
        if self._color2 == new_c:
            return
        self._color2 = new_c
        self.color2_changed.emit(self._color2)
        self.update_selection_overlay()

    # --- Image ---------------------------------------------------------------------------

    def image(self) -> QImage:
        return self._buffer.image

    def push_undo(self, join: int | None = None) -> None:
        """Remember the current image. Call this right before changing it.

        If the latest change has the revision `join`, the coming one becomes part of it.
        """
        if join is None or join != self.revision():
            self._undo.push_state(self._buffer.image)

    def revision(self) -> int:
        return self._undo.revision()

    def apply_image(self, image: QImage) -> None:
        """Replace the image as one undoable step."""
        self.push_undo()
        self._buffer.image = image
        self._image_replaced()

    def _image_replaced(self) -> None:
        self.clear_preview()
        self.update_image_item()

    def update_image_item(self) -> None:
        old_size = self._image_item.pixmap().size()
        self._image_item.setPixmap(QPixmap.fromImage(self._buffer.image))
        if self._buffer.size() != old_size:
            self._update_scene_rect()
        if self._fit_to_window:
            self._apply_fit()
        self.viewport().update()
        self.image_changed.emit()

    def commit_drawing(self) -> None:
        """Merge the preview layer into the image as one undoable step."""
        self.push_undo()
        painter = QPainter(self._buffer.image)
        painter.drawPixmap(0, 0, self._preview_pixmap)
        painter.end()
        self._image_replaced()

    def resize_canvas(self, new_width: int, new_height: int) -> None:
        """Change the canvas size without scaling the picture."""
        self.push_undo()
        self._buffer.set_bounds(QRect(0, 0, new_width, new_height), self._color2)
        self._image_replaced()

    def crop_image(self, rect: QRect, join: int | None = None) -> None:
        rect = rect.intersected(self._buffer.rect())
        if rect.isEmpty():
            return
        self.push_undo(join)
        self._buffer.set_bounds(rect, self._color2)
        self._image_replaced()

    def _do_resize_to(self, new_rect: QRect) -> None:
        old_rect = self._buffer.rect()
        if new_rect == old_rect or new_rect.isEmpty():
            return
        # What is on screen now, seen from the new top left corner
        origin = new_rect.topLeft()
        origin_on_screen = self.mapFromScene(QPointF(origin))
        view = self.mapToScene(self.viewport().rect()).boundingRect().translated(-origin)

        self.push_undo()
        self._buffer.set_bounds(new_rect, self._color2)
        self._image_replaced()

        if not self._fit_to_window:
            # Leave everything where it is instead of centering the new size, so the edge
            # stays where it was dropped. Lasts until the next zoom or size change.
            self._scene.setSceneRect(self._scene.sceneRect().united(view))
            self._scroll_by(self.mapFromScene(0, 0) - origin_on_screen)

    def new_image(self, width: int = 800, height: int = 600) -> None:
        self.commit_pending()
        self._buffer = ImageBuffer(width, height)
        self._undo.clear()
        self._file_path = None
        self._image_replaced()

    def load_image(self, image: QImage, file_path: str | None = None, saved: bool = True) -> None:
        self.commit_pending()
        self._buffer.image = image
        self._undo.clear()
        if not saved:
            self._undo.mark_unsaved()
        self._file_path = file_path
        self._image_replaced()
        self.set_zoom(100)
        if image.width() > self.viewport().width() or image.height() > self.viewport().height():
            self.fit_to_window()

    def set_file_path(self, path: str) -> None:
        """Where the picture will be saved, although it is not there yet."""
        self._file_path = path
        self.image_changed.emit()

    def is_dirty(self) -> bool:
        return self._undo.is_dirty()

    def has_unsaved_work(self) -> bool:
        """Like is_dirty(), but also counts what is still floating."""
        return self.is_dirty() or bool(self._active_tool and self._active_tool.has_pending())

    def file_path(self) -> str | None:
        return self._file_path

    def mark_saved(self, path: str) -> None:
        self._file_path = path
        self._undo.mark_saved()
        self.image_changed.emit()

    def can_undo(self) -> bool:
        tool = self._active_tool
        return self._undo.can_undo() or bool(tool and (tool.has_overlay() or tool.has_pending()))

    def can_redo(self) -> bool:
        return self._undo.can_redo() or bool(self._active_tool and self._active_tool.can_redo())

    def undo(self) -> None:
        # Something still floating is the most recent thing the user did, so undo that first.
        if self._active_tool and self._active_tool.undo_pending():
            self.update_selection_overlay()
            return
        image = self._undo.undo(self._buffer.image)
        if image is not None:
            self._buffer.image = image
            self._image_replaced()

    def redo(self) -> None:
        if self._active_tool and self._active_tool.redo_pending():
            self.update_selection_overlay()
            return
        self.commit_pending()
        image = self._undo.redo(self._buffer.image)
        if image is not None:
            self._buffer.image = image
            self._image_replaced()

    # --- Preview layers ------------------------------------------------------------------

    @property
    def preview_pixmap(self) -> QPixmap:
        return self._preview_pixmap

    def clear_preview(self) -> None:
        self._preview_pixmap = QPixmap(self._buffer.size())
        self._preview_pixmap.fill(Qt.GlobalColor.transparent)
        self._preview_item.setPixmap(self._preview_pixmap)

    def update_preview(self) -> None:
        self._preview_item.setPixmap(self._preview_pixmap)
        self.update_selection_overlay()

    def update_selection_overlay(self) -> None:
        pixmap = QPixmap()
        if self._active_tool and self._active_tool.has_overlay():
            pixmap = QPixmap(self._buffer.size())
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            self._active_tool.paint_overlay(painter)
            painter.end()
        self._selection_overlay_item.setPixmap(pixmap)
        self.viewport().update()
        self._emit_status()

    # --- View ----------------------------------------------------------------------------

    def pixel_size(self) -> float:
        """Size of one screen pixel in image pixels."""
        return 100.0 / self._zoom_level

    def hover_pos(self) -> QPoint | None:
        """Image pixel under the mouse, or None when it is elsewhere."""
        return None if self._mouse_pos is None else self.map_scene_to_image(self._mouse_pos)

    def map_to_image(self, viewport_pos: QPointF) -> QPointF:
        """Exact position in image coordinates. Mouse positions are not always whole pixels."""
        transform, _ = self.viewportTransform().inverted()
        return transform.map(QPointF(viewport_pos))

    def map_scene_to_image(self, viewport_pos: QPointF | QPoint) -> QPoint:
        """The image pixel at a position in the viewport."""
        pos = self.map_to_image(viewport_pos)
        return QPoint(math.floor(pos.x()), math.floor(pos.y()))

    def visible_image_rect(self) -> QRect:
        """The part of the image currently on screen."""
        view = self.mapToScene(self.viewport().rect()).boundingRect().toRect()
        return view.intersected(self._buffer.rect())

    def center_on(self, pos: QPointF) -> None:
        """Bring an image position to the middle of the view, as far as it scrolls."""
        self._scroll_by(self.mapFromScene(pos) - self.viewport().rect().center())

    def set_grid_visible(self, visible: bool) -> None:
        self._show_grid = visible
        self.viewport().update()

    def zoom_level(self) -> float:
        return self._zoom_level

    def _update_scene_rect(self) -> None:
        margin = CANVAS_MARGIN * self.pixel_size()
        rect = QRectF(self._buffer.rect())
        self._scene.setSceneRect(rect.adjusted(-margin, -margin, margin, margin))

    def _scroll_by(self, delta: QPoint) -> None:
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + delta.x())
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() + delta.y())

    def set_zoom(self, zoom_level: float) -> None:
        self._fit_to_window = False
        self._set_zoom_level(max(ZOOM_LEVELS[0], min(ZOOM_LEVELS[-1], zoom_level)))

    def _set_zoom_level(self, zoom_level: float) -> None:
        viewport = self.viewport()
        if viewport.underMouse():
            anchor = viewport.mapFromGlobal(self.cursor().pos())
        else:
            anchor = viewport.rect().center()
        anchor_scene = self.mapToScene(anchor)

        self._zoom_level = zoom_level
        # Leaving out pixels makes text and thin lines in screenshots unreadable
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, zoom_level < 100)
        factor = zoom_level / 100.0
        self.setTransform(QTransform.fromScale(factor, factor))
        self._update_scene_rect()

        # Keep the point under the mouse where it was
        self._scroll_by(self.mapFromScene(anchor_scene) - anchor)

        viewport.update()
        self.zoom_changed.emit(self._zoom_level)
        self.view_changed.emit()

    def zoom_in(self) -> None:
        for z in ZOOM_LEVELS:
            if z > self._zoom_level:
                self.set_zoom(z)
                return

    def zoom_out(self) -> None:
        for z in reversed(ZOOM_LEVELS):
            if z < self._zoom_level:
                self.set_zoom(z)
                return

    def actual_pixels(self) -> None:
        self.set_zoom(100)

    def fit_to_window(self) -> None:
        self._fit_to_window = True
        self._apply_fit()

    def _apply_fit(self) -> None:
        room = 2 * CANVAS_MARGIN + 2
        width = max(1, self.viewport().width() - room)
        height = max(1, self.viewport().height() - room)
        zoom = 100.0 * min(width / self._buffer.width(), height / self._buffer.height())
        zoom = max(1.0, min(ZOOM_LEVELS[-1], zoom))
        if zoom != self._zoom_level:
            self._set_zoom_level(zoom)

    # --- Canvas edge handles -------------------------------------------------------------

    def _canvas_handles(self) -> list[tuple[str, QRectF]]:
        """Handles just outside the image, so they never cover something you want to draw on."""
        px = self.pixel_size()
        w = float(self._buffer.width())
        h = float(self._buffer.height())
        gap = (CANVAS_HANDLE_GAP + CANVAS_HANDLE_SIZE / 2) * px
        size = CANVAS_HANDLE_SIZE * px
        centers = [
            ("top", w / 2, -gap),
            ("bottom", w / 2, h + gap),
            ("left", -gap, h / 2),
            ("right", w + gap, h / 2),
            ("bottom_right", w + gap, h + gap),
        ]
        return [
            (name, QRectF(cx - size / 2, cy - size / 2, size, size)) for name, cx, cy in centers
        ]

    def _resize_handle_at(self, event: QMouseEvent) -> str | None:
        if self._active_tool and self._active_tool.has_handle_at(event):
            return None
        scene_pos = self.map_to_image(event.position())
        reach = CANVAS_HANDLE_REACH * self.pixel_size()
        for name, rect in self._canvas_handles():
            if rect.adjusted(-reach, -reach, reach, reach).contains(scene_pos):
                return name
        return None

    def _update_resize_drag(self, scene_pos: QPointF) -> None:
        left, top = 0, 0
        right, bottom = self._buffer.width(), self._buffer.height()
        # How far the mouse went, not where it is: the handle is some way off the edge
        moved = scene_pos - self._resize_drag_start
        dx, dy = round(moved.x()), round(moved.y())
        handle = self._resize_drag_handle

        if handle == "left":
            left = min(dx, right - 1)
        if handle in ("right", "bottom_right"):
            right = max(right + dx, 1)
        if handle == "top":
            top = min(dy, bottom - 1)
        if handle in ("bottom", "bottom_right"):
            bottom = max(bottom + dy, 1)

        self._resize_preview_rect = QRect(left, top, right - left, bottom - top)
        self.viewport().update()

    def _end_resize_drag(self) -> None:
        self._resize_drag_handle = None
        self._resize_preview_rect = None
        self._reset_cursor()
        self.viewport().update()

    # --- Events --------------------------------------------------------------------------

    def _emit_status(self) -> None:
        if self._mouse_pos is not None:
            self._status_pos = self.map_scene_to_image(self._mouse_pos)
        pos = self._status_pos
        size = QSize()
        if self._resize_preview_rect is not None:
            size = self._resize_preview_rect.size()
        elif self._active_tool:
            size = self._active_tool.selection_size()
        self.status_coords.emit(pos.x(), pos.y(), size.width(), size.height())

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Leave:
            self._mouse_pos = None
            self.mouse_moved.emit(None)
            self.viewport().update()
        return super().viewportEvent(event)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.view_changed.emit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_scene_rect()
        if self._fit_to_window:
            self._apply_fit()
        self.view_changed.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            # Smooth wheels and touchpads send many small steps; 120 is one notch
            delta = event.angleDelta().y()
            if delta * self._wheel_delta < 0:
                self._wheel_delta = 0
            self._wheel_delta += delta
            while abs(self._wheel_delta) >= WHEEL_NOTCH:
                if self._wheel_delta > 0:
                    self.zoom_in()
                    self._wheel_delta -= WHEEL_NOTCH
                else:
                    self.zoom_out()
                    self._wheel_delta += WHEEL_NOTCH
            event.accept()
        elif event.modifiers() & Qt.KeyboardModifier.ShiftModifier and event.angleDelta().y():
            self._scroll_by(QPoint(-event.angleDelta().y() // 2, 0))
            event.accept()
        else:
            super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()
        if self._resize_drag_handle is not None:
            return

        if event.button() == Qt.MouseButton.MiddleButton or self._space_held:
            self._panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        if event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.map_to_image(event.position())
            handle = self._resize_handle_at(event)
            if handle is not None:
                self.commit_pending()
                self._resize_drag_handle = handle
                self._resize_drag_start = scene_pos
                self._resize_preview_rect = self._buffer.rect()
                return

        if self._active_tool:
            self._active_tool.mouse_press_event(event)
            self.update_selection_overlay()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()
        viewport_pos = event.position().toPoint()
        scene_pos = self.map_to_image(event.position())
        self._mouse_pos = event.position()
        self.mouse_moved.emit(event.position())

        if self._resize_drag_handle is not None:
            self._update_resize_drag(scene_pos)
            self._emit_status()
            return

        if self._panning:
            delta = viewport_pos - self._pan_start
            self._pan_start = viewport_pos
            hsb = self.horizontalScrollBar()
            vsb = self.verticalScrollBar()
            hsb.setValue(hsb.value() - delta.x())
            vsb.setValue(vsb.value() - delta.y())
            return

        handle = None
        if event.buttons() == Qt.MouseButton.NoButton:
            handle = self._resize_handle_at(event)
        if handle != self._resize_hover:
            self._resize_hover = handle
            if handle in ("left", "right"):
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            elif handle in ("top", "bottom"):
                self.setCursor(Qt.CursorShape.SizeVerCursor)
            elif handle == "bottom_right":
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            else:
                self._reset_cursor()

        if self._active_tool and handle is None:
            self._active_tool.mouse_move_event(event)

        self.viewport().update()
        self._emit_status()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if self._resize_drag_handle is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                new_rect = self._resize_preview_rect
                self._end_resize_drag()
                self._do_resize_to(new_rect)
            return

        if self._panning:
            self._panning = False
            self._reset_cursor()
            return

        if self._active_tool:
            self._active_tool.mouse_release_event(event)
            self.update_selection_overlay()
        self._emit_status()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.accept()
        on_handle = self._resize_handle_at(event)
        if event.button() == Qt.MouseButton.MiddleButton or on_handle or self._space_held:
            self.mousePressEvent(event)
        elif self._active_tool:
            self._active_tool.mouse_double_click_event(event)
            self.update_selection_overlay()

    def event(self, event: QEvent) -> bool:
        # Let the tool take keys such as Delete before the menu shortcuts see them.
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and self._active_tool
            and self._active_tool.overrides_shortcut(event)
        ):
            event.accept()
            return True
        return super().event(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        if self._active_tool and self._active_tool.captures_tab():
            return False
        return super().focusNextPrevChild(forward)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        # Key events arrive accepted; ignore first so that only a tool using the key claims it.
        event.ignore()
        if self._resize_drag_handle is not None:
            if event.key() == Qt.Key.Key_Escape:
                self._end_resize_drag()
            event.accept()
            return
        if self._active_tool:
            self._active_tool.key_press_event(event)
            if event.isAccepted():
                self.update_selection_overlay()
                return
        if event.key() == Qt.Key.Key_Space:
            # Held down, it turns the mouse into a hand
            if not event.isAutoRepeat():
                self._space_held = True
                self._reset_cursor()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        self._release_space()
        super().focusOutEvent(event)

    def _release_space(self) -> None:
        if self._space_held:
            self._space_held = False
            self._reset_cursor()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._release_space()
        if self._active_tool:
            self._active_tool.key_release_event(event)
        super().keyReleaseEvent(event)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        px = self.pixel_size()
        frame = QRectF(self._buffer.rect())
        painter.fillRect(frame.adjusted(-px, -px, px, px), theme().border)
        painter.fillRect(frame, PAPER)

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        if self._show_grid and self._zoom_level >= PIXEL_GRID_ZOOM:
            self._draw_pixel_grid(painter, rect)

        if self._active_tool:
            painter.save()
            self._active_tool.paint_decorations(painter, self.pixel_size())
            painter.restore()

        if self._resize_preview_rect is not None:
            painter.setPen(QPen(theme().accent, 0, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(self._resize_preview_rect))

        painter.setPen(QPen(theme().text, 0))
        painter.setBrush(theme().accent)
        for _, handle_rect in self._canvas_handles():
            painter.drawRect(handle_rect)

    def _draw_pixel_grid(self, painter: QPainter, rect: QRectF) -> None:
        left = max(0, math.floor(rect.left()))
        top = max(0, math.floor(rect.top()))
        right = min(self._buffer.width(), math.ceil(rect.right()))
        bottom = min(self._buffer.height(), math.ceil(rect.bottom()))
        painter.setPen(QPen(QColor(128, 128, 128, 90), 0))
        for x in range(left, right + 1):
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
        for y in range(top, bottom + 1):
            painter.drawLine(QPointF(left, y), QPointF(right, y))

    # --- Drag and drop -------------------------------------------------------------------

    @staticmethod
    def _dropped_image_path(event) -> str | None:
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if can_open(path):
                return path
        return None

    def dragEnterEvent(self, event) -> None:
        if self._dropped_image_path(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    # QGraphicsView would hand this to the scene, which refuses the drop
    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event) -> None:
        path = self._dropped_image_path(event)
        if path:
            event.acceptProposedAction()
            self.file_dropped.emit(path)
