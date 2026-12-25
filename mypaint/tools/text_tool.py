import math
from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)

from mypaint.services.theme_service import theme

from .base_tool import HANDLE_CURSORS, BaseTool, handle_points

CLICK_SIZE = 5  # a smaller drag counts as a click
MIN_WIDTH = 30
DRAG_THRESHOLD = 3  # screen pixels

_Move = QTextCursor.MoveOperation
CARET_KEYS = {
    Qt.Key.Key_Left: (_Move.Left, _Move.WordLeft),
    Qt.Key.Key_Right: (_Move.Right, _Move.WordRight),
    Qt.Key.Key_Up: (_Move.Up, _Move.Up),
    Qt.Key.Key_Down: (_Move.Down, _Move.Down),
    Qt.Key.Key_Home: (_Move.StartOfLine, _Move.Start),
    Qt.Key.Key_End: (_Move.EndOfLine, _Move.End),
}


@dataclass(frozen=True)
class CharStyle:
    size: int
    bold: bool
    italic: bool
    underline: bool
    strikeout: bool
    color: int

    def to_format(self) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setFontPointSize(float(self.size))
        fmt.setFontWeight(QFont.Weight.Bold if self.bold else QFont.Weight.Normal)
        fmt.setFontItalic(self.italic)
        fmt.setFontUnderline(self.underline)
        fmt.setFontStrikeOut(self.strikeout)
        fmt.setForeground(QBrush(QColor.fromRgba(self.color)))
        return fmt


class TextTool(BaseTool):
    editing_started = Signal()
    editing_finished = Signal()

    MODE_NONE = 0
    MODE_CREATE = 1
    MODE_MOVE = 2
    MODE_RESIZE = 3

    def __init__(self, canvas_widget):
        super().__init__(canvas_widget)
        self._mode = self.MODE_NONE
        self._editing = False
        self._rect = QRectF()
        self._text = ""
        self._styles: list[CharStyle] = []  # one per character of _text
        self._cursor_pos = 0
        self._all_selected = False
        self._history: list[tuple[str, list[CharStyle], int]] = []
        self._future: list[tuple[str, list[CharStyle], int]] = []

        self._font = QFont("Sans", 12)
        self._bold = False
        self._italic = False
        self._underline = False
        self._strikeout = False
        self._background_mode = "transparent"

        self._resize_handle = -1
        self._press_pos = QPointF()
        self._press_rect = QRectF()
        self._dragged = False

    def name(self) -> str:
        return "Text"

    def cursor(self) -> QCursor:
        return QCursor(Qt.CursorShape.IBeamCursor)

    # --- Settings ------------------------------------------------------------------------

    def font(self) -> QFont:
        return QFont(self._font)

    def set_font(self, font: QFont) -> None:
        resized = font.pointSize() != self._font.pointSize()
        self._font = QFont(font)
        if resized:
            self._restyle(size=max(1, font.pointSize()))
        self._text_changed()

    def set_bold(self, bold: bool) -> None:
        self._bold = bold
        self._restyle(bold=bold)

    def set_italic(self, italic: bool) -> None:
        self._italic = italic
        self._restyle(italic=italic)

    def set_underline(self, underline: bool) -> None:
        self._underline = underline
        self._restyle(underline=underline)

    def set_strikeout(self, strikeout: bool) -> None:
        self._strikeout = strikeout
        self._restyle(strikeout=strikeout)

    def set_background_mode(self, mode: str) -> None:
        self._background_mode = mode
        self.canvas.update_selection_overlay()

    def _restyle(self, **changes) -> None:
        """Change the selected text. Without a selection only new text gets the new style."""
        if self._all_selected:
            self._remember()
            self._styles = [replace(style, **changes) for style in self._styles]
            self._text_changed()

    def _style(self) -> CharStyle:
        """Style given to newly typed characters."""
        return CharStyle(
            max(1, self._font.pointSize()),
            self._bold,
            self._italic,
            self._underline,
            self._strikeout,
            self.canvas.color1.rgba(),
        )

    # --- Editing state -------------------------------------------------------------------

    def text(self) -> str:
        return self._text

    def is_editing(self) -> bool:
        return self._editing

    def commit_pending(self) -> None:
        if self._editing and self._text:
            painter = QPainter(self.canvas.preview_pixmap)
            self.paint_overlay(painter)
            painter.end()
            self.canvas.commit_drawing()
        self._cancel()

    def undo_pending(self) -> bool:
        if self._history:
            self._future.append((self._text, self._styles, self._cursor_pos))
            self._text, self._styles, self._cursor_pos = self._history.pop()
            self._all_selected = False
            return True
        pending = self._editing
        self._cancel()
        return pending

    def redo_pending(self) -> bool:
        if self._future:
            self._history.append((self._text, self._styles, self._cursor_pos))
            self._text, self._styles, self._cursor_pos = self._future.pop()
            self._all_selected = False
            self._text_changed()
        return self._editing

    def can_redo(self) -> bool:
        return bool(self._future)

    def _remember(self) -> None:
        self._history.append((self._text, list(self._styles), self._cursor_pos))
        self._future = []

    def select_all(self) -> None:
        self._all_selected = bool(self._text)
        self.canvas.update_selection_overlay()

    def cut_text(self) -> str:
        """Remove and return all text."""
        text = self._text
        if text:
            self._replace(0, len(text), "")
        return text

    def _cancel(self) -> None:
        was_editing = self._editing
        self._editing = False
        self._mode = self.MODE_NONE
        self._rect = QRectF()
        self._text = ""
        self._styles = []
        self._cursor_pos = 0
        self._history = []
        self._future = []
        self._all_selected = False
        self._resize_handle = -1
        self.canvas.update_selection_overlay()
        if was_editing:
            self.editing_finished.emit()

    def _start_editing(self) -> None:
        self._editing = True
        self.editing_started.emit()

    def _replace(self, start: int, end: int, text: str) -> None:
        """Replace characters start..end and put the caret after the new text."""
        self._remember()
        self._all_selected = False
        self._text = self._text[:start] + text + self._text[end:]
        self._styles[start:end] = [self._style()] * len(text)
        self._cursor_pos = start + len(text)
        self._text_changed()

    def insert_text(self, text: str) -> None:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if self._editing and text:
            start, end = self._cursor_pos, self._cursor_pos
            if self._all_selected:
                start, end = 0, len(self._text)
            self._replace(start, end, text)

    def _text_changed(self) -> None:
        """Grow the box when the text no longer fits, instead of cutting it off."""
        if self._editing:
            self._rect.setHeight(max(self._rect.height(), self._needed_height()))
        self.canvas.update_selection_overlay()

    def _needed_height(self) -> int:
        return math.ceil(self._document().size().height())

    def _resize_box(self, delta: QPointF) -> None:
        """Drag a handle. Stops where the text would no longer fit; the other side stays put."""
        handle, r = self._resize_handle, QRectF(self._press_rect)
        if handle in (0, 3, 7):
            r.setLeft(min(r.left() + delta.x(), r.right() - MIN_WIDTH))
        elif handle in (1, 2, 5):
            r.setRight(max(r.right() + delta.x(), r.left() + MIN_WIDTH))
        self._rect = r  # the needed height depends on the width
        needed = self._needed_height()
        if handle in (0, 1, 4):
            r.setTop(min(r.top() + delta.y(), r.bottom() - needed))
        else:
            dy = delta.y() if handle in (2, 3, 6) else 0
            r.setBottom(max(r.bottom() + dy, r.top() + needed))
        self._rect = r
        self.canvas.update_selection_overlay()

    # --- Layout --------------------------------------------------------------------------

    def _document(self) -> QTextDocument:
        doc = QTextDocument()
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(option)
        doc.setDefaultFont(self._font)
        doc.setTextWidth(max(self._rect.width(), 1))
        cursor = QTextCursor(doc)
        start = 0
        for i in range(1, len(self._text) + 1):
            if i == len(self._text) or self._styles[i] != self._styles[start]:
                cursor.insertText(self._text[start:i], self._styles[start].to_format())
                start = i
        return doc

    # Qt counts UTF-16 units, so characters such as emoji take two positions there.

    def _doc_position(self) -> int:
        return len(self._text[: self._cursor_pos].encode("utf-16-le")) // 2

    def _set_doc_position(self, position: int) -> None:
        before = self._text.encode("utf-16-le")[: position * 2]
        self._cursor_pos = len(before.decode("utf-16-le", "ignore"))

    def _move_caret(self, operation: QTextCursor.MoveOperation) -> None:
        doc = self._document()
        doc.size()  # moving by line needs the layout
        cursor = QTextCursor(doc)
        cursor.setPosition(self._doc_position())
        cursor.movePosition(operation)
        self._set_doc_position(cursor.position())

    def _caret_line(self) -> tuple[QPointF, QPointF]:
        doc = self._document()
        doc.size()
        cursor = QTextCursor(doc)
        cursor.setPosition(self._doc_position())
        block = cursor.block()
        in_block = cursor.position() - block.position()
        origin = self._rect.topLeft() + doc.documentLayout().blockBoundingRect(block).topLeft()
        line = block.layout().lineForTextPosition(in_block)
        if not line.isValid():
            return origin, origin + QPointF(0, QFontMetrics(self._font).height())
        x = line.cursorToX(in_block)
        if isinstance(x, (tuple, list)):
            x = x[0]
        top = origin + QPointF(x, line.y())
        return top, top + QPointF(0, line.height())

    # --- Input ---------------------------------------------------------------------------

    def has_handle_at(self, event: QMouseEvent) -> bool:
        return self._editing and self._rect_handle_at(self._rect, event) >= 0

    def mouse_press_event(self, event: QMouseEvent) -> None:
        super().mouse_press_event(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = QPointF(self._current_pos)
        self._press_pos = pos
        self._press_rect = QRectF(self._rect)
        self._dragged = False

        if self._editing:
            self._resize_handle = self._rect_handle_at(self._rect, event)
            if self._resize_handle >= 0:
                self._mode = self.MODE_RESIZE
            elif self._rect.contains(pos):
                self._mode = self.MODE_MOVE
            else:
                self.commit_pending()
            return

        self._mode = self.MODE_CREATE
        self._rect = QRectF(pos, pos)

    def mouse_move_event(self, event: QMouseEvent) -> None:
        super().mouse_move_event(event)
        pos = QPointF(self._current_pos)
        delta = pos - self._press_pos

        if self._mode == self.MODE_CREATE:
            self._rect = QRectF(self._press_pos, pos).normalized()
        elif self._mode == self.MODE_RESIZE:
            self._resize_box(delta)
        elif self._mode == self.MODE_MOVE:
            if delta.manhattanLength() > DRAG_THRESHOLD * self.canvas.pixel_size():
                self._dragged = True
            if self._dragged:
                self._rect = self._press_rect.translated(delta)
                self.canvas.update_selection_overlay()
        elif self._editing:
            handle = self._rect_handle_at(self._rect, event)
            if handle >= 0:
                self.canvas.setCursor(HANDLE_CURSORS[handle])
            else:
                self.canvas.setCursor(self.cursor())

    def mouse_release_event(self, event: QMouseEvent) -> None:
        super().mouse_release_event(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        mode, self._mode = self._mode, self.MODE_NONE
        self._resize_handle = -1

        if mode == self.MODE_CREATE:
            if self._rect.width() <= CLICK_SIZE or self._rect.height() <= CLICK_SIZE:
                fm = QFontMetrics(self._font)
                width = max(fm.averageCharWidth() * 20, 100)
                # Wrap at the edge of the picture instead of writing past it
                room = self.canvas.image().width() - self._press_pos.x()
                width = min(width, max(room, MIN_WIDTH))
                height = max(fm.height() * 2, 40)
                self._rect = QRectF(self._press_pos.x(), self._press_pos.y(), width, height)
            self._rect.setWidth(max(self._rect.width(), MIN_WIDTH))
            self._start_editing()
            self._text_changed()
        elif mode == self.MODE_MOVE and not self._dragged:
            # A plain click inside the box places the caret
            doc = self._document()
            doc.size()
            hit = doc.documentLayout().hitTest(
                self._press_pos - self._rect.topLeft(), Qt.HitTestAccuracy.FuzzyHit
            )
            self._set_doc_position(max(0, hit))
            self._all_selected = False

    def overrides_shortcut(self, event: QKeyEvent) -> bool:
        return self._editing and event.key() == Qt.Key.Key_Delete

    def captures_tab(self) -> bool:
        return self._editing

    def has_pending(self) -> bool:
        return bool(self._text)

    def key_press_event(self, event: QKeyEvent) -> None:
        if not self._editing:
            return
        event.accept()
        key = event.key()
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        pos = self._cursor_pos

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.insert_text("\n")
        elif key == Qt.Key.Key_Tab:
            self.insert_text("\t")
        elif self._all_selected and key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.cut_text()
        elif key == Qt.Key.Key_Backspace:
            if pos > 0:
                self._replace(pos - 1, pos, "")
        elif key == Qt.Key.Key_Delete:
            if pos < len(self._text):
                self._replace(pos, pos + 1, "")
        elif key == Qt.Key.Key_Escape:
            self._cancel()
        elif key in CARET_KEYS:
            self._all_selected = False
            self._move_caret(CARET_KEYS[key][ctrl])
        elif event.text() and event.text().isprintable():
            self.insert_text(event.text())
        else:
            event.ignore()

    # --- Painting ------------------------------------------------------------------------

    def has_overlay(self) -> bool:
        return self._editing

    def paint_overlay(self, painter: QPainter) -> None:
        if self._background_mode == "opaque":
            painter.fillRect(self._rect, self.canvas.color2)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.translate(self._rect.topLeft())
        painter.setClipRect(QRectF(0, 0, self._rect.width(), self._rect.height()))
        self._document().drawContents(painter)
        painter.restore()

    def paint_decorations(self, painter: QPainter, px: float) -> None:
        if self._mode == self.MODE_CREATE:
            self._paint_frame(painter, self._rect)
        elif self._editing:
            self._paint_frame(painter, self._rect)
            self._paint_handles(painter, handle_points(self._rect, px).values(), px)
            if self._all_selected:
                highlight = theme().accent
                highlight.setAlpha(70)
                painter.fillRect(self._rect, highlight)
            # Inverts what is below, so the caret shows on any background
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            painter.setPen(QPen(Qt.GlobalColor.white, 0))
            painter.drawLine(*self._caret_line())
