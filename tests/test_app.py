"""Drives the real window, offscreen, with mouse and key events.

Run with:  uv run python -m unittest
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Before Qt starts: no window, and never touch the user's own settings.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
_config = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = _config.name
os.environ["XDG_DATA_HOME"] = _config.name

from PySide6.QtCore import (  # noqa: E402
    QEvent,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSettings,
    Qt,
    QUrl,
    qInstallMessageHandler,
)
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QDropEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QWheelEvent,
)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mypaint.app import create_app  # noqa: E402
from mypaint.canvas.undo_manager import MIN_STATES, UndoManager  # noqa: E402
from mypaint.dialogs.properties_dialog import PropertiesDialog  # noqa: E402
from mypaint.dialogs.resize_dialog import ResizeDialog  # noqa: E402
from mypaint.main_window import QWERTY_SCAN_CODES, MainWindow  # noqa: E402
from mypaint.services import wallpaper_service  # noqa: E402
from mypaint.services.clipboard_service import ClipboardService  # noqa: E402
from mypaint.services.file_service import FileService  # noqa: E402
from mypaint.services.theme_service import Theme, read_theme_colors  # noqa: E402
from mypaint.tools.base_tool import handle_points  # noqa: E402
from mypaint.tools.fill_tool import flood_fill  # noqa: E402
from mypaint.widgets.icons import ICON_FOLDER  # noqa: E402
from mypaint.widgets.size_selector import TOOL_SIZES  # noqa: E402
from mypaint.widgets.tool_palette import (  # noqa: E402
    GALLERY_NAMES,
    TOOL_KEYS,
    TOOL_LABELS,
    TOOL_NAMES,
)

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier
NO_MOD = Qt.KeyboardModifier.NoModifier
Key = Qt.Key
WHITE, BLACK, RED, BLUE = "#ffffffff", "#ff000000", "#ffff0000", "#ff0000ff"


def _print_qt_message(kind, context, message):
    # Said for every single window, since the tests run without a screen
    if not message.startswith("This plugin does not support"):
        print("Qt:", message, file=sys.stderr)


qInstallMessageHandler(_print_qt_message)

# Never the theme of whoever runs the tests
_theme_folder = tempfile.TemporaryDirectory()
app = create_app(Path(_theme_folder.name))


def wait_for(condition, timeout):
    """Let events happen until `condition()` holds. False if that takes too long."""
    for _ in range(timeout // 10):
        if condition():
            return True
        QTest.qWait(10)
    return condition()


class WindowTest(unittest.TestCase):
    def setUp(self):
        # wl-copy would replace the real clipboard
        patcher = mock.patch.object(ClipboardService, "_wayland_copy_fallback")
        patcher.start()
        self.addCleanup(patcher.stop)
        QSettings().clear()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.w = MainWindow()
        self.w.show()
        app.processEvents()
        self.c = self.w.canvas
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.hide)

    # Helpers

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def tool(self, name):
        self.w._select_tool(name)
        return self.c.active_tool()

    def mouse(self, kind, pos, button, buttons, mod=NO_MOD):
        c = self.c
        vp = c.mapFromScene(QPointF(pos[0] + 0.5, pos[1] + 0.5))
        for dx, dy in ((0, 0), (-1, 0), (0, -1), (-1, -1), (1, 0), (0, 1), (1, 1)):
            if c.map_scene_to_image(vp + QPoint(dx, dy)) == QPoint(*pos):
                vp += QPoint(dx, dy)
                break
        else:
            self.fail(f"cannot hit pixel {pos}")
        at = QPointF(vp)
        event = QMouseEvent(kind, at, QPointF(c.viewport().mapToGlobal(vp)), button, buttons, mod)
        QApplication.sendEvent(c.viewport(), event)

    def press(self, pos, button=LEFT, mod=NO_MOD):
        self.mouse(QEvent.Type.MouseButtonPress, pos, button, button, mod)

    def move(self, pos, button=LEFT, mod=NO_MOD):
        self.mouse(QEvent.Type.MouseMove, pos, Qt.MouseButton.NoButton, button, mod)

    def release(self, pos, button=LEFT, mod=NO_MOD):
        none = Qt.MouseButton.NoButton
        self.mouse(QEvent.Type.MouseButtonRelease, pos, button, none, mod)

    def click(self, pos, button=LEFT):
        self.press(pos, button)
        self.release(pos, button)

    def drag(self, *points, button=LEFT, mod=NO_MOD):
        self.press(points[0], button, mod)
        for p in points[1:]:
            self.move(p, button, mod)
        self.release(points[-1], button, mod)

    def key(self, key, mod=NO_MOD):
        QTest.keyClick(self.c, key, mod)

    def px(self, x, y):
        return self.c.image().pixelColor(x, y).name(QColor.NameFormat.HexArgb)

    def screen_px(self, x, y):
        """Colour on screen of image pixel x, y at 100% zoom."""
        app.processEvents()
        view = self.c.viewport().grab().toImage()
        return view.pixelColor(self.c.mapFromScene(QPointF(x, y))).name()

    def block(self, x, y, w, h, color):
        """Put a rectangle in the image, as if it had been loaded."""
        painter = QPainter(self.c.image())
        painter.fillRect(QRect(x, y, w, h), QColor(color))
        painter.end()
        self.c.update_image_item()

    def text_box(self, text="", pos=(100, 100), end=(300, 160)):
        tool = self.tool("text")
        self.drag(pos, end)
        self.assertTrue(tool.is_editing())
        QTest.keyClicks(self.c, text)
        return tool

    def toolbars(self):
        return self.w._options_bar, self.w._tools_bar, self.w._colors_bar

    def image_size(self):
        return self.c.image().width(), self.c.image().height()


class AppTest(WindowTest):
    # Undo and saved state

    def test_undo_redo_one_step_per_action(self):
        self.assertFalse(self.c.is_dirty())
        self.c.undo()
        self.assertFalse(self.c.is_dirty())
        self.drag((50, 50), (150, 50))
        self.assertEqual(self.px(100, 50), BLACK)
        self.assertTrue(self.c.is_dirty())
        self.c.undo()
        self.assertEqual(self.px(100, 50), WHITE)
        self.assertFalse(self.c.is_dirty())
        self.c.redo()
        self.assertEqual(self.px(100, 50), BLACK)

    def test_dirty_after_undo_and_new_edit(self):
        self.drag((50, 50), (150, 50))
        self.c.mark_saved(self.path("a.png"))
        self.assertFalse(self.c.is_dirty())
        self.c.undo()
        self.assertTrue(self.c.is_dirty())
        self.drag((50, 90), (150, 90))  # as many steps as when saved, but another picture
        self.assertTrue(self.c.is_dirty())

    def test_undo_memory_is_bounded(self):
        image = QImage(100, 100, QImage.Format.Format_ARGB32)
        undo = UndoManager(max_bytes=10 * image.sizeInBytes())
        for _ in range(50):
            undo.push_state(image)
        self.assertEqual(len(undo._undo_stack), 10)
        undo = UndoManager(max_bytes=1)
        for _ in range(50):
            undo.push_state(image)
        self.assertEqual(len(undo._undo_stack), MIN_STATES)

    def test_flip_and_rotate_are_undoable(self):
        for action in ("flip_h", "flip_v", "rotate_cw", "rotate_ccw", "rotate_180"):
            with self.subTest(action):
                self.c.new_image(100, 80)
                self.drag((10, 10), (30, 10))
                before = self.c.image().copy()
                getattr(self.w, f"_image_{action}")()
                self.assertNotEqual(self.c.image(), before)
                self.c.undo()
                self.assertEqual(self.c.image(), before)
                self.assertEqual(self.w._tool_palette.active_tool, "pencil")

    def test_rotate_direction(self):
        self.c.new_image(100, 80)
        self.block(0, 0, 10, 10, "red")
        self.w._image_rotate_cw()
        self.assertEqual((self.c.image().width(), self.c.image().height()), (80, 100))
        self.assertEqual(self.px(79, 0), RED)
        self.w._image_rotate_ccw()
        self.assertEqual(self.px(0, 0), RED)

    # Freehand tools

    def test_right_button_uses_color2(self):
        self.c.color2 = QColor("red")
        for name in ("pencil", "brush"):
            self.c.new_image()
            self.tool(name)
            self.drag((50, 70), (100, 70), (150, 70), button=RIGHT)
            self.assertEqual(self.px(60, 70), RED)
            self.assertEqual(self.px(140, 70), RED)

    def test_eraser_click_erases(self):
        self.block(0, 0, 800, 600, "red")
        self.tool("eraser")
        self.click((300, 300))
        self.assertEqual(self.px(300, 300), WHITE)
        self.c.undo()
        self.assertEqual(self.px(300, 300), RED)

    def test_single_clicks_draw_at_every_size(self):
        for name in ("pencil", "brush"):
            for size in (1, 2, 5):
                self.c.new_image()
                self.tool(name)
                self.w._size_selector.set_size(size)
                self.click((40, 40))
                # Two pixels wide, a smooth dot does not cover any pixel fully
                self.assertLess(QColor(self.px(40, 40)).lightness(), 80, f"{name} {size}")

    def test_quick_second_click_is_not_lost(self):
        self.click((40, 40))
        self.mouse(QEvent.Type.MouseButtonDblClick, (45, 45), LEFT, LEFT)
        self.release((45, 45))
        self.assertEqual(self.px(45, 45), BLACK)

    def test_undo_in_the_middle_of_a_stroke(self):
        self.press((50, 50))
        self.move((100, 50))
        self.c.undo()
        self.move((150, 50))
        self.release((150, 50))
        self.assertEqual(self.px(75, 50), WHITE)
        self.assertFalse(self.c.is_dirty())

    def test_sizes_are_remembered_per_tool(self):
        self.tool("brush")
        self.w._size_selector.set_size(24)
        self.assertEqual(self.tool("pencil")._size, 1)
        self.assertEqual(self.tool("brush")._size, 24)

    def test_picker_ignores_outside(self):
        self.tool("picker")
        self.block(10, 10, 5, 5, "red")
        self.click((12, 12))
        self.assertEqual(self.c.color1, QColor("red"))
        self.click((-3, 200))
        self.assertEqual(self.c.color1, QColor("red"))

    # Fill

    def test_fill(self):
        self.tool("fill")
        self.block(100, 100, 50, 1, "red")
        self.block(100, 149, 50, 1, "red")
        self.block(100, 100, 1, 50, "red")
        self.block(149, 100, 1, 50, "red")
        self.c.color1 = QColor("blue")
        self.click((120, 120))
        self.assertEqual(self.px(101, 101), BLUE)
        self.assertEqual(self.px(148, 148), BLUE)
        self.assertEqual(self.px(149, 120), RED)
        self.assertEqual(self.px(99, 120), WHITE)
        self.c.undo()
        self.assertEqual(self.px(120, 120), WHITE)

    def test_fill_matches_naive_fill(self):
        import random

        rng = random.Random(1)
        for _ in range(30):
            w, h = rng.randint(1, 23), rng.randint(1, 17)
            image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            for y in range(h):
                for x in range(w):
                    image.setPixelColor(x, y, QColor("white" if rng.random() < 0.65 else "red"))
            sx, sy = rng.randrange(w), rng.randrange(h)
            target = image.pixel(sx, sy)
            expected = image.copy()
            stack = [(sx, sy)]
            while stack:
                x, y = stack.pop()
                if image.valid(x, y) and expected.pixel(x, y) == target:
                    expected.setPixelColor(x, y, QColor("blue"))
                    stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
            self.assertEqual(flood_fill(image, sx, sy, QColor("blue")), expected)

    # Selections

    def select_red_block(self):
        self.block(100, 100, 50, 50, "red")
        tool = self.tool("select_rect")
        self.drag((100, 100), (149, 149))
        self.assertEqual(tool.selection_rect(), QRect(100, 100, 50, 50))
        return tool

    def test_selecting_changes_nothing(self):
        for name in ("select_rect", "select_freeform"):
            self.c.new_image()
            self.block(0, 0, 800, 600, "red")
            before = self.c.image().copy()
            self.tool(name)
            self.drag((100, 100), (200, 100), (100, 200))
            self.assertTrue(self.c.active_tool().has_selection())
            self.tool("pencil")
            self.assertEqual(self.c.image(), before)
            self.assertFalse(self.c.is_dirty())

    def test_selection_from_top_left_pixel_and_backwards(self):
        tool = self.tool("select_rect")
        self.drag((0, 0), (50, 40))
        self.assertEqual(tool.selection_rect(), QRect(0, 0, 51, 41))
        self.key(Key.Key_Escape)
        self.drag((50, 40), (0, 0))
        self.assertEqual(tool.selection_rect(), QRect(0, 0, 51, 41))

    def test_click_does_not_select_a_pixel(self):
        tool = self.tool("select_rect")
        self.click((100, 100))
        self.assertFalse(tool.has_selection())

    def test_moving_twice_moves_not_copies(self):
        self.select_red_block()
        self.block(320, 100, 1, 1, "blue")
        self.drag((120, 120), (320, 120))
        self.assertEqual(self.screen_px(110, 110), "#ffffff")
        self.drag((320, 120), (320, 320))
        self.assertEqual(self.screen_px(110, 110), "#ffffff")
        self.tool("pencil")
        self.assertEqual(self.px(120, 120), WHITE)
        self.assertEqual(self.px(320, 100), BLUE)  # only passed over
        self.assertEqual(self.px(320, 320), RED)
        self.c.undo()
        self.assertEqual(self.px(120, 120), RED)
        self.assertEqual(self.px(320, 320), WHITE)

    def test_delete_and_cut_can_be_undone(self):
        for action in (self.w._edit_delete, self.w._edit_cut, lambda: self.key(Key.Key_Delete)):
            self.c.new_image()
            self.select_red_block()
            action()
            self.assertEqual(self.px(120, 120), WHITE)
            self.c.undo()
            self.assertEqual(self.px(120, 120), RED)
            self.assertFalse(self.c.is_dirty())

    def test_freeform_works_with_edit_menu(self):
        self.block(0, 0, 800, 600, "red")
        self.tool("select_freeform")
        self.drag((100, 100), (200, 100), (100, 200))
        self.w._edit_copy()
        copied = self.w._clipboard_service.paste_image()
        self.assertLess(copied.width(), 110)
        self.w._edit_delete()
        self.assertEqual(self.px(110, 110), WHITE)
        self.assertEqual(self.px(190, 190), RED)

    def test_deleting_a_paste_leaves_the_image_alone(self):
        self.block(0, 0, 800, 600, "red")
        self.w._paste(QImage(50, 50, QImage.Format.Format_RGB32))
        self.w._edit_delete()
        self.assertEqual(self.px(400, 300), RED)
        self.assertFalse(self.c.is_dirty())

    def test_copy_paste_and_undo(self):
        self.select_red_block()
        self.w._edit_copy()
        self.w._edit_paste()
        rect = self.w._select_rect_tool.selection_rect()
        self.assertEqual(rect.size().width(), 50)
        self.c.undo()
        self.assertFalse(self.w._select_rect_tool.has_selection())
        self.w._edit_paste()
        self.tool("pencil")
        self.assertEqual(self.px(rect.center().x(), rect.center().y()), RED)

    def test_large_paste_grows_canvas(self):
        image = QImage(1000, 300, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        self.w._paste(image)
        self.tool("pencil")
        self.assertEqual((self.c.image().width(), self.c.image().height()), (1000, 600))
        self.c.undo()
        self.c.undo()
        self.assertEqual(self.c.image().width(), 800)

    def test_transparent_selection(self):
        self.block(100, 100, 25, 50, "red")
        self.block(300, 0, 300, 600, "blue")
        for name in ("select_rect", "select_freeform"):
            self.tool(name)
            self.w._transparent_select_check.setChecked(True)
            self.drag((100, 100), (100, 149), (149, 100), (149, 149))
            self.drag((120, 120), (420, 120))
            self.tool("pencil")
            self.assertEqual(self.px(405, 120), RED)
            self.assertEqual(self.px(440, 120), BLUE)
            self.c.undo()

    def test_resizing_past_the_edge_and_back_keeps_pixels(self):
        tool = self.select_red_block()
        self.block(110, 110, 3, 3, "blue")
        self.key(Key.Key_Escape)
        self.drag((100, 100), (149, 149))
        content = tool.copy_selection()
        self.drag((150, 150), (104, 104), (60, 60), (150, 150))
        self.assertEqual(tool.selection_rect(), QRect(100, 100, 50, 50))
        self.assertEqual(tool.copy_selection(), content)

    def test_invert_selection(self):
        self.block(0, 0, 800, 600, "red")
        self.tool("select_rect")
        self.drag((100, 100), (149, 149))
        self.w._edit_invert_selection()
        self.w._edit_delete()
        self.assertEqual(self.px(120, 120), RED)
        self.assertEqual(self.px(99, 120), WHITE)
        self.assertEqual(self.px(150, 150), WHITE)

    def test_flip_selection_only(self):
        self.block(100, 100, 10, 50, "red")
        self.block(0, 0, 5, 5, "blue")
        self.tool("select_rect")
        self.drag((100, 100), (149, 149))
        self.w._image_flip_h()
        self.tool("pencil")
        self.assertEqual(self.px(145, 120), RED)
        self.assertEqual(self.px(102, 120), WHITE)
        self.assertEqual(self.px(2, 2), BLUE)

    def test_crop(self):
        for name in ("select_rect", "select_freeform"):
            self.c.new_image()
            self.block(100, 100, 50, 50, "red")
            self.tool(name)
            self.drag((100, 100), (100, 149), (149, 100), (149, 149))
            self.w._image_crop()
            self.assertLessEqual(self.c.image().width(), 50)
            self.assertEqual(self.px(5, 20), RED)

    # Shapes

    def test_horizontal_line_is_visible_before_commit(self):
        self.tool("line")
        self.drag((100, 100), (300, 100))
        self.assertEqual(self.screen_px(200, 100), "#000000")
        self.key(Key.Key_Return)
        self.assertEqual(self.px(200, 100), BLACK)

    def test_moving_a_line_end_keeps_its_direction(self):
        self.tool("line")
        self.drag((100, 200), (200, 100))
        self.drag((200, 100), (300, 100))
        self.key(Key.Key_Return)
        # Its smooth ends are not fully black
        self.assertLess(QColor(self.px(100, 200)).lightness(), 80)
        self.assertLess(QColor(self.px(300, 100)).lightness(), 80)
        self.assertEqual(self.px(100, 100), WHITE)

    def test_shift_square_survives_release(self):
        tool = self.tool("rectangle")
        self.drag((100, 100), (200, 150), mod=SHIFT)
        self.assertEqual(tool._rect().width(), tool._rect().height())

    def test_shift_line_snaps(self):
        tool = self.tool("line")
        self.drag((100, 100), (200, 110), mod=SHIFT)
        self.assertEqual(tool._p2, QPointF(200, 100))

    def test_click_draws_no_shape(self):
        for name in ("rectangle", "ellipse", "line", "arrow_up", "curve", "polygon"):
            self.tool(name)
            self.click((100, 100))
            self.tool("pencil")
            self.assertFalse(self.c.is_dirty(), name)

    def test_shape_starting_at_origin(self):
        self.tool("rectangle")
        self.drag((0, 0), (60, 60))
        self.drag((30, 30), (40, 40))
        self.key(Key.Key_Return)
        self.assertEqual(self.px(10, 10), BLACK)
        self.assertEqual(self.px(70, 70), BLACK)
        self.assertEqual(self.px(0, 30), WHITE)

    def test_undo_drops_floating_shape_first(self):
        self.drag((50, 50), (150, 50))
        self.tool("rectangle")
        self.drag((200, 200), (300, 300))
        self.c.undo()
        self.assertEqual(self.px(100, 50), BLACK)
        self.tool("pencil")
        self.assertEqual(self.px(200, 250), WHITE)

    def test_arrows_point_the_right_way(self):
        tips = {"arrow_right": (199, 150), "arrow_left": (101, 150)}
        tips |= {"arrow_up": (150, 101), "arrow_down": (150, 199)}
        for name, tip in tips.items():
            self.c.new_image()
            self.tool(name)
            self.w._fill_mode_combo.setCurrentIndex(2)
            self.c.color2 = QColor("red")
            self.drag((100, 100), (200, 200))
            self.tool("pencil")
            self.assertNotEqual(self.px(*tip), WHITE, name)
            self.assertEqual(self.px(150, 150), RED, name)
            for corner in ((101, 101), (199, 101), (101, 199), (199, 199)):
                self.assertEqual(self.px(*corner), WHITE, name)

    def test_curve(self):
        self.tool("curve")
        self.drag((100, 100), (300, 100))
        self.click((150, 200))
        self.click((250, 200))
        self.assertTrue(self.c.is_dirty())
        self.assertEqual(self.px(200, 100), WHITE)
        self.assertIn(BLACK, [self.px(200, y) for y in range(170, 180)])

    def test_switching_tool_finishes_curve_and_polygon(self):
        self.tool("curve")
        self.drag((100, 100), (300, 100))
        self.tool("pencil")
        self.assertEqual(self.px(200, 100), BLACK)
        self.tool("polygon")
        for p in ((400, 200), (500, 200), (500, 300)):
            self.click(p)
        self.tool("pencil")
        self.assertEqual(self.px(450, 200), BLACK)
        self.assertEqual(self.px(450, 250), BLACK)

    def test_polygon_closes_on_double_click(self):
        tool = self.tool("polygon")
        for p in ((100, 100), (200, 100), (200, 200)):
            self.click(p)
        self.mouse(QEvent.Type.MouseButtonDblClick, (200, 200), LEFT, LEFT)
        self.release((200, 200))
        self.assertEqual(tool._vertices, [])
        self.assertEqual(self.px(200, 150), BLACK)
        self.c.undo()
        self.assertFalse(self.c.is_dirty())

    # Text

    def test_text_uses_size_from_toolbar(self):
        self.assertEqual(self.tool("text").font().pointSize(), self.w._text_size_spin.value())
        self.assertGreaterEqual(self.w._text_size_spin.value(), 8)

    def test_text_editing_keys(self):
        tool = self.text_box("abcd")
        self.key(Key.Key_Left)
        self.key(Key.Key_Left)
        self.key(Key.Key_Return)
        self.assertEqual(tool.text(), "ab\ncd")
        self.key(Key.Key_Delete)
        self.assertEqual(tool.text(), "ab\nd")
        self.key(Key.Key_Up)
        self.key(Key.Key_Home)
        QTest.keyClicks(self.c, "x")
        self.assertEqual(tool.text(), "xab\nd")
        self.c.undo()
        self.assertEqual(tool.text(), "ab\nd")

    def test_shortcut_letters_are_typed_not_run(self):
        tool = self.text_box("pbexz [")
        self.assertEqual(tool.text(), "pbexz [")
        self.assertEqual(self.w._tool_palette.active_tool, "text")

    def test_emoji_in_text(self):
        tool = self.text_box()
        tool.insert_text("a\U0001f600b")
        self.key(Key.Key_Left)
        self.key(Key.Key_Left)
        self.key(Key.Key_Delete)
        self.assertEqual(tool.text(), "ab")

    def test_paste_text(self):
        tool = self.text_box("ab")
        self.key(Key.Key_Left)
        self.w._clipboard_service.copy_text("one\r\ntwo")
        self.w._edit_paste()
        self.assertEqual(tool.text(), "aone\ntwob")

    def test_text_box_grows(self):
        tool = self.text_box()
        for _ in range(10):
            QTest.keyClicks(self.c, "line")
            self.key(Key.Key_Return)
        self.assertGreater(tool._rect.height(), 100)

    def test_toggling_bold_leaves_existing_text(self):
        tool = self.text_box("aaaa")
        before = tool._document().toHtml()
        self.w._text_bold_btn.setChecked(True)
        self.assertEqual(tool._document().toHtml(), before)

    def test_click_places_caret(self):
        tool = self.text_box("hello world")
        self.click((106, 112))
        self.assertLess(tool._cursor_pos, 3)
        self.assertTrue(tool.is_editing())

    def test_caret_is_where_text_goes(self):
        tool = self.text_box("iiii")
        top, bottom = tool._caret_line()
        self.assertGreater(top.x(), 104)
        self.assertLess(top.x(), 130)
        self.assertGreater(bottom.y(), top.y() + 5)
        self.key(Key.Key_Return)
        self.assertGreater(tool._caret_line()[0].y(), top.y() + 5)

    def test_text_is_committed(self):
        self.text_box("HHHH")
        self.click((500, 500))
        area = self.c.image().copy(QRect(100, 100, 200, 60))
        dark = sum(
            area.pixelColor(x, y).lightness() < 100
            for x in range(area.width())
            for y in range(area.height())
        )
        self.assertGreater(dark, 20)

    # Files

    def test_open_then_save_writes_same_file(self):
        path = self.path("pic.png")
        QImage(60, 40, QImage.Format.Format_RGB32).save(path)
        self.w.open_path(path)
        self.assertEqual(self.c.image().width(), 60)
        self.assertIn("pic.png", self.w.windowTitle())
        self.c.color1 = QColor("red")
        self.drag((5, 5), (30, 5))
        self.assertTrue(self.w.isWindowModified())
        with mock.patch.object(self.w._file_service, "ask_save_path") as ask:
            self.assertTrue(self.w._file_save())
        ask.assert_not_called()
        self.assertFalse(self.c.is_dirty())
        self.assertFalse(self.w.isWindowModified())
        self.assertEqual(QImage(path).pixelColor(10, 5), QColor("red"))

    def test_svg_is_saved_under_another_name(self):
        path = self.path("a.svg")
        with open(path, "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="30" height="20"/>')
        self.w.open_path(path)
        self.assertEqual(self.c.image().width(), 30)
        target = self.path("a.png")
        with mock.patch.object(self.w._file_service, "ask_save_path", return_value=target) as ask:
            self.w._file_save()
        self.assertEqual(ask.call_args.args[1], target)
        self.assertTrue(os.path.exists(target))

    def test_floating_content_is_saved(self):
        self.tool("rectangle")
        self.drag((100, 100), (200, 200))
        self.c.mark_saved(self.path("x.png"))
        self.assertTrue(self.w._file_save())
        self.assertEqual(QImage(self.path("x.png")).pixelColor(100, 150), QColor("black"))

    def test_closing_asks_about_floating_content(self):
        self.text_box("hello")
        with mock.patch.object(
            QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel
        ) as ask:
            self.assertFalse(self.w.close())
        ask.assert_called_once()

    def test_transparent_becomes_white_in_jpeg(self):
        image = QImage(20, 20, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        self.c.load_image(image)
        self.w._save_to(self.path("x.jpg"))
        self.assertGreater(QImage(self.path("x.jpg")).pixelColor(5, 5).lightness(), 250)

    def test_save_as_asks_before_replacing_completed_name(self):
        QImage(5, 5, QImage.Format.Format_RGB32).save(self.path("x.png"))
        dialog = "mypaint.services.file_service.QFileDialog.getSaveFileName"
        for answer, expected in (
            (QMessageBox.StandardButton.No, None),
            (QMessageBox.StandardButton.Yes, self.path("x.png")),
        ):
            with (
                mock.patch(dialog, return_value=(self.path("x"), "PNG (*.png)")),
                mock.patch.object(QMessageBox, "question", return_value=answer),
            ):
                self.assertEqual(self.w._file_service.ask_save_path(), expected)

    def test_recent_files_are_remembered(self):
        for name in ("a.png", "b.png"):
            QImage(5, 5, QImage.Format.Format_RGB32).save(self.path(name))
            self.w.open_path(self.path(name))
            other = MainWindow()
            self.assertEqual(other._recent_files, self.w._recent_files)
            other.deleteLater()
        self.assertEqual(self.w._recent_files, [self.path("b.png"), self.path("a.png")])

    def test_missing_file_is_reported_and_forgotten(self):
        self.w._recent_files = [self.path("gone.png")]
        with mock.patch.object(QMessageBox, "warning") as warning:
            self.w.open_path(self.path("gone.png"))
        warning.assert_called_once()
        self.assertEqual(self.w._recent_files, [])

    def test_drop_file(self):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(self.path("a.png"))])
        event = QDropEvent(QPointF(9, 9), Qt.DropAction.CopyAction, mime, LEFT, NO_MOD)
        dropped = []
        self.c.file_dropped.disconnect()
        self.c.file_dropped.connect(dropped.append)
        self.c.dropEvent(event)
        self.assertEqual(dropped, [self.path("a.png")])

    # Image dialogs

    def run_resize(self, **values):
        data = {"width": 800, "height": 600, "skew_h": 0, "skew_v": 0} | values
        with (
            mock.patch.object(ResizeDialog, "exec", return_value=1),
            mock.patch.object(ResizeDialog, "result_data", return_value=data),
        ):
            self.w._image_resize()

    def test_resize_scales_the_picture(self):
        self.block(400, 300, 400, 300, "red")
        self.run_resize(width=400, height=300)
        self.assertEqual(self.px(300, 200), RED)
        self.assertEqual(self.px(100, 100), WHITE)
        self.c.undo()
        self.assertEqual(self.c.image().width(), 800)

    def test_skew(self):
        self.block(0, 0, 800, 600, "red")
        self.run_resize(skew_h=45)
        self.assertAlmostEqual(self.c.image().width(), 1400, delta=2)
        self.assertEqual(self.px(1300, 10), WHITE)
        self.c.undo()
        self.run_resize(skew_h=45, skew_v=45)
        self.assertGreater(self.c.image().height(), 1500)

    def test_resize_dialog_percentage(self):
        dialog = ResizeDialog(800, 600)
        dialog._percentage_radio.setChecked(True)
        dialog._percentage_width.setValue(50)
        dialog._accept()
        data = dialog.result_data()
        self.assertEqual((data["width"], data["height"]), (400, 300))

    # View

    def test_shortcuts_work_in_full_screen(self):
        self.key(Key.Key_F11)
        self.assertTrue(self.w.isFullScreen())
        self.assertFalse(self.w.menuBar().isVisible())
        app.processEvents()
        self.key(Key.Key_F11)
        self.assertFalse(self.w.isFullScreen())
        self.assertTrue(self.w.menuBar().isVisible())

    def test_single_key_shortcuts(self):
        self.key(Key.Key_B)
        self.assertEqual(self.w._tool_palette.active_tool, "brush")
        size = self.w._size_selector.current_size()
        self.key(Key.Key_BracketRight)
        self.assertGreater(self.w._size_selector.current_size(), size)
        self.key(Key.Key_X)
        self.assertEqual(self.c.color1, QColor("white"))
        self.assertEqual(self.w._color_palette.color1, QColor("white"))

    def test_undo_shortcuts(self):
        self.drag((50, 50), (150, 50))
        self.key(Key.Key_Z, CTRL)
        self.assertEqual(self.px(100, 50), WHITE)
        self.key(Key.Key_Z, CTRL | SHIFT)
        self.assertEqual(self.px(100, 50), BLACK)

    def test_zoom(self):
        self.key(Key.Key_Equal, CTRL)
        self.assertEqual(self.c.zoom_level(), 200)
        self.assertIn("200%", self.w._zoom_label.text())
        self.drag((400, 300), (420, 300))
        self.assertEqual(self.px(410, 300), BLACK)
        self.key(Key.Key_0, CTRL)
        self.assertEqual(self.c.zoom_level(), 100)

    def test_fit_shows_everything_and_ends_when_zooming(self):
        self.c.new_image(3000, 2000)
        self.c.fit_to_window()
        self.assertEqual(self.c.visible_image_rect(), QRect(0, 0, 3000, 2000))
        self.assertLess(self.c.zoom_level(), 100)
        self.c.actual_pixels()
        self.drag((10, 10), (50, 10))
        self.assertEqual(self.c.zoom_level(), 100)

    def test_edges_can_be_drawn_on(self):
        """Canvas handles used to cover the middle of every edge."""
        self.drag((390, 0), (400, 0), (410, 0))
        self.assertEqual(self.px(400, 0), BLACK)
        self.assertEqual(self.c.image().height(), 600)

    def drag_canvas_handle(self, name, delta, release=True):
        """Drag a canvas edge by `delta` screen pixels, with mouse events only."""
        view = self.c.viewport()
        center = dict(self.c._canvas_handles())[name].center()
        self.c.ensureVisible(QRectF(center, center), 100, 100)
        app.processEvents()
        start = self.c.mapFromScene(center)
        end = start + QPoint(*delta)
        none = Qt.MouseButton.NoButton
        steps = [
            (QEvent.Type.MouseMove, start, none, none),
            (QEvent.Type.MouseButtonPress, start, LEFT, LEFT),
            (QEvent.Type.MouseMove, start, none, LEFT),
            (QEvent.Type.MouseMove, (start + end) / 2, none, LEFT),
            (QEvent.Type.MouseMove, end, none, LEFT),
        ]
        if release:
            steps.append((QEvent.Type.MouseButtonRelease, end, LEFT, none))
        for kind, pos, button, buttons in steps:
            at = QPointF(pos)
            QApplication.sendEvent(
                view, QMouseEvent(kind, at, QPointF(view.mapToGlobal(pos)), button, buttons, NO_MOD)
            )
        app.processEvents()
        return end

    def test_canvas_handles(self):
        cases = {
            "right": (1, 0),
            "bottom": (0, 1),
            "left": (-1, 0),
            "top": (0, -1),
            "bottom_right": (1, 1),
        }
        for window in ((1280, 800), (900, 600), (1171, 1011)):
            self.w.resize(*window)
            for zoom in (50, 100, 200):
                for name, (x, y) in cases.items():
                    for pixels in (60, -40, 0):
                        with self.subTest(window=window, zoom=zoom, name=name, pixels=pixels):
                            self.c.new_image()
                            self.c.set_zoom(zoom)
                            self.block(400, 300, 10, 10, "red")
                            grow = pixels * 100 // zoom
                            end = self.drag_canvas_handle(name, (x * pixels, y * pixels))

                            size = (800 + abs(x) * grow, 600 + abs(y) * grow)
                            self.assertEqual(self.image_size(), size)
                            left = grow if x < 0 else 0
                            top = grow if y < 0 else 0
                            self.assertEqual(self.px(400 + left, 300 + top), RED)
                            # The edge stays under the mouse
                            handle = dict(self.c._canvas_handles())[name].center()
                            off = self.c.mapFromScene(handle) - end
                            if x:
                                self.assertLessEqual(abs(off.x()), 1)
                            if y:
                                self.assertLessEqual(abs(off.y()), 1)
                            # ...also after drawing something
                            before = self.c.mapFromScene(0, 0)
                            self.drag((400, 300), (410, 310))
                            self.assertEqual(self.c.mapFromScene(0, 0), before)

    def test_escape_cancels_canvas_drag(self):
        end = self.drag_canvas_handle("right", (-100, 0), release=False)
        self.assertIsNotNone(self.c._resize_preview_rect)
        self.key(Key.Key_Escape)
        QTest.mouseRelease(self.c.viewport(), LEFT, NO_MOD, end)
        self.assertEqual(self.image_size(), (800, 600))
        self.assertFalse(self.c.is_dirty())

    def test_toolbar_height_is_stable(self):
        heights = set()
        for name in ("pencil", "text", "ellipse", "text", "select_rect", "line"):
            self.tool(name)
            app.processEvents()
            app.processEvents()
            heights.add(tuple(bar.height() for bar in self.toolbars()))
        self.assertEqual(len(heights), 1)

    def test_thumbnail_and_rulers(self):
        self.w._thumbnail_action.setChecked(True)
        self.assertTrue(self.w._thumbnail_window.isVisible())
        self.c.set_zoom(400)
        self.assertEqual(self.w._thumbnail_window._viewport_rect, self.c.visible_image_rect())
        self.w._thumbnail_window.close()
        self.assertFalse(self.w._thumbnail_action.isChecked())
        self.assertFalse(self.w._h_ruler.isVisible())
        self.w._show_rulers(True)
        self.assertEqual(self.w._h_ruler._scale, 4)
        self.assertEqual(self.w._h_ruler._length, 800)


class ReportedBugsTest(WindowTest):
    """Found by using the app by hand."""

    def handle_pos(self, index):
        """Viewport position of a handle as drawn."""
        tool, px = self.c.active_tool(), self.c.pixel_size()
        rect = tool._selection_rect if hasattr(tool, "_selection_rect") else None
        rect = QRectF(rect) if rect is not None else getattr(tool, "_rect")
        points = handle_points(rect() if callable(rect) else rect, px)
        return self.c.viewportTransform().map(points[index]) if index in points else None

    def drag_view(self, start, delta):
        """Drag between exact viewport positions."""
        view = self.c.viewport()
        none = Qt.MouseButton.NoButton
        end = start + QPointF(*delta)
        for kind, pos, button, buttons in (
            (QEvent.Type.MouseMove, start, none, none),
            (QEvent.Type.MouseButtonPress, start, LEFT, LEFT),
            (QEvent.Type.MouseMove, (start + end) / 2, none, LEFT),
            (QEvent.Type.MouseMove, end, none, LEFT),
            (QEvent.Type.MouseButtonRelease, end, LEFT, none),
        ):
            globally = QPointF(view.mapToGlobal(pos.toPoint()))
            QApplication.sendEvent(view, QMouseEvent(kind, pos, globally, button, buttons, NO_MOD))

    def box(self):
        tool = self.c.active_tool()
        if hasattr(tool, "_selection_rect"):
            return QRectF(tool._selection_rect)
        return QRectF(tool._rect) if isinstance(tool._rect, QRectF) else tool._rect()

    def test_every_handle_resizes_at_every_size_and_zoom(self):
        sides = {
            0: (-1, -1), 1: (1, -1), 2: (1, 1), 3: (-1, 1),
            4: (0, -1), 5: (1, 0), 6: (0, 1), 7: (-1, 0),
        }  # fmt: skip
        checked = 0
        for name in ("select_rect", "rectangle", "text"):
            for zoom, sizes in (
                (25, ((400, 300), (100, 100), (200, 40))),
                (100, ((200, 100), (200, 20), (20, 200), (20, 20), (6, 6))),
                (800, ((41, 31), (9, 3), (2, 2))),
                (3200, ((11, 9), (3, 1))),
            ):
                for w, h in sizes:
                    if name == "text" and (w < 30 or h < 30):
                        continue
                    for index, (sx, sy) in sides.items():
                        for grab in ((0, 0), (-3, -3), (3, 3)):
                            with self.subTest(name, zoom=zoom, size=(w, h), i=index, grab=grab):
                                self.tool("pencil")
                                self.c.new_image()
                                self.c.set_zoom(zoom)
                                self.c.centerOn(400 + w / 2, 300 + h / 2)
                                self.tool(name)
                                self.drag((400, 300), (400 + w, 300 + h))
                                before = self.box()
                                pos = self.handle_pos(index)
                                if pos is None:  # no room for an edge handle
                                    continue
                                step = max(40, zoom // 25)
                                self.drag_view(pos + QPointF(*grab), (sx * step, sy * step))
                                after, moved = self.box(), step * 100 / zoom
                                want_w = before.width() + abs(sx) * moved
                                want_h = before.height() + abs(sy) * moved
                                self.assertAlmostEqual(after.width(), want_w, delta=1)
                                self.assertAlmostEqual(after.height(), want_h, delta=1)
                                checked += 1
        self.assertGreater(checked, 500)

    def test_small_boxes_can_still_be_moved(self):
        for size in (3, 10, 20, 31):
            self.c.new_image()
            tool = self.tool("rectangle")
            self.drag((100, 100), (100 + size, 100 + size))
            middle = 100 + size // 2
            self.drag((middle, middle), (middle + 50, middle))
            self.assertEqual(tool._rect(), QRectF(150, 100, size, size))
            self.key(Key.Key_Escape)

    def test_dots_match_lines(self):
        for name in ("pencil", "brush", "eraser"):
            for size in TOOL_SIZES:
                with self.subTest(name, size=size):
                    self.tool(name)
                    self.w._size_selector.set_size(size)
                    background = "red" if name == "eraser" else "white"
                    self.c.new_image()
                    self.block(0, 0, 800, 600, background)
                    other = self.c.image().pixel(0, 0)
                    self.click((200, 200))
                    self.drag((400, 100), (400, 300))
                    image = self.c.image()
                    dot = [x for x in range(100, 300) if image.pixel(x, 200) != other]
                    line = [x - 200 for x in range(300, 500) if image.pixel(x, 200) != other]
                    self.assertEqual(dot, line)
                    self.assertEqual(len(dot), size)
                    tall = [y for y in range(100, 300) if image.pixel(200, y) != other]
                    self.assertEqual(len(tall), size)

    def test_options_do_not_take_the_keyboard(self):
        tool = self.text_box("abc")
        self.w._text_bg_check.click()
        self.assertTrue(self.c.hasFocus())
        self.key(Key.Key_Tab)
        QTest.keyClicks(self.c, "bed")
        self.assertEqual(tool.text(), "abc\tbed")
        self.tool("select_rect")
        self.w._transparent_select_check.click()
        self.assertTrue(self.c.hasFocus())
        self.tool("brush")
        combo = self.w._size_selector._combo
        combo.setFocus()
        combo.activated.emit(combo.currentIndex())
        self.assertTrue(self.c.hasFocus())

    def test_select_all_text(self):
        tool = self.text_box("abc")
        self.key(Key.Key_A, CTRL)
        self.assertTrue(tool.is_editing())
        self.w._text_bold_btn.setChecked(True)
        self.assertTrue(all(style.bold for style in tool._styles))
        QTest.keyClicks(self.c, "x")
        self.assertEqual(tool.text(), "x")
        self.key(Key.Key_X, CTRL)
        self.assertEqual(tool.text(), "")
        self.assertEqual(self.w._clipboard_service.paste_text(), "x")
        self.key(Key.Key_Z, CTRL)
        self.assertEqual(tool.text(), "x")

    def test_text_redo(self):
        tool = self.text_box("ab")
        self.key(Key.Key_Z, CTRL)
        self.key(Key.Key_Y, CTRL)
        self.assertEqual(tool.text(), "ab")
        self.key(Key.Key_Y, CTRL)
        self.assertTrue(tool.is_editing())

    def test_text_box_stops_at_its_text(self):
        tool = self.text_box("hello", (200, 200), (400, 300))
        self.drag_view(self.handle_pos(4), (0, 90))
        self.assertEqual(tool._rect.bottom(), 300)
        self.assertGreater(tool._rect.height(), 15)
        self.drag_view(self.handle_pos(5), (-400, 0))
        self.assertEqual(tool._rect.left(), 200)
        self.assertGreaterEqual(tool._rect.width(), 30)

    def test_text_near_the_right_edge_stays_inside(self):
        tool = self.tool("text")
        self.click((740, 100))
        self.assertLessEqual(tool._rect.right(), 800)

    def test_right_to_left_caret(self):
        tool = self.text_box()
        tool.insert_text("\u05d0\u05d1\u05d2")
        self.key(Key.Key_Right)  # towards the start of the text
        self.assertEqual(tool._cursor_pos, 2)
        self.key(Key.Key_Left)
        self.assertEqual(tool._cursor_pos, 3)

    def test_shortcuts_on_a_hebrew_layout(self):
        self.assertEqual(QWERTY_SCAN_CODES[56], "B")
        event = QKeyEvent(QEvent.Type.KeyPress, 0x05E0, NO_MOD, 56, 0, 0, "\u05e0")
        QApplication.sendEvent(self.c, event)
        self.assertEqual(self.w._tool_palette.active_tool, "brush")

    def test_resize_dialog_keeps_the_size_when_switching(self):
        for original, width, height in (((800, 600), 333, 250), ((16, 16), 1000, 1000)):
            dialog = ResizeDialog(*original)
            dialog._width_spin.setValue(width)
            dialog._percentage_radio.setChecked(True)
            dialog._pixels_radio.setChecked(True)
            dialog._accept()
            data = dialog.result_data()
            self.assertEqual((data["width"], data["height"]), (width, height))

    def test_resize_dialog_limits(self):
        dialog = ResizeDialog(100, 800)
        dialog._width_spin.setValue(2000)
        dialog._accept()
        data = dialog.result_data()
        self.assertEqual((data["width"], data["height"]), (1250, 10000))
        dialog = ResizeDialog(4000, 3000)
        dialog._percentage_radio.setChecked(True)
        dialog._percentage_width.setValue(500)
        dialog._accept()
        data = dialog.result_data()
        self.assertEqual((data["width"], data["height"]), (10000, 7500))

    def test_smooth_wheel_zooms_once_per_notch(self):
        at = QPointF(self.c.viewport().rect().center())
        for _ in range(8):
            event = QWheelEvent(
                at, at, QPoint(), QPoint(0, 15), Qt.MouseButton.NoButton, CTRL,
                Qt.ScrollPhase.NoScrollPhase, False,
            )  # fmt: skip
            QApplication.sendEvent(self.c.viewport(), event)
        self.assertEqual(self.c.zoom_level(), 200)

    def test_full_screen_ended_by_the_window_manager(self):
        self.key(Key.Key_F11)
        self.w.showNormal()
        app.processEvents()
        self.assertTrue(self.w.menuBar().isVisible())
        self.assertTrue(all(bar.isVisible() for bar in self.toolbars()))

    def test_full_screen_from_the_window_manager_keeps_the_tools(self):
        bars = (self.w.menuBar(), self.w.statusBar(), *self.toolbars())
        self.w.showFullScreen()  # what Super+F amounts to
        app.processEvents()
        self.assertTrue(self.w.isFullScreen())
        self.assertTrue(all(bar.isVisible() for bar in bars))
        self.w.showNormal()
        app.processEvents()
        self.assertTrue(all(bar.isVisible() for bar in bars))
        # F11 still shows only the canvas, also after that
        self.key(Key.Key_F11)
        self.assertFalse(any(bar.isVisible() for bar in bars))
        self.key(Key.Key_F11)
        self.assertTrue(all(bar.isVisible() for bar in bars))

    def test_2x_file_name(self):
        path = self.path("icon@2x.png")
        image = QImage(100, 100, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        image.save(path)
        self.w.open_path(path)
        self.assertEqual(self.c.image().devicePixelRatio(), 1)
        self.assertEqual(self.screen_px(90, 90), "#ff0000")

    def test_picking_transparent_gives_a_visible_color(self):
        image = QImage(50, 50, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        self.c.load_image(image)
        self.tool("picker")
        self.click((5, 5))
        self.assertEqual(self.c.color1, QColor("white"))

    def test_paste_without_clipboard(self):
        with mock.patch.object(self.w._clipboard_service, "_clipboard") as clipboard:
            clipboard.mimeData.return_value = None
            self.w._edit_paste()
            self.assertFalse(self.w._clipboard_service.has_image())

    def test_curve_commits_what_is_previewed(self):
        self.tool("curve")
        self.drag((100, 100), (300, 100))
        self.mouse(QEvent.Type.MouseMove, (200, 200), *[Qt.MouseButton.NoButton] * 2)
        self.key(Key.Key_Return)
        self.assertEqual(self.px(200, 100), WHITE)
        self.assertIn(BLACK, [self.px(200, y) for y in range(165, 185)])

    def test_cancelling_the_save_prompt_keeps_text_editable(self):
        tool = self.text_box("hello")
        self.assertTrue(self.w.isWindowModified())
        with mock.patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel):
            self.w._file_new()
        self.assertTrue(tool.is_editing())
        self.assertEqual(tool.text(), "hello")

    def test_discarding_drops_floating_text(self):
        self.text_box("hello")
        with mock.patch.object(
            QMessageBox, "exec", return_value=QMessageBox.StandardButton.Discard
        ):
            self.w._file_new()
        self.assertFalse(self.w.isWindowModified())
        self.assertFalse(self.w._text_tool.is_editing())

    def test_properties_is_one_undo_step(self):
        self.block(0, 0, 100, 100, "yellow")
        data = {"width": 900, "height": 600, "black_and_white": True}
        with (
            mock.patch.object(PropertiesDialog, "exec", return_value=1),
            mock.patch.object(PropertiesDialog, "result_data", return_value=data),
        ):
            self.w._image_properties()
        self.assertEqual(self.image_size(), (900, 600))
        self.assertIn(self.px(50, 50), (WHITE, BLACK))
        self.c.undo()
        self.assertEqual(self.image_size(), (800, 600))
        self.assertFalse(self.c.is_dirty())

    def test_selection_size_in_status_bar(self):
        self.w._edit_select_all()
        self.assertIn("800\xd7600", self.w._selection_label.text())
        self.key(Key.Key_Escape)
        self.assertEqual(self.w._selection_label.text(), "")

    def test_delete_and_escape_drop_unfinished_things(self):
        tool = self.tool("ellipse")
        self.drag((100, 100), (200, 200))
        self.key(Key.Key_Delete)
        self.assertFalse(tool.has_pending())
        tool = self.tool("select_rect")
        self.press((100, 100))
        self.move((200, 200))
        self.key(Key.Key_Escape)
        self.release((200, 200))
        self.assertFalse(tool.has_selection())


DARK_THEME = """
mode = "dark"  # a comment
accent = "#ff8800"
background = '#101010'
foreground = #eeeeee
red = "#cc0000"
"""
LIGHT_THEME = 'background = "#fafafa"\nforeground = "#222222"\ncolor1 = "#aa0000"\n'


class PackagingTest(unittest.TestCase):
    def test_both_copies_of_the_icon_are_the_same(self):
        root = Path(__file__).parent.parent
        packaged = root / "mypaint" / "assets" / "mypaint.svg"
        self.assertEqual((root / "mypaint.svg").read_bytes(), packaged.read_bytes())


class ThemeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "theme").mkdir()
        self.file = self.folder / "theme" / "colors.toml"

    def test_reads_quoted_and_bare_colors(self):
        self.file.write_text(DARK_THEME)
        colors, light = read_theme_colors(self.file)
        self.assertEqual(colors["accent"], QColor("#ff8800"))
        self.assertEqual(colors["background"], QColor("#101010"))
        self.assertEqual(colors["foreground"], QColor("#eeeeee"))
        self.assertIs(light, False)

    def test_light_theme_and_terminal_color_names(self):
        self.file.write_text(LIGHT_THEME)
        colors, light = read_theme_colors(self.file)
        self.assertIs(light, True)
        self.assertEqual(colors["red"], QColor("#aa0000"))

    def test_missing_and_broken_files_fall_back(self):
        self.assertEqual(read_theme_colors(self.file), ({}, None))
        self.file.write_bytes(b"\xff\xfe broken")
        self.assertEqual(read_theme_colors(self.file), ({}, None))
        theme = Theme(self.folder, follow_hyprland=False)
        self.assertFalse(theme.from_omarchy())
        self.assertEqual(theme.swatches(), [])
        self.assertTrue(theme.accent.isValid())

    def test_text_can_be_read(self):
        for text in (DARK_THEME, LIGHT_THEME):
            self.file.write_text(text)
            theme = Theme(self.folder, follow_hyprland=False)
            for back, front in (
                (theme.window, theme.text),
                (theme.window, theme.muted),
                (theme.accent, theme.on_accent),
            ):
                self.assertGreater(abs(back.lightness() - front.lightness()), 60)
            self.assertNotEqual(theme.workspace, theme.window)

    def test_switching_the_theme_is_followed(self):
        self.file.write_text(DARK_THEME)
        theme = Theme(self.folder, follow_hyprland=False)
        for text, light in ((LIGHT_THEME, True), (DARK_THEME, False)):
            # Omarchy replaces the whole folder
            new = self.folder / "next"
            new.mkdir()
            (new / "colors.toml").write_text(text)
            self.file.unlink()
            self.file.parent.rmdir()
            new.rename(self.file.parent)
            self.assertTrue(wait_for(lambda want=light: theme.is_light() == want, 3000))

    def test_style_sheet_is_complete(self):
        self.file.write_text(DARK_THEME)
        sheet = Theme(self.folder, follow_hyprland=False)._style_sheet()
        self.assertNotIn("@", sheet)
        self.assertIn("#ff8800", sheet)


class NewFeaturesTest(WindowTest):
    # Layout

    def test_every_tool_has_a_label_an_icon_and_a_tool(self):
        for name in TOOL_NAMES + GALLERY_NAMES:
            self.assertIn(name, TOOL_LABELS)
            self.assertIn(name, self.c._tools)
            self.assertFalse(self.w._tool_palette._buttons[name].icon().isNull())
        for name in TOOL_NAMES:
            self.assertTrue((ICON_FOLDER / f"{name}.svg").exists(), name)
        self.assertEqual(len(set(TOOL_KEYS.values())), len(TOOL_KEYS))

    def test_narrow_window(self):
        self.w.resize(420, 400)
        app.processEvents()
        self.assertLessEqual(self.w.width(), 640)
        for name in ("text", "brush", "rectangle"):
            self.tool(name)
            app.processEvents()
            self.assertLessEqual(self.w.width(), 640)

    def test_picking_from_the_gallery(self):
        palette = self.w._tool_palette
        palette._buttons["heart"].click()
        self.assertEqual(palette.active_tool, "heart")
        self.assertTrue(palette._gallery_button.isChecked())
        palette._buttons["pencil"].click()
        self.assertFalse(palette._gallery_button.isChecked())
        self.assertFalse(palette._buttons["heart"].isChecked())

    def test_actions_are_grey_when_they_would_do_nothing(self):
        w = self.w
        self.assertFalse(w._undo_action.isEnabled())
        self.assertFalse(w._crop_action.isEnabled())
        self.drag((50, 50), (90, 50))
        self.assertTrue(w._undo_action.isEnabled())
        self.key(Key.Key_Z, CTRL)
        self.assertFalse(w._undo_action.isEnabled())
        self.assertTrue(w._redo_action.isEnabled())
        self.tool("rectangle")
        self.drag((50, 50), (90, 90))
        self.assertTrue(w._undo_action.isEnabled())
        self.key(Key.Key_Escape)
        self.assertFalse(w._undo_action.isEnabled())
        self.w._edit_select_all()
        self.assertTrue(w._crop_action.isEnabled())
        self.assertTrue(w._cut_action.isEnabled())

    def test_zoom_slider(self):
        control = self.w._zoom_control
        self.assertEqual(control.label.text(), "100%")
        control.slider.setValue(control.slider.value() + 1)
        self.assertEqual(self.c.zoom_level(), 200)
        self.c.set_zoom(3200)
        self.assertEqual(control.slider.value(), control.slider.maximum())
        self.assertEqual(self.c.zoom_level(), 3200)

    def test_shortcuts_window_lists_everything(self):
        with mock.patch("mypaint.main_window.ShortcutsDialog.exec") as shown:
            QTest.keyClick(self.c, Key.Key_F1)
            QTest.keyClicks(self.c, "?")
        self.assertEqual(shown.call_count, 2)

    def test_space_pans_and_does_not_draw(self):
        self.c.set_zoom(400)
        before = self.c.visible_image_rect().center()
        start = before.x(), before.y()
        QTest.keyPress(self.c, Key.Key_Space)
        self.press(start)
        self.move((start[0] + 30, start[1] + 20))
        QTest.mouseRelease(self.c.viewport(), LEFT)
        QTest.keyRelease(self.c, Key.Key_Space)
        after = self.c.visible_image_rect().center()
        self.assertLess(after.x(), before.x())
        self.assertLess(after.y(), before.y())
        self.assertFalse(self.c.is_dirty())
        self.drag((after.x(), after.y()), (after.x() + 10, after.y()))
        self.assertTrue(self.c.is_dirty())

    # Drawing

    def test_every_gallery_shape_fills_its_box(self):
        self.w._fill_mode_combo.setCurrentIndex(1)
        self.c.color2 = QColor("red")
        for name in GALLERY_NAMES:
            with self.subTest(name):
                self.c.new_image(200, 200)
                self.block(0, 0, 200, 200, "white")
                self.tool(name)
                self.drag((50, 60), (149, 139))
                self.assertIn("100\xd780", self.w._selection_label.text())
                self.tool("pencil")
                image = self.c.image()
                white = image.pixel(0, 0)
                hit = [(x, y) for x in range(200) for y in range(200) if image.pixel(x, y) != white]
                xs, ys = [x for x, _ in hit], [y for _, y in hit]
                for found, wanted in zip(
                    (min(xs), max(xs), min(ys), max(ys)), (50, 149, 60, 139), strict=True
                ):
                    self.assertAlmostEqual(found, wanted, delta=2)

    def test_smooth_edges_can_be_turned_off(self):
        def shades():
            self.c.new_image(200, 200)
            self.drag((20, 20), (170, 120))
            self.key(Key.Key_Return)
            image = self.c.image()
            return {image.pixel(x, y) for x in range(200) for y in range(200)}

        for name in ("ellipse", "line", "brush", "star5"):
            with self.subTest(name):
                self.tool(name)
                self.w._smooth_check.setChecked(True)
                self.assertGreater(len(shades()), 2)
                self.w._smooth_check.setChecked(False)
                self.assertEqual(len(shades()), 2)

    def test_straight_smooth_lines_stay_sharp(self):
        for size in (1, 2, 3, 4):
            self.c.new_image()
            self.tool("rectangle")
            self.w._size_selector.set_size(size)
            self.drag((100, 100), (300, 200))
            self.key(Key.Key_Return)
            image = self.c.image()
            self.assertEqual(
                {image.pixel(x, 150) for x in range(50, 350)}, {0xFF000000, 0xFFFFFFFF}
            )
            dark = [x for x in range(50, 200) if image.pixel(x, 150) == 0xFF000000]
            self.assertEqual(len(dark), size)

    def test_brushes(self):
        self.tool("brush")
        self.w._size_selector.set_size(16)
        for index in range(self.w._brush_combo.count()):
            with self.subTest(self.w._brush_combo.itemText(index)):
                self.c.new_image()
                self.w._brush_combo.setCurrentIndex(index)
                self.drag((100, 100), (150, 120), (200, 100), (250, 140))
                before = self.c.image().copy()
                hit = [
                    y
                    for y in range(80, 140)
                    if self.c.image().pixelColor(150, y) != QColor("white")
                ]
                self.assertTrue(hit)
                self.c.undo()
                self.assertFalse(self.c.is_dirty())
                self.c.redo()
                self.assertEqual(self.c.image(), before)
                self.c.new_image()
                self.click((300, 300))
                self.assertTrue(self.c.is_dirty())

    def test_marker_does_not_darken_where_it_crosses_itself(self):
        self.tool("brush")
        self.w._brush_combo.setCurrentIndex(2)
        self.w._size_selector.set_size(12)
        self.drag(
            (100, 200), (200, 200), (300, 200), (300, 100), (200, 100), (200, 200), (200, 300)
        )
        self.assertEqual(self.px(200, 201), self.px(130, 201))
        self.assertNotIn(self.px(130, 201), (WHITE, BLACK))

    def test_long_strokes_stay_complete(self):
        self.tool("brush")
        self.w._brush_combo.setCurrentIndex(0)
        points = [(20 + i, 100 + (i % 20)) for i in range(0, 600, 3)]
        self.drag(*points)
        for x, y in points[2::15]:
            around = [QColor(self.px(x, y + dy)).lightness() for dy in range(-6, 7)]
            self.assertLess(min(around), 60, (x, y))

    def test_shift_draws_straight_with_the_pencil_and_brush(self):
        for name in ("pencil", "brush"):
            self.c.new_image()
            self.tool(name)
            self.drag((100, 100), (150, 180), (300, 110), mod=SHIFT)
            self.assertEqual(self.px(200, 100), BLACK)
            self.assertEqual(self.px(150, 180), WHITE)

    def test_eraser_moves_and_new_canvas_use_color_2(self):
        self.c.color2 = QColor("yellow")
        yellow = QColor("yellow").name(QColor.NameFormat.HexArgb)
        self.tool("eraser")
        self.click((50, 50))
        self.assertEqual(self.px(50, 50), yellow)
        self.tool("select_rect")
        self.drag((200, 200), (249, 249))
        self.drag((220, 220), (320, 320))
        self.key(Key.Key_Return)
        self.assertEqual(self.px(210, 210), yellow)
        self.c.resize_canvas(900, 600)
        self.assertEqual(self.px(850, 300), yellow)

    def test_fill_tolerance(self):
        self.block(0, 0, 400, 600, "#fafafa")
        self.block(400, 0, 400, 600, "#808080")
        self.c.color1 = QColor("red")
        self.tool("fill")
        self.w._tolerance_spin.setValue(0)
        self.click((500, 300))
        self.assertEqual(self.px(100, 100), "#fffafafa")
        self.c.undo()
        self.block(100, 100, 50, 50, "#f0f0f0")
        self.w._tolerance_spin.setValue(10)
        self.click((10, 10))
        self.assertEqual(self.px(120, 120), RED)
        self.assertEqual(self.px(500, 300), "#ff808080")

    def test_invert_colors(self):
        self.block(0, 0, 10, 10, "red")
        self.w._image_invert()
        self.assertEqual(self.px(5, 5), "#ff00ffff")
        self.assertEqual(self.px(50, 50), BLACK)
        self.c.undo()
        self.assertEqual(self.px(5, 5), RED)

    def test_format_keys_only_while_the_text_tool_is_used(self):
        self.key(Key.Key_B, CTRL)
        self.assertFalse(self.w._text_bold_btn.isChecked())
        self.text_box("a")
        self.key(Key.Key_B, CTRL)
        self.assertTrue(self.w._text_bold_btn.isChecked())
        self.assertEqual(self.w._text_tool.text(), "a")

    # Undo

    def big_paste(self):
        self.block(10, 10, 5, 5, "red")
        image = QImage(1000, 700, QImage.Format.Format_ARGB32)
        image.fill(QColor("blue"))
        self.w._paste(image)
        self.assertEqual(self.image_size(), (1000, 700))

    def test_paste_that_grows_the_canvas_is_one_step(self):
        self.big_paste()
        self.key(Key.Key_Return)
        self.assertEqual(self.px(12, 12), BLUE)
        self.c.undo()
        self.assertEqual(self.image_size(), (800, 600))
        self.assertEqual(self.px(12, 12), RED)
        self.assertFalse(self.c.is_dirty())
        self.c.redo()
        self.assertEqual(self.image_size(), (1000, 700))
        self.assertEqual(self.px(12, 12), BLUE)

    def test_dropping_such_a_paste_takes_the_room_back(self):
        for drop in (self.c.undo, lambda: self.key(Key.Key_Escape), self.w._edit_delete):
            self.big_paste()
            drop()
            self.assertEqual(self.image_size(), (800, 600))
            self.assertFalse(self.w._select_rect_tool.has_selection())
            self.assertFalse(self.c.is_dirty())

    def test_drawing_after_such_a_paste_is_its_own_step(self):
        self.big_paste()
        self.tool("pencil")
        self.drag((500, 500), (600, 500))
        self.c.undo()
        self.assertEqual(self.px(550, 500), BLUE)
        self.c.undo()
        self.assertEqual(self.image_size(), (800, 600))

    def test_cropping_a_moved_selection_is_one_step(self):
        self.block(100, 100, 50, 50, "red")
        self.tool("select_rect")
        self.drag((100, 100), (149, 149))
        self.drag((120, 120), (220, 220))
        self.w._image_crop()
        self.assertEqual(self.image_size(), (50, 50))
        self.assertEqual(self.px(25, 25), RED)
        self.c.undo()
        self.assertEqual(self.image_size(), (800, 600))
        self.assertEqual(self.px(120, 120), RED)
        self.assertFalse(self.c.is_dirty())

    # Files

    def test_failed_save_keeps_the_old_file(self):
        path = self.path("a.png")
        self.w._save_to(path)
        old = Path(path).read_bytes()
        with mock.patch("mypaint.services.file_service.QImageWriter.write", return_value=False):
            self.assertTrue(FileService.write_image(self.c.image(), path))
        self.assertEqual(Path(path).read_bytes(), old)
        self.assertEqual(os.listdir(self.dir.name), ["a.png"])

    def test_webp_keeps_every_pixel(self):
        self.drag((10, 10), (300, 200))
        path = self.path("a.webp")
        self.assertTrue(self.w._save_to(path))
        self.w.open_path(path)
        self.assertEqual(self.px(10, 10), BLACK)
        self.assertEqual(self.image_size(), (800, 600))

    def test_opening_a_name_that_does_not_exist_yet(self):
        path = self.path("new.png")
        self.w.open_or_create(path)
        self.assertEqual(self.c.file_path(), path)
        self.assertFalse(self.c.is_dirty())
        self.assertTrue(self.w._file_save())
        self.assertTrue(os.path.exists(path))

    def test_picture_from_a_pipe_counts_as_unsaved(self):
        self.block(0, 0, 10, 10, "red")
        self.w._save_to(self.path("a.png"))
        self.c.new_image()
        self.w.open_data(Path(self.path("a.png")).read_bytes())
        self.assertEqual(self.px(5, 5), RED)
        self.assertTrue(self.c.is_dirty())
        self.assertIsNone(self.c.file_path())
        with mock.patch.object(QMessageBox, "warning") as warning:
            self.w.open_data(b"nonsense")
        warning.assert_called_once()

    def test_large_pictures_open_as_a_whole(self):
        image = QImage(3000, 2000, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        self.c.load_image(image)
        self.assertLess(self.c.zoom_level(), 100)
        self.assertEqual(self.c.visible_image_rect().size(), image.size())

    def test_command_line_without_a_display(self):
        for option in ("--version", "--help"):
            result = subprocess.run(
                [sys.executable, "-m", "mypaint", option],
                capture_output=True,
                text=True,
                env={**os.environ, "QT_QPA_PLATFORM": "wayland", "WAYLAND_DISPLAY": "none"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("mypaint", result.stdout)

    # Settings

    def test_options_are_remembered(self):
        self.tool("brush")
        self.w._size_selector.set_size(24)
        self.w._brush_combo.setCurrentIndex(1)
        self.w._smooth_check.setChecked(False)
        self.w._rulers_action.setChecked(True)
        self.w._color_palette.set_custom_colors([QColor("#123456")])
        self.assertTrue(self.w.close())
        other = MainWindow()
        self.addCleanup(other.deleteLater)
        other._select_tool("brush")
        self.assertEqual(other._size_selector.current_size(), 24)
        self.assertEqual(other._brush_combo.currentIndex(), 1)
        self.assertFalse(other._smooth_check.isChecked())
        self.assertTrue(other._rulers_action.isChecked())
        self.assertEqual(other._color_palette.custom_colors(), [QColor("#123456")])

    def test_damaged_options_are_skipped(self):
        for text in (
            "nonsense",
            "[1]",
            '{"sizes": 3, "brush": 99, "tolerance": "x", "custom_colors": 5, "window": [],'
            ' "font_size": null, "smooth": "no"}',
        ):
            QSettings().setValue("options", text)
            window = MainWindow()
            self.assertEqual(window._tool_sizes["pencil"], 1)
            window.deleteLater()

    def test_custom_colors(self):
        palette = self.w._color_palette
        with mock.patch(
            "mypaint.widgets.color_palette.QColorDialog.getColor", return_value=QColor("#abcdef")
        ):
            palette.edit_color(2)
            palette.edit_color(2)
        self.assertEqual(self.c.color2, QColor("#abcdef"))
        self.assertEqual(palette.custom_colors(), [QColor("#abcdef")])

    # Desktop background

    def test_desktop_background(self):
        script = self.path("set-background")
        done = []
        self.w._wallpaper_service.finished.connect(done.append)
        self.block(0, 0, 10, 10, "red")
        for text, error in (('cp "$1" "$0.png"', ""), ("echo broken >&2; exit 1", "broken")):
            Path(script).write_text(f"#!/bin/sh\n{text}\n")
            os.chmod(script, 0o755)
            done.clear()
            with (
                mock.patch.object(wallpaper_service, "COMMAND", script),
                mock.patch.object(QMessageBox, "warning") as warning,
            ):
                self.w._set_wallpaper()
                self.assertTrue(wait_for(lambda: bool(done), 5000))
            self.assertEqual(done, [error])
            self.assertEqual(warning.called, bool(error))
        self.assertEqual(QImage(script + ".png").pixelColor(5, 5), QColor("red"))


if __name__ == "__main__":
    unittest.main()
