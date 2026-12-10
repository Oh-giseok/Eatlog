"""M01/M03 operating hours settings shared by CRM and booking reads."""

from datetime import UTC, date, datetime, time
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from eatlog_api import auth
from eatlog_api.domains.booking import booking_schedule
from eatlog_api.domains.store_publication_readiness import (
    preserve_published_readiness, publication_guard_snapshot,
)
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/settings/hours", tags=["store-hours"])
pos_router = APIRouter(prefix="/stores/{store_id}/pos", tags=["store-hours"])


def minutes(value: time) -> int:
    if value.second or value.microsecond or value.tzinfo is not None:
        raise ValueError("Times must use local HH:MM without seconds or timezone")
    return value.hour * 60 + value.minute


def span(start: time, end: time, overnight: bool) -> tuple[int, int]:
    begin, finish = minutes(start), minutes(end)
    if begin == finish or overnight != (finish < begin):
        raise ValueError("End time and crosses_midnight disagree")
    return begin, finish + (1440 if overnight else 0)


class WeeklyPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weekday: int = Field(ge=0, le=6)
    period_kind: Literal["open", "break"]
    starts_at: time
    ends_at: time
    crosses_midnight: bool = False

    @model_validator(mode="after")
    def valid_span(self):
        try:
            span(self.starts_at, self.ends_at, self.crosses_midnight)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return self


class WeeklySchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    periods: list[WeeklyPeriod] = Field(max_length=70)

    @model_validator(mode="after")
    def valid_intervals(self):
        opens = []
        breaks = []
        for period in self.periods:
            start, end = span(period.starts_at, period.ends_at, period.crosses_midnight)
            interval = (period.weekday * 1440 + start, period.weekday * 1440 + end)
            (opens if period.period_kind == "open" else breaks).append(interval)
        # Compare a second week so Sunday overnight cannot overlap Monday.
        for intervals in (opens, breaks):
            expanded = sorted(intervals + [(start + 10080, end + 10080)
                                           for start, end in intervals])
            if any(left[1] > right[0] for left, right in zip(expanded, expanded[1:])):
                raise ValueError("Overlapping periods")
            if intervals and any(end > start + 10080 for start, end in intervals):
                raise ValueError("Period exceeds one week")
        for start, end in breaks:
            if not any(open_start <= start and end <= open_end
                       for open_start, open_end in opens +
                       [(s + 10080, e + 10080) for s, e in opens] +
                       [(s - 10080, e - 10080) for s, e in opens]):
                raise ValueError("Break must be within an opening period")
        return self


class DateException(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_closed: bool
    starts_at: time | None = None
    ends_at: time | None = None
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def valid_exception(self):
        if self.is_closed:
            if self.starts_at is not None or self.ends_at is not None:
                raise ValueError("Closed date cannot have opening times")
        elif self.starts_at is None or self.ends_at is None:
            raise ValueError("Special opening needs both times")
        else:
            try:
                span(self.starts_at, self.ends_at, self.ends_at < self.starts_at)
            except ValueError as exc:
                raise ValueError(str(exc)) from exc
        return self


def read_hours(conn, store_id: UUID) -> dict:
    weekly = conn.execute(
        """SELECT weekday,period_kind,starts_at,ends_at,crosses_midnight
           FROM operating_hours WHERE store_id=%s
           ORDER BY weekday,starts_at,period_kind,id""", (store_id,),
    ).fetchall()
    exceptions = conn.execute(
        """SELECT service_date,is_closed,starts_at,ends_at,note
           FROM operating_exceptions WHERE store_id=%s
           ORDER BY service_date,id""", (store_id,),
    ).fetchall()
    return {"store_id": store_id, "periods": [dict(row) for row in weekly],
            "exceptions": [dict(row) for row in exceptions]}


@router.get("")
def get_hours(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        return read_hours(conn, store_id)


@pos_router.get("/hours")
def get_pos_hours(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "pos.manage")
        hours = read_hours(conn, store_id)
        store = conn.execute("SELECT timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
        now = datetime.now(UTC)
        local_day = now.astimezone(ZoneInfo(store["timezone"])).date()
        active = next(((opened, closed, breaks) for _, opened, closed, breaks
                       in booking_schedule.operating_windows(conn, store_id, now)
                       if opened <= now < closed), None)
        status = ("break" if active and any(start <= now < end for start, end in active[2])
                  else "open" if active else "unset" if not hours["periods"] and not hours["exceptions"]
                  else "closed")
        return {**hours, "timezone": store["timezone"], "local_date": local_day,
                "current_status": status}


@router.put("")
def replace_weekly_hours(
    store_id: UUID, request: WeeklySchedule,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        previous_missing = publication_guard_snapshot(conn, store_id)
        conn.execute("DELETE FROM operating_hours WHERE store_id=%s", (store_id,))
        for period in request.periods:
            conn.execute(
                """INSERT INTO operating_hours
                   (id,store_id,weekday,period_kind,starts_at,ends_at,crosses_midnight)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (uuid4(), store_id, period.weekday, period.period_kind, period.starts_at,
                 period.ends_at, period.crosses_midnight),
            )
        preserve_published_readiness(conn, store_id, previous_missing)
        return read_hours(conn, store_id)


@router.put("/exceptions/{service_date}")
def put_exception(
    store_id: UUID, service_date: date, request: DateException,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        conn.execute("DELETE FROM operating_exceptions WHERE store_id=%s AND service_date=%s",
                     (store_id, service_date))
        conn.execute(
            """INSERT INTO operating_exceptions
               (id,store_id,service_date,is_closed,starts_at,ends_at,note)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (uuid4(), store_id, service_date, request.is_closed, request.starts_at,
             request.ends_at, request.note.strip() or None if request.note else None),
        )
        return read_hours(conn, store_id)


@router.delete("/exceptions/{service_date}", status_code=204)
def delete_exception(
    store_id: UUID, service_date: date,
    account: Annotated[dict, Depends(auth.current_account)],
) -> None:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        authorize(conn, account["id"], store_id, "stores.settings.manage")
        result = conn.execute(
            "DELETE FROM operating_exceptions WHERE store_id=%s AND service_date=%s",
            (store_id, service_date),
        )
        if not result.rowcount:
            raise HTTPException(404, detail={"code": "HOURS_EXCEPTION_NOT_FOUND"})
