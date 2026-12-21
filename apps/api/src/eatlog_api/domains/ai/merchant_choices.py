"""Closed merchant choices. Only the previous server turn can bind a selection."""
from pydantic import BaseModel, ConfigDict, Field, model_validator
import re
from copy import deepcopy
from . import report_commands
from datetime import date, timedelta

TOPICS = dict(booking="예약", queue="웨이팅", seats="좌석", visits="방문", crm="고객",
              sales="매출", pos="주문", menu="메뉴", benefit="혜택", feedback="리뷰·문의",
              staff="직원", settings="매장 설정", operations="운영 현황", report="보고서")
TASKS = dict(read="조회", analysis="분석", report="보고서 조회", analysis_report="분석 보고서 작성",
             write="변경 준비")
FIELDS = dict(period="조회 기간", target="대상", date="날짜", time="시간", count="인원",
              metric="비교 지표", change="변경 내용", purpose="목적")
QUESTION = "원하시는 업무를 선택해 주세요. 필요한 조건도 함께 입력할 수 있어요."
READ_GUIDE = """현재 요청에 부합하는 업무만 1~4개 추천한다. 다른 업무를 억지로 만들지 않는다. read는 조회, analysis는 원인·전략,
write는 명시한 변경 준비에만 쓴다. 매출 기간 비교는 sales/read.
후보별로 대화와 현재 선택한 매장으로 알 수 없는 필수 조건만 fields에 한 번에 담는다.
이미 제시한 기간, 로그인 매장, 선택 사항, 개인정보나 인증 정보는 묻지 않는다.
최근 N일은 어제까지, 매출은 결제·환불·순액을 함께 제공하므로 별도 조건이 필요 없다."""
GUIDE = READ_GUIDE + """
현재 명시한 파일 작성(analysis_report) 또는 저장본 조회(report)에만 문서 후보 하나를 제공한다."""
FORMAT = {"format": {"type":"json_schema", "name":"merchant_choices", "strict":True,
    "schema":{"type":"object", "additionalProperties":False, "required":["choices"],
              "properties":{"choices":{"type":"array", "items":{
                  "type":"object", "additionalProperties":False, "required":["task","topic","fields"],
                  "properties":{"task":{"type":"string","enum":list(TASKS)},
                                "topic":{"type":"string","enum":list(TOPICS)},
                                "fields":{"type":"array","items":{"type":"string","enum":list(FIELDS)}}}}}}}}}


def permits_report(message):
    """Require a deliverable in the current turn before offering file actions."""
    noun = r"(?:보고서|리포트|레포트|파일|저장본|문서|pdf|docx|워드|json)"
    if not re.search(noun,message,re.I):
        return False
    # A method in the requested contents is not a question about producing a file.
    if re.search(r"(?:어떻게|예시로|예문으로)\s*"+noun,message,re.I):
        return False
    if re.search(noun+r"[^.!?\n]{0,26}(?:방법|예시|예문|가능한지|어떻게|하지\s*않|하지\s*마|대신|작성법|만드는\s*법|작성하는\s*법)",message,re.I):
        return False
    if re.search(noun+r".{0,24}(?:말고|빼고|제외|필요\s*없|불필요|하지\s*마|아니|없이|안\s*(?:만들|써|해|줘|받|원))",message,re.I):
        return False
    if report_commands.intent(message):
        return True
    return bool(re.search(noun+r".{0,38}(?:작성|만들|제작|생성|저장|내려|다운|열어|보여|보내|찾아|줘|주세요|조회|출력|내보내|부탁|정리|변환|뽑아|써|남겨\s*(?:줄래|주시|주세요|줘))",message,re.I)
                or re.fullmatch(r"\s*"+noun+r"\s*(?:으?로)?[.! ]*",message,re.I))


def report_tasks(message):
    if not permits_report(message):
        return ()
    intent = report_commands.intent(message)
    if intent == "list":
        return ("report",)
    if intent or re.search(r"(?:보고서|리포트|레포트|파일|문서|pdf|docx|워드|json)(?:으?로|를|을)?\s*(?:작성해|만들어|제작해|생성해|정리해|남겨\s*(?:줄래|주시|주세요|줘)|써\s*줘|저장해)",message,re.I):
        return ("analysis_report",)
    return ("report", "analysis_report")


def format_for(message):
    fmt = deepcopy(FORMAT)
    choice = fmt["format"]["schema"]["properties"]["choices"]
    choice.update(minItems=1,maxItems=4)
    props = choice["items"]["properties"]
    allowed = report_tasks(message)
    props["task"]["enum"] = [t for t in TASKS if t not in ("report","analysis_report") or t in allowed]
    if allowed == ("analysis_report",):
        choice["maxItems"] = 1
        props["task"]["enum"] = ["analysis_report"]
        props["topics"] = {"type":"array","items":{"type":"string","enum":[k for k in TOPICS if k!="report"]}}
        choice["items"]["required"].append("topics")
    if not allowed:
        props["topic"]["enum"] = [t for t in TOPICS if t!="report"]
    return fmt


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    task: str
    topic: str
    fields: list[str]
    topics: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def allowed(self):
        if self.task not in TASKS or self.topic not in TOPICS or set(self.fields)-FIELDS.keys():
            raise ValueError("unknown choice")
        if self.topics and (self.task != "analysis_report" or set(self.topics) - (TOPICS.keys() - {"report"})):
            raise ValueError("invalid report domains")
        return self


class Ballot(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    choices: list[Candidate] = Field(min_length=1,max_length=4)


def options(items, message):
    """Validate provider choices. Never infer missing fields or invent an unrelated task."""
    raw = "".join(p.get("text", "") for item in items if item.get("type") == "message"
                  for p in item.get("content", []) if p.get("type") == "output_text")
    try:
        rows = Ballot.model_validate_json(raw).choices
    except ValueError:
        return {}
    choices = {}
    allowed = report_tasks(message)
    creating = allowed == ("analysis_report",)
    for row in rows:
        if creating and row.task != "analysis_report":
            continue
        if row.task in ("report","analysis_report") or row.topic=="report":
            if row.task not in allowed:
                continue
            choices[TASKS[row.task]] = dict(task=row.task,topic=row.topic,fields=list(dict.fromkeys(FIELDS[k] for k in row.fields)))
            if row.topics:
                choices[TASKS[row.task]]["topics"] = list(dict.fromkeys(row.topics))
            allowed = ()
            continue
        label = TOPICS[row.topic]+" "+TASKS[row.task]
        if row.task=="read" and row.topic=="sales" and re.search("비교|대비",message):
            label = "기간별 매출 비교"
        choices.setdefault(label,dict(task=row.task,topic=row.topic,
                                      fields=list(dict.fromkeys(FIELDS[k] for k in row.fields))))
    return choices


def guide_for(message):
    tasks = report_tasks(message)
    if tasks == ("analysis_report",):
        return ("새 보고서 한 건에 필요한 자료 분야를 topics에 빠짐없이 묶는다. topic은 핵심 분야 하나다. "
                "여러 지표는 택일할 업무가 아니다. 매출은 sales, 방문·재방문율은 visits, 예약은 booking, "
                "웨이팅은 queue, 메뉴별 판매는 pos다. fields에는 실제로 빠진 필수 조건만 담는다. "
                "기재된 기간·현재 매장·출력 형식은 재질문하지 않는다.")
    return GUIDE if tasks else READ_GUIDE


def confirmation(choices):
    if not choices or len(choices) != 1:
        return None
    label, row = next(iter(choices.items()))
    if row["fields"] or row["task"] not in ("read", "analysis", "analysis_report", "report"):
        return None
    if row["task"] == "analysis_report":
        labels = {"visits":"방문·재방문", "pos":"주문·판매"}
        areas = [labels.get(t, TOPICS[t]) for t in row.get("topics", ()) if t in TOPICS]
        subject = ", ".join(areas) if areas else "요청하신 내용"
        return f"{subject}에 대해 한 건의 분석 보고서로 작성할까요? 맞으면 ‘네’, 아니라면 원하는 내용을 구체적으로 알려주세요."
    return f"‘{label}’ 업무가 맞나요? 맞으면 ‘네’, 아니라면 원하는 내용을 구체적으로 알려주세요."


CLARIFY = "clarify_merchant_request"


def clarification_tool(message):
    return dict(type="function", name=CLARIFY, strict=True,
                description="Only for missing mandatory input or mutually exclusive interpretations. Never split a combined deliverable. Call alone.",
                parameters=format_for(message)["format"]["schema"])


def clarification(items, message):
    if len(items)!=1:
        return {}
    content = [{"type":"output_text","text":items[0].get("arguments","")}]
    return options([dict(type="message",content=content)],message)


def question(choices):
    if not choices:
        return "어떤 결과를 원하시나요? 확인할 내용이나 필요한 작업을 알려주세요."
    return confirmation(choices) or QUESTION


def filter_history(messages):
    """Apply current choice policy to old cards without changing persisted conversations."""
    question = ""
    for row in messages:
        if row.get("role") == "user":
            question = row.get("content") or ""
            continue
        views = row.get("read_views") or []
        if any(v.get("kind") == "merchant_choices" for v in views):
            kept = []
            for view in views:
                if view.get("kind") != "merchant_choices":
                    kept.append(view)
                    continue
                allowed = {TASKS[t] for t in report_tasks(question)}
                choices = []
                for option in view.get("choices", []):
                    label = option.get("label", "")
                    if "보고서" in label:
                        if label not in allowed:
                            continue
                        allowed.clear()
                    choices.append(option)
                if choices:
                    kept.append({**view, "choices": choices})
                elif row.get("content") == QUESTION:
                    row["content"] = "원하시는 업무를 채팅창에 입력해 주세요."
            row["read_views"] = kept
        question = ""


def selection(previous, message, *, original=""):
    choices = previous.get("merchant_choices", {})
    label, *values = message.strip().splitlines() or [""]
    if (previous.get("choice_question") and confirmation(choices) and original
            and re.fullmatch(r"(?:네|예|응|맞아|맞아요|맞습니다|그래|진행해|진행해줘|그렇게해줘)[. !]*", "".join(message.split()))):
        label = "업무 선택 · " + next(iter(choices))
        values = []
    if not label.startswith("업무 선택 · "):
        return None
    row = choices.get(label.removeprefix("업무 선택 · "))
    if not row or len(values) != len(row["fields"]):
        return None
    if row.get("task") in ("report", "analysis_report") or row.get("topic") == "report" or "보고서" in label:
        if row.get("task") not in report_tasks(original) or label != "업무 선택 · " + TASKS[row["task"]]:
            return None
    for field, value in zip(row["fields"], values):
        if not value.startswith(field+" · ") or not value[len(field)+3:].strip():
            return None
    return row


def rolling_days(text):
    """Only plain, consecutive equal-day sales comparisons. Keep explicit ranges intact."""
    text = "".join(text.split())
    match = re.search(r"최근(\d{1,2})일", text)
    if not match or "매출" not in text or not re.search("비교|대비|증감", text):
        return None
    days = int(match[1])
    if not 1 <= days <= 91 or any(int(n) != days for n in re.findall(r"(\d+)일", text)):
        return None
    if re.search(r"월|연도|전년|작년|주말|평일|영업일|부터|까지|\d[-./]\d|시간대|객단가|상품|메뉴|고객|지점|원인|전략|분석|보고서|저장|예약|방문|주문|쿠폰|변경|취소", text.replace("어제까지","").replace("오늘까지","")):
        return None
    return days


def rolling(text, today):
    days = rolling_days(text)
    if not days:
        return {}
    text = "".join(text.split())
    end = today if re.search("오늘(?:을)?(?:까지|포함(?!하지않|하지말|빼))", text) else today - timedelta(days=1)
    return dict(start_date=(end-timedelta(days=days-1)).isoformat(), end_date=end.isoformat())


def only_today_and_payments(text):
    """A conservative completion check after both reads. Leave extra requests expandable."""
    parts = re.split(r"(?:알려주고|보여주고|(?<=비교)하고|그리고|[;,\n])\s*",text)
    if len(parts) != 2:
        return False
    today = r"오늘\s*예약\s*(?:현황|건수|수)(?:을|를|도)?(?:\s*(?:알려줘|보여줘))?[.?! ]*"
    return any(re.fullmatch(today, part.strip()) and rolling_days(parts[1-i])
               for i,part in enumerate(parts))


def payment_window(text, today):
    """Bind only a self-contained rolling comparison to the payment tool."""
    window = rolling(text,today)
    if window:
        return window
    clauses = re.split(r"(?:알려주고|보여주고|(?<=비교)하고|그리고|[;,\n])\s*",text)
    if len(clauses)>1 and sum("매출" in c for c in clauses)==1:
        part = next(c for c in clauses if "매출" in c)
        if re.search(r"(?:어제까지|오늘까지|오늘\s*포함)",part):
            return rolling(part,today)
    return {}


def local_facts(result):
    p = result["period"]
    first, last = date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"])
    facts = {k:v for k,v in result.items() if k not in ("previous_start","previous_end")}
    facts["previous_period"] = dict(start_date=(first-(last-first)-timedelta(days=1)).isoformat(),
                                   end_date=(first-timedelta(days=1)).isoformat(), timezone=p["timezone"])
    return facts
