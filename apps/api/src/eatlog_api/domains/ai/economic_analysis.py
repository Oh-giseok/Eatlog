"""Request-local weekday promotion analysis. All observations come from authorized READs."""
from . import report_fields

import re
from pydantic import BaseModel, ConfigDict, Field
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR


DAILY = "store_daily_report"
MENU = {"store_menu_settings", "store_pos_menu"}
PUBLIC = "external_public_search"


def pilot(scope, message, history):
    """Bind the planner's explicit scenario to local user statements only."""
    if scope == "current":
        return message
    if scope == "followup":
        previous = next((r["content"] for r in reversed(history) if r["role"] == "user"), "")
        if previous:
            return previous + " " + message
    return None


def number(value):
    try:
        value = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Expected a decimal quantity") from exc
    if not value.is_finite() or value < 0:
        raise ValueError("Expected a finite nonnegative quantity")
    return value


def contribution(price, cost, customers, discount=0, gift=0, fixed=0,
                 existing_share=1, new_share=1, capacity=None):
    """Shares are expected exposure of existing and additional customers in the same period."""
    p, c, n, d, g, f, old, new = map(number, (price, cost, customers, discount, gift, fixed, existing_share, new_share))
    if max(d, old, new) > 1 or n != n.to_integral_value() or p == 0:
        raise ValueError("Invalid share, price or customer count")
    cap = number(capacity) if capacity is not None else None
    expense = p*d + g
    margin = p-c
    incremental = margin-new*expense
    result = dict(price_after=p*(1-d), baseline_margin=margin, baseline_total=n*margin,
                  eligible_margin=margin-expense, new_margin=incremental)
    if incremental <= 0 or margin <= 0:
        return {**result, "required": None, "reason": "양의 공헌이익 기준 미충족"}
    extra = ((n*old*expense+f)/incremental).to_integral_value(rounding=ROUND_CEILING)
    return {**result, "required": n+extra, "additional": extra,
            "expense_at_floor": f + expense*(n*old + extra*new),
            "increase_pct": extra*100/n if n else None,
            "within_capacity": n+extra <= cap if cap is not None else None}


def observed_elasticity(old_price, new_price, old_units, new_units, *, comparable):
    if not comparable or None in (old_price, new_price, old_units, new_units):
        return None
    p, q, a, b = map(number, (old_price, new_price, old_units, new_units))
    if not p or not a or p == q:
        return None
    return ((b-a)/a)/((q-p)/p)


class PromotionInputs(BaseModel):
    """Copy exact user quantities with units. Only proposed discounts, not targets or rejected rates.
    Use all_guests_quote only for an explicit all-guest condition. Omit unknown inputs."""
    model_config = ConfigDict(extra="forbid", str_max_length=48)
    discounts: list[str] = Field(default_factory=list, max_length=8)
    budget: str | None = None
    spend_per_guest: str | None = None
    cost_per_guest: str | None = None
    existing_guests: str | None = None
    fixed_cost: str | None = None
    gift_cost: str | None = None
    capacity: str | None = None
    existing_share: str | None = None
    new_share: str | None = None
    all_guests_quote: str | None = None


def quoted_quantity(message, quote, unit):
    """Verify a complete numeric token without guessing its business role."""
    if not quote or len(quote) > 48:
        return None
    token = re.sub(r"\s+", "", quote)
    if not re.search(r"(?<![\d+\-−])(?<!\d[.,])" + re.escape(token), re.sub(r"\s+", "", message)):
        return None
    suffix = {"원": r"(억|천만|백만|십만|만|천|백)?원", "%": r"(?:%|퍼센트)", "명": "명"}[unit]
    match = re.fullmatch(r"([0-9]{1,12}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)" + suffix, token)
    if not match:
        return None
    value = number(match[1].replace(",", ""))
    if unit == "원":
        value *= {None:1,"백":100,"천":1000,"만":10000,"십만":100000,"백만":1000000,"천만":10000000,"억":100000000}[match[2]]
    if (unit == "%" and value > 100) or (unit == "명" and value != value.to_integral_value()):
        return None
    return value


class PromotionAnalysis:
    def __init__(self, message, inputs=None):
        plan = PromotionInputs.model_validate(inputs or {})
        self.observations = {}
        self._assessment = None
        self.rates = sorted({rate / 100 for q in plan.discounts
                             if (rate := quoted_quantity(message, q, "%")) is not None})
        self.budget = quoted_quantity(message, plan.budget, "원")
        self.price = quoted_quantity(message, plan.spend_per_guest, "원")
        self.cost = quoted_quantity(message, plan.cost_per_guest, "원")
        self.base = quoted_quantity(message, plan.existing_guests, "명")
        self.fixed = quoted_quantity(message, plan.fixed_cost, "원")
        self.gift = quoted_quantity(message, plan.gift_cost, "원")
        self.capacity = quoted_quantity(message, plan.capacity, "명")
        self.old_share = quoted_quantity(message, plan.existing_share, "%")
        self.new_share = quoted_quantity(message, plan.new_share, "%")
        if (plan.all_guests_quote and plan.all_guests_quote.strip() and plan.all_guests_quote in message
                and plan.existing_share is None and plan.new_share is None):
            self.old_share = self.new_share = Decimal(100)

    def observe(self, name, result):
        if not isinstance(result, dict) or result.get("status") != "ok":
            return
        if name in {DAILY, PUBLIC, "store_operations_report", "store_pos_segments", "store_phone_groups", "store_anonymous_visits"} | MENU:
            self._assessment = None
        if name == DAILY:
            rows = result.get("daily", [])
            weekdays = [r for r in rows if date.fromisoformat(r["date"]).weekday() < 5]
            if weekdays:
                self.observations["weekday"] = dict(days=len(weekdays),
                    visits=sum(r["visit_count"] for r in weekdays),
                    guests=sum(r["visitor_count"] for r in weekdays),
                    period=[result.get("period_start"), result.get("period_end")],
                    basis=report_fields.WEEKDAY_BASIS)
        elif name in MENU:
            self.observations["menu"] = [{"price":str(number(r["price"])), "currency":"KRW"}
                for r in result.get("menus", []) if r.get("currency")=="KRW" and r.get("is_active") and r.get("price") is not None][:3]
        elif name in {"store_pos_segments", "store_phone_groups", "store_anonymous_visits"}:
            self.observations.setdefault("operating_evidence", {})[name] = result
        elif name == PUBLIC:
            self.observations["sources"] = [r["url"] for r in result.get("public_evidence",[]) if r.get("url")][:5]
        elif name == "store_operations_report":
            self.observations["hourly"] = {"period":result.get("period"),
                "arrivals":result.get("hourly_arrivals", []), "basis":"기간 전체 시간대 집계. 평일 점심과 별도"}

    def evaluate(self):
        if self._assessment is not None:
            return self._assessment
        facts = self.observations
        # External information can qualify demand hypotheses, never establish local causality.
        market = {"sources":facts.get("sources", []), "limitation":"외부 자료에서 매장별 효과를 추론할 수 없음"}
        demand = {"weekday":facts.get("weekday"), "market_evidence":bool(market["sources"]),
                  "hourly":facts.get("hourly"),
                  "operating_evidence":facts.get("operating_evidence", {}),
                  "capacity":"같은 시간대의 좌석 회전·인력 처리량 미확인"}
        options = [{"option":"현행 유지", "role":"비교 기준"}]
        for rate in self.rates:
            options.append({"option":"할인", "rate":rate})
        price, cost, base, fixed = self.price, self.cost, self.base, self.fixed
        gift, capacity = self.gift, self.capacity
        old_share, new_share = self.old_share, self.new_share
        if gift is not None:
            options.append({"option":"한정 혜택"})
        eligible = [opt for opt in options if opt["option"] != "현행 유지"]
        for opt in options:
            rate = opt.get("rate")
            if rate is not None and rate < 1:
                opt["same_revenue_volume_increase_pct"] = (rate*100/(1-rate)).quantize(Decimal(".01"))
                opt["volume_basis"] = "동일 상품·동일 구성 전량 할인 시 매출 유지 판매수량 증가율. 수요 예측 아님"
                opt["registered_item_price_examples"] = [number(r["price"])*(1-rate) for r in facts.get("menu",[])]
            elif rate == 1:
                opt["volume_basis"] = "무상 제공분만으로 양의 기존 매출을 유지할 수 없음"
            # A store-wide guest count and one menu price are not a comparable per-customer baseline.
            if (None not in (price,cost,base,fixed,old_share,new_share) and max(old_share,new_share) <= 100 and
                    price > 0 and base == base.to_integral_value() and
                    (rate is not None or opt["option"]=="한정 혜택" and gift is not None)):
                opt["contribution_scenario"] = contribution(price,cost,base,discount=rate or 0,
                    gift=gift if opt["option"]=="한정 혜택" else 0, fixed=fixed, capacity=capacity,
                    existing_share=old_share/100,new_share=new_share/100)
            if (opt["option"]=="한정 혜택" and gift and fixed is not None and self.budget is not None):
                opt["max_gifts_under_budget"] = (max(0, self.budget-fixed)/gift).to_integral_value(rounding=ROUND_FLOOR)
        for opt in eligible:
            scenario = opt.get("contribution_scenario")
            if scenario and (scenario["required"] is None or scenario["within_capacity"] is False):
                opt["constraint"] = ("nonpositive_margin" if scenario["required"] is None
                                     else "capacity_exceeded")
            elif self.budget is not None and fixed is not None and fixed > self.budget:
                opt["constraint"] = "fixed_cost_exceeds_budget"
            elif scenario and self.budget is not None and scenario["expense_at_floor"] > self.budget:
                opt["constraint"] = "minimum_spend_exceeds_budget"
        comparable = [o for o in eligible if (o.get("contribution_scenario") or {}).get("required") is not None]
        risks = ["원가·추가 수요·기간 수용력 확인 전 수익 우위 확정 불가"]
        if demand["weekday"] and demand["weekday"]["visits"] == 0:
            risks.append("관측 기간 평일 방문 기록 0건. 방문당 매출이나 변화율을 추정할 기준 없음")
        if self.budget is not None:
            risks.append("예산은 지출 상한이며 실제 지출액이 아님")
        missing = [label for label,value in (("객단가",price),("고객당 변동비",cost),("비교 기간 기준 고객 수",base),("추가 고정비",fixed)) if value is None]
        result = {"market":market,"demand":demand,"choice_and_behavior":options,
                "step_status":{"거시환경":"공개 출처 확인" if market["sources"] else "근거 부족",
                    "수요·공급":"수요 관측, 수용력 미확인" if demand["weekday"] else "추가 조회 필요",
                    "소비자 선택":"대안 구성","행동경제":"검증할 가설","가격탄력성":"근거 부족",
                    "경쟁 대응":"가설만 비교","한계분석":"조건부 계산" if comparable else "손익 근거 부족",
                    "기회비용":"공헌이익 유지 조건 비교" if len(comparable)>1 else "정성 비교",
                    "종합 검증":"제시된 수치 조건 없음" if not eligible else "조건별 제약은 각 계산값 참조"},
                "elasticity":"비교 가능한 가격 변경 전후 판매량 미확보. 관측 탄력성 산출 불가",
                "budget_ceiling":self.budget,"missing":missing,"risks":risks}
        if any(value is not None for value in (price,cost,base,fixed,gift,capacity)):
            result["user_assumptions"] = {k:v for k,v in {"객단가":price,"고객당 변동비":cost,
                "기준 고객":base,"추가 고정비":fixed,"증정 원가":gift,"같은 기간 수용 인원":capacity,
                "기존 고객 적용률":old_share,"추가 고객 적용률":new_share}.items() if v is not None}
        if len(comparable) >= 2:
            floor = min(o["contribution_scenario"]["required"] for o in comparable)
            for opt in comparable:
                opt["extra_customers_above_lowest_floor"] = opt["contribution_scenario"]["required"] - floor
        self._assessment = result
        return result

    def report_metrics(self):
        """Additional display metrics for the authorized daily READ, with explicit scenario provenance."""
        report = self.evaluate()
        weekday = report["demand"]["weekday"]
        if not weekday:
            return []
        rows = [("관측 평일 방문", weekday["visits"], "건", "actual"), ("관측 평일 방문 인원", weekday["guests"], "명", "actual")]
        for option in report["choice_and_behavior"]:
            if "same_revenue_volume_increase_pct" in option:
                rows.append((f"{option['rate']*100:g}% 전량 할인 시 매출 유지 필요 판매량 증가율",
                             str(option["same_revenue_volume_increase_pct"]), "%", "scenario"))
            simulation = option.get("contribution_scenario")
            if simulation:
                label = f"{option['rate']*100:g}% 할인" if "rate" in option else option["option"]
                rows.append((label+" 적용 고객당 공헌이익", str(simulation["eligible_margin"]), "원", "scenario"))
                if simulation["required"] is not None:
                    rows.append((label+" 기존 총공헌이익 유지 필요 고객", str(simulation["required"]), "명", "scenario"))
        return rows

    def menu_report_metrics(self, view):
        rows = []
        menus = (m for m in view.get("menus", []) if m.get("is_active") and m.get("currency") == "KRW"
                 and m.get("price") is not None)
        for index, menu in enumerate(menus, 1):
            if index > 3:
                break
            price = number(menu["price"])
            label = f"조회 메뉴 예시 {index}"
            rows.append((label+" 등록가", str(price), "원", "actual"))
            for rate in self.rates:
                rows.append((f"{label} {rate*100:g}% 할인 가정가", str(price*(1-rate)), "원", "scenario"))
        return rows
