import argparse
import os
import sys

import mypaint


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="mypaint", description="A simple paint program for Linux, at home on Omarchy."
    )
    parser.add_argument(
        "file",
        nargs="?",
        help="picture to open, '-' to read one from standard input, or the name for a new one",
    )
    parser.add_argument("--version", action="version", version=f"mypaint {mypaint.__version__}")
    # What is left over may be meant for Qt, such as -platform
    return parser.parse_known_args()[0]


def main() -> None:
    # First, so that --help and --version work without a display, and at once
    arguments = parse_arguments()
    data = sys.stdin.buffer.read() if arguments.file == "-" else None

    # Prefer Wayland, but still start in an X11 session
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
    from mypaint.app import create_app, use_desktop_dialogs
    from mypaint.main_window import MainWindow

    use_desktop_dialogs()
    app = create_app()
    window = MainWindow()
    window.show()
    if data is not None:
        window.open_data(data)
    elif arguments.file:
        window.open_or_create(arguments.file)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
