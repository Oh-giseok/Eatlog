"""Agreed state decisions only; no database changes or policy guesses."""
import unittest
from datetime import datetime, timedelta, timezone

from eatlog_api.domains.store_crm_rules import (
    ReservationStatus as R, WaitlistStatus as W, TransitionOutcome as O,
    reservation_transition, waitlist_transition, renewed_call_window,
)


class StatusTransitionTest(unittest.TestCase):
    def test_exact_codes(self):
        self.assertEqual({s.value for s in R}, {"confirmed", "grace_expired", "cancelled", "admitted", "no_show"})
        self.assertEqual({s.value for s in W}, {"waiting", "called", "call_expired", "cancelled", "admitted", "no_show"})

    def test_late_reservation_admission(self):
        decision = reservation_transition(R.GRACE_EXPIRED, R.ADMITTED, seat_available=True, admission_confirmed=True)
        self.assertEqual(decision.outcome, O.ALLOWED)
        self.assertTrue(decision.create_visit)

    def test_late_admission_without_seat(self):
        self.assertEqual(reservation_transition(R.GRACE_EXPIRED, R.ADMITTED, seat_available=False, admission_confirmed=True).outcome, O.DENIED)
        self.assertEqual(reservation_transition(R.GRACE_EXPIRED, R.ADMITTED, admission_confirmed=True).outcome, O.UNDECIDED)

    def test_expired_waitlist_can_be_restored(self):
        decision = waitlist_transition(W.CALL_EXPIRED, W.CALLED, seat_available=True, newer_waitlist_exists=False)
        self.assertEqual(decision.outcome, O.ALLOWED)
        self.assertTrue(decision.reset_call_time)
        self.assertFalse(decision.create_visit)

    def test_new_waitlist_prevents_old_restoration(self):
        self.assertEqual(waitlist_transition(W.CALL_EXPIRED, W.CALLED, seat_available=True, newer_waitlist_exists=True).outcome, O.DENIED)
        self.assertEqual(waitlist_transition(W.CALL_EXPIRED, W.CALLED, seat_available=True).outcome, O.UNDECIDED)
        self.assertEqual(waitlist_transition(W.CALL_EXPIRED, W.CALLED, seat_available=False, newer_waitlist_exists=False).outcome, O.DENIED)

    def test_renewed_call_time_and_grace(self):
        now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        self.assertEqual(renewed_call_window(now, timedelta(minutes=7)), (now, now + timedelta(minutes=7)))
        with self.assertRaises(ValueError):
            renewed_call_window(now.replace(tzinfo=None), timedelta(minutes=7))
        with self.assertRaises(ValueError):
            renewed_call_window(now, timedelta(minutes=-1))

    def test_final_states_cannot_be_restored(self):
        for status in (R.ADMITTED, R.CANCELLED, R.NO_SHOW):
            self.assertEqual(reservation_transition(status, R.CONFIRMED).outcome, O.DENIED)
        for status in (W.ADMITTED, W.CANCELLED, W.NO_SHOW):
            self.assertEqual(waitlist_transition(status, W.CALLED, seat_available=True, newer_waitlist_exists=False).outcome, O.DENIED)

    def test_visit_requires_confirmed_admission(self):
        for value, expected in ((False, O.DENIED), (None, O.UNDECIDED), (True, O.ALLOWED)):
            r = reservation_transition(R.CONFIRMED, R.ADMITTED, admission_confirmed=value)
            w = waitlist_transition(W.CALLED, W.ADMITTED, admission_confirmed=value)
            self.assertEqual((r.outcome, w.outcome), (expected, expected))
            self.assertEqual((r.create_visit, w.create_visit), (value is True, value is True))

    def test_expiry_requires_elapsed_grace_and_releases_seat(self):
        for elapsed, outcome in ((False, O.DENIED), (None, O.UNDECIDED), (True, O.ALLOWED)):
            r = reservation_transition(R.CONFIRMED, R.GRACE_EXPIRED, grace_elapsed=elapsed)
            w = waitlist_transition(W.CALLED, W.CALL_EXPIRED, grace_elapsed=elapsed)
            self.assertEqual((r.outcome, w.outcome), (outcome, outcome))
            self.assertEqual((r.release_seat, w.release_seat), (elapsed is True, elapsed is True))

    def test_reservation_no_show_requires_actual_closing_check(self):
        self.assertEqual(reservation_transition(R.GRACE_EXPIRED, R.NO_SHOW, no_show_due=False).outcome, O.DENIED)
        self.assertEqual(reservation_transition(R.GRACE_EXPIRED, R.NO_SHOW).outcome, O.UNDECIDED)
        self.assertEqual(reservation_transition(R.GRACE_EXPIRED, R.NO_SHOW, no_show_due=True).outcome, O.ALLOWED)
        self.assertEqual(reservation_transition(R.GRACE_EXPIRED, R.NO_SHOW, staff_confirmed_no_show=True).outcome, O.ALLOWED)

    def test_unspecified_transitions_remain_undecided(self):
        self.assertEqual(waitlist_transition(W.WAITING, W.CALLED).outcome, O.UNDECIDED)
        self.assertEqual(waitlist_transition(W.WAITING, W.CALLED, seat_available=False, next_in_queue=True).outcome, O.DENIED)
        self.assertEqual(waitlist_transition(W.WAITING, W.CALLED, seat_available=True, next_in_queue=False).outcome, O.DENIED)
        self.assertEqual(waitlist_transition(W.WAITING, W.CALLED, seat_available=True, next_in_queue=True).outcome, O.ALLOWED)
        self.assertEqual(reservation_transition(R.CONFIRMED, R.CANCELLED).outcome, O.UNDECIDED)


if __name__ == '__main__':
    unittest.main()
