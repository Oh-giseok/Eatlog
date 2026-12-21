"""Exercise merchant production defaults. Only the HTTP boundary and database are mocked."""
from datetime import date
import json
import os
from unittest.mock import MagicMock, patch
import unittest
from uuid import uuid4

import httpx

from merchant_planner import openai_areas
from eatlog_api.domains.ai import agent, business_decision, external_search as search, harness
from eatlog_api.domains.ai import research_loop


def candidate(text, key="source"):
    return dict(title="자료", content=text, url="https://data.go.kr/" + key)


@patch.dict(os.environ, OPENAI_API_KEY="fixture", TAVILY_API_KEY="fixture", KAKAO_REST_API_KEY="")
class MerchantResearchActivation(unittest.TestCase):
    def chat(self, message, params, responses, *, mode="auto", decision=False, text=None):
        queries, models, reads = [], [], []
        client = httpx.Client
        dispatch = harness.dispatch
        db = MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value = None

        def call(name, *args, **kwargs):
            reads.append(name)
            if name == "store_pos_segments":
                return dict(status="ok", period="test", dimension="hour", basis="주문항목",
                            segments=[dict(bucket=1, item_amount="12345", units="3", orders=2)])
            return dispatch(name, *args, **kwargs)

        def provider(req):
            body = json.loads(req.content)
            if req.url.host == "api.tavily.com":
                self.assertEqual(body["search_depth"], "basic")
                self.assertNotIn("12345", body["query"])
                self.assertNotIn(body["query"], queries)
                queries.append(body["query"])
                rows = responses[len(queries)-1]
                if isinstance(rows, int):
                    return httpx.Response(rows)
                return httpx.Response(200, json={"results":rows})
            self.assertEqual(req.url.host, "api.openai.com")
            models.append(body)
            if decision and len(models)==1:
                option = dict(action="시범 도입",benefit_hypothesis="절감",cost_or_risk="부담",
                              measure="주문",stop_condition="비용 초과")
                args = dict(goal="운영",proposal="수요 분석",pos_dimension="hour",
                            alternatives=[option],requires_research=True)
                item = dict(type="function_call",name=business_decision.TOOL,
                            arguments=json.dumps(args),call_id="decision")
            elif len(models)==1+int(decision):
                self.assertIn(search.TOOL,[t["name"] for t in body["tools"]])
                item = dict(type="function_call",name=search.TOOL,arguments=json.dumps(params),call_id="public")
            else:
                answer = text or "관련 자료가 없습니다."
                item = dict(type="message",content=[dict(type="output_text",text=answer)])
            return httpx.Response(200,json={"status":"completed","output":[item]})

        with patch.object(agent.auth,"connection",return_value=db), patch.object(search,"authorize") as auth, \
             patch.object(harness,"dispatch",side_effect=call), \
             patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(provider))):
            result = agent.respond(message, [], "merchant", uuid4(), uuid4(), answer_mode=mode)
        self.final_instructions = models[-1]["instructions"]
        auth.assert_called_once()
        self.assertEqual(reads.count(search.TOOL), 1)
        self.assertEqual(len(models), 2+int(decision))
        self.assertTrue(result["answer"])
        self.assertLessEqual(len(queries), 3)
        return result, queries, models[-1]["input"]

    @openai_areas("decision")
    def test_seven_modes_three_attempts_and_single_synthesis(self):
        for mode in ("auto", *agent.MODE_SETTINGS):
            with self.subTest(mode=mode):
                result, queries, inputs = self.chat(
                    "우리 매장 시간대별 주문과 외식 수요를 비교해서 운영 전략을 검토해 줘",
                    dict(required_entities=["외식","수요"]),
                    [[candidate("유료광고 외식 수요", "ad")], [candidate("지원 공고","irrelevant")],
                     [candidate("외식 수요 조사 결과")]], decision=True, mode=mode,
                    text="외식 수요 조사 결과 https://data.go.kr/source")
                self.assertEqual(len(queries),3)
                self.assertIn("12345",str(inputs))
                self.assertIn("economic_analysis",str(inputs))
                self.assertIn("https://data.go.kr/source",str(inputs))
                refs = [v for v in result["read_views"] if v["kind"]=="external_references"]
                self.assertEqual([s["url"] for s in refs[0]["data"]],["https://data.go.kr/source"])

    @openai_areas("decision")
    def test_success_and_two_attempt_cap_on_simple_topics(self):
        for subject in ("단열효율","냉동보관","제빵자동화","야간물류","식품건조"):
            with self.subTest(subject=subject):
                m = subject+" 인터넷 조사 부탁해"
                good = [candidate(subject+" 운영 자료")]
                for replies in ([good], [[],good], [[],[candidate("다른 분야")]]):
                    result, queries, _ = self.chat(m, dict(required_entities=[subject]),replies,
                                        text=subject+" 운영 자료 https://data.go.kr/source")
                    self.assertEqual(len(queries),len(replies))
                    self.assertTrue(all(subject in q for q in queries))
                    self.assertEqual(bool(result["read_views"]),replies[-1]==good)

    @openai_areas("decision")
    def test_region_requires_matching_location_and_unit(self):
        month = date.today().strftime("%Y년 %m월 ")
        result, queries, _ = self.chat("수원시청역 주변 순대국 가격을 검색해 줘",
            dict(purpose="offer",required_entities=["수원시청역","순대국"]),
            [[candidate(month+"다른역 예시점 순대국 기본 10000원","a")],
             [candidate(month+"수원시청역 예시점 순대국 가격 10000원","b")],
             [candidate(month+"수원시청역 예시점 순대국 기본 10000원")]],
            text="직접 경쟁 매장입니다. https://data.go.kr/source")
        self.assertEqual(len(queries),3)
        self.assertTrue(all("수원시청역" in q for q in queries))
        self.assertNotIn("직접 경쟁",result["answer"])
        self.assertIn("거리",result["answer"])
        self.assertFalse(result["read_views"])

    @openai_areas("decision")
    def test_official_stats_researches_only_missing_metric(self):
        month = date.today().strftime("%Y년 %m월 ")
        result, queries, _ = self.chat("소비자심리지수와 외식물가 상승률 공식 통계 조사",
            dict(purpose="statistics",concepts=["소비자심리지수","외식물가 상승률"]),
            [[candidate(month+"소비자심리지수 101.2","ccsi")],
             [candidate(month+"외식물가상승률 전년동월대비 5","invalid")],
             [candidate(month+"외식물가상승률 전년동월대비 3.1%")]],
            text="외식물가상승률 전년동월대비 3.1% https://data.go.kr/source")
        self.assertEqual(len(queries),3)
        self.assertNotIn("소비자심리지수",queries[1]+queries[2])
        self.assertEqual(len(result["read_views"][-1]["data"]),1)

    @openai_areas("decision")
    def test_equipment_and_rental(self):
        for message, subject, first, last in [
            ("PEF 도입 사례 비용 조사","PEF","PEF 설치","PEF 비용 100만원"),
            ("냉장설비 도입 사례 및 비용 검색","냉장설비","냉장설비 설치","냉장설비 비용 100만원"),
            ("서빙로봇 도입 사례와 월 렌탈 비용을 인건비와 비교해 줘","서빙로봇","서빙로봇 설치","서빙로봇 월 렌탈료 10만원"),
        ]:
            with self.subTest(subject=subject):
                result, queries, inputs = self.chat(message,dict(required_entities=[subject]),
                    [[candidate(first,"case")],[candidate(last)]],text=last+" https://data.go.kr/source")
                self.assertEqual(len(queries),2)
                self.assertIn("https://data.go.kr/case",str(inputs))
                self.assertNotIn("https://data.go.kr/case",result["answer"])

    @openai_areas("decision")
    def test_service_error_does_not_spend_remaining_budget(self):
        result, queries, _ = self.chat("PEF 도입 사례 비용 조사",dict(required_entities=["PEF"]),[429])
        self.assertEqual(len(queries),1)
        self.assertIn("한도",result["answer"])
        self.assertFalse(result["read_views"])

    @openai_areas("decision")
    def test_same_url_better_excerpt_and_repeated_document(self):
        prompt = "냉동보관 비용을 조사해 줘"
        params = dict(required_entities=["냉동보관"])
        good = candidate("냉동보관 비용 15000원")
        result, queries, _ = self.chat(prompt, params, [[candidate("냉동보관")], [good]],
                                       text="냉동보관 비용 15000원 https://data.go.kr/source")
        self.assertEqual(len(queries), 2)
        self.assertEqual(result["read_views"][-1]["data"][0]["excerpt"],good["content"])
        bad = [candidate("관련 없는 자료")]
        result, queries, _ = self.chat("냉동보관 도입 사례와 비용을 비교해 줘",params,[bad,bad])
        self.assertEqual(len(queries),2)
        self.assertFalse(result["read_views"])

    def test_shared_deadline_reserves_synthesis_time(self):
        from time import monotonic
        from eatlog_api.domains.ai import public_provider
        with research_loop.scope(deadline=monotonic()+12) as run, patch.object(httpx.Client,"post") as post:
            with self.assertRaises(search.SearchUnavailable) as error:
                public_provider.request("공개 자료",run=run)
            self.assertEqual(error.exception.category,"budget")
            post.assert_not_called()

    def test_customer_has_no_external_research(self):
        self.assertNotIn(search.TOOL,harness.registry("customer",research=True))
        with research_loop.scope() as run:
            self.assertEqual(run.limit,3)
