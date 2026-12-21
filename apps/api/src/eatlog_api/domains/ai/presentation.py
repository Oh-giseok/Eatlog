"""Select from server-produced cards without changing their contents or trusted turn history."""

import json
import re


SEARCH_TOOLS = {"search_stores", "search_public_stores", "discover_public_stores",
                "search_public_menus_by_price", "search_external_places"}

INSTRUCTIONS = """
답변 첫 문장에서 질문의 핵심에 답하세요. 직접 물은 수치, 가능 여부, 중요한 날짜·시간과 금액은 본문에도 명시하세요.
목록과 그래프의 항목, 전체 수치, 반복되는 집계 설명은 카드에 맡기세요. 비교는 주요 변화와 해석,
운영 상담은 관측 근거와 실행 방안, 전략·창의 상담은 목적에 맞는 제안에 집중하세요.
표본이 작으면 실제 표본 수와 해석 한계를 밝히세요. 중요한 위험·제약과 사용자 확인 사항은 생략하지 마세요.
여러 조회를 사용하면 display_tools에는 사용자가 요청한 상세 결과와 해석에 꼭 필요한 근거 카드의 도구명만 선택하세요.
매장 식별을 위한 검색과 배경 조회는 제외하세요. 웨이팅 접수 가능 여부만 물으면 해당 인원의 접수 조회에 집중하세요.
예약·웨이팅에 필요한 인원이나 시간을 되묻는 답변에서는 별도로 요청한 정보나 매장 선택이 필요한 경우에만 카드를 선택하세요.
매장이 이미 정해졌다면 배경으로 조회한 매장·메뉴·영업시간·운영 정책 카드는 단 한 종류뿐이어도 display_tools에서 제외하세요.
"""


def response_format(names):
    return {"format": {"type": "json_schema", "name": "read_presentation", "strict": True,
            "schema": {"type": "object", "additionalProperties": False, "required": ["answer", "display_tools"],
                       "properties": {"answer": {"type": "string"}, "display_tools": {
                           "type": "array", "items": {"type": "string", "enum": sorted(names)}}}}}}


REVIEW_BASIS = ("unit_economics","demand_evidence","comparability","execution_risk","missing_evidence","conflicting_data","other")
REVIEW_USE = ("changes_choice", "changes_conditions", "supports", "rejected", "unresolved")


PRICE_DECISION = {
    "buyer_comparison": ("same_product", "substitute", "different", "unclear", "no_sample"),
    "current_value": ("overpriced", "justified", "underpriced", "uncertain"),
    "direction": ("lower", "retain", "raise", "redesign", "combine", "replace", "pilot", "withdraw", "other", "defer"),
}


def price_decision_codes(value):
    return {k:value[k] for k,codes in PRICE_DECISION.items() if value.get(k) in codes} if isinstance(value,dict) else {}


def decision_format(names, indices, *, review_price=False, reviewed=False, initial=None):
    result=response_format(names)
    fmt=result["format"]
    fmt["name"]="decision_presentation"
    schema=fmt["schema"]
    if not names:
        schema["properties"]["display_tools"]={"type":"array","items":{"type":"string"},"maxItems":0}
    schema["required"].append("option")
    schema["properties"]["option"] = {"type":"integer","enum":indices, "description":"Advisory preference only. Never execution or approval. Use 0 to defer."}
    if reviewed:
        # A diagnostic signal from the final model, never a selection or execution gate.
        schema["properties"]["review_use"] = {
            "type":"string", "enum":[v for v in REVIEW_USE if initial is not False or v!="changes_choice"],
            "description":"How did the strongest specialist objection affect your independent recommendation?"}
        schema["properties"]["review_basis"] = {
            "type":"string","enum":list(REVIEW_BASIS),
            "description":"Decisive, observable basis for accepting or rejecting the objection. Explain briefly in the answer using evidence, without private reasoning."}
        schema["required"].extend(["review_use","review_basis"])
    if review_price:
        assessment = {"type":"object","additionalProperties":False,"required":list(PRICE_DECISION),
                      "properties":{k:{"type":"string","enum":list(codes)} for k,codes in PRICE_DECISION.items()},
                      "description":"Evaluate economic substitutes, current value and immediate advice before choosing "
                                    "a card. Distinguish what to do now from later conditional tests. Align answer "
                                    "and recommended action with this immediate direction. Use redesign if no listed action fits."}
        schema["properties"] = {"price_assessment":assessment, **schema["properties"]}
        schema["required"].insert(0,"price_assessment")
    return result


def bind_decision_format(fmt, values):
    """The model owns the narrative and placement. The server supplies only typed quantities."""
    schema = fmt["format"]["schema"]
    schema["properties"]["public_claims"] = {
        "type":"array", "items":{"type":"string"}, "maxItems":5,
        "description":"Only factual web claims, each with the matching source URL. Empty without verified sources."}
    schema["required"].append("public_claims")
    schema["properties"]["answer"]["description"] += (
        " Write your complete judgment, interpretation, limitations and action in answer. "
        "Put external factual claims and URLs only in public_claims. Write numbers naturally in Korean "
        "with units once. Use verified measurements and calculations below; do not print keys or braces. "
        "Use store and store_mixed for whole-store goals only, item for the selected product. "
        "Keep store_mixed values together, trial_N within its original plan index, and distinguish assumptions "
        "from observations. When evidence is missing, explain the limitation naturally without inventing a figure. "
        "Identify virtual samples as 가상 표본. Never invent values. Verified quantities: "
        + ", ".join("{{"+key+"}}="+value for key,value in values.items()))


def render_decision(text, values, *, facts=None):
    """Resolve explicit references without interpreting, splitting or reconstructing advice."""
    import re
    if facts:
        from .research_evidence import correct_observations
        text = "\n".join(correct_observations(line, facts) for line in text.split("\n"))
    missing = "〔수치 미확인〕"
    text = re.sub(r"https?://[^\s<>]+|www\.[^\s<>]+", "〔출처 미확인〕", text, flags=re.I)
    # Only a named price benchmark can be corrected to the catalog multiple.
    # An unrelated average (e.g. order volume) must not inherit that price.
    def comparison(match):
        from decimal import Decimal
        if not match["basis"]:
            return match[0] if any(k in values for k in ("catalog.own_to_mean", "virtual.own_to_mean")) else match[0].replace(match["multiple"], missing)
        key = "virtual.own_to_mean" if match["basis"] == "가상 표본" else "catalog.own_to_mean"
        expected = values.get(key)
        if not expected:
            return match[0].replace(match["multiple"], missing)
        raw = match["multiple"][:-1].strip()
        precision = len(raw.partition(".")[2])
        if abs(Decimal(raw)-Decimal(expected[:-1].replace(",",""))) <= Decimal("0.5").scaleb(-precision):
            return match[0]
        return match[0].replace(match["multiple"], expected)

    text = re.sub(r"(?:(?P<basis>가상 표본|등록가 표본|등록 매장) |^)"
                  r"평균(?: 가격)?의 (?P<multiple>\d+(?:\.\d+)?[ \t]*배)", comparison, text)

    # Legacy templates may have repeated the unit already included in the value.
    def resolve(match):
        value = values.get(match[1].strip(), missing)
        suffix = match[2] or ""
        return value if value == missing or not value[-1:].isdigit() else value + suffix
    return re.sub(r"\{\{([^{}]*)\}\}(원|%|배|건|개(?!월)|명|곳|일)?", resolve, text)


def unpack(text, *, rejected=None):
    # Older response adapters can return a plain answer without a card selection.
    if isinstance(text, str) and not text.lstrip().startswith("{"):
        return text, None
    value = text if isinstance(text, dict) else json.loads(text)
    if not isinstance(value["answer"], str) or not value["answer"].strip():
        raise ValueError("Invalid read presentation")
    cards = value.get("display_tools")
    if not isinstance(cards, list) or not all(isinstance(name, str) for name in cards):
        if rejected is None:
            raise ValueError("Invalid read presentation")
        # Presentation metadata is not authority to show more cards.
        rejected.append("display_tools")
        cards = []
    return value["answer"].strip(), set(cards)


def price_appraisal(value, boundary, registered_price=None, *, facts=None):
    """Legacy split response only. Validate evidence against this decision."""
    import re
    from .research_evidence import catalog_claim, local_claim, verified_item_statement, EXTERNAL
    from .role_agents import legacy_price_lines
    facts = facts or {"registered_price": registered_price}
    registered_price = facts.get("registered_price")
    from .business_decision import quoted_amount, number
    def checked_price(match):
        amount = quoted_amount(match[0], match[0])
        return "등록 단가" if registered_price is not None and amount == number(registered_price) else match[0]
    kept=[]
    for line in legacy_price_lines(value):
        if boundary.display(line) != line or re.search(r"https?://|www\.|인물_|〔출처",line):
            continue
        if catalog_claim(line, facts):
            kept.append(line)
            continue
        if (not EXTERNAL.search(line) and not re.search(r"전체|최저가|최고가|조사에 따르면|다른 매장보다|표본|평균|중앙값",line)
                and verified_item_statement(line, facts, legacy_advice=True)):
            kept.append(line)
            continue
        claim = re.sub(r"(?<![\d.,+-])[\d,]+(?:\.\d+)?\s*(?:만|천)?\s*원", checked_price, line)
        claim = re.sub(r"(?<![\d.,])1\s*(?=인분|그릇|잔|접시|인용)", "", claim)
        if registered_price is not None:
            claim=claim.replace("등록가","현재 가격").replace("등록 가격","현재 가격")
        if (re.search(r"\d|[%％]|평균|최저가|최고가|조사에 따르면|다른 매장보다",claim)
                or not local_claim(claim,()).admissible):
            continue
        kept.append(line)
    return " ".join(kept)


def clean_decision(value):
    if isinstance(value,dict):
        return {k:clean_decision(v) for k,v in value.items()}
    if isinstance(value,list):
        return [clean_decision(v) for v in value]
    return decision_prose(value) if isinstance(value,str) else value


def decision_display(value, boundary, outcome, *, authored=(), sources=()):
    """Validate the answer and card together before persistence."""
    return clean_decision(boundary.display(value, authored=authored, sources=sources))


_PERSON_REF = re.compile(r"인물_[a-f0-9]{12}(?:\s*(고객|회원|직원|예약자))?", re.I)


def decision_prose(text):
    """Keep role labels and suppress dangling anonymous modifiers."""
    text = re.sub(r"(?<=[가-힣])\s+인물_[a-f0-9]{12}(?=\s*(?:$|[.,;!?]))", "", text, flags=re.I)
    return _PERSON_REF.sub(lambda m: m[1] or "익명", text)


def public_answer(text, views):
    """Opaque model references have no display authority, even without a card."""
    if "인물_" not in text:
        return text
    crm = any(v.get("kind") in ("store_customer", "store_customers", "store_customer_name_candidates")
              for v in views or ())

    def label(match):
        role = match[1] or ("고객" if crm else "분")
        return "해당 " + role

    return _PERSON_REF.sub(label, text)


def visible(response):
    """Use identical selection on send, idempotent retry and history restore."""
    result = dict(response)
    if result.get("role") != "user":
        for field in ("answer", "content", "analysis_text"):
            if isinstance(result.get(field), str):
                result[field] = public_answer(result[field], result.get("read_views") or ())
    result.pop("_slots", None)
    result.pop("_customer_decision", None)
    names = result.pop("_display_tools", None)
    for view in result.get("read_views") or []:
        if view.get("kind") == "external_references" and view.get("scope")=="cited":
            for index, source in enumerate(view["data"],1):
                if "answer" in result:
                    result["answer"] = result["answer"].replace(source["url"],f"[{index}]")
    if result.get("read_views"):
        result["read_views"] = [
            {k: value for k, value in view.items() if k != "waitlist_call_grace_minutes"}
            if view["kind"] == "public_booking_policy" else view
            for view in result["read_views"] if not (view["kind"]=="external_references" and view.get("repeated_evidence"))
            and (view["kind"] != "public_waitlist_policy"
            or view.get("detail_code") in ("WALK_IN", "ALREADY_WAITING", "AVAILABLE", "BREAK", "CLOSED", "TEMP_CLOSED", "NO_SCHEDULE_TODAY"))]
    if names is None:
        return result
    selected = set(names)
    # Retain the seat snapshot used for a waiting team's call, including
    # restored turns whose answer omitted the card. Never infer seat states.
    views = result.get("read_views") or []
    kinds = {v["kind"] for v in views}
    if "store_waitlist_entry" in kinds and not result.get("confirmations"):
        if any(v["kind"] == "store_current_seats" and v.get("status") == "ok" for v in views):
            selected.add("store_current_seats")
            selected.discard("store_pos_tables")
        elif "store_pos_tables" in kinds:
            selected.add("store_pos_tables")
    show_search = bool(selected & SEARCH_TOOLS)
    result["read_views"] = [v for v in result.get("read_views") or []
                            if v["kind"] in {"external_references", "my_reviewable_visits", "store_phone_booking_form","campaign_input","missing_conditions","merchant_choices","decision_options"} or v["kind"] in selected or (v["kind"] == "place_search" and show_search)
                            or v.get("candidates")]
    if not show_search:
        result["store_cards"] = []
    return result
