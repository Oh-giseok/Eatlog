"""Render a single validated report, without network or database access."""
from datetime import date, timedelta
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
from reportlab.platypus import Image, LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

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


def blocks(r):
    yield "핵심 요약", "text", r["summary"]
    if r["metrics"]:
        rows = [["조회 항목", "지표", "값", "기간"]]
        for m in r["metrics"]:
            rows.append([m["source"], m["name"], f'{m["value"]} {m["unit"]}', period_text(m["period"])])
        yield "실제 매장 운영 지표", "table", rows
        # Compare only the two periods from the same saved comparison response.
        groups = {}
        for m in r["metrics"]:
            if m["source"] == "방문 기간 비교" and m["name"] == "방문 인원":
                groups.setdefault(m["message"], []).append(m)
        for pair in groups.values():
            if len(pair) == 2 and max(m["value"] for m in pair) > 0:
                yield "기간별 방문 인원", "chart", pair
    for s in r["analysis_sections"]:
        yield s["heading"], "text", s["category"] + "\n" + s["body"]
    if r["sources"]:
        yield "참고 자료", "links", r["sources"]


def cover_lines(r):
    yield r["store_name"]
    yield "작성일  " + r["created_at"][:10]
    for p in r["analysis_periods"]:
        yield "분석 기간  " + period_text(p)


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
    story = [logo, Spacer(1, 22*mm), paragraph(r["report_title"], 25)]
    story.extend(paragraph(line) for line in cover_lines(r))
    story += [Spacer(1, 10*mm), paragraph("목차", 16)]
    story.extend(paragraph(f"{i}. {title}") for i, (title, _, _) in enumerate(parts, 1))
    story.append(PageBreak())
    for title, kind, data in parts:
        heading = paragraph(title, 16)
        heading.style.keepWithNext = True
        story.append(heading)
        if kind == "text":
            story.append(paragraph(data))
        elif kind == "table":
            rows = [[paragraph(v, 9) for v in row] for row in data]
            table = LongTable(rows, repeatRows=1, colWidths=[40*mm, 30*mm, 30*mm, 61*mm])
            table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#E5EDF2")),
                                      ("VALIGN",(0,0),(-1,-1),"TOP")]))
            story.append(table)
        elif kind == "chart":
            chart = Drawing(420, 60)
            peak = max(m["value"] for m in data)
            for index, m in enumerate(data):
                y = 35 - index*23
                chart.add(String(0,y,period_text(m["period"]),fontName="EatLogKorean",fontSize=9))
                width = 180*m["value"]/peak
                chart.add(Rect(148,y,width,8,fillColor=colors.HexColor(NAVY),strokeColor=None))
                chart.add(String(155+width,y,f'{m["value"]}명',fontName="EatLogKorean",fontSize=10))
            story.append(chart)
        else:
            for s in data:
                link = paragraph(s["title"])
                link = Paragraph("<link href="+quoteattr(s["url"])+">"+escape(s["title"]+" · "+s["url"])+"</link>",link.style)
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
    normal = doc.styles["Normal"]
    normal.font.size = Pt(11)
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
    doc.add_heading("목차", 1)
    for i,(title,_,_) in enumerate(parts,1):
        doc.add_paragraph(f"{i}. {title}")
    doc.add_page_break()
    for title,kind,data in parts:
        doc.add_heading(title,1)
        if kind == "text":
            doc.add_paragraph(data)
        elif kind in {"table","chart"}:
            if kind == "chart":
                peak = max(m["value"] for m in data)
                data = [["기간", "인원", "상대 규모"]] + [[period_text(m["period"]), f'{m["value"]}명',
                        "■"*round(15*m["value"]/peak)] for m in data]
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
                p = doc.add_paragraph(src["title"] + "  ")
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
