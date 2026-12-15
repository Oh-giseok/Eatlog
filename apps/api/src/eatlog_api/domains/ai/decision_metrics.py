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


def operational_facts(observations):
    result={}
    for name,obs in observations.items():
        values={}
        for key in ("orders_by_status","no_show_percent","cancellation_percent","reservation_total",
                    "waitlist_total","average_rating","review_count","max_capacity_without_parent_duplicates"):
            if obs.get(key) is not None:
                values[key]=obs[key]
        if name=="store_recorded_payments":
            values["payments"]=[{k:r[k] for k in ("currency","paid_amount","refund_amount","net_amount") if k in r}
                                for r in obs.get("current",[])]
        if obs.get("issued_count") and obs.get("redeemed_count") is not None:
            values["used_per_issued_pct"]=ratio(obs["redeemed_count"],obs["issued_count"],100)
        if obs.get("identified_customers"):
            values["repeat_pct_identified"]=ratio(obs.get("returning_customers"),obs["identified_customers"],100)
        if values:
            result[name]=dict(values,period=obs.get("period"))
    return result
