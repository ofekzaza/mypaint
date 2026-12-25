![mypaint logo](mypaint.svg)

# mypaint

MS Paint for Linux, made for [Omarchy](https://omarchy.org): it follows your theme, runs natively on
Wayland and is driven from the keyboard. Built with PySide6.

![mypaint with a drawing open](docs/screenshot.png)

Created with vibe coding and love.

Open for use, modification, and inspiration.

## Features

- Pencil, four brushes (round, calligraphy, marker, airbrush), eraser, fill with tolerance, color picker, magnifier and text
- Line, curve, polygon, rectangle, rounded rectangle, ellipse, and a gallery with triangles, arrows, stars, speech bubbles and more. Every shape can be moved and resized before it is placed
- Outline and fill styles, dashed lines, smooth or hard edges
- Rectangular and free-form selection: move, resize, copy, crop, see-through color
- Color 1 / color 2, the Paint colors, the colors of your theme, and ten of your own
- Resize, skew, rotate, flip, invert colors, or drag the edges of the canvas
- Rulers, pixel grid, thumbnail and full screen in the View menu
- Opens PNG / BMP / JPEG / GIF / WebP / SVG, saves PNG / BMP / JPEG / WebP

### On Omarchy

- Colors, rounded corners and font follow the desktop, and change with it while the window is open
- File > Set as Desktop Background uses the picture as your wallpaper
- Opens a screenshot straight from the region you select:

```bash
grim -g "$(slurp)" - | mypaint -
```

It works on other desktops too, with a plain light or dark look.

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

A name that does not exist yet starts a new picture with that name, and `-` reads a picture from a pipe.
To install it as a command for your user, run `uv tool install .` in this folder.

### Shortcuts

`F1` shows all of them in the app.

| Key | Does |
| --- | --- |
| `S` `W` | Select, free-form select |
| `P` `B` `E` `F` | Pencil, brush, eraser, fill |
| `I` `Z` `T` | Pick color, magnifier, text |
| `L` `C` `G` | Line, curve, polygon |
| `R` `U` `O` `A` | Rectangle, rounded rectangle, ellipse, arrow |
| `[` `]` | Smaller / larger size |
| `X` | Swap color 1 and color 2 |
| `Shift` while drawing | Square, circle, or straight line |
| Arrows (`Shift` = 10 px) | Nudge a floating shape or selection |
| `Enter` / `Esc` | Place / drop a floating shape or selection |
| `Esc` while dragging a canvas edge | Cancel |
| `Ctrl` `B` / `I` / `U` while typing | Bold, italic, underline |
| `Ctrl` `A` while typing | Select all the text, to restyle or replace it |
| `Ctrl` + wheel, `Ctrl` `+` `-` `0` `9` | Zoom in, out, 100%, fit to window |
| `Space` + drag, middle mouse drag | Move the view |
| `Shift` + wheel | Scroll sideways |
| `Ctrl` `R` / `G` | Rulers / pixel grid |
| `Ctrl` `Shift` `X` / `I` | Crop to selection / invert colors |
| `Ctrl` `W` / `E` | Resize and skew / properties |
| `F11` / `Ctrl` `Q` | Full screen / quit |

### The curve tool

Drag a line and release, then click twice to bend it. `Enter` or right click finishes it early.

## Tests

```bash
uv run python -m unittest
```

## License

MIT — see [LICENSE](LICENSE).
