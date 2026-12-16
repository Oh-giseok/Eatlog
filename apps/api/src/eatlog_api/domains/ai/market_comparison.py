"""Local comparison of accepted public evidence. Never serialize store records to a provider."""
import re
from dataclasses import replace
from hashlib import sha256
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


def scoped_offer(message, request, defaults, vocabulary, scope, product):
    """Bind the published administrative scope separately from the public subject."""
    area = scope.get("area")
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
            return replace(plan, blocked=True, diagnostics=(*plan.diagnostics, "area:scope_mismatch"))
    plan = evidence.plan_request(message, request, defaults, vocabulary)
    if (plan.blocked and product and request.purpose=="offer" and not request.tasks
            and not request.comparisons and not request.product_label
            and list(request.required_entities)==[product] and re.fullmatch("[가-힣]{4,24}", product)
            and not evidence.public_word(product,vocabulary) and not evidence.LOCATION.search(message)
            and re.search(r"(?<!\w)"+re.escape(product)+r"(?=[은는이가을를의]?(?:\W|$))",evidence.public_request(message))):
        # The unknown part stays local. A category search must still pass both
        # public gates, and no hit can qualify without the exact original label.
        category = next((term for term in sorted(defaults,key=len,reverse=True)
                         if len(term)>=2 and product.endswith(term) and term in vocabulary),None)
        if category:
            clean = evidence.build(message.replace(product,category),(),[category],"offer",
                                   request.recent,(category,),vocabulary,request.aspects)
            if not clean.blocked and clean.must==(category,):
                clean = localize(clean, scope, category)
                return replace(clean,product_digest=sha256(product.casefold().encode()).digest(),
                               diagnostics=(*clean.diagnostics,"product:local_exact_only"))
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
    """One unambiguous regular menu line per seller, same month and unit."""
    if not area or not product or SPECIAL.search(product):
        return []
    pattern = re.compile(rf"(?<!\w){re.escape(product)}\s*[:(·-]?\s*(?:기본|보통|일반|단품)?\s*"
                         rf"(?P<unit>{evidence.UNIT})\s*[):·-]?\s*(?:당|가격|판매가|은|는)?\s*(?P<price>{evidence.MONEY})(?!대|부터|이상|미만|~)")
    grouped = {}
    for source in sources:
        text = source["title"] + " " + source["excerpt"]
        if (source.get("link_available") is False or SPECIAL.search(text) or evidence.AD.search(text)
                or evidence.COMMAND.search(text) or not re.search(r"(?<!\w)"+re.escape(area)+r"(?:시|광역시|특별시)?(?!\w)",text)):
            continue
        sellers = {a or b for a,b in SELLER.findall(text)}
        months = set(evidence.reference_periods(text))
        rows = list(pattern.finditer(text))
        if len(sellers)!=1 or len(months)!=1 or len(rows)!=1:
            continue
        # Only tolerate additional prices on distinct, independently labelled menu rows.
        if any(len(re.findall(evidence.MONEY,line))>1 or
               (re.search(evidence.MONEY,line) and not pattern.search(line) and
                (product in line or not re.fullmatch(
                    rf"\s*[가-힣A-Za-z]{{2,20}}\s+(?:{evidence.UNIT})\s+(?:{evidence.MONEY})\s*",line)))
               for line in re.split(r"[|;\n]",text)):
            continue
        seller = sellers.pop()
        if own_name and (seller in own_name or own_name in seller):
            continue
        y,m = months.pop()
        if not 0 <= (today.year-y)*12+today.month-m <= 2:
            continue
        raw = rows[0]["price"].replace(",","")[:-1]
        price = Decimal(raw.rstrip("만")) * (10000 if raw.endswith("만") else 1)
        unit = rows[0]["unit"]
        if price <= 0 or price != int(price) or unit in ("기본","보통","일반","단품"):
            continue
        key = (f"{y}-{m:02}", UNITS.get(unit,unit))
        grouped.setdefault(key,{}).setdefault(seller, {})[int(price)] = source["url"]
    cohorts = [[dict(month=month,unit=unit,seller=s,price=p,url=url)
                for s,values in sellers.items() if len(values)==1 for p,url in values.items()]
               for (month,unit),sellers in grouped.items()]
    return max(cohorts,key=lambda rows:(len(rows), rows[0]["month"] if rows else ""),default=[])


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
