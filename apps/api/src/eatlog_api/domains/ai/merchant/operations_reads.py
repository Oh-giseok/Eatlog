"""Store-only projections. No contact details, account IDs or invitation tokens."""
from .. import report_fields
from collections import Counter
from .... import auth
from ... import store_crm, store_staff, store_visit_writes
from ...store_visit_writes import authorize
from .report_reads import _period
from .seat_reads import floor_snapshot


def conversation_index(account_id, store_id, offset=0):
    from ... import store_ai_conversation_categories as crm
    actor={"id":account_id}
    folders=crm.list_folders(store_id,actor)
    records=crm.list_records(store_id,actor)
    return {"status":"ok" if folders[offset:] or records[offset:] else "no_results",
            "folders":[dict(category_id=f["id"],name=f["name"]) for f in folders[offset:offset+20]],
            "records":[dict(record_id=r["id"],title=r["title"],category_id=r["category_id"],created_at=r["created_at"])
                       for r in records[offset:offset+20]],
            "more_results":max(len(records),len(folders))>offset+20,
            "basis":"매장 공용 폴더와 본인 최근 대화 최대 500건의 분류. 대화 본문 제외"}


def pos_tables(account_id, store_id):
    rows=store_visit_writes.list_pos_tables(store_id,{"id":account_id})
    keys=("table_id","label","min_capacity","max_capacity","pos_state","next_reservation_at","reservation_setup_starts_at")
    layout = floor_snapshot(rows[0], rows) if rows and len({r.get("floor_plan_id") for r in rows}) == 1 else {}
    return {"status":"ok" if rows else "no_results", **layout,
            "tables":[{k:r[k] for k in keys if k in r} for r in rows]}


def staff_summary(account_id, store_id):
    result = store_staff.list_staff(store_id, {"id": account_id})
    counts = Counter(r["role_code"] for r in result["staff"] if r["status"] == "active" and not r["ended_at"])
    invites = [{k: row[k] for k in ("id", "role_code", "created_at", "expires_at")}
               for row in result["invitations"] if row["status"] == "pending"]
    return {"status": "ok", "active_roles": dict(counts), "pending": invites,
            "basis": "최근 초대 100건 중 미수락·미철회. 만료 시각 별도 확인"}


def phone_groups(account_id, store_id):
    rows = store_crm.list_phone_reservation_customers(store_id, {"id": account_id}, limit=100)
    return {"status": "ok" if rows else "no_results", "group_count": len(rows),
            "reservation_count": sum(r["reservation_count"] for r in rows),
            "visit_count": sum(r["visit_count"] for r in rows),
            "repeated_groups": sum(r["visit_count"] >= 2 for r in rows),
            "basis": report_fields.GROUP_BASIS}


def anonymous_visits(account_id, store_id):
    rows = store_crm.list_anonymous_visits(store_id, {"id": account_id}, limit=100)
    return {"status": "ok" if rows else "no_results", "visit_count": len(rows),
            "party_total": sum(r["party_size"] for r in rows),
            "basis": "최근 최대 100건. 전화예약 그룹·식별 고객·취소 제외. 고유 인원 아님"}


def arrivals(account_id, store_id, scope="live", business_date=None, offset=0):
    rows = store_visit_writes.list_pos_arrivals(
        store_id, {"id":account_id}, scope=scope, business_date=business_date, limit=21, offset=offset)
    keys = ("arrival_id","receipt_number","registered_at","kind","status","party_size","scheduled_start","called_at","call_expires_at",
            "business_date","can_call","can_admit","can_expire","table_label")
    return {"status":"ok" if rows else "no_results", "scope":scope, "business_date":business_date,
            "more_results":len(rows)>20, "offset":offset,
            "arrivals":[{k:r[k] for k in keys if k in r} for r in rows[:20]]}


def pos_segments(account_id, store_id, period_days=7, start_date=None, end_date=None,
                 dimension="weekday", menu_name=None):
    # Aggregate items first to avoid multiplying orders by their line count.
    part = {"weekday": "isodow", "hour": "hour"}[dimension]
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account_id, store_id, "reports.read")
        period = _period(conn, store_id, period_days, start_date, end_date)
        rows = conn.execute(
            f"""SELECT extract({part} FROM o.ordered_at AT TIME ZONE %s)::int AS bucket,
                       o.currency, count(DISTINCT o.id) AS orders, sum(i.quantity) AS units,
                       sum(i.line_amount) AS item_amount, sum(i.discount_amount) AS item_discount,
                       min(i.unit_price) AS min_price, max(i.unit_price) AS max_price
                FROM sales_orders o JOIN sales_order_items i ON (o.id,o.store_id)=(i.order_id,i.store_id)
                WHERE o.store_id=%s AND o.ordered_at >= %s AND o.ordered_at < %s
                  AND o.status <> 'cancelled' AND i.status <> 'cancelled'
                  AND (%s::text IS NULL OR i.name_snapshot=%s)
                GROUP BY bucket,o.currency ORDER BY o.currency,bucket""",
            (period["timezone"], store_id, period["start"], period["end"], menu_name, menu_name)).fetchall()
    return {"status": "ok" if rows else "no_results", "dimension": dimension, "menu_name": menu_name,
            "period": {k: period[k] for k in ("start_date", "end_date", "timezone")},
            "segments": [{k: str(v) if k in ("units","item_amount","item_discount","min_price","max_price")
                          else v for k,v in row.items()} for row in rows],
            "basis": "매장 현지 주문 시각. 월=1~일=7 또는 0~23시. 취소 제외, 환불·주문 단위 혜택 미반영. 항목 금액이며 결제액·순이익 아님"}
