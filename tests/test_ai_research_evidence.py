"""Offline merchant research and decision contracts. No live API keys needed."""
import json
import os
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from eatlog_api.domains.ai import agent, business_decision as b, conversation_reports
from eatlog_api.domains.ai import external_search as e, research_evidence as r


TODAY = date(2026,12,14)
URL = "https://data.go.kr/example"


def plan(text, concepts=(), required=(), purpose="general"):
    return r.build(text,concepts,required,purpose,False,e.public_terms(text),e.CONCEPTS)


def query(record):
    return record.query(e.PublicTopic.PUBLIC.value,e.PURPOSES,e.CONCEPTS,TODAY)


def source(text):
    return dict(title="공개 자료",url=URL,excerpt=text)


def option(**extra):
    return dict(action="소량 시험",benefit_hypothesis="수요 확인",cost_or_risk="이탈",
                measure="판매 수량",stop_condition="8개 이하 중단",**extra)


class PublicEvidenceTests(unittest.TestCase):
    def test_publishers_and_compounds(self):
        for word in ("한국은행","농림식품기술기획평가원","전력사용량","소비자심리지수","설비자동화","펄스전기장"):
            self.assertIn(word,query(plan(word,[word],[word])))

    def test_location_product_alias_and_date(self):
        p=plan("수원시청역 순대국 가격 조사",["순대국","전문점"])
        self.assertIn("수원시청역",query(p))
        self.assertNotIn("수원",query(p).split())
        body="2026년 11월 수원시청역 예시점 순댓국 보통 12000원"
        self.assertEqual(r.assess(p,source(body),TODAY)[0],"직접 근거")
        for token in ("수원시청역","순댓국","2026년 11월","12000원"):
            self.assertNotEqual(r.assess(p,source(body.replace(token,"")),TODAY)[0],"직접 근거")
        # 2026-12-17 결정: 국밥류는 단위가 없으면 1인분 가격으로 본다. 수량·다른 말이 끼면 인정하지 않는다.
        self.assertEqual(r.assess(p,source(body.replace("보통 ","")),TODAY)[0],"직접 근거")
        self.assertNotEqual(r.assess(p,source(body.replace("보통","2인")),TODAY)[0],"직접 근거")

    def test_offer_uses_post_date_and_six_month_window(self):
        # 2026-12-17 결정: 메뉴 가격 비교는 본문 기준월이 없으면 게시일을 쓰고 6개월 안의 자료를 인정한다.
        p=plan("수원시청역 순대국 가격 조사",["순대국","전문점"])
        body="수원시청역 예시점 순댓국 12000원"
        self.assertEqual(r.assess(p,dict(source(body),published_date="2026-09-20"),TODAY)[0],"직접 근거")
        self.assertNotEqual(r.assess(p,dict(source(body),published_date="2026-04-01"),TODAY)[0],"직접 근거")
        self.assertNotEqual(r.assess(p,source(body),TODAY)[0],"직접 근거")
        # 영어 날짜도 기준월로 읽는다.
        self.assertEqual(r.reference_periods("맛집 on November 26, 2026"),[(2026,11)])
        # 괄호 선택지는 허용하고, 다른 메뉴 문장이 끼면 인정하지 않는다.
        self.assertIsNotNone(r.product_price(p,"연탄순대국밥(기본/순대만/고기만):11,000원"))
        self.assertIsNone(r.product_price(p,"순댓국품절.샌드위치단품9000원"))
        self.assertIsNone(query(plan("가상비공개역 주변 식당",["식당"])))

    def test_identity_context_is_not_public_provenance(self):
        self.assertIsNone(query(plan("직원 이름이 서울인데 인터넷에서 조사",["서울"])))
        self.assertFalse(e.allows_optional_research("외부 검색 없이 매출만"))
        self.assertFalse(r.explicit("오늘 주문이 몇 건인가요?"))

    def test_unverified_entities_fail_closed(self):
        for token in ("고객가명","010-0000-0000","a@invalid.test","900000원","고객별내부메모","token-example","abcd-1234"):
            self.assertIsNone(query(plan("원두",[token,"원두"],[token])))
            self.assertNotIn(token,query(plan("원두",[token,"원두"])))

    def test_statistics_contract(self):
        p=plan("소비자심리지수와 외식 물가 상승률",["외식 물가 상승률","소비자심리지수","한국은행"],purpose="statistics")
        self.assertEqual(set(p.metrics),{"외식물가상승률","소비자심리지수"})
        row=source("2026년 11월 소비자심리지수 105.2")
        self.assertEqual(r.assess(p,row,TODAY)[1],("소비자심리지수",))
        self.assertEqual(r.assess(p,source("2026년 11월 외식 물가 상승률 전년동월대비 3.1%"),TODAY)[1],("외식물가상승률",))
        for body in ("외식 물가 상승률 3.1%","소비자심리지수 발표 외식 물가 4%","소비자심리지수"):
            self.assertFalse(r.assess(p,source("2026년 11월 "+body),TODAY)[1])
        self.assertFalse(r.assess(p,dict(row,url="https://data.go.kr.example.org"),TODAY)[1])
        self.assertFalse(r.claim_supported("2026년 9월 소비자심리지수 105.2",row["excerpt"]))
        self.assertFalse(r.claim_supported("소비자심리지수 99",row["excerpt"]+" 다른 지표 99"))

    def test_issuer_scope_and_no_region_downgrade(self):
        p=plan("한국은행 소비자심리지수",["소비자심리지수"])
        row=source("2026년 11월 소비자심리지수 102.3")
        self.assertNotEqual(r.assess(p,row,TODAY)[0],"직접 근거")
        self.assertEqual(r.assess(p,dict(row,url="https://www.bok.or.kr/"),TODAY)[0],"직접 근거")
        self.assertIsNone(query(plan("수원가상동 인근 커피 가격",["커피"])))

    def test_equipment_and_survey_requirements(self):
        p=plan("PEF 도입 사례 비용",["설비"])
        self.assertNotEqual(r.assess(p,source("PEF 기술 소개"),TODAY)[0],"직접 근거")
        self.assertEqual(r.assess(p,source("펄스전기장 도입 비용 500만원"),TODAY)[0],"직접 근거")
        p=plan("커피 소비자 설문",["커피"],purpose="study")
        self.assertNotEqual(r.assess(p,source("커피 설문"),TODAY)[0],"직접 근거")

    @patch.dict(os.environ,TAVILY_API_KEY="fixture")
    def test_single_attempt_and_reasons(self):
        p=plan("PEF 도입 비용 조사",["설비"])
        for failure in ("empty","insufficient","timeout","missing_public_subject"):
            calls=[]
            def send(request):
                calls.append(json.loads(request.content))
                if failure=="timeout":
                    raise httpx.ReadTimeout("offline")
                rows=[] if failure=="empty" else [dict(title="광고",content="설비 일반",url=URL)]
                return httpx.Response(200,json={"results":rows})
            with self.assertRaises(e.SearchUnavailable) as exc:
                e.fetch_public_sources(e.PublicTopic.PUBLIC,terms=plan("미확인",[],["미확인"]) if failure=="missing_public_subject" else p,
                                       transport=httpx.MockTransport(send))
            self.assertEqual(exc.exception.category,failure)
            self.assertEqual(len(calls),0 if failure=="missing_public_subject" else 1)
            if calls:
                self.assertEqual(calls[0]["search_depth"],"basic")

    @patch.dict(os.environ,TAVILY_API_KEY="fixture")
    def test_cache_scope(self):
        account,store=uuid4(),uuid4()
        with patch.object(e.auth,"connection"),patch.object(e,"authorize") as auth,patch.object(e,"fetch_public_sources",return_value=[source("전력사용량 생산량")]) as fetch:
            for who,term in [(account,"전력사용량"),(account,"전력사용량"),(account,"생산량"),(uuid4(),"생산량")]:
                out=e.search(who,store,e.PublicTopic.PUBLIC,plan(term,[term]))
                if auth.call_count==2:
                    self.assertTrue(out["cached"])
            self.assertEqual(fetch.call_count,3)
            self.assertEqual(auth.call_count,4)

    def test_freshness_and_partial_statistics(self):
        p=plan("최근 기대인플레이션율과 소비자심리지수",[])
        self.assertEqual(set(p.metrics),{"기대인플레이션율","소비자심리지수"})
        self.assertEqual(r.assess(p,source("2026년 11월 기대인플레이션율은 2.4%"),TODAY)[1],("기대인플레이션율",))
        self.assertFalse(r.assess(p,source("2024년 11월 기대인플레이션율은 2.4%"),TODAY)[1])
        self.assertIn("숙박업",query(plan("숙박업 에너지절약 연구",[])))
        self.assertIsNone(query(plan("XYZ 설비",[])))
        row=source("2026년 11월 기대인플레이션율 2.4%")
        result=dict(status="ok",missing_metrics=["소비자심리지수"],public_evidence=[row])
        text,_=e.grounded_answer(result,"소비자심리지수 100 "+URL+"\n기대인플레이션율 2.4% "+URL)
        self.assertNotIn("100",text)
        self.assertIn("2.4%",text)
        self.assertIn("미확인",text)

    def test_mixed_claims_keep_internal_only(self):
        views=[dict(kind=b.MENU,menus=[dict(name="메뉴",price=150000)]),
               dict(kind=b.POS,popular_menu=[dict(name="메뉴",quantity="12.000")])]
        mixed="메뉴 등록가는 15만원이며 주변 평균가는 2만원입니다. POS 판매 수량 12개입니다. 따라서 7.5배입니다. 경쟁사 가격 2만원 "+URL
        for text in (e.unavailable_answer({"cause":"timeout"},mixed,True,views),
                     e.grounded_answer({"status":"ok","public_evidence":[source("관련 없음")]},mixed,mixed=True,views=views)[0]):
            for term in ("12개","15만원"):
                self.assertIn(term,text)
            for term in ("7.5배","2만원",URL):
                self.assertNotIn(term,text)
        self.assertFalse(e.independent("POS 판매 수량 120개",views))

    def test_separate_web_claims_cannot_fall_back_to_unrelated_excerpts(self):
        result=dict(status="ok",public_evidence=[source("커피 판매 12건")])
        for unsupported in ("공개 자료를 확인했습니다.", "커피 판매 120건 "+URL):
            self.assertEqual(e.grounded_answer(result,unsupported,citations_only=True),("",None))
        supported="커피 판매 12건 "+URL
        text,view=e.grounded_answer(result,supported,citations_only=True)
        self.assertEqual(text,supported)
        self.assertEqual(view["scope"],"cited")

    def test_evidence_deduplication(self):
        row=source("커피 판매 12건")
        text,view=e.grounded_answer(dict(status="ok",public_evidence=[row,row]),"커피 판매 12건 "+URL)
        self.assertIn(URL,text)
        self.assertEqual(len(view["data"]),1)

    def test_search_obligation_survives_decision(self):
        self.check_decision("PEF를 도입할까? 인터넷에서 실제 도입 사례와 비용을 조사해 줘.",False)

    def test_semantic_obligation_without_explicit_phrase(self):
        self.check_decision("PEF 도입 판단에 업계 도입 근거도 고려해 줘.",True)

    def check_decision(self,message,semantic):
        seen=[]
        def respond(request):
            payload=json.loads(request.content)
            seen.append(payload)
            if len(seen)==1:
                args=dict(goal="효율",proposal="생산 설비",alternatives=[option()],requires_research=semantic)
                item=dict(type="function_call",name=b.TOOL,arguments=json.dumps(args),call_id="dec")
            elif len(seen)==2:
                self.assertEqual(payload["tool_choice"]["name"],e.TOOL)
                item=dict(type="function_call",name=e.TOOL,arguments=json.dumps(dict(concepts=["설비","비용"])),call_id="pub")
            else:
                item=dict(type="message",content=[dict(type="output_text",text="견적은 확인하지 못했습니다.")])
            return httpx.Response(200,json={"status":"completed","output":[item]})
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value=None
        client=httpx.Client
        with patch.dict(os.environ,OPENAI_API_KEY="fixture"), patch.object(agent.auth,"connection",return_value=db), patch.object(agent.httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(respond))), patch.object(e,"search",return_value={"status":"unavailable","cause":"empty"}) as search:
            result=agent.respond(message,[],"merchant",uuid4(),uuid4())
        self.assertEqual(len(seen),3)
        self.assertEqual(search.call_count,1)
        self.assertIn("PEF",query(search.call_args.args[-1]))
        self.assertIn("검색 결과가 없습니다",result["answer"])

    def test_trial_is_independent_and_reportable(self):
        for amount,minimum in [(16,12),(18,10),(20,9),(25,8),(30,6),(None,None)]:
            price=f"{amount}만원" if amount else None
            decision=b.Decision(b.DecisionPlan(goal="판매",proposal="조정",proposed_price="20만원",menu_name="A",
                alternatives=[option(trial_price=price)]),f"20만원 인상, 시험 {price}",[])
            decision.observe(b.MENU,dict(status="ok",menus=[dict(name="A",price=150000,is_active=True,currency="KRW")]))
            decision.observe(b.POS,dict(status="ok",popular_menu=[dict(name="A",quantity=12,currency="KRW")]))
            result=decision.evaluate()
            trial=result["alternatives_as_hypotheses"][0]
            self.assertEqual(trial["stop_condition"], "8개 이하 중단")
            self.assertNotIn("8개 이하", str(trial.get("trial_basis")))
            self.assertIsNone(result["action_plan"])
            b.resolve_choice(result,1,"소량 시험")
            self.assertEqual(result["review_conditions"],[result["action_plan"]["stop"]])
            self.assertEqual(trial.get("trial_basis",{}).get("required_units"),minimum)
            if minimum:
                view=dict(kind=b.POS,data=[{}],scenario_menu="A",price_scenario=result["price_scenario"],
                          trial_scenarios=[trial["trial_basis"]])
                material=conversation_reports.evidence([dict(role="assistant",content="가격",created_at="2026-12-14T10:00:00+09:00",
                                                            read_views=json.loads(json.dumps([view],default=str)))])
                self.assertTrue(any(m["field"]=="trial:0:required_units" and Decimal(str(m["value"]))==minimum for m in material["metrics"]))
