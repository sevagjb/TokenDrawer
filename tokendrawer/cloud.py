"""Cloud usage: project reports pasted from Claude, and counts from the own receiver.

A report ("Project usage report", copied from Project settings > Usage) holds a running
total per thread, without dates. The receiver (receiver/ in this repo) holds the token
counts that cloud sessions send themselves, with times. Neither holds conversations.
"""

import json
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

MAX_REPORT = 1_000_000
MAX_ANSWER = 8_000_000
PROJECT_THREAD = "remote_projects"  # app.entrypoint of a thread in a Claude project

_HEAD = re.compile(r"^Project usage report \(([^)]+)\)$", re.M)
_NAME = re.compile(r"^Project: (.+)$", re.M)
_TOTAL = re.compile(r"^Tokens: ([\d.,]+[KMB]?)\b", re.M)
_THREAD = re.compile(r"^- (?P<title>.*?)(?: \[[^\[\]]*\])?: (?P<total>[\d.,]+[KMB]?) tokens\b(?P<rest>.*)$")
_PARTS = re.compile(r"([\d.,]+[KMB]?) (in|out|cache read|cache write)\b")
_UNIT = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}


class CloudError(ValueError):
    """A message for the person using the app."""


def number(text: str) -> int:
    unit = _UNIT.get(text[-1:], 1)
    return round(float(text.rstrip("KMB").replace(",", "")) * unit)


# ---- reports --------------------------------------------------------------

@dataclass
class Report:
    project: str
    copied: datetime
    total: int
    threads: list = field(default_factory=list)  # (title, tokens, {part: tokens})

    @property
    def counted(self) -> int:
        return sum(t[1] for t in self.threads)


def parse_report(text: str) -> Report:
    if len(text) > MAX_REPORT:
        raise CloudError("This text is too long to be a usage report.")
    text = text.replace("\r\n", "\n").strip()
    head, name, total = _HEAD.search(text), _NAME.search(text), _TOTAL.search(text)
    if not (head and name):
        raise CloudError("This isn't a usage report. In Claude, open the project, then Project"
                         " settings, Usage, and click the copy icon.")
    try:
        copied = datetime.fromisoformat(head[1].replace("Z", "+00:00"))
        if copied.tzinfo is None:
            copied = copied.replace(tzinfo=timezone.utc)
        threads = []
        for line in text.split("\n"):
            m = _THREAD.match(line.strip())
            if m:
                parts = {k: number(n) for n, k in _PARTS.findall(m["rest"])}
                threads.append((m["title"].strip()[:300], number(m["total"]), parts))
        return Report(name[1].strip()[:200], copied, number(total[1]) if total else 0, threads)
    except (ValueError, OverflowError) as e:
        raise CloudError("The numbers or the date in this report could not be read.") from e


def save_report(conn, report: Report, target: str) -> bool:
    """Store a report. False when the same one was already there."""
    copied = report.copied.astimezone(timezone.utc).isoformat()
    if not report.threads:
        raise CloudError("This report has no threads with tokens yet.")
    with conn:
        conn.execute("INSERT INTO cloud_targets(project, target) VALUES (?, ?)"
                     " ON CONFLICT(project) DO UPDATE SET target = excluded.target",
                     (report.project.casefold(), target))
        cur = conn.execute(
            "INSERT OR IGNORE INTO cloud_reports(project, name, copied_at, local_day, total)"
            " VALUES (?,?,?,?,?)",
            (report.project.casefold(), report.project, copied,
             report.copied.astimezone().date().isoformat(), report.total))
        if not cur.rowcount:
            return False
        seen = {}
        for title, tokens, parts in report.threads:
            n = seen[title] = seen.get(title, -1) + 1  # two threads can have the same title
            conn.execute(
                "INSERT INTO cloud_threads(report_id, title, n, tokens, input_tokens, output_tokens,"
                " cache_read_tokens, cache_write_tokens) VALUES (?,?,?,?,?,?,?,?)",
                (cur.lastrowid, title, n, tokens, parts.get("in", 0), parts.get("out", 0),
                 parts.get("cache read", 0), parts.get("cache write", 0)))
    return True


def remove_project(conn, project: str):
    key = project.casefold()
    with conn:
        conn.execute("DELETE FROM cloud_threads WHERE report_id IN"
                     " (SELECT id FROM cloud_reports WHERE project = ?)", (key,))
        conn.execute("DELETE FROM cloud_reports WHERE project = ?", (key,))
        conn.execute("DELETE FROM cloud_targets WHERE project = ?", (key,))


@dataclass
class CloudProject:
    name: str
    target: str
    copied: datetime
    threads: dict  # {(title, n): [(day, tokens), ...]}, day '' for what came before the first report


def load_projects(conn) -> list:
    """Each project as its newest report shows it, with what later reports added."""
    reports = {}
    for r in conn.execute("SELECT * FROM cloud_reports ORDER BY project, copied_at"):
        reports.setdefault(r["project"], []).append(r)
    targets = dict(conn.execute("SELECT project, target FROM cloud_targets").fetchall())
    out = []
    for key, rows in reports.items():
        history = {}
        for i, r in enumerate(rows):
            now = {(t["title"], t["n"]): t["tokens"] for t in
                   conn.execute("SELECT title, n, tokens FROM cloud_threads WHERE report_id = ?", (r["id"],))}
            for thread, tokens in now.items():
                steps = history.setdefault(thread, [])
                change = tokens - sum(s[1] for s in steps)
                if change > 0:
                    steps.append(("" if i == 0 else r["local_day"], change))
                while change < 0:  # a lower number: take it off the newest steps
                    day, last = steps.pop()
                    change += last
                    if change > 0:
                        steps.append((day, change))
            newest = now
        out.append(CloudProject(rows[-1]["name"], targets.get(key, ""),
                                datetime.fromisoformat(rows[-1]["copied_at"]),
                                {k: v for k, v in history.items() if k in newest and v}))
    return out


# ---- receiver -------------------------------------------------------------

def clean_address(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    try:
        u = urlsplit(text)
        port = u.port
    except ValueError:
        raise CloudError("This address isn't valid.") from None
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise CloudError("Use an address like http://192.168.1.20:4319")
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return f"{u.scheme}://{host}" + (f":{port}" if port else "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


# Straight to the receiver: no proxy, and it can't send the app somewhere else
_open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect).open


def _ask(address: str, query: dict) -> dict:
    try:
        with _open(f"{address}/data?{urlencode(query)}", timeout=5) as r:
            data = r.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise CloudError("The receiver answers, but it needs the newer version"
                             " (receiver/compose.yaml).") from None
        raise CloudError(f"The receiver answered with error {e.code}.") from None
    except (OSError, ValueError):
        raise CloudError("The receiver can't be reached.") from None
    try:
        answer = json.loads(data) if len(data) <= MAX_ANSWER else None
        if isinstance(answer["id"], str) and isinstance(answer["next"], int) \
                and isinstance(answer["rows"], list):
            return answer
    except (ValueError, TypeError, KeyError):
        pass
    raise CloudError("This address isn't a TokenDrawer receiver.")


def _row(r):
    """The values to store, or None for a line that can't be used."""
    if not isinstance(r, dict) or r.get("delta") is not True:
        return None
    try:
        tokens, when = float(r["tokens"]), int(r["time"])
        day = datetime.fromtimestamp(when / 1e9).date().isoformat()
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    if not when or not math.isfinite(tokens) or not 0 < tokens < 1e12:
        return None
    def text(key):
        return str(r.get(key) or "")[:200]
    session = text("ccr.session.id") or text("session.id")
    if not session:
        return None
    return (session, text("start"), str(when), text("type"), text("model"), text("query_source"),
            text("vcs.repository.name"), text("app.entrypoint"), day, round(tokens))


def pull(conn, address: str) -> int:
    """Read what is new from the receiver. Returns the number of new counts."""
    new = 0
    first = _ask(address, {"from": 0, "limit": 0})
    key = "receiver:" + first["id"][:100]
    saved = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    position = int(saved[0]) if saved else 0
    for _ in range(1000):
        answer = _ask(address, {"from": position})
        if answer["id"] != first["id"]:
            raise CloudError("The receiver changed while reading. The next refresh tries again.")
        with conn:  # the counts and the position together, so nothing is read twice or skipped
            for r in filter(None, map(_row, answer["rows"])):
                new += conn.execute(
                    "INSERT OR IGNORE INTO cloud_usage(session_id, start_ns, time_ns, type, model,"
                    " query_source, repository, entrypoint, local_day, tokens)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)", r).rowcount
            conn.execute("INSERT INTO meta(key, value) VALUES (?, ?)"
                         " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (key, str(answer["next"])))
        if answer["next"] <= position:
            break
        position = answer["next"]
    return new
