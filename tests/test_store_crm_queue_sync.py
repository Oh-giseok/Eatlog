"""Queue tie-breaking against the shared SQL queue-number contract."""
import unittest
from datetime import datetime, timezone

from eatlog_api.domains.store_crm_rules import SeatCandidate, WaitingCandidate, choose_waiting_candidate, waiting_queue_position


class QueueSyncTest(unittest.TestCase):
    def test_same_time_uses_queue_number(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        seat = SeatCandidate('seat', 1, 4, True)
        later = WaitingCandidate('second', now, 2, True, queue_number=2)
        earlier = WaitingCandidate('first', now, 2, True, queue_number=1)
        self.assertEqual(choose_waiting_candidate(seat, [later, earlier]), earlier)

    def test_invalid_queue_number_rejected(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            WaitingCandidate('entry', now, 2, True, queue_number=0)

    def test_overall_position_is_not_filtered_by_seat_capacity(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        large = WaitingCandidate('large', now, 8, True, queue_number=1)
        small = WaitingCandidate('small', now, 2, True, queue_number=2)
        waiting = [small, large]
        self.assertEqual(waiting_queue_position('small', waiting), 2)
        self.assertEqual(choose_waiting_candidate(SeatCandidate('s', 1, 2, True), waiting), small)
        self.assertEqual(waiting_queue_position('large', waiting), 1)

    def test_missing_and_duplicate_waiting_ids(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        entry = WaitingCandidate('x', now, 2, True, queue_number=1)
        self.assertIsNone(waiting_queue_position('missing', [entry]))
        with self.assertRaises(ValueError):
            waiting_queue_position('x', [entry, entry])


if __name__ == '__main__':
    unittest.main()
