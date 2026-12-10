"""M01 operating-policy versions for CRM settings and booking/waitlist writes."""

import hashlib
import json
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from psycopg import errors

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/settings/policies", tags=["store-policies"])


class PublishPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_key: UUID
    activation: Literal["now", "scheduled"]
    effective_from: AwareDatetime | None = None
    reservation_enabled: bool
    waitlist_enabled: bool
    confirmation_mode: Literal["instant"]
    booking_unit: Literal["table"]
    slot_minutes: int | None = Field(default=None, ge=1, le=1440)
    occupancy_minutes: int | None = Field(default=None, ge=1, le=1440)
    no_show_grace_minutes: int | None = Field(default=None, ge=0, le=1440)
    waitlist_call_grace_minutes: int | None = Field(default=None, ge=0, le=1440)

    @model_validator(mode="after")
    def valid_policy(self):
        if (self.activation == "now") != (self.effective_from is None):
            raise ValueError("Scheduled activation requires effective_from; now must omit it")
        if self.reservation_enabled and any(value is None for value in (
            self.slot_minutes, self.occupancy_minutes, self.no_show_grace_minutes,
        )):
            raise ValueError("Enabled reservations require slot, occupancy and grace minutes")
        if self.waitlist_enabled and self.waitlist_call_grace_minutes is None:
            raise ValueError("Enabled waitlist requires call grace minutes")
        return self


POLICY_COLUMNS = """id,store_id,version,reservation_enabled,waitlist_enabled,
    confirmation_mode,booking_unit,slot_minutes,occupancy_minutes,
    no_show_grace_minutes,waitlist_call_grace_minutes,cancellation_rule,
    effective_from,effective_to,created_at,publish_request_key"""


def list_policies(conn, store_id: UUID) -> dict:
    now = conn.execute("SELECT clock_timestamp() AS current_time").fetchone()["current_time"]
    rows = conn.execute(
        f"SELECT {POLICY_COLUMNS} FROM operating_policies WHERE store_id=%s ORDER BY version DESC",
        (store_id,),
    ).fetchall()
    policies = [dict(row) for row in rows]
    current = next((row for row in policies if row["effective_from"] <= now and
                    (row["effective_to"] is None or now < row["effective_to"])), None)
    pending = next((row for row in policies if row["effective_from"] > now), None)
    def effective_policy(policy):
        if policy and policy["waitlist_enabled"]:
            return {**policy, "waitlist_call_grace_minutes": 10}
        return policy
    return {"store_id": store_id, "current_policy": effective_policy(current),
            "pending_policy": effective_policy(pending), "versions": policies}


def publication_response(conn, store_id: UUID, request_key: UUID) -> dict:
    state = list_policies(conn, store_id)
    published = next(row for row in state["versions"]
                     if row["publish_request_key"] == request_key)
    return {**state, "published_policy": published}


@router.get("")
def get_policies(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "stores.settings.read")
        return list_policies(conn, store_id)


@router.post("", status_code=201)
def publish_policy(
    store_id: UUID, request: PublishPolicy,
    account: Annotated[dict, Depends(auth.current_account)],
) -> dict:
    digest = hashlib.sha256(json.dumps(request.model_dump(mode="json", exclude={"request_key"}),
                                       sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    try:
        with auth.connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
            authorize(conn, account["id"], store_id, "stores.settings.manage")
            prior_request = conn.execute(
                "SELECT publish_request_digest FROM operating_policies WHERE store_id=%s AND publish_request_key=%s",
                (store_id, request.request_key),
            ).fetchone()
            if prior_request:
                if prior_request["publish_request_digest"].strip() != digest:
                    raise HTTPException(409, detail={"code": "POLICY_REQUEST_KEY_CONFLICT"})
                return publication_response(conn, store_id, request.request_key)

            now = conn.execute("SELECT clock_timestamp() AS current_time").fetchone()["current_time"]
            effective_from = now if request.activation == "now" else request.effective_from
            if effective_from <= now and request.activation == "scheduled":
                raise HTTPException(422, detail={"code": "POLICY_EFFECTIVE_TIME_PAST"})
            versions = conn.execute(
                "SELECT id,version,effective_from,effective_to,cancellation_rule FROM operating_policies "
                "WHERE store_id=%s ORDER BY version FOR UPDATE", (store_id,),
            ).fetchall()
            if any(row["effective_from"] > now for row in versions):
                raise HTTPException(409, detail={"code": "POLICY_PENDING_EXISTS"})
            current = next((row for row in versions if row["effective_from"] <= now and
                            (row["effective_to"] is None or now < row["effective_to"])), None)
            if current:
                if current["effective_to"] is not None and effective_from > current["effective_to"]:
                    raise HTTPException(409, detail={"code": "POLICY_EFFECTIVE_GAP"})
                conn.execute("UPDATE operating_policies SET effective_to=%s WHERE id=%s",
                             (effective_from, current["id"]))
            version = max((row["version"] for row in versions), default=0) + 1
            conn.execute(
                """INSERT INTO operating_policies
                   (id,store_id,version,reservation_enabled,waitlist_enabled,
                    confirmation_mode,booking_unit,slot_minutes,occupancy_minutes,
                    no_show_grace_minutes,waitlist_call_grace_minutes,cancellation_rule,
                    effective_from,publish_request_key,publish_request_digest)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (uuid4(), store_id, version, request.reservation_enabled, request.waitlist_enabled,
                 request.confirmation_mode, request.booking_unit,
                 request.slot_minutes, request.occupancy_minutes, request.no_show_grace_minutes,
                 10 if request.waitlist_enabled else request.waitlist_call_grace_minutes,
                 current["cancellation_rule"] if current else None,
                 effective_from, request.request_key, digest),
            )
            return publication_response(conn, store_id, request.request_key)
    except (errors.ExclusionViolation, errors.UniqueViolation) as exc:
        raise HTTPException(409, detail={"code": "POLICY_VERSION_CONFLICT"}) from exc
