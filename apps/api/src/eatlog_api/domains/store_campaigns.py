"""Store-membership events and their POS-redeemable coupons."""

from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from eatlog_api import auth
from eatlog_api.domains.store_visit_writes import authorize, operation

router = APIRouter(prefix="/stores/{store_id}/campaigns", tags=["store-campaigns"])


class CouponTerms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    discount_amount: int = Field(gt=0, le=2147483647)
    minimum_payment_amount: int = Field(gt=0, le=2147483647)


class CampaignDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: UUID
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    coupon: CouponTerms | None = None
    member_ids: list[UUID] = Field(default_factory=list, max_length=100)


class CampaignIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coupon: CouponTerms
    member_ids: list[UUID] = Field(min_length=1, max_length=100)


class CampaignAppVisibility(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_visible: bool


def checked_terms(coupon: CouponTerms | None, members: list[UUID]) -> tuple[str | None, int | None, int | None]:
    if len(members) != len(set(members)):
        raise HTTPException(422, detail={"code": "DUPLICATE_CAMPAIGN_MEMBER"})
    if members and coupon is None:
        raise HTTPException(422, detail={"code": "CAMPAIGN_COUPON_REQUIRED"})
    if coupon is None:
        return None, None, None
    name = coupon.name.strip()
    if not name or coupon.minimum_payment_amount < coupon.discount_amount:
        raise HTTPException(422, detail={"code": "INVALID_COUPON_TERMS"})
    return name, coupon.discount_amount, coupon.minimum_payment_amount


def public_campaign(conn, store_id: UUID, campaign_id: UUID) -> dict:
    return conn.execute(
        """SELECT c.id,c.store_id,c.title,c.description,c.audience,c.starts_at,c.ends_at,
                  c.status,c.coupon_name,c.discount_amount,c.minimum_payment_amount,c.created_at,
                  c.app_visible,c.app_published_at,
                  (SELECT count(*) FROM issued_coupons i
                   WHERE i.campaign_id=c.id AND i.store_id=c.store_id AND i.status<>'revoked') AS issued_count
           FROM store_campaigns c WHERE c.id=%s AND c.store_id=%s""",
        (campaign_id, store_id),
    ).fetchone()


def issue_to_members(conn, *, store_id: UUID, campaign: dict, members: list[UUID],
                     actor_id: UUID, now) -> None:
    if campaign["ends_at"] <= now:
        raise HTTPException(409, detail={"code": "CAMPAIGN_ENDED"})
    unique_ids = sorted(members, key=str)
    found = conn.execute(
        """SELECT id FROM store_memberships WHERE store_id=%s AND id=ANY(%s::uuid[])
             AND status='active' ORDER BY id FOR UPDATE""",
        (store_id, unique_ids),
    ).fetchall()
    if {row["id"] for row in found} != set(unique_ids):
        raise HTTPException(404, detail={"code": "ACTIVE_MEMBERSHIP_NOT_FOUND"})
    for member_id in unique_ids:
        conn.execute(
            """INSERT INTO issued_coupons
                 (id,store_id,membership_id,kind,name,discount_amount,minimum_payment_amount,
                  status,issued_at,valid_from,expires_at,issued_by_account_id,request_key,campaign_id)
               VALUES (%s,%s,%s,'manual_fixed',%s,%s,%s,'available',%s,%s,%s,%s,%s,%s)
               ON CONFLICT (campaign_id,membership_id) WHERE campaign_id IS NOT NULL DO NOTHING""",
            (uuid4(), store_id, member_id, campaign["coupon_name"], campaign["discount_amount"],
             campaign["minimum_payment_amount"], now, max(now, campaign["starts_at"]),
             campaign["ends_at"], actor_id,
             uuid5(NAMESPACE_URL, f"eatlog:campaign:{campaign['id']}:member:{member_id}"), campaign["id"]),
        )
    conn.execute(
        "UPDATE store_campaigns SET status='active',updated_at=%s WHERE id=%s AND store_id=%s",
        (now, campaign["id"], store_id),
    )


@router.get("")
def list_campaigns(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.connection() as conn, conn.transaction():
        staff = authorize(conn, account["id"], store_id, "crm.customers.read")
        permissions = staff["permissions"] if isinstance(staff["permissions"], dict) else {}
        total = conn.execute(
            "SELECT count(*) AS total FROM store_campaigns WHERE store_id=%s AND status<>'cancelled'", (store_id,),
        ).fetchone()["total"]
        rows = conn.execute(
            """SELECT c.id,c.store_id,c.title,c.description,c.audience,c.starts_at,c.ends_at,
                      c.status,c.coupon_name,c.discount_amount,c.minimum_payment_amount,c.created_at,
                      c.app_visible,c.app_published_at,
                      (SELECT count(*) FROM issued_coupons i
                       WHERE i.campaign_id=c.id AND i.store_id=c.store_id AND i.status<>'revoked') AS issued_count
               FROM store_campaigns c WHERE c.store_id=%s AND c.status<>'cancelled'
               ORDER BY c.created_at DESC,c.id LIMIT 100""", (store_id,),
        ).fetchall()
        return {"total": total, "campaigns": rows, "has_more": total > len(rows),
                "can_create": staff["role_code"] == "owner" or permissions.get("crm.campaigns.write") is True}


@router.post("", status_code=201)
def create_campaign(store_id: UUID, request: CampaignDraft,
                    account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    title, description = request.title.strip(), request.description.strip()
    coupon_name, discount, minimum = checked_terms(request.coupon, request.member_ids)
    if not title:
        raise HTTPException(422, detail={"code": "CAMPAIGN_TITLE_REQUIRED"})
    if request.starts_at >= request.ends_at:
        raise HTTPException(422, detail={"code": "INVALID_CAMPAIGN_PERIOD"})
    member_ids = sorted(request.member_ids, key=str)
    with operation(store_id, account["id"], "crm.campaigns.write") as (conn, now):
        row = conn.execute(
            """INSERT INTO store_campaigns
                 (id,store_id,created_by_account_id,request_key,title,description,starts_at,ends_at,
                  coupon_name,discount_amount,minimum_payment_amount,creation_members)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (store_id,created_by_account_id,request_key) DO NOTHING RETURNING *""",
            (uuid4(), store_id, account["id"], request.request_key, title, description,
             request.starts_at, request.ends_at, coupon_name, discount, minimum, member_ids),
        ).fetchone()
        if row is None:
            row = conn.execute(
                """SELECT * FROM store_campaigns
                   WHERE store_id=%s AND created_by_account_id=%s AND request_key=%s""",
                (store_id, account["id"], request.request_key),
            ).fetchone()
            if (row["title"], row["description"], row["starts_at"], row["ends_at"],
                row["coupon_name"], row["discount_amount"], row["minimum_payment_amount"], row["creation_members"]) != (
                title, description, request.starts_at, request.ends_at,
                coupon_name, discount, minimum, member_ids,
            ):
                raise HTTPException(409, detail={"code": "CAMPAIGN_REQUEST_KEY_CONFLICT"})
            return public_campaign(conn, store_id, row["id"])
        if member_ids:
            issue_to_members(conn, store_id=store_id, campaign=row, members=member_ids,
                             actor_id=account["id"], now=now)
        return public_campaign(conn, store_id, row["id"])


@router.post("/{campaign_id}/issue", status_code=200)
def issue_campaign(store_id: UUID, campaign_id: UUID, request: CampaignIssue,
                   account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    coupon_name, discount, minimum = checked_terms(request.coupon, request.member_ids)
    with operation(store_id, account["id"], "crm.campaigns.write") as (conn, now):
        row = conn.execute(
            "SELECT * FROM store_campaigns WHERE id=%s AND store_id=%s FOR UPDATE",
            (campaign_id, store_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "CAMPAIGN_NOT_FOUND"})
        if row["status"] == "cancelled":
            raise HTTPException(409, detail={"code": "CAMPAIGN_CANCELLED"})
        if row["coupon_name"] is None:
            row = conn.execute(
                """UPDATE store_campaigns SET coupon_name=%s,discount_amount=%s,
                          minimum_payment_amount=%s,updated_at=%s
                   WHERE id=%s AND store_id=%s RETURNING *""",
                (coupon_name, discount, minimum, now, campaign_id, store_id),
            ).fetchone()
        elif (row["coupon_name"], row["discount_amount"], row["minimum_payment_amount"]) != (
            coupon_name, discount, minimum,
        ):
            raise HTTPException(409, detail={"code": "CAMPAIGN_COUPON_TERMS_LOCKED"})
        issue_to_members(conn, store_id=store_id, campaign=row, members=request.member_ids,
                         actor_id=account["id"], now=now)
        return public_campaign(conn, store_id, campaign_id)


@router.patch("/{campaign_id}/app-visibility")
def change_app_visibility(store_id: UUID, campaign_id: UUID,
                          request: CampaignAppVisibility,
                          account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with operation(store_id, account["id"], "crm.campaigns.write") as (conn, now):
        campaign = conn.execute(
            "SELECT status,ends_at,app_visible FROM store_campaigns WHERE id=%s AND store_id=%s FOR UPDATE",
            (campaign_id, store_id),
        ).fetchone()
        if campaign is None:
            raise HTTPException(404, detail={"code": "CAMPAIGN_NOT_FOUND"})
        if request.app_visible and (campaign["status"] != "active" or campaign["ends_at"] <= now):
            raise HTTPException(409, detail={"code": "CAMPAIGN_NOT_PUBLISHABLE"})
        if campaign["status"] == "cancelled":
            raise HTTPException(409, detail={"code": "CAMPAIGN_CANCELLED"})
        if campaign["app_visible"] != request.app_visible:
            conn.execute(
                """UPDATE store_campaigns SET app_visible=%s,
                     app_published_at=CASE WHEN %s THEN %s ELSE NULL END,
                     app_published_by_account_id=CASE WHEN %s THEN %s ELSE NULL END,
                     updated_at=%s WHERE id=%s AND store_id=%s""",
                (request.app_visible, request.app_visible, now,
                 request.app_visible, account["id"], now, campaign_id, store_id),
            )
            if request.app_visible:
                # The store lock serializes consent changes with publication.
                # A partial unique index also prevents re-publication from sending twice.
                conn.execute(
                    """INSERT INTO notifications
                         (id,account_id,store_id,source_type,source_id,event_type,created_at)
                       SELECT gen_random_uuid(),i.account_id,c.store_id,'campaign',c.id,
                              'campaign_published',%s
                       FROM store_campaigns c
                       JOIN stores s ON s.id=c.store_id
                       JOIN customer_store_interests i ON i.store_id=c.store_id
                       JOIN customer_store_promotion_consents p
                         ON (p.account_id,p.store_id)=(i.account_id,i.store_id)
                       JOIN accounts a ON a.id=i.account_id
                       WHERE c.id=%s AND c.store_id=%s AND c.status='active'
                         AND c.app_visible AND c.ends_at>%s
                         AND s.status='active' AND s.is_published
                         AND a.status='active' AND p.withdrawn_at IS NULL
                       ON CONFLICT DO NOTHING""",
                    (now, campaign_id, store_id, now),
                )
        return public_campaign(conn, store_id, campaign_id)


@router.delete("/{campaign_id}", status_code=204)
def delete_campaign(store_id: UUID, campaign_id: UUID,
                    account: Annotated[dict, Depends(auth.current_account)]) -> None:
    with operation(store_id, account["id"], "crm.campaigns.write") as (conn, now):
        row = conn.execute(
            "SELECT status FROM store_campaigns WHERE id=%s AND store_id=%s FOR UPDATE",
            (campaign_id, store_id),
        ).fetchone()
        if row is None or row["status"] == "cancelled":
            return
        conn.execute(
            """UPDATE issued_coupons SET status='revoked',revoked_at=%s,revoked_by_account_id=%s
               WHERE campaign_id=%s AND store_id=%s AND status='available'""",
            (now, account["id"], campaign_id, store_id),
        )
        conn.execute(
            """UPDATE store_campaigns SET status='cancelled',cancelled_at=%s,
                      cancelled_by_account_id=%s,updated_at=%s,app_visible=false,
                      app_published_at=NULL,app_published_by_account_id=NULL
               WHERE id=%s AND store_id=%s""",
            (now, account["id"], now, campaign_id, store_id),
        )
