"""Where the logs and the history database live."""

import os
from pathlib import Path


def projects_dir() -> Path:
    """Claude Code's projects folder (read only)."""
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    root = Path(base) if base else Path.home() / ".claude"
    return root / "projects"


def claude_file() -> Path:
    """Claude Code's own state file, which holds the plan limits (read only)."""
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home()) / ".claude.json"


def default_db_path() -> Path:
    """%LOCALAPPDATA%\\TokenDrawer\\history.db, outside the repo."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    return root / "TokenDrawer" / "history.db"
