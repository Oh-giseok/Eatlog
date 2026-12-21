"""Optional TypeSafe Jev first-offer routing. No tool arguments or execution authority."""
import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass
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
    "sales": "매출, 결제, 환불", "pos": "POS 주문과 정산", "menu": "메뉴와 가격",
    "benefit": "쿠폰, 포인트, 판촉", "feedback": "리뷰, 문의, 불만",
    "staff": "직원과 인력", "settings": "영업시간, 휴무, 매장 설정",
    "operations": "전반적인 매장 운영 현황", "report": "대화 분석 파일 생성, 저장본 조회",
    "none": "관련 업무 없음",
}
TASKS = {
    "chat": "인사, 호칭, 일반 대화, 단순 글쓰기 등 도구가 필요 없는 요청",
    "read": "기록이나 현황 조회", "write": "실제 업무 변경 요청",
    "analysis": "경영 판단, 원인, 전략 또는 외부 조사",
    "report": "기존 분석 파일 저장 또는 조회",
    "analysis_report": "새 분석과 보고서 작성 동시 요청",
    "unclear": "이전 대화 없이는 대상을 알 수 없거나 분류가 모호함",
}
REVIEW = {"main": "일반 응답, 조회, 실행 또는 단순 분석",
          "critique": "가정, 대안, 비용, 수요, 투자 위험의 독립적 경제 검토 필요"}
RECHECK_BELOW = 0.75
QUESTIONS = {
    key: {"type": "choice", "instructions": prompt, "criteria": criteria}
    for key, prompt, criteria in (
        ("task", "현재 요청의 결과를 분류하세요. 현황 확인은 read, 원인·선택·전략 검토는 analysis, 실제 변경 요청만 write입니다. 이전 대상이 필수인데 빠졌으면 unclear입니다. 보충 답변은 original_request와 연결하되 새 요청이면 current_request만 분류하세요.", TASKS),
        ("primary", "핵심 업무 대상 하나를 선택하세요. 사람이라는 표현보다 실제 업무를 우선하세요. 분석과 파일을 함께 요청하면 분석 주제, 일반 대화면 none입니다.", DOMAINS),
        ("secondary", "주 업무와 다른 자료가 별도로 필요한 경우만 선택하세요. 같은 업무의 동의어나 단순 언급은 none입니다.", DOMAINS),
        ("review", "비용·수요·대안의 가정을 반박하면 의사결정이 달라질 수 있을 때 critique, 사실 조회나 단순 설명이면 main입니다.", REVIEW),
    )
}


# Work backwards after user clarification or to cross-check a low-scoring candidate.
# Reuse the same closed vocabulary, and authorization boundary.
_REVERSE = {
    "task": "최종 산출물에서 역산하세요. 답변만 필요한지, 조회한 사실·경영 판단·파일·실제 변경 중 무엇이 있어야 요청이 완료되는지 분류하세요. 분석과 저장을 함께 원하면 analysis_report입니다. 변경은 명시적 실행 요청에만 해당합니다. 목표를 추측해야 하면 unclear입니다.",
    "primary": "그 결과를 만들기 위해 반드시 확인하거나 변경해야 하는 핵심 기록의 업무를 역추적하세요. 일반 대화이거나 대상을 특정할 수 없으면 none입니다.",
    "secondary": "핵심 기록만으로 결과를 완성할 수 없다면 별도로 필요한 두 번째 업무를 고르세요. 그 외에는 none입니다.",
    "review": "최종 결론을 뒤집을 만한 경제적 가정을 독립 검토해야 하는지 판단하세요.",
}
REVERSE_QUESTIONS = {
    key: {**question, "instructions": _REVERSE[key] +
          " 보충 답변이면 원래 요청과 연결하고, 주제가 바뀌면 현재 요청만 고려하세요."}
    for key, question in QUESTIONS.items()
}


@dataclass(frozen=True)
class Hint:
    task: str
    topics: frozenset[str]
    review: str | None

    def apply(self, base=None):
        if self.task == "unclear":
            return routing.Plan(frozenset(), frozenset(), True, clarify=True)
        if self.task == "chat":
            return routing.Plan.openai()
        analysis = self.task in ("analysis", "analysis_report")
        names = routing.capabilities(self.topics, analysis)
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
    for key, question in QUESTIONS.items():
        try:
            row = Choice.model_validate(data["answers"].get(key))
        except ValidationError:
            continue
        if row.choice in question["criteria"]:
            rows[key] = row
    return rows


def _resolve(rows, first=None):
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
    if confident("secondary") and rows["secondary"].choice != "none":
        topics.add(rows["secondary"].choice)
    if task in ("report", "analysis_report"):
        topics.add("report")
    if task == "chat" and topics:
        return None
    review = None
    if (analysis and (confident("review") or (agreed("task") and agreed("review")))
            and rows["review"].choice == "critique"):
        review = "report" if task == "analysis_report" else "economics"
    return Hint(task, frozenset(topics), review)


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
    if mode not in ("shadow", "active") or not key:
        return None
    # Only minimized user turns and the clarification question, never tool results.
    state = re.sub(r"인물_[a-f0-9]{12}", "[익명]", safe_message)
    timeout = min(3.0, deadline - time.monotonic() - 10)
    if (timeout <= 0 or not state.strip() or len(state) > 2000
            or contains_sensitive_scalar(state) or "인물_" in state):
        return None
    start = time.monotonic()
    reverse = isinstance(safe_message, ClarifiedRequest) and mode == "active"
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

        async def route():
            nonlocal reverse
            if reverse:
                return _resolve(await classify_once(REVERSE_QUESTIONS))
            first = await classify_once(QUESTIONS)
            hint = _resolve(first)
            if hint is not None or mode != "active":
                return hint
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
        if hint is None:
            outcome = "uncertain"
            return Hint("unclear", frozenset(), None) if mode == "active" else None
        outcome = hint.task + "/" + ",".join(sorted(hint.topics)) + "/" + (hint.review or "main")
        return hint if mode == "active" else None
    except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, OSError):
        # An unavailable second opinion cannot clear an already ambiguous request.
        return Hint("unclear", frozenset(), None) if reverse else None
    finally:
        LOG.info("jev mode=%s base=%s result=%s reverse=%s elapsed_ms=%d", mode,
                 ",".join(sorted(base.topics)) if base else "-", outcome, reverse, (time.monotonic()-start)*1000)
