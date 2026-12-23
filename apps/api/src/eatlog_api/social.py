"""Google, Naver and Kakao login with server-side authorization-code exchange."""

import os
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import psycopg
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from .auth import connection, current_account, digest, set_session

router = APIRouter(prefix="/auth", tags=["auth"])
PROVIDERS = {
    "google": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token", "https://openidconnect.googleapis.com/v1/userinfo", "openid profile"),
    "naver": ("https://nid.naver.com/oauth2.0/authorize", "https://nid.naver.com/oauth2.0/token", "https://openapi.naver.com/v1/nid/me", ""),
    "kakao": ("https://kauth.kakao.com/oauth/authorize", "https://kauth.kakao.com/oauth/token", "https://kapi.kakao.com/v2/user/me", ""),
}
STATE_COOKIE = "eatlog_oauth_state"
PENDING_COOKIE = "eatlog_pending_social"


def credentials(provider: str):
    if provider not in PROVIDERS:
        raise HTTPException(404, detail={"code": "UNKNOWN_PROVIDER"})
    name = provider.upper()
    client_id = os.environ.get(f"EATLOG_{name}_CLIENT_ID")
    client_secret = os.environ.get(f"EATLOG_{name}_CLIENT_SECRET")
    base = os.environ.get("EATLOG_API_PUBLIC_URL")
    if not client_id or not client_secret or not base:
        raise HTTPException(503, detail={"code": "PROVIDER_NOT_CONFIGURED"})
    return client_id, client_secret, f"{base.rstrip('/')}/auth/{provider}/callback"


def web_url(status: str) -> str:
    base = os.environ.get("EATLOG_WEB_AUTH_URL", "http://localhost:5173/?page=login")
    return f"{base}{'&' if '?' in base else '?'}status={status}"


def begin(provider: str, purpose: str, account_id=None):
    client_id, _, redirect_uri = credentials(provider)
    state = secrets.token_urlsafe(32)
    with connection() as conn:
        conn.execute("INSERT INTO auth_oauth_flows(state_hash,provider,purpose,account_id,expires_at) VALUES (%s,%s,%s,%s,%s)",
                     (digest(state), provider, purpose, account_id, datetime.now(timezone.utc) + timedelta(minutes=10)))
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "state": state}
    if PROVIDERS[provider][3]:
        params["scope"] = PROVIDERS[provider][3]
    response = RedirectResponse(f"{PROVIDERS[provider][0]}?{urlencode(params)}")
    response.set_cookie(STATE_COOKIE, state, httponly=True, secure=os.environ.get("EATLOG_COOKIE_SECURE", "1") == "1", samesite="lax", max_age=600, path="/auth")
    return response


@router.get("/{provider}/start")
def start(provider: str):
    return begin(provider, "login")


@router.get("/{provider}/link")
def link(provider: str, account=Depends(current_account)):
    return begin(provider, "link", account["id"])


def provider_subject(provider: str, code: str, state: str) -> str:
    client_id, client_secret, redirect_uri = credentials(provider)
    token_data = {"grant_type": "authorization_code", "client_id": client_id, "client_secret": client_secret,
                  "redirect_uri": redirect_uri, "code": code}
    if provider == "naver":
        token_data["state"] = state
    try:
        with httpx.Client(timeout=10) as client:
            token_result = client.post(PROVIDERS[provider][1], data=token_data)
            token_result.raise_for_status()
            access_token = token_result.json().get("access_token")
            if not access_token:
                raise ValueError("missing access token")
            profile = client.get(PROVIDERS[provider][2], headers={"Authorization": f"Bearer {access_token}"})
            profile.raise_for_status()
            data = profile.json()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(502, detail={"code": "PROVIDER_AUTH_FAILED"}) from exc
    subject = data.get("sub") if provider == "google" else data.get("response", {}).get("id") if provider == "naver" else data.get("id")
    if not subject:
        raise HTTPException(502, detail={"code": "PROVIDER_SUBJECT_MISSING"})
    return str(subject)


@router.get("/{provider}/callback")
def callback(provider: str, code: str | None = None, state: str | None = None, error: str | None = None,
             oauth_state: str | None = Cookie(default=None, alias=STATE_COOKIE),
             session: str | None = Cookie(default=None, alias="eatlog_session")):
    credentials(provider)
    if not state or not oauth_state or not secrets.compare_digest(state, oauth_state):
        raise HTTPException(400, detail={"code": "INVALID_OAUTH_STATE"})
    with connection() as conn:
        flow = conn.execute("SELECT purpose, account_id FROM auth_oauth_flows WHERE state_hash=%s AND provider=%s AND consumed_at IS NULL AND expires_at>now() FOR UPDATE", (digest(state), provider)).fetchone()
        if not flow:
            raise HTTPException(400, detail={"code": "INVALID_OAUTH_STATE"})
        conn.execute("UPDATE auth_oauth_flows SET consumed_at=now() WHERE state_hash=%s", (digest(state),))
        if error or not code:
            response = RedirectResponse(web_url("cancelled"))
        else:
            subject = provider_subject(provider, code, state)
            existing = conn.execute("SELECT account_id FROM auth_identities WHERE provider=%s AND provider_subject=%s", (provider, subject)).fetchone()
            if flow["purpose"] == "link":
                logged_in = conn.execute(
                    """SELECT s.account_id FROM auth_sessions s JOIN accounts a ON a.id=s.account_id
                       WHERE s.token_hash=%s AND s.revoked_at IS NULL AND s.expires_at>now()
                         AND a.status='active' AND (a.withdrawal_due_at IS NULL OR a.withdrawal_due_at>now())""",
                    (digest(session or ""),),
                ).fetchone()
                if not logged_in or logged_in["account_id"] != flow["account_id"]:
                    raise HTTPException(401, detail={"code": "AUTH_REQUIRED"})
                if existing and existing["account_id"] != flow["account_id"]:
                    raise HTTPException(409, detail={"code": "IDENTITY_ALREADY_LINKED"})
                if not existing:
                    conn.execute("INSERT INTO auth_identities(id,account_id,provider,provider_subject,verified_at) VALUES (%s,%s,%s,%s,now())", (uuid4(), flow["account_id"], provider, subject))
                response = RedirectResponse(web_url("linked"))
            elif existing:
                active = conn.execute("SELECT status FROM accounts WHERE id=%s", (existing["account_id"],)).fetchone()
                if not active or active["status"] != "active":
                    raise HTTPException(403, detail={"code": "ACCOUNT_INACTIVE"})
                response = RedirectResponse(web_url("authenticated"))
                set_session(conn, response, existing["account_id"])
            else:
                pending = secrets.token_urlsafe(32)
                conn.execute("INSERT INTO auth_pending_social(token_hash,provider,provider_subject,expires_at) VALUES (%s,%s,%s,%s)", (digest(pending), provider, subject, datetime.now(timezone.utc) + timedelta(minutes=10)))
                response = RedirectResponse(web_url("signup_required"))
                response.set_cookie(PENDING_COOKIE, pending, httponly=True, secure=os.environ.get("EATLOG_COOKIE_SECURE", "1") == "1", samesite="lax", max_age=600, path="/")
    response.delete_cookie(STATE_COOKIE, path="/auth")
    return response


class SocialSignup(BaseModel):
    display_name: str
    preferred_mode: str


def create_social_account(conn, *, display_name: str, preferred_mode: str, provider: str, subject: str):
    """Create an account for a provider identity already verified by OAuth callback."""
    account_id = uuid4()
    conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active',%s,%s)",
                 (account_id, preferred_mode, display_name.strip()))
    conn.execute("INSERT INTO account_profiles(id,account_id) VALUES (%s,%s)", (uuid4(), account_id))
    conn.execute("INSERT INTO auth_identities(id,account_id,provider,provider_subject,verified_at) VALUES (%s,%s,%s,%s,now())",
                 (uuid4(), account_id, provider, subject))
    return account_id


@router.post("/social/complete", status_code=201)
def social_complete(data: SocialSignup, response: Response,
                    pending: str | None = Cookie(default=None, alias=PENDING_COOKIE)):
    if not pending:
        raise HTTPException(401, detail={"code": "SOCIAL_SIGNUP_REQUIRED"})
    if data.preferred_mode not in ("customer", "store") or not 1 <= len(data.display_name.strip()) <= 120:
        raise HTTPException(422, detail={"code": "INVALID_SIGNUP_DATA"})
    try:
        with connection() as conn:
            row = conn.execute("SELECT provider,provider_subject FROM auth_pending_social WHERE token_hash=%s AND consumed_at IS NULL AND expires_at>now() FOR UPDATE", (digest(pending),)).fetchone()
            if not row:
                raise HTTPException(400, detail={"code": "INVALID_SOCIAL_SIGNUP"})
            account_id = create_social_account(conn, display_name=data.display_name,
                                               preferred_mode=data.preferred_mode, provider=row["provider"], subject=row["provider_subject"])
            conn.execute("UPDATE auth_pending_social SET consumed_at=now() WHERE token_hash=%s", (digest(pending),))
            set_session(conn, response, account_id)
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, detail={"code": "IDENTITY_ALREADY_LINKED"}) from exc
    response.delete_cookie(PENDING_COOKIE, path="/")
    return {"account_id": account_id}
