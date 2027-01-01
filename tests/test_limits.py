"""The plan limits. All data is made up."""

import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tokendrawer import limits, paths
from tokendrawer.dashboard import Dashboard

NOW = datetime(2026, 12, 30, 12, 0).astimezone()
FIVE, WEEK = NOW + timedelta(hours=3), NOW + timedelta(days=4)


def iso(t):
    return t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def scoped(name, percent):
    return {"kind": "weekly_scoped", "percent": percent, "resets_at": iso(WEEK),
            "scope": {"model": {"display_name": name}}}


def state(**usage):
    body = {"five_hour": {"utilization": 41.0, "resets_at": iso(FIVE)},
            "seven_day": {"utilization": 60, "resets_at": iso(WEEK)}, "seven_day_opus": None,
            "limits": [{"kind": "session", "percent": 42, "resets_at": iso(FIVE), "scope": None},
                       {"kind": "weekly_all", "percent": 60, "resets_at": iso(WEEK)}, scoped("Fable", 12)],
            "seven_day_breakdown": {"rows": [{"key": "claude_code", "percent": 90, "percent_of_limit": 54},
                                             {"key": "chat", "percent": 5},
                                             {"key": "cowork", "percent": 5, "percent_of_limit": 3}]}}
    return {"oauthAccount": {"accountUuid": "a", "emailAddress": "someone@example.com"},
            "cachedUsageUtilization": {"fetchedAtMs": int(NOW.timestamp() * 1000), "accountUuid": "a",
                                       "utilization": {**body, **usage}}}


class LimitsTest(unittest.TestCase):
    def shown(self, data, now=NOW):
        v = limits.view(limits.parse(data), now)
        return {m["name"]: (m["value"], m["text"]) for m in v["main"] + v["parts"]}

    def test_all_six(self):
        self.assertEqual(self.shown(state()), {
            "5-hour": ("42%", "Resets at 15:00"), "Weekly": ("60%", "Resets Sun at 12:00"),
            "Fable": ("12%", "Resets Sun at 12:00"), "Code": ("54%", "Resets Sun at 12:00"),
            "Chat": ("3%", "Resets Sun at 12:00"), "Cowork": ("3%", "Resets Sun at 12:00")})
        v = limits.view(limits.parse(state()), NOW)
        self.assertEqual([m["name"] for m in v["parts"]], ["Fable", "Code", "Chat", "Cowork"])
        self.assertIn("at 12:00", v["text"])
        self.assertNotIn("example", json.dumps(v))

    def test_after_the_reset_the_old_number_is_gone(self):
        self.assertEqual(self.shown(state(), NOW + timedelta(hours=4))["5-hour"], ("–%", "Reset at 15:00"))
        self.assertEqual(self.shown(state(), NOW + timedelta(hours=4))["Weekly"][0], "60%")

    def test_older_shape_and_missing_parts(self):
        s = self.shown(state(limits=None, seven_day_breakdown=None))
        self.assertEqual({k: v[0] for k, v in s.items()}, {"5-hour": "41%", "Weekly": "60%"})
        s = self.shown(state(five_hour=None, limits=[], seven_day_breakdown={"rows": [{"key": "chat", "percent": 100}]}))
        self.assertEqual({k: v[0] for k, v in s.items()},
                         {"5-hour": "–%", "Weekly": "60%", "Code": "0%", "Chat": "60%", "Cowork": "0%"})

    def test_just_after_a_weekly_reset(self):
        s = self.shown(state(limits=[{"kind": "weekly_all", "percent": 0, "resets_at": iso(WEEK)}],
                             seven_day_breakdown={"rows": []}))
        self.assertEqual((s["Code"][0], s["Chat"][0], s["Cowork"][0]), ("0%", "0%", "0%"))

    def test_colors(self):
        def one(n):
            return limits.view(limits.parse(state(limits=[scoped("Fable", n)])), NOW)["parts"][0]["state"]
        self.assertEqual([one(n) for n in (79, 80, 100, 140)], ["", "close", "full", "full"])

    def test_strange_data(self):
        other = state()
        other["cachedUsageUtilization"]["accountUuid"] = "b"
        for data in (None, [], {}, {"cachedUsageUtilization": 5}, other,
                     {"cachedUsageUtilization": {"fetchedAtMs": "x", "utilization": {}}},
                     {"cachedUsageUtilization": {"fetchedAtMs": 1e30, "utilization": {}}}):
            self.assertIsNone(limits.parse(data))
        s = self.shown(state(limits=[None, 5, {"kind": ["x"]}, {"kind": "session", "percent": True},
                                     {"kind": "weekly_scoped", "percent": 5, "scope": None}],
                             seven_day={"utilization": 1, "resets_at": 17}, seven_day_breakdown=[1]))
        self.assertEqual(s, {"5-hour": ("41%", "Resets at 15:00"), "Weekly": ("1%", "")})
        self.assertEqual(self.shown(None)["Weekly"], ("–%", ""))

    def test_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / ".claude.json"
            dash = Dashboard(Path(tmp) / "h.db", Path(tmp), lambda: date(2026, 12, 30), file)
            self.assertIn("No limits yet", dash.view("d30", "")["limits"]["text"])
            file.write_text(json.dumps(state(five_hour={"utilization": 7}, limits=None)), encoding="utf-8")
            before = file.read_bytes()
            self.assertEqual(dash.view("d30", "")["limits"]["main"][0]["value"], "7%")
            self.assertEqual(file.read_bytes(), before)
            file.write_text('{"half', encoding="utf-8")  # while Claude Code writes it
            self.assertEqual(dash.view("d30", "")["limits"]["main"][0]["value"], "7%")

    def test_from_the_ulanzi_plugin(self):
        week = int(WEEK.timestamp())
        data = {"version": 1, "checked": int(NOW.timestamp()), "limits": {
            "five_hour": {"percent": 42.0, "reset": int(FIVE.timestamp()), "name": None},
            "seven_day": {"percent": 56.99999999999999, "reset": week, "name": None},
            "seven_day_fable": {"percent": 12, "reset": week, "name": "Fable"},
            "seven_day_opus": {"percent": 3, "reset": week, "name": None},
            "seven_day_by_claude_code": {"percent": 54, "reset": week, "name": "Claude Code"},
            "seven_day_by_chat": {"percent": 0, "reset": week, "name": None},
            "seven_day_by_cowork": {"percent": 9, "reset": week, "name": "Cowork"}}}
        v = limits.view(limits.parse_shared(data), NOW)
        self.assertEqual({m["name"]: m["value"] for m in v["main"] + v["parts"]},
                         {"5-hour": "42%", "Weekly": "57%", "Fable": "12%", "Code": "54%", "Chat": "0%", "Cowork": "9%"})
        for bad in (None, [], {}, {"checked": "x", "limits": {}}, {"checked": 1, "limits": {"five_hour": 5}}):
            self.assertIsNone(limits.parse_shared(bad))

    def test_the_newest_source_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dash = Dashboard(tmp / "h.db", tmp, lambda: date(2026, 12, 30), tmp / ".claude.json")
            def share(minutes, percent):
                (tmp / "limits.json").write_text(json.dumps(
                    {"checked": NOW.timestamp() + minutes * 60, "limits": {"seven_day": {"percent": percent}}}))
                return dash.view("d30", "")["limits"]["main"][1]["value"]
            self.assertEqual(share(-5, 1), "1%")  # without Claude Code's own
            (tmp / ".claude.json").write_text(json.dumps(state(limits=None, seven_day={"utilization": 60})))
            self.assertEqual(share(-5, 22), "60%")
            self.assertEqual(share(5, 333), "100%")

    def test_the_widget_card(self):
        c = limits.card(limits.parse(state()), NOW)
        self.assertEqual([(m["name"], m["value"]) for m in c["meters"]],
                         [("Chat", "3%"), ("5-hour", "42%"), ("Code", "54%"), ("Cowork", "3%"), ("Weekly", "60%")])
        self.assertEqual(c["lines"], ["5-hour resets at 15:00", "Weekly resets Sun at 12:00"])
        self.assertFalse(c["old"])
        self.assertEqual(limits.card(limits.parse(state()), NOW, [])["meters"][5]["value"], "12%")

    def test_the_widget_card_with_chosen_limits(self):
        def card(*shown, **usage):
            return limits.card(limits.parse(state(**usage)), NOW, [n for n in limits.CARD if n not in shown])
        c = card("Fable", "5-hour")
        self.assertEqual([m["name"] for m in c["meters"]], ["5-hour", "Fable"])
        self.assertEqual(c["lines"], ["5-hour resets at 15:00", "Weekly resets Sun at 12:00"])
        self.assertEqual(card("Chat")["lines"], ["Weekly resets Sun at 12:00", "Last checked at 12:00"])
        self.assertEqual(card("5-hour")["lines"], ["5-hour resets at 15:00", "Last checked at 12:00"])
        self.assertEqual(card("5-hour", five_hour={"utilization": 0}, limits=None)["lines"], ["Last checked at 12:00", ""])

    def test_the_widget_card_with_old_or_no_numbers(self):
        c = limits.card(limits.parse(state()), NOW + timedelta(minutes=16))
        self.assertTrue(c["old"])
        self.assertEqual(c["lines"], ["Last checked at 12:00", "Open Ulanzi Studio to update"])
        c = limits.card(None, NOW, [])
        self.assertEqual([m["value"] for m in c["meters"]], ["–%"] * 6)
        self.assertEqual((c["lines"][0], c["old"]), ("No limits yet", False))
        c = limits.card(limits.parse(state(limits=None, seven_day_breakdown=None)), NOW)
        self.assertEqual([m["value"] for m in c["meters"]], ["–%", "41%", "–%", "–%", "60%"])

    def test_where_the_file_is(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/x"}):
            self.assertEqual(paths.claude_file(), Path("/x/.claude.json"))
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            self.assertEqual(paths.claude_file(), Path.home() / ".claude.json")


if __name__ == "__main__":
    unittest.main()
