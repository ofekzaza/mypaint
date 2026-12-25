from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mypaint.services.theme_service import theme
from mypaint.widgets.tool_palette import TOOL_KEYS, TOOL_LABELS

Rows = list[tuple[str, str]]

MOUSE_AND_KEYS: Rows = [
    ("Smaller / larger size", "[  ]"),
    ("Swap color 1 and 2", "X"),
    ("Square, circle, straight line", "Shift + drag"),
    ("Move by 1 / 10 pixels", "Arrows / Shift + Arrows"),
    ("Place what is floating", "Enter"),
    ("Drop what is floating", "Esc"),
    ("Zoom", "Ctrl + wheel"),
    ("Scroll sideways", "Shift + wheel"),
    ("Move the view", "Space + drag, middle drag"),
]


def _menu_rows(menu: QMenu) -> Rows:
    native = QKeySequence.SequenceFormat.NativeText
    return [
        (
            action.text().replace("&", "").rstrip(".\u2026"),
            ", ".join(key.toString(native) for key in action.shortcuts()),
        )
        for action in menu.actions()
        if action.shortcuts()
    ]


class ShortcutsDialog(QDialog):
    """Every shortcut. The ones in the menus are read from there, so none can be missing."""

    def __init__(self, menus: list[QMenu], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts")

        tools = [(TOOL_LABELS[name], key) for name, key in TOOL_KEYS.items()]
        sections = [(menu.title().replace("&", ""), _menu_rows(menu)) for menu in menus]
        columns = QHBoxLayout()
        columns.setSpacing(32)
        for column in (
            [("Tools", tools)],
            [section for section in sections if section[0] in ("File", "Edit", "Help")],
            [section for section in sections if section[0] not in ("File", "Edit", "Help")],
            [("While drawing", MOUSE_AND_KEYS)],
        ):
            columns.addLayout(self._column(column))

        page = QWidget()
        page.setLayout(columns)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(page)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll)
        layout.addWidget(buttons)
        hint = page.sizeHint()
        self.resize(hint.width() + 48, hint.height() + 80)

    @staticmethod
    def _column(sections: list[tuple[str, Rows]]) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        row = 0
        for title, rows in sections:
            if row:
                grid.setRowMinimumHeight(row, 14)
                row += 1
            heading = QLabel(title)
            font = heading.font()
            font.setBold(True)
            heading.setFont(font)
            grid.addWidget(heading, row, 0, 1, 2)
            for what, keys in rows:
                row += 1
                grid.addWidget(QLabel(what), row, 0)
                key_label = QLabel(keys)
                key_label.setStyleSheet(f"color: {theme().muted.name()}")
                grid.addWidget(key_label, row, 1, Qt.AlignmentFlag.AlignRight)
            row += 1
        grid.setRowStretch(row, 1)
        return grid
