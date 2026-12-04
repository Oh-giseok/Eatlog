"""A02/M01: create a private virtual store and its owner atomically."""

import hashlib
import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from eatlog_api import auth


router = APIRouter(prefix="/stores", tags=["store-onboarding"])


class StoreRegistration(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str = Field(min_length=1)

    @field_validator("name", "address")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Field must not be blank")
        return value


class RegisteredStore(BaseModel):
    store_id: UUID
    name: str
    role_code: str


@router.post("", response_model=RegisteredStore, status_code=201)
def register_store(
    request: StoreRegistration,
    account: Annotated[dict, Depends(auth.current_account)],
    idempotency_key: Annotated[str, Header(min_length=1, max_length=120, alias="Idempotency-Key")],
) -> RegisteredStore:
    key = idempotency_key.strip()
    if not key:
        raise HTTPException(422, detail={"code": "INVALID_REQUEST"})
    fingerprint = hashlib.sha256(json.dumps(
        {"name": request.name, "address": request.address}, sort_keys=True,
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    with auth.connection() as conn, conn.transaction():
        # Serializes concurrent registration retries for this account.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (account["id"],))
        active = conn.execute(
            "SELECT id FROM accounts WHERE id=%s AND status='active' FOR SHARE", (account["id"],),
        ).fetchone()
        if not active:
            raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
        previous = conn.execute(
            """SELECT r.request_hash, s.id AS store_id, s.name
               FROM store_registration_requests r JOIN stores s ON s.id=r.store_id
               WHERE r.account_id=%s AND r.request_key=%s""",
            (account["id"], key),
        ).fetchone()
        if previous:
            if previous["request_hash"] != fingerprint:
                raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT"})
            return RegisteredStore(store_id=previous["store_id"], name=previous["name"], role_code="owner")
        store_id = uuid4()
        conn.execute(
            """INSERT INTO stores(id,name,address,timezone,status,is_published)
               VALUES (%s,%s,%s,'Asia/Seoul','active',false)""",
            (store_id, request.name, request.address),
        )
        conn.execute(
            """INSERT INTO store_staff(id,store_id,account_id,role_code,status)
               VALUES (%s,%s,%s,'owner','active')""",
            (uuid4(), store_id, account["id"]),
        )
        conn.execute(
            """INSERT INTO store_registration_requests(account_id,request_key,request_hash,store_id)
               VALUES (%s,%s,%s,%s)""",
            (account["id"], key, fingerprint, store_id),
        )
    return RegisteredStore(store_id=store_id, name=request.name, role_code="owner")
