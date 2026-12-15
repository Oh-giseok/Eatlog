"""Build an editorial layer over sanitized turns and typed, server-observed metrics."""
import re
from collections import Counter, defaultdict
from decimal import Decimal
from datetime import date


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


def status_name(code):
    return STATUS.get(code,"기타 상태")


def label_metrics(metrics):
    for m in metrics:
        field, _, code = m["field"].partition(":")
        if field in {"reservation_status","reservation_share","waitlist_status"}:
            m["name"] = ("예약 " if field.startswith("reservation") else "") + status_name(code)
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
            if sentence:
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


def add_category_charts(report):
    metrics = report["metrics"]
    groups = defaultdict(list)
    existing = {frozenset(c["indices"]) for c in report["charts"]}
    for i,m in enumerate(metrics):
        family,sep,_ = m["field"].partition(":")
        if sep and not m["conflict"] and family not in {"reservation_share","menu_quantity","price_scenario","simulation","trial"}:
            groups[(family,m["unit"],str(m["period"]),m["source"],m["basis"],m["message"])].append(i)
    for (family,unit,_,source,_,_),indices in groups.items():
        if len(indices)<2 or frozenset(indices) in existing:continue
        if family=="reservation_status" and any(metrics[i]["field"].startswith("reservation_share:") for c in report["charts"] for i in c["indices"]):
            continue
        indices.sort(key=lambda i:metrics[i]["field"])
        title = {"arrival_hour":"시간대별 방문 건수","waitlist_status":"웨이팅 상태별 팀 수",
                 "reservation_status":"예약 상태별 건수","visit_channel":"방문 유형별 건수"}.get(family,source+" 항목별 비교")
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
        for heading, body in sentences(text):
            referenced = {url for marker,url in citations.items() if marker in body}
            for marker in citations:
                body = re.sub(r"\[([^\]]*)\]\(" + re.escape(marker) + r"\)", "", body)
                body = body.replace(marker, "").strip()
            body = re.sub(r"\s+([.!?。])", r"\1", body).strip()
            if not body:continue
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
        report["analysis_request"] = request
        if request and (overview or not topics or not metrics):
            report["analysis_purpose"] = request
            if (not topics or not metrics) and not re.search(r"종합|전체|전반|운영 보고서",request):
                report["report_title"] = request.rstrip(".?!") + " — 분석 보고서"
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
    if overview or "방문" in topics:
        add_category_charts(report)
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
        report["limitations"] = [v for v in report["limitations"] if "그래프를 생략했습니다" not in v]
    report["limitations"] = list(dict.fromkeys(report["limitations"]))
    report["analysis_scope"] = [{"message":n,"metric_indices":[i for i,m in enumerate(metrics) if m["message"]==n],
                                 "source_urls":[s["url"] for s in report["sources"] if s.get("message")==n]}
                                for n,_,_ in turns]
    report["quality_review"] = {"turns":coverage,"retained_passages":len(editorial)}
    validate(report)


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
