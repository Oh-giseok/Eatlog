"""Explicit merchant file commands. Only the server chooses the snapshot and owner."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

TOOL = "save_conversation_report"
FORMATS = {"pdf":"pdf", "word":"docx", "워드":"docx", "docx":"docx", "json":"json"}
FORMAT_WORD = re.compile(r"pdf|word|워드|docx|json", re.I)


FileFormat = Literal["pdf", "docx", "json"]
SUPPORTED = ("pdf", "docx", "json")


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["current_analysis", "previous_report"]
    selection: Literal["explicit", "all", "missing", "choose"]
    formats: list[FileFormat] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_selection(self):
        if (self.selection == "explicit") != bool(self.formats) or len(set(self.formats)) != len(self.formats):
            raise ValueError("Specify unique formats only for explicit selection")
        return self


class ContextSaveRequest(SaveRequest):
    formats: list[FileFormat] = Field(max_length=3, description="Empty unless selection is explicit.")
    needs_analysis: bool = Field(
        description="True if a new period, topic or analysis must be read before saving. "
                    "False only to export existing findings. Prefer plan_analysis_report for new analysis.")


def intent(text):
    message = text.strip().lower()
    if not (FORMAT_WORD.search(message) or re.search(r"보고서|리포트|파일|저장본", message)):
        return None
    if re.search(r"하지\s*마|말아|않|말고|방법|어떻게|가능한지|기능을|예시|예문|인용", message):
        return None
    if not re.search(r"저장해|만들어|생성해", message) and re.search(r"다운로드|내려\s*받|보여|보자|찾아|열어|불러|조회", message) and re.search(r"저장한|저장된|저장해\s*둔|보관한|저장본|지난번|아까|이전|다시|기존|다운로드|내려\s*받", message):
        return "list"
    # The local shortcut accepts only a complete, unqualified command. Compound
    # sentences, references, exclusions and implicit formats need semantic routing.
    token = FORMAT_WORD.pattern
    multiple = re.fullmatch(rf"((?:{token})(?:(?:\s*(?:와|과|랑|하고|및|,|·|/)\s*)(?:{token}))+)"
                            r"(?:으로|로)?\s*저장해\s*(?:줘|주세요)[.!\s]*", message)
    if multiple:
        formats = list(dict.fromkeys(FORMATS[v] for v in FORMAT_WORD.findall(multiple[1])))
        return SaveRequest(target="current_analysis", selection="explicit", formats=formats)
    direct = re.fullmatch(
        r"(?:(?:지금까지 분석한 내용[을]?|이 내용[을]?|분석한 내용[을]?|분석 보고서[를]?)\s*)?"
        r"(?:(pdf|word|워드|docx|json)\s*)?(?:보고서|파일)?(?:로|으로)?\s*"
        r"(?:저장해|만들어)\s*(?:줘|주세요)[.!\s]*", message)
    if direct:
        return FORMATS[direct[1]] if direct[1] else "choose"
    return None


def search_options(text):
    formats = {FORMATS[v.lower()] for v in FORMAT_WORD.findall(text)}
    quoted = re.search(r"""["'“‘]([^"'”’]{1,100})["'”’]""", text)
    title = re.search(r"([가-힣A-Za-z0-9 ]{1,100}?)\s*(?:보고서|리포트)",text)
    description = title[1] if title else ""
    description = re.sub(r"(?:저장|보관|분석|생성|작성)(?:해\s*둔|했던|해놓은|한|된)|지난번에?|저번|아까|이전|기존|오늘|어제|다시|(?:이|현재|이번)\s*대화(?:에서|의)?|내가|제가", " ",description)
    description = FORMAT_WORD.sub(" ",description)
    words = [w for w in description.split() if w not in {"이","그","에","내","제","좀","된","전에"}]
    topics = re.findall(r"매출|웨이팅|방문|예약|고객|메뉴|이벤트|환불|판매|운영",text)
    return {"format":next(iter(formats)) if len(formats)==1 else None,
            "query":quoted[1] if quoted else " ".join(words or dict.fromkeys(topics)),
            "download":bool(re.search(r"다운로드|내려\s*받",text)),
            "day":next((d for d in ("오늘","어제") if d in text),None),
            "current_only": bool(re.search(r"(?:이|현재|이번)\s*대화",text))}

def follow_up(text, previous):
    """Resolve elliptical replies only against the immediately preceding server card."""
    value = text.strip().lower().rstrip(".!? ")
    if previous.get("kind") == "choose":
        match = re.fullmatch(r"(pdf|word|워드|docx|json)(?:으로|로|요|로요|으로요)?", value)
        if match:
            return FORMATS[match[1]]
    if previous.get("kind") in ("list", "saved") and re.fullmatch(
        r"(?:(?:그중|그|그거|그걸|그것|이걸|이거|해당)\s*)?(?:파일|보고서|pdf|word|워드|docx|json)?"
        r"(?:만|을|를|로)?\s*(?:다시\s*)?(?:보여|열어|찾아|다운로드해|내려받아)\s*(?:줘|주세요)", value
    ):
        return "list"
    return None
