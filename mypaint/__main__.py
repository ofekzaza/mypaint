import os
import sys

from mypaint.app import create_app
from mypaint.main_window import MainWindow


def main():
    # Prefer Wayland, but still start in an X11 session
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    app = create_app()
    window = MainWindow()
    window.show()
    arguments = app.arguments()[1:]
    if arguments:
        window.open_path(arguments[0])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
