"""The plan limits: 5-hour, weekly, and the weekly parts such as Fable, Code, Chat and Cowork.

They come from files on this PC, whichever is newer:
- limits.json next to the history database, written every few minutes by the Ulanzi D200
  plugin (sevagjb/ulanzideck_claude).
- .claude.json, where Claude Code can keep the last limits it received. Its format isn't
  documented, and not every PC has them there.

This uses no login and asks no server. Anything unexpected is left out. Only percentages
and times are used.
"""

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_SIZE = 100_000_000
FULL, CLOSE = 100, 80
OLD = timedelta(minutes=15)  # the plugin checks every 5 minutes
PRODUCTS = (("claude_code", "Code"), ("chat", "Chat"), ("cowork", "Cowork"))
CARD = ("Chat", "5-hour", "Code", "Cowork", "Weekly", "Fable")  # the widget, two in a row


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return min(100, max(0, value))


def _time(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (AttributeError, ValueError):
        return None


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def parse(data) -> dict | None:
    """{'checked': time, 'limits': {name: (percent, reset time or None)}}, or None."""
    data = _dict(data)
    cache = _dict(data.get("cachedUsageUtilization"))
    usage = _dict(cache.get("utilization"))
    account = _dict(data.get("oauthAccount")).get("accountUuid")
    if account and cache.get("accountUuid") and cache["accountUuid"] != account:
        return None  # from an account that is no longer signed in
    try:
        checked = datetime.fromtimestamp(cache["fetchedAtMs"] / 1000, timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None

    limits = {}
    for key, name in (("five_hour", "5-hour"), ("seven_day", "Weekly")):
        entry = _dict(usage.get(key))
        if _number(entry.get("utilization")) is not None:
            limits[name] = (_number(entry["utilization"]), _time(entry.get("resets_at")))
    for entry in _list(usage.get("limits")):
        name = {"session": "5-hour", "weekly_all": "Weekly"}.get(str(entry.get("kind")))
        if entry.get("kind") == "weekly_scoped":
            name = _dict(_dict(entry.get("scope")).get("model")).get("display_name")
        if isinstance(name, str) and name and _number(entry.get("percent")) is not None:
            limits[name[:30]] = (_number(entry["percent"]), _time(entry.get("resets_at")))

    # Which part of the weekly limit went to Code, Chat and Cowork
    if "Weekly" in limits:
        weekly, reset = limits["Weekly"]
        split = _dict(usage.get("seven_day_breakdown")).get("rows")
        rows = {str(r.get("key")): r for r in _list(split)}
        if rows or weekly == 0:
            for key, name in PRODUCTS:
                row = rows.get(key)  # no row: not used this week
                part = 0 if row is None else _number(row.get("percent_of_limit"))
                if part is None and _number(row.get("percent")) is not None:
                    part = _number(row["percent"]) * weekly / 100
                if part is not None:
                    limits[name] = (part, reset)
    return {"checked": checked, "limits": limits} if limits else None


def parse_shared(data) -> dict | None:
    """The same as parse, for the plugin's limits.json."""
    data = _dict(data)
    entries = _dict(data.get("limits"))
    try:
        checked = datetime.fromtimestamp(data["checked"], timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    names = {"five_hour": "5-hour", "seven_day": "Weekly",
             **{f"seven_day_by_{key}": name for key, name in PRODUCTS}}
    limits = {}
    for key, entry in entries.items():
        entry = _dict(entry)
        name = names.get(key)
        if not name and not key.startswith("seven_day_by_"):
            name = entry.get("name")  # a model
        percent = _number(entry.get("percent"))
        if not isinstance(name, str) or not name or percent is None:
            continue
        try:
            reset = datetime.fromtimestamp(entry["reset"], timezone.utc)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            reset = None
        limits[name[:30]] = (percent, reset)
    return {"checked": checked, "limits": limits} if limits else None


def newest(*sources):
    """The limits from the source that was checked last."""
    found = [f for f in (s.read() for s in sources) if f]
    return max(found, key=lambda f: f["checked"], default=None)


class Limits:
    """One file, read again only when it changed."""

    def __init__(self, path: Path, parse=parse):
        self.path = Path(path)
        self._parse = parse
        self._seen = self._last = None

    def read(self):
        try:
            stat = self.path.stat()
            seen = (stat.st_mtime_ns, stat.st_size)
            if seen != self._seen and stat.st_size <= MAX_SIZE:
                self._last = self._parse(json.loads(self.path.read_text(encoding="utf-8")))
                self._seen = seen
        except (OSError, ValueError, RecursionError):
            pass  # missing, or being written right now: keep the last numbers
        return self._last


def view(found, now: datetime) -> dict:
    """What the page shows. now has a time zone."""
    if not found:
        return {"main": [_meter("5-hour", None, "", now), _meter("Weekly", None, "", now)], "parts": [],
                "text": "No limits yet. They come from the Claude usage plugin in Ulanzi Studio."}
    limits = found["limits"]
    main = [_meter(name, limits.get(name), "Not reported", now) for name in ("5-hour", "Weekly")]
    products = [name for _, name in PRODUCTS]
    models = sorted(n for n in limits if n not in ("5-hour", "Weekly", *products))
    # One model, because at most four fit next to each other
    parts = [_meter(n, limits[n], "", now) for n in [*models[:1], *(p for p in products if p in limits)]]
    return {"main": main, "parts": parts,
            "text": f"Limits last checked {_when(found['checked'], now)}"}


def card(found, now: datetime, hidden=("Fable",)) -> dict:
    """What the desktop widget shows: every chosen meter, also without a number, so it keeps its size."""
    limits = found["limits"] if found else {}
    meters = [_meter(name, limits.get(name), "Not reported", now) for name in CARD if name not in hidden]
    old = bool(found) and now - found["checked"] > OLD
    if not found:
        lines = ["No limits yet", "They come from Ulanzi Studio"]
    elif old:
        lines = [f"Last checked {_when(found['checked'], now)}", "Open Ulanzi Studio to update"]
    else:
        # All others are part of the week, so they have the same reset time
        weekly = any(m["name"] != "5-hour" for m in meters)
        resets = [_meter(name, limits.get(name), "Not reported", now) for name in ("5-hour", "Weekly")
                  if (weekly if name == "Weekly" else name not in hidden)]
        lines = [f"{m['name']} {m['text'][0].lower()}{m['text'][1:]}" for m in resets if m["text"]]
        lines = [*lines, f"Last checked {_when(found['checked'], now)}", ""][:2]
    return {"meters": meters, "lines": lines, "old": old}


def _meter(name, limit, missing, now) -> dict:
    out = {"name": name, "percent": None, "value": "–%", "text": missing, "state": ""}
    if limit is None:
        return out
    percent, reset = limit
    if reset and reset <= now:  # a new period began after this was saved
        return {**out, "text": f"Reset {_when(reset, now)}"}
    percent = round(percent)
    return {**out, "percent": percent, "value": f"{percent}%",
            "text": f"Resets {_when(reset, now)}" if reset else "",
            "state": "full" if percent >= FULL else "close" if percent >= CLOSE else ""}


def _when(time: datetime, now: datetime) -> str:
    time, now = time.astimezone(), now.astimezone()
    days = (time.date() - now.date()).days
    if days == 0:
        return f"at {time:%H:%M}"
    if 0 < days < 7:
        return f"{time:%a} at {time:%H:%M}"
    from .dashboard import short_date
    return f"{short_date(time.date().isoformat(), now.date())} at {time:%H:%M}"
