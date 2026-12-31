"""What the dashboard shows, worked out from the history database.

No window code here. Every number comes from the same rows as `report`, so
"All" plus the automatic sessions always equals the report's total.
"""

import re
import sqlite3
import sys
import threading
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import store
from .reader import scan
from .report import first_response_day, load_sessions

PERIODS = {"today": 1, "d7": 7, "d30": 30, "all": None}  # days, today included
CHART_DAYS = 14
COLORS = ("blue", "orange", "aqua")  # the three largest projects; the rest is grey
OTHER = "other"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

WORKTREE = re.compile(r"[\\/]\.claude[\\/]worktrees[\\/].*$", re.I)
WORKTREE_FOLDER = re.compile(r"--claude-worktrees-.*$", re.I)
SCRATCH = re.compile(r"[\\/]Claude[\\/]scratch-workspaces[\\/]", re.I)


# ---- text -----------------------------------------------------------------

def short(n: int, decimals: int = 1) -> str:
    if n < 1_000:
        return str(n)
    if n < 999_500:
        return f"{n / 1_000:.0f}k"
    if n < 999_500_000:
        return f"{n / 1_000_000:.{decimals}f}M"
    return f"{n / 1_000_000_000:.{decimals}f}B"


def short_date(day, today: date) -> str:
    """'22 Dec', with the year once that could mean two different days."""
    if not day:
        return "unknown date"
    d = date.fromisoformat(day)
    year = f" {d.year}" if (today - d).days >= 365 else ""
    return f"{d.day} {MONTHS[d.month - 1][:3]}{year}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# ---- projects -------------------------------------------------------------

def project_path(cwd: str) -> str:
    """The project a folder belongs to: worktrees go with their own project."""
    if SCRATCH.search(cwd):
        return ""  # a chat without a project
    return WORKTREE.sub("", cwd).rstrip("\\/") or cwd


def _key(path: str) -> str:
    return path.replace("/", "\\").lower()


def _folder_name(path: str) -> str:
    """How Claude Code writes a path as a folder name."""
    return re.sub(r"[^A-Za-z0-9]", "-", path).lower()


def group_projects(paths) -> dict:
    """{session path: (key, project path)} for every path given."""
    out, known = {}, {}
    for p in sorted(paths):
        if re.search(r"[\\/]", p):
            root = project_path(p)
            out[p] = (_key(root) or OTHER, root)
            known.setdefault(_folder_name(root), out[p])
    for p in paths:
        if p not in out:  # only the folder name is known
            root = WORKTREE_FOLDER.sub("", p)
            out[p] = known.get(root.lower(), (_key(root), root))
    return out


def _names(projects: dict) -> dict:
    """{key: name}: the last folder, with its parent when two are the same."""
    parts = {k: [x for x in re.split(r"[\\/]", p) if x] or [p] for k, p in projects.items()}
    count = {}
    for v in parts.values():
        count[v[-1].lower()] = count.get(v[-1].lower(), 0) + 1
    return {k: "Other" if k == OTHER else
            f"{v[-1]} ({v[-2]})" if count[v[-1].lower()] > 1 and len(v) > 1 else v[-1]
            for k, v in parts.items()}


# ---- data -----------------------------------------------------------------

@dataclass
class Row:
    """One session on one day."""
    session_id: str
    project: str
    day: str
    tokens: int
    responses: int


class Snapshot:
    """The database in memory, so a click never waits for a scan."""

    def __init__(self, conn):
        conn.execute("BEGIN")  # one consistent view, also while another program scans
        try:
            sessions = [s for s in load_sessions(conn) if s.responses or s.compact_calls]
            self.started = first_response_day(conn)
            rows = conn.execute(
                "SELECT session_id, local_day, SUM(source = 'main') AS responses,"
                " SUM(input_tokens + output_tokens + cache_write_tokens + cache_read_tokens)"
                " AS tokens FROM responses GROUP BY session_id, local_day").fetchall()
        finally:
            conn.rollback()
        automatic = [s for s in sessions if s.automated]
        self.automatic_count = len(automatic)
        self.automatic_tokens = sum(s.total for s in automatic)
        self.sessions = {s.session_id: s for s in sessions if not s.automated}

        groups = group_projects({s.project for s in self.sessions.values()})
        self.paths = {}
        for key, path in groups.values():
            self.paths.setdefault(key, path)
        self.names = _names(self.paths)
        self.rows = [Row(r["session_id"], groups[self.sessions[r["session_id"]].project][0],
                         r["local_day"] or "", r["tokens"], r["responses"])
                     for r in rows if r["session_id"] in self.sessions]
        self.first_day = min((r.day for r in self.rows if r.day), default=None)

        # Colors go by all-time size, so they stay the same when the period changes.
        ranked = _sum_by(self.rows, lambda r: r.project)
        ranked = sorted((k for k in ranked if k != OTHER), key=lambda k: (-ranked[k], k))
        self.colors = dict(zip(ranked, COLORS))


def _sum_by(rows, key) -> dict:
    out = {}
    for r in rows:
        out[key(r)] = out.get(key(r), 0) + r.tokens
    return out


# ---- view -----------------------------------------------------------------

def build_view(snap: Snapshot, period: str, project: str, today: date) -> dict:
    """Everything on screen for one period and one project ('' is all projects)."""
    if period not in PERIODS:
        period = "d30"
    if project not in snap.names:
        project = ""
    length = PERIODS[period]
    since = (today - timedelta(days=length - 1)).isoformat() if length else ""
    in_period = [r for r in snap.rows if r.day >= since]
    everything = sum(r.tokens for r in in_period)
    shown = [r for r in in_period if not project or r.project == project]
    total = sum(r.tokens for r in shown)

    when = {"today": "today", "d7": "last 7 days", "d30": "last 30 days"}.get(period)
    if when is None:
        when = "all dates"
        if snap.first_day:
            d = date.fromisoformat(snap.first_day)
            when = f"since {d.day} {MONTHS[d.month - 1]}"
            if d.year != today.year:
                when += f" {d.year}"
    name = snap.names[project] if project else "All projects"

    sessions = _sessions(snap, shown, today)
    sub = plural(len(sessions), "session")
    if project and everything:
        share = total / everything * 100
        sub += f", {'under 1' if 0 < share < 1 else round(share)}% of your tokens"

    message = None
    if not sessions:
        who = f" for {name}" if project else ""
        when_text = when if period in ("today", "all") else f"in the {when}"
        message = {"title": f"No sessions{who} {when_text}",
                   "text": "" if period == "all" else "Choose a longer period to see older sessions."}
    return {
        "period": period, "project": project,
        "heading": f"{name}, {when}", "total": short(total), "tokens": total, "sub": sub,
        "projects": _projects(snap, in_period, everything, project),
        "chart": _chart(snap, project, since, today),
        "sessions": sessions, "message": message,
    }


def _projects(snap, rows, everything, selected) -> list:
    totals = _sum_by(rows, lambda r: r.project)
    if selected:
        totals.setdefault(selected, 0)  # keep the selected project in the list
    out = [{"key": "", "name": "All projects", "path": "", "total": short(everything),
            "tokens": everything, "share": 1 if everything else 0, "color": "muted"}]
    for key in sorted(totals, key=lambda k: (-totals[k], snap.names[k].lower())):
        out.append({"key": key, "name": snap.names[key], "path": snap.paths[key],
                    "total": short(totals[key]), "tokens": totals[key],
                    "share": totals[key] / everything if everything else 0,
                    "color": snap.colors.get(key, OTHER)})
    return out


def _sessions(snap, rows, today) -> list:
    tokens = _sum_by(rows, lambda r: r.session_id)
    responses = {}
    for r in rows:
        responses[r.session_id] = responses.get(r.session_id, 0) + r.responses
    project = {r.session_id: r.project for r in rows}
    out = []
    for sid in sorted(tokens, key=lambda k: (-tokens[k], k)):
        s = snap.sessions[sid]
        started = short_date(snap.started.get(sid), today)
        out.append({
            "id": sid, "title": s.title if s.has_title else f"Untitled session, {started}",
            "project": snap.names[project[sid]], "color": snap.colors.get(project[sid], OTHER),
            "started": started, "responses": responses[sid],
            "unaccounted": short(s.unaccounted, 2) if s.unaccounted else "–",
            "total": short(tokens[sid], 2), "tokens": tokens[sid]})
    return out


def _chart(snap, project, since, today) -> dict:
    days = [(today - timedelta(days=n)).isoformat() for n in range(CHART_DAYS - 1, -1, -1)]
    per_day = {d: {} for d in days}
    for r in snap.rows:
        if r.day in per_day and (not project or r.project == project):
            per_day[r.day][r.project] = per_day[r.day].get(r.project, 0) + r.tokens
    step = _axis_step(max(sum(v.values()) for v in per_day.values()))
    out = []
    for day in days:
        grey = [k for k in per_day[day] if k not in snap.colors]
        parts = [{"name": snap.names[k], "color": c, "tokens": per_day[day][k]}
                 for k, c in snap.colors.items() if per_day[day].get(k)]
        if sum(per_day[day][k] for k in grey):
            parts.append({"name": snap.names[grey[0]] if len(grey) == 1 else "Other", "color": OTHER,
                          "tokens": sum(per_day[day][k] for k in grey)})
        for p in parts:
            p["height"] = p["tokens"] / (3 * step)
        d = date.fromisoformat(day)
        text = ", ".join(f"{p['name']} {short(p['tokens'])}"
                         for p in sorted(parts, key=lambda p: -p["tokens"]))
        out.append({"day": day, "label": str(d.day), "faded": day < since, "parts": parts,
                    "text": f"{d.day} {MONTHS[d.month - 1][:3]}: {text or 'nothing recorded'}"})
    axis = [short(step * n).replace(".0", "") for n in (3, 2, 1)] if step else ["", "", ""]
    return {"days": out, "axis": axis + ["0"]}


def _axis_step(highest: int) -> int:
    """A round number that fits the highest day in three steps."""
    if not highest:
        return 0
    unit = 1
    while True:
        for n in (1, 2, 5):
            if n * unit * 3 >= highest:
                return n * unit
        unit *= 10


# ---- scanning -------------------------------------------------------------

class Dashboard:
    """Keeps the snapshot up to date. Safe to call from several threads."""

    def __init__(self, db: Path, projects: Path, today=date.today):
        self.db, self.projects, self.today = Path(db), Path(projects), today
        self.snapshot = None
        self.scanned = False
        self.error = None     # why the last scan failed
        self.skipped = 0      # files that were in use during the last scan
        self._lock = threading.Lock()

    def load(self):
        """Read the database without scanning."""
        with self._lock:
            self._try(self._load)

    def refresh(self):
        """Read new log lines, then the database."""
        with self._lock:
            ok = self._try(self._scan)
            if not ok:
                error = self.error
                self._try(self._load)  # the history can still be shown
                self.error = error
            self.scanned = True

    def _try(self, action) -> bool:
        try:
            action()
        except Exception as e:  # shown in the window; the next refresh tries again
            print(f"TokenDrawer: {type(e).__name__}: {e}", file=sys.stderr)
            self.error = _reason(e)
            return False
        self.error = None
        return True

    def _load(self):
        conn = store.connect(self.db)
        try:
            self.snapshot = Snapshot(conn)
        finally:
            conn.close()

    def _scan(self):
        conn = store.connect(self.db)
        try:
            if self.projects.is_dir():
                self.skipped = scan(conn, self.projects).files_unreadable
            elif conn.execute("SELECT COUNT(*) FROM responses").fetchone()[0]:
                raise FileNotFoundError(2, "Folder not found", str(self.projects))
            self.snapshot = Snapshot(conn)
        finally:
            conn.close()

    def view(self, period: str, project: str) -> dict:
        snap = self.snapshot
        view = {"period": period, "project": project, "empty": True, "notice": None,
                "automatic": None}
        if snap and snap.automatic_count:
            view["automatic"] = {"total": short(snap.automatic_tokens),
                                 "tokens": snap.automatic_tokens,
                                 "text": plural(snap.automatic_count, "login renewal")
                                 + ", all dates. Not included above."}
        if snap and snap.rows:
            view.update(build_view(snap, period, project, self.today()), empty=False)
            if self.error:
                view["notice"] = ("The last scan failed, so these numbers can be out of date. "
                                  f"{self.error} TokenDrawer tries again every minute.")
            elif self.skipped:
                view["notice"] = (f"{plural(self.skipped, 'log file')} could not be opened. "
                                  "TokenDrawer tries again every minute.")
        elif self.error:
            view["message"] = {"title": "The scan failed",
                               "text": f"{self.error} TokenDrawer tries again every minute."}
        elif not self.scanned:
            view["message"] = {"title": "Reading your Claude Code logs",
                               "text": "The first time can take a moment."}
        else:
            view["message"] = {
                "title": "No data yet",
                "text": f"No Claude Code sessions of your own were found in {self.projects}. "
                        "New sessions appear here within a minute."}
        return view


def _reason(e: Exception) -> str:
    if isinstance(e, sqlite3.OperationalError) and "locked" in str(e):
        return "Another program is using the history database."
    if isinstance(e, sqlite3.Error):
        return f"The history database gave an error: {e}."
    if isinstance(e, FileNotFoundError) and e.filename:
        return f"Not found: {e.filename}."
    if isinstance(e, PermissionError) and e.filename:
        return f"No access to {e.filename}."
    return f"{type(e).__name__}: {e}."
