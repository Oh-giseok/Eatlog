"""Source selection and coverage of local menu offers. Never export shop identifiers."""
from collections import Counter
from decimal import Decimal
import re
from urllib.parse import urlsplit

from . import market_comparison as market, public_provider as provider, research_evidence as evidence
from .research_loop import fingerprint

MENU_SITES = ("diningcode.com","bluer.co.kr","siksinhot.com")
BLOG_SITES = ("blog.naver.com","tistory.com")


def route(plan, run):
    if (not plan or not plan.local or plan.purpose != "offer" or plan.period or plan.parts
            or not run.product or not run.market_scope.get("area") or plan.publishers):
        return None
    return ("menu","directory","blog")[min(run.calls,2)]


def public_profile(url):
    # Exact public detail paths, no extra parameters, redirects or subdomains.
    return bool(isinstance(url,str) and re.fullmatch(
        r"https://(?:www\.)?(?:diningcode\.com/profile\.php\?rid=[A-Za-z0-9]{6,16}"
        r"|bluer\.co\.kr/restaurants/[1-9]\d{0,8})",url))


def blog(url):
    host = urlsplit(url).hostname or ""
    return host.startswith(("blog.","m.blog.","cafe.")) or host.endswith(".tistory.com")


def shop(src,run):
    text = src["title"]+" "+src["excerpt"]
    if not evidence.area_found(run.market_scope["area"],text) or not evidence.contains(text,run.product):
        return None
    names = {a or b for a,b in market.SELLER.findall(text)} | set(market.QUOTED_SELLER.findall(src["title"]))
    if not names and (listed := evidence.directory_seller(src)):
        names.add(listed)
    if len(names)!=1:
        return None
    name = "".join(names.pop().split()).casefold()
    own = "".join((run.offer_own or "").split()).casefold()
    return None if own and (own in name or name in own) else fingerprint(name)


def profile_line(text,product):
    """Pick a complete single-product menu entry, never a review or a synthetic quote."""
    from . import price_context as pc
    if not text or not product:
        return None
    section=re.split(r"(?im)^\s*#{0,5}\s*(?:방문자 리뷰|블로그 리뷰|리뷰 목록|평가 참여|이용 후기)",text)[0]
    if evidence.COMMAND.search(re.sub(r"\s+","",text)) or evidence.AD.search(re.sub(r"\s+","",text)):
        return None
    # Site renderers often separate menu labels and prices with Markdown
    # table cells or a line break. Preserve a single row, never combine two items.
    section = re.sub(r"(?m)^\s*\|\s*([^\n|]+?)\s*\|\s*(\d[\d,]*\s*원)\s*\|?\s*$",
                     r"\1 \2",section)
    section = re.sub(r"(?m)^([^\n]{1,60})\n[ \t]*(\d[\d,]*\s*원)[ \t]*$",r"\1 \2",section)
    # Adjacent menu rows on a profile can be unrelated to this dish.
    names=pc.menu_names(product)
    options=[]
    for match in re.finditer(r"[^\n;|•]+",section):
        line=match[0].strip()
        if not line or len(line)>300 or not evidence.contains(line,product):
            continue
        if not evidence.menu_quote(names,line) or len(pc.AMOUNT.findall(line))!=1:
            continue
        if pc.qualified(line) or re.search("특대|특선|한정|런치|주말|평일|변동|시작|종료",line):
            continue
        if pc.qualified(section[max(0,match.start()-26):match.start()]):
            continue
        if set(evidence.reference_periods(section))-set(evidence.reference_periods(line)):
            continue
        options.append(line)
    if options:
        prices={pc.AMOUNT.search(line)[0].replace(",","") for line in options}
        return options[0] if len(prices)==1 else None
    return pc.menu_line(section,product) or pc.find_menu_context(section,product)[0]


def collect_listing(run, src, line, today, context=None):
    """Only a single identifiable public menu entry. Never infer a month from retrieval."""
    from . import price_context as pc
    seller = evidence.directory_seller(src)
    identity = shop(dict(src, excerpt=line), run)
    if not seller or not identity or identity != fingerprint("".join(seller.split()).casefold()):
        return
    text = src["title"]+" "+line
    if not public_profile(src["url"]) or evidence.AD.search(text) or evidence.COMMAND.search(text):
        return
    # Keep the adjacent header with the quote even if Markdown split them.
    heading = ""
    if context and line in context:
        prefix = context.split(line,1)[0].rstrip()
        if prefix and not pc.AMOUNT.search(prefix.splitlines()[-1]):
            heading = prefix.splitlines()[-1]
    if len(heading)>120:
        return
    compact = re.sub(r"\s+", "", heading+" "+text)
    periods = set(evidence.reference_periods(text))
    years = {int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d{2})년", compact)}
    if years - {today.year} - {y for y,_ in periods}:
        return
    if len(periods)>1 or any(not 0 <= (today.year-y)*12+today.month-m <= 2 for y,m in periods):
        return
    if src.get("published_date"):
        try:
            posted = market.date.fromisoformat(str(src["published_date"])[:10])
        except ValueError:
            return
        if not 0 <= (today-posted).days <= 183:
            return
    match = evidence.menu_quote(pc.menu_names(run.product),line)
    if not match or len(pc.AMOUNT.findall(line)) != 1:
        return
    compact = re.sub(r"\s+", "", line)
    raw = match["price"].replace(",","")[:-1]
    price = Decimal(raw.rstrip("만")) * (10000 if raw.endswith("만") else 1)
    if price <= 0 or price != int(price):
        return
    unit = market.UNITS.get(match["unit"],match["unit"])
    if unit in (None,"기본","일반","단품","보통"):
        unit = "단위 미확인"
    if periods and unit != "단위 미확인":
        return  # Fully specified quotes must pass the existing A checks.
    row = dict(unit=unit,price=int(price),url=src["url"])
    # Only a literal item/unit/amount may pass without a semantic judgment.
    if not heading and match.span()==(0,len(compact)) and not pc.qualified(src["title"]) and not market.SPECIAL.search(src["title"]):
        run.listing_candidates.setdefault(identity,{}).setdefault((unit,int(price)),row)
    elif run.listing_reviewer and len(run.listing_review)<24:
        from .privacy import ModelBoundary
        excerpt = (heading+" "+line).strip()
        if len(excerpt)<=420 and ModelBoundary().minimize_text(excerpt)==excerpt:
            run.listing_review.setdefault((identity,excerpt),(row,run.product))


def review_listings(run):
    """One bounded review of contextual menu entries. Missing/ambiguous results stay out."""
    from . import price_context as pc
    from .research_loop import SYNTHESIS_RESERVE
    seconds = run.remaining()-SYNTHESIS_RESERVE
    if not run.listing_review or not run.listing_reviewer or seconds<=1:
        return
    pending = list(run.listing_review.items())
    run.listing_review.clear()
    docs = {i:dict(document=i,title="공개 메뉴 · 대상 "+product,excerpt=excerpt)
            for i,((_,excerpt),(_,product)) in enumerate(pending)}
    try:
        result = pc.Review.model_validate(run.listing_reviewer(list(docs.values()), seconds))
    except Exception:
        return
    counts = Counter(f.document for f in result.findings)
    for f in result.findings:
        if f.kind!="current_regular" or counts[f.document]!=1 or f.document not in docs:
            continue
        (identity,excerpt),(row,_) = pending[f.document]
        if f.passage!=excerpt or pc.AMOUNT.findall(excerpt)!=[f.amount]:
            continue
        run.listing_candidates.setdefault(identity,{}).setdefault((row["unit"],row["price"]),row)


def grade_listings(run, usable, reference, identified, today):
    groups = {}
    listed, conflicts = set(), set()
    for key, choices in run.listing_candidates.items():
        identified.add(key)
        if key in usable:
            continue
        if len(choices)!=1:
            conflicts.add(key)
            continue
        row = next(iter(choices.values()))
        listed.add(key)
        groups.setdefault(row["unit"],[]).append(row)
    reference -= usable | listed | conflicts
    run.undated_references[:] = [r for r in run.undated_references
                                 if shop(r,run) not in usable | listed | conflicts]
    samples = [dict(unit=unit,rows=rows,**market.price_summary([Decimal(r["price"]) for r in rows]))
               for unit,rows in groups.items()]
    run.price_grades = dict(a=len(usable),b=len(listed),c=len(reference),
                            d=len(identified-usable-listed-reference),samples=samples,
                            checked=today.isoformat(),product=run.product,area=run.market_scope.get("area"))
    return listed, conflicts


def prepare(rows,run,plan,today,lane,transport):
    from .external_search import public_source
    from .privacy import ModelBoundary
    counts = Counter(price_profile_snippets=0,price_profile_allowed=0,price_profile_requested=0,price_profile_returned=0,
                     price_profile_recovered=0,price_profile_failed=0,price_blog_separated=0)
    counts["price_lane_"+lane] = len(rows)
    boundary = ModelBoundary()
    candidates, eligible = [], {}
    for row in rows:
        src=public_source(row)
        if not src or not src.get("link_available",True):
            continue
        url=src["url"]
        if boundary.minimize_text(url)!=url:
            continue
        if identity:=shop(src,run):
            run.offer_shops.add(identity)
        if blog(url):
            counts["price_blog_separated"] += 1
            if lane!="blog":
                continue
        line = profile_line(row["content"],run.product) if public_profile(url) else None
        if line:
            if boundary.minimize_text(line)==line and shop(dict(src,excerpt=line),run):
                if url==row["url"] and boundary.minimize_text(src["title"])==src["title"]:
                    collect_listing(run,src,line,today,row["content"])
                candidates.append(dict(row,content=line))
                counts["price_profile_snippets"]+=1
        candidates.append(row)
        if not public_profile(url) or url!=row["url"] or url not in run.public_links:
            continue
        counts["price_profile_allowed"] += 1
        # Only incomplete, city- and product-matched public profiles.
        text=src["title"]+" "+row["content"]
        if (not evidence.area_found(plan.area or run.market_scope["area"],text)
                or not evidence.contains(text,run.product)
                or evidence.AD.search(re.sub(r"\s+","",text))
                or evidence.COMMAND.search(re.sub(r"\s+","",text))):
            continue
        checked = dict(src,excerpt=line) if line else src
        if not any(q["comparable"] for q in market.quotes(
                [checked],run.market_scope["area"],run.product,today,run.offer_own)):
            eligible.setdefault(url,row)
    if eligible and not run.extracts and run.remaining()>13:
        chosen=list(eligible)[:3]
        counts["price_profile_requested"]=len(chosen)
        try:
            pages=provider.extract(chosen,run=run,transport=transport)
        except provider.SearchUnavailable:
            counts["price_profile_failed"]=1
            pages={}
        counts["price_profile_returned"]=len(pages)
        for url,body in pages.items():
            if url not in chosen:
                continue
            compact=re.sub(r"\s+","",body)
            if evidence.AD.search(compact) or evidence.COMMAND.search(compact):
                continue
            # Read the menu section only. Never import customer reviews as prices.
            section=re.split(r"(?im)^\s*#{0,5}\s*(?:방문자 리뷰|블로그 리뷰|리뷰 목록|평가 참여|이용 후기)",body)[0]
            line=profile_line(section,run.product)
            if not line:
                continue
            row=eligible[url]
            clean=boundary.minimize_text(line)
            if clean!=line:
                continue
            # Keep a better snippet if the extracted line discarded verified context.
            before=public_source(row)
            after=public_source(dict(row,content=clean))
            if not after or not shop(after,run):
                continue
            if evidence.reference_periods(before["excerpt"]) and not evidence.reference_periods(clean):
                continue
            if boundary.minimize_text(after["title"])==after["title"]:
                collect_listing(run,after,clean,today,section)
            candidates.insert(0,dict(row,content=clean))
            counts["price_profile_recovered"]+=1
    # Search order alone does not certify ownership of a page.
    if lane=="menu":
        candidates.sort(key=lambda r: not bool(re.search("메뉴판|공식|판매가|가격표",r["title"])))
    return candidates,dict(counts)


LISTING_GUIDANCE = (
    " grade_b_signals are undated or portion-uncertain public menu listings, not verified market prices. "
    "For hypothesis_only, use only to identify a risk to test. For conditional_check, discuss possible "
    "price resistance or underpricing ONLY if the store's portion and selling terms are demonstrably "
    "equivalent; otherwise give a verification step. Explain qualitatively how this weak signal affects "
    "your proposed test, or why it does not. Label it B등급 참고. The server presents numbers separately. "
    "Do not quote B numbers, pool with A, infer profit/demand or change a price solely from B. "
    "Prefer verified comparable A and store facts. No URL or citation for B."
)


def judgment_signals(grades):
    """A single listing stays display-only. Count within each selling unit."""
    signals = []
    for group in grades.get("samples", []):
        count = len(group["rows"])
        if count < 2:
            continue
        known = group["unit"] != "단위 미확인"
        signals.append(dict(stores=count, unit=group["unit"], median_krw=group["median"],
                            low_krw=group["low"], high_krw=group["high"],
                            use="conditional_check" if known and count >= 3 else "hypothesis_only"))
    return signals


def display_grades(grades, views):
    """Attach public links only to the final card, never model context or telemetry."""
    if not grades or not sum(grades[k] for k in "abcd"):
        return ""
    card = next((v for v in views if v.get("kind")=="decision_options"),None)
    if card is not None:
        card["price_grades"] = grades
    lines = ["검색에서 식별한 매장 기준 · A 기준월·단위 확인 {a}곳 · B 메뉴판 참고 {b}곳 · C 기타 참고 {c}곳 · D 제외·미확보 {d}곳".format(**grades)]
    def won(number):
        return f"{number:,.2f}".rstrip("0").rstrip(".")
    for sample in grades["samples"]:
        n = len(sample["rows"])
        lines.append(f'B등급 {grades["product"]} ({sample["unit"]}, {n}곳) · '
                     f'중앙값 {won(sample["median"])}원 · 평균 {won(sample["mean"])}원 · '
                     f'{sample["low"]:,}~{sample["high"]:,}원')
    if grades["b"]:
        lines.append("B등급은 적용 시점 또는 단위가 불확실한 공개 표시가입니다. 지역 시세 판단에는 사용하지 않았습니다.")
    return "\n".join(lines)


def coverage(run, valid, today):
    review_listings(run)
    identified=set(run.offer_shops)
    usable=set()
    reference=set()
    for row in run.undated_references:
        if name:=shop(row,run):
            reference.add(name)
            identified.add(name)
    for src in valid:
        if name:=shop(src,run):
            identified.add(name)
    for row in market.quotes(valid,run.market_scope.get("area"),run.product,today,run.offer_own):
        identity=fingerprint("".join(row["seller"].split()).casefold())
        identified.add(identity)
        if row["comparable"]:
            usable.add(identity)
        else:
            reference.add(identity)
    listed, conflicts = grade_listings(run,usable,reference,identified,today)
    run.offer_status = {identity:("comparable" if identity in usable else
                                 "listed" if identity in listed else "reference" if identity in reference else "missing")
                        for identity in identified}
    result=dict(price_identified_shops=len(identified),price_verified_shops=len(usable),
                price_unverified_shops=len(identified-usable),
                price_reference_shops=len(reference),price_missing_shops=run.price_grades["d"],
                price_grade_a=len(usable),price_grade_b=len(listed),price_grade_c=len(reference),
                price_grade_d=run.price_grades["d"],price_listing_conflicts=len(conflicts))
    if identified:
        result["price_ab_coverage_bp"]=round(len(usable|listed)*10000/len(identified))
        result["price_shop_coverage_bp"]=round(len(usable)*10000/len(identified))
        result["price_any_coverage_bp"]=round(len(usable|listed|reference)*10000/len(identified))
    return result
