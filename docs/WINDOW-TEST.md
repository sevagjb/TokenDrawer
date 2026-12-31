# Window test (step 3a)

Tested on 31 December 2026 on Windows 11 Pro 26H2 (build 26300.10253), 2560×1600 at 150% and 240 Hz, with Python 3.13 and pywebview 6.2.1.

## Result

Blur and 20 px corners each work, but not together with the methods tried.

| | Blur | See-through, no blur | Solid |
|---|---|---|---|
| Clean corners | Windows' own, about 8 px | 20 px | 20 px |
| Readable text | Yes | Poor over busy windows | Yes |
| Window shadow | Yes | No | No |
| Transparency slider | Yes | Yes | Not used |

Cutting the blurred window to 20 px fails: the edge is jagged and the blur still fills the square corners.

![The four variants at 30% transparency](window-test/variants.png)
![Top left corner, 8 times enlarged](window-test/corners.png)

**Recommendation:** blur with Windows' own corners. `DESIGN.md` already allows this.

## Also checked, in all three modes

- Light and dark follow Windows while the window is open.
- Moving, resizing, minimizing, maximizing and restoring work, and the size is kept. Closing was tested in blur mode.
- Moving: about 235 window updates per second. Resizing: about 70 to 85. The page kept drawing at 240 frames per second.
- During a fast resize the page can briefly lag behind the window edge.

## Needed in the dashboard

pywebview doesn't do these itself. The code is in `experiments/window_test/window_test.py`.

- Turn on the blur, and again after each theme change, because pywebview resets it.
- Keep the blur when another window has focus.
- Hide and show the page after minimizing, or it stays invisible.
- Remove the Windows frame while keeping its styles, or the window changes size when restored.

## Not tested

Several monitors, other display scales, Windows 10, battery saver, and Windows' own "Transparency effects" setting turned off.

## Run it

```
py -3.13 -m venv .venv
.venv\Scripts\pip install -r experiments\window_test\requirements.txt
.venv\Scripts\python experiments\window_test\window_test.py
```
