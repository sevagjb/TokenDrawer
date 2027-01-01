"""Dashboard tests: totals per period, tokens per day, worktrees and messages. Made-up data only."""

import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest import mock

from tests import made_up_logs
from tests.test_reader import AUTO, SID, SID2, assistant, compact, cost_state, user, write
from tokendrawer import limits, settings
from tokendrawer.dashboard import (Dashboard, _axis_step, group_projects, project_path, short,
                                   short_date)
from tokendrawer.report import load_sessions
from tokendrawer.store import connect

TODAY = date(2026, 12, 31)
CODE = "C:\\Users\\alex\\code\\"


def at(days_ago, hour=12, minute=0):
    """A log timestamp (UTC) for a local time on a day before TODAY."""
    local = datetime.combine(TODAY - timedelta(days=days_ago), time(hour, minute)).astimezone()
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.projects = self.tmp / "projects"
        self.dash = Dashboard(self.tmp / "db" / "history.db", self.projects, today=lambda: TODAY)
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def session(self, sid, folder, *responses, extra=()):
        """responses: (days ago, tokens) or (days ago, tokens, hour, minute)"""
        lines = []
        for ago, tokens, *clock in responses:
            self.n += 1
            lines.append(assistant(f"msg_{self.n}", f"req_{self.n}", sid=sid, cwd=folder,
                                   ts=at(ago, *clock), i=0, o=0, cw=0, cr=tokens))
        name = "".join(c if c.isalnum() else "-" for c in folder)
        write(self.projects / name / f"{sid}.jsonl", [*lines, *extra])

    def view(self, period="all", project=""):
        self.dash.refresh()
        return self.dash.view(period, project)

    # ---- totals per period ------------------------------------------------

    def test_totals_per_period(self):
        self.session(SID, CODE + "shop", (0, 1), (6, 10), (7, 100), (29, 1000), (30, 10000),
                     (400, 100000))
        for period, total in {"today": 1, "d7": 11, "d30": 1111, "all": 111111}.items():
            with self.subTest(period=period):
                v = self.view(period)
                self.assertEqual(v["tokens"], total)
                self.assertEqual([p["tokens"] for p in v["projects"]], [total, total])
                self.assertEqual([s["tokens"] for s in v["sessions"]], [total])
        self.assertEqual(self.view("today")["sessions"][0]["responses"], 1)
        self.assertEqual(self.view("all")["heading"], "All projects, since 26 November 2025")

    def test_all_equals_the_report(self):
        made_up_logs.write_all(self.projects, TODAY, 15)
        self.session(SID, CODE + "shop", (3, 500))
        write(self.projects / "C--Users-alex-code-shop" / SID / "subagents" / "x" / "c.jsonl.record",
              [compact("req_c", i=10, o=20, cw=0, cr=70)])
        v = self.view("all")
        conn = connect(self.dash.db)
        sessions = load_sessions(conn)
        conn.close()
        own = sum(s.total for s in sessions if not s.automated)
        self.assertEqual(v["tokens"], own)
        self.assertEqual(v["tokens"] + v["automatic"]["tokens"], sum(s.total for s in sessions))
        self.assertEqual(sum(p["tokens"] for p in v["projects"][1:]), own)
        self.assertEqual(sum(s["tokens"] for s in v["sessions"]), own)

    def test_compaction_counts_as_tokens_but_not_as_a_response(self):
        self.session(SID, CODE + "shop", (30, 10))
        write(self.projects / "C--Users-alex-code-shop" / SID / "subagents" / "x" / "c.jsonl.record",
              [compact("req_c", i=10, o=20, cw=0, cr=70)])  # 1 December
        s = self.view("all")["sessions"][0]
        self.assertEqual((s["tokens"], s["responses"]), (110, 1))

    def test_automatic_sessions_are_separate(self):
        self.session(SID, CODE + "shop", (0, 5))
        write(self.projects / "C--WINDOWS-system32" / f"{AUTO}.jsonl",
              [user(sid=AUTO, entry="sdk-cli"),
               assistant("msg_a", "req_a", sid=AUTO, entry="sdk-cli", i=0, o=0, cw=0, cr=70)])
        v = self.view("today")
        self.assertEqual((v["tokens"], len(v["sessions"]), len(v["projects"])), (5, 1, 2))
        self.assertEqual(v["automatic"]["tokens"], 70)
        self.assertEqual(v["automatic"]["text"], "1 login renewal, all dates. Not included above.")

    # ---- tokens per day ---------------------------------------------------

    def test_each_response_counts_on_its_own_day(self):
        self.session(SID, CODE + "shop", (2, 100, 23, 59), (1, 20, 0, 0), (0, 3), (20, 4000))
        days = self.view("d7")["chart"]["days"]
        self.assertEqual(len(days), 14)
        self.assertEqual((days[0]["day"], days[-1]["day"]), ("2026-12-18", "2026-12-31"))
        tokens = [sum(p["tokens"] for p in d["parts"]) for d in days]
        self.assertEqual(tokens, [0] * 11 + [100, 20, 3])
        self.assertEqual([d["faded"] for d in days], [True] * 7 + [False] * 7)
        self.assertEqual(days[0]["text"], "18 Dec: nothing recorded")
        self.assertEqual(self.view("d7")["sessions"][0]["started"], "11 Dec")

    def test_chart_splits_days_by_project(self):
        sids = [f"{n:08d}-0000-4000-8000-000000000000" for n in range(6)]
        for n, sid in enumerate(sids):
            self.session(sid, f"{CODE}p{n}", (0, 1000 - n))
        v = self.view("today")
        parts = v["chart"]["days"][-1]["parts"]
        self.assertEqual([(p["name"], p["color"], p["tokens"]) for p in parts],
                         [("p0", "blue", 1000), ("p1", "orange", 999), ("p2", "aqua", 998),
                          ("p3", "yellow", 997), ("Other", "other", 996 + 995)])
        self.assertLessEqual(sum(p["height"] for p in parts), 1)
        one = self.view("today", v["projects"][5]["key"])["chart"]["days"][-1]["parts"]
        self.assertEqual([(p["name"], p["tokens"]) for p in one], [("p4", 996)])

    def test_axis(self):
        self.assertEqual([_axis_step(n) for n in (0, 1, 3, 4, 26_820_000, 30_000_001)],
                         [0, 1, 1, 2, 10_000_000, 20_000_000])

    # ---- projects ---------------------------------------------------------

    def test_worktrees_belong_to_their_project(self):
        self.session(SID, CODE + "shop", (0, 100))
        self.session(SID2, CODE + "shop\\.claude\\worktrees\\calm-demo-12ab34", (0, 20))
        self.session("third", "c:\\users\\alex\\code\\Shop", (0, 3))
        self.session("fourth", CODE + "shop-2", (0, 1))
        v = self.view()
        self.assertEqual([(p["name"], p["tokens"]) for p in v["projects"]],
                         [("All projects", 124), ("shop", 123), ("shop-2", 1)])
        key = v["projects"][1]["key"]
        v = self.view("all", key)
        self.assertEqual((v["tokens"], len(v["sessions"])), (123, 3))
        self.assertEqual(v["sub"], "3 sessions, 99% of your tokens")

    def test_project_path(self):
        for cwd, path in {
            "C:\\code\\shop": "C:\\code\\shop",
            "C:\\code\\shop\\": "C:\\code\\shop",
            "C:\\code\\shop\\.claude\\worktrees\\a-b": "C:\\code\\shop",
            "C:\\code\\shop\\.claude\\worktrees\\a-b\\src": "C:\\code\\shop",
            "/home/alex/shop/.claude/worktrees/a-b": "/home/alex/shop",
            "C:\\code\\worktrees\\a-b": "C:\\code\\worktrees\\a-b",
            "C:\\Users\\alex\\AppData\\Roaming\\Claude\\scratch-workspaces\\x\\scratch-1": "",
        }.items():
            with self.subTest(cwd=cwd):
                self.assertEqual(project_path(cwd), path)

    def test_folder_names_join_the_project_they_belong_to(self):
        g = group_projects({"C:\\code\\my shop", "C--code-my-shop",
                            "C--code-my-shop--claude-worktrees-a-b", "C--code-other"})
        self.assertEqual({k: v[0] for k, v in g.items()}, {
            "C:\\code\\my shop": "c:\\code\\my shop", "C--code-my-shop": "c:\\code\\my shop",
            "C--code-my-shop--claude-worktrees-a-b": "c:\\code\\my shop",
            "C--code-other": "c--code-other"})

    def test_same_name_in_two_places(self):
        self.session(SID, "C:\\work\\shop", (0, 2))
        self.session(SID2, "C:\\home\\shop", (0, 1))
        self.assertEqual([p["name"] for p in self.view()["projects"]],
                         ["All projects", "shop (work)", "shop (home)"])

    def test_selected_project_stays_when_the_period_has_none_of_it(self):
        self.session(SID, CODE + "shop", (0, 2))
        self.session(SID2, CODE + "notes", (60, 1))
        key = next(p["key"] for p in self.view()["projects"] if p["name"] == "notes")
        v = self.view("today", key)
        self.assertEqual((v["project"], v["tokens"]), (key, 0))
        self.assertIn(key, [p["key"] for p in v["projects"]])
        self.assertEqual(v["message"]["title"], "No sessions for notes today")

    # ---- titles, messages and settings ------------------------------------

    def test_titles_and_unaccounted(self):
        self.session(SID, CODE + "shop", (9, 5))
        self.session(SID2, CODE + "shop", (0, 1_000_000), extra=[
            {"type": "ai-title", "sessionId": SID2, "aiTitle": "<b>Bold</b>"},
            cost_state(1.0, {"claude-opus-5-5": (3_690_000, 0, 0, 0)}, sid=SID2)])
        a, b = self.view()["sessions"]
        self.assertEqual((a["title"], a["unaccounted"]), ("<b>Bold</b>", "2.69M"))
        self.assertEqual((b["title"], b["unaccounted"]), ("Untitled session, 22 Dec", "–"))

    def test_messages(self):
        self.assertEqual(self.dash.view("d30", "")["message"]["title"], "Reading your Claude Code logs")
        self.assertEqual(self.view()["message"]["title"], "No data yet")
        self.session(SID, CODE + "shop", (60, 5))
        self.assertIsNone(self.view("all")["message"])
        self.assertEqual(self.view("d30")["message"]["title"], "No sessions in the last 30 days")
        self.assertEqual(self.view("today")["message"]["title"], "No sessions today")

    def test_failed_scan_keeps_the_numbers_and_says_so(self):
        self.session(SID, CODE + "shop", (0, 5))
        self.assertIsNone(self.view()["notice"])
        error = sqlite3.OperationalError("database is locked")
        with mock.patch("tokendrawer.dashboard.scan", side_effect=error), redirect_stderr(StringIO()):
            v = self.view()
        self.assertEqual(v["tokens"], 5)
        self.assertIn("The last scan failed", v["notice"])
        self.assertIn("Another program is using the history database.", v["notice"])
        self.assertIsNone(self.view()["notice"])  # gone after a good scan
        shutil.rmtree(self.projects)
        with redirect_stderr(StringIO()):
            v = self.view()
        self.assertEqual(v["tokens"], 5)
        self.assertIn("Not found: ", v["notice"])

    def test_failed_first_scan(self):
        self.session(SID, CODE + "shop", (0, 5))
        with mock.patch("tokendrawer.dashboard.scan", side_effect=PermissionError(13, "no", "X:\\logs")), \
                redirect_stderr(StringIO()):
            v = self.view()
        self.assertTrue(v["empty"])
        self.assertEqual(v["message"]["title"], "The scan failed")
        self.assertIn("No access to X:\\logs.", v["message"]["text"])

    def test_view_can_be_sent_to_the_page(self):
        made_up_logs.write_all(self.projects, TODAY)
        self.assertEqual(json.loads(json.dumps(self.view("d30"))), self.view("d30"))

    def test_text(self):
        self.assertEqual([short(n) for n in (0, 999, 1500, 999_499, 999_500, 69_610_000, 1_240_000_000)],
                         ["0", "999", "2k", "999k", "1.0M", "69.6M", "1.2B"])
        self.assertEqual(short_date("2026-01-02", TODAY), "2 Jan")
        self.assertEqual(short_date("2025-12-31", TODAY), "31 Dec 2025")

    def test_widget_settings(self):
        path = self.tmp / "widget.json"
        self.assertEqual(settings.load_widget(path), settings.WIDGET)
        saved = {"on": True, "top": False, "hidden": ["Chat", "Code"], "x": -1200, "y": 40}
        settings.save(path, saved)
        self.assertEqual(settings.load_widget(path), saved)
        for text in ("[]", "5", "{", '{"on": 1, "x": 5}', '{"x": true, "y": 5}', '{"hidden": "Chat"}',
                     json.dumps({"hidden": list(limits.CARD)})):
            path.write_text(text)
            self.assertEqual(settings.load_widget(path), settings.WIDGET)
        for text, hidden in (('{"fable": true}', []), ('{"fable": false}', ["Fable"]),
                             ('{"fable": true, "hidden": ["Code", 5, "Nothing"]}', ["Code"])):
            path.write_text(text)
            self.assertEqual(settings.load_widget(path)["hidden"], hidden)

    def test_the_widget_stays_on_the_screen(self):
        screen = (0, 0, 1920, 1040)
        self.assertEqual(settings.keep_inside(100, 200, 290, 228, screen), (100, 200))
        self.assertEqual(settings.keep_inside(-1200, 40, 290, 228, screen), (0, 40))
        self.assertEqual(settings.keep_inside(1900, 1030, 290, 228, screen), (1630, 812))

    def test_settings_are_remembered_and_checked(self):
        path = self.tmp / "new" / "settings.json"
        self.assertEqual(settings.load(path), {"theme": "windows", "level": 0})
        settings.save(path, settings.clean("dark", 15))
        self.assertEqual(settings.load(path), {"theme": "dark", "level": 15})
        for text in ("{", "[]", '{"theme": "pink", "level": 90}', '{"level": true}'):
            path.write_text(text, encoding="utf-8")
            self.assertEqual(settings.load(path), {"theme": "windows", "level": 0})


if __name__ == "__main__":
    unittest.main()
