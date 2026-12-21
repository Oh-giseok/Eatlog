"""M16 multi-scope planning through the authorized dispatcher and HTTP boundary."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4
import httpx

from merchant_planner import openai_areas
from eatlog_api.domains.ai import external_search as search, harness, research_loop as loop
from eatlog_api.domains.ai import research_evidence as evidence
import test_ai_research_activation as activation


def task(name, **kwargs):
    return dict(required_entities=[name], **kwargs)


def row(text, key):
    return activation.candidate(text, key)


@patch.dict(os.environ, TAVILY_API_KEY="fixture", DEEPSEEK_ENABLED="false")
class Scopes(unittest.TestCase):
    def dispatch(self, message, args, replies, advisor=None, *, area=None, product=None):
        self.queries = []
        client = httpx.Client
        def provider(req):
            self.assertEqual(req.url.host, "api.tavily.com")
            q = json.loads(req.content)["query"]
            self.assertNotIn(q, self.queries)
            self.queries.append(q)
            rows = replies[len(self.queries)-1]
            return httpx.Response(200, json={"results": rows})
        with patch.object(search.auth, "connection"), patch.object(search, "authorize") as authorize, \
             patch.object(httpx, "Client", side_effect=lambda **kw: client(transport=httpx.MockTransport(provider))), \
             loop.scope() as run:
            if area and product:
                run.market_scope = {"area":area}
                run.product = product
            self.run = run
            run.refinement_advisor = advisor
            result = harness.dispatch(search.TOOL, args, uuid4(), "merchant", uuid4(),
                                      research_topic="optional", research_terms=search.public_terms(message),
                                      research_message=message)
        authorize.assert_called_once()
        self.assertLessEqual(len(self.queries), 3)
        return result

    def test_verified_location_and_private_compound_menu(self):
        from datetime import date
        month = date.today().strftime("%Y년 %m월 ")
        for place, item, category in (("성수역", "피스타치오크림라떼", "라떼"),
                                      ("광교중앙역", "밤크림케이크", "케이크")):
            subject = f"{place} 근처 {item}"
            message = subject + " 가격 조사"
            args = dict(purpose="offer", required_entities=[subject], concepts=[subject])
            result = self.dispatch(message, args, [
                [row(month+f"{place} 누리점 {category} 기본 4500원", "a")],
                [row(month+f"{place} 누리점 {item} 기본 6800원", "b")], []])
            self.assertEqual(result["status"], "ok")
            self.assertEqual([s["url"][-1] for s in result["public_evidence"]], ["b"])
            self.assertGreaterEqual(len(self.queries), 2)
            for query in self.queries:
                self.assertIn(place, query)
                self.assertIn(category, query)
                self.assertNotIn(item, query)
            self.dispatch(message, dict(args, required_entities=[item, "미확인업체"]), [[],[],[]])
            self.assertFalse(self.queries)

    def test_unverified_monthly_charge_is_a_gap_not_a_quote(self):
        args = dict(purpose="case", required_entities=["서빙로봇"], aspects=["monthly"])
        r = self.dispatch("서빙로봇 월 임대료 확인", args,
                          [[row("서빙로봇 구매가 900만원 계약기간 24개월", "a")], [], []])
        self.assertEqual(r["status"], "unavailable")
        self.assertNotIn("public_evidence", r)
        self.assertIn("월 요금 귀속 미확인", str(r["evidence_gaps"]))
        self.assertNotIn("900", str(r))
        self.assertIn("요금표", self.queries[1])
        for fee in ("임대료는 월 35만원", "렌탈료(월) 35만원", "대여료 35만원/월"):
            r = self.dispatch("서빙로봇 월 임대료 확인", args, [[row("서빙로봇 "+fee, "a")], [], []])
            self.assertEqual(r["status"], "ok", fee)

    def test_recent_reference_period_across_year_boundary(self):
        from datetime import date
        from unittest.mock import Mock
        clock = Mock(wraps=search.datetime)
        clock.now.return_value = search.datetime(2027, 1, 2, tzinfo=search.timezone.utc)
        with patch.object(search, "datetime", clock):
            args = dict(purpose="offer", required_entities=["성수역", "라떼"], recent=True)
            result = self.dispatch("성수역 라떼 메뉴 가격", args, [[
                row("2026년 12월 성수역 누리점 라떼 기본 4500원","a"),
                row("2025년 12월 성수역 누리점 라떼 기본 3500원","b")], [], []])
            self.assertEqual([s["url"][-1] for s in result["public_evidence"]], ["a"])

    def test_different_periods_do_not_merge_and_retry_only_gap(self):
        result = self.dispatch("2024년 5월 원두 수입; 2025년 3월 포장재 수출",
            dict(tasks=[task("원두 수입"), task("포장재 수출")]),
            [[row("2024년 5월 원두 수입","a")], [row("2024년 5월 포장재 수출","b")],
             [row("2025년 3월 포장재 수출","c")]])
        self.assertEqual(len(self.queries), 3)
        self.assertIn("2024년 5월", self.queries[0])
        for q in self.queries[1:]:
            self.assertNotIn("원두", q)
            self.assertIn("2025년 3월", q)
        self.assertEqual([r["url"][-1] for r in result["public_evidence"]], ["a","c"])

    def test_independent_empty_responses_do_not_cancel_third_task(self):
        result = self.dispatch("주방설비; 포장재; 원두", dict(tasks=[task(s) for s in ("주방설비","포장재","원두")]),
                               [[],[],[row("원두", "a")]])
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual(len(result["missing_tasks"]), 2)
        self.assertIn("원두", self.queries[2])

    def test_private_history_not_reintroduced(self):
        result = self.dispatch("김가상 고객의 방문 기록을 조회하고 포장재 수입; 원두 수출",
            dict(tasks=[task("포장재 수입"), task("원두 수출")]),
            [[row("포장재 수입", "a")], [row("원두 수출", "b")]])
        self.assertEqual(len(result["public_evidence"]), 2)
        self.assertNotIn("김가상", str(self.queries))

    def test_untrusted_scope_does_not_leak_or_drop_safe_sibling(self):
        result = self.dispatch("미확인역 주변 카페 가격; 제과점 발효기",dict(
            tasks=[task("미확인역", purpose="offer"), task("제과점 발효기")]),
            [[row("제과점 발효기", "a")]])
        self.assertEqual(result["coverage"], "partial")
        self.assertEqual(len(self.queries), 1)
        self.assertNotIn("미확인", str(self.queries))
        self.assertEqual(result["task_evidence"][0]["task"], "2/subject")

    def test_published_city_qualifies_product_through_http_boundary(self):
        for product,area in (("라떼","수원"),("커피","서울")):
            for fields in ([product,area+"시"], [product,area,"가격"], [area+" "+product+" 가격"]):
                with self.subTest(fields=fields):
                    self.dispatch(product+" 가격 검토", dict(purpose="offer",required_entities=fields),
                                  [[],[],[]],area=area,product=product)
                    self.assertGreater(len(self.queries),0)
                    self.assertTrue(all(area in q and product in q for q in self.queries))
                    self.assertIn("area:published",self.run.validated_plan.diagnostics)

    def test_city_suffix_and_followup_scope_do_not_leak_private_clauses(self):
        for msg in ("커피 시장 조사", "커피 매장과 비교", "커피 가격 비교. 김가상 고객의 전화번호는 010-0000-0000"):
            with self.subTest(msg=msg):
                self.dispatch(msg,dict(purpose="offer",required_entities=["서울특별시","커피","가격"]),
                              [[],[],[]],area="서울",product="커피")
                self.assertTrue(self.queries)
                for query in self.queries:
                    self.assertIn("서울",query)
                    self.assertIn("커피",query)
                    self.assertNotRegex(query, "김가상|010|전화번호")

    def test_scope_never_attests_an_unrelated_subject(self):
        for fields in (["서울","라떼"], ["수원","라떼","홍길동"], ["수원시","라떼","내부자료"],
                       ["수원","라떼","010-1234-5678"], ["수원시","라떼","없는역"]):
            with self.subTest(fields=fields):
                self.dispatch("라떼 가격 검토",dict(purpose="offer",required_entities=fields),
                              [],area="수원",product="라떼")
                self.assertEqual(self.queries,[])

    def test_scope_ambiguity_and_unattested_target(self):
        for args in (dict(tasks=[task("서울"),task("커피")]), dict(tasks=[task("서울")])):
            result = self.dispatch("부산 커피 가격", args, [])
            self.assertEqual(result["cause"], "missing_public_subject")
            self.assertFalse(self.queries)

    def test_coordinated_new_subjects_use_distinct_evidence_requirements(self):
        result = self.dispatch("냉각기 전력사용량과 세척기 월 렌탈 비용을 조사해 줘",
            dict(tasks=[task("냉각기 전력사용량"), task("세척기", aspects=["monthly"])]),
            [[row("냉각기 전력사용량 조사","a")], [row("세척기 월 임대료 8만원","b")]])
        self.assertNotIn("missing_tasks", result)
        self.assertEqual(len(result["task_evidence"]),2)
        self.assertNotIn("세척기",self.queries[0])
        self.assertNotIn("냉각기",self.queries[1])

    def test_unregistered_compositions_and_private_prefix(self):
        for word in ("제과점발효기전력량", "포장기전력사용량", "냉각기설치비", "세척기소모량"):
            with self.subTest(word=word):
                self.assertNotIn(word, search.CONCEPTS)
                result = self.dispatch(word+" 조사", task(word), [[row(word+" 조사 결과","a")]])
                self.assertIn(word, self.queries[0])
                self.assertEqual(result["status"], "ok")
        self.assertFalse(evidence.public_word("김가상포장기전력량",search.CONCEPTS))

    def test_purchase_and_maintenance_are_not_interchangeable(self):
        result = self.dispatch("주방 설비 도입 사례와 구매 비용, 월 유지비", task("주방 설비",purpose="case"),
            [[row("주방 설비 도입", "a")], [row("주방 설비 월 유지비 2만원", "b")],
             [row("주방 설비 월 유지비 2만원", "b")]])
        self.assertEqual(result["missing_tasks"], ["cost"])
        self.assertIn("구매", self.queries[1])
        self.assertNotIn("유지비", self.queries[1])
        # A quote discovered during the purchase lookup already covered maintenance.
        self.assertNotIn("유지비", self.queries[2])
        self.assertIn("구매", self.queries[2])
        result = self.dispatch("주방 설비 도입 사례와 구매 비용, 월 유지비", task("주방 설비",purpose="case"),
            [[row("주방 설비 도입","a")], [row("주방 설비 구매 비용 50만원","b")],
             [row("주방 설비 월 유지비 2만원","c")]])
        self.assertIn("월 유지비", self.queries[2])
        self.assertNotIn("missing_tasks", result)

    def test_rejected_candidate_reason_reaches_strategy(self):
        observed = []
        def advisor(pending, goals, reasons, variants):
            observed.append(reasons)
            return pending[0], 2
        self.dispatch("최근 냉장설비 조사", task("냉장설비"), [[row("2010년 3월 냉장설비", "a")], []], advisor)
        self.assertIn("최근 기준월 미확인", observed[0]["subject"])
        self.assertIn("원문", self.queries[1])

    @openai_areas("decision")
    def test_agent_single_tool_multiple_requests(self):
        _, queries, inputs = activation.MerchantResearchActivation().chat(
            "외부 검색으로 에너지 절약 그리고 관광객 수요", dict(tasks=[task("에너지 절약"),task("관광객 수요")]),
            [[row("에너지 절약","a")],[row("관광객 수요","b")]],
            text="관광객 수요 https://data.go.kr/b")
        self.assertEqual(len(queries), 2)
        self.assertIn("https://data.go.kr/b", str(inputs))

    def test_monthly_fee_is_a_different_search_from_adoption(self):
        result = self.dispatch("포장기 도입 사례와 월 렌탈 비용", task("포장기",purpose="case"),
            [[row("포장기 도입", "a")],[row("포장기 월 임대료 15만원","b")]])
        self.assertEqual(len(self.queries),2)
        self.assertNotIn("임대료",self.queries[0])
        self.assertNotIn("도입",self.queries[1])
        self.assertNotIn("missing_tasks",result)

    def test_separate_publisher_from_other_statistic(self):
        self.dispatch("최근 한국은행 소비자심리지수와 국내 외식물가 상승률",
            dict(purpose="statistics",required_entities=["소비자심리지수","외식물가상승률"]), [[],[],[]])
        self.assertEqual(len(set(self.queries)),3)
        for query in self.queries:
            self.assertIn("국내",query)
            self.assertEqual("한국은행" in query, "소비자심리지수" in query)
            self.assertNotEqual("외식물가상승률" in query, "소비자심리지수" in query)
