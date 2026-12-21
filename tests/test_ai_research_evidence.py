"""Offline merchant research and decision contracts. No live API keys needed."""
import json
import os
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from merchant_planner import openai_areas, shadow_shortlist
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

    def test_local_offer_accepts_particles_districts_and_directory_titles(self):
        # V109(2026-12-18, #4): 실제 Tavily 결과에서 탈락하던 형식을 가상 가게 이름으로 재현한다.
        from dataclasses import replace
        from eatlog_api.domains.ai import market_comparison as m
        base=plan("용인 순대국 가격 비용 조사",["순대국","용인"],purpose="offer")
        self.assertNotIn("cost",base.requirements)   # 메뉴 가격 비교에는 '비용' 조건을 붙이지 않는다.
        p=replace(base,area="용인",local=True,must=tuple(dict.fromkeys((*base.must,"용인"))))
        posted=dict(published_date="2026-11-20")
        # 지명 뒤 조사('용인에')와 구 이름만 적힌 글('처인구')도 같은 시로 본다.
        self.assertTrue(r.area_found("용인","용인에 가면 가볼 곳"))
        self.assertTrue(r.area_found("용인","처인구 가상순대 순대국 9,000원"))
        self.assertTrue(r.area_found("용인","용인시 기흥구"))
        self.assertFalse(r.area_found("용인","수원 영통구 순대국"))
        self.assertFalse(r.area_found("광주","경기광주 순대국"))
        # 월 뒤에 한글이 바로 붙은 기준월도 읽고, 뒤에 숫자가 이어지면 월로 보지 않는다.
        self.assertEqual(r.reference_periods("순대국밥11,000원(2026.11메뉴판기준)"),[(2026,11)])
        self.assertEqual(r.reference_periods("2026-1000원"),[])
        # 맛집 정보 사이트 프로필 제목 맨 앞의 가게 이름을 판매처로 인정한다.
        listed=dict(title="가상순대 - 용인시 처인구 순대국밥 - 블루리본 서베이",url="https://www.bluer.co.kr/restaurants/1",
                    excerpt="가상순대 순대국 11,000원 2026년 11월 메뉴",**posted)
        self.assertEqual(r.directory_seller(listed),"가상순대")
        self.assertEqual(r.assess(p,listed,TODAY)[0],"직접 근거")
        # 블로그 제목의 맨 앞 단어는 가게 이름으로 보지 않는다.
        blog=dict(listed,url="https://blog.example.com/1")
        self.assertIsNone(r.directory_seller(blog))
        self.assertNotEqual(r.assess(p,blog,TODAY)[0],"직접 근거")
        rows=m.quotes([listed],"용인","순대국",TODAY)
        self.assertEqual([(row["seller"],row["price"]) for row in rows],[("가상순대",11000)])
        # 다이닝코드 매장 ID(rid)는 공개 식별자라 링크를 유지하고, 다른 사이트의 같은 이름 파라미터는 버린다.
        kept=e.public_source(dict(url="https://www.diningcode.com/profile.php?rid=AbC123xyZ9",title="가상순대 - 용인",content="순대국 11,000원"))
        self.assertNotIn("link_available",kept)
        self.assertIn("rid=AbC123xyZ9",kept["url"])
        dropped=e.public_source(dict(url="https://example.com/p?rid=AbC123xyZ9",title="가상",content="순대국 11,000원"))
        self.assertIs(dropped["link_available"],False)

    def test_price_fallback_allows_server_area_only(self):
        # 2026-12-18 앱 확인: 모델이 매장 지역(용인)을 필수 대상에 넣으면 메뉴 일반어 검색까지 막혔다.
        from eatlog_api.domains.ai import market_comparison as m
        msg="우리 한방순대국 가격 주변 시세랑 비교해줘"
        self.assertTrue(m._attested(["한방순대국","용인"],msg,"용인"))
        self.assertTrue(m._attested(["용인시 한방순대국"],msg,"용인"))
        self.assertFalse(m._attested(["수원 한방순대국"],msg,"용인"))   # 서버 지역이 아닌 지명은 막는다.
        self.assertFalse(m._attested(["순대국밥"],msg,"용인"))          # 질문에 없는 메뉴는 막는다.
        self.assertFalse(m._attested(["용인"],msg))                     # 서버 지역이 없으면 그대로 막는다.
        # 모델이 지역을 붙여 보내도(용인 한방순대국) 메뉴 일반어 경로로 같은 계획이 나온다.
        from eatlog_api.domains.ai import harness
        def scoped(fields):
            req=harness.PublicResearchRequest(purpose="offer",required_entities=fields,concepts=["순대국","가격"])
            return m.scoped_offer(msg,req,e.public_terms(msg),e.CONCEPTS,{"area":"용인"},"한방순대국")
        for fields in (["한방순대국"],["용인 한방순대국"],["한방순대국","용인"],["용인시 한방순대국 가격"]):
            plan_=scoped(fields)
            self.assertFalse(plan_.blocked,fields)
            self.assertEqual((set(plan_.must),plan_.area,plan_.category_basis),({"순대국","용인"},"용인","순대국"))
        self.assertTrue(scoped(["수원 한방순대국"]).blocked)   # 서버 지역이 아닌 지명은 계속 막는다.
        # 후속 질문처럼 판단 대상 메뉴가 없어도, 가격 단어가 둘인 문장에서 메뉴를 찾는다.
        self.assertEqual(m._price_subject(msg,None,e.CONCEPTS),"한방순대국")
        self.assertEqual(m._price_subject("홍수 파스타 가격이 적당한지 주변이랑 비교해줘",None,e.CONCEPTS),"홍수 파스타")
        self.assertIsNone(m._price_subject("순대국 가격이랑 파스타 시세 비교해줘",None,e.CONCEPTS))   # 메뉴가 둘이면 고르지 않는다.
        self.assertIsNone(m._price_subject("가격 시세 알려줘",None,e.CONCEPTS))
        # 판단 대상 메뉴가 없어도 메뉴가 하나면 매장 지역을 붙인다(다른 지역 자료 혼입 방지).
        req=harness.PublicResearchRequest(purpose="offer",required_entities=["순대국"],concepts=["가격"])
        follow=m.scoped_offer(msg,req,e.public_terms(msg),e.CONCEPTS,{"area":"용인"},None)
        self.assertEqual((set(follow.must),follow.area),({"순대국","용인"},"용인"))

    def test_undated_menu_price_is_reference_only(self):
        # 2026-12-18 결정: 날짜 없는 글은 '날짜 미확인 참고 가격'으로만 표시하고 인용·시세 계산에는 쓰지 않는다.
        from dataclasses import replace
        from eatlog_api.domains.ai import market_comparison as m
        base=plan("용인 순대국 가격 조사",["순대국","용인"],purpose="offer")
        p=replace(base,area="용인",local=True,must=tuple(dict.fromkeys((*base.must,"용인"))))
        undated=dict(title="가상순대 - 용인시 처인구 순대국밥 - 블루리본 서베이",url="https://www.bluer.co.kr/restaurants/2",
                     excerpt="가상순대 순대국 11,000원 대표 메뉴")
        self.assertNotEqual(r.assess(p,undated,TODAY)[0],"직접 근거")
        self.assertTrue(r.undated_reference(p,undated,TODAY))
        self.assertEqual(m.quotes([undated],"용인","순대국",TODAY),[])
        # 제목과 발췌에 같은 가격이 반복돼도 판매 단위를 읽는다(서로 다른 가격이 여럿이면 거절).
        repeated=dict(title="처인구 가상식당/순대국밥/7000원",url="https://www.facebook.com/example/posts/1",
                      excerpt="처인구 가상식당/순대국밥/7000원 밑반찬이 맛있다")
        self.assertTrue(r.undated_reference(p,repeated,TODAY))
        self.assertFalse(r.undated_reference(p,dict(repeated,excerpt="순대국밥 7000원이었는데 8000원으로 올랐다"),TODAY))
        # 날짜가 있지만 오래된 글, 다른 지역, 판매처 없는 블로그 글은 참고 가격에도 넣지 않는다.
        self.assertFalse(r.undated_reference(p,dict(undated,excerpt="가상순대 순대국 11,000원 2025년 3월"),TODAY))
        self.assertFalse(r.undated_reference(p,dict(undated,published_date="2025-01-02"),TODAY))
        self.assertFalse(r.undated_reference(p,dict(undated,title="가상순대 - 수원시 순대국밥 - 블루리본 서베이"),TODAY))
        self.assertFalse(r.undated_reference(p,dict(undated,url="https://blog.example.com/2",title="용인 순대국 후기"),TODAY))
        # 서버가 붙이는 참고 가격 단락. 검색 결과(모델 입력)에는 넣지 않는다.
        text=e.undated_reference_lines([undated])
        self.assertIn("날짜 미확인 참고 가격",text)
        self.assertIn("11,000원",text)
        self.assertEqual(e.undated_reference_lines([]),"")
        self.assertEqual(e.undated_reference_lines([dict(undated,excerpt="가격 정보 없음")]),"")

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

    @openai_areas("research")
    def test_search_obligation_survives_decision(self):
        self.check_decision("PEF를 도입할까? 인터넷에서 실제 도입 사례와 비용을 조사해 줘.",False)

    @openai_areas("decision")
    def test_semantic_obligation_without_explicit_phrase(self):
        self.check_decision("PEF 도입 판단에 업계 도입 근거도 고려해 줘.",True)

    @shadow_shortlist
    def test_internal_evidence_phrase_cannot_force_network(self):
        self.check_decision("장비 도입을 검토하고 기록된 주문 근거를 포함해 줘.",False, decline=True)

    def check_decision(self,message,semantic,decline=False):
        seen=[]
        def respond(request):
            payload=json.loads(request.content)
            seen.append(payload)
            if len(seen)==1:
                args=dict(goal="효율",proposal="생산 설비",alternatives=[option()],requires_research=semantic)
                item=dict(type="function_call",name=b.TOOL,arguments=json.dumps(args),call_id="dec")
            elif len(seen)==2:
                self.assertEqual([t["name"] for t in payload["tools"]],[e.TOOL])
                if semantic:
                    self.assertEqual(payload["tool_choice"],"auto"); self.assertIn(e.TOOL, {t["name"] for t in payload["tools"]})
                else:
                    self.assertEqual(payload["tool_choice"],"auto")
                item=(dict(type="message",content=[dict(type="output_text",text="SKIP")]) if decline else
                      dict(type="function_call",name=e.TOOL,arguments=json.dumps(dict(concepts=["설비","비용"])),call_id="pub"))
            else:
                item=dict(type="message",content=[dict(type="output_text",text="견적은 확인하지 못했습니다.")])
            return httpx.Response(200,json={"status":"completed","output":[item]})
        db=MagicMock()
        db.__enter__.return_value.execute.return_value.fetchone.return_value=None
        client=httpx.Client
        with patch.dict(os.environ,OPENAI_API_KEY="fixture"), patch.object(agent.auth,"connection",return_value=db), patch.object(agent.httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(respond))), patch.object(e,"search",return_value={"status":"unavailable","cause":"empty"}) as search:
            result=agent.respond(message,[],"merchant",uuid4(),uuid4())
        self.assertEqual(len(seen),3)
        if decline:
            search.assert_not_called()
            self.assertEqual(seen[-1]["tools"],[])
            self.assertNotIn("검색 결과가 없습니다",result["answer"])
            self.assertNotIn("SKIP",result["answer"])
            return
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
            self.assertEqual(result["action_plan"]["stop"],trial["stop_condition"])
            self.assertEqual(b.choice_view(result)["experiment"]["stop"],trial["stop_condition"])
            self.assertEqual(trial.get("trial_basis",{}).get("required_units"),minimum)
            if minimum:
                view=dict(kind=b.POS,data=[{}],scenario_menu="A",price_scenario=result["price_scenario"],
                          trial_scenarios=[trial["trial_basis"]])
                material=conversation_reports.evidence([dict(role="assistant",content="가격",created_at="2026-12-14T10:00:00+09:00",
                                                            read_views=json.loads(json.dumps([view],default=str)))])
                self.assertTrue(any(m["field"]=="trial:0:required_units" and Decimal(str(m["value"]))==minimum for m in material["metrics"]))
