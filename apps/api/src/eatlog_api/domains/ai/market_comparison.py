"""Local comparison of accepted public evidence. Never serialize store records to a provider."""
import re
import unicodedata
from dataclasses import replace
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from uuid import UUID

import psycopg
from ... import auth

from . import research_evidence as evidence

PROFILE = "get_own_store_operations"
SELLER = re.compile(r"(?:상호|매장명)\s*[:：]\s*([가-힣A-Za-z]{2,20})(?![가-힣A-Za-z0-9])|(?<!\w)([가-힣A-Za-z]{2,16}(?:본점|지점|식당))(?!\w)")
UNITS = {"한그릇":"1그릇","한잔":"1잔","한개":"1개","1인":"1인분"}
_CITY = re.compile(r"([가-힣]{2,8}?)(?:특별시|광역시|특별자치시|시)")
SPECIAL = re.compile("세트|코스|특선|특대|프리미엄|대용량|할인가|배달|포장|추가요금|한정가")
# 제목에 따옴표로 적힌 가게 이름(예: 맛집 '연탄순대국밥').
QUOTED_SELLER = re.compile(r"['‘\"“]([가-힣A-Za-z]{2,20})['’\"”]")


def public_scope(observations, vocabulary):
    store = observations.get(PROFILE, {}).get("store") or {}
    if store.get("is_published") is not True:
        return {}
    # Only approved coarse city tokens from the administrative prefix. No street or identity.
    words = str(store.get("address") or "").split()[:2]
    area = next((m[1] for w in words if (m := _CITY.fullmatch(w)) and m[1] in vocabulary), None)
    category = store.get("category")
    return {k:v for k,v in (("area",area),("category",category)) if v and v in vocabulary}


def offer_context(message, decision, history, vocabulary):
    """Re-attest an omitted public product, never send prior conversation to search."""
    from .privacy import public_request
    product = decision.plan.menu_name
    if (not product or product in message or not decision.plan.price_question
            or not evidence.public_word(product,vocabulary) or product in evidence.NAMES
            or public_request(message)!=message or public_request(product)!=product):
        return message
    active = [m for m in decision.observations.get("store_menu_settings",{}).get("menus",())
              if m.get("is_active") and m.get("name")==product]
    if len(active)!=1:
        return message
    # Stop at the first unrelated exchange. Authorize the noun only if an earlier
    # user actually supplied it and server state bound each turn to that product.
    for i in range(len(history)-1,0,-2):
        reply, user = history[i], history[i-1]
        prior = (reply.get("_slots") or {}).get("decision") or {}
        if (reply.get("role")!="assistant" or user.get("role")!="user"
                or prior.get("menu_name")!=product or not prior.get("price_question")):
            break
        if re.search(r"(?<!\w)"+re.escape(product)+r"(?=[은는이가을를의]?(?:\W|$))",
                     public_request(user.get("content",""))):
            return product+" "+message
    return message


_PRICE_INTENT = re.compile(
    r"(?:(?:메뉴|판매|등록|시장|평균|적정)\s*)?(?:가격대?|시세|판매가|단가|요금)(?:을|를)?"
    r"(?:\s*(?:비교|조사|인상|인하|조정|검토|올리|올릴|내리|내릴|낮출)(?:할까|할지|까|지|기)?[?]?)?")


def _offer_fields(request, product):
    """Remove only a complete price objective, retaining other subjects and constraints."""
    fields = []
    for field in request.required_entities:
        head, _, tail = field.strip().partition(product)
        if not head and tail and _PRICE_INTENT.fullmatch(tail.strip()):
            field = product
        fields.append(field)
    if product not in fields:
        return request
    return request.model_copy(update={"required_entities":list(dict.fromkeys(
        f for f in fields if f==product or not _PRICE_INTENT.fullmatch(f)))})


_PRICE_WORD = re.compile("(?:가격|시세|판매가|단가)")


def _attested(fields, message, area=None):
    """모델이 넘긴 대상의 단어가 모두 사용자 메시지에 있어야 한다(조사만 허용).

    서버가 공개 매장 프로필에서 붙이는 시 단위 지역(예: 용인·용인시)은 사용자가 말하지 않아도 된다.
    이 경로는 검색어를 사용자 메시지의 메뉴로만 만들고 지역은 서버 범위로 따로 붙인다(2026-12-18, #4)."""
    public = evidence.public_request(message)
    def regional(word):
        city = _CITY.fullmatch(word)
        return bool(area) and (word == area or (city is not None and city[1] == area))
    return all(re.sub("[은는이가을를의]$", "", word) in public or regional(word)
               for field in fields for word in str(field).split())


def _price_subject(message, product, vocabulary):
    """사용자 메시지에 그대로 있는 가격 비교 대상 하나만 고른다. 없거나 여럿이면 None."""
    from .external_search import MENU_TERMS
    public = evidence.public_request(message)
    if product and re.search(r"(?<!\w)"+re.escape(product)+r"(?=[은는이가을를의]?(?:\W|$))", public):
        return product
    tokens = public.split()
    # '한방순대국 가격 주변 시세랑'처럼 가격 단어가 여럿이어도, 바로 앞이 메뉴인 위치의 대상이
    # 하나로 모이면 그 대상을 쓴다. 서로 다른 메뉴가 둘 이상이면 None(2026-12-18, #4).
    found = {name for i, token in enumerate(tokens)
             if i > 0 and _PRICE_WORD.match(token) and (name := _menu_before(tokens, i, vocabulary, MENU_TERMS))}
    return found.pop() if len(found) == 1 else None


def _menu_before(tokens, i, vocabulary, menu_terms):
    last = re.sub("[은는이가을를의]$", "", tokens[i-1])
    menu = next((t for t in sorted(menu_terms, key=len, reverse=True) if last.endswith(t)), None)
    if not menu or not re.fullmatch("[가-힣]+", last):
        return None
    if last != menu:
        return last  # 붙여 쓴 매장 메뉴명(예: 홍수파스타)
    head = tokens[i-2] if i >= 2 else ""
    # 띄어 쓴 매장 메뉴명(예: 홍수 파스타)의 앞 단어. 공개 단어(우리·매장 등)면 일반 메뉴만 쓴다.
    if (re.fullmatch("[가-힣]+", head) and not evidence.public_word(head, vocabulary)
            and head not in ("우리","저희","제","내") and not _PRICE_WORD.search(head)):
        return head + " " + last
    return last


def scoped_offer(message, request, defaults, vocabulary, scope, product):
    """Bind the published administrative scope separately from the public subject."""
    area = scope.get("area")
    mismatch = None
    if (request.purpose == "offer" and product
            and not (request.tasks or request.comparisons or request.product_label)):
        request = _offer_fields(request,product)
    if (request.purpose == "offer" and area and area in vocabulary and product and product != area
            and not (request.tasks or request.comparisons or request.product_label)):
        # Only consume an entire token matching the server scope. Never derive
        # a location from street names, model-invented cities, or prior user data.
        def same_city(token):
            city = _CITY.fullmatch(token)
            return token == area or (city is not None and city[1] == area)

        fields = []
        bound = False
        for field in request.required_entities:
            tokens = field.split()
            if not tokens:
                return evidence.plan_request(message, request, defaults, vocabulary)
            remaining = [word for word in tokens if not same_city(word)]
            bound |= len(tokens) != len(remaining)
            if product in remaining:
                fields.extend(remaining)
            elif remaining:
                fields.append(" ".join(remaining))
        if bound and any(product in field.split() for field in fields):
            # Never recover an unrelated second target by dropping it. Validate
            # all remaining fields against the public clause, including modifiers.
            # Price is already required by offer validation. A research
            # instruction is not another product or a location.
            fields = [f for f in fields if f==product or not _PRICE_INTENT.fullmatch(f)]
            plan = evidence.build(message, request.concepts, fields, request.purpose,
                                  request.recent, defaults, vocabulary, request.aspects)
            scoped = localize(plan, scope, product)
            if not scoped.blocked and scoped.local and scoped.area == area and {product,area} <= set(scoped.must):
                return replace(scoped, diagnostics=(*scoped.diagnostics, "area:published"))
            # 매장 고유 메뉴명(예: 한방순대국)은 공개 단어가 아니라 여기서 막힌다. 바로 반환하지 않고
            # 아래 메뉴 일반어 경로(category_basis)를 시도한다. 그 경로도 실패하면 이전처럼 막힌다(2026-12-18, #4).
            mismatch = replace(plan, blocked=True, diagnostics=(*plan.diagnostics, "area:scope_mismatch"))
    plan = mismatch or evidence.plan_request(message, request, defaults, vocabulary)
    # 모델이 가격 비교를 purpose=general로 보내거나 대상을 여러 개로 쪼개도 모델 인자는 믿지 않는다.
    # 서버가 사용자 메시지에서 '가격/시세' 바로 앞의 메뉴 이름을 직접 찾고, 일반 메뉴 단어로만 검색한다.
    subject = _price_subject(message, product, vocabulary)
    price_ask = request.purpose=="offer" or (request.purpose=="general" and _PRICE_WORD.search(message))
    if (plan.blocked and subject and price_ask and not request.tasks and not request.comparisons
            and re.fullmatch("[가-힣]+(?: [가-힣]+){0,3}", subject) and len(subject.replace(" ","")) <= 24
            and not evidence.LOCATION.search(message) and _attested(request.required_entities, message, area)):
        # 매장 고유 메뉴명은 서버 밖으로 나가지 않고, 끝의 일반 메뉴 단어(예: 홍수 파스타 → 파스타)로만 검색한다.
        # 매장 고유 메뉴명은 공개 자료에 나오지 않으므로 같은 이름을 요구하지 않고 주변 일반 시세를 근거로 쓴다.
        # 대신 답변·보고서에 같은 메뉴가 아닌 일반 시세와 비교했다는 한계를 붙인다(category_basis).
        from .external_search import MENU_TERMS
        compact = subject.replace(" ","")
        category = next((term for term in sorted({*defaults,*MENU_TERMS},key=len,reverse=True)
                         if len(term)>=2 and compact.endswith(term)
                         and term in vocabulary),None)
        if category:
            clean = evidence.build(message.replace(subject,category),(),[category],"offer",
                                   request.recent,(category,),vocabulary,request.aspects)
            if not clean.blocked and clean.must==(category,):
                clean = localize(clean, scope, category)
                return replace(clean,category_basis=category,
                               diagnostics=(*clean.diagnostics,"product:category_basis"))
    if plan.blocked and _PRICE_WORD.search(message):
        # 가격 질문이 막힌 이유(내용 없이 조건 이름만)를 로그에 남긴다.
        why = ("subject:none" if not subject else "purpose:"+str(request.purpose) if not price_ask
               else "tasks_or_comparisons" if request.tasks or request.comparisons
               else "location_in_message" if evidence.LOCATION.search(message)
               else "fields:unattested" if not _attested(request.required_entities, message, area) else "category:none")
        plan = replace(plan, diagnostics=(*plan.diagnostics, "price_fallback:"+why))
    if not product and len(plan.must) == 1:
        # 후속 질문처럼 판단 대상 메뉴가 없어도 메뉴가 하나면 매장 지역을 붙인다(12-17 결정: 매장 지역 자료만).
        return localize(plan, scope, plan.must[0])
    return localize(plan, scope, product) if product else plan


def localize(plan, scope, product):
    if (plan.blocked or plan.parts or plan.purpose != "offer" or not product
            or product not in plan.must or plan.comparisons or not scope.get("area")
            or any(w.endswith("역") for w in plan.must) or set(plan.must)-{product,scope["area"]}):
        return plan
    # The menu must already be independently attested by the normal public request gate.
    terms = tuple(dict.fromkeys((*[t for t in plan.terms if t not in ("경쟁","비교")], *scope.values())))
    return replace(plan, local=True, area=scope["area"], terms=terms,
                   must=tuple(dict.fromkeys((*plan.must,scope["area"]))))


def quotes(sources, area, product, today, own_name=""):
    return benchmark_rows(sources, area, product, today, own_name)[0]


def benchmark_rows(sources, area, product, today, own_name=""):
    """One unambiguous regular menu line per seller and unit."""
    from .price_context import qualified
    from .menu_sources import blog
    counts = dict(price_duplicates=0, price_conflicts=0, price_stores=0, price_accepted=0,
                  price_post_only=0, price_missing_unit=0, price_dated=0)
    if not area or not product or SPECIAL.search(product):
        return [], counts
    pattern = re.compile(rf"(?<!\w){re.escape(product)}\s*[:(·-]?\s*(?:기본|보통|일반|단품)?\s*"
                         rf"(?P<unit>{evidence.UNIT})\s*[):·-]?\s*(?:당|가격|판매가|현재가|정상가|정가|은|는)?\s*(?P<price>{evidence.MONEY})(?!대(?!표)|부터|이상|미만|~)")
    # V107(2026-12-17): 공개 글은 단위·기준월을 거의 적지 않는다. 엄격한 방식이 실패한 글에만
    # 단위 미확인 참고 가격, 게시일 기준월, 따옴표 가게 이름, 6개월 기간을 허용한다.
    grouped = {}
    for source in sources:
        text = source["title"] + " " + source["excerpt"]
        if (source.get("link_available") is False or blog(source["url"]) or qualified(text) or SPECIAL.search(text) or evidence.AD.search(text)
                or evidence.COMMAND.search(text) or not evidence.area_found(area, text)):
            continue
        found = _strict_quote(source, text, pattern, product, today) or _loose_quote(source, text, product, today)
        if not found:
            continue
        seller, (y, m), unit, raw = found
        identity = "".join(unicodedata.normalize("NFKC",seller).split()).casefold()
        own = "".join(unicodedata.normalize("NFKC",own_name or "").split()).casefold()
        if own and (identity in own or own in identity):
            continue
        raw = raw.replace(",","")[:-1]
        price = Decimal(raw.rstrip("만")) * (10000 if raw.endswith("만") else 1)
        if price <= 0 or price != int(price) or unit in ("기본","보통","일반","단품"):
            continue
        # Product and area are fixed by this call. Only regular on-site prices survive.
        values = grouped.setdefault(UNITS.get(unit,unit),{}).setdefault(identity, {})
        month = f"{y}-{m:02}"
        basis = "menu_month" if evidence.reference_periods(text) else "post_month"
        if int(price) in values:
            counts["price_duplicates"] += 1
            old = values[int(price)]
            if (old[3] == "menu_month",old[1]) >= (basis == "menu_month",month):
                continue
        elif len(values) == 1:
            counts["price_conflicts"] += 1
        values[int(price)] = (source["url"], month, seller, basis)
    # Keep weak evidence available for reference, outside comparable statistics.
    cohorts = [[dict(month=month,unit=unit,seller=s,price=p,url=url,date_basis=basis,
                     comparable=basis=="menu_month" and unit!="단위 미확인")
                for values in sellers.values() if len(values)==1 for p,(url,month,s,basis) in values.items()]
               for unit,sellers in grouped.items()]
    result = max(cohorts,key=lambda rows:(sum(r["comparable"] for r in rows),len(rows),
                                         max((r["month"] for r in rows),default="")),default=[])
    counts.update(price_accepted=sum(r["comparable"] for r in result), price_stores=len(result),
                  price_dated=sum(r["date_basis"]=="menu_month" for r in result),
                  price_post_only=sum(r["date_basis"]=="post_month" for r in result),
                  price_missing_unit=sum(r["unit"]=="단위 미확인" for r in result))
    return result, counts


def _strict_quote(source, text, pattern, product, today):
    sellers = {a or b for a,b in SELLER.findall(text)}
    months = set(evidence.reference_periods(text))
    rows = list(pattern.finditer(text))
    if len(sellers)!=1 or len(months)!=1 or len(rows)!=1:
        return None
    # Only tolerate additional prices on distinct, independently labelled menu rows.
    if any(len(re.findall(evidence.MONEY,line))>1 or
           (re.search(evidence.MONEY,line) and not pattern.search(line) and
            (product in line or not re.fullmatch(
                rf"\s*[가-힣A-Za-z]{{2,20}}\s+(?:{evidence.UNIT})\s+(?:{evidence.MONEY})\s*",line)))
           for line in re.split(r"[|;\n]",text)):
        return None
    y,m = next(iter(months))
    if not 0 <= (today.year-y)*12+today.month-m <= 2:
        return None
    return sellers.pop(), (y,m), rows[0]["unit"], rows[0]["price"]


def _loose_quote(source, text, product, today):
    sellers = {a or b for a,b in SELLER.findall(text)} | set(QUOTED_SELLER.findall(source["title"]))
    if not sellers and (listed := evidence.directory_seller(source)):
        # 맛집 정보 사이트의 매장 프로필은 제목 맨 앞이 가게 이름이다.
        sellers = {listed}
    months = set(evidence.reference_periods(text))
    if not months and source.get("published_date"):
        try:
            posted = date.fromisoformat(str(source["published_date"])[:10])
            months = {(posted.year, posted.month)}
        except ValueError:
            pass
    from .price_context import menu_names
    match = evidence.menu_quote(menu_names(product), text)
    if len(sellers)!=1 or len(months)!=1 or not match:
        return None
    y,m = next(iter(months))
    if not 0 <= (today.year-y)*12+today.month-m <= evidence.OFFER_MONTHS:
        return None
    return sellers.pop(), (y,m), match["unit"] or "단위 미확인", match["price"]


def catalog_reference(store_id, menu):
    """Compare one approved menu with public listings. Never infer locality or portions."""
    try:
        menu_id = UUID(str(menu.get("menu_ref")))
    except ValueError:
        return None
    try:
        with auth.connection() as conn:
            rows = conn.execute("""
                WITH own AS (
                    SELECT lower(regexp_replace(name,'[[:space:]]','','g')) AS term,
                           menu_kind, food_category_id,description
                    FROM menu_items WHERE store_id=%s AND id=%s AND name=%s
                      AND current_price=%s AND is_active AND currency='KRW'
                ), candidates AS (
                    SELECT s.id,m.name,m.current_price AS price, m.description=o.description AS same_spec,
                           lower(regexp_replace(m.name,'[[:space:]]','','g')) AS label,
                           o.term, (d.id IS NOT NULL OR s.address LIKE '%%(테스트 주소)%%'
                                    OR s.address LIKE '%%(가상 매장)%%') AS demo
                    FROM own o JOIN menu_items m ON m.menu_kind=o.menu_kind
                    JOIN stores s ON s.id=m.store_id
                    LEFT JOIN demo_reservation_stores d ON d.id=s.id
                    WHERE s.is_published AND s.status='active' AND s.id<>%s
                      AND m.is_active AND m.currency='KRW' AND m.current_price>0
                      AND (o.food_category_id IS NULL OR m.food_category_id IS NULL
                           OR o.food_category_id=m.food_category_id)
                )
                SELECT id,name,price,demo,label=term AS exact,same_spec FROM candidates
                WHERE label=term OR (least(length(term),length(label))>=3
                    AND abs(length(term)-length(label))=1
                    AND (starts_with(label,term) OR starts_with(term,label))
                    AND label ~ '^[가-힣]+$' AND term ~ '^[가-힣]+$')
                ORDER BY exact DESC, name, id
            """, (store_id,menu_id,menu["name"],menu["price"],store_id)).fetchall()
    except psycopg.Error:
        # A missing optional reference must not invalidate the authorized menu read.
        return None
    # Never combine different declared packages in a verified specification group.
    description = menu.get("description") or ""
    declared = bool(re.search(r"(?<![\d.])(?:[1-9]\d*\s*(?:인분|개|그릇|잔|ml|g)|한\s*(?:잔|그릇|개))", description, re.I))
    groups = {}
    for row in rows:
        if not row["exact"] and SPECIAL.search(row["name"]):
            continue
        spec = bool(row["exact"] and declared and row["same_spec"])
        group = groups.setdefault((spec,row["exact"],row["name"]), {})
        group.setdefault(row["id"],set()).add((row["price"],bool(row["demo"])))
    candidates = []
    for (spec,exact,name), stores in groups.items():
        points = [next(iter(values)) for values in stores.values() if len(values)==1]
        if points:
            candidates.append((spec,exact,len(points),name,points))
    if not candidates:
        return None
    spec,exact,count,name,points = max(candidates, key=lambda item:item[:3])
    stats = price_summary([value for value,_ in points])
    own = Decimal(str(menu["price"]))
    ratio = own / Decimal(str(stats["median"]))
    return dict(product=name, match="same_spec" if spec else "same_name" if exact else "similar_name",
                stores=count, test_stores=sum(demo for _,demo in points),
                **stats,
                own_to_mean=rounded(own / Decimal(str(stats["mean"]))),
                own_to_median=float(ratio.quantize(Decimal(".01"),rounding=ROUND_HALF_UP)),
                source="eatlog_public_listings")


def rounded(x):
    return float(x.quantize(Decimal(".01"),rounding=ROUND_HALF_UP))


def price_summary(values):
    return dict(mean=rounded(sum(values)/len(values)), median=rounded(median(values)),
                low=int(min(values)), high=int(max(values)))


def compare(rows, area, own, description):
    rows = [row for row in rows if row.get("comparable",True)]
    if not rows:
        return None
    values = [Decimal(row["price"]) for row in rows]
    mid = median(values)
    result = dict(area=area, rows=rows, **price_summary(values))
    # A registered price alone does not establish the serving size or composition.
    units = {UNITS.get(u,u) for u in re.findall(r"(?<![\d.])"+evidence.UNIT,description)}
    if (own is not None and not SPECIAL.search(description) and rows[0]["unit"] in units
            and len(units - {"기본","보통","일반","단품"})==1 and re.search("기본|보통|일반|단품",description)):
        gap = Decimal(str(own))-mid
        result.update(own=own, difference=rounded(gap), difference_pct=rounded(gap*100/mid))
    return result
