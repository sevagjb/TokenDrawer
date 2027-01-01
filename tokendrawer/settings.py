"""What is remembered next to the database: the appearance in settings.json, the widget in widget.json."""

import json
import os
import sys
from pathlib import Path

from .limits import CARD

THEMES = ("windows", "light", "dark")
LEVELS = range(0, 31, 5)  # transparency in percent
DEFAULTS = {"theme": "windows", "level": 0}
WIDGET = {"on": False, "top": True, "hidden": ["Fable"],  # names from CARD
          "x": None, "y": None}  # in screen pixels


def clean(theme, level) -> dict:
    return {"theme": theme if theme in THEMES else DEFAULTS["theme"],
            "level": level if type(level) is int and level in LEVELS else DEFAULTS["level"]}


def load(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return clean(data.get("theme"), data.get("level"))
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


def load_widget(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        found = {key: data[key] for key, value in WIDGET.items()
                 if key in data and type(data[key]) is (int if value is None else type(value))}
        if "hidden" not in found and data.get("fable") is True:  # from before version 0.7
            found["hidden"] = []
    except (OSError, ValueError, TypeError, AttributeError):
        found = {}
    if "hidden" in found:
        found["hidden"] = [name for name in CARD if name in found["hidden"]]
        if len(found["hidden"]) == len(CARD):
            del found["hidden"]
    if not ("x" in found and "y" in found):
        found.update(x=None, y=None)
    return {**WIDGET, **found}


def keep_inside(x, y, width, height, area) -> tuple[int, int]:
    """The nearest place where the window is completely inside area (left, top, right, bottom)."""
    left, top, right, bottom = area
    return max(left, min(x, right - width)), max(top, min(y, bottom - height))


def save(path: Path, settings: dict):
    path = Path(path)
    new = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps(settings), encoding="utf-8")
        os.replace(new, path)
    except OSError as e:
        print(f"TokenDrawer: settings not saved: {e}", file=sys.stderr)
