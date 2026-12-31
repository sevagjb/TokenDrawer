"""Cloud usage: pasted reports, the receiver, and never counting twice. All data is made up."""

import http.client
import importlib.util
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from tests import made_up_logs
from tokendrawer import cloud, store
from tokendrawer.dashboard import Dashboard

NOW = datetime.now(timezone.utc).replace(microsecond=0)
TODAY = NOW.astimezone().date()
ROOT = Path(__file__).resolve().parent.parent
SECRET = "madeup" * 5


def report(threads, project="Garden app", when=NOW, total=None):
    lines = [f"- {t} [Opus]: {n} tokens (5%) · cache hit 96% · 1.5K in / 2K out / 3M cache read / 1K cache write"
             for t, n in threads]
    total = total or f"{sum(cloud.number(n) for _, n in threads)}"
    return "\n".join([f"Project usage report ({when.isoformat().replace('+00:00', 'Z')})",
                      f"Project: {project}", "", f"Threads: {len(threads) + 1}",
                      f"Tokens: {total} (1K in / 2K out / 3M cache read / 1K cache write)",
                      "By current model:", "- Opus (3): 347K in / 756K out / 136.6M cache read / 8.3M cache write",
                      "", "Threads:", "- Coordinator [Opus]: no usage reported", *lines, "",
                      "Note: Totals don't include auto mode permission checks."])


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        self.dash = Dashboard(self.tmp / "history.db", self.projects, lambda: TODAY)

    def pc(self, name, title, tokens, ago=0):
        made_up_logs.write_session(self.projects, made_up_logs.CODE + name, title,
                                   TODAY - timedelta(days=ago), 2, tokens, 0)

    def view(self, period="all", project=""):
        self.dash.refresh()
        return self.dash.view(period, project)

    def add(self, *args, target="", **kw):
        r = self.dash.add_report(report(*args, **kw), target)
        self.assertIsNone(r["error"])
        return r

    def list(self, **kw):
        return {p["name"]: (p["tokens"], p["where"]) for p in self.view(**kw)["projects"]}


class ReportTest(CloudCase):
    def test_reads_a_report(self):
        r = cloud.parse_report(report([("Fix: the [big] gate", "38.8M"), ("Fix", "614.5K"), ("Tiny", "950"),
                                       ("Huge", "1.2B")]).replace("\n", "\r\n"))
        self.assertEqual((r.project, r.copied), ("Garden app", NOW))
        self.assertEqual([t[:2] for t in r.threads], [("Fix: the [big] gate", 38_800_000), ("Fix", 614_500),
                                                      ("Tiny", 950), ("Huge", 1_200_000_000)])
        self.assertEqual(r.threads[0][2], {"in": 1500, "out": 2000, "cache read": 3_000_000, "cache write": 1000})

    def test_other_text_is_refused(self):
        self.dash.refresh()
        good = report([("A", "1M")])
        for text in ("", "hello", "x" * 1_000_001, good.replace("Z)", "?)"), report([]),
                     good.replace("1M tokens", "1.2.3M tokens")):
            self.assertTrue(self.dash.preview_report(text)["error"], text[:40])
            self.assertTrue(self.dash.add_report(text, "")["error"])
        self.assertEqual(self.view().get("tokens", 0), 0)

    def test_warns_when_a_part_is_missing(self):
        self.dash.refresh()
        self.assertIn("whole report", self.dash.preview_report(report([("A", "1M")], total="9M"))["warning"])
        self.assertIsNone(self.dash.preview_report(report([("A", "1M")]))["warning"])

    def test_first_report_counts_in_all_only(self):
        self.pc("shop", "Work", 1000)
        self.view()
        self.add([("A", "3M"), ("B", "1M")])
        v = self.view()
        self.assertEqual(v["tokens"], 4_001_000)
        self.assertEqual(self.list(), {"All projects": (4_001_000, ""), "Garden app": (4_000_000, "Cloud"),
                                       "shop": (1000, "PC")})
        self.assertEqual(v["sub"], "3 sessions, 1k PC, 4.0M Cloud")
        self.assertEqual((v["sessions"][0]["title"], v["sessions"][0]["started"]), ("A", "–"))
        v = self.view("d30")
        self.assertEqual(v["tokens"], 1000)
        self.assertIn("4.0M without dates in All", v["sub"])

    def test_same_report_twice_changes_nothing(self):
        self.add([("A", "3M")])
        self.assertIn("already added", self.add([("A", "3M")])["message"])
        self.assertEqual(self.view()["tokens"], 3_000_000)

    def test_later_growth_gets_a_day_but_stays_out_of_the_chart(self):
        self.add([("A", "3M")], when=NOW - timedelta(days=3))
        self.add([("A", "5M"), ("New", "1M")])
        self.assertEqual(self.view()["tokens"], 6_000_000)
        v = self.view("today")
        self.assertEqual(v["tokens"], 3_000_000)
        self.assertFalse(any(d["parts"] for d in v["chart"]["days"]))

    def test_older_report_added_later(self):
        self.add([("A", "5M")])
        self.assertIn("newer", self.dash.preview_report(
            report([("A", "3M")], when=NOW - timedelta(days=3)))["warning"])
        self.add([("A", "3M")], when=NOW - timedelta(days=3))
        self.assertEqual(self.view()["tokens"], 5_000_000)
        self.assertEqual(self.view("today")["tokens"], 2_000_000)

    def test_total_follows_the_newest_report(self):
        for days, n in ((3, "3M"), (2, "6M"), (0, "2M")):
            self.add([("A", n), ("Gone", "1M")] if days else [("A", n)], when=NOW - timedelta(days=days))
        self.assertEqual(self.view()["tokens"], 2_000_000)

    def test_two_threads_with_one_title(self):
        self.add([("A", "3M"), ("A", "1M")])
        self.assertEqual(self.view()["tokens"], 4_000_000)

    def test_joins_the_project_with_the_same_name(self):
        self.pc("garden app", "Work", 1000)
        self.view()
        p = self.dash.preview_report(report([("A", "3M")]))
        self.assertTrue(p["target"])
        self.assertEqual([c["name"] for c in p["choices"]], ["Separate project: Garden app", "garden app"])
        self.add([("A", "3M")], target=p["target"])
        self.assertEqual(self.list()["garden app"], (3_001_000, "PC + Cloud"))
        self.assertEqual(self.dash.preview_report(report([("A", "3M")]))["target"], p["target"])

    def test_thread_that_also_ran_here_counts_once(self):
        self.pc("shop", "Build the gate", 5_000_000)
        self.pc("shop", "Paint", 5_000_000)
        self.add([("Build the gate", "4.8M"), ("Paint", "1M")])
        v = self.view()
        self.assertEqual(v["tokens"], 11_000_000)
        self.assertIn("1 thread also ran on this PC", v["note"])

    def test_remove(self):
        self.add([("A", "3M")])
        self.dash.remove_project("Garden app")
        self.assertEqual(self.view().get("tokens", 0), 0)
        self.assertEqual(self.dash.cloud_info()["projects"], [])
        self.add([("A", "3M")])  # the same report can be added again
        self.assertEqual(self.view()["tokens"], 3_000_000)

    def test_without_cloud_nothing_changes(self):
        self.pc("shop", "Work", 1000)
        v = self.view()
        self.assertEqual((v["sub"], v["sessions"][0]["project"], v["projects"][1]["where"]),
                         ("1 session", "shop", ""))
        self.assertEqual(v["sessions_title"], "Sessions, largest first")


class ComposeTest(unittest.TestCase):
    def test_compose_file_holds_the_same_program(self):
        text = (ROOT / "receiver" / "compose.yaml").read_text(encoding="utf-8")
        program = (ROOT / "receiver" / "receiver.py").read_text(encoding="utf-8")
        inline = "\n".join(x[6:] for x in text.split("    content: |\n")[1].splitlines())
        self.assertEqual(inline.strip(), program.strip())
        self.assertNotIn("$", program)  # Docker Compose would replace it
        self.assertIn("tokendrawer.version", text)


class ReceiverTest(CloudCase):
    """Against the real receiver program."""

    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("receiver_under_test", ROOT / "receiver" / "receiver.py")
        self.receiver = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {"SECRET_PATH": SECRET}):
            spec.loader.exec_module(self.receiver)
        self.receiver.print = lambda *a, **kw: None
        self.receiver.FILE = str(self.tmp / "tokens.jsonl")
        self.take, self.show = self.serve(self.receiver.Receive), self.serve(self.receiver.Show)
        self.dash.set_receiver(f"127.0.0.1:{self.show}")

    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def send(self, session, tokens, repo="garden-app", when=NOW, kind="output", **more):
        attributes = {"session.id": session, "type": kind, "model": "claude-opus-5-5", "query_source": "main",
                      "user.email": "someone@example.com", **more}
        if repo:
            attributes["vcs.repository.name"] = repo
        ns = str(int(when.timestamp()) * 10**9)
        body = json.dumps({"resourceMetrics": [{"scopeMetrics": [{"metrics": [{
            "name": "claude_code.token.usage", "sum": {"aggregationTemporality": 1, "isMonotonic": True,
            "dataPoints": [{"attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attributes.items()],
                            "startTimeUnixNano": ns, "timeUnixNano": ns, "asDouble": tokens}]}}]}]}]})
        c = http.client.HTTPConnection("127.0.0.1", self.take, timeout=5)
        c.request("POST", f"/{SECRET}/v1/metrics", body, {"Content-Type": "application/json"})
        self.assertEqual(c.getresponse().status, 200)
        c.close()

    def test_counts_arrive_once(self):
        self.send("s1", 100)
        self.send("s1", 50, kind="input")
        self.send("s2", 7, repo=None)
        for _ in range(2):
            self.assertEqual(self.list(period="today"), {
                "All projects": (157, ""), "garden-app": (150, "Cloud"), "Other": (7, "Cloud")})
        self.send("s1", 1, when=NOW + timedelta(seconds=5))
        v = self.view("today")
        self.assertEqual((v["tokens"], len(v["sessions"])), (158, 2))
        self.assertTrue(v["chart"]["days"][-1]["parts"])
        self.assertIn("last received", v["note"])
        self.assertNotIn("example.com", (self.tmp / "tokens.jsonl").read_text())

    def test_sent_twice_or_without_a_time(self):
        self.send("s1", 100)
        self.send("s1", 100)
        self.send("TEST", 5, when=datetime.fromtimestamp(0, timezone.utc))
        self.assertEqual(self.view()["tokens"], 100)

    def test_new_receiver_file(self):
        self.send("s1", 100)
        self.view()
        for f in self.tmp.glob("tokens.jsonl*"):
            f.unlink()
        self.send("s2", 1)
        self.assertEqual(self.view()["tokens"], 101)

    def test_large_file_in_parts(self):
        self.receiver.MAX = 2000
        for n in range(40):
            self.send(f"s{n}", 1)
        self.assertEqual(self.view()["tokens"], 40)

    def test_joins_projects_by_name_or_choice(self):
        self.pc("garden-app", "Work", 10)
        self.send("s1", 100)
        self.assertEqual(self.list()["garden-app"], (110, "PC + Cloud"))

    def test_project_threads_count_after_the_report_only(self):
        self.view()
        self.add([("A", "1M")], project="garden-app")
        kind = {"app.entrypoint": "remote_projects"}
        self.send("s1", 100, when=NOW - timedelta(hours=1), **kind)
        self.assertEqual(self.view()["tokens"], 1_000_000)
        self.send("s1", 30, when=NOW + timedelta(seconds=60), **kind)
        self.send("s2", 4, when=NOW - timedelta(hours=1), **{"app.entrypoint": "remote"})
        self.assertEqual(self.view()["tokens"], 1_000_034)

    def test_receiver_problems_are_explained(self):
        self.send("s1", 100)
        self.view()
        class Old(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(404)
            def log_message(self, *a):
                pass
        self.assertIn("newer version", self.dash.set_receiver(f"127.0.0.1:{self.serve(Old)}")["error"])
        self.assertIn("reached", self.dash.set_receiver("127.0.0.1:1")["error"])
        self.assertEqual(self.view()["tokens"], 100)  # what was received stays
        for bad in ("ftp://x", "http://", "http://a:b@x", "http://x:99999"):
            self.assertTrue(self.dash.set_receiver(bad)["error"], bad)
        self.assertIsNone(self.dash.set_receiver("")["error"])
        self.assertEqual(self.dash.cloud_info()["status"], "")

    def test_strange_answers(self):
        good = {"session.id": "a", "time": "1", "delta": True, "tokens": 1}
        self.assertTrue(cloud._row(good))
        for change in ({"delta": False}, {"tokens": -1}, {"tokens": "NaN"}, {"time": "x"}, {"time": "9" * 40},
                       {"session.id": ""}, {"tokens": None}):
            self.assertIsNone(cloud._row({**good, **change}), change)
        for row in (None, [], "x"):
            self.assertIsNone(cloud._row(row))


if __name__ == "__main__":
    unittest.main()
