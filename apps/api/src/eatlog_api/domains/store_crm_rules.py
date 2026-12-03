"""Pure decision rules for store operations; persistence and authorization are external.

These functions neither reserve a table nor change database state. A caller must
perform all reads, permission checks and writes in one appropriately locked
transaction, using the shared model and policy version when they are available.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Iterable


class ReservationStatus(str, Enum):
    CONFIRMED = "confirmed"
    GRACE_EXPIRED = "grace_expired"
    CANCELLED = "cancelled"
    ADMITTED = "admitted"
    NO_SHOW = "no_show"


class WaitlistStatus(str, Enum):
    WAITING = "waiting"
    CALLED = "called"
    CALL_EXPIRED = "call_expired"
    CANCELLED = "cancelled"
    ADMITTED = "admitted"
    NO_SHOW = "no_show"


class TransitionOutcome(str, Enum):
    ALLOWED = "allowed"
    DENIED = "denied"
    UNDECIDED = "undecided"


@dataclass(frozen=True)
class TransitionDecision:
    outcome: TransitionOutcome
    reset_call_time: bool = False
    release_seat: bool = False
    create_visit: bool = False


def reservation_transition(
    current: ReservationStatus, target: ReservationStatus, *,
    seat_available: bool | None = None, admission_confirmed: bool | None = None,
    grace_elapsed: bool | None = None, no_show_due: bool | None = None,
    staff_confirmed_no_show: bool | None = None,
) -> TransitionDecision:
    """Judge only agreed transitions; unknown transitions remain undecided.

    This function does not check actor, lock rows, change status, or create a
    visit. Call it only after reading current state inside a locked transaction.
    """
    current, target = ReservationStatus(current), ReservationStatus(target)
    if current in {ReservationStatus.ADMITTED, ReservationStatus.CANCELLED, ReservationStatus.NO_SHOW}:
        return TransitionDecision(TransitionOutcome.DENIED)
    if current == ReservationStatus.CONFIRMED and target == ReservationStatus.GRACE_EXPIRED:
        if grace_elapsed is not True:
            return TransitionDecision(TransitionOutcome.DENIED if grace_elapsed is False else TransitionOutcome.UNDECIDED)
        return TransitionDecision(TransitionOutcome.ALLOWED, release_seat=True)
    if current == ReservationStatus.GRACE_EXPIRED and target == ReservationStatus.NO_SHOW:
        if no_show_due is True or staff_confirmed_no_show is True:
            return TransitionDecision(TransitionOutcome.ALLOWED)
        if no_show_due is False or staff_confirmed_no_show is False:
            return TransitionDecision(TransitionOutcome.DENIED)
        return TransitionDecision(TransitionOutcome.UNDECIDED)
    if current in {ReservationStatus.CONFIRMED, ReservationStatus.GRACE_EXPIRED} and target == ReservationStatus.ADMITTED:
        if admission_confirmed is not True:
            return TransitionDecision(TransitionOutcome.DENIED if admission_confirmed is False else TransitionOutcome.UNDECIDED)
        if current == ReservationStatus.GRACE_EXPIRED:
            if seat_available is not True:
                return TransitionDecision(TransitionOutcome.DENIED if seat_available is False else TransitionOutcome.UNDECIDED)
        return TransitionDecision(TransitionOutcome.ALLOWED, create_visit=True)
    return TransitionDecision(TransitionOutcome.UNDECIDED)


def waitlist_transition(
    current: WaitlistStatus, target: WaitlistStatus, *,
    seat_available: bool | None = None, newer_waitlist_exists: bool | None = None,
    admission_confirmed: bool | None = None, grace_elapsed: bool | None = None,
    next_in_queue: bool | None = None,
) -> TransitionDecision:
    """Judge the agreed waitlist transitions without changing persistence."""
    current, target = WaitlistStatus(current), WaitlistStatus(target)
    if current in {WaitlistStatus.ADMITTED, WaitlistStatus.CANCELLED, WaitlistStatus.NO_SHOW}:
        return TransitionDecision(TransitionOutcome.DENIED)
    if current == WaitlistStatus.WAITING and target == WaitlistStatus.CALLED:
        if seat_available is False or next_in_queue is False:
            return TransitionDecision(TransitionOutcome.DENIED)
        if seat_available is not True or next_in_queue is not True:
            return TransitionDecision(TransitionOutcome.UNDECIDED)
        return TransitionDecision(TransitionOutcome.ALLOWED, reset_call_time=True)
    if current == WaitlistStatus.CALLED and target == WaitlistStatus.CALL_EXPIRED:
        if grace_elapsed is not True:
            return TransitionDecision(TransitionOutcome.DENIED if grace_elapsed is False else TransitionOutcome.UNDECIDED)
        return TransitionDecision(TransitionOutcome.ALLOWED, release_seat=True)
    if current == WaitlistStatus.CALL_EXPIRED and target == WaitlistStatus.NO_SHOW:
        return TransitionDecision(TransitionOutcome.ALLOWED)
    if current == WaitlistStatus.CALL_EXPIRED and target == WaitlistStatus.CALLED:
        if newer_waitlist_exists is True or seat_available is False:
            return TransitionDecision(TransitionOutcome.DENIED)
        if newer_waitlist_exists is not False or seat_available is not True:
            return TransitionDecision(TransitionOutcome.UNDECIDED)
        return TransitionDecision(TransitionOutcome.ALLOWED, reset_call_time=True)
    if current == WaitlistStatus.CALLED and target == WaitlistStatus.ADMITTED:
        if admission_confirmed is not True:
            return TransitionDecision(TransitionOutcome.DENIED if admission_confirmed is False else TransitionOutcome.UNDECIDED)
        return TransitionDecision(TransitionOutcome.ALLOWED, create_visit=True)
    return TransitionDecision(TransitionOutcome.UNDECIDED)


def renewed_call_window(called_at: datetime, grace: timedelta) -> tuple[datetime, datetime]:
    """Return the new call time and expiry; caller must atomically store both."""
    if called_at.utcoffset() is None or grace < timedelta(0):
        raise ValueError("Timezone-aware call time and non-negative grace are required")
    return called_at, called_at + grace


@dataclass(frozen=True)
class TimeWindow:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.start.utcoffset() is None or self.end.utcoffset() is None:
            raise ValueError("Timezone-aware datetimes are required")
        if self.start >= self.end:
            raise ValueError("The end must follow the start")


@dataclass(frozen=True)
class SeatCandidate:
    resource_id: str
    min_capacity: int
    max_capacity: int
    is_available: bool

    def __post_init__(self) -> None:
        if not self.resource_id or self.min_capacity < 1 or self.max_capacity < self.min_capacity:
            raise ValueError("Invalid seat capacity or identifier")


@dataclass(frozen=True)
class WaitingCandidate:
    entry_id: str
    registered_at: datetime
    party_size: int
    is_waiting: bool
    queue_number: int | None = None

    def __post_init__(self) -> None:
        if (not self.entry_id or self.party_size < 1
                or self.registered_at.utcoffset() is None
                or (self.queue_number is not None and self.queue_number < 1)):
            raise ValueError("Invalid waiting candidate")


def windows_overlap(first: TimeWindow, second: TimeWindow) -> bool:
    """Use half-open intervals; adjacent allocations do not overlap."""
    return first.start < second.end and second.start < first.end


def seat_accepts_party(seat: SeatCandidate, party_size: int) -> bool:
    if party_size < 1:
        raise ValueError("Party size must be positive")
    return seat.is_available and seat.min_capacity <= party_size <= seat.max_capacity


def choose_waiting_candidate(
    seat: SeatCandidate, candidates: Iterable[WaitingCandidate]
) -> WaitingCandidate | None:
    """Select earliest eligible waiting party; queue_number resolves tied times.

    When a queue number is absent, equal timestamps retain input order. The
    caller must read the same service-date queue and lock and recheck both the
    seat and queue before atomically recording the call.
    """
    eligible = (c for c in candidates if c.is_waiting and seat_accepts_party(seat, c.party_size))
    return min(eligible, key=lambda c: (c.registered_at, c.queue_number if c.queue_number is not None else float('inf')), default=None)


def waiting_queue_position(entry_id: str, candidates: Iterable[WaitingCandidate]) -> int | None:
    """Return the overall waiting position; no seat-capacity filter is applied.

    Callers must pass one store and service-date queue, with is_waiting mapped
    from the team's agreed state codes. Duplicate IDs are rejected.
    """
    waiting = [candidate for candidate in candidates if candidate.is_waiting]
    ids = [candidate.entry_id for candidate in waiting]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate waitlist entry")
    waiting.sort(key=lambda c: (c.registered_at, c.queue_number if c.queue_number is not None else float('inf')))
    return next((position for position, candidate in enumerate(waiting, 1) if candidate.entry_id == entry_id), None)


def reservation_grace_elapsed(scheduled_start: datetime, grace: timedelta, now: datetime) -> bool:
    if scheduled_start.utcoffset() is None or now.utcoffset() is None or grace < timedelta(0):
        raise ValueError("Timezone-aware datetimes and non-negative grace are required")
    return now >= scheduled_start + grace


def waiting_call_expired(called_at: datetime, grace: timedelta, now: datetime) -> bool:
    if called_at.utcoffset() is None or now.utcoffset() is None or grace < timedelta(0):
        raise ValueError("Timezone-aware datetimes and non-negative grace are required")
    return now >= called_at + grace


def reservation_no_show_due(service_closes_at: datetime, now: datetime, admitted: bool, cancelled: bool) -> bool:
    if service_closes_at.utcoffset() is None or now.utcoffset() is None:
        raise ValueError("Timezone-aware datetimes are required")
    return not admitted and not cancelled and now >= service_closes_at
