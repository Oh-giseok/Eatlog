"""Best-effort minimization at the external-model boundary, scoped to one request."""
import json
import re
import unicodedata
from uuid import uuid4

EMAIL = re.compile(r'(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}')
PHONE = re.compile(r'(?<!\d)(?:\+82[- .]?)?0?1[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)')
SECRET = re.compile(r'(?i)(?:bearer\s+\S+|(?:sk-|tvly-)[A-Za-z0-9_-]{12,}|(?:api[_ -]?key|access[_ -]?token|password|authorization)\s*[:=]\s*\S+)')
UUID_PATTERN = re.compile(r'(?i)(?<![0-9a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f])')
PRIVATE_KEYS = {'email','phone','contact_phone','phone_cipher','phone_lookup_hash','contact_snapshot',
                'contact_name_snapshot','account_id','current_account_id','booked_by_account_id',
                'requested_by_account_id','author_account_id','body','note','token','password','api_key',
                'customer_label','customer_labels','display_labels'}


PRIVATE_KEYS.update({
    "customer_name", "staff_name", "employee_name", "contact_name", "booker_name",
    "real_name", "full_name", "email_address", "phone_number", "mobile", "contact",
    "invite_token", "invitation_token", "access_token", "refresh_token", "authorization",
    "database_url", "connection_string", "client_secret", "secret", "address_detail",
    "customer_memo", "internal_note", "consultation", "raw_record", "raw_payload",
    "approval_token", "request_key", "password_hash", "private_key",
    "invitation_code", "invite_code", "auth_token", "session_token", "secret_key",
    "customer_phone", "contact_email", "raw_order", "raw_reservation", "raw_waitlist",
    "social_security_number", "birth_date", "date_of_birth", "phone_last4", "phone_last_four",
    "contact_name", "customer_display_name", "employee_display_name", "staff_display_name",
    "personal_data", "chat_transcript", "consultation_text", "staff_email", "customer_email",
})
CREDENTIAL = re.compile(
    r"(?i)(?:[a-z][a-z0-9+.-]*://[^\s/]+:[^@\s]+@\S+|"
    r"(?:초대\s*(?:코드|토큰)|인증\s*(?:번호|토큰)|비밀번호|(?:invite|refresh|access|auth)[_ -]?token|"
    r"client[_ -]?secret|database[_ -]?url|api[_ -]?key)\s*[:=]?\s*[a-z0-9_./+=:-]+|"
    r"eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+)")
LANDLINE = re.compile(r"(?<!\d)(?:0|\+82[- .]?)(?:2|[3-6]\d|70)[- .]?\d{3,4}[- .]?\d{4}(?!\d)")
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_FIELD = re.compile(r"[^a-z0-9가-힣]")


def canonical_text(value):
    # Check compatibility forms without rewriting ordinary prices, units or names.
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", value))


def _field(key):
    return _FIELD.sub("", canonical_text(str(key)).casefold())


_PRIVATE_FIELDS = {_field(k) for k in PRIVATE_KEYS} | {
    "contactname", "phonehash", "customermobile", "staffphone", "emailaddress",
    "직원명", "고객명", "연락처", "전화번호", "이메일", "상담원문", "초대토큰",
}
_PERSON_IDS = {"customerid", "employeeid", "staffid", "customerref", "accountid", "memberid"}
_PERSON_FIELDS = {"name", "displayname", "memo", "nickname", "이름", "성명"}
_PERSON_OBJECTS = {"customer", "employee", "staff", "booker", "member", "account",
                   "customers", "employees", "members", "contacts", "guest", "guests"}
_PERSON_DETAILS = {"profile", "identity", "personal", "details"}
PERSON = re.compile(
    r"(?:고객|직원|회원|예약자)\s*(?:성명|실명|이름)(?:은|는|이|가)?[\s:=]+(?P<explicit>[가-힣]{2,4}?)(?=님|씨|인데|이고|[은는의이가]?(?:\s|$|[,:;]))"
    r"|(?<![가-힣])(?P<name>[가-힣]{2,4})(?=님(?:\s|[의은이을과]|$)|\s*(?:고객|직원|회원|예약자)(?:님|의|에게|은|이|을|\s|$))"
    r"|(?:고객|직원|회원|예약자)(?:\s*(?:성명|실명|이름))?[\s:=]+(?P<label>[가-힣]{2,4})"
    r"(?=님|씨|의\s|에게|\s+(?:방문|예약|웨이팅|연락처|전화|결제|주문|검색|조회))")
NON_NAMES = frozenset("고객 직원 회원 예약자 사장 관리자 대표 점주 신규 기존 방문 예약 단골 익명 매장 우리 오늘 최근 현재 전체 등록 해당 선택 확인 이용 모든 재방문 대기 추가 채용 신규고용 평일 주말 시간대별 잠재 주요 일반 외국인 외부 할인 시간제 야간 근무 매출 특성별 재방문율".split())


class ModelBoundary:
    def __init__(self):
        self._aliases = {}
        self._reverse = {}
        self._people = {}

    def minimize_text(self, value):
        normalized = canonical_text(value)
        if normalized != value and any(p.search(normalized) for p in
                (CREDENTIAL, EMAIL, PHONE, LANDLINE, SECRET, PERSON, UUID_PATTERN)):
            value = normalized
        value = re.sub(r"(?:고객\s*상담|문의|예약|웨이팅)\s*(?:내용|원문)\s*[:：][^\n;]+",
                       "[개별 기록 생략]", value)
        value = re.sub(r"(?i)(?:고객|직원|매장|사용자)\s*(?:ID|식별자)\s*[:=]?\s*[a-z0-9_-]+",
                       "[내부 식별자]", value)
        value = CREDENTIAL.sub('[보호된 인증정보]', value)

        def person(m):
            name = m.group("explicit") or m.group("name") or m.group("label")
            # Negative connective before a role noun, e.g. "...하지 않고 고객...".
            # An explicitly labelled name, title or known alias still takes precedence.
            if (m.group("name")=="않고" and re.search(r"지\s+$", value[:m.start()])
                    and re.match(r"\s+(?:고객|직원|회원|예약자)(?!님)",value[m.end():])):
                return m[0]
            if not m.group("explicit") and (name in NON_NAMES or name.startswith("인물")):
                return m[0]
            if name not in self._people:
                # Keep the 12-hex reference contract but break up digit runs so
                # subsequent phone scrubbing cannot corrupt a generated alias.
                token = uuid4().hex
                ref = "인물_" + token[:6] + "a" + token[6:11]
                self._people[name] = ref
                self._reverse[ref] = name
            return m[0][:-len(name)] + self._people[name]

        value = PERSON.sub(person, value)
        for name, ref in self._people.items():
            value = re.sub(r"(?<![가-힣])" + re.escape(name) + r"(?=님|의|에게|씨|[^가-힣]|$)", ref, value)
        value = SECRET.sub('[보호된 인증정보]', value)
        value = EMAIL.sub('[이메일]', value)
        def alias(match):
            actual=match.group(0)
            if actual in self._reverse:
                return actual
            if actual not in self._aliases:
                name=str(uuid4())
                self._aliases[actual]=name
                self._reverse[name]=actual
            return self._aliases[actual]
        # Redact phones only outside UUID spans: a UUID segment can otherwise
        # accidentally match a phone number and corrupt the reference.
        def phones(text):
            return LANDLINE.sub('[전화번호]', PHONE.sub('[전화번호]', text))

        parts=[]; offset=0
        for match in UUID_PATTERN.finditer(value):
            parts.append(phones(value[offset:match.start()]))
            parts.append(alias(match)); offset=match.end()
        parts.append(phones(value[offset:]))
        return ''.join(parts)

    def minimize(self, value, *, personal=False):
        if isinstance(value,dict):
            fields = {k:_field(k) for k in value}
            individual = personal or bool(_PERSON_IDS.intersection(fields.values()))
            return {k:self.minimize(value[k], personal=field in _PERSON_OBJECTS or
                                    (individual and field in _PERSON_DETAILS))
                    for k,field in fields.items() if field not in _PRIVATE_FIELDS
                    and not (individual and field in _PERSON_FIELDS)}
        if isinstance(value,(list,tuple)):
            return [self.minimize(x, personal=personal) for x in value]
        return self.minimize_text(value) if isinstance(value,str) else value

    def responses(self, payload):
        """Scrub dynamic Responses fields again, including model-generated call echoes."""
        def clean(item):
            if not isinstance(item, dict):
                return self.minimize(item)
            result = dict(item)
            for key in ("arguments", "output"):
                if key not in result:
                    continue
                if isinstance(result[key], str):
                    try:
                        parsed = json.loads(result[key])
                    except ValueError:
                        # A malformed tool echo cannot be safely filtered by field.
                        result[key] = "{}" if key == "arguments" else self.minimize_text(result[key])
                    else:
                        result[key] = json.dumps(self.minimize(parsed), ensure_ascii=False)
                else:
                    result[key] = self.minimize(result[key])
            for key in ("content", "summary", "text"):
                if key in result:
                    result[key] = self.minimize(result[key])
            return result
        # Instructions are server-authored. Dynamic context is minimized at insertion.
        return {**payload,
                "input": (self.minimize_text(payload["input"]) if isinstance(payload["input"], str)
                          else [clean(item) for item in payload["input"]])}

    def restore_references(self, value):
        if isinstance(value,dict): return {k:self.restore_references(v) for k,v in value.items()}
        if isinstance(value,list): return [self.restore_references(x) for x in value]
        if isinstance(value,str):
            return self._reverse.get(value,value)
        return value


_INTERNAL_CLAUSE = re.compile(
    r"(?:고객|직원|회원|예약자)\s*(?:이름|성명|연락처|전화번호|개인정보|메모|명단|이메일|방문\s*(?:내역|기록)|결제\s*이력)"
    r"|(?:매출|원가|결제액|급여|인건비)\s*(?:[은는이가]|[:：])?\s*[\d,]+"
    r"|(?:예약|웨이팅|주문|상담|결제|방문)\s*(?:원문|상세\s*기록)"
    r"|(?:매장|고객|직원|회원|예약|주문|사용자)\s*(?:ID|식별자|초대\s*(?:코드|토큰))"
    r"|(?:개인정보|비공개\s*(?:계약|정보|매출|원가))"
    r"|\b(?:customer|staff|employee|store|account|order|reservation|user)[_-]?(?:id|name|email|phone)\b", re.I)


def public_request(message):
    """Select separable public clauses locally. The result still needs Plan validation."""
    message = canonical_text(message)
    boundary = ModelBoundary()
    clauses = re.split(
        r"(?:[;\n]|[.!?]\s+|,\s+|(?:확인하고|조회하고|참고하고|확인한 뒤|그리고|별도로|바탕으로|"
        r"참고해서|제외하고|활용해서|비교해서|살펴보고|조회한 뒤|확인한 후|검토한 뒤)\s+|"
        r"(?<=내역)과\s+|(?<=기록)과\s+|(?<=이력)과\s+|(?<=원)과\s+)",
        message)
    # Learn local aliases before evaluating clauses, regardless of mention order.
    boundary.minimize_text(message)
    keep = []
    for clause in clauses:
        if boundary.minimize_text(clause) != clause or _INTERNAL_CLAUSE.search(clause):
            continue
        keep.append(clause)
    if len(keep) == len(clauses):
        return message
    # Do not let compact-token matching join pieces across a withheld clause.
    return " ; ".join(part for part in keep if part.strip()).strip()
