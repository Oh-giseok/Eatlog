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


# Recognize grammatical modifiers only in generated advice. User input,
# outbound payloads, explicit names and previously resolved people stay protected.
_ADVICE_MODIFIER = re.compile(
    r"(?:가격|원가|근거|비용|수익|가치|매출|품질|수요|구성|조건|효과|위험|예산|혜택|부담|서비스)(?:과|와|은|는|이|가|도|을|를|으로|로)?"
    r"|(?:비교|고려|검토|선택|판단|분석|조정|유지|인상|인하)(?:해|한|하는)"
    r"|고르는|많아|찾는|찾아온|늘어난|구매한|방문한"
)


def _coordinated_metric(match):
    """Parallel metric nouns can match either side of the role detector."""
    word = match["name"] or match["label"]
    if not word or not word.endswith(("과", "와")):
        return False
    following = match.string[match.end():]
    if match["label"]:
        return bool(re.match(r"\s+\S+\s+수(?:[를가의는도]|[.,\s]|$)", following))
    return (bool(re.search(r"(?:수|량|률|율|액|비)[과와]$", word))
            and bool(re.match(r"\s+(?:고객|직원|회원|예약자)\s", following)))


def _advice_context(match, labels):
    """Use syntax in generated prose only. No inference from a bare surname."""
    name = match["name"]
    if not name or not re.match(r"\s+(?:고객|직원|회원|예약자)(?!님)", match.string[match.end():]):
        return False
    before = match.string[:match.start()]
    following = match.string[match.end():]
    # Parallel subordinate clauses or coordinated capacity and demand.
    # Require both the preceding verb form and a following generic subject.
    if name.endswith(("는지와","은지와","는지나")) and re.search(r"(?:돼|되어|고|어|아)\s+$",before):
        return bool(re.match(r"\s+(?:고객|직원|회원|예약자)[이가]\s+",following))
    if re.search(r"[을를]\s+\S*을\s+$",before) and re.fullmatch(r"여유[나와]",name):
        return bool(re.match(r"\s+(?:고객|직원|회원)\s+(?:반응|수요|부담|만족도)",following))
    if re.match(r"\s+고객을\s+\S+", following):
        if name=="민감" and before.rstrip().endswith("가격"):
            return True
        if name.endswith("에") and before.strip() and _ADVICE_MODIFIER.fullmatch(name[:-1]):
            return True
    if re.search(r"지\s+$", before) and re.fullmatch(r"않(?:아도|더라도|으면서|아야|으면|지만)", name):
        return True
    if re.search(r"\S+\s+\S+\s+$", before) and name in ("또는", "혹은", "그리고", "및"):
        return bool(re.match(r"\s+(?:고객|회원|직원)\s+\S+", following))
    # Only aggregate language in generated advice. Known names and honorifics
    # have already been excluded by the caller and the role check above.
    if re.match(r"\s+고객[의이가은도]?\s+(?:반응|가치|이탈|수요|유입|만족도|주문|구매|방문)",following):
        if name.endswith("하면") or name=="먼저" or (name=="민감" and before.rstrip().endswith("가격")):
            return True
    if name in labels or _ADVICE_MODIFIER.fullmatch(name):
        return True
    if re.search(r"\d$", before):
        return bool(re.fullmatch(r"(?:만?원|건|개|명|회|배)(?:으로|로|을|를|과|와|에|에서)?", name))
    # A condition/concession with a subject or object, or a nominal topic
    # qualified by an aggregate heading. Keep isolated identity-like tokens.
    if re.search(r"[이가을를]\s+(?:[가-힣]+\s+)?$", before):
        if name.endswith(("면", "면서", "거나", "하는", "되는", "했던", "도록", "하지", "해도")):
            return True
        if name.endswith("서") and len(name) >= 3:
            # Conjugated vowel before the connective (including contractions).
            return unicodedata.normalize("NFD", name[-2])[-1] in "ᅡᅥᅢᅧᅪᅯ"
    if name.endswith(("은", "는")) and len(name) >= 3 and before.strip():
        from .research_evidence import COMPONENTS
        return (name[:-1] in labels or name[:-1] in COMPONENTS
                or bool(_ADVICE_MODIFIER.fullmatch(before.split()[-1])))
    return False


class ModelBoundary:
    def __init__(self):
        self._aliases = {}
        self._reverse = {}
        self._people = {}
        self._advice_people = None
        self._display_labels = ()

    def pin_advice_people(self):
        """Keep user/history aliases. Model echoes can introduce spurious name candidates."""
        self._advice_people = set(self._people)

    def _alias_person(self, name):
        if name not in self._people:
            # Keep the 12-hex reference contract but break up digit runs so
            # subsequent phone scrubbing cannot corrupt a generated alias.
            token = uuid4().hex
            ref = "인물_" + token[:6] + "a" + token[6:11]
            self._people[name] = ref
            self._reverse[ref] = name
        return self._people[name]

    def display(self, value, *, labels=()):
        """Keep trusted identities, isolate speculative tool aliases from rendered advice."""
        output = ModelBoundary()
        output._display_labels = labels
        known = self._advice_people if self._advice_people is not None else self._people
        output._people = {k: v for k, v in self._people.items() if k in known}
        output.pin_advice_people()
        # Resolve explicit names before rendering any field, independent of card order.
        def collect(item):
            if isinstance(item, str):
                for match in PERSON.finditer(canonical_text(item)):
                    name = match["explicit"] or match["label"]
                    if name and not _coordinated_metric(match):
                        output._advice_people.add(name)
                        output._alias_person(name)
            elif isinstance(item, (list, tuple, dict)):
                for child in item.values() if isinstance(item, dict) else item:
                    collect(child)
        collect(value)
        return output.minimize(value, advice=True)

    def minimize_text(self, value, *, advice=False):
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
            known = self._people if self._advice_people is None else self._advice_people
            metric = _coordinated_metric(m)
            if advice and name not in known and (metric or _advice_context(m, self._display_labels)):
                return m[0]
            if self._advice_people is not None and (m.group("explicit") or (m.group("label") and not metric)
                    or value[m.end():].lstrip().startswith(("님", "고객님", "직원님", "회원님", "예약자님"))):
                self._advice_people.add(name)
            # Negative connective before a role noun, e.g. "...하지 않고 고객...".
            # An explicitly labelled name, title or known alias still takes precedence.
            if (name not in known and m.group("name")=="않고" and re.search(r"지\s+$", value[:m.start()])
                    and re.match(r"\s+(?:고객|직원|회원|예약자)(?!님)",value[m.end():])):
                return m[0]
            if not m.group("explicit") and (name in NON_NAMES or name.startswith("인물")):
                return m[0]
            return m[0][:-len(name)] + self._alias_person(name)

        value = PERSON.sub(person, value)
        for name, ref in self._people.items():
            if advice and self._advice_people is not None and name not in self._advice_people:
                # A weak role match protects that span only. Never rewrite unrelated fields.
                continue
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

    def minimize(self, value, *, personal=False, advice=False):
        if isinstance(value,dict):
            fields = {k:_field(k) for k in value}
            individual = personal or bool(_PERSON_IDS.intersection(fields.values()))
            return {k:self.minimize(value[k], advice=advice, personal=field in _PERSON_OBJECTS or
                                    (individual and field in _PERSON_DETAILS))
                    for k,field in fields.items() if field not in _PRIVATE_FIELDS
                    and not (individual and field in _PERSON_FIELDS)}
        if isinstance(value,(list,tuple)):
            return [self.minimize(x, personal=personal, advice=advice) for x in value]
        return self.minimize_text(value, advice=advice) if isinstance(value,str) else value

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
                        result[key] = json.dumps(self.minimize(parsed), ensure_ascii=False, separators=(",",":"))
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
