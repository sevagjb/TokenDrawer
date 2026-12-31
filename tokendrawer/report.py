"""Totals from the history database, and a comparison with ccusage."""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

FIELDS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")
CS_FIELDS = {"input_tokens": "input", "output_tokens": "output",
             "cache_write_tokens": "cache_write", "cache_read_tokens": "cache_read"}


@dataclass
class SessionTotals:
    session_id: str
    title: str
    project: str
    entrypoint: str
    first_ts: str
    last_ts: str
    responses: int = 0
    main: dict = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))
    compact: dict = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))
    compact_calls: int = 0
    cost_state_tokens: int = None   # cost-state, models seen in the logs only
    side_model_tokens: int = 0      # cost-state models not in the logs (title generation)
    derived_from: str = ""
    relocated_cwd: str = ""
    has_title: bool = True          # False: title is the start of the session ID

    @property
    def main_total(self) -> int:
        return sum(self.main.values())

    @property
    def compact_total(self) -> int:
        return sum(self.compact.values())

    @property
    def total(self) -> int:
        return self.main_total + self.compact_total

    @property
    def automated(self) -> bool:
        return self.entrypoint == "sdk-cli" and self.responses <= 1

    @property
    def unaccounted(self) -> int:
        if self.cost_state_tokens is None:
            return 0
        return max(0, self.cost_state_tokens - self.total)


TITLE_FIELDS = ("custom_title", "ai_title", "agent_name")


def title_of(row) -> str:
    for k in TITLE_FIELDS:
        if row[k]:
            return row[k]
    return row["session_id"][:8]


def load_sessions(conn) -> list:
    out = {}
    for row in conn.execute("SELECT * FROM sessions"):
        out[row["session_id"]] = SessionTotals(
            session_id=row["session_id"], title=title_of(row),
            project=row["cwd"] or row["project_folder"] or "(unknown)",
            entrypoint=row["entrypoint"] or "", first_ts=row["first_ts"] or "",
            last_ts=row["last_ts"] or "", derived_from=row["derived_from"] or "",
            relocated_cwd=row["relocated_cwd"] or "",
            has_title=any(row[k] for k in TITLE_FIELDS))
    models = {}
    sums = ", ".join(f"SUM({f}) AS {f}" for f in FIELDS)
    for r in conn.execute(f"SELECT session_id, source, model, COUNT(*) AS n, MIN(ts_utc) AS t0,"
                          f" {sums} FROM responses GROUP BY session_id, source, model"):
        s = out.get(r["session_id"])
        if s is None:
            continue
        bucket = s.main if r["source"] == "main" else s.compact
        for f in FIELDS:
            bucket[f] += r[f] or 0
        if r["source"] == "main":
            s.responses += r["n"]
        else:
            s.compact_calls += r["n"]
        if r["model"]:
            models.setdefault(s.session_id, set()).add(r["model"])
    for row in conn.execute("SELECT session_id, cs_models FROM sessions WHERE cs_models IS NOT NULL"):
        s = out[row["session_id"]]
        cs = json.loads(row["cs_models"])
        seen = models.get(s.session_id, set())
        logged = side = 0
        for name, m in cs.items():
            n = sum(m.get(v, 0) for v in CS_FIELDS.values())
            if name in seen or not seen:
                logged += n
            else:
                side += n
        s.cost_state_tokens = logged
        s.side_model_tokens = side
    return list(out.values())


def first_response_day(conn) -> dict:
    return {r["session_id"]: r["day"] for r in conn.execute(
        "SELECT session_id, MIN(local_day) AS day FROM responses GROUP BY session_id")}


def fmt(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def print_report(conn, show_automated=False, out=print):
    sessions = [s for s in load_sessions(conn) if s.responses or s.compact_calls]
    days = first_response_day(conn)
    own = [s for s in sessions if not s.automated]
    auto = [s for s in sessions if s.automated]

    def line(label, ss):
        main = sum(s.main_total for s in ss)
        comp = sum(s.compact_total for s in ss)
        out(f"  {label:<28}{len(ss):>6} sessions  {fmt(main + comp):>9} total"
            f"  {fmt(main):>9} ccusage-compatible  {fmt(comp):>8} compaction")

    out("TOTALS")
    line("All", sessions)
    line("Your sessions", own)
    line("Automated sessions", auto)

    by_project = {}
    for s in own:
        by_project.setdefault(s.project, []).append(s)
    out("")
    out("PROJECTS (your sessions)")
    for proj, ss in sorted(by_project.items(), key=lambda kv: -sum(s.total for s in kv[1])):
        out("")
        out(f"{proj}  —  {len(ss)} sessions, {fmt(sum(s.total for s in ss))} tokens")
        for s in sorted(ss, key=lambda s: -s.total):
            extra = f"  (+{fmt(s.compact_total)} compaction)" if s.compact_total else ""
            out(f"  {days.get(s.session_id) or '?':<11} {fmt(s.total):>9}  {s.responses:>4} resp"
                f"  {s.session_id[:8]}  {s.title}{extra}")

    out("")
    out(f"AUTOMATED SESSIONS (entrypoint sdk-cli, at most 1 response): {len(auto)} sessions,"
        f" {fmt(sum(s.total for s in auto))} tokens")
    auto_projects = {}
    for s in auto:
        auto_projects.setdefault(s.project, []).append(s)
    for proj, ss in sorted(auto_projects.items()):
        out(f"  {proj}: {len(ss)} sessions, {fmt(sum(s.total for s in ss))} tokens")
        if show_automated:
            for s in sorted(ss, key=lambda s: s.first_ts):
                out(f"    {days.get(s.session_id) or '?':<11} {fmt(s.total):>9}  {s.session_id[:8]}")

    unacc = [s for s in sessions if s.unaccounted]
    out("")
    out(f"UNACCOUNTED (Claude Code's cost-state is higher than the logs): {len(unacc)} sessions")
    for s in sorted(unacc, key=lambda s: -s.unaccounted):
        out(f"  {s.session_id[:8]}  {fmt(s.unaccounted):>9} unaccounted  {s.title}")

    scan = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
    missing = conn.execute("SELECT COUNT(*) FROM files WHERE missing_since IS NOT NULL").fetchone()[0]
    if scan:
        out("")
        out(f"Last scan {scan['finished']}: {scan['files_read']} of {scan['files_seen']} files read,"
            f" {scan['lines_read']} lines, {scan['bad_lines']} unreadable,"
            f" {scan['unknown_lines']} of unknown type skipped."
            f" {missing} files kept in history after deletion.")


def compare_ccusage(conn, ccusage_json: dict, active_minutes=60, out=print) -> dict:
    """Compare ccusage-compatible (main source) totals per session with ccusage."""
    ours = {s.session_id: s for s in load_sessions(conn)}
    theirs = {x["period"]: x for x in ccusage_json.get("session", [])
              if x.get("agent", "claude") == "claude"}
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=active_minutes)).isoformat()
    keymap = {"input_tokens": "inputTokens", "output_tokens": "outputTokens",
              "cache_write_tokens": "cacheCreationTokens", "cache_read_tokens": "cacheReadTokens"}
    res = {"match": 0, "differ": [], "active": [], "only_ccusage": [], "only_ours": []}
    for sid, c in theirs.items():
        s = ours.get(sid)
        if s is None:
            res["only_ccusage"].append(sid)
            continue
        diff = {f: s.main[f] - c.get(k, 0) for f, k in keymap.items() if s.main[f] != c.get(k, 0)}
        if not diff:
            res["match"] += 1
        elif s.last_ts.replace("Z", "+00:00") >= cutoff:
            res["active"].append((sid, diff))
        else:
            res["differ"].append((sid, diff))
    res["only_ours"] = [sid for sid, s in ours.items()
                        if sid not in theirs and (s.responses or s.compact_calls)]
    our_main = sum(s.main_total for s in ours.values())
    their_total = sum(sum(c.get(k, 0) for k in keymap.values()) for c in theirs.values())
    out(f"ccusage Claude sessions: {len(theirs)}, ours with usage: "
        f"{sum(1 for s in ours.values() if s.responses or s.compact_calls)}")
    out(f"Exact match in all four fields: {res['match']}")
    out(f"Differ, finished: {len(res['differ'])}; differ, active in last {active_minutes} min:"
        f" {len(res['active'])}")
    for sid, d in res["differ"] + res["active"]:
        out(f"  {sid[:8]}  " + ", ".join(f"{k} {v:+,}" for k, v in d.items()))
    out(f"Only in ccusage: {len(res['only_ccusage'])}; only in TokenDrawer: {len(res['only_ours'])}")
    for sid in res["only_ccusage"] + res["only_ours"]:
        out(f"  {sid}")
    out(f"Totals: ccusage {fmt(their_total)}, TokenDrawer ccusage-compatible {fmt(our_main)},"
        f" plus compaction {fmt(sum(s.compact_total for s in ours.values()))}")
    return res
