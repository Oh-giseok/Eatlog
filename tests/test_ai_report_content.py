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
        self.assertIn("응대 체감도", report["report_title"])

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
