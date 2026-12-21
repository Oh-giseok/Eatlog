"""Build an editorial layer over sanitized turns and typed, server-observed metrics."""
import re
from collections import Counter, defaultdict
from decimal import Decimal
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


STATUS = {"confirmed":"확정", "admitted":"입장", "arrived":"도착", "cancelled":"취소",
          "no_show":"미방문", "grace_expired":"유예시간 만료", "call_expired":"호출 만료",
          "waiting":"대기", "called":"호출", "completed":"완료", "pending":"대기 중"}
CATEGORY = {"proposal":"기존 답변의 운영 제안", "interpretation":"기존 답변의 해석",
            "observation":"대화에서 확인한 집계", "source":"외부 자료 검토"}
NUMBER = re.compile(r"(?<![\d.])(?P<n>-?\d[\d,]*(?:\.\d+)?)\s*(?P<scale>만|천)?\s*(?P<unit>원|건|명|팀|개|분|점|%|시)?")
PROPOSAL = re.compile(r"제안|권장|권합니다|추천|검토|점검|시도|비교해|해보|해 보|하세요|시범|방안|전략|계획")
OPINION = re.compile(r"해석|판단|가능성|가설|시사|보입니다|어렵|한계|제한|표본|부족|수 있|단정")
FILE_DIALOG = re.compile(r"(?:파일|다운로드|PDF|Word|JSON).{0,100}?(?:저장해|생성하거나|형식을 선택|만들어 달라|다운로드해)",re.I)
SENTENCES = re.compile(r"(?<=[.!?。])\s+|\n+")
# 채팅의 파일 전달 안내는 분석 내용이 아니다. 보고서 본문에 옮기지 않는다(#7).
DELIVERY = re.compile(r"(?:PDF|Word|워드|JSON|보고서|파일|산출물)\S{0,4}\s?\S{0,12}?\s?(?:저장|다운로드|생성)"
                      r"(?:하도록\s*처리|되었|됐|했|완료|해\s*두었|해\s*드렸)(?!다는|다고|는지)|분석\s*산출물에서\s*확인"
                      r"|(?:PDF|Word|워드|JSON|보고서|파일)\S{0,3}\s?(?:저장|생성|작성)\S{0,2}\s?위(?:한|해)"
                      # 저장 여부를 부정하는 안내('…분석을 저장했다고 말씀드릴 수는 없습니다')도 분석 내용이 아니다.
                      r"|(?:분석|보고서|파일|자료)\S{0,2}\s?저장(?:했다고\s*(?:말씀|볼|할)|할\s*수\s*없|하지\s*못|이\s*어렵)"
                      # 파일 형식을 말하는 문장은 보고서 제작 안내다. '키워드'는 형식 이름이 아니다.
                      r"|(?<![A-Za-z])(?:PDF|Word|DOCX?|JSON)(?![A-Za-z])|(?<![가-힣])워드", re.I)


def status_name(code):
    return STATUS.get(code,"기타 상태")


def label_metrics(metrics):
    for m in metrics:
        field, _, code = m["field"].partition(":")
        if field in {"reservation_status","reservation_share","waitlist_status"}:
            m["name"] = ("예약 " if field.startswith("reservation") else "웨이팅 ") + status_name(code)
            if field == "reservation_share":
                m["name"] += " 비중"


def analysis_turns(material):
    linked = {m["message"] for m in material["metrics"]} | {s.get("message") for s in material["sources"]}
    result = []
    request = ""
    for idx, msg in enumerate(material["conversation"],1):
        text = msg["text"].strip()
        if msg["role"] == "user":
            request = text
        elif text and "개별 고객 관련 대화 또는 승인 상세 생략" not in text:
            if idx not in linked and FILE_DIALOG.search(text) and not PROPOSAL.search(text.replace("선택해 주세요","")):
                continue
            result.append((idx,request,text))
    return result


def has_editorial_answer(material):
    return any(PROPOSAL.search(text) or OPINION.search(text) or len(text.split()) >= 8
               for _,_,text in analysis_turns(material))


def _cited_indicator(body, src):
    """Only retain a single named statistic bound to its own cited period and unit."""
    from .research_evidence import PERIOD, PUBLIC_DOMAINS, claim_supported
    from urllib.parse import urlsplit
    host = urlsplit(src["url"]).hostname or ""
    if not any(host == d or host.endswith("." + d) for d in PUBLIC_DOMAINS):
        return False
    match = re.fullmatch(
        r"(20\d\d년\s*\d{1,2}월)\s+([가-힣]{2,14}(?:지수|상승률|하락률|증가율))(?:는|은|이|가|:)?\s*"
        r"([-+]?\d+(?:\.\d+)?%?)(?:입니다|이다)?[.]?", body)
    if not match:
        return False
    period, metric, value = match.groups()
    text = src["title"] + " " + src["excerpt"]
    periods = PERIOD.findall(text)
    if not periods or set(periods) != set(PERIOD.findall(period)):
        return False
    if metric.endswith("률") != value.endswith("%"):
        return False
    return (claim_supported(body, text) and
            bool(re.search(re.escape(metric) + r"(?:\([A-Z]{2,10}\))?(?:는|은|이|가|:)?"
                           + r"(?:" + str(int(periods[0][1])) + r"월중)?"
                           + re.escape(value) + r"(?![\d.%원])", re.sub(r"\s+", "", src["excerpt"]))))


def sentences(text):
    heading = ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#") or line.endswith(":") or (line.startswith("**") and line.endswith("**") and not re.search(r"[.!?]\*\*$",line)):
            heading = line.strip("#*: ").strip()
            continue
        line = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "",line).replace("**","").strip()
        for code, label in STATUS.items():
            line = re.sub(r"\b"+code+r"\b",label,line)
        # Attach a citation placed after a full stop to its preceding claim.
        line = re.sub(r"([.!?。])\s+(〔출처[^〕]+〕)", r" \2\1", line)
        for sentence in SENTENCES.split(line):
            if sentence and not DELIVERY.search(sentence):
                yield heading, sentence.strip()


def match_numbers(sentence, metrics, indices):
    """A matching numeral alone cannot qualify a different metric or unit."""
    refs = []
    # Calendar references can be checked independently of metric quantities.
    for i in indices:
        period = metrics[i]["period"]
        start, end = period.get("start_date"), period.get("end_date")
        if not start or not end: continue
        first,last = date.fromisoformat(start[:10]),date.fromisoformat(end[:10])
        if (first.year, first.month)==(last.year,last.month):
            span=f"{first.year}년 {first.month}월 {first.day}~{last.day}일"
            if span in sentence:
                sentence = sentence.replace(span," ").replace(f"최근 {(last-first).days+1}일"," ")
    matches = list(NUMBER.finditer(sentence))
    for pos, token in enumerate(matches):
        n = Decimal(token["n"].replace(",","")) * {None:1,"천":1000,"만":10000}[token["scale"]]
        unit = token["unit"]
        before = sentence[matches[pos-1].end() if pos else 0:token.start()]
        after = sentence[token.end():matches[pos+1].start() if pos+1<len(matches) else None]
        if unit == "건" and "각각" in before:
            hours=[int(t["n"]) for t in matches[:pos] if t["unit"]=="시"]
            found=[i for i in indices if metrics[i]["field"] in {f"arrival_hour:{h:02}" for h in hours}
                   and Decimal(metrics[i]["exact_value"])==n]
            if not hours or len(found)!=len(set(hours)):return None
        elif unit == "시":
            found = [i for i in indices if metrics[i]["field"] == f"arrival_hour:{int(n):02}"]
        else:
            options = []
            for i in indices:
                m = metrics[i]
                scope = sentence[:token.start()]
                wait = scope.rfind("웨이팅") > scope.rfind("예약")
                if wait and m["field"].startswith("reservation_"):
                    continue
                if m["unit"] != ("KRW" if unit=="원" else unit) and not (wait and unit=="건" and m["unit"]=="팀"):
                    continue
                words = [m["name"], *m["name"].split()]
                if m["field"]=="guest_count":words.append("방문객")
                if m["field"]=="waitlist_total":words.append("웨이팅")
                if m["field"]=="admitted_sample" and wait:
                    words.extend(["입장","입장한 웨이팅"])
                if m["field"]=="waitlist_total":words.append("웨이팅 신청")
                # Prefer the closest explicit preceding metric. Korean prose can
                # also place an amount before its label.
                for word in words:
                    if len(word)<2: continue
                    if re.match(r"(?:은|는|이|가)\s*"+re.escape(word), after):
                        options.append((-1,0,-len(word),i))
                    if word in before:
                        options.append((0,len(before)-before.rfind(word)-len(word),-len(word),i))
                    elif word in after:
                        options.append((1,after.index(word),-len(word),i))
            best = min((v[:3] for v in options),default=None)
            found = [i for *score,i in options if tuple(score)==best and Decimal(metrics[i]["exact_value"])==n]
        if not found:
            return None
        refs.extend(found)
    return sorted(set(refs))


def add_category_charts(report, *, include_other=True, include_menu=False):
    metrics = report["metrics"]
    groups = defaultdict(list)
    existing = {frozenset(c["indices"]) for c in report["charts"]}
    for i,m in enumerate(metrics):
        family,sep,_ = m["field"].partition(":")
        if family == "menu_quantity" and not include_menu:
            continue
        if not include_other and family not in ("segment", "catalog","reference_volume","menu_quantity"):
            continue
        if family == "segment":
            # Separate sales and discounts even when both are in won.
            family = "segment:" + m["field"].rsplit(":",1)[-1]
        if sep and not m["conflict"] and family not in {"reservation_share","price_scenario","simulation","trial"}:
            groups[(family,m["unit"],str(m["period"]),m["source"],m["basis"],m["message"])].append(i)
    for (family,unit,_,source,basis,_),indices in groups.items():
        if len(indices)<2 or frozenset(indices) in existing:continue
        if family=="reservation_status" and any(metrics[i]["field"].startswith("reservation_share:") for c in report["charts"] for i in c["indices"]):
            continue
        if family == "menu_quantity":
            indices.sort(key=lambda i: -Decimal(metrics[i]["exact_value"]))
        elif not family.startswith("segment:") and family != "catalog":
            indices.sort(key=lambda i:metrics[i]["field"])
        title = {"menu_quantity":"메뉴별 판매 수량","arrival_hour":"시간대별 방문 건수","waitlist_status":"웨이팅 상태별 팀 수",
                 "catalog":"우리 매장과 등록 표본 비교",
                 "reference_volume":"표본 비교 가격 적용 시 매출 유지 조건 · 동일 구성 가정",
                 "segment:orders":"구간별 주문 건수", "segment:units":"구간별 판매 수량",
                 "segment:item_amount":"구간별 주문 항목 금액", "segment:item_discount":"구간별 할인액",
                 "reservation_status":"예약 상태별 건수","visit_channel":"방문 유형별 건수"}.get(family,source+" 항목별 비교")
        if family.startswith("segment:"):
            title = title.replace("구간별","시간대별" if "시간대별 POS" in basis else "요일별")
        data = [{"label":metrics[i]["name"],"period":metrics[i]["period"],"value":metrics[i]["value"],
                 "exact_value":metrics[i]["exact_value"],"metric_index":i} for i in indices]
        report["charts"].append({"title":title,"type":"bar","labels":"name","unit":unit,"indices":indices,
                                 "periods":[metrics[indices[0]]["period"]],"data":data})


def add_sensitivity(report):
    """Only compare quantities from the same quoted price and observation."""
    groups=defaultdict(list)
    for i,m in enumerate(report["metrics"]):
        match=re.fullmatch(r"simulation:(\d+(?:\.0+)?):(revenue|contribution)",m["field"])
        if not match or m.get("classification")!="scenario" or m["conflict"]:
            continue
        quantity,measure=match.groups()
        groups[(m["message"],str(m["period"]),m["basis"],measure,m["unit"])].append((Decimal(quantity),i))
    for (_,_,_,key,unit),series in groups.items():
        if len(series)<2 or len({q for q,_ in series})!=len(series):
            continue
        points=[]
        for quantity,i in sorted(series):
            metric=report["metrics"][i]
            points.append(dict(label=f"{int(quantity):,}개",metric_index=i,period=metric["period"],
                               value=metric["value"],exact_value=metric["exact_value"]))
        label="매출" if key=="revenue" else "공헌이익"
        title=metric["name"].rsplit(" · ",1)[0]+" · 가정 판매량별 "+label+" (예측 아님)"
        report["charts"].append(dict(type="bar",labels="scenario",title=title,unit=unit,
            indices=[p["metric_index"] for p in points],periods=[metric["period"]],data=points))


def add_daily_comparisons(report, relevant):
    groups = defaultdict(dict)
    metrics = report["metrics"]
    for i, m in enumerate(metrics):
        day = m["period"].get("date")
        if not day or i not in relevant or m["conflict"]:
            continue
        identity = (m["name"], m["source"], m["basis"], m["unit"], m.get("timezone"))
        groups[identity][day] = i
    existing = {frozenset(c["indices"]) for c in report["charts"]}
    for (name, _, _, unit, _), days in groups.items():
        indices = [days[d] for d in sorted(days)]
        if len(indices)<2 or frozenset(indices) in existing:
            continue
        points = [{"label":day,"period":metrics[i]["period"],"value":metrics[i]["value"],
                   "exact_value":metrics[i]["exact_value"],"metric_index":i} for day,i in sorted(days.items())]
        report["charts"].append({"title":name+" 일별 비교","type":"line" if len(indices)>2 else "bar",
                                 "labels":"period","unit":unit,"indices":indices,"data":points,
                                 "periods":[p["period"] for p in points]})


def comparison_insight(chart, metrics):
    """One verifiable reading of the plotted observations, without causal inference."""
    rows = [metrics[i] for i in chart["indices"]]
    if [m["field"] for m in rows] == ["reference_volume:baseline_units","reference_volume:minimum_units"]:
        return (f"기준 판매량 {Decimal(rows[0]['exact_value']):,f}개에서 최소 {Decimal(rows[1]['exact_value']):,f}개가 "
                "필요합니다. 실제 수요 예측이나 권장 가격은 아닙니다.")
    if len(rows) < 2 or any(m.get("classification") == "scenario" for m in rows):
        return
    def value(m):
        return Decimal(m["exact_value"])
    def amount(m):
        n = format(value(m), ",f")
        return (n.rstrip("0").rstrip(".") if "." in n else n) + ("원" if m["unit"]=="KRW" else m["unit"])
    if rows[0]["field"] == "catalog:own" and rows[1]["field"] in ("catalog:median","catalog:mean") and value(rows[1]) > 0:
        ratio = value(rows[0])/value(rows[1])
        return f"{rows[0]['name']} {amount(rows[0])}은 표본 {'평균 가격' if rows[1]['field']=='catalog:mean' else '중앙값'} {amount(rows[1])}의 {ratio:,.2f}배입니다.\n{rows[0]['basis']}"
    if chart["labels"] == "period" and len({m["field"] for m in rows}) == 1:
        first,last = rows[0],rows[-1]
        start,end = (m["period_bounds"]["start"] for m in (first,last))
        if start and end and start < end:
            return f"{first['name']} 비교 · {start[:10]} 기준 {amount(first)} → {end[:10]} 기준 {amount(last)}"
    if chart["labels"] == "name" and len({m["field"].split(':')[0] for m in rows}) == 1:
        high = max(rows,key=value)
        if sum(value(m)==value(high) for m in rows)==1 and value(high)>0:
            return f"표시된 항목 중 최댓값은 {high['name']} {amount(high)}입니다."


def summarize_comparisons(report):
    """Use the latest comparable snapshot when topic-level KPIs are missing."""
    metrics = report["metrics"]
    charts = report["charts"]
    for chart in charts:
        insight = comparison_insight(chart, metrics)
        if insight:
            chart["insight"] = insight
    def priority(chart):
        row = metrics[chart["indices"][0]]
        field = row["field"]
        return (-row["message"], field != "catalog:own", field.startswith("segment:") and not field.endswith(":item_amount"))
    charts.sort(key=priority)
    first = charts[0]
    fields = [metrics[i]["field"] for i in first["indices"]]
    summary = report["summary"]
    if fields in (["catalog:own","catalog:median"],["catalog:own","catalog:mean"]) and first.get("insight"):
        takeaway = first["insight"]
    elif all(f.startswith("segment:") for f in fields):
        same = [c for c in charts if metrics[c["indices"][0]]["message"] == metrics[first["indices"][0]]["message"]
                and metrics[c["indices"][0]]["field"].startswith("segment:")]
        takeaway = next((c["insight"] for c in same if c.get("insight")), f"기록이 있는 {len(fields)}개 구간을 비교했습니다.")
        if any(metrics[c["indices"][0]]["field"].endswith(":item_amount") for c in same):
            takeaway += " 주문 항목 금액은 환불과 주문 단위 혜택을 반영한 순결제액과 다를 수 있습니다."
    elif first.get("insight") and summary.startswith("저장된 조회 결과에서"):
        takeaway = first["insight"]
    else:
        return
    if summary.startswith("저장된 조회 결과에서"):
        report["summary"] = takeaway
    elif fields[0]=="catalog:own" and takeaway not in summary:
        report["summary"] = summary + "\n" + takeaway
    report["limitations"] = [v for v in report["limitations"] if v != "판단에 사용할 주제별 집계가 부족합니다."]


def structure(report, turns, topics, overview, material):
    metrics = report["metrics"]
    seen = {report["summary"]}
    sections = [s for s in report["analysis_sections"] if not s.get("from_conversation")]
    seen.update(s["body"] for s in sections)
    mentions = Counter()
    coverage = []
    editorial = []
    for message, request, text in turns:
        indices = [i for i,m in enumerate(metrics) if m["message"]==message and not m["conflict"]]
        sources = [s for s in report["sources"] if s.get("message")==message]
        counts = Counter()
        citations=material["conversation"][message-1].get("citations",{})
        # The generated reference note already has a typed chart. It isn't model prose.
        for note in material["conversation"][message-1].get("catalog_notes", []):
            text = text.replace(note, "")
        for heading, body in sentences(text):
            referenced = {url for marker,url in citations.items() if marker in body}
            for marker in citations:
                body = re.sub(r"\[([^\]]*)\]\(" + re.escape(marker) + r"\)", "", body)
                body = body.replace(marker, "").strip()
            body = re.sub(r"\s+([.!?。])", r"\1", body).strip()
            if not body:continue
            if re.search(r"^(?:사용자|고객님|챗봇|assistant|user|EatLog AI)\s*[:：]|(?:알려드릴까요|선택해 주세요|도와드릴까요|더 궁금|질문해 주세요)", body, re.I):
                continue
            if re.fullmatch(r"(?:안녕하세요[,!. ]*)?(?:EatLog AI입니다[.! ]*)?",body,re.I):continue
            if body in seen or "[생략]" in body or "[보호된 내용 생략]" in body:continue
            refs = match_numbers(body,metrics,indices)
            quoted=[s for s in sources if body.rstrip(".") in s.get("excerpt","")]
            if refs is None and not quoted and len(referenced) == 1:
                quoted = [s for s in sources if s["url"] in referenced and _cited_indicator(body, s)]
            if refs is None and quoted:
                refs=[]
            if refs is None:
                counts["unverified_numeric"] += 1
                # Preserve independent qualitative advice following a claim
                # whose number cannot be verified. Never strip a number from a claim.
                clauses = [v.strip() for v in re.split(r"[;；]|[.]\s+|\s+[—–]\s+",body)]
                advice = [v for v in clauses if not NUMBER.search(v) and PROPOSAL.search(v)]
                if not advice:continue
                body=" ".join(advice)
                refs=[]
            if quoted and not refs:
                kind = "source"
            elif OPINION.search(body):
                kind = "interpretation"
            elif PROPOSAL.search(heading+" "+body):
                kind = "proposal"
            elif refs:
                kind = "observation"
            elif sources and any(body in s.get("excerpt","") for s in sources):
                kind = "source"
            elif len(body.split()) >= 4 and not re.search(r"안녕하세요|도와드릴까요|무엇을 도와",body):
                kind = "interpretation"
            else:
                counts["unverified"] += 1
                continue
            urls = [s["url"] for s in sources if s.get("excerpt") and
                    (body.rstrip(".") in s["excerpt"] or s["excerpt"] in body or s["url"] in referenced)]
            section = {"category":CATEGORY[kind],"heading":heading or CATEGORY[kind],"body":body,
                       "messages":[message],"metric_indices":refs,"source_urls":urls,"from_conversation":True,
                       "evidence_class":"recorded_metric" if refs else "published_source" if urls else "assistant_perspective"}
            editorial.append(section)
            counts[kind]+=1
            seen.add(body)
            mentions.update(refs)
        coverage.append({"message":message,**counts})
    report["analysis_sections"] = sections + editorial
    # A strategy quoted from the conversation needs no invented priority, impact or KPI.
    plans=[plan for plan in report["strategies"] if not plan.get("from_conversation")]
    for section in editorial:
        if section["category"]!=CATEGORY["proposal"] or any(p["action"]==section["body"] for p in plans):
            continue
        plans.append({"title":section["heading"],"priority":"","rationale":"","action":section["body"],
                      "indicator":"","expected_effect":"","messages":section["messages"],
                      "metric_indices":section["metric_indices"],"source_urls":section["source_urls"],
                      "from_conversation":True})
    report["strategies"]=plans
    if turns:
        request = turns[-1][1]
        # Retain the rendering intent only, never the original user prompt.
        if "전체" in request and "일별" in request:
            report["analysis_request"] = "전체 일별 내역"
        if request and (overview or not topics or not metrics):
            subject = re.fullmatch(r"([가-힣A-Za-z ]{2,25}?)(?:을|를)\s*(?:정리|분석)해\s*주세요[.!?]?", request)
            if subject and not topics:
                report["analysis_purpose"] = subject[1].strip() + " 관련 지표를 검토합니다."
            if not topics:
                from .report_fields import FIELDS
                labels = {FIELDS[m["field"]][0] for m in metrics
                          if m["field"] in FIELDS and not m.get("conflict")}
                if len(labels) == 1:
                    report["report_title"] = next(iter(labels)) + " 분석 보고서"
    eligible = [i for i,m in enumerate(metrics) if not m["conflict"] and m["period_role"]!="comparison"]
    if overview or len(topics)>1:
        featured = []
        for i in sorted(mentions,key=lambda i:-mentions[i]) + report["key_metric_indices"]:
            if i in eligible and all(metrics[j]["field"]!=metrics[i]["field"] for j in featured):
                featured.append(i)
        if not featured:
            featured=list(dict.fromkeys(eligible))[:3]
        # Prioritize distinct concepts over multiple subdivisions of the same status.
        families = set()
        chosen = []
        for i in featured:
            family = metrics[i]["field"].split(":")[0]
            if family not in families:
                families.add(family)
                chosen.append(i)
        report["key_metric_indices"]=chosen[:6]
    if overview or not metrics or (editorial and not any(m["field"]=="paid_amount" for m in metrics)):
        highlights = [("기존 답변의 해석 — " if s["category"]==CATEGORY["interpretation"] and not s["metric_indices"] and not s["source_urls"] else "") + s["body"]
                      for s in sorted(editorial,key=lambda s:-s["messages"][0]) if s["category"]!=CATEGORY["proposal"]]
        highlights += [s["body"] for s in editorial if s["category"]==CATEGORY["proposal"]]
        if highlights:
            report["summary"] = " ".join(highlights[:2])
    backed = {i for s in editorial for i in s["metric_indices"]}
    report["analysis_sections"] = [s for s in report["analysis_sections"]
        if not (s.get("from_snapshot") and s["heading"]=="주요 관측 결과"
                and set(s["metric_indices"]).issubset(backed))]
    if not metrics:
        report["limitations"] = [v for v in report["limitations"]
                                  if not v.startswith(("이 대화에 저장된 외부","판단에 사용할 주제별"))]
    add_category_charts(report, include_other=overview or "방문" in topics, include_menu="결제" in topics)
    add_sensitivity(report)
    add_daily_comparisons(report, set(eligible) if overview else set(mentions))
    # Keep confirmed zeros in the evidence table. A categorical chart with
    # no magnitude has no visual comparison; a flat time series still does.
    report["charts"] = [
        chart for chart in report["charts"]
        if chart.get("type") == "line"
        or any(Decimal(str(point["exact_value"])) != 0 for point in chart["data"])
    ]
    if any(row.get("unverified_numeric") for row in coverage):
        report["limitations"].append("대화에서 언급한 수치 중 항목·단위·값을 저장 근거와 대조할 수 없는 문장은 제외했습니다.")
    if not any(re.search(r"방문[^.!?\n]{0,24}표본|표본[^.!?\n]{0,24}방문",text) for _,_,text in turns):
        # Earlier revisions inferred a visit-sample warning even when the
        # recorded caveat applied to wait times; discard that derived sentence.
        report["limitations"]=[v for v in report["limitations"] if v !=
            "해당 기간의 방문 표본만으로 장기 매출 추세나 고객별 소비 성향을 판정하기 어렵습니다."]
    if report["charts"]:
        summarize_comparisons(report)
        report["limitations"] = [v for v in report["limitations"] if "그래프를 생략했습니다" not in v]
    report["limitations"] = list(dict.fromkeys(report["limitations"]))
    report["analysis_scope"] = [{"message":n,"metric_indices":[i for i,m in enumerate(metrics) if m["message"]==n],
                                 "source_urls":[s["url"] for s in report["sources"] if s.get("message")==n]}
                                for n,_,_ in turns]
    report["quality_review"] = {"turns":coverage,"retained_passages":len(editorial)}
    if "결제" in topics or any(m["source"] == "일별 운영 집계" for m in metrics):
        daily_overview(report)
    if turns:
        message = turns[-1][0]
        entry = material["conversation"][message-1]
        action = entry.get("selected_action")
        if action and not NUMBER.search(action) and action not in report["summary"] and "[생략]" not in action:
            report["summary"] = "추천안 · " + action + "\n" + report["summary"]
    apply_growth_goal(report, turns, material)
    organize_actions(report)
    validate(report)


def calendar_span(metric):
    """Normalize a local half-open midnight window and inclusive calendar dates."""
    p = metric["period"]
    zone = metric.get("timezone") or "Asia/Seoul"
    if p.get("start_date") and p.get("end_date"):
        return zone, p["start_date"], p["end_date"]
    if p.get("period_start") and p.get("period_end"):
        first, last = p["period_start"], p["period_end"]
        if len(first) == len(last) == 10:
            return zone, first, last
        a,b = datetime.fromisoformat(first),datetime.fromisoformat(last)
        if a.tzinfo and b.tzinfo:
            a,b = a.astimezone(ZoneInfo(zone)),b.astimezone(ZoneInfo(zone))
        if a.time() == b.time() == time.min:
            return zone, str(a.date()), str(b.date()-timedelta(days=1))
    return zone, tuple(sorted(p.items()))


def apply_growth_goal(report, turns, material=None):
    """Keep a requested relative change separate from observations and forecasts."""
    report.pop("growth_goal", None)
    if material and turns:
        for message, request, _ in reversed(turns):
            entry = material["conversation"][message-1]
            if "decision_goal" in entry:
                saved = entry["decision_goal"]
                if not saved:
                    return
                from .conversation_reports import period_bounds
                from .report_analysis import annotate
                goal = {**saved, "message":message}
                metrics = report["metrics"]
                # A period alone is not a scope. Bind item/segment baselines to their own turn.
                basis = "POS 항목 금액 · 주문 단위 혜택 및 환불 미반영" if goal["scope"]!="store" else "매장 결제 집계"
                period = goal["period"]
                def same_scope(m):
                    return (m["message"] == message and m["field"] == goal["field"]
                            and m["unit"] == goal["unit"] and m["period"] == period
                            and (goal["scope"] == "store" or m["source"] == "상담 기준 실적"))
                if any(m["conflict"] and same_scope(m) for m in metrics):
                    return
                baseline = next((i for i,m in enumerate(metrics) if same_scope(m)
                    and Decimal(m["exact_value"])==Decimal(goal["baseline"])), None)
                if baseline is None:
                    ref = next((m for m in metrics if m["message"]==message), None)
                    if ref is None and not entry.get("observed_at"):
                        return
                    row = dict(name=goal["label"], field=goal["field"], unit="KRW", period=period,
                        source="상담 기준 실적", basis=basis, period_bounds=period_bounds(period),
                        period_role="primary", message=message, classification="actual", conflict=False,
                        timezone="Asia/Seoul", value=goal["baseline"],
                        recorded_at=entry.get("observed_at") or ref["recorded_at"])
                    row["observations"]=[{k:row[k] for k in ("recorded_at","message","value")}]
                    annotate(row)
                    baseline = len(metrics)
                    metrics.append(row)
                goal["metric_index"] = baseline
                report["growth_goal"] = goal
                if message==turns[-1][0]:
                    report["report_title"] = f'{goal["label"]} {goal["percent"]}% {goal["direction"]} 전략 보고서'
                for section in report.get("analysis_scope", []):
                    if section["message"]==message and baseline not in section["metric_indices"]:
                        section["metric_indices"].append(baseline)
                return
            if "%" in request:
                break
    result = growth_goal(turns, report["metrics"])
    if not result:
        return
    goal, title, limitation = result
    report["growth_goal"] = goal
    if title:
        report["report_title"] = title
    if limitation:
        report["limitations"].append(limitation)


def growth_goal(turns, metrics, *, item_sales=False, sales_rate=None):
    """Shared user target calculation for the chat and saved report."""
    fields = {
        "매출": ("net_amount", "순결제액"), "순매출": ("net_amount", "순결제액"),
        "순결제액": ("net_amount", "순결제액"), "결제액": ("paid_amount", "결제액"),
        "예약": ("reservation_total", "예약 건수"), "방문": ("visit_count", "방문 건수"),
        "재방문 고객": ("returning_customers", "재방문 고객 수"),
        "환불액": ("refund_amount", "환불액"), "평균 대기시간": ("average_wait_minutes", "평균 대기시간"),
    }
    if item_sales:
        fields = {"매출": ("item_amount", "POS 항목 금액"), "판매금액": ("item_amount", "POS 항목 금액")}
    for message, request, _ in reversed(turns):
        if request.count("%") != 1:
            continue
        match = re.search(r"(?<![가-힣])(" + "|".join(fields) +
                          r")(?:\s*건수)?(?:을|를|이|가)?\s*(\d{1,3}(?:\.\d+)?)\s*%\s*(?:만큼\s*)?"
                          r"(증가|성장|확대|늘리|늘릴|높이|올리|감소|절감|줄이|줄일|낮추)", request)
        if (match and re.search(r"목표|전략|방법|려면|고 싶|계획|방안|하려|어떻게|시킬|할까", request)
              and not re.search(r"했|됐|작년|지난해|전년|전월|전주", request)):
            subject, raw, action = match.groups()
            break
    else:
        if not sales_rate:
            return
        message = turns[-1][0]
        subject, raw, action = "매출", str(sales_rate), "성장"
    field, label = fields[subject]
    decrease = action in ("감소","절감","줄이","줄일","낮추")
    rate = Decimal(raw)
    if not rate or (decrease and rate > 100):
        return
    direction = "감축" if decrease else "성장"
    title = f"{subject} {raw}% {direction} 전략 보고서" if message == turns[-1][0] else None
    goal = dict(message=message, field=field, label=label,
        percent=raw, direction=direction, source="user_target")
    candidates = [(i,m) for i,m in enumerate(metrics) if m["field"] == field
                  and m["period_role"] == "primary" and "date" not in m["period"]]
    # Repeated readings of one period are usable only when they agree.
    if (not candidates or any(m["conflict"] for _,m in candidates)
            or len({(calendar_span(m), m["unit"], Decimal(m["exact_value"])) for _,m in candidates}) != 1):
        return goal, title, f"{label} 기준 기간과 금액 또는 수량을 확정할 수 없어 목표 증감률만 표시합니다."
    i, metric = candidates[-1]
    base = Decimal(metric["exact_value"])
    if base <= 0:
        return goal, title, f"{label} 기준값이 양수가 아니어서 목표치를 계산하지 않았습니다."
    target = base * (100 - rate if decrease else 100 + rate) / 100
    if metric["unit"] in ("KRW", "건", "명", "개", "팀"):
        target = target.to_integral_value(rounding="ROUND_FLOOR" if decrease else "ROUND_CEILING")
    goal.update(metric_index=i, baseline=str(base), target=str(target),
                difference=str(abs(target-base)), unit=metric["unit"], period=metric["period"])
    return goal, title, None


def organize_actions(report):
    """Rank suggested checks separately from proposals quoted from the chat."""
    actions = {}
    for plan in report["strategies"]:
        key = (re.sub(r"\s+", "", plan["action"]).rstrip(".!"), plan.get("check"))
        if key not in actions:
            actions[key] = plan
        else:
            for field in ("messages", "metric_indices", "source_urls"):
                if field in plan:
                    actions[key][field] = list(dict.fromkeys(actions[key].get(field, []) + plan[field]))
    report["strategies"] = sorted(actions.values(), key=lambda p: p.get("next_period", False))
    rank = 0
    for plan in report["strategies"]:
        if not plan.get("from_snapshot"):
            continue
        rank += 1
        plan["priority"] = f"{rank}순위"
        if plan.get("next_period"):
            period = report.get("daily_overview")
            days = (date.fromisoformat(period["end"])-date.fromisoformat(period["start"])).days+1 if period else None
            plan["suggested_time"] = f"{days}일 후" if days else "다음 집계 기간 종료 후"
        else:
            plan.setdefault("suggested_time", "즉시" if rank == 1 else "이번 주")


def daily_overview(report):
    """Use one coherent daily snapshot. Leave ambiguous periods in the evidence tables."""
    metrics = report["metrics"]
    rows = defaultdict(dict)
    scopes = set()
    money = ("paid_amount", "net_amount", "refund_amount")
    visits = ("visit_count", "visitor_count")
    for i, m in enumerate(metrics):
        if m["source"] != "일별 운영 집계" or m["field"] not in money + visits:
            continue
        if m["conflict"] or m["period_role"] != "primary":
            return
        scopes.add((m["message"], m["recorded_at"], m["basis"], m.get("timezone")))
        day = None if "period_start" in m["period"] else m["period"].get("date")
        if m["field"] in rows[day] or (m["field"] in money and m["unit"] != "KRW"):
            return
        rows[day][m["field"]] = i
    if len(scopes) != 1 or None not in rows:
        return
    totals = rows.pop(None)
    if not rows or not set(money) <= totals.keys():
        return
    period = metrics[totals["paid_amount"]]["period"]
    if any(metrics[i]["period"] != period for i in totals.values()):
        return
    days = sorted(rows)
    start, end = days[0], days[-1]
    stop = str(period.get("period_end",""))
    if (str(period.get("period_start",""))[:10] != start or
            stop[:10] != (end if len(stop)==10 else str(date.fromisoformat(end)+timedelta(days=1))) or
            (date.fromisoformat(end)-date.fromisoformat(start)).days+1 != len(days)):
        return

    def value(i):
        return Decimal(metrics[i]["exact_value"])

    paid, net, refund = (value(totals[k]) for k in money)
    if paid <= 0 or min(net, refund) < 0 or paid != net + refund:
        return
    charts = []
    covered = set()
    def pair(fields, title):
        active = [d for d in days if any(k in rows[d] and value(rows[d][k]) for k in fields)]
        if not active or any(not set(fields) <= rows[d].keys() for d in active):
            return []
        for k in fields:
            if k not in totals or sum(value(rows[d][k]) for d in active) != value(totals[k]):
                return []
        for k in fields:
            indices = [rows[d][k] for d in active]
            points = [dict(label=d, period=metrics[i]["period"], metric_index=i,
                           value=metrics[i]["value"], exact_value=metrics[i]["exact_value"])
                      for d, i in zip(active, indices)]
            charts.append(dict(title=title, type="column", series=k, labels="period", indices=indices,
                               unit=metrics[indices[0]]["unit"], data=points, periods=[p["period"] for p in points]))
            covered.update(row[k] for row in rows.values() if k in row)
            covered.add(totals[k])
        return active

    sales = pair(money[:2], "일별 결제액과 순결제액")
    if not sales:
        return
    refunds = [d for d in days if "refund_amount" in rows[d] and value(rows[d]["refund_amount"])]
    if sum(value(rows[d]["refund_amount"]) for d in refunds) == refund:
        if len(refunds)>3:
            refs = [rows[d]["refund_amount"] for d in refunds]
            points = [dict(label=d, period=metrics[i]["period"], metric_index=i,
                           value=metrics[i]["value"], exact_value=metrics[i]["exact_value"])
                      for d,i in zip(refunds,refs)]
            charts.append(dict(title="환불일별 환불액", type="bar", labels="period", indices=refs,
                               unit="KRW", data=points, periods=[p["period"] for p in points]))
        elif refunds:
            charts[0]["insight"] = "환불일 기준   " + "   ·   ".join(
                f'{d[5:]}   {value(rows[d]["refund_amount"]):,.0f}원' for d in refunds)
        covered.update(row["refund_amount"] for row in rows.values() if "refund_amount" in row)
        covered.add(totals["refund_amount"])
    peak = max(sales, key=lambda d: value(rows[d]["net_amount"]))
    if net > 0 and len(sales)>1 and all(value(rows[d]["net_amount"]) >= 0 for d in sales):
        share = value(rows[peak]["net_amount"])*100/net
        stamp = date.fromisoformat(peak)
        report["summary"] = f"{stamp.month}월 {stamp.day}일 하루에 전체 순결제액의 {share:.1f}%가 기록됐습니다. " + report["summary"]

    if all(set(visits) <= row.keys() for row in rows.values()):
        active = pair(visits, "일별 방문 건수와 인원")
        if active:
            charts[-2]["insight"] = (f'{len(days)}일 중 방문 기록이 있는 날은 {len(active)}일입니다. '
                                     f'방문 {value(totals["visit_count"]):,.0f}건 · 누적 {value(totals["visitor_count"]):,.0f}명')
            if len(active)<len(days):
                refs = [rows[d]["visit_count"] for d in days if d not in active]
                report["strategies"].append(dict(title="방문 기록이 없는 날의 영업 여부 확인",
                    action="휴무일을 제외하고 영업한 날의 POS 주문과 방문 기록을 대조하세요.",
                    expected_effect="집계 누락과 실제 방문 감소를 구분할 수 있습니다.",
                    indicator="영업일 중 방문 기록이 없는 날", rationale=f"{len(refs)}일", suggested_time="이번 주",
                    messages=[metrics[refs[0]]["message"]], metric_indices=refs, from_snapshot=True))

    # An inclusive date range may repeat the same totals in the payment view.
    for i, m in enumerate(metrics):
        if (m["source"]=="기록된 결제 현황" and m["period"]=={"start_date":start,"end_date":end}
                and m["field"] in money and m["unit"]=="KRW" and not m["conflict"]
                and m["period_role"]=="primary" and calendar_span(m)==calendar_span(metrics[totals["paid_amount"]])
                and value(i)==value(totals[m["field"]])):
            covered.add(i)
    other = []
    for chart in report["charts"]:
        if (chart["type"]=="donut" and set(chart["indices"]) <= covered
                and [metrics[i]["field"] for i in chart["indices"]]==["net_amount","refund_amount"]
                and not any(c["type"]=="donut" for c in charts)):
            chart["title"]=f"전체 결제액 {paid:,.0f}원의 구성"
            charts.insert(2,chart)
        elif not set(chart["indices"]) <= covered:
            other.append(chart)
    report["charts"] = charts + other
    report["daily_overview"] = dict(start=start, end=end, covered=sorted(covered))


def validate(report):
    metrics = report["metrics"]
    for index in report["key_metric_indices"]:
        if not 0<=index<len(metrics) or metrics[index]["conflict"]:
            raise ValueError("Invalid featured metric")
    for section in report["analysis_sections"]:
        if any(not 0 <= i < len(metrics) for i in section.get("metric_indices", [])):
            raise ValueError("Section references a missing metric")
        if any(url not in {s["url"] for s in report["sources"]} for url in section.get("source_urls", [])):
            raise ValueError("Section references an unverified source")
    for chart in report["charts"]:
        if len(chart["indices"])!=len(chart["data"]):
            raise ValueError("Chart length mismatch")
        for index,point in zip(chart["indices"],chart["data"]):
            m=metrics[index]
            if (point["metric_index"]!=index or point["exact_value"]!=m["exact_value"] or
                    point["value"]!=m["value"] or chart["unit"]!=m["unit"]):
                raise ValueError("Chart does not match source metric")
