"""Expose bounded benefit projections from existing account- and store-scoped services."""
from eatlog_api import auth
from .. import customer_membership_benefits as customer, store_campaigns, store_memberships, store_feedback_notifications
from ..store_visit_writes import authorize


def page(rows, fields, *, total=None, offset=0):
    selected = rows[offset:offset + 20]
    return {"status": "ok" if selected else "no_results",
            "items": [{key: row[key] for key in fields} for row in selected],
            "shown": len(selected), "more_results": offset + len(selected) < len(rows),
            "source_may_be_truncated": total > len(rows) if total is not None else len(rows) >= 100}


def memberships(account, offset):
    rows = customer.my_memberships({"id": account})["memberships"]
    return page(rows, ("store_name", "joined_at", "points_balance", "membership_earn_rate_bps"),
                offset=offset, total=len(rows))


def coupons(account, offset):
    rows = customer.my_coupons({"id": account})["coupons"]
    return page(rows, ("store_name", "name", "discount_amount", "minimum_payment_amount",
                       "valid_from", "expires_at", "display_status"), offset=offset)


def customer_campaigns(account, offset):
    rows = customer.my_store_campaigns({"id": account})["campaigns"]
    return page(rows, ("store_name", "title", "starts_at", "ends_at"), offset=offset)


def merchant_campaigns(account, store, offset):
    source = store_campaigns.list_campaigns(store, {"id": account})
    result = page(source["campaigns"], ("title", "starts_at", "ends_at", "issued_count", "app_visible"),
                offset=offset, total=source["total"])
    if offset == 0 and source["total"] == len(source["campaigns"]):
        result["issued_count"] = sum(row["issued_count"] for row in source["campaigns"])
    return result


def coupon_history(account, store, offset=0):
    source=store_memberships.list_store_coupons(store,{"id":account})
    # The parent endpoint is bounded. Never return recipient identity or payment references.
    keys=("name","campaign_title","issued_at","expires_at","used_at","discount_amount","minimum_payment_amount","display_status")
    return {"status":"ok" if source["coupons"][offset:offset+20] else "no_results",
            "issued_count":source["issued_total"], "redeemed_count":source["used_total"],
            "more_results":len(source["coupons"])>offset+20,"source_may_be_truncated":source["has_more"],
            "entries":[{k:r[k] for k in keys} for r in source["coupons"][offset:offset+20]]}


def coupon_totals(account, store):
    source = store_memberships.list_store_coupons(store, {"id": account})
    return {"status": "ok", "issued_count": source["issued_total"], "redeemed_count": source["used_total"],
            "available_count": source["available_total"], "used_today": source["used_today"]}


def earn_rate(account, store):
    settings = store_memberships.get_membership_settings(store, {"id": account})
    return {"status": "ok", "earn_rate_bps": settings["earn_rate_bps"]}


def unread_feedback(account, store, permission, category):
    # The dashboard permits either role. Each saved observation must retain
    # the specific permission for the count actually shown to this employee.
    with auth.connection() as conn:
        authorize(conn, account, store, permission)
    counts = store_feedback_notifications.unread_feedback(store, {"id": account})
    return {"status": "ok", "unread_count": counts[category]}


def unread_reviews(account, store):
    return unread_feedback(account, store, "reviews.read", "reviews")


def unread_complaints(account, store):
    return unread_feedback(account, store, "complaints.read", "complaints")
