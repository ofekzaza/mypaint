![mypaint logo](mypaint.svg)

# mypaint

A minimal MS Paint–style drawing application for Linux, built with PySide6.

Created with vibe coding and love.

Open for use, modification, and inspiration.

## Features

- Brush, pencil, line, curve, rectangle, ellipse, polygon, arrow, text, and selection tools
- Fill and stroke style controls
- Zoom with pixel grid
- Color palette with color 1 / color 2
- Undo / redo
- Transparent selection mode
- Opens PNG / BMP / JPEG / GIF / WebP / SVG, saves PNG / BMP / JPEG
- Rulers and thumbnail (View menu)

## Edit and bugs

open issue and if i have power i fill try to fix,
you can always open a PR and i will review it.
thanks and enjoy!

fyi i dont know if you accually can do any of this, i dont have power to go over the github settings :(

## Usage

```bash
uv run mypaint
uv run mypaint picture.png
```

### Shortcuts

| Key | Does |
| --- | --- |
| `S` `P` `B` `E` `F` `I` `Z` `T` | Select, pencil, brush, eraser, fill, pick color, magnifier, text |
| `L` `C` `R` `O` | Line, curve, rectangle, ellipse |
| `[` `]` | Smaller / larger size |
| `X` | Swap color 1 and color 2 |
| `Shift` while drawing | Square, circle, or straight line |
| Arrows (`Shift` = 10 px) | Nudge a floating shape or selection |
| `Enter` / `Esc` | Place / drop a floating shape or selection |
| `Ctrl` `A` while typing | Select all the text, to restyle or replace it |
| `Esc` while dragging a canvas edge | Cancel |
| `Ctrl` + wheel, `Ctrl` `+` `-` `0` `9` | Zoom in, out, 100%, fit to window |
| Middle mouse drag | Pan |

## Tests

```bash
uv run python -m unittest
```

## comment

to use the curve line feature, click and drag the mouse to draw a curve line. then release, move the mouse and click twice to bend it. Enter or right click finishes it early.

## License

MIT — see [LICENSE](LICENSE).
