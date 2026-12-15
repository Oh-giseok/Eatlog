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
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle, CondPageBreak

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


BASIS_LABELS = {
    "confirmed_visit_arrivals": "실제 입장 기록",
    "recorded_pos_item_quantity_excluding_cancelled; no_refund_adjustment": "취소 주문·항목 제외, 환불 미반영",
    "payment_date_paid_minus_refund_date_refunds; recorded_virtual_pos_not_settled_revenue": "결제일·환불일 기준 POS 기록",
    "shared_store_crm_paid_on_payment_date_refunds_on_refund_date": "결제일·환불일 기준",
    "shared_store_crm_scheduled_date_current_status; no_rate": "예약일과 조회 시점 상태 기준",
    "provisional_current_status_and_actual_arrival; last_valid_call_event": "조회 시점 상태·실제 입장 및 마지막 유효 호출 기준",
}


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
        if duplicate or len(entries) < 2 or (duration and len(days) < 2):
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
    if featured:
        for start in range(0,len(featured),3):
            yield "주요 운영 지표","kpi",featured[start:start+3]
    def chart(spec):
        size = 8 if spec.get("labels") == "scenario" else 7
        for start in range(0,len(spec["indices"]),size):
            indices=spec["indices"][start:start+size]
            yield spec["title"], "chart", [{**metrics[i],"chart_type":spec.get("type","bar"),
                "label":spec["data"][start+n]["label"] if spec.get("labels")=="scenario" else metrics[i]["name"] if spec.get("labels")=="name" else period_text(metrics[i]["period"]),
                "point":spec.get("data",[{}]*len(spec["indices"]))[start+n]} for n,i in enumerate(indices)]
    for spec in r.get("charts",[]):
        if spec.get("type")!="stacked":
            yield from chart(spec)
    paragraphs=defaultdict(list)
    for section in r["analysis_sections"]:
        if (section["body"] and section["body"] not in r["summary"]
                and all(plan["action"]!=section["body"] for plan in r["strategies"])):
            markers = " ".join(f"[{numbers[url]}]" for url in dict.fromkeys(section.get("source_urls",[])) if url in numbers)
            paragraphs[section["category"]].append((section["body"]+" "+markers).strip())
    for category, bodies in paragraphs.items():
        yield category, "finding", "\n\n".join(dict.fromkeys(bodies))
    groups=defaultdict(list)
    graphed_attribution={i for c in r.get("charts",[]) if c.get("type")=="stacked" for i in c["indices"]}
    for i,m in enumerate(metrics):
        if i not in graphed_attribution:
            groups[m["source"]].append(m)
    for source,items in groups.items():
        request = str(r.get("analysis_request") or "")
        full_detail = bool(re.search(r"(?:전체|모든|빠짐없이|생략\s*없이|압축\s*없이).{0,18}(?:날짜|일별|일자|내역)|(?:날짜|일별|일자).{0,18}(?:전부|모두|전체|빠짐없이|그대로)", request))
        tables, items = daily_tables(source, items, full_detail)
        yield from tables
        if not items:
            continue
        common=len({period_text(m["period"]) for m in items})==1 and len({(m["recorded_at"], m.get("basis"), m.get("period_role"), m.get("period_status"), m.get("timezone")) for m in items})==1
        rows=[["항목","집계 결과","단위"]] if common else [["항목","집계 기간","조회값","기준 및 조회 시각"]]
        for m in items:
            if common:
                unit="원" if m["unit"]=="KRW" else m["unit"]
                rows.append([m["name"],quantity(m).removesuffix(unit).strip(),unit])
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
        yield ("데이터 출처 · " if single_table_source(r) else "") + source + (" · "+period_text(items[0]["period"]) if common else ""), "table", rows
    for spec in r.get("charts",[]):
        if spec.get("type")=="stacked":
            yield from chart(spec)
    if r["strategies"]:
        yield "운영 개선 전략","plans",r["strategies"]
    notes=["출처  ·  "+s for s in r.get("data_sources",[])]+list(dict.fromkeys(r["limitations"]))
    if notes and not single_table_source(r):
        yield "데이터 출처 및 분석 한계","notes",notes
    if sources:yield "외부 참고 자료","links",list(sources.values())


def graphic(data):
    from PIL import ImageFont
    palette=["#244A68","#D5A157","#5D8B83","#91AAC1","#786F91","#AA7A68","#667B8D"]
    kind=data[0]["chart_type"]
    height=235 if kind=="donut" else 158 if kind=="stacked" else 225 if kind=="line" else 40+50*len(data)
    img=Raster.new("RGB",(920,height),"white")
    draw=ImageDraw.Draw(img)
    def label(x,y,text,size=22,color=NAVY,anchor="lm"):
        font=ImageFont.truetype(str(ASSETS/"NanumGothic-Regular.ttf"),size)
        draw.text((x,y),text,fill=color,font=font,anchor=anchor)
    vals=[Decimal(str(m["value"])) for m in data]
    if kind=="donut":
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
            label(8,y,m["label"],18)
            end=zero+float(v/span)*325
            draw.rectangle((min(zero,end),y-9,max(zero,end),y+9),fill=palette[0] if v>=0 else palette[1])
            label(910,y,quantity(m),18,anchor="rm")
    stream=BytesIO();img.save(stream,"PNG");stream.seek(0)
    return stream,height


def single_table_source(report):
    return len(report.get("data_sources",[]))==1 and not report["limitations"] and not report["sources"]


def cover_lines(r):
    yield r["store_name"] + "   ·   작성일 " + r["created_at"][:10]
    if r.get("key_metric_indices") is not None and r["metrics"]:
        stamps = [m["observed_local"] for m in r["metrics"]]
        latest = max(map(datetime.fromisoformat, stamps))
        yield "마지막 지표 조회   " + latest.strftime("%Y-%m-%d %H:%M %z")
    for role, label in [("primary","분석 기간"),("comparison","비교 기간")]:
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
    number = 0
    for title, kind, value in blocks(report):
        if kind != "kpi":
            number += 1
        yield ("" if kind == "kpi" else f"{number:02}. {title}"), kind, value


def strategy_lines(plan):
    if plan.get("from_conversation"):
        return [plan["title"],plan["action"]]
    return [plan.get("title","운영 점검"),"근거  ·  "+plan["rationale"],
            "실행  ·  "+plan["action"]+"   "+plan.get("check",""),
            "확인 지표  ·  "+plan["indicator"]+"   |   "+plan["expected_effect"],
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
    def panel(rows,widths,header=False):
        table=LongTable(rows,colWidths=widths,repeatRows=1 if header else 0,splitInRow=1)
        ops=[("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),
             ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),4)]
        if header:
            ops.extend([("BACKGROUND",(0,0),(-1,0),colors.HexColor(NAVY)),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#EBF1F5"),colors.white])])
        else:ops.append(("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#EAF0F5")))
        table.setStyle(TableStyle(ops));return table
    doc=SimpleDocTemplate(output,pagesize=A4,leftMargin=15*mm,rightMargin=15*mm,topMargin=17*mm,bottomMargin=17*mm,title=r["report_title"],author="EatLog")
    logo=Image(str(ASSETS/"eatlog-logo.png"));logo._restrictSize(32*mm,10*mm);logo.hAlign="LEFT"
    def heading(title):
        return [para("EATLOG  /  AI ANALYSIS REPORT",10),para(title,23),HRFlowable(width="100%",thickness=2,color=colors.HexColor(NAVY)),Spacer(1,6)]
    info=list(cover_lines(r))
    story=[logo,Spacer(1,6),*heading(r["report_title"]),para(info[0],10)]
    story.append(panel([[[para(v,9,after=1) for v in [*info[1:],"분석 목적   "+r.get("analysis_purpose","매장 운영 분석")]]]], [width]))
    for title,kind,data in layout(r):
        if title:
            h=para(title,14,after=5);h.style.keepWithNext=kind!="table";story.extend([CondPageBreak(26*mm),Spacer(1,7),h])
        if kind in ("text","finding"):story.append(para(data,10.5))
        elif kind=="kpi":
            cells=[[para(m["name"],9),para(quantity(m),17,after=0)] for m in data]
            story.extend([Spacer(1,4),panel([cells],[width/len(cells)]*len(cells))])
        elif kind=="chart":
            stream,height=graphic(data);story.append(Image(stream,width=width,height=width*height/920))
        elif kind=="table":
            rows=[[para(v,9,"#ffffff" if i==0 else NAVY,1) for v in row] for i,row in enumerate(data)]
            if data[0][0] in ("날짜", "집계 기간"):
                fractions = [.28] + [.72 / (len(data[0]) - 1)] * (len(data[0]) - 1)
            else:
                fractions = [.45,.35,.2] if len(data[0])==3 else [.31,.19,.31,.19] if data[0][2]=="항목" else [.18,.31,.15,.36]
            story.append(panel(rows,[width*f for f in fractions],True))
        elif kind=="plans":
            for plan in data:
                lines=strategy_lines(plan)
                story.extend([panel([[[para(plan["priority"]+"   "+lines[0],11),*[para(line,9,after=0) for line in lines[1:]]]]],[width]),Spacer(1,4)])
        elif kind=="notes":story.append(panel([[[para(line,9,after=2) for line in data]]],[width]))
        elif kind=="links":
            for index,src in enumerate(data,1):
                p=para("");story.append(Paragraph("<link href="+quoteattr(src["url"])+">"+escape(f"[{index}] "+source_label(src)+" · 원문 보기")+"</link>",p.style))
    def footer(canvas, current):
        canvas.setStrokeColor(colors.HexColor("#DCE5EB"));canvas.line(18*mm,14*mm,A4[0]-18*mm,14*mm)
        canvas.setFont("EatLogKorean",8);canvas.drawString(18*mm,9*mm,"EATLOG  /  AI ANALYSIS REPORT")
        canvas.drawRightString(A4[0]-18*mm,9*mm,str(canvas.getPageNumber()))
    doc.build(story,onFirstPage=footer,onLaterPages=footer)


def word(r,output):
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
        doc.add_paragraph("EATLOG  /  AI ANALYSIS REPORT")
        par=doc.add_paragraph(text,style="Title")
        border=OxmlElement("w:pBdr");bottom=OxmlElement("w:bottom")
        for k,v in (("val","single"),("sz","14"),("color","10283E")):bottom.set(qn("w:"+k),v)
        border.append(bottom);par._p.get_or_add_pPr().append(border)
    doc.add_picture(str(ASSETS/"eatlog-logo.png"),height=Cm(.8))
    heading(r["report_title"])
    info=list(cover_lines(r));doc.add_paragraph(info[0]);band("\n".join([*info[1:],"분석 목적   "+r.get("analysis_purpose","매장 운영 분석")]))
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run("EATLOG   /   ");field=OxmlElement("w:fldSimple");field.set(qn("w:instr"),"PAGE");footer._p.append(field)
    for title,kind,data in layout(r):
        if title:doc.add_heading(title,1)
        if kind in ("text","finding"):doc.add_paragraph(data)
        elif kind=="kpi":
            table=doc.add_table(rows=1,cols=len(data))
            for cell,m in zip(table.rows[0].cells,data):
                shade(cell._tc.get_or_add_tcPr(),"EAF0F5");cell.text=m["name"];num=cell.add_paragraph().add_run(quantity(m));num.font.size=Pt(17);num.bold=True
        elif kind=="chart":
            stream,_=graphic(data);doc.add_picture(stream,width=Cm(17))
        elif kind=="plans":
            for plan in data:
                lines=strategy_lines(plan)
                par=band(plan["priority"]+"    "+lines[0]);par.runs[0].bold=True;par.paragraph_format.keep_with_next=True
                body=band("\n".join(lines[1:]));body.paragraph_format.line_spacing=Pt(13)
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
