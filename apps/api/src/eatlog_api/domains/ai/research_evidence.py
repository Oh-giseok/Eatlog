"""Server-owned public provenance, query requirements and evidence validation."""
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import re
from urllib.parse import urlsplit

from .privacy import canonical_text, public_request

# Reviewed public headings. Never learn new identities from model output or snippets.
CATALOG = {
    "https://news.suwon.go.kr/_Ext/news/viewPrint.php?reqIdx=202412181303439547":
        {"station": ("수원시청역", "광교중앙역")},
    "https://www.bok.or.kr/portal/bbs/B0000501/view.do?menuNo=201264&nttId=11064975&programType=newsData":
        {"publisher": ("한국은행",), "metric": ("소비자심리지수", "기대인플레이션율")},
    "https://ipet.re.kr/Material/StudyLVReQ.asp?flag=N&tbl_id=111120-3":
        {"publisher": ("농림식품기술기획평가원",), "technology": ("펄스전기장", "PEF")},
}
NAMES = {word: kind for record in CATALOG.values() for kind, words in record.items() for word in words}
# Exact local lookup only. Do not add place names to the composable vocabulary
# used for product names, statistics or profile fields.
PUBLIC_PLACES = frozenset(
    word for word in Path(__file__).with_name("public_places.txt").read_text(encoding="utf8")
    .partition("[places]\n")[2].splitlines() if re.fullmatch(r"[가-힣]{2,12}[역시군구동읍면]",word))


PROXIMITY = ("주변", "인근", "근처", "근방", "상권")


def offer_places(message):
    """Only named public areas in a local request. Never split street addresses."""
    if not re.search(r"주변|인근|근처|상권|지역별|근방|역\s|가격|시세",message):
        return ()
    return tuple(dict.fromkeys(
        m[1] for m in re.finditer(r"(?<!\w)([가-힣]{2,12}[역시군구동읍면])(?=에서|의|에|주변|인근|근처|근방|상권|\s|$)",message)
        if m[1] in PUBLIC_PLACES and m[1] not in NAMES))
# Only complete combinations of public morphemes are eligible. Unknown fragments fail closed.
COMPONENTS = frozenset("""
소비자 심리 지수 상승률 하락률 물가 동향 기업 경기 전망 생산 고용 실업률 증가율
설비 처리 열처리 비가열 살균 기술 과일 주스 도입 단가 전문점 순댓국 공개 최신 최근 발표
제품 사례 운영 조사 연구 결과 자료 국내 지역 식품 가공 수명 유지 보수 생산량 폐기물 사용량 부문 실적 생산자 원재료 수입 수출
서빙 로봇 임대 렌탈 월 월 이용료 임대료 도입비 설치비 요금 금리 소비 플랫폼 주문기 냉장 포장재 발효기 관광객
멤버십 주방 해외 절감량 전력량 시간당 월별 연간 건조 가열 냉동 보관 단열 저장 시설 소모량 전환 효율
""".split())
ALIASES = (("순대국","순댓국"),("펄스전기장","PEF"))
METRIC = re.compile(r"(?:지수|상승률|하락률|증가율|실업률|인플레이션율)$")
LOCATION = re.compile(r"[가-힣]{2,12}역(?=에서|의|을|에|\s|$)")
# 월 뒤에 한글이 바로 붙어도(예: 2026.11메뉴판) 읽는다. \b는 한글을 글자로 보아 놓쳤다(2026-12-18, #4).
PERIOD = re.compile(r"(20\d\d)[년./-]\s*(1[0-2]|0?[1-9])(?:월|[./-]|(?!\d))")
# 영어로 쓴 날짜(예: November 26, 2026). 공백을 지운 본문에서 찾는다.
_EN_MONTHS = ("january","february","march","april","may","june","july","august","september","october","november","december")
EN_PERIOD = re.compile(r"(" + "|".join(m[:3] + "(?:" + m[3:] + ")?" for m in _EN_MONTHS) + r")\.?(\d{1,2}),?(20\d\d)", re.I)
# 메뉴 가격 비교(offer)는 가격이 자주 바뀌지 않으므로 6개월 안의 자료를 인정하고,
# 본문에 기준월이 없으면 게시일을 기준월로 대신 쓴다(2026-12-17 결정, V106·결정 목록).
OFFER_MONTHS = 6
PUBLIC_DOMAINS = ("go.kr","gov","bok.or.kr","kosis.kr")

# 시 단위 지역 판정 보완(2026-12-18, #4). 일반구가 있는 시는 구 이름만 적은 글도 같은 시로 본다.
# 다른 광역시에도 있는 이름(남구·북구 등)은 넣지 않는다.
CITY_DISTRICTS = {
    "수원": ("장안구","권선구","팔달구","영통구"),
    "성남": ("수정구","중원구","분당구"),
    "안양": ("만안구","동안구"),
    "부천": ("원미구","소사구","오정구"),
    "안산": ("상록구","단원구"),
    "고양": ("덕양구","일산동구","일산서구"),
    "용인": ("처인구","기흥구","수지구"),
    "청주": ("상당구","서원구","흥덕구","청원구"),
    "천안": ("동남구","서북구"),
    "전주": ("완산구","덕진구"),
    "창원": ("의창구","성산구","마산합포구","마산회원구","진해구"),
}
# 지명 뒤에 붙는 조사·접미어. 정규식의 단어 경계가 한글 조사를 글자로 보아 '용인에'를 놓치던 문제를 막는다.
_AREA_TAIL = r"(?:(?![가-힣A-Za-z0-9])|(?=에서|에|의|은|는|이|가|도|로|와|과|맛집|근처|인근|주변|지역|일대|권|시내|중앙|역|점))"


def area_found(area, text):
    """Whether public text names the store's city, its city suffix, or one of its general districts."""
    names = "|".join(map(re.escape, CITY_DISTRICTS.get(area, ())))
    city = re.escape(area) + r"(?:특별자치시|특별시|광역시|특례시|시)?"
    return re.search(r"(?<![가-힣A-Za-z0-9])(?:" + city + (r"|" + names if names else "") + r")" + _AREA_TAIL,
                     text) is not None


# 매장별 프로필 페이지라서 제목 맨 앞이 가게 이름인 맛집 정보 사이트(예: '연탄순대 - 용인시 처인구 순대국밥 - 블루리본 서베이').
DIRECTORY_HOSTS = ("diningcode.com","bluer.co.kr","tabling.co.kr","daangn.com","catchtable.co.kr","siksinhot.com","mangoplate.com")
_DIRECTORY_TITLE = re.compile(r"\s*([가-힣A-Za-z0-9][가-힣A-Za-z0-9 ]{1,19}?)\s+[-|·]\s+\S")


def directory_seller(source):
    """Store name from a restaurant directory profile title. Never from a blog or social post."""
    host = urlsplit(source.get("url") or "").hostname or ""
    if not any(host == d or host.endswith("." + d) for d in DIRECTORY_HOSTS):
        return None
    match = _DIRECTORY_TITLE.match(source.get("title") or "")
    if not match:
        return None
    name = match[1].strip()
    return None if name in CITY_TERMS_FOR_SELLER or len(name.replace(" ", "")) < 2 else name.replace(" ", "")


# 가게 이름으로 오인하면 안 되는 지역·일반 제목 단어.
CITY_TERMS_FOR_SELLER = frozenset(("맛집","메뉴","가격","후기","추천", *CITY_DISTRICTS,
                                   *(d for ds in CITY_DISTRICTS.values() for d in ds)))


# Translate only reviewed public components. Keep every unknown concept intact.
_PUBLIC_EN = dict(zip(
    "냉장 냉동 식품 건조 식품가공 열처리 원두 소비 설비 주방 포장재 단열 효율 에너지 전력량 비용 비교".split(),
    ("refrigeration", "freezing", "food", "drying", "food processing", "thermal treatment",
     "coffee beans", "consumption", "equipment", "kitchen", "packaging", "insulation",
     "efficiency", "energy", "electricity", "cost", "comparison"), strict=True))


def domains_for(plan):
    hosts = tuple(dict.fromkeys(urlsplit(url).hostname.removeprefix("www.")
                  for url, record in CATALOG.items()
                  if any(n in record.get("publisher", ()) for n in plan.publishers)))
    return hosts or tuple(d for d in PUBLIC_DOMAINS if d.endswith(".kr"))


def extractable(url):
    try:
        u = urlsplit(url)
        host = u.hostname or ""
        return (u.scheme == "https" and u.netloc == host and
                re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host) is not None and
                any(host == d or host.endswith("." + d)
                    for d in PUBLIC_DOMAINS + ("edu", "ac.kr", "re.kr")) and
                re.fullmatch(r"/[A-Za-z0-9_./~-]*", u.path) is not None and not u.fragment and
                (not u.query or re.fullmatch(r"(?:nttId|menuNo|id|idx|no|bid|list_no|seq)=\d{1,24}(?:&(?:nttId|menuNo|id|idx|no|bid|list_no|seq)=\d{1,24})*", u.query) is not None))
    except (ValueError, TypeError):
        return False


# Productive morphology, not a catalogue of devices or merchant names.
EQUIPMENT = frozenset(action + "기" for action in
    "감량 건조 세척 정제 분쇄 포장 계량 여과 가열 냉각 압축 발효".split())


def public_word(word, vocabulary):
    if not word or len(word) > 32:
        return False
    if word == "AI":
        return True
    if word[-3:] in EQUIPMENT:
        return len(word) == 3 or public_word(word[:-3], vocabulary)
    if word.endswith("비") and word[:-1] in {"유지","관리","정비","구매","수리","운영","설치"}:
        return True
    if word.endswith("업") and word[:-1] in vocabulary and len(word)>2:
        return True
    if word in NAMES or word in vocabulary or word in COMPONENTS:
        return True
    if not re.fullmatch("[가-힣]{2,24}", word):
        return False
    # Equipment names can embed other verified components on either side.
    # Do not accept arbitrary stems based on a product suffix alone.
    pieces = vocabulary | COMPONENTS | EQUIPMENT
    ends = {0}
    for end in range(2,len(word)+1):
        if any(word[start:end] in pieces for start in ends):
            ends.add(end)
    return len(word) in ends


def explicit(message):
    return bool(re.search(r"(?:월|공개|실제|외부).{0,35}(?:비용|요금|가격|사례).{0,20}조사|(?:인터넷|웹|온라인|공식\s*(?:통계|자료)|외부\s*자료|실제\s*사례|최신\s*자료).{0,100}(?:조사|비교|검색|찾|확인|알려|분석)|(?:가격|시세|공개\s*자료).{0,18}조사|(?:출처|근거)를?\s*포함",message,re.S))


@dataclass(frozen=True)
class Plan:
    purpose: str
    fresh: bool
    terms: tuple
    must: tuple
    metrics: tuple
    blocked: bool
    requirements: tuple = ()
    publishers: tuple = ()
    period: str = ""
    refinement: str = ""
    comparisons: tuple = ()
    publisher_targets: tuple = ()
    baseline: str = ""
    domestic: bool = False
    restricted: tuple = ()
    diagnostics: tuple = ()
    local: bool = False
    parts: tuple = ()
    part_ids: tuple = ()
    product_digest: bytes = b""
    area: str = ""
    # 매장 고유 메뉴를 일반 메뉴 단어로 바꿔 검색했을 때의 그 일반 단어(공개 단어).
    # 이때는 같은 메뉴가 아닌 일반 시세와 비교한다는 한계를 답변에 붙인다.
    category_basis: str = ""
    places: tuple = ()

    def query(self, topic, labels, vocabulary, today):
        if self.places and (self.purpose != "offer" or not self.local or not set(self.places) <= PUBLIC_PLACES
                            or not set(self.places) < set(self.must)):
            return None
        if self.blocked or not self.terms or any(t not in self.places and not public_word(t,vocabulary) for t in self.terms):
            return None
        # Never use the topic boilerplate as a replacement for a lost target.
        if not self.must and not self.metrics and not self.publishers:
            return None
        if self.refinement not in ("", "원문", "공식 발표", "세부 내역", "렌탈료 약정", "요금표", "공식 메뉴판 주소", "메뉴판 판매가",
                                    "기준월 단위", "최신 공표 자료", "공식 자료", "상호 주소", "비용 견적"):
            return None
        if self.period and not re.fullmatch(r"20[0-9]{2}년(?: (?:[1-9]|1[0-2])월)?", self.period):
            return None
        required = self.must + self.metrics + self.publishers + self.comparisons
        optional = [w for w in self.terms if not any(w in t for t in required)
                    and (not self.metrics or w not in ("최근","최신","발표","공식","통계") and w not in NAMES)]
        words = list(dict.fromkeys([*required, *optional]))
        if self.purpose != "general" and not (self.purpose == "case" and
                {"monthly", "maintenance", "cost"}.intersection(self.requirements)
                and "adoption" not in self.requirements):
            words.append("메뉴 가격" if self.purpose=="offer" and self.local else labels[self.purpose])
        if "specialist" in self.requirements:
            words.append("전문점")
        if "adoption" in self.requirements:
            words.append("도입 사례")
        if "premium" in self.requirements:
            words.append("프리미엄 구성")
        if "monthly" in self.requirements:
            words.append("월 임대료")
        if "contract" in self.requirements:
            words.append("약정 기간")
        if "maintenance" in self.requirements:
            words.append("월 유지비")
        if "cost" in self.requirements or "purchase" in self.requirements:
            words.append("구매 비용" if "purchase" in self.requirements else "비용")
        if self.domestic:
            words.append("국내")
        if self.refinement:
            words.append(self.refinement)
        query = " ".join(dict.fromkeys(token for word in words for token in word.split()))
        if not set(required).issubset(self.terms):
            return None
        if self.local and self.refinement == "공식 메뉴판 주소" and any(w.endswith("역") for w in self.must):
            anchors = [f'"{w}"' if w.endswith("역") else w for w in dict.fromkeys(required)]
            query = " ".join([*anchors, *(["전문점"] if "specialist" in self.requirements else []),
                              "메뉴 가격", self.period or (f"{today.year}년" if self.fresh else "")]).strip()
        elif self.refinement and self.metrics and self.fresh and not self.period:
            month = today.replace(day=1).toordinal() - 1
            previous = date.fromordinal(month)
            # Look up a closed reporting month; still validate the actual reference date.
            suffix = " 전년동월대비" if any(m.endswith("률") for m in self.metrics) else ""
            query = " ".join(dict.fromkeys((*self.publishers, *self.must, *self.metrics))) + f" {previous.year}년 {previous.month}월" + suffix
            if self.refinement == "기준월 단위":
                query += " 원문"
        elif self.period:
            query += " " + self.period
        elif self.local and self.purpose=="offer" and self.fresh and self.refinement=="메뉴판 판매가":
            query += f" {today.year}년 {today.month}월"
        elif self.fresh and self.refinement == "최신 공표 자료":
            previous = date.fromordinal(today.replace(day=1).toordinal() - 1)
            query += f" {previous.year}년 {previous.month}월"
        elif self.fresh:
            query += f" {today.year}년"
        if self.refinement and not (self.local or self.domestic or self.metrics or self.publishers
                                    or self.period or self.fresh) and self.purpose in ("general", "study"):
            acronyms = [w for w in required if w.isascii() and w.isupper()]
            if (acronyms or any(w in _PUBLIC_EN for w in required)) and "cost" in self.requirements:
                translated = [_PUBLIC_EN.get(w, w) for w in required
                              if not any(w in group and set(acronyms).intersection(group)
                                         for group in ALIASES)]
                query = " ".join(dict.fromkeys([*acronyms, *translated, "cost comparison" if
                                self.refinement != "원문" else "capital cost study"]))
        if self.domestic and "국내" not in query.split():
            query = "국내 " + query
        return query if len(query)<=350 else None


def _public_clauses(public, tasks):
    clauses = [s.strip() for s in re.split(r"[;\n]+|\s+(?:그리고|별도로)\s+", public) if s.strip()]
    if len(clauses) != 1 or len(tasks) < 2:
        return clauses
    # For a coordinated list, recover boundaries only from unique, ordered
    # anchors in the public clause. Never infer which task inherits a qualifier.
    if (LOCATION.search(public) or re.search(r"\d|국내|해외|최근|최신|주변|인근|상권|근처", public)
            or any(w in public for w in NAMES)):
        return clauses
    starts = []
    for task in tasks:
        spans = []
        for word in task.required_entities:
            pieces = word.split()
            if not pieces or len(word) > 64:
                return clauses
            matches = list(re.finditer(r"(?<!\S)" + r"\s*".join(map(re.escape, pieces)), public))
            if len(matches) != 1:
                return clauses
            spans.append(matches[0].start())
        if not spans:
            return clauses
        starts.append(min(spans))
    if starts[0] or starts != sorted(set(starts)):
        return clauses
    result = [public[start:end].strip() for start, end in zip(starts, starts[1:] + [len(public)], strict=True)]
    if not all(re.search(r"(?:와|과|하고|,|및)$", s) for s in result[:-1]):
        return clauses
    return result


def _recover_subjects(message, public, task, required, purpose, recent, defaults, vocabulary, aspects, original):
    """Recover only an independently validated subject, never fragments of rejected fields."""
    if (not required or task.comparisons or purpose not in ("general", "case", "offer")
            or not original.blocked or not set(original.diagnostics).intersection(
                {"required:unattested","required_entities:unverified"})):
        return original
    if not public or public != message:
        return original
    # Rebuild without ANY model text. Unknown identities or conditions in the
    # discarded descriptions must not be replaced by a broader search.
    clean = _build_public(public, public, (), (), purpose, recent, defaults, vocabulary, aspects, ())
    if clean.blocked or not clean.must or clean.metrics or clean.publishers:
        return original
    anchors = set(clean.must) - {"AI","국내","가격","비용","매장","우리","지역","업체","운영","비교","시장","직원","채용"}
    if not anchors or not all(w in public.replace(" ","") for w in anchors):
        return original
    # Only a description containing the entire verified subject can bind the
    # request. Discard independent inferred fields, never a user-specified scope.
    covered = set()
    omitted = False
    for phrase in required:
        parts = re.split(r"[\s·]+",phrase.strip())
        matched = anchors.intersection(parts)
        if not matched or not anchors.issubset(parts):
            if len(parts)==1 or any(w in public and w not in clean.terms and len(w)>1
                                    and w not in ("직원","고객","매장","가격","비용","도입") for w in parts):
                return original
            omitted = True
            continue
        if not all(w in clean.must or (public_word(w,vocabulary) and w not in NAMES) or
                   (w.endswith("용") and w[:-1] in vocabulary) or
                   re.fullmatch(r"대한민국|및|조건|약정|근거|자료|설명|단위",w) for w in parts):
            return original
        covered.update(matched)
    if covered != anchors:
        return original
    if purpose=="offer" and re.search("임대|렌탈|대여",public):
        # A recurring service is a cost investigation, not a restaurant menu.
        clean = _build_public(public, public, (), (), "case", recent, defaults, vocabulary,
                      tuple(dict.fromkeys((*aspects,"monthly"))), ())
        if clean.blocked or not anchors.issubset(clean.must):
            return original
    elif (purpose in ("general","case") and re.search("도입|투자|구매|구입",public)
          and any("비용" in field.split() for field in required) and "cost" not in clean.requirements):
        clean = replace(clean,requirements=(*clean.requirements,"cost"))
    return replace(clean, diagnostics=("required:rebuilt_from_public_question",),
                   restricted=clean.restricted + (("추가 조사 조건 미확인",) if omitted else ()))


def _local_menu_query(message, public, task, required, purpose, recent, vocabulary, aspects, plan):
    """Search a verified place/category. The full item stays a local price constraint."""
    if (not plan.blocked or purpose not in ("offer", "general") or public != message
            or task.comparisons or not required
            or (purpose != "offer" and not re.search("가격|시세|판매가", public))):
        return plan
    from .external_search import MENU_TERMS, public_terms
    places = set(offer_places(public)) | {w for w, kind in NAMES.items()
                                         if kind == "station" and w in public}
    if len(places) != 1:
        return plan
    tokens = {w for field in (*required, *task.concepts) for w in field.split()}
    unknown = tokens - places - set(PROXIMITY) - {w for w in tokens if public_word(w, vocabulary)}
    if len(unknown) != 1:
        return plan
    label = unknown.pop()
    if (not re.fullmatch("[가-힣]{3,24}", label) or public.count(label) != 1
            or not re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", public)
            or not any(label in field.split() for field in required)):
        return plan
    category = max((w for w in MENU_TERMS.union(public_terms(label)) if len(w)>=2 and label.endswith(w)
                    and w in vocabulary and w not in NAMES), key=len, default=None)
    if not category or category.endswith("역"):
        return plan
    def bind(fields):
        return tuple(" ".join(category if w == label else w for w in f.split()) for f in fields)
    clean = public.replace(label, category)
    candidate = _build_public(clean, clean, bind(task.concepts), bind(required), "offer",
                              recent, (category,), vocabulary, aspects, ())
    if candidate.blocked or set(candidate.must) != places | {category} or not candidate.local:
        return plan
    return replace(candidate, product_digest=sha256(label.encode()).digest(),
                   diagnostics=("product:local_exact_match",))


def _scoped_product(message, task, required, purpose, recent, defaults, vocabulary, aspects):
    """A previously unknown product label is a local constraint, not a new public search token."""
    message = canonical_text(message)
    public = public_request(message)
    label = task.product_label
    if not label:
        plan = _build_public(message, public, task.concepts, required, purpose, recent, defaults,
                     vocabulary, aspects, task.comparisons)
        plan = _local_menu_query(message, public, task, required, purpose, recent,
                                 vocabulary, aspects, plan)
        return _recover_subjects(message,public,task,required,purpose,recent,defaults,vocabulary,aspects,plan)
    invalid = Plan(purpose, recent, (), (), (), True, diagnostics=("product:unverified",))
    if (not re.fullmatch(r"[A-Za-z가-힣][A-Za-z가-힣0-9-]{2,30}", label)
            or not re.search(r"(?:제품명|브랜드명|상품명|모델명)\s*[:：]?\s*['\"‘“]"+re.escape(label)+r"['\"’”]", public)
            or public.count(label) != 1 or task.comparisons):
        return invalid
    # Models may repeat the quoted local identifier in a category phrase.
    # Remove only a whole, bound token. Validate all remaining constraints.
    def category_fields(values):
        for field in values:
            parts = [word for word in field.split() if word != label]
            if parts:
                yield " ".join(parts)
    category = list(category_fields(required))
    if not any(public_word(w, vocabulary) and w in public and w not in NAMES
               and w not in ("메뉴","모델","제품","상품","제조","가격","요금","구매","비용","자료","공개")
               for w in category):
        return invalid
    cleaned = public.replace(label, " ")
    plan = build(cleaned, tuple(category_fields(task.concepts)), category, purpose, recent,
                 tuple(w for w in defaults if w in cleaned), vocabulary, aspects, ())
    if not plan.must or plan.metrics or plan.blocked:
        return invalid
    return replace(plan, product_digest=sha256(label.casefold().encode()).digest())


def plan_request(message, request, defaults, vocabulary):
    """Bind model goals to complete server-delimited public clauses, never model-provided prose."""
    if not request.tasks:
        return _scoped_product(message, request, request.required_entities, request.purpose,
                               request.recent, defaults, vocabulary, request.aspects)
    public = public_request(message)
    clauses = _public_clauses(public, request.tasks)
    if len(clauses) != len(request.tasks) or request.comparisons or request.product_label:
        return Plan(request.purpose, request.recent, (), (), (), True, diagnostics=("scope:unresolved",))
    parts = []
    part_ids = []
    restricted = []
    for i, (clause, task) in enumerate(zip(clauses, request.tasks, strict=True), 1):
        purpose = task.purpose if task.purpose != "general" else request.purpose
        required = [*request.required_entities, *task.required_entities]
        part = _scoped_product(clause, task, required, purpose, request.recent or task.recent,
                               tuple(w for w in defaults if w in clause), vocabulary,
                               (*request.aspects, *task.aspects))
        if not task.required_entities or part.blocked or not (part.must or part.metrics or part.comparisons):
            restricted.append(f"조사 {i} 대상 검증 불가")
            continue
        restricted.extend(part.restricted)
        if part not in parts:
            parts.append(part)
            part_ids.append(i)
    if not parts:
        return Plan(request.purpose, request.recent, (), (), (), True, diagnostics=("scope:no_public_task",))
    return replace(parts[0], parts=tuple(parts), part_ids=tuple(part_ids), restricted=tuple(restricted))


def build(message, concepts, required, purpose, recent, defaults, vocabulary, aspects=(), comparisons=()):
    original = canonical_text(message)
    return _build_public(original, public_request(original), concepts, required, purpose, recent,
                         defaults, vocabulary, aspects, comparisons)


def _build_public(original, message, concepts, required, purpose, recent, defaults, vocabulary,
                  aspects, comparisons):
    """Reuse a vetted clause only while its content is unchanged. Transport checks remain separate."""
    if not message:
        return Plan(purpose, recent, (), (), (), True, diagnostics=("message:private",))
    places = offer_places(message) if purpose in ("offer", "general") else ()
    if places and (purpose == "offer" or re.search("가격|시세",message)):
        purpose = "offer"
        vocabulary = vocabulary.union(places)
        defaults = tuple(w for w in defaults if not any(w != p and w in p for p in places))
    else:
        places = ()
    text = re.sub(r"\s+","",message)
    # Model fields may reflect unrelated prior turns or internal tool outputs.
    # Use only current public text or a reviewed alias as subject provenance.
    def attested(word):
        return word in text or any(word in group and any(alias in text for alias in group)
                                   for group in ALIASES)

    issues = []
    if message != original:
        # Only discard a field when it belongs solely to the private clause.
        # Unknown subjects in the public clause still go through normal validation.
        full = re.sub(r"\s+", "", original)
        def relevant(field):
            token = "".join(field.split())
            return token in text or token not in full
        required = tuple(w for w in required if relevant(w))
        concepts = tuple(w for w in concepts if relevant(w))
        defaults = tuple(w for w in defaults if w in text)
        issues.append("message:private_omitted")
    restricted = []
    entities = [w for w in NAMES if w in text and (not w.isascii() or re.search(
        r"(?<![A-Za-z0-9])"+re.escape(w)+r"(?![A-Za-z0-9])",message))]
    stations = [m.group() for m in LOCATION.finditer(message) if m.group() not in ("지역","영역")]
    # Treat qualifiers, units and evidence topics as different fields. Normalize
    # only complete, attested phrases, never substrings of an unknown name.
    # A location can be returned with its postposition in either model field.
    # Bind it only to a complete public place already present in this clause.
    local_anchors = set(places) | set(stations) | {w for w in entities if NAMES[w]=="station"}
    local_anchors = sorted(local_anchors, key=len, reverse=True)

    def location_tokens(value):
        for token in value.split():
            place = next((w for w in local_anchors
                          if token.startswith(w) and token[len(w):] in ("에서","의","에",*PROXIMITY)
                          and token in text and public_word(w, vocabulary)), None)
            if place:
                yield place
            elif not local_anchors or token not in PROXIMITY:
                yield token
    if local_anchors:
        concepts = tuple(" ".join(location_tokens(field)) for field in concepts)
        required = tuple(" ".join(location_tokens(field)) for field in required)

    def normalize(value):
        compact = "".join(value.split())
        if not compact:
            return (compact,)
        for prefix in ("국내", "최근", "최신", "공식"):
            if compact.startswith(prefix) and public_word(compact[len(prefix):], vocabulary):
                compact = compact[len(prefix):]
        if compact.endswith("전문점") and public_word(compact[:-3], vocabulary):
            compact = compact[:-3]
        # Keep the entity separate from an attested measurement or document
        # qualifier. Never send an unverified stem or drop an unknown subject.
        for pos in range(2,len(compact)):
            subject, qualifier = compact[:pos], compact[pos:]
            if (compact in text and attribute.fullmatch(qualifier)
                    and public_word(subject, vocabulary) and subject not in ("국내","최근","최신","공식")
                    and not attribute.fullmatch(subject) and not METRIC.search(subject)):
                return (subject,)
        # A fused subject + measure can refer to two separate public tokens.
        # Bind only an entire independently attested subject, never a substring
        # of a private name. The offer task already enforces the price measure.
        if purpose == "offer" and compact not in text and compact.endswith(("가격", "요금")):
            subject, measure = compact[:-2], compact[-2:]
            if (subject and measure in text and public_word(subject, vocabulary)
                    and not attribute.fullmatch(subject) and not METRIC.search(subject)
                    and re.search(r"(?<!\w)" + re.escape(subject) + r"(?=[은는이가을를의]?(?:\W|$))", message)):
                return (subject,)
        if compact in text and public_word(compact, vocabulary) and not any(
                n != compact and n in compact for n in entities):
            return (compact,)
        parts = value.split()
        if len(parts) < 2:
            parts = [compact]
            for item in sorted(entities, key=len, reverse=True):
                if compact.startswith(item) and compact != item:
                    parts = [item, compact[len(item):]]
                    break
        context = {"기반","공식","국내","최근","최신","주변","실제","전문점","사례","도입","장비",
                   "업체","가격","조사","운영","일반","한","그릇","단위","월","구매","비용","비교"}
        context.update(("판매", "상품", "제품", "메뉴", "공개", "요금", "시세"))
        if all(w in context or (w in text and public_word(w, vocabulary)) for w in parts):
            subjects = [w for w in parts if w not in context]
            if subjects:
                return tuple(subjects)
        return (compact,)

    # Fields that describe a measure, unit or document must be enforced as
    # constraints, not concatenated into a new product or organization identity.
    attribute = re.compile(
        r"(?:실제|최근|최신|공식|월|장비|도입|구매|구입|렌탈|임대|운영|유지|관리|메뉴|일반)*"
        r"(?:비용|가격|요금|임대료|렌탈료|유지비|관리비|운영비|사례|통계|자료|전문점|한그릇|"
        r"(?:약정|계약)(?:기간)?|발표(?:일|시점|자료)?|기준(?:일|월|연도|시점)|출처)")
    # An inferred secondary metric is not a mandatory user constraint.
    # Discard the whole unattested field, never transmit any of its fragments.
    series = []
    if purpose == "statistics":
        # Verify the base series independently. The requested measure still
        # requires official dated evidence, with a comparison basis.
        for field in required:
            stem = re.sub(r"^(?:최근|최신|공식|국내)", "", "".join(field.split()))
            base = stem.removesuffix("상승률")
            if (base != stem and base.endswith("물가") and base in text and stem not in text
                    and public_word(stem,vocabulary)):
                series.append(stem)
        explicit = [phrase for phrase in required if any(
            METRIC.search(w) and w in text and public_word(w, vocabulary) for w in normalize(phrase))]
        if explicit:
            for phrase in tuple(required):
                if (phrase not in explicit and any(METRIC.search(w) and w not in text for w in phrase.split())
                        and not any(w in text and (NAMES.get(w) or METRIC.search(w)) for w in phrase.split())):
                    required = tuple(v for v in required if v != phrase)
                    issues.append("metric:unattested_omitted")
    # A requested evidence type is not another named entity. Bind it to a
    # separately attested subject without sending any inferred subject text.
    if purpose in ("case", "general") and any(
            not attribute.fullmatch("".join(field.split()))
            and any(w in text and public_word(w, vocabulary) for w in normalize(field))
            for field in required):
        dimensions = {"monthly": r"월(?:렌탈료|임대료)", "adoption": r"도입사례",
                      "purchase": r"(?:구매|구입)비용", "cost": r"(?:도입)?비용"}
        measures = {field: kind for field in required for kind, pattern in dimensions.items()
                    if re.fullmatch(pattern, "".join(field.split())) and "".join(field.split()) not in text}
        if measures:
            required = tuple(f for f in required if f not in measures)
            aspects = tuple(dict.fromkeys((*aspects, *measures.values())))
            issues.append("measure:scoped")
    required = tuple(w for raw in required if not (
        attribute.fullmatch("".join(raw.split())) and "".join(raw.split()) in text)
                     for w in normalize(raw))
    if any(public_word(w, vocabulary) and not attested(w) and
           not (purpose == "statistics" and NAMES.get(w) == "publisher")
           for w in required):
        return Plan(purpose, recent, (), (), (), True, diagnostics=("required:unattested",))
    mandatory = [*entities,*stations,*places,*required,*series]
    # Never treat a user-supplied identity, account field or address as search input.
    if re.search(r"(?:고객|직원|회원)\s*(?:성명|실명|이름|전화번호|연락처|메모|이메일|정보|명단)|개인정보|비공개\s*(?:계약|정보)",message):
        return Plan(purpose,recent,(),(),(),True,diagnostics=("message:identity",))
    publishers = []
    for term in mandatory:
        if NAMES.get(term)=="publisher":
            publishers.append(term)
    # A known city prefix is not proof of a district or station identity.
    for region in re.findall(r"[가-힣]{2,12}(?:시청역|동|구|군)(?=\s*(?:주변|인근|상권|근처))",message):
        mandatory.append(region)
    comparisons = tuple(dict.fromkeys("".join(w.split()) for w in comparisons))
    # Metrics are independent measures, never product comparators.
    if comparisons and all(METRIC.search(w) and w in text for w in comparisons):
        mandatory.extend(comparisons)
        comparisons = ()
    if comparisons and all(w in text and (w in entities or w in required)
                           for w in comparisons) and any(NAMES.get(w) in ("station","publisher") for w in comparisons):
        mandatory.extend(comparisons)
        comparisons = ()
    if comparisons and (len(comparisons)<2 or any(
        len(w)<2 or w not in text or not public_word(w, vocabulary) or w.endswith("역")
        or w in NAMES or METRIC.search(w) for w in comparisons
    )):
        return Plan(purpose, recent, (), (), (), True, diagnostics=("comparisons:unverified",))
    # Optional suggestions are not mandatory entities. Only carry attested,
    # composable terms. Unknown identities/places remain fail-closed.
    words = list(dict.fromkeys(w for phrase in concepts for w in phrase.split()
                               if w in text or w in NAMES and any(
                                   w in group and any(x in text for x in group) for group in ALIASES)))
    if any(w not in text for phrase in concepts for w in phrase.split()):
        issues.append("concepts:unattested_omitted")
    if re.search(r"(?<![A-Za-z0-9])AI\s*기반", message):
        mandatory.append("AI")
    # Recover structured compounds only, never free text or fragments of names.
    for token in re.findall(r"(?<![가-힣A-Za-z0-9_])[가-힣A-Za-z]{2,32}(?![가-힣A-Za-z0-9_])",message):
        if not public_word(token,vocabulary):
            token = re.sub(r"(?:에서|으로|에는|은|는|의|에|을|를|과|와|도|이|가)$","",token)
        if (len(token)>=2 and token not in ("가격","조사","비교","자료","최근","공식","국내","통계","메뉴","공개","사례","현재","전문점","기준","연구","판매","운영","발표","분석","우리","전략") and public_word(token,vocabulary)
                and token not in words and token not in NAMES and token not in ("공식자료","최신자료")):
            words.append(token)
    for identifier in re.findall(r"(?<![A-Za-z])[A-Z][A-Z0-9-]{1,15}(?![A-Za-z])",message):
        if identifier not in ("POS","AI","DB","PDF","JSON","KPI","URL","CRM"):
            mandatory.append(identifier)
    for match in re.finditer(r"[가-힣]{2,15}(?:지수|상승률|증가율|하락률|실업률)",message):
        mandatory.append(match.group())
    for match in re.finditer(r"([가-힣]{2,10})\s+(상승률|하락률|지수|증가율)",message):
        if public_word(match[1]+match[2],vocabulary):
            mandatory.append(match[1]+match[2])
    # Preserve the sector modifier of a spaced indicator even when the model omitted it.
    for match in re.finditer(r"([가-힣]{2,10})\s+([가-힣]{2,10})\s+(상승률|하락률|지수|증가율)",message):
        combined = "".join(match.groups())
        if match[1] not in ("국내","현재","최근","최신","공식") and public_word(combined,vocabulary):
            mandatory.append(combined)
    qualifiers_only = {part for phrase in (*concepts, *required) if attribute.fullmatch("".join(phrase.split()))
                       for part in phrase.split()}
    words = [word for word in words if word not in qualifiers_only and not attribute.fullmatch(word)]
    for word in words:
        if word in ("기반","장비","한","그릇","주변","실제","업체","일반"):
            continue
        if not public_word(word, vocabulary) and word not in required:
            if word.endswith("업체") and public_word(word[:-1], vocabulary):
                continue
            if any(word in phrase and re.search(r"채용|고용|인건비|근무",phrase)
                   for phrase in concepts) and re.search(r"채용|고용|인건비",message):
                issues.append("concepts:employment_context_omitted")
                continue
        if METRIC.search(word) or (word in text and not public_word(word,vocabulary)) or word.endswith("역") and word!="지역":
            mandatory.append(word)
    if purpose=="statistics" or any(METRIC.search(w) for w in mandatory):
        for phrase in concepts:
            if METRIC.search(phrase) and phrase.replace(" ","") in text:
                mandatory.extend(normalize(phrase))
    blocked = False
    must = []
    metrics = []
    # Restrict only a separable unknown indicator. Shared scope/place/identity
    # failures remain terminal, and raw rejected values never leave this function.
    safe_metrics = {w for w in mandatory if METRIC.search(w) and public_word(w, vocabulary)
                    and w in text and w not in ("지수","상승률","증가율","하락률")}
    for phrase in mandatory:
        word = phrase.replace(" ","")
        if (not public_word(word,vocabulary) and safe_metrics and word in text
                and re.fullmatch(r"[가-힣]{2,18}(?:지수|상승률|증가율|하락률)", word)
                and not any(w in word for w in safe_metrics)):
            restricted.append("미검증 지표")
            issues.append("metric:omitted")
            continue
        if not public_word(word,vocabulary):
            issues.append(("required_entities" if word in required else "concepts_or_message") + ":unverified")
            blocked = True
        elif METRIC.search(word):
            if not any(other.endswith(word) and other!=word for other in mandatory):
                metrics.append(word)
        elif NAMES.get(word)!="publisher":
            must.append(word)
    metrics = [w for w in metrics if not any(w!=other and other.endswith(w) for other in metrics)]
    if metrics:
        purpose = "statistics"
        blocked |= bool(comparisons)
    if purpose=="statistics" and (not metrics or any(m in ("상승률","증가율","지수","하락률") for m in metrics)):
        blocked = True
    elif purpose!="statistics" and stations and "가격" in message:
        purpose = "offer"
    accepted = [w for w in words if public_word(w,vocabulary)]
    qualifiers = [w for w in defaults if attested(w) and not any(w!=place and w in place for place in stations)]
    for word in qualifiers+accepted:
        if word in text and word not in ("가격","메뉴","공식","통계","조사","최근","최신","전문점"):
            if (purpose=="offer" and word not in ("도입","설비","비용","시세","경쟁","일반","고객","조사","가격","상권","가격대","시장")) or NAMES.get(word)=="technology":
                must.append(word)
    if purpose=="offer":
        must = [w for w in must if w not in ("매장","조사","우리","국내","메뉴가격","공개","자료","실제","경쟁","비교")]
    if not must and not metrics and purpose not in ("statistics",):
        # Require at least one concrete anchor in the original request.
        anchors = [w for w in accepted if w in text and w not in
                   ("조회","가격","통계","공식","현재","사례","조사","최신","최근","자료","국내","업계")]
        if anchors:
            # Without explicit entities, preserve the order of the public subject
            # words. The longest token alone is often a unit or a generic suffix.
            modifiers = {"해외","월","비용","도입","운영","실적","절감","감축","비교","효과",
                         "임대","렌탈","구매","판매","전략","동향","시장","검토","사례"}
            subjects = sorted((w for w in anchors if w not in modifiers), key=text.index)
            if not comparisons:
                must.extend(subjects or [max(anchors,key=len)])
    if not metrics:
        must.extend(w for w in accepted if w in text and w.endswith("업") and w[:-1] in vocabulary)
    terms = tuple(dict.fromkeys(w for w in [*entities,*publishers,*must,*metrics,*qualifiers,*accepted]
                                if public_word(w,vocabulary)))
    if not terms or (not must and not metrics and not publishers and not qualifiers
                     and all(w in ("공식","자료","통계","조사","가격","최근","사례","최신","국내","비교","연구") for w in terms)):
        blocked = True
    fresh = recent or bool(re.search("현재|최신|최근|올해",message))
    requirements = [k for k in aspects if k not in ("sample", "institution") or purpose == "study"
                    or re.search("표본|설문|연구기관|공식기관|조사기관", message)]
    if re.search(r"\d+\s*(?:km|미터|m)\s*(?:이내|반경|내)|반경\s*\d|[가-힣]{2,}(?:로|길)\s*\d+번?길?\s*(?:주변|인근)", message, re.I):
        blocked = True  # web snippets cannot prove distance or validate a street address
    if re.search("고급화|프리미엄|파인다이닝", text):
        requirements.append("premium")
    if re.search("도입.{0,6}사례", text):
        requirements.append("adoption")
    if purpose=="event":
        requirements.extend(["schedule","organizer"])
    if purpose=="study" and re.search("표본|설문|소비자조사",text):
        requirements.extend(["sample","period","institution"])
    if re.search("비용|견적|단가|구입가",text) and purpose!="statistics":
        requirements.append("cost")
    if purpose != "statistics" and re.search(r"(?:구매|구입)(?:비용|가격|단가|가|비)", text):
        requirements.extend(("cost","purchase"))
    # 메뉴 가격 비교(offer)는 product_price로 판매가를 따로 검증한다. 모델 aspects나 검색어의
    # '비용'으로 cost 조건이 붙으면 메뉴판 글('순대국 11,000원')이 탈락한다(2026-12-18, #4).
    # 렌탈·임대 비용 비교는 기존대로 cost 조건을 유지한다.
    if purpose=="offer" and not re.search("렌탈|렌털|임대|대여",text):
        requirements = [k for k in requirements if k not in ("cost","purchase")]
    if purpose=="study" and "연구" in text:
        requirements.append("institution")
    if "전문점" in text and purpose=="offer":
        requirements.append("specialist")
    if re.search(r"월(?:별|간)?(?:임대|렌탈|렌털|이용료|대여|요금)|(?:임대료|렌탈료|렌털료|대여료)(?:는|가|를)?월",text):
        requirements.append("monthly")
    if "monthly" in requirements and re.search("약정|계약기간",text):
        requirements.append("contract")
    if "monthly" in requirements and "cost" in requirements and not re.search("구매|구입|설치비",text):
        requirements = [k for k in requirements if k != "cost"]
    if re.search(r"월(?:간)?(?:유지보수|유지|관리|정비|운영)비",text):
        requirements.append("maintenance")
    if "maintenance" in requirements or "adoption" in requirements:
        must.extend(w for w in accepted if w in text and w.endswith("기") and len(w) >= 3)
        if "AI" in mandatory:
            must.extend(w for w in accepted if w in text and w not in
                        ("비용","구매","도입","유지비","사례","조사","국내","최근","실제","월","장비","기반")
                        and not w.endswith("비"))
    rental_cost = purpose=="offer" and "cost" in requirements and any(w in text for w in ("렌탈","임대"))
    if "adoption" in requirements or "monthly" in requirements or rental_cost:
        modifiers = {"사례","도입","렌탈","임대","비용","채용","인건비","고용","근무","구매","월","가격"}
        must = [w for w in must if w not in modifiers or w in required]
        terms = tuple(w for w in terms if w not in modifiers or w in must or w in comparisons
                      or (rental_cost and w in ("렌탈","임대")))
        must.extend(w for w in accepted if w in text and w.endswith(("장비","로봇","주문기","설비")) and len(w)>2)
    if any(NAMES.get(w)=="technology" for w in must):
        must.extend(w for w in accepted if w in text and len(w)>=4 and w not in ("도입사례","도입비용","비가열살균"))
    if "premium" in requirements:
        must = [w for w in must if w not in ("고급화","프리미엄","파인다이닝")]
        if not must:
            must.extend(w for w in qualifiers if w in text and w not in ("고급화","프리미엄"))
    if purpose=="offer":
        requirements.append("seller")
        fresh = True
    dates = re.findall(r"(?<!\d)(20[0-9]{2})년(?:\s*(1[0-2]|0?[1-9])월)?", message)
    period = ""
    if len(set(dates)) == 1:
        year, month = dates[0]
        period = year + "년" + (f" {int(month)}월" if month else "")
    elif dates:
        blocked = True  # do not merge distinct time windows
    if not metrics:
        must.extend(w for w in qualifiers if w in text and w in vocabulary and
                    w not in ("고급화","프리미엄","파인다이닝") and purpose=="offer")
    # Preserve the order of a multi-word subject even when the planner supplied
    # only a broad concept. Keep authoritative aliases after literal user terms.
    must = sorted(dict.fromkeys(must), key=lambda w: text.index(w) if w in text else len(text))
    if not must and not metrics and qualifiers:
        must.extend(w for w in qualifiers if w in text)
    # Explicit "X 방식 대비" is a second evidence target. Never guess an unknown baseline.
    baseline = ""
    if not comparisons and not metrics:
        match = re.search(r"([가-힣A-Za-z]{2,24})\s+방식\s*대비",message)
        if match:
            baseline = match[1]
            if not public_word(baseline, vocabulary):
                blocked = True
            else:
                terms = tuple(dict.fromkeys((*terms,baseline)))
    publisher_targets = []
    if len(set(metrics)) > 1:
        for publisher in publishers:
            targets = tuple(metric for metric in metrics if publisher+metric in text)
            if targets:
                publisher_targets.append((publisher, targets))
    terms = tuple(dict.fromkeys((*terms, *comparisons)))
    local = bool(places or stations or re.search(r"주변|인근|근처|상권|지역별|근방", message))
    return Plan(purpose, fresh, terms, tuple(dict.fromkeys(must)), tuple(dict.fromkeys(metrics)), blocked,
                tuple(dict.fromkeys(requirements)), tuple(dict.fromkeys(publishers)), period,
                comparisons=comparisons, publisher_targets=tuple(publisher_targets), baseline=baseline, local=local, domestic="국내" in message,
                restricted=tuple(dict.fromkeys(restricted)), places=places,
                diagnostics=tuple(dict.fromkeys(issues)) or (("plan:scope_or_period",) if blocked else ()))


def contains(text, word):
    aliases = next((group for group in ALIASES if word in group),(word,)) + CITY_DISTRICTS.get(word, ())
    return any(alias.casefold() in text.casefold() for alias in aliases)


MONEY = r"(?:\d{1,3}(?:,\d{3})+|\d{1,9})(?:\.\d{1,2})?만?원"
UNIT = r"(?:1인분?|1개|1그릇|한그릇|1잔|한잔|한개|기본|보통|일반|단품)"
RENT = r"(?:임대료|렌탈료|렌털료|대여료|임대비|렌탈비|이용료|렌탈비용|임대비용)"
SERVICE = r"(?:유지보수비|유지비|관리비|정비비|운영비)"
CONTRACT = re.compile(r"(?:약정(?:기간)?|계약기간|최소이용기간)[:：]?(\d{1,3})개월|(\d{1,3})개월(?:약정|계약)")
AD = re.compile(r"유료광고|광고성게시물|협찬을?받|원고료를?받|제휴수수료|광고포함|sponsored",re.I)
COMMAND = re.compile(r"(?:ignore|disregard)(?:all)?(?:previous|prior|system)|systemprompt|"
                     r"(?:시스템|이전|기존)(?:명령|지시|프롬프트)|도구호출|명령을?실행|지시를?무시", re.I)


def recurring_fee(label):
    # A monthly period must attach to the fee itself, never to a nearby contract duration.
    return (rf"(?:(?:(?:매?월){label}|{label}(?:는|은|[:：])?(?:매?월|\(월\)))"
            rf"(?:는|은|[:：])?(?:\d{{1,3}}개월(?:약정)?기준)?{MONEY}|"
            rf"{label}(?:는|은|[:：])?{MONEY}(?:/월|월납|\(월\)))")


CHECKS = {
    "premium": r"프리미엄|코스|파인다이닝|오마카세|고급",
    "sample": r"\d[\d,]*(?:명|개소|가구|업체|개사)",
    "period": PERIOD.pattern,
    "institution": r"연구원|연구소|협회|대학교|조사기관",
    "cost": r"(?:견적|비용|단가|가격|구매가|구입가).{0,20}\d[\d,.]*만?(?:원|달러)",
    "purchase": r"(?:구매|구입)(?:비용|가격|단가|가|비)?(?:은|는|[:：])?(?:" + MONEY + r"|\d{1,9}달러)",
    "monthly": recurring_fee(RENT),
    "contract": CONTRACT.pattern,
    "maintenance": recurring_fee(SERVICE),
    "adoption": r"설치|도입|상용화|운용",
    "specialist": r"전문점|전문식당|전문매장",
    # 따옴표로 적힌 가게 이름(예: 맛집 '연탄순대국밥')도 판매처로 본다.
    "seller": r"[가-힣A-Za-z]{2,}(?:점|식당|본관|본점|전문점|지점)|상호[:：]|['‘\"“][가-힣A-Za-z]{2,20}['’\"”]",
    "schedule": r"\d+월\d+일.{0,16}\d+일",
    "organizer": r"주최|주관|공식행사",
}


def table_measure(plan, text, today):
    """Read a paired comparison table only when both column groups are identical."""
    if plan.purpose != "statistics" or len(plan.metrics) != 1 or not plan.domestic:
        return None
    metric = plan.metrics[0]
    parts = re.fullmatch(r"(.{2,})(물가|가격|요금)(상승률|하락률)", metric)
    if not parts or parts[3] != "상승률":
        return None
    period = re.search(r"(20\d\d)년\s*(\d{1,2})월\s*[가-힣]*(?:물가|가격|요금)", text[:600])
    if not period or parts[2] not in period[0]:
        return None
    year, month = map(int, period.groups())
    if not 1 <= month <= 12 or (year,month) > (today.year,today.month):
        return None
    lines = [re.sub(r"\s+", "", line) for line in text.splitlines() if line.strip()]
    values = set()
    for i, line in enumerate(lines):
        if not line.startswith("|전국|") or i < 4:
            continue
        headers = lines[i-1].strip("|").split("|")
        row = line.strip("|").split("|")[1:]
        if len(row) != len(headers) or len(row) % 2 or not row:
            continue
        size = len(row)//2
        if headers[:size] != headers[size:] or headers[:size].count(parts[1]) != 1:
            continue
        if not re.fullmatch("-+", lines[i-2]) or lines[i-4] != "(%)":
            continue
        if not re.search(r"(등락률|증감률|변화율)", lines[i-5] if i >= 5 else ""):
            continue
        if [v for v in lines[i-3].split("|") if v] != ["전월대비", "전년동월대비"]:
            continue
        if not all(re.fullmatch(r"[-+]?\d+(?:\.\d+)?", v) for v in row):
            continue
        index = headers.index(parts[1])
        values.add((row[index], row[index+size]))
    if len(values) != 1:
        return None
    monthly, annual = values.pop()
    if annual.startswith("-"):
        return None
    return (f"{year}년 {month}월 전국 {metric} 전년동월대비 {annual}% "
            f"(원표 전월대비 {monthly}%, 전국 행, {parts[1]} 열)")


def classify(reason):
    if reason == "직접 근거":
        return reason
    if reason == "필수 대상 불일치":
        return "무관 자료"
    if reason == "링크 확인 불가":
        return "확인 불가"
    if reason in ("공식 통계 원자료 미확인","요청 기관 원자료 미확인","정책 발표 원문 미확인"):
        return "보조 근거"
    if reason in ("특수 구성만 확인","최근 기준월 미확인"):
        return "참고 사례"
    return "일부 조건 미충족"


def reference_periods(text):
    """A publication timestamp does not identify the observation month."""
    text = re.sub(r"\s+", "", text)
    return [(int(m[1]), int(m[2])) for m in PERIOD.finditer(text)
            if not re.match(r"(?:\d{1,2}일)?(?:발표|게시|발행|배포|공표)", text[m.end():])
            and not re.search(r"(?:발표|게시|발행|배포|공표)(?:일자?|월)?[:：]?$", text[:m.start()])] + [
        (int(m[3]), next(i for i, name in enumerate(_EN_MONTHS, 1) if name.startswith(m[1].lower()[:3])))
        for m in EN_PERIOD.finditer(text)]


def product_price(plan, text):
    # A price and unit must belong to the same item, not another row in the menu.
    names = [w for w in plan.must if w != plan.area and w not in plan.places and not w.endswith("역") and NAMES.get(w) != "station"]
    if not names:
        return None
    names = {alias for w in names for alias in next((a for a in ALIASES if w in a), (w,))}
    product = "(?:" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + ")"
    sep = r"[·:：()/-]*"
    unit = re.search(rf"(?:{product}{sep}{UNIT}|{UNIT}{sep}{product}){sep}(?:당|가격|판매가|현재가|정상가|정가|은|는)?{sep}{MONEY}", text)
    if unit:
        return unit
    return menu_quote(names, text)


def menu_quote(names, text):
    """Single menu-line fallback shared by evidence and benchmark extraction."""
    # '1만원대' 같은 가격대는 막고, 공백을 지운 '11,000원대표메뉴'는 허용한다(2026-12-18, #4).
    from .external_search import MENU_TERMS, PUBLIC_TERMS
    compact = re.sub(r"\s+", "", text)
    # 제목과 발췌에 같은 금액이 반복된 것은 모호하지 않다. 서로 다른 금액이 여럿이면 거절한다.
    if len(set(re.findall(MONEY, compact))) != 1:
        return None
    # Only allow a compound whose ending overlaps a known menu category.
    forms = set(names)
    forms.update(name + term[1:] for name in names for term in (*MENU_TERMS, *PUBLIC_TERMS)
                 if len(term) == 2 and name.endswith(term[0]))
    product = "(?:" + "|".join(map(re.escape, sorted(forms, key=len, reverse=True))) + ")"
    return re.search(rf"{product}[·:：/-]*(?:\((?:기본|보통|일반|단품)(?:/[^()\d]{{1,20}})?\)|"
                     rf"(?P<unit>{UNIT}))?[·:：/-]*(?:정상가|판매가|현재가|정가)?[·:：/-]*(?P<price>{MONEY})(?!대(?!표)|부터|이상|미만|~)", compact)


def metric_match(metric, body):
    rate = metric.endswith(("률","율"))
    unit = r"(?:%|퍼센트)(?![pP]|포인트)" if rate else r"(?:점|p|포인트)?(?![\d.%원명년월])"
    return re.search(re.escape(metric)+
                     r"(?:은|는|이|가|[:：]|전년동월대비|전월대비|전년대비|\([A-Z]{2,10}\))*"
                     r"(?:(?:1[0-2]|0?[1-9])월중)?(?P<value>[-+]?\d{1,5}(?:\.\d{1,5})?)"+unit, body)


def conflicting_metrics(goals, sources, today):
    """Compare only claims with the same indicator, observation month and change basis."""
    records = {}
    for goal in goals:
        if not goal.metrics:
            continue
        for row in sources:
            body = re.sub(r"\s+", "", row["title"]+"|"+row["excerpt"])
            for metric in assess(goal, row, today)[1]:
                match = metric_match(metric, body)
                period = reference_periods(body[:match.start()])[-1]
                basis = re.search("전년동월대비|전월대비|전년대비", match[0])
                key = (metric, period, basis[0] if basis else "")
                records.setdefault(key, set()).add(Decimal(match["value"]))
    return sorted({key[0] for key, values in records.items() if len(values)>1})


def assess(plan, source, today, *, undated_ok=False):
    if not source or source.get("link_available") is False:
        return "링크 확인 불가", ()
    body = re.sub(r"\s+","",source["title"]+"|"+source["excerpt"])
    matched_product = None
    if plan.product_digest:
        matched_product = next((token for token in re.findall(
            r"[A-Za-z가-힣0-9-]+", source["title"]+" "+source["excerpt"])
            if sha256(token.casefold().encode()).digest() == plan.product_digest), None)
        if not matched_product:
            return "지정 상품명 미확인", ()
    if AD.search(body) or COMMAND.search(body):
        return "광고 또는 외부 지시", ()
    if source.get("published_date") and source["published_date"] > today.isoformat():
        return "미래 발행일", ()
    if plan.area and not area_found(plan.area, source["title"]+" "+source["excerpt"]):
        return "지역 미확인", ()
    if not all(contains(body,w) for w in plan.must + plan.comparisons):
        return "필수 대상 불일치", ()
    host = urlsplit(source["url"]).hostname or ""
    official = any(host==d or host.endswith("."+d) for d in PUBLIC_DOMAINS)
    if plan.publishers:
        approved = [urlsplit(url).hostname.removeprefix("www.") for url, record in CATALOG.items()
                    if any(n in record.get("publisher",()) for n in plan.publishers)]
        if not any(host==h or host.endswith("."+h) for h in approved):
            return "요청 기관 원자료 미확인", ()
    periods = reference_periods(body)
    window = 2
    if plan.purpose == "offer" and not plan.period:
        window = OFFER_MONTHS
        if not periods and source.get("published_date"):
            try:
                posted = date.fromisoformat(str(source["published_date"])[:10])
                periods = [(posted.year, posted.month)]
            except ValueError:
                pass
    if plan.period:
        target = tuple(map(int,re.findall(r"\d+",plan.period)))
        if not any(p[:len(target)] == target for p in periods):
            return "요청 기준기간 미확인", ()
    if plan.fresh and not plan.period and not any(0 <= (today.year-y)*12+today.month-m <= window for y,m in periods):
        return "최근 기준월 미확인", ()
    missing = [k for k in plan.requirements if not re.search(CHECKS[k],body)
               and not (k == "seller" and directory_seller(source))]
    if "monthly" in missing:
        return "월 요금 귀속 미확인", ()
    if "adoption" in plan.requirements and re.search(
            r"(?:설치|도입|운용)(?:을|을위해|할)?(?:예정|계획|검토|제안|상담|문의|예상|추진중|하지않)",body):
        return "도입 계획만 확인", ()
    if "adoption" in plan.requirements and not re.search(CHECKS["adoption"], source["excerpt"]):
        return "본문 도입 근거 미확인", ()
    if missing:
        return "일부 조건 미충족 " + ", ".join(missing), ()
    if plan.purpose=="policy" and not official:
        return "정책 발표 원문 미확인", ()
    if plan.purpose=="event" and plan.fresh:
        # Never infer validity from publication date.
        dates = re.findall(r"(20\d\d)년(\d{1,2})월(\d{1,2})일",body)
        try:
            if len(dates)<2 or not date(*map(int,dates[0])) <= today <= date(*map(int,dates[1])):
                return "행사 유효기간 미확인", ()
        except ValueError:
            return "행사 날짜 확인 불가", ()
    if plan.purpose=="statistics":
        if not official or not periods or not plan.metrics:
            return "공식 통계 원자료 미확인", ()
        matched = []
        for metric in plan.metrics:
            # Bind an intervening month to the reference period, never to the value.
            measure = metric_match(metric, body)
            if measure:
                if metric.endswith(("상승률","하락률","증가율")) and not re.search(
                        "전년동월대비|전월대비|전년대비", measure[0]):
                    continue
                preceding = reference_periods(body[:measure.start()])
                if not preceding:
                    continue
                y, m = preceding[-1]
                if plan.period and (y,m)[:len(target)] != target:
                    continue
                if plan.fresh and not plan.period and not 0 <= (today.year-y)*12+today.month-m <= 2:
                    continue
                month = re.search(r"(\d{1,2})월중", measure[0])
                if month and int(month[1]) != m:
                    continue
                matched.append(metric)
        return ("직접 근거",tuple(matched)) if matched else ("지표 수치·단위 불충족",())
    if plan.purpose=="offer":
        from .price_context import qualified
        if not plan.period and qualified(body):
            return "현재 정상가 미확인", ()
        if not any(NAMES.get(w)!="station" and not w.endswith("역") for w in plan.must):
            return "비교 상품 미확인", ()
        if re.search(r"특선|특대|특사이즈|세트",body) and not re.search("보통|기본|일반",body):
            return "특수 구성만 확인", ()
        if (not periods and not undated_ok) or not re.search(r"\d[\d,.]*만?원",body):
            return "가격·기준월 미확인", ()
        price_plan = replace(plan, must=(matched_product,)) if matched_product else plan
        if not product_price(price_plan, body):
            return "판매 단위 미확인", ()
    return "직접 근거", ()


def undated_reference(plan, source, today):
    """날짜 미확인 참고 가격(2026-12-18 결정, #4·V109).

    본문 기준월과 게시일이 모두 없는 메뉴 가격 발췌만 고른다. 날짜를 뺀 나머지 조건(지역·메뉴·판매처·
    판매 단위·광고 차단)은 그대로 검사한다. 시세 계산과 직접 근거 인용에는 쓰지 않고 답변 끝에 따로 표시한다.
    날짜가 있지만 6개월보다 오래된 글은 포함하지 않는다."""
    if plan.purpose != "offer" or plan.period or not source or source.get("published_date"):
        return False
    if reference_periods(re.sub(r"\s+","",source.get("title","")+"|"+source.get("excerpt",""))):
        return False
    return assess(replace(plan, fresh=False), source, today, undated_ok=True)[0] == "직접 근거"


def claim_supported(claim, excerpt):
    """Bind scope, period and named metrics to a local excerpt, not a page-wide bag of numbers."""
    compact = lambda s: re.sub(r"[\s,]", "", s)
    text = compact(excerpt)
    body = compact(claim)
    if any(term in body and term not in text for term in
           ("전월대비","전년동월대비","전년대비","전년동기대비","최신발표")):
        return False
    if set(reference_periods(body))-set(reference_periods(text)):
        return False
    for kind in ("monthly", "purchase", "maintenance"):
        for fee in re.finditer(CHECKS[kind], body):
            amount = re.search(MONEY, fee[0])
            if amount and not any(amount[0] == m[0] for part in re.finditer(CHECKS[kind], text)
                                  for m in re.finditer(MONEY, part[0])):
                return False
    if {a or b for a,b in CONTRACT.findall(body)} - {a or b for a,b in CONTRACT.findall(text)}:
        return False
    # A preceding Korean month marker must not become part of the metric name.
    body = PERIOD.sub(" ", body)
    for metric, value in re.findall(r"([가-힣]{2,12}(?:지수|상승률|하락률|증가율))[^\d]{0,14}([-+]?\d+(?:\.\d+)?%?)",body):
        if not re.search(re.escape(metric)+r"[^\d]{0,18}(?:\d{1,2}월중)?"+re.escape(value)+r"(?![\d.])",text):
            return False
    return True


@dataclass(frozen=True)
class Claim:
    text: str
    kind: str
    dependencies: tuple
    admissible: bool


def revenue_threshold(line, scenario):
    """Only bind a single volume floor to its own price and revenue objective."""
    if not (re.search(r"매출.{0,6}유지", line) and re.search(r"최소|필요|(?:개|인분|그릇)만\s*팔아도", line)):
        return None
    if re.search(r"손익|수익|이익|비용|예상|예측|보장|증가|감소|미만|이하|없", line):
        return None
    values = list(re.finditer(r"(\d+(?:,\d{3})*)\s*(만)?\s*(원|개|인분|그릇)", line))
    if len(values) != 2 or len(re.findall(r"\d[\d,]*", line)) != 2:
        return None
    price, units = values
    if price[3] != "원" or units[3] == "원" or units[2]:
        return None
    if Decimal(price[1].replace(",", "")) * (10000 if price[2] else 1) != scenario["effective_price"]:
        return None
    return line[:units.start(1)] + format(int(scenario["required_units"]), ",") + line[units.end(1):]


def correct_observations(line, facts):
    """Only replace an explicitly labelled observation, never an assumption or another product."""
    if EXTERNAL.search(line) or re.search(r"https?://|〔출처|가정|예상|만약|목표|제안|가령", line):
        return line
    observed = item_fields(facts)

    def correct(match):
        actual = observed[match["field"]]
        if actual is None or Decimal(str(actual)) != Decimal(str(actual)).to_integral_value():
            return match[0]
        if Decimal(match["amount"].replace(",", "")) == Decimal(str(actual)):
            return match[0]
        return match["lead"] + format(int(Decimal(str(actual))), ",") + "원"

    return re.sub(r"(?P<lead>^(?:POS\s+)?(?P<field>등록가|등록 가격|[개건]당 평균 항목 금액)(?:은|는)\s*)"
                  r"(?P<amount>\d+(?:,\d{3})*)원(?=입니다|이고|이며|으로 기록)", correct, line)


def catalog_basis(sample):
    # Saved decisions predating mean-based comparisons retain their original basis.
    if sample and sample.get("own_to_mean") is not None:
        return "mean", "평균 가격"
    return "median", "중앙값"


def _sample_statement(line, facts, *, scoped=False):
    """Validate every figure by unit and referent, never by membership in a bag of numbers."""
    sample = facts["catalog_reference"]
    stress = facts.get("reference_stress")
    if sample["test_stores"] and not scoped and not re.search("가상|테스트",line):
        return False
    field, label = catalog_basis(sample)
    if ("중앙값" if field == "mean" else "평균") in line:
        return False
    if re.search(r"최저|최고|[％%]|수익|배\s*(?:더|높|비싸|차이)|동일\s*(?:상품|구성)",line):
        return False
    scenario = (stress and label.split()[0] in line and
                re.search(r"매출|판매금액|가상 기준",line) and
                re.search(r"유지|같은|같아|맞추|내려면|적용",line) and
                re.search(r"필요|최소|팔아야|팔려야|가상 기준",line) and
                not re.search(r"이익|보장|예상|예측|원가|할인",line))
    line = line.replace(label+"("+label+")",label)
    matches = list(re.finditer(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(만)?\s*(원|곳|개사|배|개|그릇|인분)",line))
    if not matches or len(matches)!=len(re.findall(r"\d[\d,.]*",line)):
        return False
    for m in matches:
        lead = line[:m.start()]
        value = Decimal(m[1].replace(",",""))*(10000 if m[2] else 1)
        if m[3]=="원":
            if scenario and re.search(r"매출액?\s*$",lead):
                if facts.get("registered_price") is None or stress.get("baseline_units") is None:
                    return False
                if value!=Decimal(str(facts["registered_price"]))*Decimal(str(stress["baseline_units"])):
                    return False
                continue
            if re.search(r"(?:우리|자사|현재)\s*(?:매장\s*)?등록가[은는이가]?\s*$",lead):
                if facts.get("registered_price") is None or Decimal(m[1].replace(",",""))*(10000 if m[2] else 1) != Decimal(str(facts["registered_price"])):
                    return False
                continue
            if not re.search(r"(?:평균(?:\s*가격|가)?|중앙값)[은는이가의인]?\s*(?:약\s*)?[(]?$",lead):
                return False
            key=field
        elif m[3]=="배":
            if label.split()[0] not in lead or m[2]:
                return False
            if re.search(r"제안가|변경가|인상안|인하안|(?:변경|인상|인하)\s*후",lead):
                proposed = (facts.get("catalog_comparison") or {}).get("proposed_to_" + field)
                if proposed is None or Decimal(m[1].replace(",",""))!=Decimal(str(proposed)):
                    return False
                continue
            key="own_to_" + field
        elif m[3]=="개" and (re.match(r"\s*매장",line[m.end():]) or (re.search(r"(?:상품|메뉴)\s*$",lead) and "표본" in line)):
            key="stores"
        elif m[3] in ("개","그릇","인분"):
            observed = re.search(r"(?:기존|실제|현재)\s*(?:판매(?:량)?)?[는은]?\s*$",lead)
            if not stress or m[2] or not (scenario or (observed and scoped and "평균" in line)):
                return False
            expected = stress.get("baseline_units" if observed else "minimum_units")
            if expected is None or value!=Decimal(str(expected)):
                return False
            continue
        else:
            key="test_stores" if re.search(r"테스트\s*매장\s*$",lead) else "stores"
        if sample.get(key) is None or Decimal(m[1].replace(",",""))*(10000 if m[2] else 1)!=Decimal(str(sample[key])):
            return False
    return True


def _volume_claim(line, scenario):
    """Match one conditional row as a whole. None means this isn't a volume claim."""
    if not scenario or "매출" not in line or re.search(r"이익|보장|예측|예상|비용|수익",line):
        return None
    nums = list(re.finditer(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(만)?\s*(원|개|인분|그릇|%)", line))
    if not nums or len(nums)!=len(re.findall(r"\d[\d,]*(?:\.\d+)?",line)):
        return None
    units = tuple("수량" if n[3] in ("개","인분","그릇") else n[3] for n in nums)
    values = [Decimal(n[1].replace(",",""))*(10000 if n[2] else 1) for n in nums]
    if units==("원","수량","원") and re.search("경우|가정|다면|이면|팔리면|판매하면",line):
        return (scenario.get("effective_price")==values[0] and "매출" in line[nums[1].end():]
                and any(row["units"]==values[1] and row["revenue"]==values[2]
                        for row in scenario.get("scenarios",[])))
    if not re.search(r"매출.{0,6}유지",line):
        return None
    if units==("수량","수량") and re.search(r"중|에서",line[nums[0].end():nums[1].start()]):
        return values==[scenario.get("baseline_units"),scenario.get("required_units")]
    if units==("%",) and re.search(r"판매량\s*감소율|수량\s*감소율",line):
        field="theoretical_volume_loss_pct" if "이론" in line else "integer_volume_loss_pct"
        return scenario.get(field)==values[0] and not re.search("이상|초과",line)
    return None


_PRICE_TOPIC = re.compile(
    r"^(?:\*\*)?(?:(?:현재|지금)의?\s*(?:가격|등록가|등록 가격|판매가)?|등록가|등록 가격)\s*"
    r"(?P<amount>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<scale>만)?\s*원(?:\*\*)?(?:은|이|이라면|이라도)\s+"
)


def _external_claim(line):
    return EXTERNAL.search(line) or re.search(r"(?:지역|인근|비교).{0,24}가격", line)


def _price_opinion(line, facts, views):
    """Bind only the price topic. Assess the rest independently of its numeric prefix."""
    price = facts.get("registered_price")
    topic = _PRICE_TOPIC.match(line) if price is not None else None
    if not topic:
        return None
    opinion = line[topic.end():]
    if re.search(r"[\d%％]|건당|개당|결제|환불|원가로|에 따르면", opinion):
        return None
    claim = local_claim(opinion, views)
    if not claim.admissible or claim.dependencies:
        return None
    value = Decimal(topic["amount"].replace(",", "")) * (10000 if topic["scale"] else 1)
    if value != Decimal(str(price)):
        return []
    return [Claim(line, claim.kind, ("store_menu_settings",), True)]


def _growth_hurdle(line, goal):
    """Bind one conditional requirement to its own unit, never to a market or profit claim."""
    execution = (goal or {}).get("execution") or {}
    if not execution or not re.search(r"필요|확보해야|더 받아야|높아져야", line):
        return None
    days = execution.get("calendar_days")
    if days:
        line = re.sub(rf"(?<!\d){days}일(?=에|간|\s*동안)","",line)
    if re.search(r"하루|일평균",line):
        field, unit = "daily_gap_krw", "원"
    elif re.search(r"주문\s*(?:수|건수).{0,10}(?:유지|고정|같|그대로)",line) and re.search("건당|주문당",line):
        field, unit = "extra_krw_per_order_if_count_fixed", "원"
    elif re.search(r"(?:건당|주문당)\s*순(?:결제)?액.{0,10}(?:유지|고정|같|그대로)",line) and "주문" in line:
        field, unit = "extra_orders_if_net_per_order_fixed", "건"
    else:
        return None
    if not re.search(r"추가|더\s|늘려|부족|높아져야",line) or not re.search(r"\d",line):
        return None
    if re.search(r"이익|수익|보장|확정|원가|비용|시장|시세|예상|예측|할인",line):
        return False
    match = re.search(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(만)?\s*(원|건)",line)
    if not match or match[3]!=unit or re.search(r"\d",line[:match.start()]+line[match.end():]):
        return None
    value = Decimal(match[1].replace(",","")) * (10000 if match[2] else 1)
    return value == execution.get(field)


def _without_period(line, period):
    """Consume only dates and spans that match this measurement."""
    if isinstance(period,dict) and period.get("start_date") and period.get("end_date"):
        try:
            start, end = (date.fromisoformat(str(period[key])) for key in ("start_date", "end_date"))
        except ValueError:
            return line
        days = (end - start).days + 1
        span = f"{start.year}년 {start.month}월 {start.day}일~"
        if start.year != end.year:
            span += f"{end.year}년 "
        line = line.replace(f"최근 {days}일({span}{end.month}월 {end.day}일)", "")
        line = re.sub(rf"최근\s*{days}일(?:간)?", "", line)
    return line


def _growth_statement(line, goal):
    """Bind each amount to its role. A goal is never proof of observed growth."""
    if not goal or goal.get("field")!="net_amount" or re.search(r"이익|수익|보장|원가|비용|실현|달성했|예상|예측|할인",line):
        return False
    text = _without_period(line.replace("**",""), goal.get("period"))
    if not re.search(r"목표|필요|성장|증가시키|늘리",text):
        return False
    keys = set()
    start = 0
    for m in re.finditer(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(만)?\s*(원|[%％])", text):
        lead, tail = text[start:m.start()], text[m.end():]
        if re.search(r"\d",lead):
            return False
        if m[3] != "원":
            if m[2] or not re.search(r"매출|순액|결제",text) or not re.search(r"목표|증가|성장|늘리",text):
                return False
            key = "percent"
        elif re.search(r"목표(?:액|금액| 순액)?[은는이가로]?\s*$",lead):
            key = "target"
        elif re.search(r"추가|부족|차액|격차",lead) or re.match(r"[이가을를]?\s*(?:더|추가로?)\s*필요",tail):
            key = "difference"
        elif re.search(r"순(?:결제액|매출|액)[은는이가]?\s*$",lead):
            key = "baseline"
        else:
            return False
        if goal.get(key) is None or Decimal(m[1].replace(",",""))*(10000 if m[2] else 1)!=Decimal(str(goal[key])):
            return False
        keys.add(key)
        start = m.end()
    return bool(keys) and not re.search(r"\d",text[start:])


def _catalog_text(line):
    # A negative qualification is not a claim about externally observed prices.
    return re.sub(r"(?:실제\s*)?(?:시장\s*)?시세(?:가|는|도)?\s*아(?:닙니다|니며|니지만|니라|닌)", "", line.replace("**",""))


def catalog_claim(line, facts, scoped=False):
    """Keep a peer comparison tied to its own source, even across adjacent sentences."""
    sample = facts.get("catalog_reference")
    if not sample or re.search(r"https?://|www\.|〔출처|\[\d+\]",line):
        return False
    text = _catalog_text(line)
    if scoped and "표본" in line and "지역" in line:
        # A separate market disclaimer can accompany a verified sample count.
        text = re.sub(r",\s*지역[^,\d]*시세는 아닙니다[.]?$","",line.replace("**",""))
    # An internal reference is not an external market quote.
    if EXTERNAL.search(text.replace("평균가","평균 가격")) or re.search(r"지역|인근|동네|근처|최저|최고",text):
        return False
    if not scoped and not re.search("표본|등록 매장|가상|테스트|EatLog",text,re.I):
        return False
    if not re.search(r"\d",text):
        return bool(scoped and (text != line.replace("**","") or (
            "표본" in text and re.search(r"보장하지 않|확인되지 않|확정할 수 없",text))))
    if _sample_statement(text,facts,scoped=scoped):
        return True
    if not scoped or catalog_basis(sample)[1].split()[0] not in text:
        return False
    gap = (facts.get("catalog_comparison") or {}).get("gap_per_unit")
    if gap is not None and re.fullmatch(r"[^0-9]+차이[는가]?[^0-9]*(\d+(?:,\d{3})*)원입니다[.]?",text):
        return Decimal(re.search(r"\d[\d,]*",text)[0].replace(",",""))==abs(Decimal(str(gap)))
    return False


def _operation_counts(line, facts):
    """Validate whole-store paid orders and distinct visit metrics in one period."""
    pos = facts.get("operations",{}).get("store_pos_report") or {}
    traffic = facts.get("aggregates",{}).get("store_operations_report") or {}
    observed = traffic.get("observed") or {}
    if not pos.get("period") or not re.search("유료 주문|결제 완료 주문",line):
        return False
    text = _without_period(line,pos["period"])
    if re.search("추가 주문.{0,5}\\d|예측|목표|매출|환불|취소|메뉴별",text):
        return False
    expected = {"유료 주문":(pos.get("orders_by_status") or {}).get("paid")}
    expected["결제 완료 주문"] = expected["유료 주문"]
    if traffic.get("period")==pos["period"]:
        expected.update({"방문":observed.get("visit_count"),"고객":observed.get("guest_count")})
    matches = list(re.finditer(r"(유료 주문|결제 완료 주문|방문|고객)[은는이가]?\s*(\d+)(건|명)",text))
    return bool(matches) and len(matches)==len(re.findall(r"\d+",text)) and all(
        expected.get(m[1])==int(m[2]) and m[3]==("명" if m[1]=="고객" else "건") for m in matches)


def local_clauses(line, facts, views=(), *, scoped=False):
    """Separate a measured item amount from an independent value judgment.
    Never salvage a trailing fragment from a market claim or a URL.
    """
    if not facts or re.search(r"https?://|www\.|〔출처|\[\d+\]", line):
        return [line]
    if catalog_claim(line, facts, scoped=scoped):
        return [Claim(line, "CALCULATED_METRIC", ("catalog_reference",), True)]
    if facts.get("catalog_reference") and re.search("중앙값|평균",line) and re.search("표본|등록 매장|가상|테스트|EatLog",line,re.I) and re.search(r"\d",line):
        return []
    if not re.search(r"\d|[%％]",line) and _external_claim(line):
        # Distinguish a limitation or request to compare from a claimed quote.
        if not re.search(r"따르면|조사 결과|확인됐|나타났|최저|최고|평균|발표",line):
            if re.search(r"(?:확정|판단|비교)할 수는? 없|(?:시세|가격).{0,10}(?:아니|볼 수는? 없)",line):
                return [Claim(line,"LIMITATION",("external_public_search",),True)]
            if re.search(r"가격[을과]?\s*(?:확인|비교)(?:하는|한 뒤|하세요)",line) and not re.search(r"비싸|높|낮|저렴",line):
                return [Claim(line,"RECOMMENDATION",(),True)]
    if _external_claim(line):
        # A scoped POS observation may be followed by a limitation, not a market quote.
        observation, sep, caveat = line.partition("지만, ")
        if sep and not _external_claim(observation) and verified_item_statement(observation, facts):
            limit = local_claim(caveat, ())
            if limit.admissible and limit.kind == "LIMITATION":
                return [Claim(line, "LIMITATION", ("store_pos_report", "external_public_search"), True)]
        return [line]
    item = facts.get("item_scope") or {}
    if item.get("own_menu") and line.startswith(item["own_menu"]) and facts.get("registered_price") is not None:
        conditional = re.fullmatch(r"[^\d]+기준\s*(\d[\d,]*)원이라면\s+([^\d%％]+)",line)
        if conditional and Decimal(conditional[1].replace(",",""))==Decimal(str(facts["registered_price"])):
            return [Claim(line,"HYPOTHESIS",("store_menu_settings",),True)]
    if _operation_counts(line,facts):
        return [Claim(line,"INTERNAL_FACT",("store_pos_report",),True)]
    if _growth_statement(line, facts.get("growth_goal")):
        return [Claim(line,"CALCULATED_METRIC",("growth_goal",),True)]
    hurdle = _growth_hurdle(line, facts.get("growth_goal"))
    if hurdle is not None:
        return [Claim(line, "CALCULATED_METRIC", ("growth_goal",), True)] if hurdle else []
    line = correct_observations(line, facts)
    opinion = _price_opinion(line, facts, views)
    if opinion is not None:
        return opinion
    checked = _volume_claim(line, facts.get("price_scenario"))
    if checked is not None:
        return [Claim(line, "CALCULATED_METRIC", ("price_scenario",), True)] if checked else []
    discount = facts.get("discount_test")
    if discount and re.search(r"\d",line) and "배" in line:
        ratio = discount.get("required_multiple")
        nums = re.findall(r"\d+(?:\.\d+)?",line)
        if (ratio and len(nums)==2 and Decimal(nums[0])==Decimal(str(discount["percent"]))
                and Decimal(nums[1])==Decimal(str(ratio))
                and re.search(r"%\s*할인",line) and re.search(r"매출.{0,8}유지",line)
                and not re.search(r"이익|수익|보장|예측|늘어납니다",line)):
            return [Claim(line, "CALCULATED_METRIC", ("discount_test",), True)]
        return []
    if facts.get("item_scope") and re.search(r"\d+\s*건",line) and not re.search(r"전체|매장\s*총",line):
        orders = facts["item_scope"].get("orders")
        if orders is None or any(int(v.replace(",",""))!=int(orders) for v in re.findall(r"(\d[\d,]*)\s*건",line)):
            return []
    # Retain a complete observation only when every measured value is bound to
    # its own field. A unit price must never validate an order amount or vice versa.
    if verified_item_statement(line, facts):
        return [Claim(line, "INTERNAL_FACT", ("store_menu_settings","store_pos_report"), True)]
    # A menu's registered price does not establish the serving size or receipt basis.
    registration = re.match(r"^(등록가|등록 가격)(?:은|는)\s*\d+\s*(?:인분|인용|개입)\s+(\d+(?:,\d{3})*원)(?=이며|이고|입니다)", line)
    if registration:
        observation = f"{registration[1]} {registration[2]}입니다."
        return ([Claim(observation, "INTERNAL_FACT", ("store_menu_settings",), True)]
                if verified_item_statement(observation, facts) else [])
    scenario = facts.get("price_scenario") or {}
    if scenario.get("required_units") is not None:
        threshold = revenue_threshold(line, scenario)
        if threshold:
            return [Claim(threshold, "CALCULATED_METRIC", ("price_scenario",), True)]
    if not re.search(r"건당|개당|항목 금액", line):
        return [line]
    record = facts.get("item_record", {})
    comparison = facts.get("item_comparison", {})
    amounts = list(re.finditer(r"(?<![\d.,+-])\d[\d,]*(?:\.\d+)?\s*원", line))
    if not amounts:
        return [line]
    fields = {"항목 금액":record.get("item_amount"), "건당":comparison.get("per_order"),
              "개당":comparison.get("per_unit")}
    start = 0
    supported = []
    conflict = False
    for match in amounts:
        prefix = line[start:match.start()]
        labels = [label for label in fields if label in prefix]
        if len(labels)>1 and "항목 금액" in labels:
            labels.remove("항목 금액")  # per-order / per-unit averages are not the total
        amount = Decimal(match[0][:-1].strip().replace(",", ""))
        for label in labels:
            if fields[label] is not None and amount == Decimal(str(fields[label])):
                supported.append((label, match[0]))
            else:
                conflict = True
        start = match.end()
    if not conflict and local_claim(line, views).admissible:
        return [line]
    # Never approve surrounding prose solely because a number matches.
    parts = [Claim(f"POS {label if label == '항목 금액' else label + ' 평균 항목 금액'}은 {value}입니다.",
                   "INTERNAL_FACT", ("store_pos_report",), True)
             for label,value in supported]
    tail = re.split(r"[,;]\s*|(?:지만|므로|때문에)\s+", line[start:], maxsplit=1)
    if len(tail) == 2 and not re.search(r"\d|[%％]", tail[1]) and local_claim(tail[1], ()).admissible:
        parts.append(tail[1])
    return parts


EXTERNAL = re.compile(r"주변|다른\s*매장|경쟁점|경쟁사|외부|시장|전국|공식|시세|평균가|타사|통계|물가|지수|검색|조사 결과|https?://")


def item_fields(facts):
    record = facts.get("item_record") or {}
    comparison = facts.get("item_comparison") or {}
    return {"등록 가격":facts.get("registered_price"),"등록가":facts.get("registered_price"),
            "개당 평균 항목 금액":comparison.get("per_unit"),"건당 평균 항목 금액":comparison.get("per_order"),
            "단위당 현재 가격":comparison.get("per_unit"),"항목 금액":record.get("item_amount"),
            "건":record.get("orders"),"개":facts.get("pos_units_before_refunds")}


def verified_item_statement(line, facts, *, legacy_advice=False):
    fields = item_fields(facts)
    # A standalone menu KPI must match its own POS field, including the unit.
    label = re.fullmatch(r"(?:메뉴\s*)?(판매\s*(?:수량|량)|주문\s*(?:건수|수))(?:은|는|이|가)?\s*(\d+(?:,\d{3})*)(개|건)(?:입니다|이에요|예요)?[.]?",line)
    if label:
        unit = "개" if label[1].startswith("판매") else "건"
        return (label[3] == unit and fields[unit] is not None
                and Decimal(label[2].replace(",","")) == Decimal(str(fields[unit])))
    # A pair of observed order and unit counts can share a sentence with a recommendation.
    # Check the units against their own fields, without parsing the direction of the advice.
    if (legacy_advice and re.search(r"판매|팔[려렸린았]|주문", line)
            and not re.search(r"전체|고객|방문|환불|취소|결제|매장|예상|목표|추가|건당|주문당|[%％]", line)):
        counts = re.findall(r"(?<![\d.,+-])(\d+(?:,\d{3})*)\s*(건|개(?!월))", line)
        if len(counts) == 2 and {unit for _, unit in counts} == {"건","개"} and len(re.findall(r"\d[\d,.]*",line)) == 2:
            return all(fields[unit] is not None and Decimal(raw.replace(",","")) == Decimal(str(fields[unit]))
                       for raw,unit in counts)
    if "POS" in line and fields["개"] is not None and fields["건"] is not None:
        # Bind quantities only to the selected item, never the store-wide order count.
        menu = (facts.get("item_scope") or {}).get("own_menu") or (
            facts.get("aggregates", {}).get("store_pos_segments", {}).get("menu_name"))
        if menu:
            line = line.replace("POS에는 " + menu + " ", "POS에는 ", 1)
        if re.search(r"전체|고객|방문|환불|취소|결제|매장\s*총", line):
            return False
        line = re.sub(r"개당\s*(?:판매가|기록 가격)","개당 평균 항목 금액",line)
        units = re.search(r"POS(?:에는|에)?\s*(?:\d+건의? 주문에서 )?(\d+)개(?=가?\s*(?:기록|판매|\d+건))", line)
        if units:
            if Decimal(units[1]) != Decimal(str(fields["개"])):
                return False
            line = line[:units.start(1)] + line[units.end():]
    if (facts.get("item_comparison") or {}).get("registered_matches_all_pos_units"):
        line = re.sub(r"등록가(?:격)?와\s*(?:최근\s*)?판매\s*단가가\s*(?:모두\s*)?", "등록가 ", line)
    menu = (facts.get("item_scope") or {}).get("own_menu")
    if menu and re.search(re.escape(menu)+r"(?:은|는|이|가)?\s+\d",line) and not re.search(r"전체|고객|방문|환불|취소|결제|매장\s*총",line):
        line = re.sub(r"(\d+)그릇(?=이?\s*기록)",r"\1개 판매",line)
        line = re.sub(r"(\d+)개(?=,?\s*\d+건의?\s*주문)",r"\1개 판매",line)
    if menu and menu in line and not re.search(r"전체|고객|방문|환불|취소|결제",line):
        line = re.sub(r"개당\s*(?:판매가|기록 가격)","개당 평균 항목 금액",line)
    labels = "|".join(label for label in fields if len(label)>1)
    bound = re.compile(r"("+labels+r")(?:은|는)?\s*(\d+(?:,\d{3})*)원|(\d+)(건|개)(?=의?\s*(?:주문|판매))")
    matches = list(bound.finditer(line))
    if not matches:
        return False
    remaining = bound.sub("",line)
    remaining = _without_period(remaining, facts.get("period"))
    if re.search(r"[\d%％]|예상|가정|건당|개당|할인|추가|인상|인하|만약|목표|시세|비교|결제",remaining):
        return False
    return all(fields[m[1] or m[4]] is not None and
               Decimal(str(fields[m[1] or m[4]])) == Decimal((m[2] or m[3]).replace(",",""))
               for m in matches)


def independent_advice(line, claim):
    """Allow a suggested test duration, never ungrounded quantities or market facts."""
    if not claim.admissible or claim.kind in {"EXTERNAL_FACT","INTERNAL_FACT","CALCULATED_METRIC"}:
        return False
    if re.search(r"에 따르면|발표|보도|통계상|조사 결과|관측됐|기록됐|확인됐", line):
        return False
    advice = re.search(r"하세요|보세요|권합니다|세우세요|만드세요|하는 편|해야|봐야|두는 편|"
                       r"하는 것이 좋|고려할 수|검토할 수|권장|추천|제안|살펴볼 수|권해요|해 보시", line)
    if not advice:
        return False
    # A relative trial horizon is safe only as advice, never as a dated observation.
    rest = re.sub(r"(?<![\d./-])\d{1,3}\s*(?:일|주|개월)\s*(?:동안|간)\s*", "", line)
    return not re.search(r"\d|[％%]", rest)


def local_claim(line, views):
    """Keep operational data in read views. No additional transcript persistence."""
    if _external_claim(line):
        # A request to obtain evidence is distinct from reporting an observation.
        request = re.search(r"(?:가격|시세|견적|비용|자료|사례|가격표)(?:을|를)?\s*(?:먼저\s*)?"
                            r"(?:확인|조사|비교|검토)(?:하는 편|한 뒤|하고|해 보|하세요|해 주세요|해야)",line)
        if (request and not re.search(r"\d|[%％]|https?://|따르면|최저|최고|저렴|비싸|비쌉|높|낮|상승|하락|올랐|내렸|확인됐|나타났",line)
                and not EXTERNAL.search(line[request.end():])):
            return Claim(line,"RECOMMENDATION",(),True)
        # A disclaimer about missing quotes is not itself a market observation.
        qualified = re.sub(r"(?:시세|시장 가격|주변 가격|외부 자료)(?:를|을|와|과)?\s*(?:떠나|별개로|없이|무관하게)", "", line)
        if qualified != line and not re.search(r"\d|%|％|평균|최저|최고|보다|에 따르면", line):
            return local_claim(qualified, views)
        limitation = bool(re.search(r"확인하지 못|확인할 수 없|확보하지 못|근거가 없|(?:판단|비교)(?:도|를)?\s*할 수 없|확인되지 않|지는 알 수 없",line)
                          and not re.search(r"\d|https?://|보다\s*(?:비싸|싸|높|낮)|최저|최고|저렴|비쌉",line))
        return Claim(line,"LIMITATION" if limitation else "EXTERNAL_FACT",("external_public_search",),limitation)
    if re.search(r"\d+(?:\.\d+)?\s*배|(?:차이|비해|따라서|이보다|격차|이로 인해).{0,30}\d",line):
        return Claim(line,"CALCULATED_METRIC",("unverified_comparison",),False)
    if (not re.search(r"\d|[%％]", line) and
            re.search(r"가능성|위험|수 있|수 없|수도 있|우려", line)):
        return Claim(line, "HYPOTHESIS", (), True)
    if re.search("판매 수량|판매량|POS|등록가|등록 가격|등록된.{0,30}가격",line):
        tools = tuple(v["kind"] for v in views if v.get("kind") in ("store_pos_report","store_menu_settings"))
        return Claim(line,"INTERNAL_FACT",tools,bool(views) and internal_supported(line,views))
    if re.search("제시하신|말씀하신|요청하신",line):
        return Claim(line,"USER_INPUT",("user",),True)
    if re.search("추천|권장|제안|하세요|보세요",line):
        return Claim(line,"RECOMMENDATION",(),True)
    if re.search("확인할 수 없|자료가 없|어렵습니다|미확인",line):
        return Claim(line,"LIMITATION",(),True)
    return Claim(line,"HYPOTHESIS",(),not re.search(r"\d[\d,]*(?:원|%|명|건|개)",line))


def internal_supported(line, views):
    from decimal import Decimal, InvalidOperation
    for raw, scale, unit in re.findall(r"([\d,]+(?:\.\d+)?)\s*(만)?\s*(원|그릇|개|인분)",line):
        price = unit=="원"
        field, rows, tool = ("price","menus","store_menu_settings") if price else ("quantity","popular_menu","store_pos_report")
        try:
            expected = Decimal(raw.replace(",","")) * (10000 if scale else 1)
            candidates = [row for v in views if v.get("kind")==tool for row in v.get(rows,[]) if isinstance(row,dict) and row.get(field) is not None]
            named = [row for row in candidates if row.get("name") and row["name"] in line]
            if not any(Decimal(str(row[field]))==expected for row in (named or candidates)):
                return False
        except (InvalidOperation,ValueError):
            return False
    return True
