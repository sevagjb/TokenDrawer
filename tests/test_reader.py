"""Reader and report tests. All samples are made up."""

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tokendrawer import store
from tokendrawer.__main__ import main
from tokendrawer.reader import scan
from tokendrawer.report import compare_ccusage, load_sessions, print_report

SID = "0b7c9e2a-1111-4222-8333-444455556666"
SID2 = "5d6e7f80-aaaa-4bbb-8ccc-ddddeeeeffff"
AUTO = "9f9f9f9f-0000-4000-8000-000000000001"
SECRET = "PRIVATE-CONVERSATION-TEXT"


def usage(i=4, o=310, cw=1200, cr=45000):
    return {"input_tokens": i, "output_tokens": o, "cache_creation_input_tokens": cw,
            "cache_read_input_tokens": cr,
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": cw}}


def assistant(mid, rid, sid=SID, ts="2026-12-01T09:15:02.123Z", model="claude-opus-5-5",
              entry="claude-desktop", cwd="C:\\Users\\alex\\code\\demo-app", **u):
    return {"type": "assistant", "sessionId": sid, "requestId": rid, "timestamp": ts,
            "cwd": cwd, "entrypoint": entry, "isSidechain": False,
            "message": {"id": mid, "model": model, "type": "message", "usage": usage(**u),
                        "content": [{"type": "text", "text": SECRET}]}}


def user(sid=SID, text=SECRET, entry="claude-desktop", cwd="C:\\Users\\alex\\code\\demo-app"):
    return {"type": "user", "sessionId": sid, "timestamp": "2026-12-01T09:15:00.000Z",
            "cwd": cwd, "entrypoint": entry, "message": {"role": "user", "content": text}}


def compact(rid, sid=SID, **u):
    return {"type": "attachment", "sessionId": sid, "agentId": "a1b2c3", "isSidechain": True,
            "timestamp": "2026-12-01T10:02:00.000Z",
            "attachment": {"type": "model_call", "source": "compact",
                           "sent": {"model": None, "max_tokens": 20000, "prompt": SECRET},
                           "came": {"requestId": rid, "stop_reason": "end_turn",
                                    "usage": usage(**u), "text": SECRET}}}


def cost_state(total, models, sid=SID):
    return {"type": "cost-state", "sessionId": sid, "totalCostUSD": total,
            "modelUsage": {m: {"inputTokens": v[0], "outputTokens": v[1],
                               "cacheReadInputTokens": v[3], "cacheCreationInputTokens": v[2],
                               "costUSD": 0.1} for m, v in models.items()}}


def write(path: Path, lines, mode="w"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="\n") as fh:
        for ln in lines:
            fh.write((ln if isinstance(ln, str) else json.dumps(ln)) + "\n")


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.projects = self.tmp / "projects"
        self.proj = self.projects / "C--Users-alex-code-demo-app"
        self.conn = store.connect(self.tmp / "out" / "history.db")

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scan(self):
        return scan(self.conn, self.projects)

    def totals(self, source="main"):
        return self.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(input_tokens+output_tokens+cache_write_tokens"
            "+cache_read_tokens),0) FROM responses WHERE source=?", (source,)).fetchone()

    def test_repeated_lines_count_once_and_synthetic_skipped(self):
        a = assistant("msg_1", "req_1")
        syn = assistant("msg_s", "req_s", model="<synthetic>", i=0, o=0, cw=0, cr=0)
        write(self.proj / f"{SID}.jsonl", [user(), a, a, a, assistant("msg_2", "req_2"), syn])
        st = self.scan()
        self.assertEqual(st.new_main, 2)
        self.assertEqual(st.repeats, 2)
        self.assertEqual(tuple(self.totals()), (2, 2 * (4 + 310 + 1200 + 45000)))

    def test_second_run_counts_nothing_twice_and_reads_only_new_lines(self):
        f = self.proj / f"{SID}.jsonl"
        write(f, [user(), assistant("msg_1", "req_1")])
        self.scan()
        st = self.scan()
        self.assertEqual((st.files_read, st.new_main, st.repeats), (0, 0, 0))
        write(f, [assistant("msg_2", "req_2")], mode="a")
        st = self.scan()
        self.assertEqual((st.files_read, st.new_main, st.repeats, st.files_reset), (1, 1, 0, 0))
        self.assertEqual(self.totals()[0], 2)

    def test_partial_last_line_is_read_once_complete(self):
        f = self.proj / f"{SID}.jsonl"
        write(f, [assistant("msg_1", "req_1")])
        half = json.dumps(assistant("msg_2", "req_2"))
        with open(f, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(half[:40])
        st = self.scan()
        self.assertEqual((st.new_main, st.bad_lines), (1, 0))
        with open(f, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(half[40:] + "\n")
        st = self.scan()
        self.assertEqual((st.new_main, st.bad_lines), (1, 0))

    def test_rewritten_file_is_reread_without_double_counting(self):
        f = self.proj / f"{SID}.jsonl"
        write(f, [assistant("msg_1", "req_1"), assistant("msg_2", "req_2")])
        self.scan()
        mtime = f.stat().st_mtime_ns
        write(f, [assistant("msg_1", "req_1"), assistant("msg_3", "req_3")])  # same size, new bytes
        os.utime(f, ns=(mtime + 10**9, mtime + 10**9))
        st = self.scan()
        self.assertEqual((st.files_reset, st.new_main, st.repeats), (1, 1, 1))
        self.assertEqual(self.totals()[0], 3)  # msg_2 stays in history

    def test_history_kept_when_logs_are_deleted(self):
        f = self.proj / f"{SID}.jsonl"
        write(f, [user(), assistant("msg_1", "req_1"), {"type": "ai-title", "aiTitle": "Demo"}])
        self.scan()
        f.unlink()
        st = self.scan()
        self.assertEqual(st.files_missing, 1)
        self.assertEqual(self.totals()[0], 1)
        s = {x.session_id: x for x in load_sessions(self.conn)}[SID]
        self.assertEqual(s.title, "Demo")
        self.assertEqual(self.scan().files_missing, 0)  # not reported again

    def test_moved_session_in_two_folders_counts_once(self):
        a = assistant("msg_1", "req_1")
        write(self.proj / f"{SID}.jsonl", [a])
        write(self.projects / "C--Users-alex-code-other" / f"{SID}.jsonl",
              [a, {"type": "relocated", "relocatedCwd": "C:\\Users\\alex\\code\\other",
                   "sessionId": SID}])
        st = self.scan()
        self.assertEqual((st.new_main, st.repeats), (1, 1))

    def test_moved_session_belongs_to_its_newest_project(self):
        old = assistant("msg_1", "req_1", ts="2026-12-01T10:00:00.000Z", cwd="C:\\z-old")
        new = assistant("msg_2", "req_2", ts="2026-12-02T10:00:00.000Z", cwd="C:\\a-new")
        write(self.projects / "C--z-old" / f"{SID}.jsonl", [old])   # read last
        write(self.projects / "C--a-new" / f"{SID}.jsonl", [new])
        self.scan()
        self.assertEqual(load_sessions(self.conn)[0].project, "C:\\a-new")
        # a later change to the old file doesn't move it back
        write(self.projects / "C--z-old" / f"{SID}.jsonl", [old], mode="a")
        self.scan()
        self.assertEqual(load_sessions(self.conn)[0].project, "C:\\a-new")

    def test_file_that_cannot_be_opened_is_retried(self):
        write(self.proj / f"{SID}.jsonl", [assistant("msg_1", "req_1")])
        write(self.proj / f"{SID2}.jsonl", [assistant("msg_2", "req_2", sid=SID2)])
        real_open = open

        def locked(path, *a, **kw):
            if str(path).endswith(f"{SID}.jsonl"):
                raise PermissionError("in use")
            return real_open(path, *a, **kw)

        with mock.patch("builtins.open", locked):
            st = self.scan()
        self.assertEqual((st.new_main, st.files_unreadable), (1, 1))
        self.assertEqual(self.scan().new_main, 1)

    def test_compaction_is_a_separate_source(self):
        write(self.proj / f"{SID}.jsonl", [assistant("msg_1", "req_1", i=1, o=1, cw=1, cr=7)])
        rec = self.proj / SID / "subagents" / "model-calls" / "calls.jsonl.record"
        no_reply = compact("req_c0")
        del no_reply["attachment"]["came"]
        write(rec, [compact("req_c1", i=10, o=20, cw=0, cr=70), compact("req_c1", i=10, o=20, cw=0, cr=70),
                    no_reply])
        st = self.scan()
        self.assertEqual((st.new_main, st.new_compact), (1, 1))
        self.assertEqual(tuple(self.totals("compact")), (1, 100))
        model = self.conn.execute("SELECT model FROM responses WHERE source='compact'").fetchone()[0]
        self.assertEqual(model, "claude-opus-5-5")
        s = {x.session_id: x for x in load_sessions(self.conn)}[SID]
        self.assertEqual((s.main_total, s.compact_total, s.total), (10, 100, 110))

    def test_cost_state_unaccounted_ignores_side_models(self):
        write(self.proj / f"{SID}.jsonl", [
            assistant("msg_1", "req_1", i=1, o=1, cw=1, cr=1),
            cost_state(0.5, {"claude-opus-5-5": (1, 1, 1, 1)}),
            cost_state(0.9, {"claude-opus-5-5": (1, 1, 1, 1), "claude-haiku-5-5": (900, 100, 0, 0)}),
        ])
        write(self.proj / f"{SID2}.jsonl", [
            assistant("msg_2", "req_2", sid=SID2, i=1, o=1, cw=1, cr=1),
            cost_state(2.0, {"claude-opus-5-5": (5, 5, 1, 1)}, sid=SID2),
            cost_state(1.0, {"claude-opus-5-5": (1, 1, 1, 1)}, sid=SID2),  # lower: ignored
        ])
        self.scan()
        by = {x.session_id: x for x in load_sessions(self.conn)}
        self.assertEqual((by[SID].unaccounted, by[SID].side_model_tokens), (0, 1000))
        self.assertEqual(by[SID2].unaccounted, 8)
        out = io.StringIO()
        with redirect_stdout(out):
            print_report(self.conn)
        self.assertIn("UNACCOUNTED (Claude Code's cost-state is higher than the logs): 1 sessions",
                      out.getvalue())

    def test_automated_sessions_are_marked_and_counted(self):
        write(self.proj / f"{SID}.jsonl", [assistant("msg_1", "req_1"), assistant("msg_2", "req_2")])
        write(self.projects / "C--WINDOWS-system32" / f"{AUTO}.jsonl",
              [user(sid=AUTO, text="hi", entry="sdk-cli", cwd="C:\\WINDOWS\\system32"),
               assistant("msg_a", "req_a", sid=AUTO, entry="sdk-cli", cwd="C:\\WINDOWS\\system32")])
        self.scan()
        by = {x.session_id: x for x in load_sessions(self.conn)}
        self.assertTrue(by[AUTO].automated)
        self.assertFalse(by[SID].automated)
        out = io.StringIO()
        with redirect_stdout(out):
            print_report(self.conn)
        text = out.getvalue()
        self.assertIn("Automated sessions               1 sessions", text)
        self.assertIn("All                              2 sessions", text)

    def test_titles_preference_and_no_conversation_text_stored(self):
        write(self.proj / f"{SID}.jsonl", [
            user(), assistant("msg_1", "req_1"),
            {"type": "agent-name", "agentName": "fixer", "sessionId": SID},
            {"type": "ai-title", "aiTitle": "Old AI title", "sessionId": SID},
            {"type": "ai-title", "aiTitle": "New AI title", "sessionId": SID},
            {"type": "last-prompt", "lastPrompt": SECRET, "sessionId": SID},
        ])
        rec = self.proj / SID / "subagents" / "model-calls" / "calls.jsonl.record"
        write(rec, [compact("req_c1")])
        self.scan()
        by = {x.session_id: x for x in load_sessions(self.conn)}
        self.assertEqual(by[SID].title, "New AI title")
        write(self.proj / f"{SID}.jsonl",
              [{"type": "custom-title", "customTitle": "Fix login bug", "sessionId": SID}], mode="a")
        self.scan()
        by = {x.session_id: x for x in load_sessions(self.conn)}
        self.assertEqual(by[SID].title, "Fix login bug")
        self.conn.commit()
        dump = "\n".join(self.conn.iterdump())
        self.assertNotIn(SECRET, dump)
        self.assertNotIn("Old AI title", dump)

    def test_bad_lines_and_unknown_types_are_counted(self):
        write(self.proj / f"{SID}.jsonl", [
            "{not json", "[1, 2]", {"type": "brand-new-type", "sessionId": SID},
            assistant("msg_1", "req_1")])
        st = self.scan()
        self.assertEqual((st.bad_lines, st.unknown_lines, st.new_main), (2, 1, 1))
        self.assertEqual(dict(st.unknown_types), {"brand-new-type": 1})

    def test_logs_are_not_changed(self):
        f = self.proj / f"{SID}.jsonl"
        write(f, [user(), assistant("msg_1", "req_1")])
        before = (f.stat().st_mtime_ns, hashlib.sha1(f.read_bytes()).hexdigest())
        self.scan()
        self.scan()
        self.assertEqual(before, (f.stat().st_mtime_ns, hashlib.sha1(f.read_bytes()).hexdigest()))

    def test_every_command_runs(self):
        write(self.proj / f"{SID}.jsonl", [assistant("msg_1", "req_1")])
        cc = self.tmp / "ccusage.json"
        cc.write_text(json.dumps({"session": []}), encoding="utf-8")
        base = ["--db", str(self.tmp / "cli" / "history.db"), "--projects", str(self.projects)]
        for cmd in (["scan"], ["report"], ["report", "--no-scan"],
                    ["report", "--automated"], ["compare", str(cc)]):
            with self.subTest(cmd=cmd):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(base + cmd), 0)
                self.assertTrue(out.getvalue())
                if cmd[0] == "report":
                    self.assertIn("demo-app", out.getvalue())

    def test_no_command_opens_the_dashboard(self):
        db = self.tmp / "cli" / "history.db"
        with mock.patch("tokendrawer.__main__.open_dashboard", return_value=0) as opened:
            self.assertEqual(main(["--db", str(db), "--projects", str(self.projects)]), 0)
        opened.assert_called_once_with(db, self.projects, False)

    def test_dashboard_without_pywebview_says_what_to_install(self):
        err = io.StringIO()
        with mock.patch.dict("sys.modules", {"webview": None, "tokendrawer.window": None}), \
                redirect_stderr(err):
            sys.modules.pop("tokendrawer.window")
            self.assertEqual(main(["--db", str(self.tmp / "x.db")]), 1)
        self.assertIn("pip install -r requirements.txt", err.getvalue())

    def test_compare_with_ccusage(self):
        write(self.proj / f"{SID}.jsonl", [assistant("msg_1", "req_1", ts="2020-01-01T00:00:00Z")])
        write(self.proj / SID / "subagents" / "model-calls" / "calls.jsonl.record", [compact("req_c")])
        self.scan()
        cc = {"session": [{"agent": "claude", "period": SID, "inputTokens": 4, "outputTokens": 310,
                           "cacheCreationTokens": 1200, "cacheReadTokens": 45000},
                          {"agent": "codex", "period": "other", "inputTokens": 1}]}
        with redirect_stdout(io.StringIO()):
            res = compare_ccusage(self.conn, cc)
        self.assertEqual((res["match"], res["differ"], res["only_ccusage"]), (1, [], []))
        cc["session"][0]["outputTokens"] = 300
        with redirect_stdout(io.StringIO()):
            res = compare_ccusage(self.conn, cc)
        self.assertEqual(res["differ"], [(SID, {"output_tokens": 10})])


if __name__ == "__main__":
    unittest.main()
