"""Tool-free second opinion. Return routing data only, never tool arguments or approval."""
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from . import jev, merchant_choices as mc

GUIDE = """현재 발화의 최종 목적과 결과물, 필요한 모든 자료를 독립적으로 판단한다. 업무를 실행하지 않는다.
여러 지표는 한 요청이다. 수치 비교는 read, 원인·제안·경제 판단은 analysis. 상담·추천은 preview가 아니다.
매출·환불 sales, 방문·재방문율 visits, 회원 분석 crm, 예약 booking, 웨이팅 queue, 좌석 seats,
메뉴별 판매량 pos, 등록 메뉴·가격 설정 menu, 쿠폰 benefit, 리뷰 feedback. 구체적 자료를 고르면 operations 생략.
파일 요청이 명확할 때만 file(새 분석·집계 문서) 또는 existing(기존 결과 저장·조회).
비용·수요·대안 검토가 필요하면 critique. 로그인 매장과 이미 명시한 기간은 묻지 않는다.
목적이 명확하면 ready, missing_fields는 반드시 빈 배열 []. 최근 N일은 어제까지.
missing_fields는 이미 제시한 조건이 아니라 도구나 문맥으로도 확인할 수 없어 사용자에게 꼭 물어야 할 조건만 뜻한다.
필수 조건이 실제로 누락된 경우에만 missing과 missing_fields를 사용한다. 상태 변경이 아니면 action은 none.
서로 배타적 해석만 ambiguous. 뭘 원하는지 알 수 없으면 domains와 missing_fields를 비운다. 일반 대화는 chat."""


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    state: Literal["ready","missing","ambiguous"]
    intent: Literal["read","analysis","chat"]
    output: Literal["chat","file","existing"]
    action: Literal["preview","none"] = Field(description="Only explicit state-change preparation uses preview. Analysis, suggestions, coupons recommended but not issued, and reports always use none.")
    domains: list[Literal[*jev.BUSINESS]] = Field(max_length=len(jev.BUSINESS))
    missing_fields: list[Literal[*mc.FIELDS]] = Field(max_length=len(mc.FIELDS), description="Empty unless state=missing. Never include provided inputs.")
    review: Literal["main","critique"]

    @model_validator(mode="after")
    def coherent(self):
        if (self.state == "missing") != bool(self.missing_fields):
            raise ValueError("inconsistent missing inputs")
        if self.state == "ready" and not self.domains and self.intent != "chat" and self.output!="existing":
            raise ValueError("incomplete plan")
        if self.action == "preview" and self.intent != "analysis" and self.output != "chat":
            raise ValueError("separate preview and file")
        if self.intent=="chat" and self.state=="ready" and (self.action!="none" or self.output!="chat" or self.domains):
            raise ValueError("chat cannot select tools")
        return self


def format_for(message):
    schema = Resolution.model_json_schema()
    if not mc.permits_report(message):
        schema["properties"]["output"]["enum"] = ["chat"]
    return {"format": dict(type="json_schema",name="merchant_resolution",strict=True,schema=schema)}


def resolve(items,message):
    raw = "".join(p.get("text","") for i in items if i.get("type")=="message"
                  for p in i.get("content",[]) if p.get("type")=="output_text")
    try:
        r = Resolution.model_validate_json(raw)
    except ValueError:
        return None, {}
    if r.output != "chat" and not mc.permits_report(message):
        return None, {}
    hint = jev.compose(r.intent,r.output,r.action,r.domains,r.review=="critique")
    if r.state == "ready":
        return hint, {}
    if r.intent == "chat" or not r.domains:
        return None, {}
    rows = [dict(task=hint.task,topic=topic,fields=r.missing_fields) for topic in dict.fromkeys(r.domains)]
    if r.state=="missing" or r.output!="chat":
        rows = [dict(rows[0],topics=r.domains)] if hint.task=="analysis_report" else rows[:1]
    ballot = [{"type":"message","content":[{"type":"output_text","text":json.dumps(dict(choices=rows[:4]))}]}]
    choices = mc.options(ballot,message)
    if r.state=="missing":
        for row in choices.values():
            row["topics"]=list(dict.fromkeys(r.domains))
    return None, choices
