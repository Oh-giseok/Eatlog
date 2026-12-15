"""Project bounded public document spans, never model arguments, URLs or business records."""
import re
from urllib.parse import urlsplit

from . import privacy, research_evidence as ev

# Narrower than Search. Unknown prose can neither introduce an instruction nor
# reach the specialist as a new identity. Preserve boundaries between omissions.
_LABELS = frozenset("""
계약 약정 기준 기준월 발표 발표일 게시일 조사 결과 가격표 메뉴판 판매가 단품 보통 기본 일반
단위 전문점 원문 공개 일반가 판매 구매가 구매비 구입가 렌탈료 임대료 유지비 유지보수비
관리비 정비비 운영비 유지보수 요금표 도입 설치 운용 도입했다 설치했다 운영중 사례 비교
전월대비 전년동월대비 전년대비 전년동기대비 전년 동월 대비 전국 기준일 한잔 한그릇
월 월납 월간 공식 통계 자료 보도자료 조사기간 연구원 연구소 대학교 제조사 학회
""".split())
_PRIVATE = re.compile(
    r"고객명|고객님|실명|연락처|직원명|예약번호|주문번호|주소|전화|매출|원가|비공개|개인정보|"
    r"당사내부|내부용|비밀|초대코드|토큰|인증|개인기록|인물_|정보생략|보호된|고객별|식별자|"
    r"@|https?://|(?:^|[^0-9])0\d{8,}|[<>{}]|api[_-]?key|bearer|assistant|password|secret", re.I)
_NUMBER = re.compile(
    r"(?:20\d{2}년|(?:1[0-2]|0?[1-9])월|[1-9]\d{0,2}개월(?:약정|계약)?|"
    r"1(?:잔|그릇|개|인분?)|[-+]?\d{1,4}(?:\.\d{1,4})?(?:%|포인트|점)|" + ev.MONEY + r")")
_SUFFIX = re.compile(r"(?:으로|에서|에는|은|는|을|를|이|가|의|당)$")


def source_type(row):
    host = (urlsplit(row["url"]).hostname or "").lower()
    if any(host == domain or host.endswith("."+domain) for domain in ev.PUBLIC_DOMAINS):
        return "institution"
    if host.endswith((".ac.kr", ".edu", ".re.kr")):
        return "research"
    if host.startswith(("blog.", "cafe.")) or host.endswith(".tistory.com"):
        return "personal"
    return "other"


def _safe_word(word, vocabulary):
    # Only whole grammatical atoms; never copy arbitrary identifiers.
    return word in _LABELS or word in vocabulary or word in ev.NAMES or word in ev.COMPONENTS or word in ev.EQUIPMENT


def _segments(text, vocabulary, targets, limit):
    result = []
    phrase = []
    def flush():
        if phrase and len(result) < limit:
            result.append(" ".join(phrase))
        phrase.clear()

    for match in re.finditer(r"[가-힣A-Za-z0-9_]+(?:[,.]\d+)*[%가-힣]*|[^\s]", text):
        token = match[0]
        stem = _SUFFIX.sub("", token)
        if (_safe_word(token, vocabulary) or token in targets or _NUMBER.fullmatch(token)
                or (stem and stem != token and (_safe_word(stem, vocabulary) or stem in targets))):
            phrase.append(token)
        else:
            flush()
        if len(phrase) >= 16:
            flush()
    flush()
    return result


def project(row, goals, today):
    """Closed lexical projection plus local price/metric spans, separated by document field."""
    from .external_search import CONCEPTS
    title, excerpt = (privacy.canonical_text(row[k]) for k in ("title", "excerpt"))
    text = title + " " + excerpt
    compact = re.sub(r"\s+", "", text)
    if (len(text) > 550 or ev.AD.search(compact) or ev.COMMAND.search(compact)
            or re.search(r"(?<!\d)\d{10,}", compact) or not row.get("link_available", True)
            or _PRIVATE.search(compact) or privacy.ModelBoundary().minimize_text(text) != text
            or any(p.search(text) for p in (privacy.CREDENTIAL, privacy.SECRET, privacy.EMAIL,
                                             privacy.UUID_PATTERN, privacy.LANDLINE, privacy.PHONE))):
        return {}
    active = [g for g in goals if ev.assess(g, row, today)[0] == "직접 근거"]
    if not active:
        return {}
    targets = set()
    conditions = []
    facts = []
    for g in active:
        # Only catalogued/validated public names present in this document.
        subjects = [w for w in g.must + g.metrics + g.publishers
                    if ev.public_word(w, CONCEPTS) and w in compact
                    and (_safe_word(w, CONCEPTS) or g.metrics or g.requirements or g.local)]
        targets.update(subjects)
        conditions.append(dict(purpose=g.purpose, subjects=subjects[:8],
                               required=[k for k in g.requirements if k in ev.CHECKS],
                               domestic=g.domestic, local=g.local))
        if g.purpose == "offer":
            price = ev.product_price(g, compact)
            if price and any(name in price[0] for name in subjects):
                facts.append(price[0])
        for kind in ("monthly", "maintenance", "purchase"):
            if kind in g.requirements:
                facts.extend(m[0] for m in re.finditer(ev.CHECKS[kind], compact))
        for metric in g.metrics:
            if metric in subjects:
                found = ev.metric_match(metric, compact)
                if found:
                    # An arbitrary acronym in parentheses is not approved evidence.
                    facts.append(re.sub(r"\([A-Z]{2,10}\)", "", found[0]))
    if not conditions:
        return {}
    periods = ev.reference_periods(title+"|"+excerpt)
    contracts = [int(a or b) for a,b in ev.CONTRACT.findall(compact)]
    return dict(title=_segments(title, CONCEPTS, targets, 3),
                excerpt=_segments(excerpt, CONCEPTS, targets, 6),
                measures=list(dict.fromkeys(facts))[:5], contract_months=contracts[:3],
                reference_months=[f"{y:04}-{m:02}" for y,m in periods[:4]],
                objectives=conditions[:4], source_type=source_type(row))
