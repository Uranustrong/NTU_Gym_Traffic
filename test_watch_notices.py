"""Tests for the notice watcher: which notices are new, and when it speaks."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

import watch_notices as N  # noqa: E402


def site(notices, on_list=(171,)):
    def read(url):
        if url == N.NEWS:
            return "".join(f'<a href="?K={k}" f="Subject" title="x">x</a>' for k in on_list)
        title = notices.get(int(url.split("=")[1]))
        if title is None:
            return "<title> - 國立臺灣大學 - 體育室場地租借管理系統</title>"
        return f'<div class="Title">{title}</div>'
    return read


class Run(unittest.TestCase):
    def go(self, state, read, accept=True):
        sent = []
        N.run(state, read, lambda text: sent.append(text) or accept)
        return sent

    def test_nothing_new_is_silent(self):
        self.assertEqual(self.go({}, site({171: "元旦"})), [])

    def test_a_notice_missing_from_the_list_is_found_once(self):
        state, read = {}, site({173: "2月營業公告"})
        sent = self.go(state, read)
        self.assertEqual(len(sent), 1)
        self.assertIn("?K=173", sent[0])
        self.assertIn("休館紀錄", sent[0])
        self.assertEqual(self.go(state, read), [])

    def test_a_skipped_number_filled_in_later_is_found(self):
        state = {}
        self.go(state, site({174: "a"}))
        self.assertIn("?K=172", self.go(state, site({172: "b", 174: "a"}))[0])

    def test_a_jump_past_the_probe_is_found_through_the_list(self):
        self.assertIn("?K=190", self.go({}, site({190: "a"}, on_list=(171, 190)))[0])

    def test_an_undelivered_message_is_retried(self):
        state, read = {}, site({172: "a"})
        self.go(state, read, accept=False)
        self.assertEqual(len(self.go(state, read)), 1)

    def test_an_outage_is_reported_once_and_then_its_end(self):
        def down(url):
            raise TimeoutError("timed out")
        state = {}
        sent = [self.go(state, down) for _ in range(N.FAILURES + 2)]
        self.assertEqual([len(s) for s in sent], [0] * (N.FAILURES - 1) + [1, 0, 0])
        self.assertEqual(len(self.go(state, site({}))), 1)

    def test_a_redesigned_page_counts_as_a_failure(self):
        state = {}
        self.go(state, lambda url: "<html>new design</html>")
        self.assertEqual(state["failures"], 1)

    def test_an_ordinary_notice_has_no_closure_hint(self):
        self.assertNotIn("休館紀錄", N.message(165, "運動教室校外單位申請公告"))


if __name__ == "__main__":
    unittest.main()
