"""Request-local contact references. No model inference or roster export."""
from contextlib import contextmanager
from contextvars import ContextVar
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

_current = ContextVar("merchant_contacts", default=None)


def current():
    return _current.get()


@contextmanager
def scope(scan):
    token = _current.set(scan)
    try:
        yield
    finally:
        _current.reset(token)


def merchant_scope(fn):
    """Direct calls share the same request boundary as HTTP and session turns."""
    from functools import wraps

    @wraps(fn)
    def wrapped(message, history, mode, *args, **kwargs):
        if mode != "merchant" or current() is not None:
            return fn(message, history, mode, *args, **kwargs)
        with scope(Contacts()):
            return fn(message, history, mode, *args, **kwargs)
    return wrapped


class Contacts(BaseModel):
    """Only authorized names found in the current request or its trusted history."""
    model_config = ConfigDict(frozen=True, extra="forbid")
    names: frozenset[str] = Field(default_factory=frozenset, repr=False, exclude=True)

    @staticmethod
    def _identity_context(text, start, end):
        """Protect explicit identifiers, recipients and personal record requests."""
        left, right = text[:start], text[end:]
        if not re.search(r"\w", right) or (
            not re.search(r"\w$", left) and re.match(r"(?:은|는|을|를|한테|에게|께|랑|이랑)(?![가-힣])", right)
        ):
            return True
        return bool(
            re.search(r"(?:고객|직원|회원|예약자|담당자|성명|실명|이름|고객명|예약자명|[:=：])\s*['\"‘“]?\s*$", left)
            or re.match(r"\s*(?:고객|직원|회원|예약자|님|씨|에 대해|에게|한테|께)", right)
            or re.match(
                r"(?:의|은|는|이|가|을|를)?\s*(?:좀\s*)?"
                r"(?:업무|언제|누구|이용|예약|웨이팅|연락|전화|조회|권한|방문|이력|내역|근무|출근|퇴근|급여|쿠폰|찾아|검색)", right)
        )

    def ordinary_use(self, text, start, end):
        return text[start:end] in self.names and not self._identity_context(text, start, end)

    def spans(self, text):
        hits = []
        for name in self.names:
            compact = "".join(name.split())
            if not compact:
                continue
            pattern = r"[ \t]*".join(map(re.escape, compact))
            hits.extend(m.span() for m in re.finditer(pattern, text)
                        if self._identity_context(text, *m.span()))
        hits.sort()
        merged = []
        for start, end in hits:
            if merged and start < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        return tuple(merged)


def prepare(conn, account_id, store_id, texts):
    """Only matching names from the authorized store. Never return a roster."""
    from .privacy import canonical_text
    from ..store_visit_writes import authorize

    def permitted(permission):
        try:
            return authorize(conn, account_id, store_id, permission)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            return None

    staff = permitted("crm.customers.read")
    owner = bool(staff and staff["role_code"] == "owner")
    bookings = owner or bool(permitted("reservations.manage"))
    if not (staff or bookings):
        return Contacts()
    rows = conn.execute("""
        SELECT DISTINCT display_name FROM (
            SELECT display_name FROM store_customers WHERE store_id=%s AND %s
            UNION ALL
            SELECT r.contact_name_snapshot FROM reservations r WHERE r.store_id=%s AND %s
            UNION ALL
            SELECT a.display_name FROM reservations r JOIN accounts a ON a.id=r.booked_by_account_id
              WHERE r.store_id=%s AND %s
            UNION ALL
            SELECT w.contact_snapshot FROM waitlist_entries w WHERE w.store_id=%s AND %s
            UNION ALL
            SELECT a.display_name FROM waitlist_entries w JOIN accounts a ON a.id=w.requested_by_account_id
              WHERE w.store_id=%s AND %s
            UNION ALL
            SELECT a.display_name FROM store_staff s JOIN accounts a ON s.account_id=a.id
            WHERE s.store_id=%s AND %s
        ) AS names WHERE btrim(display_name) <> '' AND strpos(replace(%s, ' ', ''), replace(btrim(display_name), ' ', '')) > 0
    """, (store_id, bool(staff), store_id, bookings, store_id, bookings,
          store_id, bookings, store_id, bookings, store_id, owner,
          "\n".join(canonical_text(t) for t in texts)))
    return Contacts(names=(canonical_text(r["display_name"]).strip() for r in rows if canonical_text(r["display_name"]).strip()))
