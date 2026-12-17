"""Read-only planning and Decimal scenario math for store management decisions."""

from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .economic_analysis import number
from . import decision_metrics as metrics
from . import market_comparison as market_data
from .research_evidence import catalog_basis
from pydantic import model_validator

TOOL = "evaluate_business_decision"
POS = "store_pos_report"
MENU = "store_menu_settings"
Text = Annotated[str, Field(min_length=1, max_length=160)]


class Alternative(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Text
    benefit_hypothesis: Text
    cost_or_risk: Text
    measure: Text
    stop_condition: Text
    incremental_period_cost: Text | None = Field(default=None, description="Exact user quote for incremental fixed expense during the stated period")
    incremental_unit_margin: Text | None = Field(default=None, description="Exact user quote for incremental contribution per unit before proposed coupon. Omit if coupon basis is unknown.")
    comparison_period: Text | None = None
    scope: Literal["baseline","pilot","rollout","review"] = Field(default="pilot",
        description="Use baseline for unchanged terms only, review for non-executing diagnosis, customer value checks or redesign before any price change. No implementation or quote assumed.")
    opportunity_cost: Text | None = None
    trial_price: Text | None = Field(default=None,description="Exact user quote for this option only")
    trial_discount: Text | None = None
    investment: Text | None = Field(None,description="Exact user quote, initial outlay in KRW")
    periodic_cash: Text | None = Field(None,description="Quoted net cash inflow per comparison period after operating expenses")
    net_gain: Text | None = Field(None,description="Quoted net investment profit over stated horizon")
    target_periods: int | None = Field(None,ge=1,le=1200)
    coupon_amount: int | None = Field(None,gt=0,le=2147483647,description="Suggested fixed KRW coupon only, never convert a percentage")
    coupon_minimum: int | None = Field(None,gt=0,le=2147483647)


class DecisionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: Text
    proposal: Text
    changed_conditions: list[Text] = Field(default_factory=list,max_length=4)
    constraints: list[Text] = Field(default_factory=list,max_length=4)
    market_comparison: Text | None = None
    market_basis: Literal["internal","local_offer","industry","investment","demand"] = Field(
        default="internal", description="Choose the outside evidence needed to test feasibility even without explicit search. Use local_offer for menu pricing decisions, internal for self-contained calculations.")
    requires_research: bool = Field(default=False,description="True if public evidence would materially affect the decision or was requested")
    evidence_tools: list[Text] = Field(default_factory=list, max_length=4,
        description="Exact available aggregate READ function names only. Never put investigation goals, arguments or prose here.")
    alternatives: list[Alternative] = Field(min_length=1, max_length=4)
    menu_name: Text | None = None
    price_question: Literal["raise","lower","compare","assess"] | None = Field(default=None,
        description="Meaning of a menu valuation request, including implicit follow-ups. Omit for factual lookups and unrelated decisions.")
    proposed_price: Text | None = Field(default=None, description="Exact quoted NEW amount with 원 or 만원 from user. Never copy the current price as a proposal.")
    discount: Text | None = Field(default=None, description="Exact quoted discount percentage from user")
    unit_cost: Text | None = Field(default=None, description="Exact user-stated per-unit variable cost including currency")
    new_unit_cost: Text | None = None
    additional_fixed_cost: Text | None = None
    pos_dimension: Literal["hour","weekday"] | None = Field(default=None, description="Use local POS order segments for time-of-day or day-of-week decisions. Never substitute total-period sales for the segment.")
    period_days: Literal[7,15,30] = 30
    continuation: bool = False
    buckets: list[int] = Field(default_factory=list,max_length=24,description="Selected local hours 0..23 OR ISO weekdays 1..7. Empty for all.")
    reset_price: bool = False
    reset_discount: bool = False

    @model_validator(mode="after")
    def check_buckets(self):
        allowed = {"weekday":range(1,8),"hour":range(24)}.get(self.pos_dimension,())
        if any(k not in allowed for k in self.buckets):
            raise ValueError("Invalid POS dimension")
        return self


DESCRIPTION = ("Plan a read-only management decision whenever the user asks whether a change makes sense, "
    "weighs options, challenges earlier advice, or seeks an operating strategy. Infer the goal, alternatives "
    "and necessary aggregate READs from meaning and recent conversation. Use even for unfamiliar business decisions. "
    "For price opinions, comparisons or changes, evaluate the existing offer first. Include the exact product, "
    "price_question and only genuinely proposed changes; exclude hypothetical cost estimates. "
    "Treat current terms as a comparison, not a default recommendation. Include a genuine "
    "counterproposal or redesign, its opportunity cost and downside. Include a review option when current value is unclear. "
    "Prefer a baseline, reversible pilot and distinct alternative when feasible. Skip simple facts and actual writes. "
    "Do not emit personal identifiers. For past proposals set continuation only for an explicit follow-up.")


def reviews_price(plan):
    return bool(plan.menu_name and (plan.price_question or plan.market_basis=="local_offer"
                                    or plan.proposed_price or plan.market_comparison))


def item_comparison(facts):
    """One menu, one POS window. Catalog agreement says nothing about net payments."""
    row = facts.get("item_record", {})
    result = {}
    price, low, high = (number(v) if v is not None else None for v in (
        facts.get("registered_price"), row.get("min_price"), row.get("max_price")))
    units = number(facts.get("pos_units_before_refunds") or 0)
    if None not in (price, low, high) and low <= high and units and units > 0:
        result["registered_matches_all_pos_units"] = low == high == price
    amount = number(row["item_amount"]) if row.get("item_amount") is not None else None
    if amount is not None:
        for key, count in (("per_unit", units), ("per_order", number(row.get("orders") or 0))):
            if count and count > 0:
                result[key] = (amount / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return result


def guidance(plan, may_research):
    """Scope analysis instructions to the semantic plan, without another routing call."""
    rules = [
        "Compare change and status_quo against the same goal, short-term costs and long-term opportunities. "
        "If the premise is weak, challenge it and consider reversal or redesign. Missing market data "
        "limits factual comparisons, not independent reasoning. "
        "Use decisive evidence only. Respect blocked actions. Separate observation, assumption and inference.",
    ]
    if plan.menu_name or plan.pos_dimension:
        rules.append("Orders, units and guests differ. item_comparison is item amount per unit vs per order, "
                     "before order benefits and refunds. If registered_matches_all_pos_units is true, "
                     "do not ask to cross-check those prices again. It does not prove payment or willingness to pay.")
    if reviews_price(plan):
        rules.append("First judge whether the CURRENT price is realistic for an ordinary selling unit, "
                     "even without quotes. Weigh what else a buyer could choose for that budget. "
                     "If the price seems implausible, say so plainly under that assumption and explain why. "
                     "Distinguish exceptional bundles from marketing labels. Consider lowering, withdrawal "
                     "or a different offer when keeping the baseline is risky. Sensitivity tests are not targets.")
    if plan.pos_dimension:
        rules.append("Match visit and order periods. Use hourly_arrivals for visits. Never substitute whole-period sales for a segment.")
    if plan.menu_name or plan.proposed_price or plan.discount:
        rules.append("For relevant trials use their own effective price, revenue floor, "
                     "and contribution floor when known. Do not estimate elasticity without comparable history.")
    if any(option.investment for option in plan.alternatives):
        rules.append("Compare net cash recovery over equivalent periods. Never promise returns.")
    if may_research and (plan.requires_research or plan.market_basis!="internal" or plan.market_comparison):
        rules.append("If external facts are missing, use internal thresholds and reason conditionally. Do not invent market values.")
    return "\n"+" ".join(rules)


def _one_unit_loss(facts, segment):
    """Inverse revenue test at list price, independent of elasticity or market quotes."""
    price = facts.get("registered_price")
    quantity = facts.get("pos_units_before_refunds")
    if quantity is None and segment and not segment["buckets"]:
        quantity = segment["units"]
    if price is None or quantity is None:
        return None
    price, units = number(price), number(quantity)
    if price <= 0 or units <= 1 or units != units.to_integral_value():
        return None
    baseline = (price * units).normalize()
    return dict(units=int(units), remaining=int(units)-1, list_revenue=baseline,
                minimum_krw=(baseline/(units-1)).to_integral_value(rounding=ROUND_CEILING))


def has_monetary_proposal(message):
    # A quoted replacement price plus a promotion can have opposite effects.
    # Keep ordinary budgeted promotion advice on its existing path.
    message = re.sub(r"예산\s*\d[\d,.]*\s*(?:만)?\s*원", "", message)
    return bool(re.search(r"\d[\d,.]*\s*(?:만)?\s*원(?:으로|까지|에|에서|을|인|\s*(?:올|인상|내|책정))",message))


def arc_elasticity(p0,p1,q0,q1, *, comparable):
    if not comparable or None in (p0,p1,q0,q1):
        return None
    p0,p1,q0,q1 = map(number,(p0,p1,q0,q1))
    if min(p0,p1)<=0 or p0==p1 or q0+q1==0:
        return None
    return ((q1-q0)/(q1+q0))/((p1-p0)/(p1+p0))


def unit_price_effects(old_price, new_price, discount=0):
    old, new, rate = map(number,(old_price,new_price,discount))
    if rate>1:
        raise ValueError("Discount must be a fraction")
    effective = new*(1-rate)
    return {"proposed_price":new,"effective_price":effective,"price_delta":effective-old,
            "price_change_pct":((effective-old)*100/old).quantize(Decimal(".01")) if old else None,
            "theoretical_volume_loss_pct":((effective-old)*100/effective).quantize(Decimal(".01"))
            if effective>=old and effective else None,
            "required_volume_change_pct":metrics.ratio(old-effective,effective,100) if old else None,
            "discount_per_unit":new-effective}


def price_scenario(old_price, quantity, new_price, discount=0, old_cost=None, new_cost=None, fixed=0, volumes=None):
    p, q, new, rate, extra = map(number, (old_price, quantity, new_price, discount, fixed))
    if rate > 1 or q != q.to_integral_value():
        raise ValueError("Expected a fraction and whole menu units")
    change = unit_price_effects(p,new,rate)
    effective = change["effective_price"]
    base = p*q
    required = (base/effective).to_integral_value(rounding=ROUND_CEILING) if effective else (0 if not base else None)
    def pct(delta, denominator):
        return (100*delta/denominator).quantize(Decimal(".01")) if denominator else None
    result = dict(**change,
                  baseline_units=q, baseline_revenue=base, required_units=required,
                  integer_volume_loss_pct=pct(q-required,q) if required is not None and required<=q else None)
    factors = ("1",".9",".8",".75",".7",".5",".3") if effective>=p else ("1","1.1","1.25","1.5","2")
    scenarios = set(volumes if volumes is not None else [(q*Decimal(f)).to_integral_value(rounding=ROUND_HALF_UP) for f in factors])
    if volumes is None and q:
        scenarios.update((max(0,q-1),q+1))
    if required is not None:
        scenarios.update([required,max(0,required-1)])
    margin = effective-number(new_cost) if new_cost is not None else None
    baseline_margin = (p-number(old_cost))*q if old_cost is not None else None
    result.update(baseline_contribution=baseline_margin, new_unit_contribution=margin,
                  contribution_required_units=((baseline_margin+extra)/margin).to_integral_value(rounding=ROUND_CEILING)
                  if margin is not None and margin>0 and baseline_margin is not None and baseline_margin>=0 else None,
                  incremental_fixed_cost_break_even=(extra/margin).to_integral_value(rounding=ROUND_CEILING)
                  if margin is not None and margin>0 else None)
    rows = []
    for units in sorted(map(number, scenarios), reverse=True):
        if units != units.to_integral_value():
            raise ValueError("Expected whole menu units")
        revenue = units*effective
        rows.append(dict(units=units, volume_change_pct=pct(units-q,q), revenue=revenue,
                         revenue_delta=revenue-base, discount_total=units*(new-effective),
                         incremental_result=units*margin-baseline_margin-extra
                         if margin is not None and baseline_margin is not None else None,
                         revenue_change_pct=pct(revenue-base,base), contribution=units*margin if margin is not None else None))
    return {**result,"scenarios":rows}


def quoted_amount(quote, text, percent=False):
    if not quote or not re.search(r"(?<![\d.,+-])" + re.escape(re.sub(r"\s+","",quote)), re.sub(r"\s+","",text)):
        return None
    match = re.fullmatch(r"([0-9]{1,12}(?:,[0-9]{3})*(?:\.\d{1,4})?)\s*(억|천만|백만|십만|만|천|백)?\s*" + ("%" if percent else "원"), quote)
    if not match or (percent and match[2]):
        return None
    value = number(match[1].replace(",","")) * {None:1,"백":100,"천":1000,"만":10000,"십만":100000,"백만":1000000,"천만":10000000,"억":100000000}[match[2]]
    return value if not percent or value<=100 else None


def _bind_conditions(plan, message, previous):
    """A comparison label cannot silently change the merchant's selected product."""
    prior = (previous.get("_slots") or {}).get("decision") or {}
    own = prior.get("menu_name")
    if own and plan.price_question and prior.get("price_question"):
        peer = next(((v.get("catalog_reference") or {}).get("product")
                     for v in previous.get("read_views", []) if v.get("kind") == "decision_options"
                     and v.get("menu") == own), None)
        mistaken = peer and peer != own and plan.menu_name == peer and peer not in message
        if mistaken or (plan.continuation and not plan.menu_name and not plan.discount and "%" not in message):
            plan.menu_name = own
    if not plan.reset_discount and not plan.discount and message.count("%") == 1 and not plan.menu_name:
        match = re.search(r"(?<![\d.,+-])(\d+(?:\.\d+)?\s*%)\s*할인", message)
        if match and not re.search(r"최대|최소|이상|이하|미만|초과|아니|제외|대신|취소", message):
            plan.discount = match[1]
    return prior


def _comparison(facts, change):
    sample = facts.get("catalog_reference")
    field, _ = catalog_basis(sample)
    if not sample or not sample.get(field):
        return None
    midpoint = number(sample[field])
    own = number(facts["registered_price"])
    return dict(source="catalog_reference", virtual=bool(sample["test_stores"]),
                match=sample["match"], **{"own_to_"+field:sample["own_to_"+field]},
                gap_per_unit=own-midpoint,
                **{"proposed_to_"+field:(change["effective_price"]/midpoint).quantize(
                    Decimal(".01"), rounding=ROUND_HALF_UP) if change else None},
                limitation="동일 제공 조건 가정의 비교용 표본. 실거래가·시장 시세·지불 의사 미확인")


class Decision:
    def __init__(self, plan, message, history, trusted_history=(), *, store_id=None):
        self.store_id = store_id
        self.catalog = None
        self.plan = plan
        self.text = message
        self.prior = ""
        self.prior_offer = None
        previous = trusted_history[-1] if trusted_history and trusted_history[-1].get("role")=="assistant" else {}
        proposed_name = plan.menu_name
        prior = _bind_conditions(plan, message, previous)
        self.replaced_peer = proposed_name if proposed_name != plan.menu_name else None
        if plan.continuation and plan.menu_name:
            self.prior_offer = next((v.get("price_scenario",{}).get("proposed_price")
                for v in previous.get("read_views",[]) if v.get("kind")==POS and v.get("scenario_menu")==plan.menu_name),None)
            if self.prior_offer is not None:
                self.prior = next((t["content"] for t in reversed(history) if t["role"]=="user"),"")
        self.inputs={}
        if plan.continuation and plan.menu_name and prior.get("menu_name")==plan.menu_name:
            self.inputs=prior.get("inputs",{})
            if "period_days" not in plan.model_fields_set:
                plan.period_days=prior.get("period_days",plan.period_days)
            if "pos_dimension" not in plan.model_fields_set:
                plan.pos_dimension=prior.get("dimension")
                plan.buckets=prior.get("buckets",[])
        if plan.price_question and (plan.price_question in ("assess","compare")
                                    or prior.get("price_question") != plan.price_question):
            self.prior_offer = None
            self.prior = ""
            self.inputs = {k:v for k,v in self.inputs.items() if k=="unit_cost"}
        # Interpret calendar units only after the planner chose a segment dimension.
        if plan.pos_dimension=="weekday":
            weekdays=bool(re.search("평일|주중",message))
            weekends="주말" in message
            if weekdays!=weekends and not re.search("[월화수목금토일]요일",message):
                plan.buckets=[1,2,3,4,5] if weekdays else [6,7]
        self.observations = {}
        self.unavailable = {}
        self.attempted = set()
        self.revisions = 0
        self.scope = {}
        self.benchmark = None

    def needs_market(self):
        return bool(self.plan.requires_research or self.plan.market_basis != "internal"
                    or self.plan.market_comparison or "external_public_search" in self.plan.evidence_tools)

    def compare_offers(self, sources, today):
        profile = self.observations.get(market_data.PROFILE,{}).get("store") or {}
        facts = self.evaluate()["verified_facts"]
        area = self.scope.get("area")
        quotes = market_data.quotes(sources,area,self.plan.menu_name,today,profile.get("name"))
        self.benchmark = market_data.compare(quotes,area,facts.get("registered_price"),
                                             facts.get("menu_description_by_store",""))

    def observe(self, name, result):
        self.attempted.add(name)
        if isinstance(result, dict) and result.get("status") == "ok":
            self.observations[name] = result
            self.unavailable.pop(name,None)
            if name == MENU and self.store_id and reviews_price(self.plan):
                matches = self.active_product()
                self.catalog = market_data.catalog_reference(self.store_id, matches[0]) if len(matches)==1 else None
        elif name not in self.observations:
            self.unavailable[name]="no_results" if isinstance(result,dict) and result.get("status")=="no_results" else "unavailable"

    def menu_reads(self, allowed):
        allowed = set(allowed) - self.attempted
        if "store_pos_segments" in allowed and (self.plan.pos_dimension or "store_pos_segments" in self.plan.evidence_tools):
            # Use the tool's own default dimension for an unqualified breakdown.
            args = {"period_days": self.plan.period_days, "menu_name":self.plan.menu_name}
            if self.plan.pos_dimension:
                args["dimension"] = self.plan.pos_dimension
            yield "store_pos_segments", args
        if self.plan.menu_name:
            for name, args in ((MENU,{"query":self.plan.menu_name}),(POS,{"period_days":self.plan.period_days})):
                if name in allowed:
                    allowed.remove(name)
                    yield name,args

        # Same schema and authorization as regular reads. Do not infer IDs or private filters.
        for tool in dict.fromkeys(self.plan.evidence_tools):
            if tool not in allowed:
                continue
            if tool in {"store_coupon_totals","store_customer_overview"}:
                yield tool, {}
            elif tool in {POS,"store_visit_comparison","store_refunds",
                "store_operations_report","store_repeat_visits","store_no_show_report",
                "store_review_report","store_recorded_payments","store_booking_comparison"}:
                yield tool, {"period_days":self.plan.period_days}

    def reads(self, allowed):
        required = ([MENU,POS] if self.plan.menu_name else []) + self.plan.evidence_tools
        return list(dict.fromkeys(n for n in required if n in allowed and n not in self.attempted))

    def active_product(self):
        menus = [r for r in self.observations.get(MENU,{}).get("menus",[])
                 if r.get("is_active") and r.get("currency")=="KRW"]
        exact = [r for r in menus if r.get("name")==self.plan.menu_name]
        if exact or not self.plan.menu_name:
            return exact
        # '순대국'으로 물었는데 등록 메뉴가 '한방순대국'처럼 그 이름으로 끝나는 메뉴 하나뿐이면 그 메뉴로 본다.
        # 둘 이상이면 어느 메뉴인지 알 수 없으므로 고르지 않는다.
        name = self.plan.menu_name.replace(" ","")
        endings = [r for r in menus if str(r.get("name") or "").replace(" ","").endswith(name)]
        return endings if len(endings)==1 else []

    def evaluate(self):
        plan = self.plan
        prices = self.active_product()
        pos = self.observations.get(POS,{})
        sales = [r for r in pos.get("popular_menu",[]) if r.get("name")==plan.menu_name and r.get("currency")=="KRW"]
        facts = {"evidence_tools":list(self.observations), "period":pos.get("period"),"unavailable":dict(self.unavailable)}
        aggregates = {}
        for tool, observation in self.observations.items():
            fields = {k:observation[k] for k in ("visit_count","visitor_count","waiting_teams","identified_customers",
                      "returning_customers","issued_count","redeemed_count","active_count","average_wait_minutes",
                      "guest_count","hourly_arrivals","admitted_sample","median_wait_minutes","max_wait_minutes",
                      "over_day_count")
                      if observation.get(k) is not None}
            if tool == "store_pos_tables":
                fields = {"table_count":len(observation.get("tables",[])),
                          "empty_tables":sum(t.get("pos_state")=="empty" for t in observation.get("tables",[])),
                          "basis":"현재 배치 스냅샷 · 실제 입장 보장 아님"}
            if fields:
                aggregates[tool] = {"observed":fields,"period":observation.get("period") or
                                    [observation.get("period_start"),observation.get("period_end")]}
            if tool in {"store_phone_groups", "store_anonymous_visits", "store_pos_segments"}:
                aggregates[tool] = {key: observation[key] for key in (
                    "basis","period","segments","dimension","menu_name","group_count","reservation_count",
                    "visit_count","repeated_groups","party_total") if key in observation}
        facts["aggregates"] = aggregates
        facts["operations"]=metrics.operational_facts(self.observations)
        if not plan.menu_name and pos.get("popular_menu"):
            # Batched reads have no standalone tool output. Keep the report's
            # bounded aggregate without individual orders or customer fields.
            facts["operations"].setdefault(POS, {"period":pos.get("period")})["popular_menu"] = [
                {k:v for k,v in row.items() if k in ("name","currency","quantity","orders",
                    "min_price","max_price","item_amount","item_discount")}
                for row in pos["popular_menu"][:20]]
        if not (plan.menu_name or plan.pos_dimension):
            goal = metrics.payment_goal(self.text, facts["operations"])
            if goal:
                facts["growth_goal"] = goal
        segment=metrics.matched_segment(self.observations.get("store_pos_segments"),plan,pos.get("period"))
        if segment:
            facts["segment"]=segment
        if len(prices)==1:
            facts["registered_price"] = prices[0]["price"]
            if self.catalog:
                facts["catalog_reference"] = self.catalog
            facts["menu_description_by_store"] = (prices[0].get("description") or "")[:180]
        if len(sales)==1:
            facts["pos_units_before_refunds"] = sales[0]["quantity"]
            facts["item_record"]={k:sales[0][k] for k in ("orders","min_price","max_price","item_discount","item_amount") if k in sales[0]}
            facts["item_scope"] = dict(own_menu=plan.menu_name, units=sales[0]["quantity"],
                                       orders=sales[0].get("orders"), period=pos.get("period"),
                                       excludes="매장 전체 주문·고객 수·환불 조정")
        if plan.pos_dimension:
            # A comparison across all buckets is not a single eligible target.
            facts.pop("pos_units_before_refunds",None)
            if "item_record" in facts:
                facts["whole_period_item_record"]=facts.pop("item_record")
            if segment and plan.buckets:
                facts["pos_units_before_refunds"]=segment["units"]

        elif facts.get("item_record"):
            facts["item_comparison"] = item_comparison(facts)

        # Historical assumptions must never replace a newly stated amount.
        def user_value(field, percent=False):
            value = quoted_amount(field,self.text,percent)
            return value if value is not None else quoted_amount(field,self.prior,percent)
        def condition(key, percent=False):
            quote=getattr(plan,key)
            if quote:
                return user_value(quote,percent)
            saved=self.inputs.get(key)
            return number(saved) if saved is not None else None
        new = condition("proposed_price")
        if self.inputs and not plan.proposed_price and not (plan.unit_cost or plan.new_unit_cost or plan.additional_fixed_cost) and re.search(r"\d[,.\d]*\s*(?:천|만|억)?\s*원",self.text):
            # A changed price not mapped to a quoted field cannot silently reuse the old one.
            new=None
        if plan.reset_price:
            new=facts.get("registered_price")
        if new is None and not plan.proposed_price and self.prior_offer and not re.search(r"\d[\d,.]*\s*만?\s*원",self.text):
            new = number(self.prior_offer)
        discount = None if plan.reset_discount else condition("discount",True)
        if discount and not plan.menu_name and not plan.proposed_price and new is None:
            facts["discount_test"] = dict(percent=discount,
                required_multiple=Decimal(100)/(100-discount) if discount < 100 else None,
                basis="할인 적용분의 동일 구성·동일 기준가 가정, 매출 유지 배수. 이익·수요 예측 아님")
        old_cost=condition("unit_cost")
        new_cost=condition("new_unit_cost")
        extra=condition("additional_fixed_cost")
        cost_assumed=old_cost is not None and new_cost is None and not plan.new_unit_cost
        if cost_assumed:
            new_cost=old_cost
        inputs=dict(proposed_price=new,discount=discount,unit_cost=old_cost,
                    new_unit_cost=None if cost_assumed else new_cost,additional_fixed_cost=extra)
        missing = [name for name in plan.evidence_tools if name not in self.observations]
        scenario = None
        change = None
        cost_change = bool(extra or (new_cost is not None and new_cost != old_cost))
        if plan.menu_name:
            for field in ("registered_price","pos_units_before_refunds"):
                if field not in facts:
                    missing.append(field)
            if plan.price_question in ("compare","assess") and not plan.discount:
                new = inputs["proposed_price"] = None
            if "registered_price" in facts and (new is not None or discount is not None) and (not plan.proposed_price or new is not None) and (not plan.discount or discount is not None):
                change = unit_price_effects(facts["registered_price"],new if new is not None else facts["registered_price"],(discount or 0)/Decimal(100))
            # A quoted list price is evidence about the baseline, not a new trial.
            if change and not change["price_delta"] and not cost_change and not discount:
                if not plan.reset_price:
                    change = None
                inputs["proposed_price"] = None
            if change and (change["price_delta"] or cost_change or discount) and "pos_units_before_refunds" in facts:
                q = number(facts["pos_units_before_refunds"])
                if q == q.to_integral_value():
                    scenario = price_scenario(facts["registered_price"],q,new if new is not None else facts["registered_price"],
                        (discount or 0)/Decimal(100),old_cost,new_cost,extra or 0)
        alternatives = []
        for alternative in plan.alternatives:
            if any("".join(row["action"].casefold().split()) == "".join(alternative.action.casefold().split()) for row in alternatives):
                continue
            row = alternative.model_dump(exclude_none=True)
            if "scope" not in alternative.model_fields_set and row["scope"] == "pilot":
                row["implicit_scope"] = True
            if (not (alternative.trial_price or alternative.trial_discount)
                    and re.fullmatch(r"(?:기존|현재|현행)?(?:판매)?(?:가격|단가|조건|가)(?:을|를)?(?:그대로)?유지",
                                     re.sub(r"\s+","",row["action"]))):
                row["scope"]="baseline"
            if row["scope"]=="baseline" and any(a["scope"]=="baseline" for a in alternatives):
                continue
            expense = user_value(alternative.incremental_period_cost)
            unit_margin = user_value(alternative.incremental_unit_margin)
            capital=user_value(alternative.investment)
            if capital and alternative.comparison_period:
                horizon=alternative.target_periods
                if horizon and not re.search(rf"(?<!\d){horizon}\s*(?:개월|년|주|일)",self.text):
                    horizon=None
                row["recovery"]=metrics.recovery(capital,user_value(alternative.periodic_cash),horizon,
                    user_value(alternative.net_gain),user_value(alternative.incremental_unit_margin))
            if row.get("coupon_amount"):
                row["coupon_exposure"]={"cost_per_redemption":row["coupon_amount"],
                    "minimum_payment":row.get("coupon_minimum"),"basis":"제안 정액 조건 · 주문당 1회, 중복 할인 없음"}
            if row.get("coupon_amount") and (alternative.trial_discount or
                    (row.get("coupon_minimum") and row["coupon_minimum"]<row["coupon_amount"])):
                row.pop("coupon_exposure",None)
                row.pop("coupon_amount")
                row.pop("coupon_minimum",None)
            if row.get("coupon_amount") and unit_margin is not None:
                unit_margin -= row["coupon_amount"]
                if unit_margin <= 0:
                    row["blocked"]="쿠폰 적용 주문의 가정 단위 공헌이익이 양수가 아님"
            if expense is not None and unit_margin is not None and unit_margin>0 and alternative.comparison_period:
                row["net_unit_margin"]=unit_margin
                row["incremental_units_to_cover_cost"] = (expense/unit_margin).to_integral_value(rounding=ROUND_CEILING)
                if row.get("coupon_exposure"):
                    row["coupon_exposure"]["new_orders_to_cover_fixed_only"]=row["incremental_units_to_cover_cost"]
                row["cost_basis"] = "사용자가 제시한 추가비용과 단위 공헌이익의 조건부 비교"
            if (alternative.trial_price and not alternative.trial_discount and not cost_change and not expense
                    and "registered_price" in facts and quoted_amount(alternative.trial_price,self.text)==number(facts["registered_price"])):
                row.pop("trial_price",None)
            if plan.menu_name and (change or row.get("trial_price") or alternative.trial_discount) and row["scope"] == "pilot":
                price = quoted_amount(row.get("trial_price"),self.text)
                rate = quoted_amount(alternative.trial_discount,self.text,True)
                if not alternative.trial_price and rate is not None:
                    price=facts.get("registered_price")
                q = number(facts.get("pos_units_before_refunds",0))
                if (price is not None and "registered_price" in facts and "pos_units_before_refunds" in facts
                        and q == q.to_integral_value() and (not alternative.trial_discount or rate is not None)):
                    trial = price_scenario(facts["registered_price"],q,price,(rate or 0)/Decimal(100),
                                           old_cost,new_cost,expense if expense is not None else extra or 0)
                    row["trial_basis"] = {k:trial[k] for k in ("effective_price","required_units",
                        "baseline_revenue","contribution_required_units")}
                    if ((alternative.incremental_period_cost and expense is None)
                            or (expense is None and plan.additional_fixed_cost and extra is None)):
                        row["trial_basis"]["contribution_required_units"]=None
                    row["stop_condition"] = f"같은 기간 실효가 {trial['effective_price']}원에서 판매량 {trial['required_units']}개 미만이면 기준 매출 미달" if trial["required_units"] else "매출 유지 조건 확인 필요"
                else:
                    row["stop_condition"] = "시험 실효가 확정 후 해당 가격의 매출 유지 수량을 다시 계산하고 같은 기간 실적과 비교"
            if row.get("trial_basis") and trial.get("new_unit_contribution") is not None:
                row["trial_basis"]["new_unit_contribution"]=trial["new_unit_contribution"]
            alternatives.append(row)
        public = self.observations.get("external_public_search", {})
        sources = public.get("public_evidence", [])
        if self.needs_market() and not sources and "external_public_search" not in missing:
            missing.append("external_public_search")
        if plan.market_basis=="local_offer" and not self.benchmark:
            missing.append("comparable_local_offers")
        missing.extend("external:" + target for target in public.get("missing_tasks", []))
        # Provide a comparison control only for a single proposed intervention.
        # With multiple options the status-quo check belongs in the analysis.
        if len(alternatives) == 1 and alternatives[0]["scope"] != "baseline" and not plan.price_question:
            candidate = alternatives[0]
            alternatives.append(dict(action="현행 조건 유지", scope="baseline", measure=candidate["measure"],
                cost_or_risk="미실시 시 포기할 가능성이 있는 효과 · " + candidate["benefit_hypothesis"],
                benefit_hypothesis="변경에 따른 위험 회피 · " + candidate["cost_or_risk"],
                stop_condition=candidate["measure"] + " 기준으로 변경안과 재비교"))
        if plan.pos_dimension and not plan.buckets:
            missing.append("target_buckets")
        if scenario:
            scenario["cost_assumption"]="변경 후 단위 원가 동일 가정" if cost_assumed else None
            scenario["baseline_price"]=number(facts["registered_price"])
            if old_cost is None or new_cost is None:
                missing.append("comparable_variable_cost")
            if plan.additional_fixed_cost and extra is None:
                missing.append("additional_fixed_cost")
                scenario["contribution_required_units"]=None
                scenario["incremental_fixed_cost_break_even"]=None
                for row in scenario["scenarios"]:
                    row["incremental_result"]=None
        stages = []
        def step(stage, status, result):
            stages.append({"stage":stage,"status":status,"result":result})
            return result
        conflicts = list(public.get("conflicting_metrics") or [])
        market = step("거시경제학","공개 근거" if sources else "자료 없음",
                      {"conflicts":conflicts,"market_uncertain":bool(conflicts or public.get("missing_tasks")
                           or (self.needs_market() and not sources)),
                       "source_count":len(sources),"local_effect_verified":False,
                       "constraint":"외부 지표를 매장 원가나 수요에 직접 대입하지 않음" if sources else None})
        reference = _comparison(facts, change)
        if reference:
            facts["catalog_comparison"] = reference
        discount_test = facts.get("discount_test")
        demand = step("수요와 공급","관측" if sales or aggregates or reference else "조건부 문턱" if discount_test or facts.get("growth_goal") else "자료 부족",
                      {"units":facts.get("pos_units_before_refunds"),"market_context":market["source_count"],
                       "comparison":reference,
                       "volume_multiple_needed":discount_test["required_multiple"] if discount_test else None,
                       "test_without_growth":market["market_uncertain"] or bool(change or reference or discount_test),
                       "observed_scopes":list(dict.fromkeys((*aggregates, *facts["operations"]))),
                       "capacity_verified":False,"segment":segment and segment["observed_buckets"],
                       "constraint":"관측 판매량은 주문·고객 수 또는 잠재 수요가 아님"})
        options = step("소비자 선택","대안 가설",[
            {"option":a["action"], "control":a["scope"]=="baseline",
             "value_gap":demand["comparison"]["gap_per_unit"] if demand["comparison"] else None,
             "test_units":demand["units"] if demand["test_without_growth"] or a.get("trial_basis") else None,
             "substitution":reviews_price(plan) or bool(discount_test) or (a["scope"]!="baseline" and bool(change or a.get("trial_basis") or self.needs_market()))}
            for a in alternatives])
        choices = [option["option"] for option in options]
        risks = step("행동경제학","검증할 가설",[
            {**option,"hypothesis":a["benefit_hypothesis"],"risk":a["cost_or_risk"],
             "counter_test":("할인으로 늘어난 판매와 정상가 주문 잠식·구매 시점 이동을 분리" if discount_test
                             else "같은 용도에서 추가 지출을 정당화할 구성·재구매 근거" if (option["value_gap"] or 0)>0
                             else "표본 이하라도 제공 가치와 단위 이익을 충족하는지" if option["value_gap"] is not None else None),
             "check":a["stop_condition"] if option["substitution"] else a["measure"]}
            for option,a in zip(options,alternatives,strict=True)])
        tests = []
        # Legacy two-way plans have only a control and the proposal trial.
        paired = not plan.price_question and sorted(r["scope"] for r in alternatives) == ["baseline", "pilot"]
        for risk,row in zip(risks,alternatives,strict=True):
            own_trial = row.get("trial_price") or row.get("trial_discount")
            basis = row.get("trial_basis") if own_trial else scenario if paired and row["scope"]=="pilot" else None
            if risk["control"] or not basis:
                continue
            units = number(risk["test_units"]).normalize() if risk["test_units"] is not None else None
            if units is not None and units==units.to_integral_value():
                units=int(units)
            floor = basis["required_units"]
            tests.append(dict(option=risk["option"], monitor=risk["check"], units=units,
                              effective_price=basis["effective_price"], floor=floor,
                              volume_buffer=units-floor if units is not None and floor is not None else None,
                              contribution_floor=basis["contribution_required_units"],
                              unit_margin=basis.get("new_unit_contribution")))
        # A user scenario is independent of the model's unpriced alternatives.
        if scenario and not any(t["effective_price"] == scenario["effective_price"] for t in tests):
            tests.append(dict(option=None, scope="proposal", units=scenario["baseline_units"],
                              effective_price=scenario["effective_price"], floor=scenario["required_units"],
                              contribution_floor=scenario["contribution_required_units"],
                              unit_margin=scenario.get("new_unit_contribution"),
                              volume_buffer=scenario["baseline_units"]-scenario["required_units"]
                              if scenario["required_units"] is not None else None))
        loss = None
        if (reviews_price(plan) and plan.price_question not in ("lower","compare","assess") and not change
                and not plan.proposed_price and not plan.discount):
            loss = _one_unit_loss(facts, segment)
        status = "조건부 문턱" if tests or discount_test else "등록가 기준 민감도 가정" if loss else "산출 불가"
        threshold = step("가격탄력성",status,
                         {"observed_elasticity":None,"baseline_units":demand["units"],"conditional_tests":tests,
                          "revenue_floor_units":scenario["required_units"] if scenario else None})
        if loss:
            threshold["one_unit_loss"] = loss
        if discount_test:
            threshold["discount_test"] = discount_test
        if (reference and reference["gap_per_unit"] and demand["units"]
                and number(demand["units"]) > 0 and number(facts["registered_price"]) > 0):
            # Reverse stress: volume needed to replace list-price revenue at the
            # reference price, without suggesting it as a target or observing elasticity.
            field, label = catalog_basis(facts["catalog_reference"])
            mid = number(facts["catalog_reference"][field])
            volume = number(demand["units"])
            threshold["reference_stress"] = {
                "basis":f"제공 단위와 구성이 같다고 가정한 표본 {label} 시나리오. 권장가 아님",
                "minimum_units":(volume*number(facts["registered_price"])/mid).to_integral_value(rounding=ROUND_CEILING),
                "price":mid, "baseline_units":volume}
            facts["reference_stress"] = threshold["reference_stress"]
            if status=="산출 불가":
                stages[-1]["status"]="조건부 문턱"
        competitive=bool(self.needs_market() or threshold["conditional_tests"] or reference or discount_test)
        comparable_market = bool(self.benchmark and "own" in self.benchmark and len(self.benchmark["rows"])>=2)
        stress = {t["option"]:t for t in threshold["conditional_tests"]}
        competition=step("게임이론","반응 가설" if competitive else "해당 없음",
             {"alternatives":choices,"competitor_response_verified":False,"observed_offers":self.benchmark,
              "above_sample":[name for name,t in stress.items() if name and comparable_market and t["effective_price"]>self.benchmark["high"]],
              "substitution_test":next((r["counter_test"] for r in risks if r["counter_test"]), None),
              "discount_volume_hurdle":threshold.get("discount_test"),
              "reference_stress":threshold.get("reference_stress"),
              "stress_test":[r["risk"] for r in risks if not r["control"]]})
        margin = step("한계분석","조건부 계산" if scenario or discount_test else "비용 근거 필요",
                      {"revenue_floor_units":threshold["revenue_floor_units"],
                       "contribution_floor_units":scenario["contribution_required_units"] if scenario else None})
        if competition["discount_volume_hurdle"]:
            margin["max_variable_cost_pct_for_positive_margin"] = 100-discount_test["percent"]
        if competition["reference_stress"]:
            test = competition["reference_stress"]
            margin["reference_volume_delta"] = test["minimum_units"] - test["baseline_units"]
            margin["reference_unit_margin"] = test["price"]-old_cost if old_cost is not None else None
        margin["exposure"]=[{"option":r["action"], "recovery":r.get("recovery"),
                              "break_even":r.get("incremental_units_to_cover_cost")} for r in alternatives]
        review = {}
        pilots=[]
        for row in alternatives:
            if row["scope"]!="pilot":
                continue
            test=stress.get(row["action"])
            unit=test["unit_margin"] if test else None
            if row.get("blocked"):
                review[row["action"]]=row["blocked"]
                continue
            if unit is not None and unit<=0:
                row["blocked"]="단위 공헌이익이 양수가 아니므로 비용·가격 재설계 필요"
            elif test and row["action"] in competition["above_sample"] and test["effective_price"] > number(facts["registered_price"]):
                row["blocked"]="표본 상한을 넘는 인상안은 차별 가치와 지불 의사 검증 필요"
            elif (test and test["contribution_floor"] is not None and test["units"] is not None
                  and test["contribution_floor"] > test["units"] and test["volume_buffer"] is not None
                  and test["volume_buffer"]>=0):
                row["blocked"]=(f"판매량 {test['units']}개를 유지해도 매출과 달리 기존 공헌이익 유지에는 "
                                f"{test['contribution_floor']}개가 필요합니다. 추가 수요나 비용 절감 근거를 확인하세요.")
            elif row.get("investment") and not (row.get("recovery") or {}).get("periods_to_recover"):
                row["blocked"]="순현금 유입과 회수 조건 확인 전 투자 보류"
            elif (row.get("recovery") and row["recovery"].get("needed_cash_per_period") is not None
                  and user_value(row.get("periodic_cash")) is not None
                  and user_value(row["periodic_cash"]) < row["recovery"]["needed_cash_per_period"]):
                row["blocked"]="목표 회수 기간을 맞추려면 기간당 순유입 " + str(row["recovery"]["needed_cash_per_period"])+"원 필요"
            else:
                pilots.append(row)
            if row.get("blocked"):
                review[row["action"]]=row["blocked"]
        # Stress the same period and selling unit, without claiming a demand forecast.
        tradeoffs = []
        if None in stress:
            proposal = stress[None]
            buffer = proposal["volume_buffer"]
            floor = proposal["contribution_floor"]
            gap = dict(scope="proposal", test_against=next((r["check"] for r in reversed(risks) if not r["control"]),None),
                       challenge="대체 선택과 이탈 가능성을 가설로 검토",
                       revenue_unit_buffer=buffer,
                       contribution_unit_buffer=proposal["units"]-floor if floor is not None else None)
            if buffer is not None and 0 <= buffer < proposal["units"]:
                gap["lost_units_to_miss_revenue"] = buffer+1
            tradeoffs.append(gap)
        for i, risk in enumerate(risks, 1):
            name = risk["option"]
            test = stress.get(name)
            if risk["control"] or name in review:
                continue
            gap = {"option_index": i, "test_against": risk["check"]}
            if risk["substitution"]:
                gap["challenge"] = "대체 선택과 이탈 가능성을 가설로 검토" if market["market_uncertain"] else "관측 표본과 실제 지불 의사의 차이를 검토"
            if test and test["units"] is not None:
                units = test["units"]
                revenue = test["volume_buffer"]
                floor = test["contribution_floor"]
                margin_buffer = units - floor if floor is not None else None
                gap.update(revenue_unit_buffer=revenue, contribution_unit_buffer=margin_buffer)
                if revenue is not None and margin_buffer is not None:
                    gap["goals_diverge"] = (revenue >= 0) != (margin_buffer >= 0)
                if revenue is not None and revenue >= 0 and risk["substitution"]:
                    gap["lost_units_to_miss_revenue"] = revenue + 1 if revenue < units else None
            if name in competition["above_sample"]:
                gap["above_observed_sample"] = True
            if len(gap) > 2:
                tradeoffs.append(gap)
        margin["reconsidered"]=review
        margin["tradeoffs"]=tradeoffs
        baseline = next((row for row in alternatives if row["scope"]=="baseline"),None)
        comparable = [row for row in pilots if "incremental_units_to_cover_cost" in row]
        # Only compare thresholds when periods and margin per incremental unit agree.
        ranked = len(comparable)==len(pilots)>1 and len({(r["comparison_period"],r["net_unit_margin"]) for r in comparable})==1
        selected = min(comparable,key=lambda r:r["incremental_units_to_cover_cost"]) if ranked else None
        if selected and sum(r["incremental_units_to_cover_cost"]==selected["incremental_units_to_cover_cost"] for r in comparable)>1:
            selected=None
        if selected:
            rationale = "같은 기간과 단위 공헌이익 가정에서 추가비용 회수에 필요한 판매량이 가장 적음"
        elif len(pilots)==1:
            selected = pilots[0]
            rationale = "제안된 제한 시험으로 수요 반응을 측정할 수 있음. 확대 전 비용과 수용력 확인 필요"
        else:
            rationale = "효과와 비용의 공통 비교 기준이 부족해 대안의 경제적 우위는 미확정"
        if not pilots and any(r.get("blocked") for r in alternatives):
            rationale="실행 보류 · "+next(r["blocked"] for r in alternatives if r.get("blocked"))
        elif selected and review:
            rationale += " · 다른 안은 " + next(iter(review.values()))
        guard = None
        if plan.market_basis=="local_offer" and (not self.benchmark or "own" not in self.benchmark
                or len(self.benchmark["rows"])<2):
            guard = "전면 가격 변경을 보류하세요. 같은 지역·시점·단위·구성의 비교 근거가 부족합니다."
        elif self.benchmark and self.benchmark.get("own") is not None and Decimal(str(self.benchmark["own"])) > self.benchmark["high"] and (not change or change["price_delta"]>0):
            guard = "추가 인상은 보류하세요. 등록가가 확인한 표본 상한을 넘어 대체 상품을 선택할 위험이 있습니다."
        elif self.benchmark and change and change["price_delta"]>0 and change["effective_price"] > self.benchmark["high"]:
            guard = "제안한 실효가가 확인한 표본 상한을 넘습니다. 고객이 추가 금액을 지불할 이유를 검증하기 전에는 인상을 보류하세요."
        if guard and not pilots and any(r.get("blocked") for r in alternatives):
            guard += " " + rationale
        if guard and selected and selected.get("trial_basis") and selected["trial_basis"]["effective_price"] <= number(facts["registered_price"]):
            rationale = "인상 없는 별도 대안만 제한적으로 비교할 수 있습니다. " + rationale
            guard = None
        if guard:
            selected = None
            rationale = guard + " 현행 유지와 구성 재설계, 가격 인하의 판매량·공헌이익을 비교하세요."
        experiment = _experiment(selected, baseline["action"] if baseline else None, competition["stress_test"], stress)
        # A comparator is needed even when the model offers no status-quo card.
        # Link effects by option index rather than assigning a preferred direction.
        current = {
            "value_test":competition["substitution_test"],
            "volume_delta_at_reference":margin.get("reference_volume_delta"),
            "margin_at_reference":margin.get("reference_unit_margin"),
            "cost_ceiling_exclusive_pct":margin.get("max_variable_cost_pct_for_positive_margin"),
            "risk_hypothesis": baseline["cost_or_risk"] if baseline else None,
            "forgone_benefits": [
                {"option_index": i, "hypothesis": risk["hypothesis"], "test": risk["check"]}
                for i, risk in enumerate(risks, 1)
                if not risk["control"] and risk["option"] not in review
            ],
        }
        decision = step("기회비용","조건부 판단",{"compare":choices,"status_quo":current,"margin_floor":margin["contribution_floor_units"], "tradeoffs":margin["tradeoffs"],
            "baseline":baseline["action"] if baseline else None,"recommended_trial":selected["action"] if selected else None,
            "reconsidered":margin["reconsidered"], "conflicting_metrics":market["conflicts"],
            "rationale":rationale,"opportunity_costs":[r["opportunity_cost"] for r in alternatives if "opportunity_cost" in r]})
        return {"analysis_goal":plan.goal, "proposal":plan.proposal, "menu_name":plan.menu_name,
            "review_price":reviews_price(plan), "price_question":plan.price_question,
            "one_unit_loss":loss,
            "changed_conditions":plan.changed_conditions,"constraints":plan.constraints,
            "market_comparison_requested":plan.market_comparison,"economic_analysis":stages, "validation":decision,
            "action_plan":experiment, "inputs":inputs, "market_sample":self.benchmark,
            "market_basis":plan.market_basis, "public_scope":self.scope,"guard":guard,
            "scope":dict(period_days=plan.period_days,dimension=plan.pos_dimension,buckets=plan.buckets),
            "external_sources":[r.get("url") for r in sources],
            "verified_facts":facts, "price_change":change,"price_scenario":scenario,"alternatives_as_hypotheses":alternatives,
            "basis":("선택된 현지 시간·요일의 관측 수량만 사용" if plan.pos_dimension else "조회기간 전체 POS 수량 기준. 평일·쿠폰 대상 수량은 별도 확인")+
                    ". 등록가 가정이며 실결제가·환불·순이익·고유 고객 수 미반영. 판매량 변화는 예측이 아님.",
            "elasticity":"비교 가능한 가격변경 전후 수요와 영업조건 미확인. 관측 탄력성 추정 불가.",
            "missing_data":missing, "decision_criteria":[a.measure for a in plan.alternatives],
            "review_conditions":[a["stop_condition"] for a in alternatives if a["scope"]!="baseline"]}


def _experiment(selected, baseline, sensitivity, stress):
    experiment=None
    if selected:
        experiment=dict(trial=selected["action"],measure=selected["measure"],stop=selected["stop_condition"],
            control=baseline or "기존 운영 조건",
            compare=selected.get("comparison_period") or "같은 요일·영업시간과 유사한 영업일 수",
            success=selected["measure"]+" 개선과 추가비용 회수 여부를 함께 확인",
            rollback="중단 기준에 도달하면 이전 조건으로 복귀하고 표본과 동시 변경 요인을 확인",
            risk=selected["cost_or_risk"], sensitivity=sensitivity)
        test=stress.get(selected["action"])
        if test:
            experiment["monitor"]=test["monitor"]
            experiment["volume_buffer"]=test["volume_buffer"]
            if test["contribution_floor"] is not None:
                experiment["success"] += f" · 같은 기간 공헌이익 유지 기준 {test['contribution_floor']}개"
    return experiment


def selectable(outcome):
    """0 means defer. Exclude infeasible options and unconditional rollouts."""
    indices=[0]
    for index,row in enumerate(outcome["alternatives_as_hypotheses"],1):
        if row.get("blocked") or row["scope"]=="rollout":
            continue
        if row["scope"]=="review" and any(row.get(k) for k in ("trial_price","trial_discount","coupon_amount","investment")):
            continue
        # A pilot is a hypothesis. Evidence gaps constrain market claims,
        # not the direction of a reversible test. Never authorize a write here.
        if outcome["guard"] and row.get("implicit_scope") and row["scope"]=="pilot":
            # A default scope alone cannot establish that the plan is reversible.
            basis = row.get("trial_basis") or {}
            own = outcome["verified_facts"].get("registered_price")
            if own is None or basis.get("effective_price") is None or basis["effective_price"] > number(own):
                continue
        if row["scope"] in ("baseline", "review", "pilot"):
            indices.append(index)
    return indices


def show_goal(answer, goal):
    """Keep the verified calculation visible when optional search filtering drops numeric text."""
    if not goal:
        return answer
    amounts = {Decimal(n.replace(",", "")) * (10000 if scale else 1)
               for n, scale in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(만)?\s*원", answer)
               if len(n) < 32}
    if Decimal(goal["target"]) in amounts and Decimal(goal["difference"]) in amounts:
        return answer
    values = [f"{Decimal(goal[k]):,.0f}원" for k in ("baseline", "target", "difference")]
    direction = "추가" if goal["direction"] == "성장" else "감축"
    summary = (f'{goal["label"]} {goal["percent"]}% {goal["direction"]} 목표 · '
               f'{values[0]} → {values[1]} (같은 기간 {values[2]} {direction})')
    lead, _, body = answer.strip().partition("\n")
    return "\n\n".join(filter(None, (lead, summary, body.lstrip())))


def answer_focus(outcome):
    """Describe the narrative task without putting store data in the schema."""
    facts = outcome["verified_facts"]
    parts = [
        "Write in plain Korean for the owner, without English jargon or repeated caveats. "
        "Start with one bold sentence accepting, opposing or "
        "deferring the proposed action and say which direction you recommend now. Checking details "
        "is not a direction. If conditional, give your judgment for the ordinary case and the specific "
        "condition that would change it. Evaluate the cost of keeping current terms too. "
        "Use short paragraphs separated by blank lines. Explain what drives the decision and "
        "give a concrete next action. Do not repeat the card list or internal tool errors."]
    if facts.get("catalog_reference"):
        field, label = catalog_basis(facts["catalog_reference"])
        parts.append(f"Include the catalog {field} ({label}) in won and own_to_{field} in 배 in a separate short "
                     "sentence, even with no external prices. Label the sample and the matching level. "
                     "Use the gap to explain the buyer's alternatives and what it means for the proposal. "
                     "State the comparability caveat once. Do not make verifying the portion your conclusion.")
        if facts["catalog_reference"]["test_stores"]:
            parts.append("Explicitly label it 가상 표본. Do not call it a market quote.")
    if outcome.get("price_scenario"):
        parts.append("Use the proposed effective price and minimum sales to maintain revenue.")
    elif facts.get("discount_test"):
        parts.append("Use the volume hurdle for discounted sales and check margin feasibility.")
    elif facts.get("reference_stress"):
        parts.append("Weigh the required volume at the reference price against actual sales before suggesting a price cut.")
    return " ".join(parts)


def metric_mentions(text, facts):
    """Persist unit-aware presence flags only. Presence does not imply agreement."""
    facts=facts or {}
    sample=facts.get("catalog_reference") or {}
    field, _ = catalog_basis(sample)
    metrics={field:(sample.get(field),"원"),"multiple":(sample.get("own_to_"+field),"배"),
             "reference_units":((facts.get("reference_stress") or {}).get("minimum_units"),"개"),
             "proposal_units":((facts.get("price_scenario") or {}).get("required_units"),"개"),
             "discount_multiple":((facts.get("discount_test") or {}).get("required_multiple"),"배")}
    observed={(Decimal(n.replace(",",""))*(10000 if scale else 1),unit)
              for n,scale,unit in re.findall(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(만)?\s*(원|배|개)",text)}
    return [key for key,(value,unit) in metrics.items() if value is not None and (Decimal(str(value)),unit) in observed]


def owner_options(view):
    """Display order for numbered follow-ups and reports. Keep plan indices immutable."""
    rows = view.get("options", [])
    selected = view.get("selected_index")
    if selected is None and view.get("recommendation"):
        selected = next((i for i, row in enumerate(rows, 1)
                         if row.get("action") == view["recommendation"] and not row.get("blocked")), 0)
    ordered = [(i == selected and not row.get("blocked"), row) for i, row in enumerate(rows, 1)]
    return sorted(ordered, key=lambda pair: not pair[0])


def restore_catalog_metrics(answer, original, facts):
    """Recover dropped internal measurements from the card, never unfiltered model prose."""
    sample = facts.get("catalog_reference")
    field, label = catalog_basis(sample)
    if not sample or not answer.strip() or not sample.get(field) or not sample.get("stores"):
        return answer
    visible = set(metric_mentions(answer, facts))
    lost = set(metric_mentions(original, facts)) - visible
    if not lost.intersection({field, "multiple", "reference_units"}) and (
            visible or sample.get("source") != "eatlog_public_listings"):
        return answer
    def fmt(value):
        raw = format(Decimal(str(value)), ",f")
        return raw.rstrip("0").rstrip(".") if "." in raw else raw
    lines = []
    if not {field, "multiple"} <= visible and sample.get("own_to_"+field) is not None:
        kind = {"similar_name":"이름이 비슷한 메뉴", "same_name":"같은 이름의 메뉴",
                "same_spec":"등록 조건이 같은 메뉴"}.get(sample.get("match"), "메뉴")
        source = "가상 표본" if sample.get("test_stores") else "등록가 표본"
        lines.append(f"{kind}를 파는 {sample['stores']}곳의 {source} {label}은 "
                     f"{fmt(sample[field])}원이고, 우리 등록가는 그 {fmt(sample['own_to_'+field])}배입니다.")
    stress = facts.get("reference_stress")
    if stress and "reference_units" in lost and not facts.get("price_scenario"):
        lines.append(f"같은 구성으로 표본 {label}에 팔 경우 기존 {fmt(stress['baseline_units'])}개와 같은 "
                     f"매출을 내려면 최소 {fmt(stress['minimum_units'])}개가 필요합니다.")
    if not lines:
        return answer
    lead, _, rest = answer.partition("\n")
    return "\n\n".join(filter(None, (lead, " ".join(lines), rest.lstrip())))


def reasoning_input(outcome):
    """Expose constraints and calculations, not the legacy adapter's preferred action."""
    state={k:v for k,v in outcome.items() if k not in ("action_plan","validation","economic_analysis")}
    validation=outcome["validation"]
    state["validation"]={k:validation[k] for k in ("reconsidered","conflicting_metrics","margin_floor","baseline")}
    state["selectable_options"]=selectable(outcome)
    state["guard"]=bool(outcome["guard"])
    stages=[]
    for row in outcome["economic_analysis"]:
        stage,status,result=row["stage"],row["status"],row["result"]
        if stage=="기회비용":
            result={k:result[k] for k in ("status_quo","opportunity_costs","tradeoffs") if k in result}
        elif stage=="게임이론":
            result={k:result[k] for k in ("above_sample","substitution_test","discount_volume_hurdle") if result.get(k)}
        elif stage=="한계분석":
            result={k:result[k] for k in ("revenue_floor_units","contribution_floor_units","max_variable_cost_pct_for_positive_margin",
                                         "reference_volume_delta","reference_unit_margin","exposure") if k in result}
        elif stage=="행동경제학":
            result=[{"option":r["option"],"check":r["check"],"risk_hypothesis":r["risk"],"counter_test":r["counter_test"]} for r in result if r["substitution"] or (not r["control"] and r["check"])]
        elif stage=="소비자 선택":
            result=[{k:r[k] for k in ("option","control","test_units","value_gap")} for r in result if r["substitution"]]
        relevant = status not in ("해당 없음","자료 없음","자료 부족","산출 불가") and bool(result)
        if stage == "거시경제학" and result["market_uncertain"]:
            relevant = True
        stages.append(dict(stage=stage,status=status,**({"result":result} if relevant else {})))
    for key in ("decision_criteria", "review_conditions"):
        state.pop(key, None)
    if not (state.get("review_price") or state.get("price_change") or state.get("price_scenario")):
        state.pop("elasticity", None)
        state.pop("basis", None)
    state.pop("one_unit_loss",None)  # already in the sensitivity stage
    scenario = state.get("price_scenario")
    if scenario and scenario.get("required_units") is not None:
        # Preserve full observations for reporting. Send the break point, its
        # downside and the unchanged-volume comparison for final reasoning.
        floor = scenario["required_units"]
        levels = {floor, floor-1, scenario["baseline_units"], scenario["contribution_required_units"]}
        state["price_scenario"] = {**scenario, "scenarios": [
            row for row in scenario["scenarios"] if row["units"] in levels]}
    state["economic_analysis"]=stages
    return state


REVIEW_FIELDS = ("action","benefit_hypothesis","cost_or_risk","measure","stop_condition","opportunity_cost")


def add_review(outcome, revision, answer, boundary):
    """A post-evidence redesign is a hypothesis, never an executable or a price quote."""
    if not isinstance(revision,dict) or set(revision)!=set(REVIEW_FIELDS):
        return 0
    if not all(isinstance(v,str) and 1<=len(v.strip())<=160 and not re.search(
            r"\d|[%％]|https?://|인물_|승인|실행 완료|발급 완료|변경 완료|[\r\n]",v) for v in revision.values()):
        return 0
    if revision["action"] not in answer or boundary.display(revision)!=revision:
        return 0
    options=outcome["alternatives_as_hypotheses"]
    if any("".join(r["action"].split())=="".join(revision["action"].split()) for r in options):
        return 0
    options.append(dict(revision,scope="review"))
    return len(options)


def match_step(outcome,index,step):
    """Bind the model's semantic choice to an eligible card, never guess between candidates."""
    allowed=selectable(outcome)
    if type(index) is not int or index not in allowed or not index or step=="defer":
        return index if step!="defer" else 0
    rows=outcome["alternatives_as_hypotheses"]
    matches=[i for i in allowed if i and rows[i-1]["scope"]==step]
    if index in matches:
        return index
    return matches[0] if len(matches)==1 else 0


def resolve_choice(outcome, index, rationale):
    """Record the validated model choice without transferring another option's trial."""
    if type(index) is not int or index not in selectable(outcome):
        raise ValueError("Ineligible decision option")
    row=outcome["alternatives_as_hypotheses"][index-1] if index else None
    validation=outcome["validation"]
    validation.update(selected_index=index, recommended_trial=row["action"] if row else None,
                      rationale=rationale)
    stages={r["stage"]:r["result"] for r in outcome["economic_analysis"]}
    stress={t["option"]:t for t in stages["가격탄력성"]["conditional_tests"]}
    outcome["action_plan"]=_experiment(row if row and row["scope"]=="pilot" else None,
        validation["baseline"], stages["게임이론"]["stress_test"], stress)


def verdict(answer, outcome, failed):
    """Preserve independently verified conditions when synthesis loses external claims."""
    lines = []
    guard = outcome["guard"]
    sample = outcome["market_sample"]
    review=outcome["validation"]
    if review.get("reconsidered") and not guard and not sample:
        lines.append(review["rationale"])
    if review.get("conflicting_metrics"):
        lines.append("서로 다른 수치가 보고된 외부 지표는 판단에서 제외하고 동일 기준의 원자료를 확인하세요.")
    if guard:
        lines.append(outcome["validation"]["rationale"])
        price = outcome["verified_facts"].get("registered_price")
        if price is not None:
            lines.append(f"현재 등록가는 {Decimal(str(price)):,}원입니다. 실제 결제 단가와 고객의 지불 의사는 별도로 확인해야 합니다.")
    if sample:
        rows = sample["rows"]
        if not guard:
            lines.append(outcome["validation"]["rationale"])
        lines.append(f"{sample['area']} {rows[0]['month']} 공개 가격 {len(rows)}곳의 중앙값은 {sample['median']:,}원입니다. "
                     "지역 전체 시세나 도보권 경쟁 관계를 뜻하지 않습니다.")
    if failed and not guard and "external_public_search" in outcome["missing_data"]:
        lines.append("전면 실행은 보류하세요. 시장 반응과 추가비용 회수 가능성이 확인되지 않았습니다.")
        trial=outcome.get("action_plan")
        if trial:
            index=next(i for i,r in enumerate(outcome["alternatives_as_hypotheses"],1) if r["action"]==trial["trial"])
            lines.append(f"{index}안을 현행과 같은 요일·시간대에 한정해 비교하세요. 수요 증가 시 처리 능력과 추가비용을 함께 확인하세요.")
        else:
            lines.append("다른 대안을 검토할 때는 처리 능력과 추가비용 회수 조건을 먼저 확인하세요.")
    if guard:
        lines.append("검증할 가설은 조건 변경으로 기존 고객이 다른 상품으로 이동할 수 있다는 점입니다. "
                     "같은 기간의 판매량과 추가비용을 비교하고, 현행보다 공헌이익이 줄면 변경안을 철회하세요.")
    return "\n".join(lines+[answer]) if lines else answer


def align_trial(answer, outcome):
    """A rollout threshold cannot justify stopping a different pilot."""
    trial = outcome.get("action_plan")
    if not trial or not outcome.get("price_change"):
        return answer
    parts = re.split(r"(?<=[.!?])\s+|\n",answer)
    for i,part in enumerate(parts):
        if trial["stop"] in part:
            continue
        if (re.search(r"\d+\s*(?:개|그릇|건|인분)",part)
                and re.search("중단|철회|재검토|원복|되돌|복귀",part)):
            if not any(token in part for token in ("가능성","위험")):
                parts[i] = "시험 운영 검토 기준 · " + trial["stop"]
    return "\n".join(dict.fromkeys(parts)) if any(v.startswith("시험 운영 검토 기준 · ") for v in parts) else answer

def choice_view(outcome):
    """Bounded, public portion of a proposal, independent of selected READ cards."""
    options=[]
    for row in outcome["alternatives_as_hypotheses"]:
        options.append({key:row[key] for key in (
            "action","scope","benefit_hypothesis","measure","cost_or_risk","stop_condition","blocked",
            "coupon_amount","coupon_minimum","trial_discount","trial_basis","recovery",
            "opportunity_cost","incremental_units_to_cover_cost","comparison_period"
        ) if key in row})
    sample=outcome.get("market_sample")
    if sample:
        sample={**sample,"rows":[{k:v for k,v in row.items() if k!="url"} for row in sample["rows"]]}
    return dict(kind="decision_options", options=options, market_sample=sample,
                growth_goal=outcome["verified_facts"].get("growth_goal"),
                registered_price=outcome["verified_facts"].get("registered_price"),
                item_scope=outcome["verified_facts"].get("item_scope"),
                catalog_reference=outcome["verified_facts"].get("catalog_reference"),
                discount_test=outcome["verified_facts"].get("discount_test"),
                reference_stress=outcome["verified_facts"].get("reference_stress"),
                recommendation=outcome["validation"]["recommended_trial"],
                selected_index=outcome["validation"].get("selected_index"),
                reason=outcome["validation"]["rationale"], experiment=outcome["action_plan"],
                scenario=outcome["price_scenario"], price_change=outcome["price_change"],
                menu=outcome["menu_name"], basis=outcome["basis"],period=outcome["verified_facts"]["period"],
                scope=outcome["scope"], goal=outcome["analysis_goal"])


def check_baseline(answer, outcome):
    """Explain the risk behind a guarded hold without changing the selected action."""
    validation = outcome["validation"]
    index = validation.get("selected_index")
    if (index is None or not outcome["guard"] or outcome["market_basis"] != "local_offer"
            or (index == 0 and "유지" not in validation["rationale"])
            or (index and outcome["alternatives_as_hypotheses"][index-1]["scope"] != "baseline")
            or not outcome["verified_facts"].get("registered_price")):
        return answer
    change = outcome.get("price_change")
    if change and change["price_delta"] <= 0:
        return answer
    text = validation["rationale"] + " " + answer
    if re.search(r"대체|지불 의사|지불할|다른 (?:메뉴|상품|선택)|가격 대비|추가 가치", text):
        return answer
    if not (change or re.search(r"인상|올리|올릴|높이", outcome["proposal"] + " " + outcome["analysis_goal"])):
        return answer
    return (
        "고객이 체감할 가치가 그대로라면 추가 인상에 반대합니다. "
        "같은 예산으로 다른 메뉴를 선택할 수 있어 재구매가 줄 수 있습니다. "
        "현행가는 비교 기준일 뿐 적정가로 검증된 것은 아닙니다.\n\n"
        + answer.strip() +
        "\n\n기본 구성과 차별화한 별도 구성의 구매율을 비교하고, 각 구성의 판매량에 "
        "단위당 판매가에서 변동비를 뺀 금액을 곱해 총공헌이익을 비교하세요.")


def ensure_price_basis(answer,price):
    """Retain verified list price when the sentence containing it failed grounding."""
    price=number(price)
    amounts=re.finditer(r"[\d,]+(?:\.\d+)?\s*(?:만|천)?\s*원",answer)
    if any(quoted_amount(m[0],m[0])==price for m in amounts):
        return answer
    amount=format(price,",f")
    if "." in amount:
        amount=amount.rstrip("0").rstrip(".")
    return answer.rstrip()+f"\n\n판단 기준은 메뉴 등록가 {amount}원입니다. 실제 결제 단가와는 다를 수 있습니다."


def supplement(answer, outcome):
    """Ensure essential thresholds survive incomplete synthesis, without changing a trial's scope."""
    s=outcome["price_scenario"]
    if not s:
        loss = outcome.get("one_unit_loss")
        if loss and not answer.strip():
            answer = answer.rstrip() + (
                f"\n\n등록가로 {loss['units']:,}개를 팔았다고 가정하면 매출은 {loss['list_revenue']:,f}원입니다. "
                f"같은 기간에 {loss['remaining']:,}개만 팔리면 개당 최소 {loss['minimum_krw']:,f}원을 받아야 "
                "같은 매출이 됩니다. 권장 가격이나 이익 예측은 아닙니다.")
        if outcome["scope"]["dimension"] and outcome["price_change"] and "pos_units_before_refunds" in outcome["missing_data"]:
            return answer.rstrip()+"\n\n선택 구간의 기준 판매량이 확인되지 않아 전체 기간 수량을 적용하지 않았습니다. 해당 구간의 실제 판매량으로 유지 조건을 확인하세요."
        return answer
    def fmt(v):
        return format(v.to_integral_value() if v==v.to_integral_value() else v,",f")
    extra=[]
    floor=s["required_units"]
    if floor and s["baseline_revenue"]>0:
        below=next((row for row in s["scenarios"] if row["units"]==floor-1),None)
        mentioned={quoted_amount(m[0],answer) for m in re.finditer(r"[0-9][0-9,.]*\s*(?:억|천만|백만|십만|만|천|백)?\s*원",answer)}
        units={int(v.replace(",","")) for v in re.findall(r"(\d+(?:,\d{3})*)\s*(?:개|그릇|인분)",answer)}
        if below and not (floor in units and s["effective_price"] in mentioned):
            extra.append(f"등록가 기준 가정 매출 {fmt(s['baseline_revenue'])}원을 유지하려면 실효가 {fmt(s['effective_price'])}원에서 최소 {fmt(floor)}개가 필요합니다. "
                         f"{fmt(floor-1)}개라면 {fmt(below['revenue'])}원입니다. 실제 수요나 순이익 예측은 아닙니다.")
    if s["new_unit_contribution"] is not None and s["new_unit_contribution"]<=0:
        extra.append("판매 한 단위로 변동비를 초과해 남는 금액이 없어 확대를 보류하세요.")
    if s["cost_assumption"] and "동일" not in answer:
        extra.append("변경 후에도 단위 변동비가 같다고 가정했습니다.")
    if extra:
        return answer.rstrip()+"\n\n"+" ".join(extra)
    return answer
