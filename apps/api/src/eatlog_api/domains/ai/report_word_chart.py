"""Native Word charts with a self-contained editable spreadsheet for each exhibit."""
from io import BytesIO
from decimal import Decimal
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from docx.opc.part import Part
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from docx.shared import Cm


DRAWING = "http://schemas.openxmlformats.org/drawingml/2006"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "application/vnd.openxmlformats-officedocument."


def workbook(rows):
    # Explicit inline strings keep labels such as '=...' inert in Excel.
    cells = []
    for n, row in enumerate(rows, 1):
        values = []
        for j, value in enumerate(row):
            ref = f"{chr(65+j)}{n}"
            text = escape(str(value))
            if n == 1 or j == 0:
                values.append(f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>')
            else:
                values.append(f'<c r="{ref}"><v>{text}</v></c>')
        cells.append(f'<row r="{n}">{"".join(values)}</row>')
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f"""
        <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
          <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
          <Override PartName="/xl/workbook.xml" ContentType="{OFFICE}spreadsheetml.sheet.main+xml"/>
          <Override PartName="/xl/worksheets/sheet1.xml" ContentType="{OFFICE}spreadsheetml.worksheet+xml"/>
        </Types>""")
        for path, kind, target in (("_rels/.rels","officeDocument","xl/workbook.xml"),
                                  ("xl/_rels/workbook.xml.rels","worksheet","worksheets/sheet1.xml")):
            z.writestr(path, f"""<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
              <Relationship Id="rId1" Type="{REL}/{kind}" Target="{target}"/></Relationships>""")
        z.writestr("xl/workbook.xml", f"""<workbook xmlns="{SHEET}" xmlns:r="{REL}">
          <sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>""")
        z.writestr("xl/worksheets/sheet1.xml", f"""<worksheet xmlns="{SHEET}">
          <cols><col min="1" max="1" width="34" customWidth="1"/><col min="2" max="3" width="21" customWidth="1"/></cols>
          <sheetData>{"".join(cells)}</sheetData></worksheet>""")
    return stream.getvalue()


def reference(rows, col, header=False):
    letter = chr(65+col)
    area = f"Data!${letter}$1" if header else f"Data!${letter}$2:${letter}${len(rows)}"
    values = rows[:1] if header else rows[1:]
    kind = "str" if header or col == 0 else "num"
    points = "".join(f'<c:pt idx="{i}"><c:v>{escape(str(row[col]))}</c:v></c:pt>'
                     for i, row in enumerate(values))
    fmt = ""
    if kind=="num":
        precision = max(0, max(-Decimal(str(row[col])).normalize().as_tuple().exponent for row in values))
        pattern = "#,##0" + ("."+"0"*min(precision,10) if precision else "")
        fmt = f'<c:formatCode>{pattern}</c:formatCode>'
    return (f'<c:{kind}Ref><c:f>{area}</c:f><c:{kind}Cache>{fmt}'
            f'<c:ptCount val="{len(values)}"/>{points}</c:{kind}Cache></c:{kind}Ref>')


def add_chart(doc, title, data):
    kind = data[0]["chart_type"]
    stacked = kind in ("stacked", "donut")
    paired = kind == "column" and not data[0].get("single_series")
    horizontal = stacked or kind == "bar"
    def name(m):
        return m["name"] + " (" + ("원" if m["unit"]=="KRW" else m["unit"]) + ")"
    def value(m):
        return m.get("exact_value", m["value"])
    if paired:
        rows = [["날짜", name(data[0]), name(data[1])]]
        rows.extend([a["period"]["date"][5:], value(a), value(b)] for a,b in zip(data[::2],data[1::2],strict=True))
    elif stacked:
        rows = [["구분", *map(name,data)], ["합계", *map(value,data)]]
    else:
        rows = [["항목", name(data[0])], *[[m["label"],value(m)] for m in data]]
    palette = ("087B6B","C64A24") if stacked else ("173D65","087B6B")
    series = []
    for i in range(len(rows[0])-1):
        color = palette[i%2]
        series.append(f"""<c:ser><c:idx val="{i}"/><c:order val="{i}"/>
          <c:tx>{reference(rows,i+1,True)}</c:tx>
          <c:spPr><a:solidFill><a:srgbClr val="{color}"/></a:solidFill></c:spPr>
          <c:cat>{reference(rows,0)}</c:cat><c:val>{reference(rows,i+1)}</c:val></c:ser>""")
    cat, val = ("l","b") if horizontal else ("b","l")
    group = "percentStacked" if stacked else "clustered"
    minimum = '<c:min val="0"/>' if all(float(value(m))>=0 for m in data) else ""
    labels = "" if stacked else ('<c:dLbls><c:showLegendKey val="0"/><c:showVal val="1"/>'
                                 '<c:showCatName val="0"/><c:showSerName val="0"/></c:dLbls>')
    legend = '<c:legend><c:legendPos val="t"/></c:legend>' if paired or stacked else ""
    chart = f"""<c:chartSpace xmlns:c="{DRAWING}/chart" xmlns:a="{DRAWING}/main" xmlns:r="{REL}">
      <c:lang val="ko-KR"/><c:chart><c:autoTitleDeleted val="1"/><c:plotArea><c:layout/>
      <c:barChart><c:barDir val="{'bar' if horizontal else 'col'}"/><c:grouping val="{group}"/>
      {"".join(series)}
      {labels}
      <c:gapWidth val="65"/><c:overlap val="{100 if stacked else -8}"/>
      <c:axId val="1"/><c:axId val="2"/></c:barChart>
      <c:catAx><c:axId val="1"/><c:scaling><c:orientation val="{'maxMin' if horizontal else 'minMax'}"/></c:scaling>
      <c:delete val="{int(stacked)}"/><c:axPos val="{cat}"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>
      <c:tickLblPos val="low"/><c:spPr><a:ln><a:noFill/></a:ln></c:spPr><c:crossAx val="2"/></c:catAx>
      <c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/>{minimum}</c:scaling>
      <c:delete val="0"/><c:axPos val="{val}"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>
      <c:tickLblPos val="none"/><c:spPr><a:ln><a:noFill/></a:ln></c:spPr>
      <c:crossAx val="1"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>
      </c:plotArea>{legend}<c:plotVisOnly val="1"/></c:chart>
      <c:spPr><a:ln><a:noFill/></a:ln></c:spPr>
      <c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>"""
    package = doc.part.package
    sheet = Part(package.next_partname("/word/embeddings/data%d.xlsx"),
                 OFFICE+"spreadsheetml.sheet",workbook(rows),package)
    part = Part(package.next_partname("/word/charts/chart%d.xml"),
                OFFICE+"drawingml.chart+xml",chart.encode(),package)
    part.load_rel(RT.PACKAGE,sheet,"rId1")
    rid = doc.part.relate_to(part,RT.CHART)
    height = 2.5 if stacked else max(4.5, len(data)*.87) if horizontal else 5.1
    drawing = parse_xml(f"""<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
          xmlns:wp="{DRAWING}/wordprocessingDrawing" xmlns:a="{DRAWING}/main" xmlns:c="{DRAWING}/chart" xmlns:r="{REL}">
        <wp:inline><wp:extent cx="{Cm(17)}" cy="{Cm(height)}"/><wp:docPr id="{doc.part.next_id}" name="Chart"/>
        <a:graphic><a:graphicData uri="{DRAWING}/chart"><c:chart r:id="{rid}"/></a:graphicData></a:graphic>
        </wp:inline></w:drawing>""")
    drawing[0][1].set("name",title)
    doc.add_paragraph().add_run()._r.append(drawing)
