"""Public research contracts. All provider traffic is intercepted."""
from datetime import date
import json
import os
from time import monotonic
import unittest
from unittest.mock import patch

import httpx

from eatlog_api.domains.ai import external_search as search, research_evidence as evidence, research_loop as loop


TOPIC = search.PublicTopic.PUBLIC


def plan(message, **kwargs):
    return evidence.build(message, kwargs.get("concepts", ()), kwargs.get("required", ()),
                          kwargs.get("purpose", "general"), False, search.public_terms(message), search.CONCEPTS)


def query(p):
    return p.query(TOPIC.value, search.PURPOSES, search.CONCEPTS, date.today())


def row(text, name="a"):
    return dict(title="조사", content=text, url="https://data.go.kr/" + name)


@patch.dict(os.environ, TAVILY_API_KEY="mock")
class ResearchLoopTests(unittest.TestCase):
    def execute(self, p, replies, limit=3, remaining=45):
        self.calls = []

        def provider(request):
            body = json.loads(request.content)
            self.assertEqual(body["search_depth"], "basic")
            self.calls.append(body["query"])
            result = replies[len(self.calls)-1]
            if isinstance(result, int):
                return httpx.Response(result)
            return httpx.Response(200, json={"results":result})

        with loop.scope("test", monotonic()+remaining, limit=limit):
            return search.fetch_public_sources(TOPIC, terms=p, transport=httpx.MockTransport(provider))

    def test_two_official_tasks_retry_only_missing(self):
        p = plan("외식 물가 상승률과 소비자심리지수", concepts=["외식 물가 상승률","소비자심리지수"])
        rows = self.execute(p, [[row("2026년 11월 소비자심리지수 100.1")],
                                [row("2026년 11월 외식물가상승률 전년동월대비 2.3%", "b")]])
        self.assertEqual(len(rows), 2)
        self.assertIn("외식물가상승률", self.calls[1])
        self.assertNotIn("소비자심리지수", self.calls[1])

    def test_institution_binding_does_not_leak_to_other_measure(self):
        p = plan("최근 한국은행 소비자심리지수와 국내 외식물가 상승률 최신 공식 통계 조사")
        goals = loop.tasks(p)
        self.assertEqual(goals["소비자심리지수"].publishers, ("한국은행",))
        self.assertFalse(goals["외식물가상승률"].publishers)
        month = date.today().strftime("%Y년 %m월 ")
        rows = [dict(row(month+"소비자심리지수 100"),url="https://www.bok.or.kr/example"),
                row(month+"외식물가상승률 전년동월대비 3.1%")]
        self.assertEqual(len(self.execute(p,[rows])),2)

    def test_station_preserved_without_widening(self):
        p = plan("수원시청역 주변 순대국 전문점 가격 조사")
        self.assertIn("수원시청역", query(p))
        self.assertNotIn("수원", query(p).split())
        with self.assertRaises(search.SearchUnavailable):
            self.execute(p, [[row("수원 순대국 전문점 보통 10000원")]]*2)
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(all("수원시청역" in q for q in self.calls))

    def test_technology_cannot_fall_back_to_consumer_topic(self):
        p = plan("과일주스 펄스전기장(PEF) 비가열 살균 설비 도입 비용과 열처리 비교")
        self.assertIn("PEF",query(p))
        rows = self.execute(p, [[row("외식 소비자 설비 비용 100원"), row("과일주스 PEF 설비 비용 200원","b")]])
        self.assertEqual([s["url"] for s in rows],["https://data.go.kr/b"])

    def test_missing_comparison_is_not_a_complete_answer(self):
        p = plan("과일주스 PEF 도입 비용을 기존 열처리 방식 대비 비교")
        with patch.object(search.auth, "connection"), patch.object(search, "authorize"), patch.object(
                search, "fetch_public_sources", return_value=[search.public_source(row("과일주스 PEF 비용 100원"))]):
            result = search.search(1, 2, TOPIC, p)
            self.assertEqual(result["coverage"], "partial")
            self.assertEqual(result["missing_tasks"], ["열처리"])
            self.assertNotIn("cached", result)

    def test_monthly_and_deployment_are_independent(self):
        p = plan("외식업에서 서빙로봇을 도입한 실제 사례와 월 렌탈 비용 조사")
        rows = self.execute(p, [[row("외식업 서빙로봇 도입 구입 비용 100만원")],
                                [row("외식업 서빙로봇 월 렌탈료 10만원","b")]])
        self.assertEqual(len(rows),2)
        self.assertIn("월 임대료", self.calls[1])

    def test_premium_rejects_generic_offers(self):
        with self.assertRaises(search.SearchUnavailable):
            self.execute(plan("순대국 고급화 전략"), [[row("일반 순대국 1만원")]]*2)

    def test_no_false_reference_when_denied(self):
        result = dict(status="ok",public_evidence=[search.public_source(row("실제 비용 자료"))])
        for answer in ("관련 자료가 없습니다.", "근거를 확인하지 못했습니다.", ""):
            self.assertIsNone(search.grounded_answer(result, answer)[1])

    def test_no_transport_on_private_or_missing_target(self):
        for m in ("직원 이름을 조사해줘","XYZ 설비", "미확인역 인근 식당","반경 500m 커피 가격"):
            with self.assertRaises(search.SearchUnavailable):
                self.execute(plan(m), [])
            self.assertFalse(self.calls)

    def test_errors_and_budget(self):
        p = plan("PEF 도입 사례 비용")
        for status, reason in [(401,"authentication"),(429,"plan_limit"),(503,"provider_error")]:
            with self.assertRaises(search.SearchUnavailable) as exc:
                self.execute(p,[status])
            self.assertEqual(exc.exception.category,reason)
            self.assertEqual(len(self.calls),1)
        for limit, remaining, expected in [(3,1,0),(0,45,0),(1,45,1),(3,45,2)]:
            with self.assertRaises(search.SearchUnavailable):
                self.execute(p,[[],[]],limit,remaining)
            self.assertEqual(len(self.calls),expected)

    def test_total_budget_and_query_uniqueness(self):
        with self.assertRaises(search.SearchUnavailable):
            self.execute(plan("PEF 도입 사례 비용"), [[row(t)] for t in ("일반","외식","기타")],10)
        self.assertEqual(len(set(self.calls)),3)

    def test_cache_isolated_and_rechecked(self):
        with patch.object(search, "_cache", search.OrderedDict()), patch.object(
                search.auth,"connection"), patch.object(search,"authorize") as auth, patch.object(
                search,"fetch_public_sources",return_value=[search.public_source(row("2025년 10월 원두 생산량"))]) as fetch:
            with loop.scope("first"):
                for account,store in [(1,1),(1,1),(1,2),(2,1)]:
                    self.assertEqual(search.search(account,store,TOPIC,plan("원두 생산량"))["status"],"ok")
                self.assertEqual(fetch.call_count,3)
                self.assertNotEqual(search.search(1,1,TOPIC,plan("2024년 원두 생산량"))["status"],"ok")
            with loop.scope("second"):
                search.search(1,1,TOPIC,plan("원두 생산량"))
                self.assertEqual(fetch.call_count,5)
                self.assertEqual(auth.call_count,6)

    def test_compounds_and_unseen_subjects_without_supplied_answers(self):
        # Neither model entities nor reference search results supplied.
        subjects = """소비자물가지수 소비동향 기준금리 식재료가격 수원시청역 배달플랫폼수수료 무인주문기
        서빙로봇 냉장설비 친환경포장재 다회용기세척 제과점발효기 원두시장 관광객수요 음식물폐기물
        멤버십 고령자결제 공유주방 해외외식업 생산자물가지수
        냉동보관 단열효율 제빵자동화 용기회수 야간물류 전력소모량 관광숙박 가스사용량 식품건조 생산설비""".split()
        for subject in subjects:
            for message in (f"{subject} 조사",f"{subject}에 대해 인터넷에서 찾아봐"):
                with self.subTest(message=message):
                    self.assertIn(subject,query(plan(message)) or "")

    def test_shared_location_is_retained_for_each_comparison(self):
        p = evidence.build("서울 커피 피자 비교", [], ["서울"], "general", False, (), search.CONCEPTS,
                           comparisons=["커피","피자"])
        rows = self.execute(p, [[row("서울 커피"),row("부산 피자","other")],[row("서울 피자","local")]])
        self.assertEqual(len(rows), 2)
        self.assertIn("서울", self.calls[1])
        self.assertIn("피자", self.calls[1])
        self.assertNotIn("커피", self.calls[1])

    def test_decision_partial_market_keeps_internal_segments(self):
        from eatlog_api.domains.ai import business_decision as b
        for dimension in ("hour","weekday"):
            option = dict(action="비교",benefit_hypothesis="절감",cost_or_risk="부담",
                          measure="주문",stop_condition="비용 초과")
            p = b.DecisionPlan(goal="운영",proposal="수요 분석",pos_dimension=dimension,
                               alternatives=[option],requires_research=True)
            decision = b.Decision(p, "운영 검토", [])
            name, args = next(decision.menu_reads(search.RESEARCH_READS))
            self.assertEqual(args["dimension"], dimension)
            observed = [{"bucket":1, "item_amount":"12500", "units":"2"}]
            decision.observe(name, dict(status="ok",dimension=dimension,segments=observed))
            decision.observe(search.TOOL, dict(status="unavailable"))
            self.assertIn(search.TOOL, decision.evaluate()["missing_data"])
            decision.observe(search.TOOL, dict(status="ok",public_evidence=[search.public_source(row("사례"))],
                                               missing_tasks=["monthly"]))
            result = decision.evaluate()
            self.assertEqual(result["verified_facts"]["aggregates"][name]["segments"],observed)
            self.assertIn("external:monthly",result["missing_data"])
            self.assertEqual(len(result["economic_analysis"]),8)
            self.assertFalse(list(decision.menu_reads(search.RESEARCH_READS)))

    def test_report_uses_only_the_cited_subset(self):
        from eatlog_api.domains.ai import conversation_reports
        sources = [search.public_source(row("전력 사용량 조사",name)) for name in ("one","two")]
        result = dict(status="ok",public_evidence=sources)
        answer, view = search.grounded_answer(result,"전력 사용량 조사 https://data.go.kr/one")
        self.assertEqual(len(view["data"]),1)
        material = conversation_reports.evidence([dict(role="assistant",content=answer,read_views=[view],
                                                       created_at="2026-12-14T10:00:00+09:00")])
        self.assertEqual([s["url"] for s in material["sources"]],[sources[0]["url"]])

    def test_spaced_subjects_do_not_collapse_to_a_generic_suffix(self):
        for text, subject in [("설비 전력 소모량 비교", "전력소모량"), ("가스 사용량 감축 실적", "가스사용량"),
                              ("제빵 자동화가 생산성에 미치는 영향", "제빵자동화")]:
            p = plan(text)
            self.assertIn(subject, "".join(p.must))
            self.assertIn(subject, query(p).replace(" ", ""))
            self.assertNotEqual(evidence.assess(p, search.public_source(row(p.must[-1])),date.today())[0],"직접 근거")

    def test_opt_out_and_internal(self):
        self.assertFalse(search.allows_optional_research("외부 검색 없이 매장 데이터만"))
        self.assertIsNone(search.research_topic("오늘 매출 얼마야?"))
        self.assertIn("store_pos_segments", search.RESEARCH_READS)
