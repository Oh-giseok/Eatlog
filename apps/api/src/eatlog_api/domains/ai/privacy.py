"""Best-effort minimization at the external-model boundary, scoped to one request."""
import json
import re
import unicodedata
from uuid import uuid4

from .report_fields import AGGREGATE_BASES, BASIS_LABELS, CALENDAR_LABELS, GROUPS, fixed_text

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
DETAIL_ADDRESS = re.compile(
    r"(?<!\w)(?:[가-힣0-9·]{2,}(?:대로|로|길)\s*\d+(?:-\d+)?|[가-힣]+동\s*\d+(?:-\d+)?번지|\d+동\s*\d+호)"
    r"(?=\s|$|[.,;!?]|번지|[에의을를])(?:\s*\d+(?:동|호|층))*")
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_FIELD = re.compile(r"[^a-z0-9가-힣]")


def canonical_text(value):
    # Check compatibility forms without rewriting ordinary prices, units or names.
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", value))


def contains_sensitive_scalar(text):
    """For closed public query/URL grammars. Not a free-text identity check."""
    return any(pattern.search(text) for pattern in
               (CREDENTIAL, DETAIL_ADDRESS, EMAIL, LANDLINE, PHONE, SECRET, UUID_PATTERN))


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
    # Explicit name fields are stronger evidence than proximity to a role.
    r"(?:(?:고객|직원|회원|예약자|담당자)\s*(?:성명|실명|이름|명)(?:은|는|이|가)?[\s:=：]+"
    r"|(?:^|[\n;,])\s*(?:성명|실명|이름)\s*[:=：]\s*)"
    r"""['"‘“]?(?P<explicit>[가-힣]{2,12}?)(?=님|씨|입니다|이에요|예요|인데|이고|[은는의이가]?(?:$|[^\w]))"""
    r"|(?<![가-힣])(?P<name>[가-힣]{2,4})(?=님(?:\s|[의은이을과]|$)|\s*(?:고객|직원|회원|예약자)님)"
    r"|(?:고객|직원|회원|예약자)(?:\s*(?:성명|실명|이름))?[\s:=]+(?P<label>[가-힣]{2,4})"
    r"(?=님|씨|의\s|에게|\s+(?:방문|예약|웨이팅|연락처|전화|결제|주문|검색|조회))")
NON_NAMES = frozenset("고객 직원 회원 예약자 사장 관리자 대표 점주 신규 기존 방문 예약 단골 익명 매장 우리 오늘 최근 현재 전체 등록 해당 선택 확인 이용 모든 재방문 대기 추가 채용 신규고용 평일 주말 시간대별 잠재 주요 일반 외국인 외부 할인 시간제 야간 근무 매출 특성별 재방문율".split())


# The identity scan is independent of bare role proximity. In particular
# a role in a sentence must not consume a following explicit name field.
_ROLE_PREFIX = re.compile(
    r"(?<![가-힣])(?P<name>[가-힣]{2,4})(?=\s*(?:고객|직원|회원|예약자)(?:님|의|에게|은|이|을|\s|$))")


_ROLE_NOUNS = frozenset("반응 가치 이탈 수요 유입 만족도 주문 구매 방문".split())


def _aggregate_label(match):
    # A genitive metric after a role is not a labelled identity. Never apply to
    # explicit name fields, colon-delimited records or honorifics.
    label = match["label"]
    if not label or not re.fullmatch(r"(?:고객|직원|회원|예약자)\s+[가-힣]+", match[0]):
        return False
    following = match.string[match.end():]
    if following.startswith("의 ") and label in (_ROLE_NOUNS | NON_NAMES):
        return True
    # The role can also start a second PERSON match. A complete, server-defined
    # count metric followed by a grammatical particle is a single phrase.
    if not following.startswith(" "):
        return False
    return label.endswith(("는","가","를","의","와","도")) and match[0][:-1] in _COUNT_METRICS


def _strong_identity(match):
    """Explicit fields and honorifics bind across fields. A nearby role alone never does."""
    if match["explicit"]:
        return match["explicit"]
    if match["label"]:
        if _aggregate_label(match) or (match["label"].endswith(("과","와"))
                and re.match(r"\s+\S+\s+수(?:[를가의는도]|[.,\s]|$)", match.string[match.end():])):
            return None
        return match["label"]
    # PERSON can match both the name and the following role title.
    # The second span is not another person (explicit name fields win above).
    if match["name"].removesuffix("님") in ("고객","직원","회원","예약자","사장","점주","관리자","대표"):
        return None
    if match["name"] in NON_NAMES and not match.string[match.end():].startswith("님"):
        return None
    return match["name"]


# Only derive counted groups from static descriptions owned by the server.
# A record or model cannot add a term by naming a field "basis".
_COUNTED_GROUP = re.compile(r"(?<![가-힣])[가-힣]+\s+(?:고객|직원|회원|예약자)\s+수")
_GROUP_LABELS = frozenset(m[0] for text in AGGREGATE_BASES for m in _COUNTED_GROUP.finditer(text))
_NAME_FIELDS = _PERSON_FIELDS - {"memo"} | {"고객명", "직원명", "contactnamesnapshot", "customername",
                                         "contactname", "bookername", "staffname", "employeename",
                                         "customerdisplayname", "employeedisplayname", "staffdisplayname"}
_ANALYSIS_FIELDS = frozenset("""
    action goal proposal measure stopcondition costorrisk benefithypothesis opportunitycost
    check option test testagainst hypothesis risk riskhypothesis baseline trial monitor
    indicator label counterargument constraint comparisonperiod changedconditions constraints
    rationale paragraphdraft recommendation reason
""".split())


_COUNT_METRICS = frozenset(label.split(" ",1)[1] for label in _GROUP_LABELS)
_PERIOD_HEADS = frozenset(label.split()[0] for label in CALENDAR_LABELS)


# Local, bounded exclusions for a *bare* title match. Never applied to
# personal records, named fields, honorifics or already identified people.
_MEASURE_ROOT = re.compile(r"[가-힣]*(?:건수|횟수|수량|금액|비율|총액|량|액|률|율)")
_MEASURE = re.compile(_MEASURE_ROOT.pattern + "[는은이가와과]")
_ANALYSIS_TOKEN = re.compile(
    r"(?:가격|원가|근거|비용|수익|가치|매출|품질|수요|구성|조건|효과|위험|예산|혜택|부담|서비스)(?:과|와|은|는|이|가|도|을|를|으로|로|이나|나)?"
    r"|(?:비교|고려|검토|선택|판단|분석|조정|유지|인상|인하)(?:해|한|하는|하면|해도)"
    r"|고르는|많아|찾는|찾아온|늘어난|구매한|방문한"
    r"|(?:있|없)(?:는|어도|으면|지만|이도|이는)|않(?:은|는|고|아도|더라도|으면서|아야|으면|지만)"
)
_METRIC_ROOTS = NON_NAMES | _ROLE_NOUNS | _PERIOD_HEADS | frozenset(
    word for label in (*BASIS_LABELS.values(), *GROUPS.values(), *AGGREGATE_BASES) for word in label.split() if word.isalpha()
)


def _bare_role_risk(match, labels, *, generated):
    """Default to masking an unverified role contact. No sentence classification."""
    word = match["name"]
    tail = match.string[match.end():]
    if not tail[0].isspace() or tail.lstrip().startswith(("고객님","직원님","회원님","예약자님")):
        return True
    # The match may start inside a numbered object or immediately after
    # its party size. Require both a numeric anchor and an object particle.
    before = match.string[:match.start()]
    if (word in ("번을", "명을") and re.search(r"(?<!\S)\d+$", before)
            or word in ("예약을", "대기를") and re.search(r"(?<!\S)\d+명\s+$", before)):
        return False
    if generated and (word in ("또는","혹은","그리고","반대로","먼저")
                      or word.endswith("에") and _ANALYSIS_TOKEN.fullmatch(word[:-1])
                      or len(word) == 4 and word.endswith(("하면","해도","는지와","은지와","는지나"))):
        return False
    if word in labels or word.removeprefix("재") in _ROLE_NOUNS:
        return False
    if _ANALYSIS_TOKEN.fullmatch(word) or _MEASURE.fullmatch(word):
        return False
    counted = _COUNTED_GROUP.match(match.string, match.start())
    if counted and (counted[0] in _GROUP_LABELS or word in _PERIOD_HEADS):
        return False
    if word.endswith(("과","와","한")) and word[:-1] in _METRIC_ROOTS:
        return False
    role, *fields = tail.split()
    if word.endswith("이나"):
        # Bare user text is not evidence of a public noun. Only a measure
        # or a server-defined label can disambiguate a coordinated metric.
        stem = word[:-2]
        if len(stem) != 2 or not fields or _INTERNAL_CLAUSE.match(tail.lstrip()):
            return True
        if _MEASURE_ROOT.fullmatch(stem):
            return False
        if generated:
            from .external_search import PURPOSES
            if any(stem in label.split() for label in PURPOSES.values()):
                return False
            if role.endswith("의") or fields[0].startswith(tuple(_ROLE_NOUNS)):
                return not stem.endswith(("품", "력"))
        return True
    left = match.string[:match.start()].split()
    if not left:
        return True
    prior = left[-1]
    if prior.endswith(("을","를")) and len(word)>=3 and fields and fields[0].startswith(tuple(_ROLE_NOUNS)):
        if word.endswith(("던","고","여도","면","해도","주는")):
            return False
        if generated and word.endswith("서") and unicodedata.normalize("NFD", word[-2])[-1] in "ᅡᅥᅢᅧᅪᅯᅫ":
            return False
    if not generated:
        return True
    if word.endswith("나") and fields and re.search(r"[을를]\s+\S*을\s+$", match.string[:match.start()]):
        return False
    if word in _METRIC_ROOTS and role.endswith(("이나","나")):
        return False
    if word.endswith("까지") and prior.endswith(("이나","나","과","와")):
        return False
    if word.endswith(("과","와")) and (prior+"별" in NON_NAMES or prior in _METRIC_ROOTS or _ANALYSIS_TOKEN.fullmatch(prior)):
        return False
    if word.endswith(("에서","로는","에서는","으로도")):
        from .external_search import PURPOSES
        stem = re.sub(r"(?:으로는|로는|에서는|에서|으로도)$", "", word)
        return stem not in _METRIC_ROOTS and not any(stem in label.split() for label in PURPOSES.values())
    if word.endswith(("이","가")) and counted:
        from .report_content import PROPOSAL
        return not PROPOSAL.fullmatch(word[:-1])
    if prior.endswith(("이","가")) and len(word)>=3 and word.endswith(("면","주는","까지","돼도")):
        return False
    if re.search(r"\d$", match.string[:match.start()]) and re.fullmatch(r"(?:만?원|건|개|명|회|배)(?:으로|로|을|를|과|와|에|에서)?", word):
        return False
    return not (prior=="가격" and word=="민감")


def _identities(item, personal=False, *, server=False):
    """Discover explicit identities before siblings are processed, regardless of order."""
    if isinstance(item, str):
        for match in PERSON.finditer(canonical_text(item)):
            if name := _strong_identity(match):
                yield name
    elif isinstance(item, (list,tuple)):
        for child in item:
            yield from _identities(child,personal,server=server)
    elif isinstance(item,dict):
        individual = personal or any(_field(k) in _PERSON_IDS for k in item)
        for key, child in item.items():
            if server and not individual and fixed_text(item,key,child) is not None:
                continue
            field = _field(key)
            if field in _NAME_FIELDS and (individual or field in _PRIVATE_FIELDS) and isinstance(child,str):
                if name := canonical_text(child).strip():
                    yield name
            else:
                yield from _identities(child, field in _PERSON_OBJECTS or
                                       (individual and field in _PERSON_DETAILS), server=server and not individual)


class ModelBoundary:
    def __init__(self):
        self._aliases = {}
        self._reverse = {}
        self._people = {}
        # Non-personal tool text is treated conservatively on the wire. A
        # speculative match there is not a verified name in later analysis.
        self._tool_candidates = set()
        self.unresolved_contact = False
        self._advice_people = None
        self._display_labels = frozenset()

    def pin_advice_people(self):
        """Keep user/history aliases. Model echoes can introduce spurious name candidates."""
        self._advice_people = self._people.keys() - self._tool_candidates

    def _alias_person(self, name, *, tentative=False):
        if not tentative:
            self._tool_candidates.discard(name)
        elif name not in self._people:
            self._tool_candidates.add(name)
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
        output._display_labels = frozenset(labels)
        known = self._advice_people if self._advice_people is not None else self._people.keys() - self._tool_candidates
        output._people = dict.fromkeys(known, "익명")
        output._people.update(dict.fromkeys(_identities(value), "익명"))
        return output.minimize(value, advice=True)

    def minimize_text(self, value, *, advice=False, metric=False, query=False, tool_text=False):
        normalized = canonical_text(value)
        if normalized != value and any(p.search(normalized) for p in
                (CREDENTIAL, EMAIL, PHONE, LANDLINE, DETAIL_ADDRESS, SECRET, PERSON, _ROLE_PREFIX, UUID_PATTERN)):
            value = normalized
        value = re.sub(r"(?:고객\s*상담|문의|예약|웨이팅)\s*(?:내용|원문)\s*[:：][^\n;]+",
                       "[개별 기록 생략]", value)
        value = re.sub(r"(?i)(?:고객|직원|매장|사용자)\s*(?:ID|식별자)\s*[:=]?\s*[a-z0-9_-]+",
                       "[내부 식별자]", value)
        value = CREDENTIAL.sub('[보호된 인증정보]', value)
        value = DETAIL_ADDRESS.sub('[상세 주소]', value)

        def redact(m, name, *, tentative=False):
            return m[0][:-len(name)] + ("익명" if advice else self._alias_person(name, tentative=tentative))

        def identity(m):
            name = _strong_identity(m)
            if not name:
                return m[0]
            if self._advice_people is not None:
                self._advice_people.add(name)
            return redact(m, name)

        def adjacent(m):
            name = m["name"]
            for suffix in ("", "이나", "나", "은", "는", "의", "이", "가", "과", "와"):
                stem = name.removesuffix(suffix)
                if stem in self._people and stem not in self._tool_candidates:
                    return self._people[stem] + suffix
            if name.removesuffix("님") in NON_NAMES:
                return name
            if name == "않고" and re.search(r"지\s+$", value[:m.start()]):
                return name
            if (query or metric or advice) and not _bare_role_risk(
                    m, self._display_labels, generated=metric or advice):
                return name
            if query:
                self.unresolved_contact = True
            return redact(m, name, tentative=tool_text)

        value = PERSON.sub(identity, value)
        value = _ROLE_PREFIX.sub(adjacent, value)
        for name, ref in self._people.items():
            # The role pass has already masked every ambiguous contact.
            # Keep masking isolated repetitions, even of an uncertain name.
            def reference(hit):
                if name in self._tool_candidates and (query or metric or advice):
                    role = _ROLE_PREFIX.match(hit.string, hit.start())
                    if role and role.end() == hit.end():
                        return hit[0]
                return ref
            value = re.sub(r"(?<![가-힣])" + re.escape(name) + r"(?=님|의|에게|씨|한테|께|(?:은|는|이|가|을|를|과|와|도|만|으로|로)(?![가-힣])|[^가-힣]|$)", reference, value)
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

    def minimize(self, value, *, personal=False, advice=False, analysis=False, metric=False, server=False):
        if isinstance(value,dict):
            fields = {k:_field(k) for k in value}
            individual = personal or bool(_PERSON_IDS.intersection(fields.values()))
            result = {}
            for key, field in fields.items():
                if field in _PRIVATE_FIELDS or (individual and field in _PERSON_FIELDS):
                    continue
                child = value[key]
                fixed = fixed_text(value,key,child) if server and not individual else None
                if fixed is not None:
                    result[key] = fixed
                    continue
                result[key] = self.minimize(child, advice=advice, analysis=analysis and not individual,
                    metric=analysis and not individual and field in _ANALYSIS_FIELDS,
                    server=server and not individual,
                    personal=field in _PERSON_OBJECTS or (individual and field in _PERSON_DETAILS))
            return result
        if isinstance(value,(list,tuple)):
            return [self.minimize(x, personal=personal, advice=advice, analysis=analysis, metric=metric,
                                  server=server) for x in value]
        if not isinstance(value, str):
            return value
        return self.minimize_text(value, advice=advice, metric=metric,
                                  tool_text=server and not (personal or metric or advice))

    def _bind_people(self, items, *, server=False):
        for name in _identities(items,server=server):
            self._alias_person(name)
            if self._advice_people is not None:
                self._advice_people.add(name)

    def report_input(self, material):
        self._bind_people(material, server=True)
        result = self.minimize({k:v for k,v in material.items() if k not in ("conversation","metrics")})
        result["metrics"] = self.minimize(material.get("metrics",[]),analysis=True,server=True)
        result["conversation"] = []
        for row in material.get("conversation", []):
            entry = self.minimize({k:v for k,v in row.items() if k!="text"})
            entry["text"] = self.minimize_text(row["text"], metric=row.get("role")=="assistant", query=row.get("role")=="user")
            result["conversation"].append(entry)
        return result

    def responses(self, payload):
        """Parse each tool envelope once. Only the wire copy is ever sent."""
        from .business_decision import TOOL
        if isinstance(payload["input"], str):
            return {**payload, "input":self.minimize_text(payload["input"])}
        items = []
        plan_ids = set()
        for item in payload["input"]:
            if not isinstance(item, dict) or not item.keys() & {"type","role","arguments","output"}:
                items.append(item)
                continue
            row = dict(item)
            if row.get("type")=="function_call" and row.get("name")==TOOL and isinstance(row.get("call_id"),str):
                plan_ids.add(row["call_id"])
            for key in ("arguments","output"):
                if isinstance(row.get(key),str):
                    try:
                        row[key] = json.loads(row[key])
                    except ValueError:
                        if key=="arguments":
                            row[key] = {}
                    else:
                        if isinstance(row[key],str):
                            row[key] = item[key]
            items.append(row)
        for item in items:
            self._bind_people(item, server=isinstance(item,dict) and item.get("type")=="function_call_output")
        def clean(item, original):
            if not isinstance(item,dict) or not item.keys() & {"type","role","arguments","output"}:
                return self.minimize(item)
            result = dict(item)
            for key in ("arguments","output"):
                if key not in item:
                    continue
                data = item[key]
                plan = isinstance(item.get("call_id"),str) and item["call_id"] in plan_ids
                server = key=="output" and item.get("type")=="function_call_output"
                if server and isinstance(data,dict) and "economic_decision" in data:
                    safe = self.minimize({k:v for k,v in data.items() if k!="economic_decision"},server=True)
                    safe["economic_decision"] = self.minimize(data["economic_decision"],analysis=True,server=True)
                else:
                    safe = self.minimize(data,analysis=plan,server=server)
                if isinstance(original[key],str) and not isinstance(data,str):
                    safe = json.dumps(safe,ensure_ascii=False,separators=(",",":"))
                result[key] = safe
            for key in ("content","summary","text"):
                if key in result:
                    if key=="content" and isinstance(result[key],str) and item.get("role") in ("assistant","user"):
                        result[key] = self.minimize_text(result[key],metric=item["role"]=="assistant",query=item["role"]=="user")
                    else:
                        result[key] = self.minimize(result[key])
            return result
        return {**payload, "input":[clean(item,orig) for item,orig in zip(items,payload["input"],strict=True)]}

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


def check_merchant_input(message, *, previous_views=()):
    """Do not persist or send a guessed identity. No client override or unmask flag."""
    from fastapi import HTTPException
    boundary = ModelBoundary()
    boundary.minimize_text(message, query=True)
    # After a roster the next standalone value may be a name, including one
    # never registered. Require a selection rather than guessing an identity.
    choosing = any(view.get("kind") in ("store_customers", "store_customer_name_candidates",
                                        "store_field_customer_candidates")
                   for view in previous_views)
    if boundary.unresolved_contact or (choosing and re.fullmatch(r"[가-힣]{2,12}", canonical_text(message).strip())):
        raise HTTPException(422, detail={"code": "AI_CONTACT_CLARIFICATION_REQUIRED"})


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
