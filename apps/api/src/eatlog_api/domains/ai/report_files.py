"""Render a single validated report, without network or database access."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
from collections import defaultdict
from PIL import Image as Raster, ImageDraw
from io import BytesIO
import json
import re
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape, quoteattr

from .report_fields import BASIS_LABELS
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle, CondPageBreak, PageBreak

ASSETS = Path(__file__).with_name("report_assets")
NAVY = "#10283E"
FONT_LOCK = Lock()
MIME = {"json":"application/json", "pdf":"application/pdf",
        "docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def period_text(period):
    if period.get("date"):
        return period["date"]
    start = period.get("start") or period.get("period_start") or period.get("start_date")
    end = period.get("end") or period.get("period_end") or period.get("end_date")
    if period.get("end_exclusive"):
        boundary = period["end_exclusive"]
        if len(boundary) == 10:
            end = str(date.fromisoformat(boundary) - timedelta(days=1))
        else:
            end = boundary + " 미포함"
    def short(value):
        if "T" not in value and " " not in value:
            return value
        stamp = datetime.fromisoformat(value.removesuffix(" 미포함"))
        if stamp.tzinfo:
            stamp = stamp.astimezone(ZoneInfo(period.get("timezone") or "Asia/Seoul"))
        return stamp.strftime("%Y-%m-%d %H:%M") + (" 미포함" if value.endswith(" 미포함") else "")
    return " ~ ".join(short(str(s)) for s in (start,end) if s) or "기간 미기록"


def quantity(m):
    number = Decimal(str(m["value"]))
    value = format(number, ",f")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value + ("원" if m["unit"] == "KRW" else (" " if m["unit"].isascii() and m["unit"] != "%" else "") + m["unit"])


def daily_tables(source, items, full_detail):
    """Pivot only compatible observations. Keep ambiguous duplicates in the ordinary table."""
    groups = defaultdict(list)
    remaining = []
    for metric in items:
        period = metric["period"]
        bounds = next(((period[start], period[end]) for start, end in
                       (("start_date", "end_date"), ("start", "end"))
                       if set(period) == {start, end}), None)
        if (set(period) == {"date"} or bounds) and not metric.get("conflict"):
            try:
                start, end = (date.fromisoformat(v) for v in (bounds or (period["date"], period["date"])))
                if end < start:
                    raise ValueError("Reversed analysis period")
                day = start
            except (TypeError, ValueError):
                remaining.append(metric)
                continue
            scope = tuple(metric.get(k) for k in ("basis", "recorded_at", "timezone", "period_role", "period_status", "classification"))
            groups[(scope, end - start)].append((day, metric))
        else:
            remaining.append(metric)
    tables = []
    for (scope, duration), entries in groups.items():
        basis, stamp, zone, role, status, classification = scope
        days = defaultdict(dict)
        columns = {}
        duplicate = False
        for day, metric in entries:
            key = (metric.get("field"), metric["name"], metric["unit"])
            duplicate |= key in days[day]
            days[day][key] = metric
            columns[key] = None
        if duplicate or len(entries) < 2 or ((duration or not full_detail) and len(days) < 2):
            remaining.extend(metric for _, metric in entries)
            continue
        names = list(columns)
        sorted_days = sorted(days)
        def zero(day):
            return (status == "기간 종료" and
                    all(m.get("classification") == "actual" and m.get("exact_value") is not None
                        and Decimal(str(m["exact_value"])) == 0 for m in days[day].values()))
        spans = []
        for day in sorted_days:
            if (not duration and not full_detail and spans and day == spans[-1][-1] + timedelta(days=1)
                    and days[day].keys() == days[spans[-1][-1]].keys()
                    and zero(day) and zero(spans[-1][-1])):
                spans[-1].append(day)
            else:
                spans.append([day])
        for start in range(0, len(names), 5):
            chunk = names[start:start + 5]
            rows = [["집계 기간" if duration else "날짜", *[f"{name} ({'원' if unit == 'KRW' else unit})" for _, name, unit in chunk]]]
            for span in spans:
                first = span[0]
                label = str(first) if len(span) == 1 else f"{first} ~ {span[-1]} ({len(span)}일)"
                if duration:
                    label = f"{first} ~ {first + duration}"
                values = []
                for key in chunk:
                    m = days[first].get(key)
                    if m is None or m.get("value") is None:
                        values.append("기록 없음")
                    else:
                        unit = "원" if m["unit"] == "KRW" else m["unit"]
                        values.append(quantity(m).removesuffix(unit).strip())
                rows.append([label, *values])
            info = [source, "비교 기간" if role == "comparison" else "분석 기간",
                    str(sorted_days[0]) + " ~ " + str(sorted_days[-1] + duration), status,
                    BASIS_LABELS.get(basis, basis), "조회 " + str(entries[0][1].get("observed_local") or stamp)]
            if any(len(span) > 1 for span in spans):
                info.append("기록된 항목이 같고 그 값이 모두 0인 연속 완료일만 묶음. 기록 없음은 합산에서 제외")
            tables.append((" · ".join(str(part) for part in info if part), "table", rows))
    return tables, remaining


def blocks(r):
    cited = {url for section in r["analysis_sections"] for url in section.get("source_urls", [])}
    sources = {}
    for src in r["sources"]:
        if not cited or src["url"] in cited:
            sources.setdefault(src["url"],src)
    numbers = {url:i for i,url in enumerate(sources,1)}
    summary = r["summary"]
    for section in r["analysis_sections"]:
        if section["body"] and section["body"] in summary:
            refs = [f"[{numbers[url]}]" for url in dict.fromkeys(section.get("source_urls",[])) if url in numbers]
            if refs:
                summary = summary.replace(section["body"],section["body"]+" "+" ".join(refs),1)
    yield "핵심 요약","text",summary
    metrics=r["metrics"]
    featured=[metrics[i] for i in r.get("key_metric_indices",range(min(3,len(metrics))))]
    for start in range(0,len(featured),3):
        yield "주요 운영 지표","kpi",featured[start:start+3]
    goal = r.get("growth_goal")
    if goal and "metric_index" in goal:
        baseline = metrics[goal["metric_index"]]
        change = quantity({**baseline,"value":goal["difference"]})
        title = f'{goal["label"]} {goal["percent"]}% {goal["direction"]} 목표'
        points = [{**baseline, "label":label, "chart_type":"bar", "value":goal[key],
                   "exact_value":goal[key]} for label,key in (("현재","baseline"),("목표","target"))]
        points[0]["insight"] = (f'{period_text(baseline["period"])} 기준 · 같은 기간에 {change} '
                                + ("감축" if goal["direction"]=="감축" else "추가 필요")
                                + " · 목표 환산값이며 실적 예측이 아닙니다.")
        if goal.get("scope") in ("item","segment"):
            points[0]["insight"] += f" 목표 {quantity(points[1])} · 주문 단위 혜택·환불 미반영."
            if goal.get("buckets"):
                tags = [f"{n}시" if goal["dimension"]=="hour" else "월화수목금토일"[n-1]+"요일" for n in goal["buckets"]]
                points[0]["insight"] += " 대상 " + ", ".join(tags)
        if "required_units" in goal:
            points[0]["insight"] += (f' 동일 단가 유지 시 {goal["baseline_units"]:,}개 → '
                f'최소 {goal["required_units"]:,}개 ({goal["additional_units"]:,}개 추가).')
        yield title, "chart", points
    def chart(spec):
        size = 8 if spec.get("labels") == "scenario" else 7
        if spec.get("type")=="column":
            size=10
        for start in range(0,len(spec["indices"]),size):
            indices=spec["indices"][start:start+size]
            yield spec["title"], "chart", [{**metrics[i],"chart_type":spec.get("type","bar"),"single_series":spec.get("series")=="manus",
                "insight":spec.get("insight") if start == 0 and spec.get("insight","") not in summary else None,
                "label":spec["data"][start+n]["label"] if spec.get("labels")=="scenario" else metrics[i]["name"] if spec.get("labels")=="name" else period_text(metrics[i]["period"]),
                "point":spec.get("data",[{}]*len(spec["indices"]))[start+n]} for n,i in enumerate(indices)]
    overview = r.get("daily_overview")
    charts = []
    for spec in r.get("charts",[]):
        if spec.get("type") != "column":
            charts.append(spec)
            continue
        if spec["series"] in ("net_amount","visitor_count"):
            first = charts.pop()
            pairs = list(zip(first["indices"],spec["indices"],strict=True))
            charts.append({**first,"indices":[i for pair in pairs for i in pair],
                           "data":[{} for _ in range(2*len(pairs))]})
        else:
            charts.append(spec)
    for spec in charts[:1]:
        yield from chart(spec)
    plans = [p for p in r["strategies"] if not p.get("from_conversation")]
    proposals = [p for p in r["strategies"] if p.get("from_conversation") and p["action"] not in summary]
    if proposals:
        yield "실행 제안", "finding", "\n".join("• "+p["action"]+"".join(
            f" [{numbers[url]}]" for url in p.get("source_urls",[]) if url in numbers) for p in proposals)
    if plans and not overview:
        yield "운영 개선 전략","plans",plans
    visit_series = []
    for spec in charts[1:]:
        if spec.get("series")=="visit_count":
            visit_series.append(spec)
        else:
            yield from chart(spec)
    paragraphs=defaultdict(list)
    for section in r["analysis_sections"]:
        if (section["body"] and section["body"] not in r["summary"]
                and not (section.get("from_snapshot") and section["heading"]=="결제와 환불"
                         and "결제액 대비 환불액" in summary)
                and all(plan["action"]!=section["body"] for plan in r["strategies"])):
            markers = " ".join(f"[{numbers[url]}]" for url in dict.fromkeys(section.get("source_urls",[])) if url in numbers)
            paragraphs[section["category"]].append((section["body"]+" "+markers).strip())
    for category, bodies in paragraphs.items():
        yield ("매출 해석" if overview and category=="기존 답변의 해석" else category), "finding", "\n".join(dict.fromkeys(bodies))
    for spec in visit_series:
        yield from chart(spec)
    if overview and plans:
        yield "운영 개선 전략","plans",plans
    groups=defaultdict(list)
    graphed_attribution={i for c in r.get("charts",[]) if c.get("type")=="stacked" for i in c["indices"]}
    request = str(r.get("analysis_request") or "")
    full_detail = bool(re.search(r"(?:전체|모든|빠짐없이|생략\s*없이|압축\s*없이).{0,18}(?:날짜|일별|일자|내역)|(?:날짜|일별|일자).{0,18}(?:전부|모두|전체|빠짐없이|그대로)", request))
    if overview and not full_detail:
        graphed_attribution.update(overview["covered"])
    if not full_detail:
        comparison_sources = {m["source"] for m in metrics if m.get("period_role") == "comparison"}
        graphed_attribution.update(i for i in r.get("key_metric_indices",[])
                                   if not metrics[i].get("conflict") and metrics[i]["source"] not in comparison_sources
                                   and not metrics[i]["field"].startswith("menu_quantity:"))
        graphed_attribution.update(i for c in charts if c.get("labels")=="name"
                                   for i in c["indices"] if len(metrics[i]["name"]) <= 16
                                   and not metrics[i]["field"].startswith("menu_quantity:"))
    for i,m in enumerate(metrics):
        if i not in graphed_attribution:
            groups[m["source"]].append(m)
    for source,items in groups.items():
        tables, items = daily_tables(source, items, full_detail)
        yield from tables
        if not items:
            continue
        common=len({period_text(m["period"]) for m in items})==1 and len({(m["recorded_at"], m.get("basis"), m.get("period_role"), m.get("period_status"), m.get("timezone")) for m in items})==1
        if common and not full_detail and len(items) <= 3:
            yield source+" · "+period_text(items[0]["period"]), "metrics", items
            continue
        rows=[["항목","집계 결과"]] if common else [["항목","집계 기간","조회값","기준 및 조회 시각"]]
        for m in items:
            if common:
                rows.append([m["name"],quantity(m)])
            else:
                rows.append([m["name"],period_text(m["period"]),quantity(m),BASIS_LABELS.get(m["basis"],source)+" · "+m.get("observed_local",m["recorded_at"])])
        if common and len(items)>=10 and all(len(m["name"])<=18 for m in items):
            # Pair columns only when every value shares its observation period;
            # units stay beside the value and all facts remain editable in Word.
            middle=(len(items)+1)//2
            rows=[["항목","집계 결과","항목","집계 결과"]]
            for n,left in enumerate(items[:middle]):
                right=items[middle+n] if middle+n<len(items) else None
                rows.append([left["name"],quantity(left),right["name"] if right else "",quantity(right) if right else ""])
        date_label = period_text(items[0]["period"]) if items[0]["period"] else items[0].get("observed_local","")[:10]
        yield ("데이터 출처 · " if single_table_source(r) else "") + source + (" · "+date_label if common and date_label else ""), "table", rows
    notes=["출처  ·  "+s for s in r.get("data_sources",[])]+list(dict.fromkeys(r["limitations"]))
    if notes and not single_table_source(r):
        yield "데이터 출처 및 분석 한계","notes",notes
    if sources:yield "외부 참고 자료","links",list(sources.values())


def graphic(data):
    from PIL import ImageFont
    palette=["#173D65","#11796E","#5D8B83","#91AAC1","#786F91","#AA7A68","#667B8D"]
    kind=data[0]["chart_type"]
    height=235 if kind=="donut" else 158 if kind=="stacked" else 225 if kind=="line" else 40+50*len(data)
    if kind=="donut" and data[0].get("field")=="net_amount":
        kind="composition"
        height=135
    if kind=="column":
        height=300
    img=Raster.new("RGB",(920,height),"white")
    draw=ImageDraw.Draw(img)
    def label(x,y,text,size=22,color=NAVY,anchor="lm"):
        font=ImageFont.truetype(str(ASSETS/"NanumGothic-Regular.ttf"),size)
        draw.text((x,y),text,fill=color,font=font,anchor=anchor)
    vals=[Decimal(str(m["value"])) for m in data]
    if kind=="column":
        single=data[0].get("single_series",False)
        for j,m in enumerate(data[:1 if single else 2]):
            x=15+285*j
            draw.rectangle((x,10,x+18,28),fill=palette[j])
            label(x+28,20,m["name"]+" ("+("원" if m["unit"]=="KRW" else m["unit"])+")",20)
        lo,hi=min(0,min(vals)),max(0,max(vals))
        scale=155/float(hi-lo or 1)
        zero=220+float(lo)*scale
        step=900/(len(data) if single else len(data)//2)
        width=min(62,step*.34)
        for y in range(65,221, 31):
            draw.line((10,y,910,y),fill="#E3EBF1")
        draw.line((10,zero,910,zero),fill="#778FA6",width=2)
        for i,(m,v) in enumerate(zip(data,vals)):
            center=10+((i if single else i//2)+.5)*step
            x=center if single else center+(1 if i%2 else -1)*(width/2+3)
            top=zero-float(v)*scale
            if v:
                draw.rectangle((x-width/2,min(top,zero),x+width/2,max(top,zero)),fill=palette[0 if single else i%2])
            amount=format(v,",f")
            if "." in amount:
                amount=amount.rstrip("0").rstrip(".")
            label(center if single else center+(-1 if i%2==0 else 1)*step*.23,top+(-16 if v>=0 else 16),
                  amount,min(20,int(step*.7/len(amount))),palette[0 if single else i%2],"mm")
            if single:
                label(center,274,m["point"]["label"],18,anchor="mm")
            elif i%2==0:
                d=date.fromisoformat(m["period"]["date"])
                label(center,274,f"{d.month}/{d.day} ({'월화수목금토일'[d.weekday()]})",20,anchor="mm")
    elif kind=="composition":
        split=8+float(904*vals[0]/sum(vals))
        for i,(left,right) in enumerate(((8,split),(split,912))):
            color=("#087B6B","#C64A24")[i]
            if right>left:
                draw.rectangle((left,10,right,51),fill=color)
            m=data[i]
            label(8 if not i else 912,89,m["name"]+"  "+quantity(m)+"   ·   "+m["point"]["percent"]+"%",
                  21,color,"lm" if not i else "rm")
    elif kind=="donut":
        start=-90;total=sum(vals)
        for i,(m,v) in enumerate(zip(data,vals)):
            end=start+float(360*v/total)
            if v:draw.pieslice((80,9,294,223),start,end,fill=palette[i])
            start=end
            y=64+80*i
            draw.rectangle((410,y-9,425,y+6),fill=palette[i])
            label(445,y,m["name"]+"   "+m["point"]["percent"]+"%",22)
            label(445,y+32,quantity(m),28)
        draw.ellipse((118,47,256,185),fill="white")
        label(187,104,data[-1]["point"]["percent"]+"%",34,anchor="mm")
        label(187,141,data[-1]["name"]+" 비율",17,anchor="mm")
    elif kind=="stacked":
        left=8
        for i,(m,v) in enumerate(zip(data,vals)):
            right=left+float(900*v/sum(vals))
            if right>left:
                draw.rectangle((left,16,right,61),fill=palette[i])
                if right-left>85:label((left+right)/2,39,m["point"]["percent"]+"%",21,"white","mm")
            left=right
            label(12+i*450,100,m["name"]+"   "+quantity(m),22)
    elif kind=="line":
        low=min(min(vals),0);span=max(vals)-low or 1
        times=[datetime.fromisoformat(m["period_bounds"]["start"]).timestamp() for m in data]
        spread=times[-1]-times[0] or 1
        points=[(80+740*(t-times[0])/spread,164-float((v-low)/span)*110) for t,v in zip(times,vals)]
        if len(points)>1:draw.line(points,fill=palette[0],width=4)
        for (x,y),m in zip(points,data):
            draw.ellipse((x-5,y-5,x+5,y+5),fill=palette[0]);label(x,y-16,quantity(m),16,anchor="mm")
            label(x,202,m["period_bounds"]["start"][:10],15,anchor="mm")
    else:
        lo=min(0,min(vals));hi=max(0,max(vals));span=hi-lo or 1
        zero=375+float(-lo/span)*325
        for i,(m,v) in enumerate(zip(data,vals)):
            y=25+50*i
            text=m["label"]
            font=ImageFont.truetype(str(ASSETS/"NanumGothic-Regular.ttf"),20)
            if draw.textlength(text,font=font)>350:
                while text and draw.textlength(text+"…",font=font)>350:
                    text=text[:-1]
                text+="…"
            label(8,y,text,20)
            end=zero+float(v/span)*325
            draw.rounded_rectangle((375,y-11,700,y+11),radius=5,fill="#EDF2F7")
            if v:
                color="#B33E37" if v<0 else palette[1] if v==hi else palette[0]
                draw.rounded_rectangle((min(zero,end),y-11,max(zero,end),y+11),radius=min(5,abs(end-zero)/2),fill=color)
            label(910,y,quantity(m),20,anchor="rm")
    stream=BytesIO();img.save(stream,"PNG");stream.seek(0)
    return stream,height


def single_table_source(report):
    return len(report.get("data_sources",[]))==1 and not report["limitations"] and not report["sources"]


def cover_lines(r):
    yield r["store_name"] + "   ·   작성일 " + r["created_at"][:10]
    if r.get("chapters"):
        yield f'누적 분석 {len(r["chapters"])}건 · 기간과 비교 기준은 각 분석에 표시됩니다.'
        return
    if r.get("key_metric_indices") is not None and r["metrics"]:
        stamps = [m["observed_local"] for m in r["metrics"]]
        latest = max(map(datetime.fromisoformat, stamps))
        yield "마지막 지표 조회   " + latest.strftime("%Y-%m-%d %H:%M %z")
    for role, label in [("primary","분석 기간"),("comparison","비교 기간")]:
        if role=="primary" and r.get("daily_overview"):
            span=r["daily_overview"]
            yield f"{label}   {span['start']} ~ {span['end']}"
            continue
        periods = dict.fromkeys(period_text(m["period"]) for m in r["metrics"] if m["period"] and m.get("period_role","primary") == role)
        if len(periods) == 1:
            yield label + "   " + next(iter(periods))
        elif periods:
            day_rows = [m["period"]["date"] for m in r["metrics"] if m.get("period_role","primary") == role and set(m["period"]) == {"date"}]
            if day_rows:
                yield label + f"   일별 자료 {min(day_rows)} ~ {max(day_rows)} · 다른 기준은 표별 표시"
            else:
                yield label + f"   {len(periods)}개 구간 · 세부 날짜는 지표별 표에 표시"


def source_label(src):
    import re
    title = re.sub(r"<[^>]+>|[*#`]|https?://\S+", "", src["title"])
    return " · ".join(filter(None, [title,src.get("publisher"),("게시 " + src["published_date"]) if src.get("published_date") else None, ("확인 " + str(src["retrieved_at"])) if src.get("retrieved_at") else ("기록 " + src["recorded_at"][:10]) if src.get("recorded_at") else None]))


def layout(report):
    if report.get("chapters"):
        for index,entry in enumerate(report["chapters"],1):
            chapter=entry["content"]
            yield f'{index:02}   {chapter["report_title"]}',"chapter",chapter
            yield from layout(chapter)
        return
    summary = None
    for title, kind, value in blocks(report):
        if kind=="text":
            summary=(title,kind,value)
            continue
        if kind!="kpi" and summary:
            yield summary
            summary=None
        yield ("" if kind=="kpi" else title),kind,value
    if summary:
        yield summary


def metric_color(m):
    return {"net_amount":"#087B6B","refund_amount":"#C64A24"}.get(m.get("field"), NAVY)


def strategy_lines(plan):
    if plan.get("suggested_time"):
        return [plan["title"]+"   ·   권장 시점  "+plan["suggested_time"],
                plan["action"], "기대 효과   "+plan["expected_effect"]]
    if plan.get("from_conversation"):
        return [plan["title"],plan["action"]]
    return [plan.get("title","운영 점검"),"근거  ·  "+plan["rationale"],
            "실행  ·  "+plan["action"]+"   "+plan.get("check",""),
            "확인 지표  ·  "+plan["indicator"]+"   |   "+plan["expected_effect"],
            *(["위험 및 중단 기준  ·  "+plan["risk"]] if plan.get("risk") else []),
            *([plan["limitation"]] if plan.get("limitation") else [])]


def pdf(r, output):
    from reportlab.platypus import HRFlowable
    with FONT_LOCK:
        if "EatLogKorean" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("EatLogKorean", str(ASSETS / "NanumGothic-Regular.ttf")))
    def para(value,size=10,ink=NAVY,after=3):
        style=ParagraphStyle("body",fontName="EatLogKorean",fontSize=size,leading=size*1.43,
                             textColor=colors.HexColor(ink),spaceAfter=after,wordWrap="CJK")
        return Paragraph(escape(str(value)).replace("\n","<br/>"),style)
    width=174*mm
    def panel(rows,widths,header=False,background="#EFF4F8"):
        table=LongTable(rows,colWidths=widths,repeatRows=1 if header else 0,splitInRow=1)
        ops=[("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),
             ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),4)]
        if header:
            ops.extend([("BACKGROUND",(0,0),(-1,0),colors.HexColor(NAVY)),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#EBF1F5"),colors.white])])
        else:ops.append(("BACKGROUND",(0,0),(-1,-1),colors.HexColor(background)))
        table.setStyle(TableStyle(ops));return table
    doc=SimpleDocTemplate(output,pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,topMargin=24*mm,bottomMargin=18*mm,title=r["report_title"],author="EatLog")
    muted="#536D84"
    info=list(cover_lines(r))
    story=[para(r["report_title"],22,after=6)]
    if len(info)>1:
        story.append(para("   ·   ".join(reversed(info[1:])),9,muted,7))
    story.extend([HRFlowable(width="100%",thickness=1.4,color=colors.HexColor(NAVY)),Spacer(1,9)])
    visits_started=False
    document=r
    for title,kind,data in layout(document):
        if kind=="chapter":
            if r is not document:
                story.append(PageBreak())
            r=data
            visits_started=False
            story.append(para(title,17,after=5))
            detail="   ·   ".join(list(cover_lines(r))[1:])
            if detail:
                story.append(para(detail,9,muted,7))
            continue
        if kind=="chart" and data[0].get("chart_type")=="column" and data[0]["field"]=="visit_count" and not visits_started:
            story.extend([CondPageBreak(110*mm),para("방문 현황과 운영 개선",21,after=9),
                          HRFlowable(width="100%",thickness=1.4,color=colors.HexColor(NAVY))])
            visits_started=True
            days=sorted((m["period"]["date"], Decimal(m["exact_value"])) for i in r["daily_overview"]["covered"]
                        if (m:=r["metrics"][i])["field"]=="visit_count" and "period_start" not in m["period"])
            if 1<len(days)<=45:
                strip=LongTable([[""]*len(days)],colWidths=[width/len(days)]*len(days),rowHeights=[11])
                strip.setStyle(TableStyle([("BACKGROUND",(i,0),(i,0),colors.HexColor("#087B6B" if count else "#DFE8EF"))
                                           for i,(_,count) in enumerate(days)] + [("INNERGRID",(0,0),(-1,-1),1,colors.white)]))
                story.extend([Spacer(1,12),strip,Spacer(1,4),
                              para(f"{days[0][0][5:]} ~ {days[-1][0][5:]}    한 칸은 하루입니다. 초록색은 방문 기록이 있는 날입니다.",9,muted)])
        if title:
            h=para(title,13,after=5);h.style.keepWithNext=True
            story.extend([CondPageBreak(26*mm),Spacer(1,12),h])
        if kind=="text":story.append(para(data,11,after=4))
        elif kind=="finding":story.append(para(data,10,muted))
        elif kind in ("kpi","metrics"):
            cells=[[para(m["name"],9,muted),para(quantity(m),16,metric_color(m),after=2)] for m in data]
            story.extend([Spacer(1,4),panel([cells],[width/len(cells)]*len(cells))])
        elif kind=="chart":
            stream,height=graphic(data)
            image=Image(stream,width=width,height=width*height/920)
            story.append(image)
            if data[0].get("insight"):
                image.keepWithNext=True
                refund=data[0].get("field")=="paid_amount" and data[0]["chart_type"]=="column"
                story.append(panel([[[para(data[0]["insight"],10,"#AC421E" if refund else "#11675E",0)]]],
                                   [width],background="#FFF3EA" if refund else "#ECF7F4"))
        elif kind=="table":
            rows=[[para(v,9,"#ffffff" if i==0 else NAVY,1) for v in row] for i,row in enumerate(data)]
            if len(data[0])==2:
                fractions = [.62,.38]
            elif data[0][0] in ("날짜", "집계 기간"):
                fractions = [.28] + [.72 / (len(data[0]) - 1)] * (len(data[0]) - 1)
            else:
                fractions = [.45,.35,.2] if len(data[0])==3 else [.31,.19,.31,.19] if data[0][2]=="항목" else [.18,.31,.15,.36]
            story.append(panel(rows,[width*f for f in fractions],True))
        elif kind=="plans":
            for plan in data:
                lines=strategy_lines(plan)
                if plan.get("suggested_time"):
                    left=[para(plan["priority"],11,"#087B6B"),para(plan["suggested_time"],9,muted,0)]
                    right=[para(plan["title"],11),*[para(line,9,muted,1) for line in lines[1:]]]
                    box=panel([[left,right]],[width*.18,width*.82])
                    box.splitInRow=0
                    story.append(box)
                else:
                    box=panel([[[para(plan["priority"]+"   "+lines[0],11),*[para(line,9,after=0) for line in lines[1:]]]]],[width])
                    if box.wrap(width, 600)[1] < 550:
                        box.splitInRow=0
                    story.append(box)
                story.append(Spacer(1,5))
        elif kind=="notes":story.append(panel([[[para(line,9,after=2) for line in data]]],[width]))
        elif kind=="links":
            for index,src in enumerate(data,1):
                p=para("");story.append(Paragraph("<link href="+quoteattr(src["url"])+">"+escape(f"[{index}] "+source_label(src)+" · 원문 보기")+"</link>",p.style))
    def footer(canvas, current):
        canvas.drawImage(str(ASSETS/"eatlog-logo.png"),18*mm,A4[1]-18*mm,width=27*mm,height=8*mm,
                         preserveAspectRatio=True,anchor="w",mask="auto")
        canvas.setFont("EatLogKorean",8)
        canvas.setFillColor(colors.HexColor(muted))
        canvas.drawRightString(A4[0]-18*mm,A4[1]-16*mm,info[0][:70])
        canvas.setStrokeColor(colors.HexColor("#DCE5EB"));canvas.line(18*mm,14*mm,A4[0]-18*mm,14*mm)
        canvas.drawString(18*mm,9*mm,"EatLog   /   "+document["report_title"][:55])
        canvas.drawRightString(A4[0]-18*mm,9*mm,str(canvas.getPageNumber()))
    doc.build(story,onFirstPage=footer,onLaterPages=footer)


def word(r,output):
    from .report_word_chart import add_chart
    doc=Document();sec=doc.sections[0]
    sec.page_width,sec.page_height=Cm(21),Cm(29.7)
    sec.top_margin,sec.bottom_margin=Cm(1.6),Cm(1.7)
    sec.left_margin,sec.right_margin=Cm(1.8),Cm(1.8)
    for style,size in (("Normal",10),("Title",24),("Heading 1",15),("Heading 2",12)):
        item=doc.styles[style];item.font.name="맑은 고딕";item.font.size=Pt(size);item.font.color.rgb=RGBColor.from_string("10283E")
        item.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"맑은 고딕")
        # Use the paragraph's actual line spacing for Hangul as well; Word's
        # default document grid can round each line up to a second grid line.
        snap = OxmlElement("w:snapToGrid")
        snap.set(qn("w:val"), "0")
        item.element.get_or_add_pPr().append(snap)
        spacing = item.paragraph_format
        spacing.space_before = Pt(5 if style.startswith("Heading") else 0)
        spacing.space_after = Pt(2)
        spacing.line_spacing = 1.05
    def shade(props,color):
        tag=OxmlElement("w:shd");tag.set(qn("w:fill"),color);props.append(tag)
    def band(text):
        par=doc.add_paragraph(text);shade(par._p.get_or_add_pPr(),"EAF0F5")
        par.paragraph_format.left_indent=Cm(.18);return par
    def heading(text):
        par=doc.add_paragraph(text,style="Title")
        border=OxmlElement("w:pBdr");bottom=OxmlElement("w:bottom")
        for k,v in (("val","single"),("sz","14"),("color","10283E")):bottom.set(qn("w:"+k),v)
        border.append(bottom);par._p.get_or_add_pPr().append(border)
    info=list(cover_lines(r))
    header=sec.header.paragraphs[0]
    header.style="Normal"
    from docx.enum.text import WD_TAB_ALIGNMENT
    header.paragraph_format.tab_stops.add_tab_stop(Cm(17.3),WD_TAB_ALIGNMENT.RIGHT)
    header.add_run().add_picture(str(ASSETS/"eatlog-logo.png"),height=Cm(.63))
    header.add_run("\t"+info[0]).font.size=Pt(9)
    sec.top_margin=Cm(2.35)
    heading(r["report_title"])
    if info[1:]:
        doc.add_paragraph("   ·   ".join(reversed(info[1:])))
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run("EATLOG   /   ");field=OxmlElement("w:fldSimple");field.set(qn("w:instr"),"PAGE");footer._p.append(field)
    visits_started=False
    document=r
    for title,kind,data in layout(document):
        if kind=="chapter":
            if r is not document:
                doc.add_page_break()
            r=data
            visits_started=False
            heading(title)
            detail="   ·   ".join(list(cover_lines(r))[1:])
            if detail:
                doc.add_paragraph(detail)
            continue
        if kind=="chart" and data[0]["chart_type"]=="column" and data[0]["field"]=="visit_count" and not visits_started:
            visits_started=True
            heading("방문 현황과 운영 개선")
            doc.paragraphs[-1].paragraph_format.keep_with_next=True
            days=sorted((m["period"]["date"], Decimal(m["exact_value"])) for i in r["daily_overview"]["covered"]
                        if (m:=r["metrics"][i])["field"]=="visit_count" and "period_start" not in m["period"])
            if 1<len(days)<=45:
                strip=doc.add_table(rows=1,cols=len(days))
                strip.autofit=False
                for cell,(_,count) in zip(strip.rows[0].cells,days):
                    shade(cell._tc.get_or_add_tcPr(),"087B6B" if count else "DFE8EF")
                    cell.paragraphs[0].paragraph_format.line_spacing=Pt(10)
                doc.add_paragraph(f"{days[0][0][5:]} ~ {days[-1][0][5:]}    한 칸은 하루입니다. 초록색은 방문 기록이 있는 날입니다.")
        if title:doc.add_heading(title,1)
        if kind=="text":
            lead=doc.add_paragraph()
            lead.add_run(data).font.size=Pt(11)
            lead.paragraph_format.line_spacing=1.12
        elif kind=="finding":doc.add_paragraph(data)
        elif kind in ("kpi","metrics"):
            table=doc.add_table(rows=1,cols=len(data))
            for cell,m in zip(table.rows[0].cells,data):
                shade(cell._tc.get_or_add_tcPr(),"EFF4F8");cell.text=m["name"];num=cell.add_paragraph().add_run(quantity(m));num.font.size=Pt(16);num.bold=True
                num.font.color.rgb=RGBColor.from_string(metric_color(m)[1:])
        elif kind=="chart":
            add_chart(doc,title,data)
            if data[0]["chart_type"] in ("stacked","donut"):
                doc.add_paragraph("    ·    ".join(m["name"]+" "+quantity(m)+" ("+m["point"]["percent"]+"%)" for m in data))
            if data[0].get("insight"):
                doc.paragraphs[-1].paragraph_format.keep_with_next=True
                band(data[0]["insight"])
        elif kind=="plans":
            plans=doc.add_table(rows=0,cols=2)
            plans.autofit=False
            plans.columns[0].width=Cm(3)
            plans.columns[1].width=Cm(14.4)
            for plan in data:
                lines=strategy_lines(plan)
                row=plans.add_row()
                row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
                left,right=row.cells
                shade(left._tc.get_or_add_tcPr(),"E4F4EF")
                shade(right._tc.get_or_add_tcPr(),"EFF4F8")
                rank=left.paragraphs[0].add_run(plan["priority"] or "제안")
                rank.bold=True
                rank.font.color.rgb=RGBColor.from_string("087B6B")
                if plan.get("suggested_time"):
                    left.add_paragraph(plan["suggested_time"])
                right.paragraphs[0].add_run(plan.get("title") or lines[0]).bold=True
                for line in lines[1:]:
                    right.add_paragraph(line).runs[0].font.size=Pt(9)
        elif kind=="notes":band("\n".join(data))
        elif kind=="table":
            table=doc.add_table(rows=0,cols=len(data[0]))
            for i,values in enumerate(data):
                row=table.add_row();pr=row._tr.get_or_add_trPr();pr.append(OxmlElement("w:cantSplit"))
                if i==0:pr.append(OxmlElement("w:tblHeader"))
                for cell,v in zip(row.cells,values):
                    cell.text=v;par=cell.paragraphs[0];par.paragraph_format.keep_with_next=i==0
                    par.paragraph_format.space_after=Pt(1.5)
                    shade(cell._tc.get_or_add_tcPr(),"10283E" if i==0 else "EAF0F5" if i%2 else "FFFFFF")
                    if not i:par.runs[0].font.color.rgb=RGBColor.from_string("FFFFFF")
        elif kind=="links":
            for index,src in enumerate(data,1):
                p=doc.add_paragraph(f"[{index}] "+source_label(src)+"  ");link=OxmlElement("w:hyperlink")
                link.set(qn("r:id"),doc.part.relate_to(src["url"],RT.HYPERLINK,is_external=True))
                run=p.add_run("원문 보기");run.font.underline=True;link.append(run._r);p._p.append(link)
    doc.save(output)


def render(report, fmt):
    if fmt == "json":
        return json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    output = BytesIO()
    {"pdf":pdf,"docx":word}[fmt](report, output)
    return output.getvalue()
