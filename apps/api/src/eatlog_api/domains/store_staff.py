"""Owner-managed, one-time invitation links and explicit staff permissions."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from eatlog_api import auth


router = APIRouter(tags=["store-staff"])
Role = Literal["hall", "kitchen", "manager", "finance"]
PERMISSIONS = frozenset({
    "stores.settings.read", "stores.settings.manage", "reservations.manage",
    "seating.manage", "pos.manage", "visits.read", "crm.customers.read",
    "crm.notes.read", "crm.notes.write", "crm.memberships.write",
    "crm.campaigns.write", "complaints.read", "complaints.manage",
    "reviews.read", "reviews.manage", "reports.read",
})
INVITE_LIFETIME = timedelta(hours=48)


class StaffAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role_code: Role
    permissions: list[str] = Field(default_factory=list, max_length=len(PERMISSIONS))


class InvitationToken(BaseModel):
    token: str = Field(min_length=32, max_length=128)


def permission_map(values: list[str]) -> dict[str, bool]:
    if len(values) != len(set(values)) or set(values) - PERMISSIONS:
        raise HTTPException(422, detail={"code": "INVALID_STAFF_PERMISSIONS"})
    return {name: True for name in values}


def owner(conn, store_id: UUID, account_id: UUID) -> None:
    row = conn.execute(
        """SELECT ss.id FROM store_staff ss JOIN stores s ON s.id=ss.store_id
           JOIN accounts a ON a.id=ss.account_id
           WHERE ss.store_id=%s AND ss.account_id=%s AND ss.role_code='owner'
             AND ss.status='active' AND ss.ended_at IS NULL
             AND s.status='active' AND a.status='active' FOR SHARE OF ss,s,a""",
        (store_id, account_id),
    ).fetchone()
    if not row:
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def staff_rows(conn, store_id, account_id):
    """Read current staff under the same owner lock as the management screen."""
    owner(conn, store_id, account_id)
    return conn.execute(
        """SELECT ss.id,ss.account_id,a.display_name,ss.role_code,ss.permissions,
                  ss.joined_at,ss.status,ss.ended_at
           FROM store_staff ss JOIN accounts a ON a.id=ss.account_id
           WHERE ss.store_id=%s ORDER BY ss.joined_at,ss.id""", (store_id,),
    ).fetchall()


@router.get("/stores/{store_id}/staff")
def list_staff(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn:
        staff = staff_rows(conn, store_id, account["id"])
        invites = conn.execute(
            """SELECT id,role_code,permissions,status,expires_at,created_at,
                      accepted_at,revoked_at FROM store_staff_invitations
               WHERE store_id=%s ORDER BY created_at DESC LIMIT 100""", (store_id,),
        ).fetchall()
    return {"staff": staff, "invitations": invites}


@router.post("/stores/{store_id}/staff/invitations", status_code=201)
def create_invitation(store_id: UUID, data: StaffAccess,
                      account: Annotated[dict, Depends(auth.current_account)]):
    permissions = permission_map(data.permissions)
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + INVITE_LIFETIME
    with auth.connection() as conn, conn.transaction():
        owner(conn, store_id, account["id"])
        invitation_id = uuid4()
        conn.execute(
            """INSERT INTO store_staff_invitations
               (id,store_id,created_by_account_id,token_hash,role_code,permissions,expires_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (invitation_id, store_id, account["id"], digest(token), data.role_code,
             Jsonb(permissions), expires_at),
        )
    return {"invitation_id": invitation_id, "token": token, "expires_at": expires_at}


def valid_invitation(conn, token: str, *, lock: bool = False):
    if not 32 <= len(token) <= 128:
        raise HTTPException(404, detail={"code": "STAFF_INVITATION_NOT_FOUND"})
    row = conn.execute(
        """SELECT i.*,s.name AS store_name FROM store_staff_invitations i
           JOIN stores s ON s.id=i.store_id WHERE i.token_hash=%s"""
        + (" FOR UPDATE OF i" if lock else ""), (digest(token),),
    ).fetchone()
    if not row or row["status"] != "pending" or row["expires_at"] <= datetime.now(timezone.utc):
        raise HTTPException(404, detail={"code": "STAFF_INVITATION_NOT_FOUND"})
    return row


@router.post("/staff/invitations/preview")
def preview_invitation(data: InvitationToken, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn:
        row = valid_invitation(conn, data.token)
        existing = conn.execute(
            "SELECT status,ended_at FROM store_staff WHERE store_id=%s AND account_id=%s",
            (row["store_id"], account["id"]),
        ).fetchone()
    return {"store_id": row["store_id"], "store_name": row["store_name"],
            "role_code": row["role_code"], "permissions": row["permissions"],
            "expires_at": row["expires_at"],
            "already_active": bool(existing and existing["status"] == "active" and existing["ended_at"] is None)}


@router.post("/staff/invitations/accept")
def accept_invitation(data: InvitationToken, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        row = valid_invitation(conn, data.token, lock=True)
        owner(conn, row["store_id"], row["created_by_account_id"])
        # Two different links can target the same account. Serialize both claims.
        conn.execute("SELECT id FROM accounts WHERE id=%s FOR UPDATE", (account["id"],))
        existing = conn.execute(
            """SELECT id,role_code,status,ended_at FROM store_staff
               WHERE store_id=%s AND account_id=%s FOR UPDATE""",
            (row["store_id"], account["id"]),
        ).fetchone()
        if existing and existing["role_code"] == "owner":
            raise HTTPException(409, detail={"code": "STAFF_ALREADY_OWNER"})
        if existing and existing["status"] == "active" and existing["ended_at"] is None:
            raise HTTPException(409, detail={"code": "STAFF_ALREADY_ACTIVE"})
        if existing:
            conn.execute(
                """UPDATE store_staff SET role_code=%s,permissions=%s,status='active',
                      joined_at=now(),ended_at=NULL WHERE id=%s""",
                (row["role_code"], Jsonb(row["permissions"]), existing["id"]),
            )
        else:
            conn.execute(
                """INSERT INTO store_staff(id,store_id,account_id,role_code,permissions,status)
                   VALUES (%s,%s,%s,%s,%s,'active')""",
                (uuid4(), row["store_id"], account["id"], row["role_code"], Jsonb(row["permissions"])),
            )
        conn.execute(
            """UPDATE store_staff_invitations SET status='accepted',
                  accepted_by_account_id=%s,accepted_at=now() WHERE id=%s""",
            (account["id"], row["id"]),
        )
    return {"store_id": row["store_id"], "role_code": row["role_code"]}


@router.delete("/stores/{store_id}/staff/invitations/{invitation_id}", status_code=204)
def revoke_invitation(store_id: UUID, invitation_id: UUID,
                      account: Annotated[dict, Depends(auth.current_account)]):
    with auth.service_connection() as conn, conn.transaction():
        owner(conn, store_id, account["id"])
        changed = conn.execute(
            """UPDATE store_staff_invitations SET status='revoked',revoked_at=now()
               WHERE id=%s AND store_id=%s AND status='pending' RETURNING id""",
            (invitation_id, store_id),
        ).fetchone()
        if not changed:
            raise HTTPException(404, detail={"code": "STAFF_INVITATION_NOT_FOUND"})


@router.patch("/stores/{store_id}/staff/{staff_id}")
def change_staff_access(store_id: UUID, staff_id: UUID, data: StaffAccess,
                        account: Annotated[dict, Depends(auth.current_account)]):
    permissions = permission_map(data.permissions)
    with auth.connection() as conn, conn.transaction():
        owner(conn, store_id, account["id"])
        changed = conn.execute(
            """UPDATE store_staff SET role_code=%s,permissions=%s
               WHERE id=%s AND store_id=%s AND role_code<>'owner'
                 AND status='active' AND ended_at IS NULL
               RETURNING id,account_id,role_code,permissions,status""",
            (data.role_code, Jsonb(permissions), staff_id, store_id),
        ).fetchone()
        if not changed:
            raise HTTPException(404, detail={"code": "STAFF_NOT_FOUND"})
    return changed


@router.delete("/stores/{store_id}/staff/{staff_id}", status_code=204)
def deactivate_staff(store_id: UUID, staff_id: UUID,
                     account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        owner(conn, store_id, account["id"])
        changed = conn.execute(
            """UPDATE store_staff SET status='inactive',ended_at=now()
               WHERE id=%s AND store_id=%s AND role_code<>'owner'
                 AND status='active' AND ended_at IS NULL RETURNING id""",
            (staff_id, store_id),
        ).fetchone()
        if not changed:
            raise HTTPException(404, detail={"code": "STAFF_NOT_FOUND"})
