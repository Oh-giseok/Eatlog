from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from eatlog_api.domains.ai import conversation_reports as reports


DAY = "2026-12-10"
CASES = [
    ("sales", "매출 분석", "환불액 30원을 확인했습니다.", {"kind":"store_visit_summary","paid_totals_by_currency":[{"currency":"KRW","paid_amount":"100","net_amount":"70","refund_amount":"30"}]}),
    ("reservation","예약 분석","예약 7건 중 취소 2건이 기록되었습니다.", {"kind":"store_operations_report","reservation_total":7,"reservation_by_status":{"confirmed":5,"cancelled":2}}),
    ("waiting","웨이팅 분석","평균 대기시간은 18분입니다.", {"kind":"store_operations_report","average_wait_minutes":18,"admitted_sample":3}),
    ("visit","방문 현황","방문 4건이 기록되었습니다.", {"kind":"store_operations_report","visit_count":4}),
    ("customer","고객 이용 분석","재방문 고객은 3명입니다.", {"kind":"store_repeat_visits","identified_customers":9,"returning_customers":3}),
    ("menu","메뉴 판매 분석","라떼 판매량은 7개입니다.", {"kind":"store_pos_report","popular_menu":[{"name":"라떼","quantity":7,"currency":"KRW"},{"name":"차","quantity":3,"currency":"KRW"}]}),
    ("event","이벤트 분석","발급 12개 중 사용 3개가 확인됐습니다.", {"kind":"store_operations_report","issued_count":12,"redeemed_count":3}),
    ("market","외부 시장 분석","공개 사례에서 작은 포장 단위를 소개했습니다.", {"kind":"external_references","data":[{"title":"포장 사례","excerpt":"공개 사례에서 작은 포장 단위를 소개했습니다.","url":"https://example.org/package"}]}),
    ("overview","종합 운영 분석","방문 4건과 예약 7건이 기록되었습니다.", {"kind":"store_operations_report","visit_count":4,"reservation_total":7,"reservation_by_status":{"admitted":2,"grace_expired":5}}),
    ("strategy","포장 대기 동선","입구 쪽에서 수령 위치를 안내하는 방안을 시범 운영하세요.", None),
    ("insufficient","이용 경험","최근 집계가 없어 성과를 판단하기 어렵습니다.", None),
    ("new-topic","다회용기 회수 동선","반납함의 위치를 바꿔 반납 동선을 비교해 보세요.",None),
]


def fixture(request, answer, view=None, mode="auto"):
    rows = [{"role":"user","content":request,"created_at":DAY},
            {"role":"assistant","content":answer,"created_at":DAY,"applied_answer_mode":mode,
             "read_views":[{"date":DAY, **view}] if view else []}]
    with patch.object(reports, "compose", side_effect=AssertionError("offline")):
        return reports.get_report(uuid4(),uuid4(),uuid4(),"검수 매장",reports.evidence(rows),use_saved_evidence=True)


class ReportContentTests(TestCase):
    def test_scoped_card_drives_cumulative_growth_in_all_formats(self):
        from io import BytesIO
        from pypdf import PdfReader
        from docx import Document
        import json
        from eatlog_api.domains.ai import report_files
        period = dict(start_date="2026-11-18",end_date="2026-12-17")
        date = "2026-12-17T01:00:00+00:00"
        goal = dict(period=period,field="item_amount",scope="item",menu_name="과일 타르트",
                    baseline="1800000",target="2340000",difference="540000",unit="KRW",
                    percent="30",direction="성장",baseline_units=12,required_units=16,additional_units=4)
        card = dict(kind="decision_options",sales_goal=goal,selected_index=1,
                    options=[dict(action="포장 판매 시험",measure="추가 판매량")])
        rows = [dict(role="user",content="전체 매출 분석"),
                dict(role="assistant",created_at=date,content="결제 실적입니다.",read_views=[
                    dict(kind="store_recorded_payments",period=period,
                         comparison_label="이번 기간",current=[dict(currency="KRW",paid_amount="2400000",refund_amount="0",net_amount="2400000")])]),
                dict(role="user",content="과일 타르트만 매출을 30% 늘리려면?"),
                dict(role="assistant",created_at=date,content="포장 판매 시험을 권합니다.",read_views=[card])]
        def build():
            return reports.get_report(uuid4(),uuid4(),uuid4(),"검수 매장",reports.evidence(rows),use_saved_evidence=True)
        report = build()
        g = report["growth_goal"]
        self.assertEqual((g["scope"],g["target"],g["additional_units"]),("item","2340000",4))
        self.assertEqual(report["metrics"][g["metric_index"]]["field"],"item_amount")
        self.assertIn("포장 판매 시험",report["summary"])
        self.assertEqual(json.loads(report_files.render(report,"json"))["growth_goal"],g)
        pdf = " ".join(p.extract_text() for p in PdfReader(BytesIO(report_files.render(report,"pdf"))).pages)
        word = Document(BytesIO(report_files.render(report,"docx")))
        for output in (pdf, " ".join(word.element.body.itertext())):
            s = "".join(output.split())
            for value in ("2,340,000원","540,000원","16개","4개추가"):
                self.assertIn(value,s)
            self.assertNotIn("720,000원",s)
        goal["target"]="3120000"
        self.assertNotIn("growth_goal",build())

    def test_calendar_totals_not_the_largest_read_drive_the_sales_summary(self):
        def amounts(n):
            return [dict(currency="KRW",paid_amount=str(n),refund_amount="0",net_amount=str(n))]
        rows=[dict(role="user",content="매출 분석",created_at=DAY),
              dict(role="assistant",content="직전 기간과 비교했습니다.",created_at=DAY,read_views=[
                  dict(kind="store_visit_summary",start="2026-12-03T12:00:00",end="2026-12-10T12:00:00",
                       paid_totals_by_currency=amounts(45000)),
                  dict(kind="store_recorded_payments",period=dict(start_date="2026-12-04",end_date=DAY),
                       current=amounts(31000),previous=amounts(20000),previous_start="2026-11-27",previous_end="2026-12-04")])]
        report=reports.get_report(uuid4(),uuid4(),uuid4(),"매장",reports.evidence(rows),use_saved_evidence=True)
        self.assertIn("31,000원",report["summary"])
        self.assertIn("11,000원 증가",report["summary"])
        self.assertNotIn("45,000원",report["summary"])
        self.assertTrue(any(str(m["value"])=="45000" for m in report["metrics"]))

    def test_all_topics_have_shared_exports_without_a_unit_column(self):
        from eatlog_api.domains.ai import report_files
        from io import BytesIO
        from pypdf import PdfReader
        from docx import Document
        for topic, request, answer, view in CASES:
            with self.subTest(topic=topic):
                r = fixture(request,answer,view)
                self.assertIn("핵심 요약",PdfReader(BytesIO(report_files.render(r,"pdf"))).pages[0].extract_text())
                doc = Document(BytesIO(report_files.render(r,"docx")))
                for table in doc.tables:
                    self.assertNotIn("단위",[c.text for c in table.rows[0].cells])

    def test_relative_goal_is_not_an_observation(self):
        from eatlog_api.domains.ai import report_files
        view = dict(kind="store_operations_report",reservation_total=17,
                    period={"start_date":"2026-12-01","end_date":"2026-12-07"})
        report = fixture("예약을 15% 늘리려면?", "예약 경로를 비교하세요.",view)
        self.assertEqual(report["growth_goal"]["target"],"20")
        self.assertEqual(report["growth_goal"]["difference"],"3")
        self.assertTrue(any(kind=="chart" for _,kind,_ in report_files.blocks(report)))
        self.assertNotIn("growth_goal",fixture("예약이 15% 증가했나요?", "예약 기록을 확인하세요.",view))

    def test_daily_sales_and_action_schedule(self):
        from eatlog_api.domains.ai import report_files
        def amount(paid, refund):
            return [dict(currency="KRW", paid_amount=paid, refund_amount=refund, net_amount=paid-refund)]
        daily = [dict(date=f"2026-12-{day:02}", visit_count=int(day!=2), visitor_count=2*int(day!=2),
                      paid_totals_by_currency=amount(0 if day==2 else 100, 30 if day==3 else 0))
                 for day in range(1,8)]
        view = dict(kind="store_daily_report", period_start="2026-12-01T00:00:00+09:00",
                    period_end="2026-12-08T00:00:00+09:00", visit_count=6, visitor_count=12,
                    paid_totals_by_currency=amount(600,30), daily=daily)
        r = fixture("매출 분석","방문 표본이 작습니다.",view)
        self.assertEqual([p["priority"] for p in r["strategies"]],["1순위","2순위","3순위"])
        self.assertEqual([p["suggested_time"] for p in r["strategies"]],["즉시","이번 주","7일 후"])
        self.assertEqual(sum(c["type"]=="donut" for c in r["charts"]),1)
        self.assertEqual(sum(c["type"]=="column" for c in r["charts"]),4)
        blocks=list(report_files.blocks(r))
        self.assertFalse(any(kind=="table" for _,kind,_ in blocks))
        self.assertEqual([len(data) for _,kind,data in blocks if kind=="chart"],[10,2,2,10,2])
        from io import BytesIO
        from pypdf import PdfReader
        pages = PdfReader(BytesIO(report_files.render(r, "pdf"))).pages
        self.assertIn("12-01 ~ 12-07", " ".join(p.extract_text() for p in pages))
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET
        with ZipFile(BytesIO(report_files.render(r, "docx"))) as doc:
            self.assertEqual(len([s for s in doc.namelist() if s.startswith("word/embeddings/")]),5)
            chart=ET.fromstring(doc.read("word/charts/chart1.xml"))
            self.assertEqual(len(chart.findall(".//{*}ser")),2)
            self.assertIn("Data!$B$2:$B$6", [e.text for e in chart.findall(".//{*}f")])
            with ZipFile(BytesIO(doc.read("word/embeddings/data1.xlsx"))) as book:
                sheet=ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
                self.assertEqual(sheet.find(".//{*}c[@r='C3']/{*}v").text,"70")
                self.assertFalse(sheet.findall(".//{*}f"))
        for fmt in ("pdf","docx","json"):
            self.assertTrue(report_files.render(r,fmt))
        r["analysis_request"]="전체 일별 내역"
        self.assertTrue(any(kind=="table" for _,kind,_ in report_files.blocks(r)))
        daily.pop()
        self.assertNotIn("daily_overview",fixture("매출 분석","누락 확인",view))

    def test_reference_chart_shared_across_formats(self):
        from io import BytesIO
        from pypdf import PdfReader
        from docx import Document
        from eatlog_api.domains.ai import report_files
        report=fixture("가격 비교", "구성 차이를 점검하세요.", dict(kind="decision_options", options=[],
            registered_price=36000, catalog_reference=dict(stores=3,test_stores=2,median=12000,own_to_median=3),
            reference_stress=dict(baseline_units=7,minimum_units=21)))
        chart=report["charts"][0]
        self.assertEqual([p["value"] for p in chart["data"]], [36000,12000])
        self.assertIn("가상 매장", chart["insight"])
        self.assertIn("3.00배", chart["insight"])
        self.assertIn("3.00배",report["summary"])
        self.assertEqual([p["value"] for p in report["charts"][1]["data"]], [7,21])
        self.assertIn("가정",report["charts"][1]["title"])
        doc=Document(BytesIO(report_files.render(report,"docx")))
        pdf=PdfReader(BytesIO(report_files.render(report,"pdf")))
        self.assertTrue(doc.inline_shapes)
        self.assertIn("3.00배"," ".join(p.text for p in doc.paragraphs))
        self.assertIn("3.00배"," ".join(p.extract_text() for p in pdf.pages))

    def test_pos_charts_separate_sales_and_discounts(self):
        view=dict(kind="store_pos_segments",dimension="weekday",segments=[
            dict(bucket=i,orders=i,units=i+1,item_amount=3000*i,item_discount=100*i,currency="KRW") for i in (1,3,6)])
        report=fixture("요일별 매출 비교","요일별 주문을 비교했습니다.",view)
        self.assertEqual(len(report["charts"]),4)
        self.assertIn("토요일",report["summary"])
        self.assertIn("18,000원",report["summary"])
        self.assertNotIn("주제별 집계가 부족",str(report["limitations"]))
        for chart in report["charts"]:
            self.assertEqual(len({report["metrics"][i]["field"].split(":")[-1] for i in chart["indices"]}),1)
            self.assertIn("토요일",chart["insight"])

    def test_zero_counts_remain_in_metrics_without_empty_category_bars(self):
        report = fixture("예약 현황", "예약 0건입니다.", {"kind": "store_operations_report",
            "reservation_total": 0, "reservation_by_status": {"confirmed": 0, "cancelled": 0}})
        self.assertTrue(any(m["value"] == 0 for m in report["metrics"]))
        for chart in report["charts"]:
            self.assertTrue(chart["type"] == "line" or any(p["value"] for p in chart["data"]))

    def test_topics_preserve_original_meaning(self):
        for slug, request, answer, view in CASES:
            with self.subTest(topic=slug):
                report=fixture(request,answer,view)
                self.assertIn(answer,[s["body"] for s in report["analysis_sections"]])
                self.assertTrue(report["quality_review"]["turns"])
                if slug=="market":
                    self.assertEqual(report["analysis_sections"][-1]["source_urls"], ["https://example.org/package"])
                if slug=="overview":
                    self.assertIn("예약 유예시간 만료",[m["name"] for m in report["metrics"]])

    def test_conflicting_claims_and_missing_values(self):
        r=fixture("매출 분석","환불액 100원이 발생했습니다. 실제 환불액은 0원입니다.",
            {"kind":"store_visit_summary","paid_totals_by_currency":[{"currency":"KRW","paid_amount":100,"refund_amount":0}]})
        bodies=" ".join(s["body"] for s in r["analysis_sections"])
        self.assertNotIn("환불액 100원",bodies)
        self.assertIn("환불액은 0원",bodies)
        self.assertNotIn("net_amount",[m["field"] for m in r["metrics"]])
        self.assertGreater(r["quality_review"]["turns"][0]["unverified_numeric"],0)

    def test_unlisted_topic_builds_chart_from_comparable_observations(self):
        rows=[{"role":"user","content":"응대 체감도를 정리해 주세요","created_at":DAY}]
        for day, score in (("2026-12-08",3),("2026-12-09",4),("2026-12-10",5)):
            rows.append({"role":"assistant","content":f"평균 별점은 {score}점입니다.","created_at":day,
                         "read_views":[{"kind":"store_review_report","date":day,"average_rating":score}]})
        report=reports.get_report(uuid4(),uuid4(),uuid4(),"검수",reports.evidence(rows),use_saved_evidence=True)
        chart=next(c for c in report["charts"] if c["type"]=="line")
        self.assertEqual([p["value"] for p in chart["data"]],[3,4,5])
        self.assertIn("응대 체감도", report["analysis_purpose"])
        self.assertEqual(report["report_title"], "평균 별점 분석 보고서")

    def test_cross_tool_unseen_groups_and_private_branches(self):
        answer="방문 인원은 8명입니다. 보리차 가격은 2,000원입니다. 시음대를 입구 가까이 배치해 보세요."
        messages=[{"role":"user","content":"대기 줄 옆에서 시음대를 운영할까요?","created_at":DAY},
            {"role":"assistant","content":answer,"created_at":DAY,"read_views":[
                {"kind":"store_operations_report","groups":[{"period":{"date":DAY},"aggregates":{
                    "guest_count":8,"secret":{"guest_count":999},"customer_name":"보호 대상"}}]},
                {"kind":"store_menu_settings","menus":[{"name":"보리차","price":"2000","currency":"KRW",
                    "menu_ref":"private-id"},{"name":"다른 메뉴","price":"999","currency":"KRW"}]}]}]
        material=reports.evidence(messages)
        report=reports.get_report(uuid4(),uuid4(),uuid4(),"검수",material,use_saved_evidence=True)
        self.assertEqual({m["exact_value"] for m in report["metrics"]},{"8","2000"})
        self.assertNotIn("private-id",str(report))
        self.assertIn("시음대를 입구 가까이 배치해 보세요.",[s["body"] for s in report["analysis_sections"]])

    def test_numeric_public_evidence_is_shared_across_formats(self):
        from io import BytesIO
        from pypdf import PdfReader
        from docx import Document
        from eatlog_api.domains.ai import report_files
        excerpt="공개 행사에서는 음료 2개를 묶어 제공했습니다."
        url="https://example.org/event"
        report=fixture("외부 행사 검토",excerpt+" "+url,{"kind":"external_references","data":[
            {"title":"행사 기록","url":url,"excerpt":excerpt}]})
        self.assertIn(excerpt,[s["body"] for s in report["analysis_sections"]])
        self.assertEqual(report["sources"][0]["url"],url)
        self.assertIn(excerpt," ".join(p.text for p in Document(BytesIO(report_files.render(report,"docx"))).paragraphs))
        self.assertIn(excerpt," ".join(p.extract_text() for p in PdfReader(BytesIO(report_files.render(report,"pdf"))).pages))

    def test_unclassified_qualitative_perspective(self):
        body="진열대의 폭보다 물건을 받는 순서가 더 중요합니다."
        r=fixture("현장 동선",body)
        passage=next(s for s in r["analysis_sections"] if s["body"]==body)
        self.assertEqual(passage["evidence_class"],"assistant_perspective")
        self.assertFalse(passage["metric_indices"])
        self.assertIn("기존 답변의 해석",r["summary"])

    def test_separate_hourly_buckets_and_unknown_sibling(self):
        view={"kind":"store_operations_report","series":[
            {"hour":8,"aggregates":{"guest_count":7}},
            {"hour":9,"aggregates":{"guest_count":5}},
            {"private_bucket":"anonymous","aggregates":{"guest_count":300}}]}
        from eatlog_api.domains.ai import read_views
        view=read_views.project(view["kind"],{**view,"status":"ok"})
        self.assertNotIn("private_bucket",str(view))
        report=fixture("시간대별 방문 인원 확인","방문 인원을 시간대별로 검토해 보세요.",view)
        self.assertEqual({(m["name"],m["exact_value"]) for m in report["metrics"]},
                         {("8시 방문 인원","7"),("9시 방문 인원","5")})

    def test_complete_long_sentence(self):
        answer = "반납 공간에는 " + "충분한 이동 공간을 확보한 뒤 " * 35 + "실제 수거 과정을 점검하세요."
        report = fixture("회수 동선",answer)
        self.assertTrue(any(p["action"] == answer for p in report["strategies"]))

    def test_mode_perspectives_and_complete_long_sentence(self):
        for mode, motive in zip(("auto","realistic","balanced","data","analysis","strategy","creative"),
                ("운영자", "현장", "균형", "측정", "비교", "계획", "실험")):
            answer=f"{motive} 관점에서 안내판을 두고 반납 흐름의 변화를 점검해 보세요."
            report=fixture("반납 동선",answer,None,mode)
            self.assertIn(answer,[s["body"] for s in report["analysis_sections"]])

    def test_file_delivery_sentences_stay_out_of_the_report(self):
        """#7: 분석 답변에 섞인 저장 안내 문장은 보고서 본문에 옮기지 않는다."""
        import json
        from eatlog_api.domains.ai import report_content
        answer = ("결제 기록은 실제 정산 매출과 다를 수 있습니다. 요청하신 분석을 PDF로 저장하도록 처리했습니다.\n"
                  "보고서가 저장되었습니다. 저장된 보고서는 분석 리포트의 분석 산출물에서 확인하실 수 있습니다.\n"
                  "PDF 보고서 저장을 위한 분석 자료를 준비했습니다.\n"
                  "기간 실적 요약을 PDF 보고서로 정리하는 방향이 적절합니다.\n"
                  "현재 확인한 기간의 자료만으로 요청한 월간 분석을 저장했다고 말씀드릴 수는 없습니다.\n"
                  "보고서에서는 결제 기록과 메뉴 금액을 구분하고, 추세·이익에 관한 결론은 제외하는 것이 좋습니다.")
        view = {"kind":"store_visit_summary","paid_totals_by_currency":[
            {"currency":"KRW","paid_amount":"100","net_amount":"70","refund_amount":"30"}]}
        text = json.dumps(fixture("매출 분석해서 PDF로 저장해줘", answer, view), ensure_ascii=False)
        self.assertIn("정산 매출과 다를 수 있습니다", text)
        self.assertIn("결제 기록과 메뉴 금액을 구분", text)
        for leaked in ("저장하도록 처리", "보고서가 저장되었습니다", "분석 산출물에서 확인", "저장을 위한", "PDF 보고서로 정리", "저장했다고 말씀"):
            self.assertNotIn(leaked, text)
        for line in ("POS 파일을 생성했다는 기록은 없습니다.", "검색 키워드별 유입은 확인할 수 없습니다.",
                     "재고 기록을 저장하기 위해 마감 점검표를 쓰세요.",
                     "POS에 주문을 저장했다는 기록만 있습니다."):
            self.assertEqual([b for _, b in report_content.sentences(line)], [line])
