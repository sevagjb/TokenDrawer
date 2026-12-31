"""Theme and transparency, remembered in settings.json next to the database."""

import json
import os
import sys
from pathlib import Path

THEMES = ("windows", "light", "dark")
LEVELS = range(0, 31, 5)  # transparency in percent
DEFAULTS = {"theme": "windows", "level": 0}


def clean(theme, level) -> dict:
    return {"theme": theme if theme in THEMES else DEFAULTS["theme"],
            "level": level if type(level) is int and level in LEVELS else DEFAULTS["level"]}


def load(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return clean(data.get("theme"), data.get("level"))
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


def save(path: Path, settings: dict):
    path = Path(path)
    new = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps(settings), encoding="utf-8")
        os.replace(new, path)
    except OSError as e:
        print(f"TokenDrawer: settings not saved: {e}", file=sys.stderr)
