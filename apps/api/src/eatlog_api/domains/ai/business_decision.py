"""Read-only planning and Decimal scenario math for store management decisions."""

from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .economic_analysis import number, quoted_quantity
from . import report_fields
from . import decision_metrics as metrics
from . import market_comparison as market_data
from .research_evidence import catalog_basis
from pydantic import model_validator, ValidationError, ValidationInfo

TOOL = "evaluate_business_decision"
POS = "store_pos_report"
MENU = "store_menu_settings"
FINANCIAL_TERMS = ("trial_price", "trial_discount", "coupon_amount", "investment")
Text = Annotated[str, Field(min_length=1, max_length=160)]


Mechanism = Literal["price", "volume", "mix", "retention", "capacity", "cost", "differentiation", "other"]


class Alternative(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(min_length=1)
    mechanism: Mechanism | None = Field(None, description="Optional main economic lever for independent critique")
    substitution: bool | None = Field(None, description="Is switching to alternatives relevant to this option? Omit if unknown.")
    benefit_hypothesis: str = Field(min_length=1)
    cost_or_risk: str = Field(min_length=1)
    measure: str = Field(min_length=1)
    stop_condition: str = Field(min_length=1)
    incremental_period_cost: Text | None = Field(default=None, description="Exact user quote for incremental fixed expense during the stated period")
    incremental_unit_margin: Text | None = Field(default=None, description="Exact user quote for incremental contribution per unit before proposed coupon. Omit if coupon basis is unknown.")
    comparison_period: Text | None = None
    scope: Literal["baseline","pilot","rollout","review"] = Field(default="pilot",
        description="Use baseline for unchanged terms only, review for non-executing diagnosis, customer value checks or redesign before any price change. No implementation or quote assumed.")
    opportunity_cost: str | None = None
    trial_price: Text | None = Field(default=None,description="Exact user quote for this option only")
    trial_discount: Text | None = None
    investment: Text | None = Field(None,description="Exact user quote, initial outlay in KRW")
    periodic_cash: Text | None = Field(None,description="Quoted net cash inflow per comparison period after operating expenses")
    net_gain: Text | None = Field(None,description="Quoted net investment profit over stated horizon")
    target_periods: int | None = Field(None,ge=1,le=1200)
    coupon_amount: int | None = Field(None,gt=0,le=2147483647,description="Suggested fixed KRW coupon only, never convert a percentage")
    coupon_minimum: int | None = Field(None,gt=0,le=2147483647)


Lens = Literal["거시경제학","수요와 공급","소비자 선택","행동경제학","가격탄력성","게임이론","한계분석","기회비용"]


# A short provisional recommendation, not a transcript or free-form model text.
# Only these codes and validated option indices can cross the specialist boundary.
APPRAISAL = {
    "offer_type": ("single_meal","bundle","premium_service","retail_item","service","other","unknown","not_applicable"),
    "current_terms": ("supported","questionable","unjustified","uncertain"),
    "proposal": ("support","oppose","conditional","uncertain"),
    "direction": ("retain","raise","lower","redesign","combine","replace","pilot","withdraw","other","defer"),
    "driver": ("substitution","value_gap","margin","capacity","demand","cash_flow","retention","other","unknown"),
    "reversal_test": ("unit_equivalence","distinct_value","cost","demand_response","capacity","payback","other","unknown"),
}


def appraisal_schema(outcome):
    props = {k:{"type":"string","enum":list(values)} for k,values in APPRAISAL.items()}
    if outcome["alternatives_as_hypotheses"]:
        props["option"] = {"type":"integer","enum":selectable(outcome)}
    else:
        # Strict output needs nullable optional inputs. Only user quotes feed financial math.
        row = Alternative.model_json_schema()
        for spec in row["properties"].values():
            spec.pop("default", None)
            spec.pop("title", None)
        row["required"] = list(row["properties"])
        props["alternatives"] = {"type":"array","items":row,
            "description":"Distinct Korean hypotheses after analysis. Null for absent inputs. Financial inputs must be exact user quotes."}
        props["option"] = {"type":"integer","minimum":0,"description":"1-based provisional preference, 0 if undecided"}
    return {"format":{"type":"json_schema","name":"initial_appraisal","strict":True,
            "schema":{"type":"object","additionalProperties":False,"properties":props,"required":list(props)}}}


def validated_appraisal(value, outcome):
    if (not isinstance(value,dict) or set(value)!=set(APPRAISAL)|{"option"}
            or not valid_choice(outcome, value["option"])
            or any(value[k] not in codes for k,codes in APPRAISAL.items())):
        return None
    return value


class EvidencePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: Text
    proposal: Text
    economic_focus: list[Lens] = Field(default_factory=list, max_length=8,
        description="Prioritize relevant lenses. Choose evidence_tools to test them. Revise after reads.")
    changed_conditions: list[Text] = Field(default_factory=list,max_length=4)
    constraints: list[Text] = Field(default_factory=list,max_length=4)
    market_comparison: Text | None = None
    market_basis: Literal["internal","local_offer","industry","investment","demand"] = Field(
        default="internal", description="Choose the outside evidence needed to test feasibility even without explicit search. Use local_offer only when local comparisons matter, internal for self-contained calculations.")
    requires_research: bool = Field(default=False,description="True if public evidence would materially affect the decision or was requested")
    evidence_tools: list[Text] = Field(default_factory=list, max_length=4,
        description="Exact available aggregate READ function names only. Never put investigation goals, arguments or prose here.")
    menu_name: Text | None = None
    sales_growth: Text | None = Field(default=None, description="Exact percentage quoted by the user for a desired revenue increase only. Not price, discount or observed change. Set menu_name only for a product goal; use dimension and buckets for a selected time window.")
    price_question: Literal["raise","lower","compare","assess"] | None = Field(default=None,
        description="Meaning of a menu valuation request, including implicit follow-ups. Omit for factual lookups and unrelated decisions.")
    proposed_price: Text | None = Field(default=None, description="Exact quoted NEW amount with 원 or 만원 from user. Never copy the current price as a proposal.")
    discount: Text | None = Field(default=None, description="Exact proposed discount percentage quoted by user. Exclude historical, rejected and growth rates.")
    unit_cost: Text | None = Field(default=None, description="Exact user-stated per-unit variable cost including currency")
    new_unit_cost: Text | None = None
    additional_fixed_cost: Text | None = None
    pos_dimension: Literal["hour","weekday"] | None = Field(default=None, description="Use local POS order segments for time-of-day or day-of-week decisions. Never substitute total-period sales for the segment.")
    period_days: Literal[7,15,30] = 30
    start_date: date | None = Field(default=None, description="Store-local inclusive calendar range, paired with end_date. Overrides rolling period_days.")
    end_date: date | None = None
    continuation: bool = False
    reuse_inputs: list[Literal["proposed_price","discount","unit_cost","new_unit_cost","additional_fixed_cost"]] = Field(
        default_factory=list, max_length=5, description="Only previously confirmed conditions the user wants to keep for the same product. Omit changed or withdrawn assumptions.")
    buckets: list[int] = Field(default_factory=list,max_length=24,description="Choose local hours 0..23 or ISO weekdays 1..7 from the request. Weekdays 1..5, weekend 6..7. State assumed meal hours. Empty for all.")
    reset_price: bool = False
    reset_discount: bool = False

    @model_validator(mode="after")
    def check_buckets(self):
        if (self.start_date is None) != (self.end_date is None) or (
            self.start_date and not 0 <= (self.end_date - self.start_date).days < 91
        ):
            raise ValueError("Use two ordered calendar dates within 91 days")
        allowed = {"weekday":range(1,8),"hour":range(24)}.get(self.pos_dimension,())
        if any(k not in allowed for k in self.buckets):
            raise ValueError("Invalid POS dimension")
        return self


class DecisionPlan(EvidencePlan):
    # Also decode earlier planning records. New tool requests expose EvidencePlan only.
    alternatives: list[Alternative] = Field(default_factory=list)


DESCRIPTION = ("Plan a read-only management decision whenever the user asks whether a change makes sense, "
    "weighs options, challenges earlier advice, or seeks an operating strategy. Infer the goal "
    "and necessary aggregate READs from meaning and recent conversation. Use even for unfamiliar business decisions. "
    "For price opinions, comparisons or changes, evaluate the existing offer first. Include the exact product, "
    "price_question and only genuinely proposed changes; exclude hypothetical cost estimates. "
    "Collect conditions only. Do not propose or rank strategies before evidence. Skip simple facts and actual writes. "
    "Do not emit personal identifiers. For past proposals set continuation only for an explicit follow-up.")


# 기본 식사 시간대(매장 현지 시각, 시작 시각 기준). 매장별 영업시간 반영은 결정 목록에서 정한다.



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
        "Compare change and status_quo against the same goal, including the cost of waiting. "
        "If either premise is weak, challenge it and consider reversal or redesign. "
        "Rejecting one does not validate the other. Treat missing data as unknown. "
        "A prerequisite reports a numerical limitation. Explain the tradeoff if recommending that option, "
        "but never present it as meeting that constraint. Separate observation, assumption and inference.",
    ]
    if plan.menu_name or plan.pos_dimension:
        rules.append("Orders, units and guests differ. item_comparison is item amount per unit vs per order, "
                     "before order benefits and refunds. A price match does not prove payment or willingness to pay.")
    if reviews_price(plan):
        rules.append("Judge current value from the buyer's alternatives and what the offer includes. A marketing label "
                     "does not establish extra value. Assess product comparability by meaning and use, separately from "
                     "verified portion equality. Name differences alone neither invalidate nor establish a comparison. "
                     "Judge the direction of a price change separately from the exact target. A volume hurdle at a "
                     "reference price tests only that scenario. Weigh intermediate changes and a different offering. "
                     "Recommend a trial only with a positive economic rationale for that direction.")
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


# Currency syntax is an evidence hint, not a classification of the user's intent.
_WON = re.compile(r"(?<![\d.,+\-])(?:\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.\d{1,4})?\s*(?:억|천만|백만|십만|만|천|백)?\s*원")


def won_quotes(text):
    return tuple(m.group() for m in _WON.finditer(text))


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
    floor = result["contribution_required_units"]
    if volumes is None and floor is not None:
        scenarios.update((floor, max(0, floor-1)))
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
    return quoted_quantity(text, quote, "%" if percent else "원")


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
    return prior


def _comparison(facts, change):
    sample = facts.get("catalog_reference")
    field, _ = catalog_basis(sample)
    if not sample or not sample.get(field):
        return None
    midpoint = number(sample[field])
    own = number(facts["registered_price"])
    return dict(source="catalog_reference", virtual=bool(sample["test_stores"]),
                **{"own_to_"+field:sample["own_to_"+field]},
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
        self.sales_rate = quoted_amount(plan.sales_growth, message, percent=True)
        self.prior_offer = None
        previous = trusted_history[-1] if trusted_history and trusted_history[-1].get("role")=="assistant" else {}
        proposed_name = plan.menu_name
        prior = _bind_conditions(plan, message, previous)
        self.replaced_peer = proposed_name if proposed_name != plan.menu_name else None
        if plan.continuation and plan.menu_name and "proposed_price" in plan.reuse_inputs:
            self.prior_offer = next((v.get("price_scenario",{}).get("proposed_price")
                for v in previous.get("read_views",[]) if v.get("kind")==POS and v.get("scenario_menu")==plan.menu_name),None)
        self.inputs={}
        if plan.continuation and plan.menu_name and prior.get("menu_name")==plan.menu_name:
            self.inputs={k:v for k,v in (prior.get("inputs") or {}).items() if k in plan.reuse_inputs}
            if "period_days" not in plan.model_fields_set:
                plan.period_days=prior.get("period_days",plan.period_days)
            if "pos_dimension" not in plan.model_fields_set:
                plan.pos_dimension=prior.get("dimension")
                plan.buckets=prior.get("buckets",[])
        if plan.price_question and (plan.price_question in ("assess","compare")
                                    or prior.get("price_question") != plan.price_question):
            self.prior_offer = None
            self.inputs = {k:v for k,v in self.inputs.items() if k=="unit_cost"}
        self.observations = {}
        self.unavailable = {}
        self.attempted = set()
        self.revisions = 0
        self.scope = {}
        self.benchmark = None

    def needs_market(self):
        if "external_public_search" in self.plan.evidence_tools:
            return True
        if "requires_research" in self.plan.model_fields_set:
            return self.plan.requires_research
        # A model-selected market lens signals uncertainty, not authority to call a provider.
        return bool(self.plan.market_basis != "internal" or self.plan.market_comparison)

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
            quantitative = reviews_price(self.plan) or self.sales_rate or self.plan.discount
            for name, args in ((MENU,{"query":self.plan.menu_name}),(POS,{"period_days":self.plan.period_days})):
                if name in allowed and (quantitative or name in self.plan.evidence_tools):
                    allowed.remove(name)
                    yield name,args

        # Same schema and authorization as regular reads. Do not infer IDs or private filters.
        required = []
        if self.sales_rate and not (self.plan.menu_name or self.plan.pos_dimension):
            required = ["store_recorded_payments", POS]
        for tool in dict.fromkeys([*required, *self.plan.evidence_tools]):
            if tool not in allowed:
                continue
            if tool in {"store_coupon_totals","store_customer_overview"}:
                yield tool, {}
            elif tool in {POS,"store_visit_comparison","store_refunds",
                "store_operations_report","store_repeat_visits","store_no_show_report",
                "store_review_report","store_recorded_payments","store_booking_comparison"}:
                yield tool, {"period_days":self.plan.period_days}

    def reads(self, allowed):
        return list(dict.fromkeys(n for n in self.plan.evidence_tools if n in allowed and n not in self.attempted))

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
            goal = metrics.payment_goal(self.text, facts["operations"], self.sales_rate)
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
        sales_target = metrics.sales_goal(self.text, facts, plan, self.sales_rate)
        if sales_target:
            facts["sales_goal"] = sales_target

        # Historical assumptions must never replace a newly stated amount.
        def user_value(quote):
            return quoted_amount(quote, self.text)

        def condition(key, percent=False):
            quote = getattr(plan, key)
            if not quote:
                saved = self.inputs.get(key)
                return number(saved) if saved is not None else None
            value = quoted_amount(quote, self.text, percent)
            if value is None and not percent:
                # Equivalent currency spellings are accepted only for the same amount.
                amount = quoted_amount(quote, quote)
                if amount in {quoted_amount(q, q) for q in amounts}:
                    return amount
            return value

        amounts = won_quotes(self.text)
        new = condition("proposed_price")
        if amounts and not any((plan.proposed_price,plan.unit_cost,plan.new_unit_cost,plan.additional_fixed_cost)):
            new = None
        if plan.reset_price:
            new=facts.get("registered_price")
        if new is None and not plan.proposed_price and not plan.reset_price and self.prior_offer and not amounts:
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
            if plan.price_question in ("compare","assess") and not plan.discount and not (plan.proposed_price and amounts):
                new = inputs["proposed_price"] = None
            if plan.proposed_price and new is None and not plan.reset_price:
                missing.append("unverified_proposed_price")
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
        comparable_market = bool(self.benchmark and self.benchmark.get("own") is not None and len(self.benchmark["rows"])>=2)
        guard = None
        if plan.market_basis == "local_offer" and not comparable_market:
            guard = "insufficient_comparable_offers"
        elif comparable_market and (not change or change["price_delta"] > 0):
            if number(self.benchmark["own"]) > self.benchmark["high"]:
                guard = "registered_above_sample"
            elif change and change["effective_price"] > self.benchmark["high"]:
                guard = "proposal_above_sample"
        alternatives = []
        for alternative in plan.alternatives:
            if any("".join(row["action"].casefold().split()) == "".join(alternative.action.casefold().split()) for row in alternatives):
                continue
            row = alternative.model_dump(exclude_none=True)
            if "scope" not in alternative.model_fields_set and row["scope"] == "pilot":
                # Legacy plans may lack scope. Unknown peer prices cannot decide
                # the scope of an internal proposal or make it disappear.
                if not change and not any(row.get(k) for k in FINANCIAL_TERMS):
                    row["scope"] = "review"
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
                    row["prerequisite"]="쿠폰 적용 주문의 가정 단위 공헌이익이 양수가 아님"
            if expense is not None and unit_margin is not None and unit_margin>0 and alternative.comparison_period:
                row["net_unit_margin"]=unit_margin
                row["incremental_units_to_cover_cost"] = (expense/unit_margin).to_integral_value(rounding=ROUND_CEILING)
                if row.get("coupon_exposure"):
                    row["coupon_exposure"]["new_orders_to_cover_fixed_only"]=row["incremental_units_to_cover_cost"]
                row["cost_basis"] = "사용자가 제시한 추가비용과 단위 공헌이익의 조건부 비교"
            if (alternative.trial_price and not alternative.trial_discount and not cost_change and not expense
                    and "registered_price" in facts and quoted_amount(alternative.trial_price,self.text)==number(facts["registered_price"])):
                row.pop("trial_price",None)
            if plan.menu_name and (change or row.get("trial_price") or alternative.trial_discount) and row["scope"] != "baseline":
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
            if row.get("trial_basis") and trial.get("new_unit_contribution") is not None:
                row["trial_basis"]["new_unit_contribution"]=trial["new_unit_contribution"]
            alternatives.append(row)
        public = self.observations.get("external_public_search", {})
        sources = public.get("public_evidence", [])
        if self.needs_market() and not sources and "external_public_search" not in missing:
            missing.append("external_public_search")
        if plan.market_basis=="local_offer" and not comparable_market:
            missing.append("comparable_local_offers")
        missing.extend("external:" + target for target in public.get("missing_tasks", []))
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
        goal = sales_target or facts.get("growth_goal")
        growth = (facts.get("growth_goal") or {}).get("execution") or {}
        demand = step("수요와 공급","관측" if sales or aggregates or reference else "조건부 문턱" if discount_test or goal else "자료 부족",
                      {"units":facts.get("pos_units_before_refunds"),"market_context":market["source_count"],
                       "comparison":reference,
                       "extra_orders_at_current_net_per_order":growth.get("extra_orders_if_net_per_order_fixed"),
                       "additional_item_units":(sales_target or {}).get("additional_units"),
                       "volume_multiple_needed":discount_test["required_multiple"] if discount_test else None,
                       "test_without_growth":market["market_uncertain"] or bool(change or reference or discount_test),
                       "observed_scopes":list(dict.fromkeys((*aggregates, *facts["operations"]))),
                       "capacity_verified":False,"segment":segment and segment["observed_buckets"],
                       "constraint":"관측 판매량은 주문·고객 수 또는 잠재 수요가 아님"})
        options = step("소비자 선택","대안 가설",[
            {"option_index":i, "option":a["action"], "control":a["scope"]=="baseline",
             "value_gap":demand["comparison"]["gap_per_unit"] if demand["comparison"] else None,
             "test_units":demand["units"] if demand["test_without_growth"] or a.get("trial_basis") else None,
             "substitution":a.get("substitution")}
            for i,a in enumerate(alternatives,1)])
        choices = [option["option"] for option in options]
        risks = step("행동경제학","검증할 가설",[
            {**option,"hypothesis":a["benefit_hypothesis"],"risk":a["cost_or_risk"],
             "counter_test":{"measure":a["measure"],"stop_condition":a["stop_condition"]},
             "check":a["measure"]}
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
        stress = {t["option"]:t for t in threshold["conditional_tests"]}
        competition=step("게임이론","반응 가설",
             {"alternatives":choices,"competitor_response_verified":False,"observed_offers":self.benchmark,
              "above_sample":[name for name,t in stress.items() if name and comparable_market and t["effective_price"]>self.benchmark["high"]],
              "substitution_options":[i for i,r in enumerate(risks,1) if r["substitution"] is not False],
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
        margin["exposure"]=[{"option_index":i, "option":r["action"], "recovery":r.get("recovery"),
                              "break_even":r.get("incremental_units_to_cover_cost")} for i,r in enumerate(alternatives,1)]
        pilots=[]
        for row in alternatives:
            if row["scope"]=="baseline":
                continue
            test=stress.get(row["action"])
            unit=test["unit_margin"] if test else None
            if row.get("prerequisite"):
                continue
            if unit is not None and unit<=0:
                row["prerequisite"]="단위 공헌이익이 양수가 아님"
            elif row.get("investment") and not (row.get("recovery") or {}).get("periods_to_recover"):
                row["prerequisite"]="양의 순현금 유입에 근거한 회수 기간 미확인"
            elif (row.get("recovery") and row["recovery"].get("needed_cash_per_period") is not None
                  and user_value(row.get("periodic_cash")) is not None
                  and user_value(row["periodic_cash"]) < row["recovery"]["needed_cash_per_period"]):
                row["prerequisite"]="목표 회수 기간을 맞추려면 기간당 순유입 " + str(row["recovery"]["needed_cash_per_period"])+"원 필요"
            elif (test and test["contribution_floor"] is not None and test["units"] is not None
                  and test["contribution_floor"] > test["units"] and test["volume_buffer"] is not None
                  and test["volume_buffer"]>=0):
                # Positive unit contribution, but volume must rise. Preserve both
                # thresholds for the model instead of predicting demand here.
                row["prerequisite"]=(f"기존 판매량 {test['units']}개 대비 공헌이익 유지에 "
                                     f"{test['contribution_floor']}개 필요 · 추가 수요 또는 비용 절감 검증 필요")
            if row["scope"]=="pilot":
                pilots.append(row)
        # Stress the same period and selling unit, without claiming a demand forecast.
        tradeoffs = []
        demand_options = competition["substitution_options"]
        if None in stress:
            proposal = stress[None]
            buffer = proposal["volume_buffer"]
            floor = proposal["contribution_floor"]
            gap = dict(scope="proposal", market_uncertain=market["market_uncertain"], demand_options=demand_options,
                       revenue_unit_buffer=buffer,
                       contribution_unit_buffer=proposal["units"]-floor if floor is not None else None)
            if buffer is not None and 0 <= buffer < proposal["units"]:
                gap["lost_units_to_miss_revenue"] = buffer+1
            tradeoffs.append(gap)
        if sales_target:
            comparison = dict(scope=sales_target["scope"], gap_krw=sales_target["difference"], demand_options=demand_options,
                              capacity_verified=demand["capacity_verified"])
            if demand["additional_item_units"] is not None:
                comparison.update(additional_units=demand["additional_item_units"],
                                  required_units=sales_target["required_units"], assumption=sales_target["assumption"])
            tradeoffs.append(comparison)
        elif growth:
            # Contrast capacity pressure vs buyer acceptance. None is unknown,
            # not evidence that no additional orders are required.
            tradeoffs.append(dict(scope="growth", demand_options=demand_options, additional_orders=demand["extra_orders_at_current_net_per_order"],
                                  uplift_per_order_krw=growth.get("extra_krw_per_order_if_count_fixed"),
                                  mixed=growth.get("combined_case"),
                                  capacity_verified=demand["capacity_verified"]))
        for i, risk in enumerate(risks, 1):
            name = risk["option"]
            test = stress.get(name)
            if risk["control"]:
                continue
            gap = {"option_index": i, "test_against": risk["check"]}
            if risk["substitution"] is not False:
                gap["market_uncertain"] = market["market_uncertain"]
            if test and test["units"] is not None:
                units = test["units"]
                revenue = test["volume_buffer"]
                floor = test["contribution_floor"]
                margin_buffer = units - floor if floor is not None else None
                gap.update(revenue_unit_buffer=revenue, contribution_unit_buffer=margin_buffer)
                if revenue is not None and margin_buffer is not None:
                    gap["goals_diverge"] = (revenue >= 0) != (margin_buffer >= 0)
                if revenue is not None and revenue >= 0:
                    gap["lost_units_to_miss_revenue"] = revenue + 1 if revenue < units else None
            if name in competition["above_sample"]:
                gap["above_observed_sample"] = True
            if len(gap) > 2:
                tradeoffs.append(gap)
        margin["reconsidered"]={row["action"]: row["prerequisite"] for row in alternatives if row.get("prerequisite")}
        margin["tradeoffs"]=tradeoffs
        controls = [row for row in alternatives if row["scope"]=="baseline"]
        baseline = controls[0] if len(controls) == 1 else None
        comparable = [row for row in pilots if "incremental_units_to_cover_cost" in row]
        # Only compare thresholds when periods and margin per incremental unit agree.
        like_for_like = (len(comparable) == len(pilots) > 1 and
                         len({(r["comparison_period"], r["net_unit_margin"]) for r in comparable}) == 1)
        if like_for_like:
            floor = min(r["incremental_units_to_cover_cost"] for r in comparable)
            for i, row in enumerate(alternatives, 1):
                if row in comparable:
                    tradeoffs.append(dict(option_index=i, comparison_period=row["comparison_period"],
                                          extra_units_above_lowest_floor=row["incremental_units_to_cover_cost"] - floor))
        # A comparator is needed even when the model offers no status-quo card.
        # Link effects by option index rather than assigning a preferred direction.
        current = {
            "value_test":next((r["counter_test"] for r in risks if r["control"]),None)
                         if reference or goal or discount_test else None,
            "gap_if_unchanged_krw":(goal or {}).get("difference"),
            "unit_price_gap":reference["gap_per_unit"] if reference else None,
            "capacity_verified":demand["capacity_verified"],
            "volume_delta_at_reference":margin.get("reference_volume_delta"),
            "margin_at_reference":margin.get("reference_unit_margin"),
            "cost_ceiling_exclusive_pct":margin.get("max_variable_cost_pct_for_positive_margin"),
            "risk_hypothesis": baseline["cost_or_risk"] if baseline else None,
            "forgone_benefits": [
                {"option_index": i, "hypothesis": risk["hypothesis"], "test": risk["check"]}
                for i, risk in enumerate(risks, 1)
                if not risk["control"]
            ],
        }
        comparison = step("기회비용","조건부 판단",{"compare":choices,"status_quo":current,"margin_floor":margin["contribution_floor_units"], "tradeoffs":margin["tradeoffs"],
            "baseline":baseline["action"] if baseline else None,
            **({"baseline_options":[i for i,r in enumerate(alternatives,1) if r["scope"]=="baseline"]}
               if len(controls)>1 else {}),
            "reconsidered":margin["reconsidered"], "conflicting_metrics":market["conflicts"],
            "opportunity_costs":[dict(option_index=i,hypothesis=r["opportunity_cost"])
                                               for i,r in enumerate(alternatives,1) if r.get("opportunity_cost")]})
        # A later model choice must never become evidence for the next evaluation.
        decision = dict(comparison, recommended_trial=None, rationale="")
        return {"analysis_goal":plan.goal, "proposal":plan.proposal, "economic_focus":list(dict.fromkeys(plan.economic_focus)), "menu_name":plan.menu_name,
            "review_price":reviews_price(plan), "price_question":plan.price_question,
            "one_unit_loss":loss,
            "changed_conditions":plan.changed_conditions,"constraints":plan.constraints,
            "market_comparison_requested":plan.market_comparison,"economic_analysis":stages, "validation":decision,
            "action_plan":None, "inputs":inputs, "market_sample":self.benchmark,
            "market_basis":plan.market_basis, "public_scope":self.scope,"guard":guard,
            "scope":dict(**({"start_date": str(plan.start_date), "end_date": str(plan.end_date)} if plan.start_date else {"period_days":plan.period_days}),dimension=plan.pos_dimension,buckets=plan.buckets),
            "external_sources":[r.get("url") for r in sources],
            "verified_facts":facts, "price_change":change,"price_scenario":scenario,"alternatives_as_hypotheses":alternatives,
            "basis":report_fields.SEGMENT_BASIS if plan.pos_dimension else report_fields.PERIOD_BASIS,
            "elasticity":"비교 가능한 가격변경 전후 수요와 영업조건 미확인. 관측 탄력성 추정 불가.",
            "missing_data":missing}


def _experiment(selected, baseline, sensitivity, stress):
    experiment=None
    if selected:
        experiment=dict(trial=selected["action"],measure=selected["measure"],stop=selected["stop_condition"],
            control=baseline or "기존 운영 조건",
            compare=selected.get("comparison_period") or "같은 요일·영업시간과 유사한 영업일 수",
            success=selected["benefit_hypothesis"],
            rollback=selected["stop_condition"],
            risk=selected["cost_or_risk"], sensitivity=sensitivity)
        test=stress.get(selected["action"])
        if test:
            experiment["monitor"]=test["monitor"]
            experiment["volume_buffer"]=test["volume_buffer"]
            if test["contribution_floor"] is not None:
                experiment["success"] += f" · 같은 기간 공헌이익 유지 기준 {test['contribution_floor']}개"
    return experiment


def selectable(outcome):
    """Card references, not economic rankings. Keep numerical infeasibility visible."""
    return [0, *(i for i, row in enumerate(outcome["alternatives_as_hypotheses"], 1)
                 if not row.get("blocked") and row.get("scope") in ("baseline", "review", "pilot", "rollout"))]


class AdvisoryChoice(BaseModel):
    """Validate the model's selection, never rank or substitute alternatives."""
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    option: int = Field(ge=0)

    @model_validator(mode="after")
    def eligible(self, info: ValidationInfo):
        if self.option not in selectable(info.context["outcome"]):
            raise ValueError("Ineligible decision option")
        return self


def valid_choice(outcome, index):
    try:
        AdvisoryChoice.model_validate({"option": index}, context={"outcome":outcome})
    except ValidationError:
        return False
    return True


def answer_focus(outcome):
    """Describe the narrative task without putting store data in the schema."""
    facts = outcome["verified_facts"]
    parts = ["Answer the owner directly in plain Korean. Lead with the requested comparison or decision. "
             "Give the decisive evidence, what would change the decision and a practical next action. "
             "Use the decisive evidence from cards without repeating the entire card. Omit internal errors."]
    if facts.get("catalog_reference"):
        field, label = catalog_basis(facts["catalog_reference"])
        parts.append(f"For price comparison use catalog {field} ({label}) in won and own_to_{field} in 배. "
                     "Identify the peer product by name and explain how the gap affects the choice. "
                     "Distinguish a reference signal from proof of market value.")
        if facts["catalog_reference"]["test_stores"]:
            parts.append("Label it 가상 표본, never market prices.")
    if facts.get("reference_stress"):
        parts.append("Explain the observed quantity vs minimum_units under the hypothetical sample price. "
                     "Use this to assess the scale of a change independently from its direction. "
                     "Do not treat a high volume hurdle as evidence for keeping or raising the price.")
    return " ".join(parts)


def metric_mentions(text, facts):
    """Persist unit-aware presence flags only. Presence does not imply agreement."""
    facts=facts or {}
    sample=facts.get("catalog_reference") or {}
    field, _ = catalog_basis(sample)
    goal=facts.get("sales_goal") or facts.get("growth_goal") or {}
    metrics={"target":(goal.get("target"),"원"),"difference":(goal.get("difference"),"원"),field:(sample.get(field),"원"),"multiple":(sample.get("own_to_"+field),"배"),
             "required_units":(goal.get("required_units"),"개"),"additional_units":(goal.get("additional_units"),"개"),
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


def reasoning_input(outcome):
    """Carry every observation, option, scenario and lens unchanged across model turns."""
    # Only the decision output belongs to the server-side presentation/approval path.
    state = {k:v for k,v in outcome.items() if k not in ("action_plan", "validation")}
    # The full comparison already travels as the last stage. Keep the validation
    # contract without duplicating the status quo and every option's tradeoffs.
    state["validation"] = {k:outcome["validation"][k] for k in
                           ("reconsidered", "conflicting_metrics", "margin_floor", "baseline")}
    # String matching selects public records only. It cannot establish economic substitutability.
    facts = outcome["verified_facts"]
    if sample := facts.get("catalog_reference"):
        peer = {k:v for k,v in sample.items() if k != "match"}
        if sample.get("match") == "same_spec":
            peer["declared_spec_match"] = True
        state["verified_facts"] = {**facts, "catalog_reference":peer}
    state["selectable_options"] = selectable(outcome)
    if not state.get("economic_focus"):
        state.pop("economic_focus", None)
    if outcome["guard"]:
        state["market_limit"] = outcome["guard"]
    state["guard"] = bool(outcome["guard"])
    return state


# Intermediate planning and final synthesis share a single evidence contract.
synthesis_evidence = reasoning_input


REVIEW_FIELDS = ("action","benefit_hypothesis","cost_or_risk","measure","stop_condition","opportunity_cost")


def advisory_fields(row, boundary, outcome):
    """Only non-executing prose. Apply the same numerical checks as the answer."""
    from .presentation import render_decision
    if not isinstance(row, dict):
        return None
    fields = {k:v.strip() for k,v in row.items() if k in REVIEW_FIELDS and isinstance(v,str) and v.strip()}
    if not fields.get("action") or any(re.search(r"https?://|인물_|승인 완료|실행 완료|발급 완료|변경 완료",v)
                                      for v in fields.values()):
        return None
    if boundary.display(fields, authored=fields.values(), sources=(outcome["verified_facts"],)) != fields:
        return None
    values = metrics.answer_values(outcome)
    return {k:render_decision(v,values,facts=outcome["verified_facts"]) for k,v in fields.items()}


def simulate_options(decision, assessment, snapshot, boundary):
    """Run the same eight stages on post-evidence proposals, without another DB read."""
    proposals = assessment.pop("alternatives", [])
    if not isinstance(proposals, list) or not proposals or decision.plan.alternatives:
        return snapshot
    selected = assessment.get("option")
    if type(selected) is not int:
        return snapshot
    assessment["option"] = 0
    options = []
    for index, raw in enumerate(proposals,1):
        fields = advisory_fields(raw,boundary,snapshot)
        if not fields or any(o.action == fields["action"] for o in options):
            continue
        try:
            option = Alternative.model_validate({**raw, **fields})
        except ValueError:
            continue
        options.append(option)
        if index == selected:
            assessment["option"] = len(options)
    if not options:
        return snapshot
    decision.plan.alternatives = options
    result = decision.evaluate()
    # Match by title after deduplication. Never shift the selected action.
    if assessment["option"]:
        title = options[assessment["option"]-1].action
        assessment["option"] = next((i for i,r in enumerate(result["alternatives_as_hypotheses"],1)
                                     if r["action"] == title and i in selectable(result)), 0)
    return result


def revise_options(outcome, revisions, boundary):
    if not isinstance(revisions,list):
        return 0
    indices = []
    preferred = 0
    for pos,row in enumerate(revisions):
        index = add_review(outcome,row,None,boundary)
        if index:
            indices.append(index)
        if pos == 0:
            preferred = index
    if len(indices)>1:
        outcome["revised_indices"] = indices
    return preferred


def add_review(outcome, revision, answer, boundary):
    """Never promote a fallback when the model's preferred suggestion fails validation."""
    if not isinstance(revision,dict) or revision.keys() - set(REVIEW_FIELDS):
        return 0
    fields = advisory_fields(revision,boundary,outcome)
    if not fields:
        return 0
    title = "".join(fields["action"].split())
    if answer is not None and title not in "".join(answer.split()):
        return 0
    options=outcome["alternatives_as_hypotheses"]
    if any("".join(r["action"].split())==title for r in options):
        return 0
    options.append(dict(fields,scope="review"))
    return len(options)


def match_step(outcome,index,step):
    """Validate a legacy response without inferring a replacement recommendation."""
    if not index or not valid_choice(outcome, index):
        return 0
    return index if outcome["alternatives_as_hypotheses"][index-1]["scope"] == step else 0


def resolve_choice(outcome, index, rationale):
    """Record the validated model choice without transferring another option's trial."""
    if not valid_choice(outcome, index):
        raise ValueError("Ineligible decision option")
    row=outcome["alternatives_as_hypotheses"][index-1] if index else None
    validation=outcome["validation"]
    validation.update(selected_index=index, recommended_trial=row["action"] if row else None,
                      rationale=rationale)
    stages={r["stage"]:r["result"] for r in outcome["economic_analysis"]}
    stress={t["option"]:t for t in stages["가격탄력성"]["conditional_tests"]}
    outcome["action_plan"]=_experiment(row if row and row["scope"]=="pilot" else None,
        validation["baseline"], stages["게임이론"]["stress_test"], stress)


def choice_view(outcome):
    """Bounded, public portion of a proposal, independent of selected READ cards."""
    options=[]
    for row in outcome["alternatives_as_hypotheses"]:
        options.append({key:row[key] for key in (
            "action","scope","benefit_hypothesis","measure","cost_or_risk","stop_condition","blocked","prerequisite",
            "coupon_amount","coupon_minimum","trial_discount","trial_basis","recovery",
            "opportunity_cost","incremental_units_to_cover_cost","comparison_period"
        ) if key in row})
        if row.get("prerequisite"):
            options[-1]["cost_or_risk"] += " · " + row["prerequisite"]
    sample=outcome.get("market_sample")
    if sample:
        sample={**sample,"rows":[{k:v for k,v in row.items() if k!="url"} for row in sample["rows"]]}
    selected = outcome["validation"].get("selected_index")
    if selected in (revised := outcome.get("revised_indices", [])):
        options = [options[index-1] for index in revised]
        selected = revised.index(selected)+1
    return dict(kind="decision_options", options=options, market_sample=sample,
                growth_goal=outcome["verified_facts"].get("growth_goal"),
                sales_goal=outcome["verified_facts"].get("sales_goal"),
                registered_price=outcome["verified_facts"].get("registered_price"),
                item_scope=outcome["verified_facts"].get("item_scope"),
                catalog_reference=outcome["verified_facts"].get("catalog_reference"),
                discount_test=outcome["verified_facts"].get("discount_test"),
                reference_stress=outcome["verified_facts"].get("reference_stress"),
                recommendation=outcome["validation"]["recommended_trial"],
                selected_index=selected,
                reason=outcome["validation"]["rationale"], experiment=outcome["action_plan"],
                scenario=outcome["price_scenario"], price_change=outcome["price_change"],
                menu=outcome["menu_name"], basis=outcome["basis"],period=outcome["verified_facts"]["period"],
                scope=outcome["scope"], goal=outcome["analysis_goal"])
