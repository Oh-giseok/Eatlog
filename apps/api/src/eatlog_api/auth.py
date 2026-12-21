"""A01-A02 account, local login, server sessions, and verified-person signup.

The development verifier is explicitly gated and cannot be used as real identity
proof. PASS/Toss/certificate callbacks must verify the provider server side before
issuing a verification ticket through the same storage path.
"""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from  uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from psycopg.rows import dict_row
from pwdlib import PasswordHash

router = APIRouter(prefix="/auth", tags=["auth"])
password_hash = PasswordHash.recommended()
COOKIE = "eatlog_session"
TICKET_LIFETIME = timedelta(minutes=10)


def connection():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, detail={"code": "DATABASE_NOT_CONFIGURED"})
    try:
        return psycopg.connect(dsn, row_factory=dict_row)
    except psycopg.OperationalError as exc:
        raise HTTPException(503, detail={"code": "DATABASE_UNAVAILABLE"}) from exc


_service_tx = ContextVar("service_transaction", default=None)


@contextmanager
def share_service_transaction(conn):
    """Let synchronous domain calls join the caller's transaction and savepoints."""
    token = _service_tx.set(conn)
    try:
        yield
    finally:
        _service_tx.reset(token)


def service_connection():
    conn = _service_tx.get()
    return nullcontext(conn) if conn is not None else connection()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def person_digest(scope: str, subject: str) -> str:
    secret = os.environ.get("EATLOG_PERSON_KEY_SECRET")
    if not secret or len(secret) < 32:
        raise HTTPException(503, detail={"code": "PERSON_KEY_SECRET_NOT_CONFIGURED"})
    return hmac.new(secret.encode(), f"{scope}:{subject}".encode(), hashlib.sha256).hexdigest()


def issue_verification_ticket(conn, *, scope: str, subject: str, verifier: str, mock_person_id: UUID) -> str:
    """Call only after a trusted verifier confirms the subject."""
    ticket = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO auth_verification_tickets(ticket_hash, key_scope, key_digest, verifier, expires_at, mock_person_id) VALUES (%s,%s,%s,%s,%s,%s)",
        (digest(ticket), scope, person_digest(scope, subject), verifier, datetime.now(timezone.utc) + TICKET_LIFETIME, mock_person_id),
    )
    return ticket


class MockVerification(BaseModel):
    proof_code: str = Field(min_length=24, max_length=128)


@router.post("/identity/mock", status_code=201)
def mock_verification(data: MockVerification):
    if os.environ.get("EATLOG_AUTH_DEV_MODE") != "1":
        raise HTTPException(404, detail={"code": "NOT_FOUND"})
    # A seeded person ID is looked up server-side; the caller cannot invent one.
    with connection() as conn:
        person = conn.execute(
            "SELECT id FROM auth_mock_people WHERE proof_hash=%s AND status='active'",
            (digest(data.proof_code),),
        ).fetchone()
        if not person:
            raise HTTPException(400, detail={"code": "INVALID_MOCK_PROOF"})
        ticket = issue_verification_ticket(conn, scope="eatlog-dev-person", subject=str(person["id"]), verifier="mock", mock_person_id=person["id"])
    return {"verification_ticket": ticket, "expires_in_seconds": 600}


def consume_ticket(conn, ticket: str):
    row = conn.execute(
        "SELECT key_scope, key_digest, verifier, mock_person_id FROM auth_verification_tickets WHERE ticket_hash=%s AND consumed_at IS NULL AND expires_at > now() FOR UPDATE",
        (digest(ticket),),
    ).fetchone()
    if not row:
        raise HTTPException(400, detail={"code": "INVALID_VERIFICATION_TICKET"})
    conn.execute("UPDATE auth_verification_tickets SET consumed_at=now() WHERE ticket_hash=%s", (digest(ticket),))
    return row


class LocalSignup(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)
    preferred_mode: Literal["customer", "store"]
    verification_ticket: str


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, detail={"code": "INVALID_EMAIL"})
    return email


def require_legacy_auth_dev_mode() -> None:
    """Keep local credentials available only for synthetic account migration."""
    if os.environ.get("EATLOG_AUTH_DEV_MODE") != "1" or os.environ.get("EATLOG_LEGACY_AUTH_ENABLED") != "1":
        raise HTTPException(404, detail={"code": "NOT_FOUND"})


def create_account(conn, *, ticket: str, display_name: str, preferred_mode: str, provider: str, subject: str, credential_hash: str | None):
    verification = consume_ticket(conn, ticket)
    if not verification["mock_person_id"]:
        raise HTTPException(400, detail={"code": "INVALID_VERIFICATION_TICKET"})
    if conn.execute("SELECT 1 FROM account_person_keys WHERE mock_person_id=%s OR (key_scope=%s AND key_digest=%s)",
                    (verification["mock_person_id"], verification["key_scope"], verification["key_digest"])).fetchone():
        raise HTTPException(409, detail={"code": "PERSON_ALREADY_REGISTERED"})
    account_id = uuid4()
    conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active',%s,%s)", (account_id, preferred_mode, display_name.strip()))
    conn.execute("INSERT INTO account_person_keys(id,account_id,key_scope,key_digest,mock_person_id) VALUES (%s,%s,%s,%s,%s)",
                 (uuid4(), account_id, verification["key_scope"], verification["key_digest"], verification["mock_person_id"]))
    conn.execute("INSERT INTO account_profiles(id,account_id) VALUES (%s,%s)", (uuid4(), account_id))
    conn.execute("INSERT INTO auth_identities(id,account_id,provider,provider_subject,credential_hash,verified_at) VALUES (%s,%s,%s,%s,%s,now())", (uuid4(), account_id, provider, subject, credential_hash))
    conn.execute("INSERT INTO identity_verifications(id,account_id,purpose,verifier,status,verified_at) VALUES (%s,%s,'signup',%s,'verified',now())", (uuid4(), account_id, verification["verifier"]))
    return account_id


def set_session(conn, response: Response, account_id: UUID) -> None:
    if not conn.execute(
        """UPDATE accounts SET last_login_at=now() WHERE id=%s AND status='active'
           AND (withdrawal_due_at IS NULL OR withdrawal_due_at > clock_timestamp()) RETURNING id""",
        (account_id,),
    ).fetchone():
        raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
    token = secrets.token_urlsafe(32)
    ttl = int(os.environ.get("EATLOG_SESSION_SECONDS", "604800"))
    conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)", (digest(token), account_id, datetime.now(timezone.utc) + timedelta(seconds=ttl)))
    response.set_cookie(COOKIE, token, max_age=ttl, httponly=True, secure=os.environ.get("EATLOG_COOKIE_SECURE", "1") == "1", samesite="lax", path="/")


@router.post("/local/signup", status_code=201)
def local_signup(data: LocalSignup, response: Response):
    require_legacy_auth_dev_mode()
    email = normalize_email(data.email)
    if not data.display_name.strip():
        raise HTTPException(422, detail={"code": "INVALID_SIGNUP_DATA"})
    encoded = password_hash.hash(data.password)
    try:
        with connection() as conn:
            account_id = create_account(conn, ticket=data.verification_ticket, display_name=data.display_name, preferred_mode=data.preferred_mode, provider="local", subject=email, credential_hash=encoded)
            set_session(conn, response, account_id)
    except psycopg.errors.UniqueViolation as exc:
        constraint = exc.diag.constraint_name
        code = "PERSON_ALREADY_REGISTERED" if constraint in {"account_person_keys_key_scope_key_digest_key", "account_person_keys_mock_person_id_key"} else "LOCAL_IDENTITY_EXISTS"
        raise HTTPException(409, detail={"code": code}) from exc
    return {"account_id": account_id}


class LocalLogin(BaseModel):
    email: str
    password: str


@router.post("/local/login")
def local_login(data: LocalLogin, response: Response):
    require_legacy_auth_dev_mode()
    email = normalize_email(data.email)
    with connection() as conn:
        row = conn.execute("SELECT a.id, a.status, i.credential_hash FROM auth_identities i JOIN accounts a ON a.id=i.account_id WHERE i.provider='local' AND i.provider_subject=%s", (email,)).fetchone()
        if not row or not password_hash.verify(data.password, row["credential_hash"]):
            raise HTTPException(401, detail={"code": "INVALID_CREDENTIALS"})
        if row["status"] != "active":
            raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
        set_session(conn, response, row["id"])
    return {"account_id": row["id"]}


def current_account(session: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    if not session:
        raise HTTPException(401, detail={"code": "AUTH_REQUIRED"})
    with connection() as conn:
        account = conn.execute(
            """SELECT a.id,a.display_name,a.status,a.preferred_mode
               FROM auth_sessions s JOIN accounts a ON a.id=s.account_id
               WHERE s.token_hash=%s AND s.revoked_at IS NULL AND s.expires_at>now()
                 AND (a.withdrawal_due_at IS NULL OR a.withdrawal_due_at>now())""",
            (digest(session),),
        ).fetchone()
    if not account:
        raise HTTPException(401, detail={"code": "AUTH_REQUIRED"})
    if account["status"] != "active":
        raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
    return account


@router.post("/local/link", status_code=201)
def link_local(data: LocalLogin, account: Annotated[dict, Depends(current_account)]):
    """Add local credentials to a service account after an existing login."""
    require_legacy_auth_dev_mode()
    email = normalize_email(data.email)
    if len(data.password) < 8 or len(data.password) > 128:
        raise HTTPException(422, detail={"code": "INVALID_PASSWORD"})
    encoded = password_hash.hash(data.password)
    try:
        with connection() as conn:
            conn.execute("INSERT INTO auth_identities(id,account_id,provider,provider_subject,credential_hash,verified_at) VALUES (%s,%s,'local',%s,%s,now())", (uuid4(), account["id"], email, encoded))
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, detail={"code": "LOCAL_IDENTITY_EXISTS"}) from exc
    return {"account_id": account["id"]}


@router.get("/me")
def me(account: Annotated[dict, Depends(current_account)]):
    with connection() as conn:
        stores = conn.execute("SELECT s.id AS store_id,s.name,ss.role_code FROM store_staff ss JOIN stores s ON s.id=ss.store_id WHERE ss.account_id=%s AND ss.status='active' AND ss.ended_at IS NULL AND s.status='active' ORDER BY s.name", (account["id"],)).fetchall()
    return {"account": account, "available_stores": stores}


@router.get("/stores/{store_id}/access")
def store_access(store_id: UUID, account: Annotated[dict, Depends(current_account)]):
    with connection() as conn:
        row = conn.execute("SELECT ss.role_code FROM store_staff ss JOIN stores s ON s.id=ss.store_id WHERE ss.account_id=%s AND ss.store_id=%s AND ss.status='active' AND ss.ended_at IS NULL AND s.status='active'", (account["id"], store_id)).fetchone()
    if not row:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})
    return {"store_id": store_id, "role_code": row["role_code"]}


@router.get("/withdrawal")
def withdrawal_status(account: Annotated[dict, Depends(current_account)]):
    with connection() as conn:
        return conn.execute("SELECT withdrawal_due_at FROM accounts WHERE id=%s", (account["id"],)).fetchone()


@router.put("/withdrawal")
@router.delete("/withdrawal")
def change_withdrawal(request: Request, account: Annotated[dict, Depends(current_account)]):
    with connection() as conn:
        # A retry must never restart the grace period. Lock before checking the deadline.
        conn.execute("SELECT id FROM accounts WHERE id=%s FOR UPDATE", (account["id"],))
        result = conn.execute(
            """UPDATE accounts SET withdrawal_due_at = CASE WHEN %s THEN
                   coalesce(withdrawal_due_at,
                       ((clock_timestamp() AT TIME ZONE 'Asia/Seoul') + interval '1 month')
                       AT TIME ZONE 'Asia/Seoul')
                   ELSE NULL END
               WHERE id=%s AND status='active'
                 AND (withdrawal_due_at IS NULL OR withdrawal_due_at > clock_timestamp())
               RETURNING withdrawal_due_at""",
            (request.method == "PUT", account["id"]),
        ).fetchone()
        if not result:
            raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
        return result


def finalize_withdrawals():
    with connection() as conn:
        conn.execute(
            """WITH due AS (
                   SELECT id FROM accounts WHERE status='active' AND withdrawal_due_at<=now()
                   ORDER BY withdrawal_due_at LIMIT 100 FOR UPDATE SKIP LOCKED
               ), closed AS (
                   UPDATE accounts SET status='disabled' FROM due
                   WHERE accounts.id=due.id RETURNING accounts.id
               )
               UPDATE auth_sessions SET revoked_at=now()
               WHERE account_id IN (SELECT id FROM closed) AND revoked_at IS NULL"""
        )


@router.post("/logout", status_code=204)
def logout(response: Response, session: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    if session:
        with connection() as conn:
            conn.execute("UPDATE auth_sessions SET revoked_at=now() WHERE token_hash=%s AND revoked_at IS NULL", (digest(session),))
    response.delete_cookie(COOKIE, path="/")
