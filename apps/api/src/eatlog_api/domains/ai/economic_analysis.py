"""Request-local weekday promotion analysis. All observations come from authorized READs."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR


DAILY = "store_daily_report"
MENU = {"store_menu_settings", "store_pos_menu"}
PUBLIC = "external_public_search"
CONTEXT = re.compile(r"평일|주중|월요일부터\s*금요일")
GOAL = re.compile(r"프로모션|판촉|할인|증정|행사|이벤트|유치|손님.{0,12}(?:늘|없|끌)|고객.{0,12}(?:늘|끌)|매출.{0,10}(?:증대|늘)")
ADVICE = re.compile(r"어떨|어때|좋을|좋겠|추천|유리|할까|전략|방안|비교|시험|설계|기획|효과|늘리고|늘릴|방법|현실적|분석해")
OTHER = re.compile(r"파일|보고서.{0,8}저장|다운로드|확장|고용|투자|가격.{0,15}(?:올리|올려|인상)|(?:발급|등록|취소|변경|수정|삭제|호출|발송|공개|적용|생성)\s*(?:해|시켜|하자|부탁|할래|바로)|발급해")


def pilot(message, history):
    """Return the scoped proposal text, or None to retain the ordinary agent path."""
    if OTHER.search(message) or not ADVICE.search(message):
        return None
    context = message
    if (re.match(r"\s*(?:그럼|그러면|그중|두 안|그 방법)", message)
            and not re.search(r"예약|웨이팅|영업시간|고객\s*기록|직원|투자", message)):
        previous = next((r["content"] for r in reversed(history) if r["role"] == "user"), "")
        if CONTEXT.search(previous) and GOAL.search(previous) and not OTHER.search(previous):
            context = previous + " " + message
    return context if CONTEXT.search(context) and GOAL.search(context) else None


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


def amount(message, label, unit):
    matches = re.findall(label + r"\s*(?:은|는|이|가|:)?\s*([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*(만)?\s*" + unit, message)
    if matches:
        value, scale = matches[-1]
        return number(value.replace(",", "")) * (10000 if scale else 1)
    return None


class PromotionAnalysis:
    def __init__(self, message):
        self.message = message
        self.observations = {}
        self.attempted = set()
        self.revisions = 0
        self._assessment = None
        self.rates = sorted({number(r)/100 for r in re.findall(r"(?<![-\d.])(\d+(?:\.\d+)?)\s*%\s*할인", message) if number(r) <= 100})
        self.budget = amount(message, "예산", "원")

    def observe(self, name, result):
        self.attempted.add(name)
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
                    basis="조회 창의 평일만 합산. 진행 중인 날 포함 가능. 점심 전용·고유 고객 수 아님")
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

    def missing_read(self, offered):
        if self.revisions:
            return None
        if "weekday" not in self.observations and DAILY in offered and DAILY not in self.attempted:
            return DAILY
        if self.rates and "menu" not in self.observations:
            return next((n for n in sorted(MENU) if n in offered and n not in self.attempted), None)
        if "점심" in self.message and "store_operations_report" in offered and "store_operations_report" not in self.attempted:
            return "store_operations_report"
        return None

    def plan_followup(self, offered):
        name = self.missing_read(offered)
        if name:
            self.revisions += 1
            self._assessment = None
        return name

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
        options = [{"option":"현행 유지", "test":"같은 요일·시간대의 비교 기준 확보"}]
        for rate in self.rates:
            options.append({"option":"할인", "rate":rate})
        if "증정" in self.message or "무료" in self.message or not self.rates:
            options.append({"option":"한정 혜택", "test":"수량·대상 한정, 제공 원가 기록"})
        else:
            options.append({"option":"시간대 한정 시험", "test":"전면 할인 전 동일 요일 소규모 비교"})
        for opt in options:
            opt["response_hypothesis"] = {"할인":"가격 기준점 하락 가능", "한정 혜택":"정상가격을 유지해도 혜택 인지가 낮을 가능",
                "시간대 한정 시험":"기존 방문 시간 이동 가능", "현행 유지":"자연 변동 관찰 가능"}[opt["option"]]
        price = amount(self.message, "객단가", "원")
        cost = amount(self.message, "고객당 변동비", "원")
        base = amount(self.message, "기존 고객", "명")
        fixed = amount(self.message, "추가 고정비", "원")
        gift = amount(self.message, "증정 원가", "원")
        capacity = amount(self.message, "행사 기간 수용 인원", "명")
        old_share = amount(self.message, "기존 고객 적용률", "%")
        new_share = amount(self.message, "추가 고객 적용률", "%")
        if re.search(r"(전체|모든)\s*(고객|손님)", self.message) and old_share is None and new_share is None:
            old_share = new_share = Decimal(100)
        eligible = [opt for opt in options if opt["option"] != "현행 유지"]
        for opt in options:
            rate = opt.get("rate")
            if rate is not None and rate < 1:
                opt["same_revenue_volume_increase_pct"] = (rate*100/(1-rate)).quantize(Decimal(".01"))
                opt["volume_basis"] = "동일 상품·동일 구성 전량 할인 시 매출 유지 판매수량 증가율. 수요 예측 아님"
                opt["registered_item_price_examples"] = [number(r["price"])*(1-rate) for r in facts.get("menu",[])]
            elif rate == 1:
                opt["volume_basis"] = "무상 제공분만으로 양의 기존 매출을 유지할 수 없음"
            opt["competition"] = "가격 경쟁 가능성은 가설" if rate is not None else "가격 외 차별화 또는 비교 기준"
            # A store-wide guest count and one menu price are not a comparable per-customer baseline.
            if (None not in (price,cost,base,fixed,old_share,new_share) and max(old_share,new_share) <= 100 and
                    price > 0 and base == base.to_integral_value() and
                    (rate is not None or opt["option"]=="한정 혜택" and gift is not None)):
                opt["contribution_scenario"] = contribution(price,cost,base,discount=rate or 0,
                    gift=gift if opt["option"]=="한정 혜택" else 0, fixed=fixed, capacity=capacity,
                    existing_share=old_share/100,new_share=new_share/100)
            if (opt["option"]=="한정 혜택" and gift and fixed is not None and self.budget is not None):
                opt["max_gifts_under_budget"] = (max(0, self.budget-fixed)/gift).to_integral_value(rounding=ROUND_FLOOR)
        viable = []
        for opt in eligible:
            scenario = opt.get("contribution_scenario")
            if scenario and (scenario["required"] is None or scenario["within_capacity"] is False):
                opt["decision"] = "보류"
            elif self.budget is not None and fixed is not None and fixed > self.budget:
                opt["decision"] = "추가 고정비만으로 예산 초과"
            elif scenario and self.budget is not None and scenario["expense_at_floor"] > self.budget:
                opt["decision"] = "공헌이익 유지에 필요한 혜택 비용과 추가 고정비가 예산 초과"
            else:
                viable.append(opt)
        ranked = sorted((o for o in viable if o.get("contribution_scenario")), key=lambda o:o["contribution_scenario"]["required"])
        def label(option):
            return f"{option['rate']*100:g}% 할인" if "rate" in option else option["option"]
        if len(ranked)>1 and ranked[0]["contribution_scenario"]["required"]==ranked[1]["contribution_scenario"]["required"]:
            recommendation = "공헌이익 유지 인원이 같은 대안은 혜택 비용과 운영 부담을 추가 비교하세요."
        elif ranked:
            recommendation = f"사용자 가정에서 기존 총공헌이익 유지 문턱이 가장 낮은 계산 가능 대안은 {label(ranked[0])}입니다. 실제 수요는 별도 검증하세요."
        elif not viable:
            recommendation = "계산 조건상 실행안을 보류하고 현행 유지와 혜택 범위 축소안을 비교하세요."
        else:
            recommendation = "전면 적용의 수익성은 미확인입니다. 동일 요일의 현행 유지와 대상·기간 한정 시험을 비교하세요."
        risks = ["원가·추가 수요·기간 수용력 확인 전 수익 우위 확정 불가", "기존 고객에게도 지급되는 혜택 비용"]
        if demand["weekday"] and demand["weekday"]["visits"] == 0:
            risks.append("관측 기간 평일 방문 기록 0건. 방문당 매출이나 변화율을 추정할 기준 없음")
        if self.budget is not None:
            risks.append("예산은 지출 상한이며 실제 지출액이 아님")
        missing = [label for label,value in (("객단가",price),("고객당 변동비",cost),("비교 기간 기준 고객 수",base),("추가 고정비",fixed)) if value is None]
        result = {"market":market,"demand":demand,"choice_and_behavior":options,
                "step_status":{"거시환경":"공개 출처 확인" if market["sources"] else "근거 부족",
                    "수요·공급":"수요 관측, 수용력 미확인" if demand["weekday"] else "추가 조회 필요",
                    "소비자 선택":"대안 구성","행동경제":"검증할 가설","가격탄력성":"근거 부족",
                    "경쟁 대응":"가설만 비교","한계분석":"조건부 계산" if ranked else "손익 판단 보류",
                    "기회비용":"비교 가능 대안 순위" if ranked else "정성 비교",
                    "종합 검증":"조건부 분석 종료" if viable else "대안 수정 필요"},
                "elasticity":"비교 가능한 가격 변경 전후 판매량 미확보. 관측 탄력성 산출 불가",
                "opportunity_cost":"현행 유지와 한정 시험을 같은 기간의 추가 공헌이익·운영 부담으로 비교",
                "budget_ceiling":self.budget,"missing":missing,"risks":risks,
                "validation":recommendation,
                "revisions":self.revisions}
        if any(value is not None for value in (price,cost,base,fixed,gift,capacity)):
            result["user_assumptions"] = {k:v for k,v in {"객단가":price,"고객당 변동비":cost,
                "기준 고객":base,"추가 고정비":fixed,"증정 원가":gift,"같은 기간 수용 인원":capacity,
                "기존 고객 적용률":old_share,"추가 고객 적용률":new_share}.items() if v is not None}
        if len(ranked) >= 2:
            best, other = ranked[:2]
            result["threshold_comparison"] = {
                "first":label(best), "alternative":label(other),
                "additional_customers_difference":other["contribution_scenario"]["required"] - best["contribution_scenario"]["required"],
                "basis":"같은 기간·혜택 적용률 가정에서 기존 총공헌이익 유지에 필요한 고객 수 차이. 수요 예측 아님"}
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
