"""Deterministic, condition-only calculations. Never infer unit sales from people."""
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from .economic_analysis import number


def answer_values(outcome):
    """Per-turn display values only. No identifiers, free text or previous-turn references."""
    facts = outcome["verified_facts"]
    result = {}

    def add(scope, row, units):
        for field, unit in units.items():
            value = (row or {}).get(field)
            if value is None:
                continue
            try:
                n = Decimal(str(value))
            except InvalidOperation:
                continue
            if not n.is_finite() or abs(n.adjusted()) > 30:
                continue
            digits = format(n, ",f")
            if "." in digits:
                digits = digits.rstrip("0").rstrip(".")
            result[f"{scope}.{field}"] = digits + unit

    add("item", facts, {"registered_price":"원"})
    add("item", facts.get("item_scope"), {"units":"개","orders":"건"})
    add("segment", facts.get("segment"), {"units":"개","orders":"건","amount":"원","discount":"원"})
    add("item", facts.get("item_record"), {"item_amount":"원"})
    add("item", facts.get("item_comparison"), {"per_unit":"원","per_order":"원"})
    sample = facts.get("catalog_reference")
    if sample:
        from .research_evidence import catalog_basis
        basis, _ = catalog_basis(sample)
        scope = "virtual" if sample.get("test_stores") else "catalog"
        add(scope, sample, {"stores":"곳",basis:"원","own_to_"+basis:"배","low":"원","high":"원"})
        add(scope, facts.get("catalog_comparison"), {"gap_per_unit":"원","proposed_to_"+basis:"배"})
        add(scope, facts.get("reference_stress"), {"minimum_units":"개"})
    add("proposal", outcome.get("price_scenario") or outcome.get("price_change"), {
        "effective_price":"원","required_units":"개","contribution_required_units":"개",
        "baseline_revenue":"원","price_change_pct":"%","price_delta":"원",
        "baseline_units":"개","integer_volume_loss_pct":"%","baseline_contribution":"원",
        "new_unit_contribution":"원"})
    add("discount", facts.get("discount_test"), {"percent":"%","required_multiple":"배"})
    for index, option in enumerate(outcome.get("alternatives_as_hypotheses",()),1):
        # A verified threshold can explain a rejection. Selection and execution
        # are independently guarded and never inferred from metric availability.
        add(f"trial_{index}",option.get("trial_basis"),{"effective_price":"원","required_units":"개",
            "baseline_revenue":"원","contribution_required_units":"개"})
        period_unit = {"월":"개월","개월":"개월","년":"년","주":"주","일":"일"}.get(option.get("comparison_period"))
        add(f"trial_{index}",option.get("recovery"),{"needed_cash_per_period":"원","roi_pct":"%",
            "incremental_units":"단위", **({"periods_to_recover":period_unit} if period_unit else {})})
        add(f"trial_{index}",option,{"incremental_units_to_cover_cost":"단위"})
    goal = facts.get("growth_goal") or {}
    scoped = facts.get("sales_goal")
    if scoped:
        add(scoped["scope"], scoped, {"baseline":"원","percent":"%","target":"원","difference":"원",
            "baseline_units":"개","required_units":"개","additional_units":"개"})
    add("store", goal, {"baseline":"원","percent":"%","target":"원","difference":"원"})
    execution = goal.get("execution") or {}
    add("store", execution, {"calendar_days":"일","paid_orders":"건","daily_gap_krw":"원",
        "extra_orders_if_net_per_order_fixed":"건","extra_krw_per_order_if_count_fixed":"원"})
    add("store_mixed", execution.get("combined_case"), {"extra_orders":"건","extra_krw_per_order":"원"})
    ops = facts.get("operations") or {}
    payments = ops.get("store_recorded_payments") or {}
    visits = ops.get("store_visit_comparison") or {}
    for scope, field, group in (("store","payments","current"),("previous","previous_payments","previous")):
        rows = payments.get(field) or []
        if len(rows)==1 and rows[0].get("currency")=="KRW":
            add(scope,rows[0],{"paid_amount":"원","refund_amount":"원","net_amount":"원"})
        add(scope, visits.get(group), {"visit_count":"건","guest_count":"명"})
    add("operations",ops.get("store_operations_report"),{"reservation_total":"건","waitlist_total":"건",
        "no_show_percent":"%","cancellation_percent":"%"})
    add("pos", (ops.get("store_pos_report") or {}).get("orders_by_status"), {"paid":"건"})
    for key, row in (facts.get("aggregates") or {}).items():
        if isinstance(row, dict) and key in ("store_operations_report","store_visit_comparison"):
            add(key, row.get("observed"), {"visit_count":"건","guest_count":"명"})
    return result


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


def sales_goal(text, facts, plan, rate=None):
    """Use POS line amounts only. Never borrow store payments for a menu or time window."""
    from .report_content import growth_goal
    if plan.pos_dimension:
        segment = facts.get("segment")
        if not segment or not plan.buckets:
            return None
        scope, amount, units, period = "segment", segment["amount"], segment["units"], segment["period"]
    elif plan.menu_name:
        scope = "item"
        amount = facts.get("item_record", {}).get("item_amount")
        units = facts.get("item_scope", {}).get("units")
        period = facts.get("period")
    else:
        return None
    if amount is None or not period or not period.get("start_date") or not period.get("end_date"):
        return None
    metric = dict(field="item_amount", period_role="primary", period=period, conflict=False,
                  unit="KRW", exact_value=str(amount))
    result = growth_goal([(0, text, None)], [metric], item_sales=True, sales_rate=rate)
    if not result or result[2] or result[0]["direction"] != "성장":
        return None
    goal = {k:v for k,v in result[0].items() if k not in ("metric_index","message")}
    goal.update(scope=scope, menu_name=plan.menu_name, dimension=plan.pos_dimension,
                buckets=plan.buckets, basis="POS 항목 금액. 주문 단위 혜택·환불 미반영, 순결제액 아님")
    if plan.menu_name and units is not None and number(units)>0 and number(units)==int(number(units)):
        count = int(number(units))
        required = int((Decimal(goal["target"])*count/Decimal(goal["baseline"])).to_integral_value(rounding=ROUND_CEILING))
        goal.update(baseline_units=count, required_units=required, additional_units=required-count,
                    assumption="같은 메뉴의 평균 판매단가 유지, 정수 수량 기준. 수요 예측 아님")
    return goal


def payment_goal(text, operations, rate=None):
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
    result = growth_goal([(0, text, None)], metrics, sales_rate=rate)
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
        # Split the burden across both levers only if a whole intermediate
        # order count exists. Both pure paths remain available for comparison.
        required = result["extra_orders_if_net_per_order_fixed"]
        result["order_target_relation"] = (
            "목표와 일치" if required * Decimal(goal["baseline"]) == gap * paid else "정수 주문 올림으로 목표 초과")
        extra = required // 2
        if extra:
            baseline = Decimal(goal["baseline"])
            # Compute the uplift against the unrounded baseline net/order.
            uplift = (gap * paid - baseline * extra) / (paid * (paid + extra))
            result["combined_case"] = dict(
                extra_orders=extra,
                extra_krw_per_order=int(uplift.to_integral_value(rounding=ROUND_CEILING)),
                assumption="건당 순액 고정 시 필요한 추가 주문의 절반(내림)을 확보하는 가정. 나머지는 전체 주문당 순액 증가로 충당")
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
