"""
Star-snapshot tests (stdlib unittest — CI runs `unittest discover`).

The snapshot file is append-mostly history committed back to the repo every
night, so the two failure modes that matter are silent: a duplicate day (the
cron runs twice) and a window trim that shortens one array but not the others
(the sparkline then reads yesterday's number against today's date).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from star_snapshots import empty_history, is_unchanged, record  # noqa: E402


def packed(rows, domains=None):
    return {
        "domains": domains or {"0": "Foundation Models & Weights", "1": "Vector Databases & Retrieval (RAG)"},
        "rows": rows,
    }


def row(rid, stars, dom=0):
    values = [rid, f"tool{rid}", f"owner{rid}", stars, 0, 0, dom, 0, "MIT", [], [], [], "hook", 0, 0, 0, 0, []]
    assert len(values) == 18
    return values


class TestStarSnapshots(unittest.TestCase):
    def test_first_snapshot_records_one_day(self):
        history = record(empty_history(), packed([row(1, 500), row(2, 1500)]), "2026-12-01")
        self.assertEqual(history["days"], ["2026-12-01"])
        self.assertEqual(history["totals"]["stars"], [2000])
        self.assertEqual(history["totals"]["tools"], [2])
        self.assertEqual(history["top"]["2"], [1500])

    def test_same_day_is_replaced_not_appended(self):
        history = record(empty_history(), packed([row(1, 500)]), "2026-12-01")
        history = record(history, packed([row(1, 700)]), "2026-12-01")
        self.assertEqual(history["days"], ["2026-12-01"], "a re-run must not duplicate the day")
        self.assertEqual(history["totals"]["stars"], [700], "the later reading wins")

    def test_days_are_sorted_and_arrays_stay_aligned(self):
        history = record(empty_history(), packed([row(1, 500)]), "2026-12-02")
        history = record(history, packed([row(1, 600)]), "2026-12-01")
        self.assertEqual(history["days"], ["2026-12-01", "2026-12-02"])
        for name, series in history["domains"].items():
            self.assertEqual(len(series), 2, f"domain {name} is not aligned")

    def test_window_drops_old_days_from_every_array(self):
        history = empty_history()
        for day in range(1, 11):
            history = record(history, packed([row(1, 100 * day)]), f"2026-11-{day:02d}", window=3)
        self.assertEqual(history["days"], ["2026-11-08", "2026-11-09", "2026-11-10"])
        self.assertEqual(history["totals"]["stars"], [800, 900, 1000])
        for series in history["domains"].values():
            self.assertEqual(len(series), 3)
        for series in history["top"].values():
            self.assertEqual(len(series), 3)

    def test_top_list_follows_current_stars(self):
        rows = [row(i, 1000 + i) for i in range(1, 11)]
        history = record(empty_history(), packed(rows), "2026-12-01", top_n=3)
        self.assertEqual(history["top_ids"], ["10", "9", "8"])
        self.assertEqual(sorted(history["top"]), ["10", "8", "9"])

    def test_same_numbers_on_the_same_day_are_not_rewritten(self):
        before = record(empty_history(), packed([row(1, 500)]), "2026-12-01")
        again = record(before, packed([row(1, 500)]), "2026-12-01")
        self.assertTrue(is_unchanged(before, again), "generated_at must not force a commit")

        changed = record(before, packed([row(1, 900)]), "2026-12-01")
        self.assertFalse(is_unchanged(before, changed))

        next_day = record(before, packed([row(1, 500)]), "2026-12-02")
        self.assertFalse(is_unchanged(before, next_day))

    def test_domain_totals_cover_every_sector(self):
        rows = [row(1, 500, dom=0), row(2, 250, dom=1)]
        history = record(empty_history(), packed(rows), "2026-12-01")
        self.assertEqual(history["domains"]["Foundation Models & Weights"], [500])
        self.assertEqual(history["domains"]["Vector Databases & Retrieval (RAG)"], [250])


if __name__ == "__main__":
    unittest.main()
