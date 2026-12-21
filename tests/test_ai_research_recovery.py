"""Merchant public investigation: real validators, stub model and HTTP transport."""
import os
import unittest
from unittest.mock import patch

from merchant_planner import openai_areas
import test_ai_research_activation as activation
from eatlog_api.domains.ai import harness, market_comparison, research_evidence as ev
from eatlog_api.domains.ai import external_search as search


def plan(message, fields, purpose="offer"):
    request = harness.PublicResearchRequest(purpose=purpose,required_entities=fields)
    return ev.plan_request(message,request,search.public_terms(message),search.CONCEPTS)


@patch.dict(os.environ, OPENAI_API_KEY="fixture", TAVILY_API_KEY="fixture", KAKAO_REST_API_KEY="")
class Recovery(unittest.TestCase):
    def test_only_reverified_public_menu_continues(self):
        from types import SimpleNamespace
        state=SimpleNamespace(plan=SimpleNamespace(menu_name="라떼",price_question="lower"),
            observations={"store_menu_settings":{"menus":[dict(name="라떼",is_active=True)]}})
        history=[dict(role="user",content="라떼 가격 검토"),dict(role="assistant",
            _slots=dict(decision=dict(menu_name="라떼",price_question="raise")))]
        def subject(msg):
            return market_comparison.offer_context(msg,state,history,search.CONCEPTS)
        self.assertEqual(subject("낮출까?"),"라떼 낮출까?")
        self.assertFalse(subject("직원 연락처 010-1234-5678").startswith("라떼"))
        history[0]["content"]="다른 상품 검토"
        self.assertEqual(subject("낮출까?"),"낮출까?")
        history[0]["content"]="라떼 가격 검토"
        state.observations.clear()
        self.assertEqual(subject("낮출까?"),"낮출까?")

    @openai_areas("decision")
    def test_model_descriptions_are_not_queries(self):
        cases = [
            ("순대국을 20만원으로 올리면 수익이 더 좋아지지 않을까?", "offer",
             ["대한민국 순대국 식당 공개 판매 가격 사례"], "순대국"),
            ("서빙로봇을 렌탈하는 게 직원 한 명을 추가로 채용하는 것보다 경제적일까?", "offer",
             ["대한민국 서빙로봇 렌탈 월 요금","대한민국 서빙로봇 설치비·약정·유지보수 조건",
              "대한민국 2026년 최저임금","대한민국 직원 사용자 부담 인건비"], "서빙로봇"),
            ("AI 음식물 감량기를 도입하면 경제적으로 이득일까?", "general",
             ["대한민국 음식점용 AI 음식물 감량기 도입 비용 및 운영 사례","음식점 음식물류 폐기물 처리비 절감 근거",
              "음식물 감량기 지원사업"], "감량기"),
            ("라떼 가격을 조정할까?", "offer",["대한민국 라떼 식당 공개 판매 가격 사례"],"라떼"),
            ("냉동 설비를 임대할까?", "offer",["국내 냉동 설비 임대 월 요금"],"냉동"),
        ]
        for message,purpose,fields,subject in cases:
            with self.subTest(message=message):
                result,queries,_=activation.MerchantResearchActivation().chat(
                    message,dict(purpose=purpose,required_entities=fields),[[],[],[]])
                self.assertTrue(queries,result["answer"])
                for q in queries:
                    self.assertIn(subject,q)
                    self.assertNotRegex(q,"최저임금|직원|지원사업|20만원|처리비")
                if "렌탈" in message:
                    self.assertIn("월 임대료",queries[0])

    @openai_areas("decision")
    def test_both_series_are_required(self):
        p=plan("최근 소비자심리지수와 외식 물가를 고려하면 가격을 올릴까?",
            ["최근 소비자심리지수","최근 외식 물가 상승률"],"statistics")
        self.assertFalse(p.blocked)
        self.assertEqual(set(p.metrics),{"소비자심리지수","외식물가상승률"})
        _,queries,_=activation.MerchantResearchActivation().chat(
            "최근 소비자심리지수와 외식 물가를 고려하면 가격을 올릴까?",
            dict(purpose="statistics",required_entities=["최근 소비자심리지수","최근 외식 물가 상승률"]),
            [[],[],[]])
        self.assertEqual(len(queries),3)
        self.assertTrue(any("외식물가상승률" in q for q in queries[1:]))

    def test_private_and_unknown_scope_not_rebuilt(self):
        for field in ["비공개회사 라떼 판매 가격","010-0000-1234 라떼 가격","강변미등록역 라떼 가격",
                      "다른상품 가격","민수@example.com 라떼 가격"]:
            self.assertTrue(plan("라떼 가격을 조사해줘",[field]).blocked,field)
        self.assertTrue(plan("라떼 가격을 조사해줘",["라떼","미확인상호"]).blocked)

    @openai_areas("decision")
    def test_local_offer_resolves_profile_before_http(self):
        dispatch=harness.dispatch
        profiles=[]
        def read(name,*args,**kwargs):
            if name==market_comparison.PROFILE:
                profiles.append(name)
                return dict(status="ok",store=dict(is_published=True,address="경기도 수원시 비밀거리 123"))
            return dispatch(name,*args,**kwargs)
        with patch.object(harness,"dispatch",side_effect=read):
            result,queries,_=activation.MerchantResearchActivation().chat(
                "주변 경쟁 매장 순대국 가격과 우리 매장 가격 비교해 줘.",
                dict(purpose="offer",required_entities=["순대국"]),[[],[],[]])
        self.assertEqual(len(profiles),1)
        self.assertTrue(queries)
        for q in queries:
            self.assertIn("수원",q)
            self.assertNotRegex(q,"비밀거리|123|비용")
        self.assertNotIn("회수 기간",result["answer"])

    def test_empty_search_keeps_actionable_checks_without_unverified_statistics(self):
        for cause in ("empty","no_official","timeout"):
            result=search.unavailable_answer({"cause":cause},
                "외식 물가가 5% 상승했습니다. 원가 부담과 고객의 가격 수용성을 함께 봐야 합니다.",False)
            self.assertIn("원가 부담",result)
            self.assertNotIn("5%",result)

    def test_preserve_only_independent_steps(self):
        text="전국 가격이 35% 올랐습니다. 출처 https://example.org/1 원가를 확인하세요. 폐기량과 처리 비용을 기록하세요."
        result=search.unavailable_answer({"cause":"missing_public_subject"},text,False)
        self.assertIn("폐기량",result)
        self.assertNotRegex(result,"35|example")
        views=[dict(kind="store_menu_settings",menus=[dict(name="제품",price=4100)])]
        result=search.unavailable_answer({"cause":"insufficient"},
            "등록된 제품 가격은 4,100원입니다. 이 가격이 실제 판매가와 같은지는 별도 확인이 필요하며, 경쟁점 가격은 9만원입니다.",True,views)
        self.assertIn("4,100원",result)
        self.assertNotRegex(result,"필요하며|9만원")
