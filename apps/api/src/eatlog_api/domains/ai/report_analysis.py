"""Select exhibits from recorded observations only. Indices refer to report.metrics."""
import re
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import report_content

TOPICS = {
    "결제": (("매출", "결제", "환불", "수익"), ("net_amount", "paid_amount", "refund_amount")),
    "예약": (("예약",), ("reservation_total", "reservation_count", "cancellation_percent", "no_show_percent")),
    "웨이팅": (("웨이팅", "대기", "호출"), ("waitlist_total", "average_wait_minutes", "waiting_teams", "called_teams")),
    "방문": (("방문", "입장"), ("guest_count", "visitor_count", "visit_count")),
    "고객": (("고객", "재방문"), ("returning_customers", "identified_customers", "customer_count")),
    "메뉴": (("메뉴", "판매량", "판매 수량"), ("menu_quantity:",)),
    "이벤트": (("이벤트", "쿠폰", "행사"), ("issued_count", "redeemed_count")),
}


def timing(metric):
    zone = ZoneInfo(metric.get("timezone") or "Asia/Seoul")
    instant = datetime.fromisoformat(metric["recorded_at"])
    local = instant.replace(tzinfo=zone) if instant.tzinfo is None else instant.astimezone(zone)
    period = metric["period"]
    end = period.get("end_exclusive")
    if end:
        stop = datetime.fromisoformat(end)
    else:
        end = next((period[k] for k in ("date", "end_date", "end", "period_end") if period.get(k)), None)
        if not end:
            return local, "시점 조회"
        stop = datetime.fromisoformat(end)
        if len(end) == 10:
            stop = datetime.combine(stop.date() + timedelta(days=1), time.min)
    if stop.tzinfo is None:
        stop = stop.replace(tzinfo=zone)
    return local, "집계 진행 중" if local < stop else "기간 종료"


def annotate(metric):
    instant, metric["period_status"] = timing(metric)
    metric["observed_local"] = instant.isoformat(timespec="seconds")
    unit = metric["unit"]
    metric["value_type"] = {"분":"duration_minutes", "%":"percent", "점":"score"}.get(unit,
                            "money" if len(unit)==3 and unit.isascii() and unit.isupper() else "quantity")
    metric["exact_value"] = format(Decimal(str(metric["value"])), "f")


def title_subjects(material):
    """Share only requested topic labels backed by the corresponding turn's observations."""
    fields = defaultdict(set)
    for metric in material["metrics"]:
        if not metric.get("conflict"):
            fields[metric["message"]].add(metric["field"])
    subjects = []
    for index, request, _ in report_content.analysis_turns(material):
        for terms, keys in TOPICS.values():
            if not any(field.startswith(key) if key.endswith(":") else field == key
                       for field in fields.get(index, ()) for key in keys):
                continue
            for term in terms:
                if term in request and term not in subjects:
                    subjects.append(term)
    return subjects


def enrich(report, material):
    metrics = [dict(metric) for metric in report["metrics"]]
    report["metrics"] = metrics
    report_content.label_metrics(metrics)
    turns = report_content.analysis_turns(material)
    requests = [request for _,request,_ in turns if request]
    request = requests[-1] if requests else ""
    subject = request or report["report_title"]
    topics = [name for name, (terms, _) in TOPICS.items() if any(term in subject for term in terms)]
    overview = not topics or any(term in subject for term in ("종합", "전체 운영", "전반"))
    report["analysis_purpose"] = (" · ".join(topics) if topics else "매장 운영") + " 현황과 개선 판단에 필요한 근거를 확인합니다."
    selected = []
    ranks = {}
    for topic, (_, fields) in TOPICS.items():
        if topic == "고객" and report.get("editor") == "manus" and "재방문율" in subject:
            fields = ("return_rate_pct", *fields)
        candidates = []
        for i, m in enumerate(metrics):
            if m["period_role"] == "comparison" or m["conflict"]:
                continue
            rank = next((j for j, field in enumerate(fields) if m["field"] == field or (field.endswith(":") and m["field"].startswith(field))), None)
            if rank is not None:
                # For reads from one turn prefer calendar POS totals over a rolling
                # snapshot. Picking the largest amount can mix unrelated windows.
                calendar = m["source"]=="기록된 결제 현황" and "start_date" in m["period"]
                candidates.append((rank, -timing(m)[0].timestamp(), not calendar, -Decimal(str(m["value"])), i))
        seen = set()
        ranks[topic] = []
        for *_, i in sorted(candidates):
            key = metrics[i]["field"], metrics[i]["unit"]
            if key not in seen:
                ranks[topic].append(i)
                seen.add(key)
    relevant = topics + ([t for t in TOPICS if t not in topics] if overview else [])
    for position in range(3):
        for topic in relevant:
            if position < len(ranks[topic]):
                selected.append(ranks[topic][position])
    # Give each requested subject its own headline before filling a second row.
    if report.get("editor") == "manus" and overview:
        heads = [ranks[t][0] for t in relevant if ranks[t]]
        report["key_metric_indices"] = heads[:6] if len(heads) > 3 else selected[:3]
    else:
        report["key_metric_indices"] = selected[:3]
    report["value_contract"] = {
        "value":"기존 number 또는 십진 문자열", "exact_value":"십진 문자열",
        "money":"unit 통화의 기록 금액", "quantity":"unit에 표시된 건·팀·명·개",
        "percent":"백분율(12.5는 12.5%)", "duration_minutes":"분", "score":"점",
    }
    for m in metrics:
        annotate(m)
    for section in report["analysis_sections"]:
        section["metric_indices"] = [i for i,m in enumerate(metrics) if any(o["message"] in section["messages"] for o in m["observations"])]
        section["source_urls"] = [s["url"] for s in report["sources"] if s.get("message") in section["messages"]]
        if section["category"] in ("AI 분석","외부 자료 검토") and not (section["metric_indices"] or section["source_urls"]):
            section["category"] = "사용자 요청·가정"
    if any(m["field"] in ("paid_amount","net_amount","refund_amount") for m in metrics):
        report["limitations"].append("기록된 결제와 환불 기준입니다. 정산 매출과 이익을 계산할 자료는 포함하지 않습니다.")
    if "editor_charts" in report:
        # Manus owns narrative and visualization design. Bind values from verified records only.
        report["charts"] = report.pop("editor_charts")
        for chart in report["charts"]:
            rows = [metrics[i] for i in chart["indices"]]
            chart.update(labels="period",series="manus",unit=rows[0]["unit"],periods=[r["period"] for r in rows],
                         data=[dict(label=(r["period_bounds"]["start"] or r["recorded_at"])[:10],
                                    period=r["period"],value=r["value"],exact_value=r["exact_value"],metric_index=i)
                               for i,r in zip(chart["indices"],rows)])
        report["analysis_scope"] = [dict(message=n,metric_indices=[i for i,m in enumerate(metrics) if m["message"]==n],
                                          source_urls=[s["url"] for s in report["sources"] if s.get("message")==n])
                                    for n,_,_ in turns]
        report["quality_review"] = dict(turns=[],retained_passages=0)
        report_content.validate(report)
        return
    groups = defaultdict(list)
    for i,m in enumerate(metrics):
        if m["conflict"]:
            continue
        field = m["field"]
        chart_topic = next((topic for topic, (_, fields) in TOPICS.items()
                            if any(field.startswith(f) if f.endswith(":") else field == f for f in fields)), None)
        if field.startswith("reservation_share:"):
            chart_topic = "예약"
        if not overview and chart_topic not in topics:
            continue
        if field.startswith("menu_quantity:"):
            key = ("메뉴 판매 수량 순위", m["message"], str(m["period"]), field)
        elif field.startswith("reservation_share:"):
            key = ("예약 상태별 비중", m["message"], str(m["period"]), "")
        elif m["source"] == "방문 기간 비교" or (m["source"] == "예약·방문 비교" and field in ("reservation_count","reservation_total")):
            key = (m["name"] + " 비교", m["message"], "", field)
        elif m["source"] == "일별 운영 집계" and "date" in m["period"] and field in ("net_amount","paid_amount"):
            key = ("일별 " + m["name"], m["message"], "", m["unit"])
        elif field in ("average_wait_minutes","waiting_teams","waitlist_total","reservation_total","reservation_count","returning_customers","identified_customers"):
            key = (m["name"] + " 추이", (m["basis"],m["source"],m.get("timezone")), "", field)
        else:
            continue
        groups[key].append(i)
    charts = []
    for (title, _, _, field), indices in groups.items():
        if len(indices) < 2:
            continue
        menu = field.startswith("menu_quantity:")
        category = menu or title == "예약 상태별 비중"
        indices.sort(key=lambda i: -Decimal(metrics[i]["exact_value"]) if category else metrics[i]["period_bounds"]["start"] or "")
        charts.append({"title":title,"indices":indices,"labels":"name" if category else "period"})
    report["charts"] = charts
    if "이벤트" in topics and not ranks["이벤트"]:
        report["limitations"].append("저장된 조회 결과에 캠페인별 발급·사용 실적이 없어 이벤트 효과를 계산할 수 없습니다.")
    if "고객" in topics and not any(m["field"] == "new_customers" for m in metrics):
        report["limitations"].append("집계 기간 내 한 번 방문한 고객만으로 생애 최초 방문 여부를 판정할 수 없습니다.")

    # Retain the editor's narrative across chart enrichment and renderer upgrades.
    authored = report.get("editor") == "manus"
    summary = report["summary"]
    original = list(report["analysis_sections"]) if authored else []
    build_findings(report, material, topics, overview)
    report_content.structure(report, turns, topics, overview, material)
    if authored:
        report["summary"] = summary
        # The authored edition already summarizes the evidence. Do not append chat transcripts.
        report["analysis_sections"] = [s for s in report["analysis_sections"] if not s.get("from_conversation")]
        report["strategies"] = [p for p in report["strategies"]
                                if not p.get("from_snapshot") and not p.get("from_conversation")]
        for section in original:
            if section["category"] == "분석 한계" and section["body"] not in report["limitations"]:
                report["limitations"].append(section["body"])


TITLES = {"결제":"매장 매출", "예약":"예약 운영", "웨이팅":"웨이팅 운영", "방문":"고객 방문",
          "고객":"고객 이용", "메뉴":"메뉴 판매", "이벤트":"이벤트 및 캠페인"}

def display(metric):
    number = format(Decimal(metric["exact_value"]), ",f")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return number + ("원" if metric["unit"]=="KRW" else metric["unit"])


def build_findings(report, material, topics, overview):
    metrics = report["metrics"]
    indices = report["key_metric_indices"]
    if topics or overview:
        topic = "매장 종합 운영" if overview else " · ".join(TITLES[t] for t in topics)
        report["report_title"] = topic + " 분석 보고서"
    report.pop("analysis_request", None)
    purposes={"결제":"매출 분석을 위해 결제·환불 규모와 순결제액의 구성 및 점검 항목을 파악합니다.",
              "예약":"예약 상태와 실제 입장 전환을 점검합니다.","웨이팅":"웨이팅 단계별 규모와 대기시간을 확인합니다.",
              "방문":"방문 건수와 인원으로 이용 규모를 확인합니다.","메뉴":"메뉴별 판매량과 판매 구성을 확인합니다.",
              "고객":"고객 식별 범위와 재방문 현황을 확인합니다.","이벤트":"캠페인 발급·사용 실적과 성과 측정 범위를 확인합니다."}
    if len(topics)==1 and not overview:report["analysis_purpose"]=purposes[topics[0]]
    if indices:
        report["summary"] = "주요 지표는 " + ", ".join(metrics[i]["name"]+" "+display(metrics[i]) for i in indices) + "입니다."
    sections = [s for s in report["analysis_sections"] if s["category"]!="분석 한계" and not s.get("from_snapshot")]
    strategies = [s for s in report["strategies"] if not s.get("from_snapshot") and not s.get("from_conversation")]
    def finding(title,body,refs):
        sections.append({"category":"조회 결과","heading":title,"body":body,"metric_indices":refs,
                         "messages":sorted({metrics[i]["message"] for i in refs}), "source_urls":[],"from_snapshot":True})
    def plan(title,refs,check,action,effect,indicator,limit):
        strategies.append({"title":title,"priority":"우선" if not strategies else "후속","metric_indices":refs,
            "messages":sorted({metrics[i]["message"] for i in refs}),"rationale":" · ".join(metrics[i]["name"]+" "+display(metrics[i]) for i in refs),
            "check":check,"action":action,"expected_effect":effect,"indicator":indicator,"limitation":limit,"from_snapshot":True})

    bundles=defaultdict(dict)
    for i,m in enumerate(metrics):
        # The daily rows feed time series, never a separate report per day.
        if m["source"] == "일별 운영 집계" and set(m["period"]) == {"date"}:
            continue
        if not m["conflict"] and m["period_role"]!="comparison":
            bundles[(m["message"],m["source"],tuple(sorted(m["period"].items())),m["basis"],m["unit"])][m["field"]]=i
    for fields in bundles.values():
        def series(title,keys,kind="bar"):
            refs=[fields[k] for k in keys]
            report["charts"].append({"title":title,"labels":"name","type":kind,"indices":refs})
            return refs
        if ("결제" in topics or overview) and {"paid_amount","net_amount","refund_amount"} <= fields.keys():
            paid,net,refund=[metrics[fields[k]] for k in ("paid_amount","net_amount","refund_amount")]
            if paid["source"]=="방문 및 결제 집계" and any(
                metrics[i]["message"]==paid["message"] and metrics[i]["source"]=="기록된 결제 현황"
                and metrics[i]["field"]=="net_amount" for i in indices
            ):
                # The rolling snapshot remains in the dated evidence table only.
                continue
            total,n,r=[Decimal(m["exact_value"]) for m in (paid,net,refund)]
            refs=[fields[k] for k in ("paid_amount","net_amount","refund_amount")]
            if total>0 and min(n,r)>=0 and n+r==total:
                series("결제액 구성",["net_amount","refund_amount"],"donut")
                ratio=f"{r*100/total:.1f}%"
                finding("결제와 환불",f"결제액 {display(paid)} 중 환불액은 {display(refund)}입니다. 결제액 대비 환불액 비율은 {ratio}이며, 순결제액은 {display(net)}입니다.",refs)
                if fields["paid_amount"] in indices:
                    visit=next((m for m in metrics if m["field"]=="visit_count" and m["message"]==paid["message"] and m["period"]==paid["period"] and not m["conflict"]),None)
                    prefix=("방문 "+display(visit)+", ") if visit else ""
                    period=paid["period"]
                    span=(f'{period["start_date"]} ~ {period["end_date"]}' if period.get("start_date") and period.get("end_date") else "분석 기간")
                    report["summary"] = f"{span}의 {prefix}결제액은 {display(paid)}입니다. 환불액 {display(refund)}을 반영한 순결제액은 {display(net)}이며, 결제액 대비 환불액은 {ratio}입니다."
                    if net["source"]=="기록된 결제 현황":
                        prior = [m for m in metrics if m["period_role"]=="comparison" and not m["conflict"]
                                 and all(m[k]==net[k] for k in ("source","message","field","unit","basis"))]
                        if len(prior)==1:
                            delta=n-Decimal(prior[0]["exact_value"])
                            change=display({**net,"exact_value":abs(delta)})
                            trend=f"{change} {'증가했습니다' if delta>0 else '감소했습니다'}" if delta else "변동이 없습니다"
                            report["summary"] += f" 직전 비교 기간 순결제액 {display(prior[0])} 대비 {trend}."
            if r>0:
                plan("환불 내역 대조",refs,"환불 사유와 원결제일","주문별 원결제와 환불 기록을 연결하고 사유별로 분류합니다.",
                     "반복되는 사유와 추가 확인 대상을 좁힐 수 있습니다.","기간별 환불액 및 결제액 대비 비율","기간 합계만으로 환불의 원인을 판정할 수 없습니다.")
            if {"attributed_amount","unattributed_amount"} <= fields.keys():
                keys=["attributed_amount","unattributed_amount"]
                values=[Decimal(metrics[fields[k]]["exact_value"]) for k in keys]
                if total>0 and min(values)>=0 and sum(values)==total:
                    refs=series("고객 귀속 결제 현황",keys,"stacked")
                    finding("개인 귀속 확인 범위",f"개인 귀속 미확인 금액은 {display(metrics[refs[1]])}으로 전체 결제액의 {values[1]*100/total:.1f}%입니다. 이 금액을 개인별 소비에 배분할 근거는 없습니다.",refs)
                    if values[1]>0:
                        plan("결제 귀속 확인",refs,"개인 귀속 증빙 유무","미확인 결제의 주문·방문 연결 기록을 점검합니다.","개인별 분석 가능 범위를 파악할 수 있습니다.","귀속 확인 금액 및 미확인 금액","공동 결제를 개인 소비로 배분할 수 없습니다.")
        if "예약" in topics or overview:
            statuses=[k for k in fields if k.startswith("reservation_status:")]
            if len(statuses)>1 and not any(spec["title"]=="예약 상태별 비중" and metrics[spec["indices"][0]]["message"]==metrics[fields[statuses[0]]]["message"] for spec in report["charts"]):
                series("예약 상태별 건수",statuses)
        if "웨이팅" in topics or overview:
            if {"waiting_teams","called_teams"}<=fields.keys():
                series("현재 대기 및 호출 현황",["waiting_teams","called_teams"])
            keys=[k for k in fields if k.startswith("waitlist_status:")]
            if len(keys)>1: series("웨이팅 상태별 팀 수",keys)
        if "고객" in topics or overview:
            if {"new_customers","returning_customers"}<=fields.keys():series("신규 및 재방문 고객",["new_customers","returning_customers"])
        if "이벤트" in topics or overview:
            keys=[k for k in ("issued_count","redeemed_count","revoked_count") if k in fields]
            if len(keys)>1:series("쿠폰 발급 및 처리 건수",keys)
        if "고객" in topics or overview:
            if {"identified_customers","returning_customers"}<=fields.keys() and "new_customers" not in fields:
                total=metrics[fields["identified_customers"]];repeat=metrics[fields["returning_customers"]]
                if total["source"]=="재방문 집계" and 0<=Decimal(repeat["exact_value"])<=Decimal(total["exact_value"]):
                    finding("식별 고객의 방문 빈도",f"식별 고객 {display(total)} 중 기간 내 방문 기록이 두 건 이상인 고객은 {display(repeat)}입니다.",[fields["identified_customers"],fields["returning_customers"]])
                    series("식별 고객과 재방문 고객",["identified_customers","returning_customers"])
        if "방문" in topics or overview:
            channels=[k for k in fields if k.startswith("visit_channel:")]
            if len(channels)>1:
                series("방문 유입 유형",channels)
            if "guest_count" in fields:
                guests=metrics[fields["guest_count"]]
                visits=next((i for i,m in enumerate(metrics) if m["field"]=="visit_count" and m["message"]==guests["message"] and m["period"]==guests["period"] and not m["conflict"]),None)
                if visits is not None:
                    finding("방문 규모",f"방문 {display(metrics[visits])}에 참여한 인원은 {display(guests)}입니다.",[visits,fields["guest_count"]])
    for spec in report["charts"]:
        points=[metrics[i] for i in spec["indices"]]
        spec.setdefault("type","line" if len(points)>2 and spec["labels"]=="period" and all(m["period_bounds"]["start"] for m in points) else "bar")
        spec["unit"]=points[0]["unit"]
        spec["periods"]=[dict(p) for p in dict.fromkeys(tuple(sorted(m["period"].items())) for m in points)]
        spec["data"]=[{"label":m["name"] if spec["labels"]=="name" else (m["period_bounds"]["start"] or m["recorded_at"][:10]),
                       "period":m["period"],"value":m["value"],"exact_value":m["exact_value"],"metric_index":i}
                      for i,m in zip(spec["indices"],points)]
        if spec["type"] in ("donut","stacked"):
            base=sum(Decimal(m["exact_value"]) for m in points)
            for point in spec["data"]:
                point["percent"] = format(Decimal(point["exact_value"])*100/base,".1f")
    if indices and not any(s.get("from_snapshot") for s in sections):
        finding("주요 관측 결과","; ".join(metrics[i]["name"]+" "+display(metrics[i]) for i in indices)+"로 집계됐습니다.",indices)
    if not indices:
        if report["sources"]:
            report["summary"]="대화에서 확인한 외부 자료는 "+", ".join(s["title"] for s in report["sources"][:3])+"입니다. 매장 성과와 직접 비교할 주제별 집계는 없습니다."
        elif not sections:
            report["summary"]="저장된 조회 결과에서 이 주제의 핵심 지표를 확인할 수 없습니다. 분석 기간과 조회 근거가 필요합니다."
    for j,entry in enumerate(material["conversation"],1):
        if entry["role"]!="assistant":continue
        text=entry["text"]
        if "귀속" in text and not any(m["field"]=="attributed_amount" for m in metrics):
            report["limitations"].append("대화에서 고객별 결제 귀속을 논의했으나 당시 저장한 조회 결과에는 귀속별 금액이 없어 개인별 소비 분석에서 제외했습니다.")
        if re.search(r"방문[^.!?\n]{0,24}표본|표본[^.!?\n]{0,24}방문",text) and any(m["field"]=="visit_count" and m["message"]==j for m in metrics):
            report["limitations"].append("해당 기간의 방문 표본만으로 장기 매출 추세나 고객별 소비 성향을 판정하기 어렵습니다.")
            refs=[i for i,m in enumerate(metrics) if m["field"]=="visit_count" and m["message"]==j]
            plan("방문과 순결제액 변화 비교",refs,"비교 기간의 영업일 구성","다음 기간에도 영업일 수와 요일 구성을 맞춰 방문 건수와 순결제액을 비교하세요.","특정 요일에 매출이 몰리는 현상이 반복되는지 살필 수 있습니다.","기간별 방문 건수와 순결제액","비교값 확보 전에는 증감 추세를 판단할 수 없습니다.")
            strategies[-1]["next_period"]=True
        for sentence in re.split(r"(?<=[.!?])\s+|\n+",text):
            if (len(sentence)<=200 and not re.search(r"\d|https?://|\[|\]",sentence)
                and re.search(r"(?:확인|점검|비교|기록|검토|대조|확보|분류)(?:해 보세요|하세요|하는 것을 권합니다|해 주세요|할 필요가 있습니다|하는 것이 좋습니다)[.!]?$",sentence)
                and indices and any(m["message"]==j and not m["conflict"] for m in metrics)):
                if not any(s["action"]==sentence for s in strategies):
                    plan("대화에서 제안한 점검",[i for i,m in enumerate(metrics) if m["message"]==j and not m["conflict"]][:3],"해당 기간의 운영 기록",sentence,"후속 점검의 근거를 확보할 수 있습니다.",metrics[indices[0]]["name"],"대화에서 제안한 실행안입니다.")
    if not sections and not indices:
        report["limitations"].append("판단에 사용할 주제별 집계가 부족합니다.")
    if not report["charts"] and metrics:
        report["limitations"].append("같은 기준으로 비교할 수 있는 항목이 부족해 그래프를 생략했습니다.")
    report["analysis_sections"]=sections
    report["strategies"]=strategies
    report["data_sources"]=list(dict.fromkeys(m["source"] for m in metrics))
    report["data_sources"].extend(dict.fromkeys(m["verification_source"]+" · 재확인 "+datetime.fromisoformat(m["verified_at"]).astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST") for m in metrics if m.get("verified_at")))
    report["limitations"] = [line for line in report["limitations"] if not (line.startswith("이 대화에 저장된 외부") and not report["sources"] and metrics)]
    report["limitations"]=list(dict.fromkeys(report["limitations"]))
