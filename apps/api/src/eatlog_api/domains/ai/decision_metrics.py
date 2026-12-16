"""Deterministic, condition-only calculations. Never infer unit sales from people."""
from decimal import Decimal, ROUND_CEILING
from .economic_analysis import number


def ratio(value, base, scale=1):
    if value is None or base is None or not base:
        return None
    return (Decimal(str(value))*scale/Decimal(str(base))).quantize(Decimal(".01"))


def recovery(outlay, cash=None, horizon=None, profit=None, margin=None):
    """Amount and flows must share currency, period unit and investment scope."""
    capital = number(outlay)
    if cash is not None and Decimal(str(cash))<=0:
        cash=None
    return {
        "periods_to_recover": ratio(capital, cash) if cash is not None and number(cash)>0 else None,
        "needed_cash_per_period": (capital/number(horizon)).to_integral_value(rounding=ROUND_CEILING)
        if horizon and number(horizon)>0 else None,
        "roi_pct": ratio(profit, capital, 100),
        "incremental_units": (capital/number(margin)).to_integral_value(rounding=ROUND_CEILING)
        if margin and number(margin)>0 else None,
    }


def comparable_arc(before, after):
    """Only accept verified matched observations. Never take comparability from a model."""
    from .business_decision import arc_elasticity
    for key in ("store","menu","currency","open_days","hours","promotion","season","supply"):
        if before.get(key) is None or before[key]!=after.get(key):
            return None
    if not all(row.get("sample_verified") and row.get("actual_price_verified") for row in (before,after)):
        return None
    value=arc_elasticity(before.get("price"),after.get("price"),before.get("units"),after.get("units"),comparable=True)
    if value is None:
        return None
    return dict(arc=value, category="단위탄력" if abs(value)==1 else "탄력" if abs(value)>1 else "비탄력",
                basis="비교 표본의 관측값이며 가격의 인과 효과는 미확인")


def payment_means(paid, orders, guests, *, same_scope):
    if not same_scope:
        return {}
    return {"per_order":ratio(paid,orders),"per_guest":ratio(paid,guests)}


def matched_segment(obs, plan, period):
    if not obs or not plan.pos_dimension or obs.get("dimension")!=plan.pos_dimension:
        return None
    if obs.get("menu_name")!=plan.menu_name or not obs.get("period") or (period and obs["period"]!=period):
        return None
    rows=[r for r in obs.get("segments",[]) if r.get("currency")=="KRW"
          and (not plan.buckets or r["bucket"] in plan.buckets)]
    if not rows:
        return None
    return dict(dimension=plan.pos_dimension, buckets=plan.buckets, period=obs["period"],
                units=sum(number(r["units"]) for r in rows), orders=sum(r["orders"] for r in rows),
                amount=sum(number(r["item_amount"]) for r in rows),
                discount=sum(number(r["item_discount"]) for r in rows),
                observed_buckets=[r["bucket"] for r in rows])


def payment_goal(text, operations):
    from .report_content import growth_goal
    payment = operations.get("store_recorded_payments", {})
    period = payment.get("period") or {}
    rows = payment.get("payments", [])
    if (len(rows) != 1 or rows[0].get("currency") != "KRW"
            or not period.get("start_date") or not period.get("end_date")):
        return None
    metrics = [dict(field=k, period_role="primary", period=period, conflict=False,
                    unit="KRW", exact_value=v) for k, v in rows[0].items()
               if k in ("paid_amount", "refund_amount", "net_amount") and v is not None]
    result = growth_goal([(0, text, None)], metrics)
    if result and not result[2]:
        goal = {k:v for k,v in result[0].items() if k not in ("message", "metric_index")}
        if goal["field"] == "net_amount" and goal["direction"] == "성장":
            goal["execution"] = _growth_requirements(goal, operations.get("store_pos_report", {}))
        return goal


def _growth_requirements(goal, pos):
    """Two independent hurdles, not a forecast or a measured average ticket."""
    from datetime import date
    period = goal["period"]
    gap = Decimal(goal["difference"])
    result = {}
    try:
        days = (date.fromisoformat(str(period["end_date"])) -
                date.fromisoformat(str(period["start_date"]))).days + 1
    except ValueError:
        return result
    if days <= 0 or gap <= 0:
        return result
    result.update(calendar_days=days, daily_gap_krw=int((gap/days).to_integral_value(rounding=ROUND_CEILING)))
    paid = (pos.get("orders_by_status") or {}).get("paid")
    if (type(paid) is int and paid > 0 and period.get("timezone")
            and all(period.get(k)==(pos.get("period") or {}).get(k) for k in ("start_date","end_date","timezone"))
            and all(row.get("currency","KRW")=="KRW" for row in pos.get("popular_menu",[]))):
        result.update(
            paid_orders=paid,
            extra_krw_per_order_if_count_fixed=int((gap/paid).to_integral_value(rounding=ROUND_CEILING)),
            extra_orders_if_net_per_order_fixed=int((gap*paid/Decimal(goal["baseline"])).to_integral_value(rounding=ROUND_CEILING)),
            assumption="주문일과 결제·환불일의 대상이 같다고 가정한 두 별도 시나리오. 실제 객단가·이익 아님")
    return result


def operational_facts(observations):
    result={}
    for name,obs in observations.items():
        values={}
        for key in ("orders_by_status","no_show_percent","cancellation_percent","reservation_total",
                    "waitlist_total","average_rating","review_count","max_capacity_without_parent_duplicates"):
            if obs.get(key) is not None:
                values[key]=obs[key]
        if name=="store_recorded_payments":
            for source, target in (("current","payments"), ("previous","previous_payments")):
                if source in obs:
                    values[target]=[{k:r[k] for k in ("currency","paid_amount","refund_amount","net_amount") if k in r}
                                    for r in obs[source]]
            for key in ("previous_start","previous_end","basis"):
                if key in obs:
                    values[key] = obs[key]
        if name=="store_refunds":
            values["totals"] = [{k:r[k] for k in ("currency","count","amount","full_count","partial_count") if k in r}
                                for r in obs.get("totals",[])]
        if name=="store_visit_comparison":
            for group in ("current","previous"):
                values[group]={k:v for k,v in (obs.get(group) or {}).items()
                               if k in ("start","end_exclusive","visit_count","guest_count")}
            for key in ("guest_difference","guest_change_percent","timezone","basis"):
                if key in obs:
                    values[key]=obs[key]
        if obs.get("issued_count") and obs.get("redeemed_count") is not None:
            values["used_per_issued_pct"]=ratio(obs["redeemed_count"],obs["issued_count"],100)
        if obs.get("identified_customers"):
            values["repeat_pct_identified"]=ratio(obs.get("returning_customers"),obs["identified_customers"],100)
        if values:
            result[name]=dict(values,period=obs.get("period"))
    return result
