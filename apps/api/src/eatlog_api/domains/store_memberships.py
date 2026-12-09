"""Store-scoped member registration, identity correction, and balance reads."""

import hashlib
import hmac
import os
import re
from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import operation

router = APIRouter(prefix="/stores/{store_id}/memberships", tags=["store-memberships"])


class MemberRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=10, max_length=20)
    store_customer_id: UUID | None = None
    customer_confirmed: bool


class MemberCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=10, max_length=20)
    customer_confirmed: bool


class MemberLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=10, max_length=20)


def normalized_phone(raw: str) -> str:
    phone = re.sub(r"[\s()-]", "", raw)
    if not re.fullmatch(r"01[016789]\d{7,8}", phone):
        raise HTTPException(422, detail={"code": "INVALID_MOBILE_PHONE"})
    return phone


def phone_key() -> str:
    key = os.environ.get("EATLOG_PERSON_KEY_SECRET", "")
    if len(key) < 32:
        raise HTTPException(503, detail={"code": "PERSON_KEY_SECRET_NOT_CONFIGURED"})
    return key


def phone_hash(phone: str) -> str:
    return hmac.new(phone_key().encode(), f"store-member-phone:{phone}".encode(), hashlib.sha256).hexdigest()


def public_member(conn, store_id: UUID, member_id: UUID) -> dict:
    row = conn.execute(
        """SELECT m.id,m.store_customer_id,m.status,m.joined_at,c.display_name,
                  coalesce(sum(l.points_delta),0) AS points_balance,
                  count(DISTINCT ic.id) FILTER (WHERE ic.status='available' AND ic.expires_at>now()) AS available_coupons
           FROM store_memberships m JOIN store_customers c
             ON (c.id,c.store_id)=(m.store_customer_id,m.store_id)
           LEFT JOIN points_ledger l ON (l.membership_id,l.store_id)=(m.id,m.store_id)
           LEFT JOIN issued_coupons ic ON (ic.membership_id,ic.store_id)=(m.id,m.store_id)
           WHERE m.id=%s AND m.store_id=%s
           GROUP BY m.id,c.id""", (member_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "MEMBERSHIP_NOT_FOUND"})
    return {"membership_id": row["id"], "store_customer_id": row["store_customer_id"],
            "name": row["display_name"], "status": row["status"],
            "joined_at": row["joined_at"], "points_balance": row["points_balance"],
            "available_coupons": row["available_coupons"]}


@router.post("", status_code=201)
def register_member(store_id: UUID, request: MemberRegistration,
                    account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    if not request.customer_confirmed:
        raise HTTPException(422, detail={"code": "CUSTOMER_CONFIRMATION_REQUIRED"})
    name = request.name.strip()
    if not name:
        raise HTTPException(422, detail={"code": "MEMBER_NAME_REQUIRED"})
    phone = normalized_phone(request.phone)
    lookup = phone_hash(phone)
    with operation(store_id, account["id"], "crm.memberships.write") as (conn, now):
        existing = conn.execute(
            "SELECT id FROM store_memberships WHERE store_id=%s AND phone_lookup_hash=%s",
            (store_id, lookup),
        ).fetchone()
        if existing:
            raise HTTPException(409, detail={"code": "MEMBER_PHONE_ALREADY_REGISTERED",
                                             "membership_id": str(existing["id"])})
        if request.store_customer_id:
            customer = conn.execute(
                "SELECT id,phone_lookup_hash FROM store_customers WHERE id=%s AND store_id=%s FOR UPDATE",
                (request.store_customer_id, store_id),
            ).fetchone()
            if customer is None:
                raise HTTPException(404, detail={"code": "STORE_CUSTOMER_NOT_FOUND"})
            if customer["phone_lookup_hash"] and customer["phone_lookup_hash"] != lookup:
                raise HTTPException(409, detail={"code": "STORE_CUSTOMER_PHONE_CONFLICT"})
            if conn.execute("SELECT 1 FROM store_memberships WHERE store_id=%s AND store_customer_id=%s",
                            (store_id, customer["id"])).fetchone():
                raise HTTPException(409, detail={"code": "CUSTOMER_ALREADY_MEMBER"})
            customer_id = customer["id"]
            conn.execute(
                """UPDATE store_customers SET display_name=%s,phone_cipher=pgp_sym_encrypt(%s,%s)::text,
                          phone_lookup_hash=%s,phone_verified_at=%s,status='active'
                   WHERE id=%s AND store_id=%s""",
                (name, phone, phone_key(), lookup, now, customer_id, store_id),
            )
        else:
            customer_id = uuid4()
            conn.execute(
                """INSERT INTO store_customers
                   (id,store_id,display_name,phone_cipher,phone_lookup_hash,phone_verified_at,status)
                   VALUES (%s,%s,%s,pgp_sym_encrypt(%s,%s)::text,%s,%s,'active')""",
                (customer_id, store_id, name, phone, phone_key(), lookup, now),
            )
        member_id, coupon_id = uuid4(), uuid4()
        conn.execute(
            """INSERT INTO store_memberships
               (id,store_id,store_customer_id,phone_lookup_hash,joined_at,registered_by_account_id)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (member_id, store_id, customer_id, lookup, now, account["id"]),
        )
        conn.execute(
            """INSERT INTO issued_coupons
               (id,store_id,membership_id,kind,status,issued_at,expires_at)
               VALUES (%s,%s,%s,'welcome_1000','available',%s,%s)""",
            (coupon_id, store_id, member_id, now, now + timedelta(days=30)),
        )
        conn.execute(
            """INSERT INTO membership_events
               (id,store_id,membership_id,actor_account_id,event_type,details,occurred_at)
               VALUES (%s,%s,%s,%s,'registered',%s,%s)""",
            (uuid4(), store_id, member_id, account["id"], Jsonb({}), now),
        )
        return {**public_member(conn, store_id, member_id), "welcome_coupon_id": coupon_id}


@router.get("/{member_id}")
def get_member(store_id: UUID, member_id: UUID,
               account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "crm.customers.read") as (conn, _):
        return public_member(conn, store_id, member_id)


@router.post("/lookup")
def find_member(store_id: UUID, request: MemberLookup,
                account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    lookup = phone_hash(normalized_phone(request.phone))
    with operation(store_id, account["id"], "crm.customers.read") as (conn, _):
        row = conn.execute("SELECT id FROM store_memberships WHERE store_id=%s AND phone_lookup_hash=%s",
                           (store_id, lookup)).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "MEMBERSHIP_NOT_FOUND"})
        return public_member(conn, store_id, row["id"])


@router.patch("/{member_id}")
def correct_member(store_id: UUID, member_id: UUID, request: MemberCorrection,
                   account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    if not request.customer_confirmed:
        raise HTTPException(422, detail={"code": "CUSTOMER_CONFIRMATION_REQUIRED"})
    name = request.name.strip()
    if not name:
        raise HTTPException(422, detail={"code": "MEMBER_NAME_REQUIRED"})
    phone = normalized_phone(request.phone)
    lookup = phone_hash(phone)
    with operation(store_id, account["id"], "crm.memberships.write") as (conn, now):
        member = conn.execute(
            "SELECT * FROM store_memberships WHERE id=%s AND store_id=%s FOR UPDATE",
            (member_id, store_id),
        ).fetchone()
        if member is None:
            raise HTTPException(404, detail={"code": "MEMBERSHIP_NOT_FOUND"})
        if member["phone_lookup_hash"] != lookup and conn.execute(
            "SELECT 1 FROM store_memberships WHERE store_id=%s AND phone_lookup_hash=%s",
            (store_id, lookup),
        ).fetchone():
            raise HTTPException(409, detail={"code": "MEMBER_PHONE_ALREADY_REGISTERED"})
        before = conn.execute(
            "SELECT display_name FROM store_customers WHERE id=%s AND store_id=%s FOR UPDATE",
            (member["store_customer_id"], store_id),
        ).fetchone()
        if before["display_name"] != name or member["phone_lookup_hash"] != lookup:
            conn.execute(
                """UPDATE store_customers SET display_name=%s,phone_cipher=pgp_sym_encrypt(%s,%s)::text,
                          phone_lookup_hash=%s,phone_verified_at=%s WHERE id=%s AND store_id=%s""",
                (name, phone, phone_key(), lookup, now, member["store_customer_id"], store_id),
            )
            conn.execute("UPDATE store_memberships SET phone_lookup_hash=%s,updated_at=%s WHERE id=%s",
                         (lookup, now, member_id))
            conn.execute(
                """INSERT INTO membership_events
                   (id,store_id,membership_id,actor_account_id,event_type,details,occurred_at)
                   VALUES (%s,%s,%s,%s,'corrected',%s,%s)""",
                (uuid4(), store_id, member_id, account["id"],
                 Jsonb({"name_changed": before["display_name"] != name,
                        "phone_changed": member["phone_lookup_hash"] != lookup}), now),
            )
        return public_member(conn, store_id, member_id)
