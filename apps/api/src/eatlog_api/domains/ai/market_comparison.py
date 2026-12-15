"""Local comparison of accepted public evidence. Never serialize store records to a provider."""
import re
from dataclasses import replace
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

from . import research_evidence as evidence

PROFILE = "get_own_store_operations"
SELLER = re.compile(r"(?:상호|매장명)\s*[:：]\s*([가-힣A-Za-z]{2,20})(?![가-힣A-Za-z0-9])|(?<!\w)([가-힣A-Za-z]{2,16}(?:본점|지점|식당))(?!\w)")
UNITS = {"한그릇":"1그릇","한잔":"1잔","한개":"1개","1인":"1인분"}
SPECIAL = re.compile("세트|코스|특선|특대|프리미엄|대용량|할인가|배달|포장|추가요금|한정가")


def public_scope(observations, vocabulary):
    store = observations.get(PROFILE, {}).get("store") or {}
    if store.get("is_published") is not True:
        return {}
    # Only approved coarse city tokens from the administrative prefix. No street or identity.
    words = str(store.get("address") or "").split()[:2]
    area = next((m[1] for w in words if (m := re.fullmatch(
        r"([가-힣]{2,8}?)(?:특별시|광역시|특별자치시|시)", w)) and m[1] in vocabulary), None)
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


def compare(rows, area, own, description):
    if not rows:
        return None
    values = [Decimal(row["price"]) for row in rows]
    mean = sum(values)/len(values)
    mid = median(values)
    def rounded(x):
        return float(x.quantize(Decimal(".01"),rounding=ROUND_HALF_UP))
    result = dict(area=area, rows=rows, mean=rounded(mean), median=rounded(mid),
                  low=int(min(values)), high=int(max(values)))
    # A registered price alone does not establish the serving size or composition.
    units = {UNITS.get(u,u) for u in re.findall(r"(?<![\d.])"+evidence.UNIT,description)}
    if (own is not None and not SPECIAL.search(description) and rows[0]["unit"] in units
            and len(units - {"기본","보통","일반","단품"})==1 and re.search("기본|보통|일반|단품",description)):
        gap = Decimal(str(own))-mid
        result.update(own=own, difference=rounded(gap), difference_pct=rounded(gap*100/mid))
    return result
