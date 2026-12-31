"""Read Claude Code logs into the history database.

Follows the reader rules in docs/LOG-FORMAT.md. Log files are opened read
only. Each file is read from where the last scan stopped, so running the scan
again only reads new lines; responses are keyed globally, so nothing is
counted twice even when a file is read again or a session sits in two folders.
"""

import hashlib
import json
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# A changed file is read on from where the last scan stopped. To notice a file
# that was rewritten rather than appended to, the first and last CHECK_BYTES
# before that point are hashed and compared.
CHECK_BYTES = 4096

# Record types we read.
HANDLED = {"assistant", "custom-title", "ai-title", "agent-name", "cost-state",
           "relocated", "derived-from"}
# Record types we know and ignore (several hold conversation text).
IGNORED = {
    "user", "attachment", "system", "queue-operation", "last-prompt",
    "atis-latch", "file-history-snapshot", "file-history-delta", "mode",
    "permission-mode", "tools-used", "api-request", "api-request-route",
    "api-request-shape", "api-request-blob", "call-started",
    "data-flow-records", "data-flow-incomplete", "artifact-autoreact-ledger",
    "pr-link", "bridge-session", "denial-counts", "session-owner",
    "summary",
}


@dataclass
class ScanStats:
    files_seen: int = 0
    files_read: int = 0
    files_reset: int = 0
    files_missing: int = 0
    files_unreadable: int = 0
    lines_read: int = 0
    bad_lines: int = 0
    unknown_lines: int = 0
    new_main: int = 0
    new_compact: int = 0
    repeats: int = 0
    unknown_types: Counter = field(default_factory=Counter)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _local_day(ts):
    if not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().date().isoformat()


def _int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def _usage_values(u: dict) -> dict:
    cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    return {
        "input_tokens": _int(u.get("input_tokens")),
        "output_tokens": _int(u.get("output_tokens")),
        "cache_write_tokens": _int(u.get("cache_creation_input_tokens")),
        "cache_write_5m": _int(cc.get("ephemeral_5m_input_tokens")),
        "cache_write_1h": _int(cc.get("ephemeral_1h_input_tokens")),
        "cache_read_tokens": _int(u.get("cache_read_input_tokens")),
    }


def find_log_files(projects: Path):
    """Yield (path, kind) for every transcript and .record file."""
    if not projects.is_dir():
        return
    for proj in sorted(p for p in projects.iterdir() if p.is_dir()):
        for f in sorted(proj.glob("*.jsonl")):
            yield f, "transcript"
        for sub in sorted(proj.glob("*/subagents")):
            for f in sorted(sub.rglob("*.record")):
                yield f, "record"
            for f in sorted(sub.rglob("*.jsonl")):
                yield f, "transcript"


class _Session:
    """Session fields collected during one scan, merged into the DB at the end."""

    def __init__(self):
        self.vals = {}
        self.cwd_ts = None    # timestamp of the line vals['cwd'] came from
        self.first_ts = None
        self.last_ts = None
        self.cost = None      # (totalCostUSD, models dict)
        self.derived = set()


class Reader:
    def __init__(self, conn, projects: Path):
        self.conn = conn
        self.projects = Path(projects)
        self.stats = ScanStats()
        self.sessions = {}

    # ---- public -----------------------------------------------------------

    def scan(self) -> ScanStats:
        started = _now()
        seen = set()
        for path, kind in find_log_files(self.projects):
            seen.add(str(path))
            self.stats.files_seen += 1
            self._scan_file(path, kind)
        self._mark_missing(seen)
        self._flush_sessions()
        self._fill_compact_models()
        s = self.stats
        self.conn.execute(
            "INSERT INTO scans(started, finished, files_seen, files_read, files_reset,"
            " files_missing, lines_read, bad_lines, unknown_lines, new_main, new_compact,"
            " repeats) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (started, _now(), s.files_seen, s.files_read, s.files_reset, s.files_missing,
             s.lines_read, s.bad_lines, s.unknown_lines, s.new_main, s.new_compact, s.repeats),
        )
        self.conn.commit()
        return s

    # ---- files ------------------------------------------------------------

    def _scan_file(self, path: Path, kind: str):
        try:
            st = path.stat()
        except OSError:
            return
        row = self.conn.execute("SELECT * FROM files WHERE path = ?", (str(path),)).fetchone()
        offset = 0
        if row is not None:
            if row["size"] == st.st_size and row["mtime_ns"] == st.st_mtime_ns:
                if row["missing_since"]:
                    self.conn.execute("UPDATE files SET missing_since = NULL WHERE path = ?",
                                      (str(path),))
                return
            offset = row["offset"]
            if st.st_size < offset or self._tail_hash(path, offset) != row["tail_hash"]:
                # Rewritten or truncated: read it all again. Keys prevent double counts.
                offset = 0
                self.stats.files_reset += 1

        try:
            with open(path, "rb") as fh:   # read only
                fh.seek(offset)
                data = fh.read()
        except OSError:
            # Locked or just deleted: leave it for the next scan.
            self.stats.files_unreadable += 1
            return
        end = data.rfind(b"\n")
        complete = data[: end + 1] if end >= 0 else b""
        new_offset = offset + len(complete)
        self.stats.files_read += 1

        for raw in complete.split(b"\n"):
            if not raw.strip():
                continue
            self.stats.lines_read += 1
            try:
                obj = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                self.stats.bad_lines += 1
                continue
            if not isinstance(obj, dict):
                self.stats.bad_lines += 1
                continue
            if kind == "record":
                self._record_line(obj, path)
            else:
                self._transcript_line(obj, path)

        tail = self._tail_hash(path, new_offset)
        now = _now()
        self.conn.execute(
            "INSERT INTO files(path, kind, size, mtime_ns, offset, tail_hash, first_seen, last_read)"
            " VALUES (?,?,?,?,?,?,?,?)"
            " ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime_ns=excluded.mtime_ns,"
            " offset=excluded.offset, tail_hash=excluded.tail_hash, last_read=excluded.last_read,"
            " missing_since=NULL",
            (str(path), kind, st.st_size, st.st_mtime_ns, new_offset, tail, now, now),
        )

    @staticmethod
    def _tail_hash(path: Path, offset: int) -> str:
        h = hashlib.sha1()
        try:
            with open(path, "rb") as fh:
                h.update(fh.read(min(offset, CHECK_BYTES)))
                start = max(CHECK_BYTES, offset - CHECK_BYTES)
                if start < offset:
                    fh.seek(start)
                    h.update(fh.read(offset - start))
        except OSError:
            return ""
        return h.hexdigest()

    def _mark_missing(self, seen):
        now = _now()
        for row in self.conn.execute(
                "SELECT path FROM files WHERE missing_since IS NULL").fetchall():
            if row["path"] not in seen:
                self.conn.execute("UPDATE files SET missing_since = ? WHERE path = ?",
                                  (now, row["path"]))
                self.stats.files_missing += 1

    # ---- lines ------------------------------------------------------------

    def _session(self, sid) -> _Session:
        s = self.sessions.get(sid)
        if s is None:
            s = self.sessions[sid] = _Session()
        return s

    def _transcript_line(self, obj: dict, path: Path):
        t = obj.get("type")
        if t not in HANDLED:
            if t not in IGNORED:
                self.stats.unknown_lines += 1
                self.stats.unknown_types[str(t)] += 1
            sid = obj.get("sessionId")
            if isinstance(sid, str):
                self._note_meta(self._session(sid), obj, path)
            return

        sid = obj.get("sessionId")
        if not isinstance(sid, str):
            sid = path.stem
        s = self._session(sid)
        self._note_meta(s, obj, path)

        if t == "assistant":
            self._assistant(obj, sid, path)
        elif t == "custom-title" and isinstance(obj.get("customTitle"), str):
            s.vals["custom_title"] = obj["customTitle"]
        elif t == "ai-title" and isinstance(obj.get("aiTitle"), str):
            s.vals["ai_title"] = obj["aiTitle"]
        elif t == "agent-name" and isinstance(obj.get("agentName"), str):
            s.vals["agent_name"] = obj["agentName"]
        elif t == "relocated" and isinstance(obj.get("relocatedCwd"), str):
            s.vals["relocated_cwd"] = obj["relocatedCwd"]
        elif t == "derived-from" and isinstance(obj.get("sessions"), list):
            s.derived.update(x for x in obj["sessions"] if isinstance(x, str))
        elif t == "cost-state":
            self._cost_state(obj, s)

    def _note_meta(self, s: _Session, obj: dict, path: Path):
        folder = self._project_folder(path)
        line_ts = obj["timestamp"] if isinstance(obj.get("timestamp"), str) else ""
        if isinstance(obj.get("cwd"), str):
            # cwd and its folder move together. Files are read in name order, so a
            # moved session needs the newest line, not the last one read.
            if s.cwd_ts is None or line_ts >= s.cwd_ts:
                s.cwd_ts = line_ts
                s.vals["cwd"] = obj["cwd"]
                s.vals["project_folder"] = folder
        elif "project_folder" not in s.vals:
            s.vals["project_folder"] = folder
        if isinstance(obj.get("entrypoint"), str):
            s.vals.setdefault("entrypoint", obj["entrypoint"])
        ts = obj.get("timestamp")
        if isinstance(ts, str):
            if s.first_ts is None or ts < s.first_ts:
                s.first_ts = ts
            if s.last_ts is None or ts > s.last_ts:
                s.last_ts = ts

    def _project_folder(self, path: Path):
        for p in path.parents:
            if p.parent == self.projects:
                return p.name
        return None

    def _assistant(self, obj, sid, path):
        msg = obj.get("message")
        if not isinstance(msg, dict):
            return
        model = msg.get("model")
        usage = msg.get("usage")
        if model == "<synthetic>" or not isinstance(usage, dict):
            return
        mid = msg.get("id")
        rid = obj.get("requestId")
        if not isinstance(mid, str) or not mid:
            return
        rid = rid if isinstance(rid, str) else ""
        self._insert("main", mid, rid, sid, obj.get("timestamp"),
                     model if isinstance(model, str) else None, usage, path)

    def _record_line(self, obj: dict, path: Path):
        att = obj.get("attachment")
        if obj.get("type") == "user":
            return  # the prompt sent to the side call: text, never stored
        if obj.get("type") != "attachment" or not isinstance(att, dict) \
                or att.get("type") != "model_call":
            self.stats.unknown_lines += 1
            self.stats.unknown_types["record:" + str(obj.get("type"))] += 1
            return
        came = att.get("came")
        if not isinstance(came, dict) or not isinstance(came.get("usage"), dict):
            return  # a call without a reply carries no usage
        rid = came.get("requestId")
        if not isinstance(rid, str) or not rid:
            return
        sid = obj.get("sessionId")
        if not isinstance(sid, str):
            # <project>/<session>/subagents/...: the session folder name
            sid = next((p.name for p in path.parents
                        if p.parent.parent == self.projects), path.stem)
        sent = att.get("sent") if isinstance(att.get("sent"), dict) else {}
        model = sent.get("model") if isinstance(sent.get("model"), str) else None
        self._session(sid)
        if att.get("source") not in (None, "compact"):
            self.stats.unknown_types["record-source:" + str(att.get("source"))] += 1
        self._insert("compact", "", rid, sid, obj.get("timestamp"), model, came["usage"], path)

    def _insert(self, source, mid, rid, sid, ts, model, usage, path):
        vals = _usage_values(usage)
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO responses(source, message_id, request_id, session_id, ts_utc,"
            " local_day, model, input_tokens, output_tokens, cache_write_tokens, cache_write_5m,"
            " cache_write_1h, cache_read_tokens, file_path) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (source, mid, rid, sid, ts if isinstance(ts, str) else None, _local_day(ts), model,
             vals["input_tokens"], vals["output_tokens"], vals["cache_write_tokens"],
             vals["cache_write_5m"], vals["cache_write_1h"], vals["cache_read_tokens"], str(path)),
        )
        if cur.rowcount:
            if source == "main":
                self.stats.new_main += 1
            else:
                self.stats.new_compact += 1
        else:
            self.stats.repeats += 1

    @staticmethod
    def _cost_state(obj, s: _Session):
        total = obj.get("totalCostUSD")
        mu = obj.get("modelUsage")
        if not isinstance(total, (int, float)) or not isinstance(mu, dict):
            return
        models = {}
        for name, m in mu.items():
            if not isinstance(m, dict):
                continue
            models[name] = {
                "input": _int(m.get("inputTokens")),
                "output": _int(m.get("outputTokens")),
                "cache_write": _int(m.get("cacheCreationInputTokens")),
                "cache_read": _int(m.get("cacheReadInputTokens")),
                "cost": m.get("costUSD") if isinstance(m.get("costUSD"), (int, float)) else 0.0,
            }
        # The tally never decreases; keep the highest (latest in file on ties).
        if s.cost is None or total >= s.cost[0]:
            s.cost = (float(total), models)

    # ---- merge ------------------------------------------------------------

    def _flush_sessions(self):
        for sid, s in self.sessions.items():
            row = self.conn.execute("SELECT * FROM sessions WHERE session_id = ?", (sid,)).fetchone()
            if row is None:
                self.conn.execute("INSERT INTO sessions(session_id) VALUES (?)", (sid,))
                row = self.conn.execute("SELECT * FROM sessions WHERE session_id = ?",
                                        (sid,)).fetchone()
            upd = {}
            for k, v in s.vals.items():
                if v is None:
                    continue
                if k == "entrypoint" and row["entrypoint"]:
                    continue
                if k in ("cwd", "project_folder") and row["cwd"] \
                        and (s.cwd_ts or "") < (row["last_ts"] or ""):
                    continue  # an older file of a moved session
                upd[k] = v
            if s.first_ts and (not row["first_ts"] or s.first_ts < row["first_ts"]):
                upd["first_ts"] = s.first_ts
            if s.last_ts and (not row["last_ts"] or s.last_ts > row["last_ts"]):
                upd["last_ts"] = s.last_ts
            if s.derived:
                old = set(filter(None, (row["derived_from"] or "").split(",")))
                upd["derived_from"] = ",".join(sorted(old | s.derived))
            if s.cost and (row["cs_cost_usd"] is None or s.cost[0] >= row["cs_cost_usd"]):
                upd["cs_cost_usd"] = s.cost[0]
                upd["cs_models"] = json.dumps(s.cost[1], sort_keys=True)
            if upd:
                cols = ", ".join(f"{k} = ?" for k in upd)
                self.conn.execute(f"UPDATE sessions SET {cols} WHERE session_id = ?",
                                  (*upd.values(), sid))
        self.sessions.clear()

    def _fill_compact_models(self):
        """Compaction calls have no model; use the parent session's main model."""
        self.conn.execute(
            "UPDATE responses SET model = ("
            "  SELECT r.model FROM responses r WHERE r.session_id = responses.session_id"
            "  AND r.source = 'main' AND r.model IS NOT NULL"
            "  GROUP BY r.model ORDER BY COUNT(*) DESC LIMIT 1)"
            " WHERE source = 'compact' AND model IS NULL"
        )


def scan(conn, projects: Path) -> ScanStats:
    return Reader(conn, projects).scan()
