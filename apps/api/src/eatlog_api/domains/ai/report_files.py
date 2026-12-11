"""Render a single validated report, without network or database access."""
from datetime import date, timedelta
from decimal import Decimal
from collections import defaultdict
from PIL import Image as Raster, ImageDraw
from io import BytesIO
import json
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
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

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
    return " ~ ".join(str(s) for s in (start, end) if s) or "기간 미기록"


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


def blocks(r):
    yield "핵심 요약", "text", r["summary"]
    groups = defaultdict(list)
    for metric in r["metrics"]:
        groups[metric["source"]].append(metric)
    featured = [m for m in r["metrics"] if m.get("period_role") != "comparison" and not m.get("conflict")]
    if featured:
        yield "주요 운영 지표", "kpi", featured[:3]
    for source, items in groups.items():
        rows = [["항목", "집계 기간", "조회값", "기준 및 기록 시각"]]
        for m in items:
            period = period_text(m["period"])
            if m.get("period_role") == "comparison":
                period = "비교 · " + period
            rows.append([m["name"], period, quantity(m), BASIS_LABELS.get(m["basis"],m["basis"]) + "\n" + m["recorded_at"].replace("T", " ")[:19]])
        yield source, "table", rows
    pairs = defaultdict(list)
    for m in groups.get("방문 기간 비교", []):
        if m["name"] == "방문 인원" and not m.get("conflict"):
            pairs[m["message"]].append(m)
    for pair in pairs.values():
        if len(pair) == 2 and {m.get("period_role") for m in pair} == {"comparison","primary"}:
            yield "방문 인원 비교 · " + period_text(pair[-1]["period"]), "chart", pair
    paragraphs = defaultdict(list)
    seen = set()
    for section in r["analysis_sections"]:
        body = section["body"].strip()
        if body and body not in seen and body != r["summary"]:
            paragraphs[section["category"] + " · " + section["heading"]].append(body)
            seen.add(body)
    for heading, bodies in paragraphs.items():
        yield heading, "text", "\n".join(bodies)
    if r.get("strategies"):
        rows = [["우선순위", "실행 방법 및 근거", "기대 효과", "확인 지표"]]
        for plan in sorted(r["strategies"], key=lambda p: ["우선","후속","중장기"].index(p["priority"])):
            rows.append([plan["priority"],plan["action"] + "\n" + plan["rationale"],plan["expected_effect"],plan["indicator"]])
        yield "운영 전략 및 실행 계획", "table", rows
    if r.get("limitations"):
        yield "분석 한계", "text", "\n".join(r["limitations"])
    if r["sources"]:
        yield "참고 자료", "links", r["sources"]


def cover_lines(r):
    yield r["store_name"] + "   ·   작성일 " + r["created_at"][:10]
    for role, label in [("primary","분석 기간"),("comparison","비교 기간")]:
        periods = dict.fromkeys(period_text(m["period"]) for m in r["metrics"] if m["period"] and m.get("period_role","primary") == role)
        if len(periods) == 1:
            yield label + "   " + next(iter(periods))
        elif periods:
            yield label + f"   {len(periods)}개 구간 · 세부 날짜는 지표별 표에 표시"


def source_label(src):
    return " · ".join(filter(None, [src["title"],src.get("publisher"),("게시 " + src["published_date"]) if src.get("published_date") else None, ("기록 " + src["recorded_at"][:10]) if src.get("recorded_at") else None]))


def pdf(r, output):
    from reportlab.graphics.shapes import Drawing, Rect, String
    with FONT_LOCK:
        if "EatLogKorean" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("EatLogKorean", str(ASSETS / "NanumGothic-Regular.ttf")))
    def paragraph(text, size=11):
        style = ParagraphStyle("report", fontName="EatLogKorean", fontSize=size,
            leading=size*1.55, textColor=colors.HexColor(NAVY), wordWrap="CJK", spaceAfter=6)
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=22*mm, rightMargin=22*mm,
                            title=r["report_title"], author="EatLog", topMargin=23*mm, bottomMargin=20*mm)
    logo = Image(str(ASSETS / "eatlog-logo.png"))
    logo._restrictSize(55*mm, 15*mm)
    logo.hAlign = "LEFT"
    parts = list(blocks(r))
    story = [logo, Spacer(1, 5*mm), paragraph(r["report_title"], 25)]
    story.extend(paragraph(line) for line in cover_lines(r))
    if len(parts) >= 5:
        story.append(paragraph("목차   " + "   /   ".join(dict.fromkeys(title for title, _, _ in parts)), 9))
    story.append(Spacer(1, 5*mm))
    for title, kind, data in parts:
        heading = paragraph(title, 16)
        heading.style.keepWithNext = True
        story.append(heading)
        if kind == "text":
            story.append(paragraph(data))
        elif kind == "kpi":
            cells = [paragraph(m["name"] + "\n" + quantity(m) + "\n" + period_text(m["period"]), 11) for m in data]
            tiles = LongTable([cells], colWidths=[160*mm/len(cells)]*len(cells))
            tiles.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#EAF1F5")),
                                       ("VALIGN",(0,0),(-1,-1),"TOP")]))
            story.append(tiles)
        elif kind == "table":
            rows = [[paragraph(v, 9) for v in row] for row in data]
            table = LongTable(rows, repeatRows=1, colWidths=[30*mm, 48*mm, 33*mm, 50*mm])
            table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#E5EDF2")),
                                      ("VALIGN",(0,0),(-1,-1),"TOP")]))
            story.append(table)
        elif kind == "chart":
            chart = Drawing(420, 60)
            peak = max(float(m["value"]) for m in data) or 1
            for index, m in enumerate(data):
                y = 35 - index*23
                chart.add(String(0,y,period_text(m["period"]),fontName="EatLogKorean",fontSize=9))
                width = 180*float(m["value"])/peak
                chart.add(Rect(148,y,width,8,fillColor=colors.HexColor(NAVY),strokeColor=None))
                chart.add(String(155+width,y,quantity(m),fontName="EatLogKorean",fontSize=10))
            story.append(chart)
        else:
            for s in data:
                link = paragraph(s["title"])
                link = Paragraph("<link href="+quoteattr(s["url"])+">"+escape(source_label(s)+" · "+s["url"])+"</link>",link.style)
                story.append(link)
        story.append(Spacer(1,5*mm))
    def footer(canvas, _doc):
        canvas.setFont("EatLogKorean",9)
        canvas.drawRightString(A4[0]-22*mm,12*mm,str(canvas.getPageNumber()))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)


def word(r, output):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.8)
    sec.left_margin, sec.right_margin = Cm(2), Cm(2)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.line_spacing = 1.12
    heading = doc.styles["Heading 1"]
    heading.font.size = Pt(14)
    heading.paragraph_format.space_before = Pt(10)
    heading.paragraph_format.space_after = Pt(4)
    for style in (normal, doc.styles["Title"], doc.styles["Heading 1"], doc.styles["Heading 2"]):
        style.font.name = "맑은 고딕"
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "맑은 고딕")
        style.font.color.rgb = RGBColor.from_string("10283E")
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    doc.add_picture(str(ASSETS/"eatlog-logo.png"),height=Cm(1.5))
    doc.add_heading(r["report_title"], 0)
    for line in cover_lines(r):
        doc.add_paragraph(line)
    parts = list(blocks(r))
    if len(parts) >= 5:
        doc.add_paragraph("목차   " + "   /   ".join(dict.fromkeys(title for title, _, _ in parts)))
    for title,kind,data in parts:
        doc.add_heading(title,1)
        if kind == "text":
            doc.add_paragraph(data)
        elif kind == "chart":
            peak = max(float(m["value"]) for m in data) or 1
            for m in data:
                line = doc.add_paragraph(period_text(m["period"]) + "    " + quantity(m))
                line.paragraph_format.keep_with_next = True
                bar = Raster.new("RGB", (800, 16), "#EEF3F6")
                width = round(800 * float(m["value"]) / peak)
                if width > 0:
                    ImageDraw.Draw(bar).rectangle((0, 0, width-1, 15), fill=NAVY)
                stream = BytesIO()
                bar.save(stream, "PNG")
                stream.seek(0)
                doc.add_picture(stream, width=Cm(11))
        elif kind == "kpi":
            table = doc.add_table(rows=1, cols=len(data))
            for cell, metric in zip(table.rows[0].cells, data):
                shade = OxmlElement("w:shd")
                shade.set(qn("w:fill"), "EAF1F5")
                cell._tc.get_or_add_tcPr().append(shade)
                cell.text = metric["name"]
                cell.add_paragraph().add_run(quantity(metric)).bold = True
                cell.add_paragraph(period_text(metric["period"]))
        elif kind == "table":
            table = doc.add_table(rows=0,cols=len(data[0]))
            table.style = "Light Shading Accent 1"
            for index, values in enumerate(data):
                row = table.add_row()
                props = row._tr.get_or_add_trPr()
                props.append(OxmlElement("w:cantSplit"))
                if index == 0:
                    props.append(OxmlElement("w:tblHeader"))
                for cell,value in zip(row.cells,values):
                    cell.text=str(value)
        else:
            for src in data:
                p = doc.add_paragraph(source_label(src) + "  ")
                link = OxmlElement("w:hyperlink")
                link.set(qn("r:id"), doc.part.relate_to(src["url"],RT.HYPERLINK,is_external=True))
                run = p.add_run(src["url"])
                run.font.underline = True
                link.append(run._r)
                p._p.append(link)
    doc.save(output)


def render(report, fmt):
    if fmt == "json":
        return json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    output = BytesIO()
    {"pdf":pdf,"docx":word}[fmt](report, output)
    return output.getvalue()
