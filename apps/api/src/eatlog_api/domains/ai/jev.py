"""Optional TypeSafe Jev first-offer routing. No tool arguments or execution authority."""
import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field, replace
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import merchant_routing as routing
from .privacy import contains_sensitive_scalar

URL = "https://opencode.ai/inference/systemone/v1/systemone"
LOG = logging.getLogger("uvicorn.error")
DOMAINS = {
    "booking": "예약, 예약자", "queue": "웨이팅, 대기 명단 및 호출 현황",
    "seats": "좌석, 테이블 배치", "visits": "방문과 재방문",
    "crm": "매장 고객 관리 및 고객 분석. 대기자나 예약자 목록은 해당 업무로 분류",
    "sales": "매출·결제·환불 금액", "pos": "주문 내역·메뉴별 판매 수량과 순위·정산", "menu": "등록 메뉴·가격·판매 설정",
    "benefit": "쿠폰, 포인트, 판촉", "feedback": "리뷰, 문의, 불만",
    "staff": "직원과 인력", "settings": "영업시간, 휴무, 매장 설정",
    "operations": "전반적인 매장 운영 현황", "report": "보고서 파일 저장·조회",
    "none": "관련 업무 없음",
}
SECONDARY = {k: "두 번째 필수 자료가 " + v for k, v in DOMAINS.items() if k != "none"}
SECONDARY["none"] = "한 분야로 충분함. 같은 분야의 기간·지표 비교 포함"
TASKS = {
    "chat": "도구 없는 대화·글쓰기",
    "read": "기존 기록이나 현황을 확인하거나 집계·정렬·기간 비교·증감률 등 정해진 계산으로 답할 수 있음",
    "write": "실제 상태 변경이나 실행 준비를 명시적으로 요청. 가정·상담·변경 금지는 제외",
    "analysis": "원인·예측·가정 평가·대안 추천·전략·외부 조사",
    "report": "명시적으로 기존 결과 파일 저장·저장본 조회를 요청",
    "analysis_report": "새 분석과 문서 산출을 모두 명시. 해석·요약만 요청하면 analysis",
    "unclear": "대화 맥락을 반영해도 요청 목적이나 핵심 업무 대상을 특정할 수 없음",
}
REVIEW = {"main": "일반 응답, 조회, 실행 또는 단순 분석",
          "critique": "가정, 대안, 비용, 수요, 투자 위험의 독립적 경제 검토 필요"}
RECHECK_BELOW = 0.75
QUESTIONS = {
    key: {"type": "choice", "instructions": prompt, "criteria": criteria}
    for key, prompt, criteria in (
        ("task", "요청을 충족하는 데 필요한 작업으로 분류하세요. 수치 비교만으로 충분하면 read, "
                 "원인 해석이나 대안 판단까지 요구하면 analysis입니다. 자료 유무나 세부 조건 미정만으로 unclear를 고르지 마세요. "
                 "보충 답변은 original_request와 연결하고 새 요청이면 current_request만 분류하세요.", TASKS),
        ("primary", "요청의 핵심 분야를 고르세요. 여러 분야를 함께 묻거나 관계를 분석하면 첫 번째 분야를 선택하세요. 분석은 주제 우선, 일반 대화는 none입니다.", DOMAINS),
        ("secondary", "첫 분야를 빼고 남는 별개 필수 자료 하나. 없으면 none.", SECONDARY),
        ("review", "비용·수요·대안의 가정을 반박하면 의사결정이 달라질 수 있을 때 critique, 사실 조회나 단순 설명이면 main입니다.", REVIEW),
    )
}


# Work backwards after user clarification or to cross-check a low-scoring candidate.
# Reuse the same closed vocabulary, and authorization boundary.
_REVERSE = {
    "task": "최종 산출물에서 역산하세요. 기록과 계산만으로 완성되면 read, 추가 해석·예측·추천이 필수면 analysis입니다. "
            "파일을 요청하지 않으면 report와 analysis_report를 선택하지 마세요. 파일은 기존 결과 저장과 새 분석 작성을 구분하세요. 실제 변경을 명시한 경우에만 write입니다.",
    "primary": "최종 결과에 필요한 핵심 기록을 역추적하세요. 동등한 대상 중 첫 분야를 고르세요. 일반 대화나 대상 불명은 none입니다.",
    "secondary": "첫 분야만으로 빠지는 필수 자료의 분야를 고르세요. 별개 분야가 없으면 반드시 none입니다.",
    "review": "최종 결론을 뒤집을 만한 경제적 가정을 독립 검토해야 하는지 판단하세요.",
}
REVERSE_QUESTIONS = {
    key: {**question, "instructions": _REVERSE[key] +
          " 보충 답변이면 원래 요청과 연결하고, 주제가 바뀌면 현재 요청만 고려하세요."}
    for key, question in QUESTIONS.items()
}


def _question(instructions, criteria):
    return dict(type="choice", instructions=instructions, criteria=criteria)


BUSINESS = {k:v for k,v in DOMAINS.items() if k not in ("none","report")}
BUSINESS.update(crm="개별 회원·고객군 분석(단순 방문·재방문율 제외)", menu="등록 메뉴와 가격·설정(판매량 제외)",operations="일반 운영 브리핑(구체 지표만 지정한 경우 제외)",pos="주문·메뉴별 판매량과 실적",visits="방문객 수·방문 이력·재방문율")
INTENTS = {k:TASKS[k] for k in ("read","analysis","chat","unclear")}
INTENTS["read"] += " 또는 기존 산출물 조회"
OUTPUT = {"chat":"대화로 답변. 문서 거절·작성법 문의 포함", "file":"새 보고서·파일 산출을 명시", "existing":"기존 보고서 조회나 저장"}
NEED = {"ready":"목적이 하나로 분명. 여러 지표·서술·비교 조건은 한 업무로 본다",
        "missing":"실행에 반드시 필요한 대상을 문맥으로 알 수 없음", "ambiguous":"무엇을 원하는지 불분명"}
MULTI_QUESTIONS = {
    "intent":_question("파일·변경 여부를 제외한 본래 업무(변경에 필요한 기록 확인도 read). 단순 비교는 read, 판단·개선은 analysis.",INTENTS),
    "action":_question("지금 상태를 바꾸라고 명시했는가?",{"preview":"실제 변경 준비 요청","none":"조회·상담·추천·생성 또는 발급 금지"}),
    "output":_question("현재 요청한 결과물만 분류한다.",OUTPUT),
    "need":_question("요청한 최종 업무를 파악할 수 있으면 ready. 매장 선택 완료. 한 문서의 복수 지표도 ready.",NEED),
    "review":QUESTIONS["review"],
    **{"d_"+k:_question(f"사용자가 {v} 자료를 직접 요구했거나 지표로 지정했나? 독립 판단. 단순 관련성은 제외.",
            {"yes":"해당 분야 명시", "no":"해당 자료가 필요하지 않음"}) for k,v in BUSINESS.items()}
}

MULTI_REVERSE = {
    key: {**spec, "instructions":"최종 요청을 충족할 최소 근거에서 역산한다. "+spec["instructions"]}
    for key,spec in MULTI_QUESTIONS.items()
}


def strategy():
    """Only used in active mode. A keeps the multi-domain comparison baseline."""
    name = os.getenv("EATLOG_MERCHANT_ROUTING", "D").strip().upper()
    return name if name in ("A", "B", "C", "D") else "D"


PURPOSES = {k: TASKS[k] for k in ("read", "analysis", "write", "chat", "unclear")}
GOALS = {
    "facts": "검증한 수치·현황·비교 결과",
    "advice": "원인 해석·평가·추천·실행 전략",
    "document": "명시적으로 요청한 보고서나 파일",
    "change": "실제 변경 전 확인할 초안(단순 추천 제외)",
    "conversation": "도구가 필요 없는 대화나 사용법 안내",
    "unknown": "최종 결과물을 특정할 수 없음",
}
SIMPLE = {
    "purpose": _question("현재 요청의 주된 목적만 고른다. 여러 지표는 한 업무다. 보고서도 내용 기준으로 판단한다.", PURPOSES),
    "focus": _question("최종 답변의 핵심 자료 한 분야를 추천한다. 다른 분야도 함께 사용할 수 있다.", DOMAINS),
}
BACKWARD = {
    "goal": _question("사용자가 마지막에 받아야 하는 결과가 무엇인가? 직전 보충 답변은 원래 목적에 연결한다. 지표를 개별 업무로 나누지 않는다.", GOALS),
    "focus": _question("그 결과를 만들기 위해 먼저 확인할 핵심 자료를 역으로 찾는다. 불분명하면 none.", DOMAINS),
}


def _goal_hint(rows, reverse=False):
    key = "goal" if reverse else "purpose"
    answer = rows.get(key)
    focus = rows.get("focus")
    if not answer or answer.confidence < RECHECK_BELOW or answer.choice in ("unclear","unknown"):
        return None
    topics = frozenset([focus.choice]) if focus and focus.confidence >= RECHECK_BELOW and focus.choice != "none" else frozenset()
    if not reverse and not topics and answer.choice != "chat":
        return None
    task = {"facts":"read","advice":"analysis","change":"write","conversation":"chat",
            "document":"analysis_report"}.get(answer.choice, answer.choice)
    return Hint(task, topics, None, direct=True, goal=answer.choice if reverse else "")


# D: original task/primary/secondary/review first, desired outcome on abstention.
OUTCOME_QUESTIONS = {
    **BACKWARD,
    "secondary": REVERSE_QUESTIONS["secondary"],
    "review": REVERSE_QUESTIONS["review"],
}


def _outcome_hint(rows):
    goal = _goal_hint(rows, True)
    if not goal:
        return Hint("unclear", frozenset(), None, guided=True)
    if goal.task == "chat":
        return Hint("chat", frozenset(), None, guided=True, goal=goal.goal)
    topics = set(goal.topics)
    extra = rows.get("secondary")
    if extra and extra.confidence >= RECHECK_BELOW and extra.choice not in ("none","report"):
        topics.add(extra.choice)
    if goal.task == "analysis_report":
        topics.add("report")
    review = rows.get("review")
    advice = None
    if (goal.task in ("analysis","analysis_report") and review and
            review.choice == "critique" and review.confidence >= RECHECK_BELOW):
        advice = "report" if goal.task=="analysis_report" else "economics"
    return Hint(goal.task, frozenset(topics), advice, guided=True, goal=goal.goal)


def _multi_resolve(rows):
    if not MULTI_QUESTIONS.keys() <= rows.keys():
        return None
    intent, output, action, need = (rows[k].choice for k in ("intent","output","action","need"))
    if intent == "unclear" or rows["intent"].confidence < RECHECK_BELOW:
        return None
    if need != "ready" and rows["need"].confidence >= RECHECK_BELOW:
        return None
    # A weak positive does not authorize an action or change the output channel.
    if action == "preview" or output != "chat":
        if any(rows[k].confidence < RECHECK_BELOW for k in ("action","output") if rows[k].choice in ("preview","file","existing")):
            return None
    requested = {k for k in BUSINESS if rows["d_"+k].choice == "yes"}
    # General overview is redundant alongside specific metrics. Expansion remains available.
    if len(requested) > 1:
        requested.discard("operations")
    if any(rows["d_"+k].confidence < RECHECK_BELOW for k in requested):
        return None
    if not requested and intent != "chat" and output != "existing":
        return None
    if intent == "chat" and (requested or output != "chat" or action != "none"):
        return None
    if action == "preview" and output != "chat":
        return None
    review = rows["review"].choice == "critique" and rows["review"].confidence >= RECHECK_BELOW
    return compose(intent,output,action,requested,review)


def compose(intent, output, action, domains, critique):
    """Adapt independent decisions to existing read, report and preview interfaces."""
    # Advice is read-only. An independent change request must go through preview.
    if intent == "analysis":
        action = "none"
    topics = set(domains)
    task = intent
    if output != "chat":
        topics.add("report")
        task = "report" if output == "existing" else "analysis_report"
    elif action == "preview":
        task = "write"
    review = None
    if critique and task in ("analysis","analysis_report"):
        review = "report" if task=="analysis_report" else "economics"
    return Hint(task, frozenset(topics), review, intent=intent, output=output, action=action)


@dataclass(frozen=True)
class Hint:
    task: str
    topics: frozenset[str]
    review: str | None
    secondary: str = field(default="none", compare=False)
    secondary_reason: str = field(default="absent", compare=False)

    intent: str = ""
    output: str = "chat"
    action: str = "none"
    verify: bool = False
    direct: bool = False
    goal: str = ""
    guided: bool = False

    @property
    def can_clarify(self):
        return self.direct or (self.guided and self.task != "chat")

    def apply(self, base=None):
        if self.guided:
            return routing.guided_plan(self.topics, self.task)
        if self.direct:
            return routing.direct_plan(self.topics, self.task)
        if self.task == "unclear":
            return routing.Plan(frozenset(), frozenset(), True, clarify=True)
        if self.task == "chat":
            return routing.Plan.openai()
        analysis = self.task in ("analysis", "analysis_report")
        names = routing.capabilities(self.topics, analysis)
        if self.intent == "analysis":
            names.discard(routing.FORM)
        if self.task == "write":
            names.add(routing.write_preview.TOOL_NAME)
        return routing.Plan(self.topics, frozenset(names), not analysis)


class Choice(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, hide_input_in_errors=True)
    type: Literal["choice"]
    choice: str
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


def _ballot(data):
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        raise ValueError("Invalid classification")
    rows = {}
    questions = MULTI_QUESTIONS if (MULTI_QUESTIONS.keys() - {"review"}) & data["answers"].keys() else QUESTIONS
    if "purpose" in data["answers"] or "goal" in data["answers"] or "focus" in data["answers"]:
        questions = OUTCOME_QUESTIONS if "goal" in data["answers"] else SIMPLE
    for key, question in questions.items():
        try:
            row = Choice.model_validate(data["answers"].get(key))
        except ValidationError:
            continue
        if row.choice in question["criteria"]:
            rows[key] = row
    return rows


def _resolve(rows, first=None):
    if "intent" in rows or "output" in rows:
        return _multi_resolve(rows)
    # A suggestion only. Never infer a missing domain from a secondary choice.
    if not {"task", "primary"} <= rows.keys():
        return None
    task = rows["task"].choice
    primary = rows["primary"].choice
    analysis = task in ("analysis", "analysis_report")

    def confident(key):
        return key in rows and rows[key].confidence >= RECHECK_BELOW

    def agreed(key):
        return (first and key in first and key in rows and
                first[key].choice == rows[key].choice and
                min(first[key].confidence, rows[key].confidence) > 0)

    if task == "unclear" or (task in ("read", "write") and primary == "none"):
        return None
    if not (confident("task") and confident("primary")):
        tool_free = task == "chat" and primary == "none"
        if not agreed("task"):
            return None
        matched_scope = (task in ("read", "analysis") and agreed("primary") and
                         max(first["task"].confidence, rows["task"].confidence) >= RECHECK_BELOW)
        if not (tool_free or matched_scope):
            return None
    topics = {primary} - {"none"}
    # Apply only after the existing task/domain acceptance gate. Keep both ballots intact.
    secondary, reason = "none", "absent"
    candidate = rows.get("secondary")
    if candidate and candidate.choice != "none":
        if candidate.choice == primary:
            reason = "duplicate_primary"
        elif confident("secondary"):
            secondary, reason = candidate.choice, "current"
        elif (task in ("read", "analysis") and primary != "none"
              and all(agreed(key) for key in ("task", "primary", "secondary"))
              and first["secondary"].confidence >= RECHECK_BELOW):
            secondary, reason = candidate.choice, "preserved_initial"
        else:
            reason = "below_threshold"
    if secondary != "none":
        topics.add(secondary)
    if task in ("report", "analysis_report"):
        topics.add("report")
    if task == "chat" and topics:
        return None
    review = None
    if (analysis and (confident("review") or (agreed("task") and agreed("review")))
            and rows["review"].choice == "critique"):
        review = "report" if task == "analysis_report" else "economics"
    return Hint(task, frozenset(topics), review, secondary, reason)


def parse(data):
    return _resolve(_ballot(data))


async def _request(key, state, timeout, questions):
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        return await client.post(URL, headers={"Authorization": "Bearer " + key},
                                 json={"model": "jev-1.13-free", "state": state, "questions": questions})


def shadow_mode():
    return os.getenv("JEV_MODE", "off").strip().lower() == "shadow"


def active_mode():
    return os.getenv("JEV_MODE", "off").strip().lower() == "active"


class ClarifiedRequest(str):
    """Only server-assembled context, never inferred from user text."""


def continuation(message, history, previous, *, trusted_history=None):
    """Only a server-stored clarification may carry the preceding request forward."""
    if (not previous.get("jev_clarify") or len(history) < 2
            or [row["role"] for row in history[-2:]] != ["user", "assistant"]):
        return message
    context = {"original_request": history[-2]["content"], "question": history[-1]["content"],
               "current_request": message}
    # Preserve earlier clarifications only along consecutive server-marked pairs.
    flags = [bool((item.get("_slots") or {}).get("jev_clarify"))
             for item in (trusted_history or history)[-10:] if item["role"] in ("user", "assistant")]
    earlier = []
    for index in range(len(history)-3, 0, -2):
        if (len(flags) != len(history) or not flags[index]
                or history[index]["role"] != "assistant" or history[index-1]["role"] != "user"):
            break
        earlier.append({"question":history[index]["content"], "reply":context["original_request"]})
        context["original_request"] = history[index-1]["content"]
    if earlier:
        context["clarifications"] = earlier[::-1]
    return ClarifiedRequest(json.dumps(context, ensure_ascii=False))


def classify(safe_message, deadline, base=None):
    mode = os.getenv("JEV_MODE", "off").strip().lower()
    key = os.getenv("OPENCODE_API_KEY", "").strip()
    if mode not in ("shadow", "active") or (not key and not (mode=="active" and strategy()=="C")):
        return None
    direct = mode == "active" and strategy() == "B"
    guided = mode == "active" and strategy() == "D"
    if mode == "active" and strategy() == "C":
        return Hint("unclear", frozenset(), None, direct=True)
    # Only minimized user turns and the clarification question, never tool results.
    state = re.sub(r"인물_[a-f0-9]{12}", "[익명]", safe_message)
    timeout = min(3.0, deadline - time.monotonic() - 10)
    if (timeout <= 0 or not state.strip() or len(state) > 2000
            or contains_sensitive_scalar(state) or "인물_" in state):
        return None
    start = time.monotonic()
    reverse = isinstance(safe_message, ClarifiedRequest) and mode == "active"
    simple_response = False
    outcome = "unavailable"
    try:
        from . import role_agents

        async def classify_once(questions):
            async def send(prompt):
                nonlocal outcome
                remaining = timeout - (time.monotonic() - start)
                if remaining <= 0:
                    raise TimeoutError
                response = await asyncio.wait_for(_request(key, prompt, remaining, questions), remaining)
                if response.status_code != 200:
                    outcome = "http_%d" % response.status_code
                    raise ValueError("Jev unavailable")
                return response

            return await role_agents.classify(state, send, _ballot)

        multi = False
        async def route():
            nonlocal reverse, multi, simple_response
            if guided:
                if not reverse:
                    initial = _resolve(await classify_once(QUESTIONS))
                    if initial:
                        return replace(initial, guided=True)
                    reverse = True
                return _outcome_hint(await classify_once(OUTCOME_QUESTIONS))
            if reverse and direct:
                ballot = await classify_once(BACKWARD)
                if "goal" in ballot or "focus" in ballot:
                    return _goal_hint(ballot, True) or Hint("unclear", frozenset(), None, direct=True)
                return _resolve(ballot)
            if reverse:
                ballot = await classify_once(MULTI_REVERSE)
                multi = "intent" in ballot
                return _resolve(ballot)
            first = await classify_once(SIMPLE if direct else MULTI_QUESTIONS)
            if direct and ("purpose" in first or "focus" in first):
                simple_response = True
                initial = _goal_hint(first)
                if initial:
                    return initial
                reverse = True
                backward = await classify_once(BACKWARD)
                return _goal_hint(backward, True) or Hint("unclear", frozenset(), None, direct=True)
            multi = "intent" in first
            hint = _resolve(first)
            if hint is not None or mode != "active":
                return hint
            if multi:
                if first["intent"].choice == "unclear" or first["intent"].confidence >= RECHECK_BELOW:
                    return None
                reverse = True
                return _resolve(await classify_once(MULTI_REVERSE), first)
            # Missing intent needs the owner, not another guess over identical text.
            if not {"task","primary"} <= first.keys() or first["task"].choice == "unclear":
                return None
            reverse = True
            return _resolve(await classify_once(REVERSE_QUESTIONS), first)

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            hint = asyncio.run(route())
        else:
            return None
        if multi and hint and hint.output != "chat":
            from .merchant_choices import permits_report
            current = json.loads(safe_message)["current_request"] if isinstance(safe_message, ClarifiedRequest) else safe_message
            if not permits_report(current):
                hint = None
        if hint is None:
            outcome = "uncertain"
            return Hint("unclear", frozenset(), None, verify=multi) if mode == "active" else None
        outcome = hint.task + "/" + ",".join(sorted(hint.topics)) + "/" + (hint.review or "main")
        return hint if mode == "active" else None
    except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, OSError):
        if guided:
            return Hint("unclear", frozenset(), None, guided=True)
        if direct and reverse and not multi and simple_response:
            return Hint("unclear", frozenset(), None, direct=True)
        # An unavailable second opinion cannot clear an already ambiguous request.
        return Hint("unclear", frozenset(), None, verify=multi) if reverse else None
    finally:
        LOG.info("jev mode=%s base=%s result=%s reverse=%s elapsed_ms=%d", mode,
                 ",".join(sorted(base.topics)) if base else "-", outcome, reverse, (time.monotonic()-start)*1000)
