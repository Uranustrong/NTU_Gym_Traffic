"""Tests for the feed watcher: what counts as a problem, and when it speaks."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

import watch_feed as W  # noqa: E402

GYM, POOL = "健身中心", "室內游泳池"


def at(hour, minute=0, day=16):   # 2026-12-16 is a Wednesday
    return datetime(2026, 12, day, hour, minute, tzinfo=W.TAIPEI)


def payload(start, gym, pool, closures=()):
    times = [start + timedelta(minutes=5 * i) for i in range(len(gym))]
    ms = [t.timestamp() * 1000 for t in times]

    def frame(values):
        return {"fields": [{"name": "time", "values": ms}, {"name": "value", "values": values}]}
    return {"dataAsOf": times[-1].isoformat(),
            "panel3": {GYM: frame(gym), POOL: frame(pool)},
            "windowClosures": [{"venue": v, "from": a.isoformat(), "to": b.isoformat()}
                               for v, a, b in closures]}


def judge(live, now):
    return W.check(live, now)[0]


class Check(unittest.TestCase):
    def test_normal_readings_are_fine(self):
        live = payload(at(10), list(range(20, 33)), [5] * 13)
        self.assertEqual(judge(live, at(11, 2)), {"stale": False, "frozen": False, "zero": False})

    def test_both_venues_stuck_for_an_hour_is_frozen(self):
        live = payload(at(10), [36] * 13, [13] * 13)
        self.assertIs(judge(live, at(11, 2))["frozen"], True)

    def test_just_under_an_hour_is_not_judged(self):
        live = payload(at(10), [36] * 12, [13] * 12)
        self.assertIsNone(judge(live, at(10, 57))["frozen"])

    def test_all_zero_is_its_own_problem(self):
        verdict = judge(payload(at(6), [0] * 13, [0] * 13), at(7, 2))
        self.assertIs(verdict["zero"], True)
        self.assertIs(verdict["frozen"], False)

    def test_a_registered_closure_is_not_reported(self):
        shut = [(v, at(0), at(0, day=17)) for v in (GYM, POOL)]
        verdict = judge(payload(at(6), [0] * 13, [0] * 13, shut), at(7, 2))
        self.assertIsNone(verdict["zero"])

    def test_zeros_from_a_closure_that_just_ended_do_not_count(self):
        shut = [(v, at(0), at(17)) for v in (GYM, POOL)]
        live = payload(at(16), [0] * 13, [0] * 13, shut)
        self.assertIsNot(judge(live, at(17, 2))["zero"], True)

    def test_one_open_venue_needs_three_hours(self):
        shut = [(GYM, at(0), at(0, day=17))]
        self.assertIsNot(judge(payload(at(10), [0] * 13, [4] * 13, shut), at(11, 2))["frozen"], True)
        self.assertIs(judge(payload(at(10), [0] * 37, [4] * 37, shut), at(13, 2))["frozen"], True)

    def test_a_gap_while_open_is_stale(self):
        live = payload(at(10), [1, 2], [3, 4])
        self.assertIs(judge(live, at(10, 24))["stale"], False)
        self.assertIs(judge(live, at(10, 27))["stale"], True)

    def test_last_night_is_not_stale_right_after_opening(self):
        live = payload(at(21, 50, day=15), [1, 2], [3, 4])
        self.assertIsNone(judge(live, at(6, 10))["stale"])
        self.assertIs(judge(live, at(6, 21))["stale"], True)

    def test_closed_hours_decide_nothing(self):
        live = payload(at(10), [36] * 13, [13] * 13)
        self.assertEqual(set(judge(live, at(23)).values()), {None})


class Update(unittest.TestCase):
    def setUp(self):
        self.state, self.sent = {}, []

    def step(self, wrong, now, ok=True):
        W.update(self.state, {"frozen": wrong}, "", now, lambda t: self.sent.append(t) or ok)

    def test_one_message_at_each_end(self):
        for wrong in (True, True, None, True, False, False):
            self.step(wrong, at(12))
        self.assertEqual(len(self.sent), 2)

    def test_quiet_hours_postpone_rather_than_drop(self):
        self.step(True, at(7))
        self.assertEqual(self.sent, [])
        self.step(True, at(8))
        self.assertEqual(len(self.sent), 1)

    def test_an_undelivered_message_is_retried(self):
        self.step(True, at(12), ok=False)
        self.step(True, at(12, 10))
        self.assertEqual(len(self.sent), 2)

    def test_expiry_reminders_fire_once_per_threshold(self):
        expires = W.EXPIRIES["GitHub token（Supabase 用來觸發收集）"]
        noon = datetime(expires.year, expires.month, expires.day, 12, tzinfo=W.TAIPEI)
        for left, total in ((15, 0), (14, 1), (10, 1), (3, 2), (1, 2)):
            self.step(None, noon - timedelta(days=left))
            self.assertEqual(len(self.sent), total, left)


if __name__ == "__main__":
    unittest.main()
