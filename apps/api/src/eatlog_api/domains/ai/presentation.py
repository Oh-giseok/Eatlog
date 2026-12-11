"""Select from server-produced cards without changing their contents or trusted turn history."""

import json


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


def unpack(text):
    # Older response adapters can return a plain answer without a card selection.
    if not text.lstrip().startswith("{"):
        return text, None
    value = json.loads(text)
    if not isinstance(value["answer"], str) or not value["answer"].strip() or not isinstance(value["display_tools"], list):
        raise ValueError("Invalid read presentation")
    return value["answer"].strip(), set(value["display_tools"])


def visible(response):
    """Use identical selection on send, idempotent retry and history restore."""
    result = dict(response)
    result.pop("_customer_decision", None)
    names = result.pop("_display_tools", None)
    if result.get("read_views"):
        result["read_views"] = [
            {k: value for k, value in view.items() if k != "waitlist_call_grace_minutes"}
            if view["kind"] == "public_booking_policy" else view
            for view in result["read_views"] if view["kind"] != "public_waitlist_policy"]
    if names is None:
        return result
    selected = set(names)
    show_search = bool(selected & SEARCH_TOOLS)
    result["read_views"] = [v for v in result.get("read_views") or []
                            if v["kind"] in {"external_references", "my_reviewable_visits", "store_phone_booking_form"} or v["kind"] in selected or (v["kind"] == "place_search" and show_search)
                            or v.get("candidates")]
    if not show_search:
        result["store_cards"] = []
    return result
