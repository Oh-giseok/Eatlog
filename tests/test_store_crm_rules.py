"""Tests of pure decisions, not DB, authorization or API integration."""
import unittest
from datetime import datetime, timedelta, timezone

from eatlog_api.domains.store_crm_rules import (
    SeatCandidate, TimeWindow, WaitingCandidate, choose_waiting_candidate,
    reservation_grace_elapsed, reservation_no_show_due, waiting_call_expired,
    windows_overlap,
)


class StoreCrmRulesTest(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)

    def test_overlap_and_adjacent(self):
        first = TimeWindow(self.start, self.start + timedelta(hours=1))
        self.assertTrue(windows_overlap(first, TimeWindow(self.start + timedelta(minutes=30), self.start + timedelta(hours=2))))
        self.assertFalse(windows_overlap(first, TimeWindow(self.start + timedelta(hours=1), self.start + timedelta(hours=2))))

    def test_waiting_priority_and_capacity(self):
        seat = SeatCandidate('table', 1, 2, True)
        early_large = WaitingCandidate('large', self.start, 4, True)
        late_fits = WaitingCandidate('fits', self.start + timedelta(minutes=1), 2, True)
        self.assertEqual(choose_waiting_candidate(seat, [early_large, late_fits]), late_fits)
        self.assertIsNone(choose_waiting_candidate(SeatCandidate('table', 1, 2, False), [late_fits]))
        self.assertEqual(early_large.registered_at, self.start)

    def test_grace_boundaries(self):
        limit = self.start + timedelta(minutes=10)
        self.assertFalse(reservation_grace_elapsed(self.start, timedelta(minutes=10), limit - timedelta(microseconds=1)))
        self.assertTrue(reservation_grace_elapsed(self.start, timedelta(minutes=10), limit))
        self.assertTrue(waiting_call_expired(self.start, timedelta(minutes=10), limit))

    def test_no_show_excludes_cancelled_and_admitted(self):
        self.assertTrue(reservation_no_show_due(self.start, self.start, False, False))
        self.assertFalse(reservation_no_show_due(self.start, self.start, True, False))
        self.assertFalse(reservation_no_show_due(self.start, self.start, False, True))

    def test_reject_invalid_inputs(self):
        with self.assertRaises(ValueError):
            TimeWindow(datetime(2026, 1, 1), datetime(2026, 1, 2))
        with self.assertRaises(ValueError):
            waiting_call_expired(self.start, timedelta(seconds=-1), self.start)
        with self.assertRaises(ValueError):
            SeatCandidate('x', 3, 2, True)


if __name__ == '__main__':
    unittest.main()
