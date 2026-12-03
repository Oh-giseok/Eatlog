"""Pure decision rules for store operations; persistence and authorization are external.

These functions neither reserve a table nor change database state. A caller must
perform all reads, permission checks and writes in one appropriately locked
transaction, using the shared model and policy version when they are available.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable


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

    def __post_init__(self) -> None:
        if not self.entry_id or self.party_size < 1 or self.registered_at.utcoffset() is None:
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
    """Select earliest eligible waiting party; equal timestamps retain input order.

    The repository must provide a stable order for ties. The caller must lock and
    recheck both the seat and queue before atomically recording the call.
    """
    eligible = (c for c in candidates if c.is_waiting and seat_accepts_party(seat, c.party_size))
    return min(eligible, key=lambda c: c.registered_at, default=None)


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
