"""Synthetic, offline inspections at both serialized HTTP boundaries."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from eatlog_api.domains.ai import agent, conversation_reports, external_search as search
from eatlog_api.domains.ai import harness, public_provider as provider, research_loop
from eatlog_api.domains.ai.privacy import ModelBoundary


FAKES = ("김가상", "010-4444-5555", "person@example.invalid", "99887766", "hidden-invite",
         "private-pw", "sensitive-text", "private-id", "sk-abcdefghijklmnop")


@patch.dict(os.environ, OPENAI_API_KEY="offline-key", EATLOG_OPENAI_MODEL="gpt-6-luna",
            TAVILY_API_KEY="offline-key")
class ResearchPrivacy(unittest.TestCase):
    def setUp(self):
        from eatlog_api.domains.ai import contacts
        self.enterContext(contacts.scope(contacts.Contacts(names=["김가상"])))
        self.sent = []

    def inspect(self, req):
        self.assertEqual(req.url.scheme, "https")
        self.assertFalse(req.url.query)
        self.assertEqual(req.headers["authorization"], "Bearer offline-key")
        body = json.loads(req.content)
        wire = str(req.url) + json.dumps(body, ensure_ascii=False) + str(
            {k:v for k,v in req.headers.items() if k != "authorization"})
        for secret in (*FAKES, "offline-key"):
            self.assertNotIn(secret, wire)
        self.sent.append(body)
        return body

    def test_tavily_final_guard_rechecks_mutated_query_and_returned_urls(self):
        def receive(request):
            self.inspect(request)
            return httpx.Response(200, json={"results":[]})
        transport = httpx.MockTransport(receive)
        body = dict(query="원두 시장", search_depth="basic", max_results=5, include_answer=False,
                    include_raw_content=False, auto_parameters=False)
        with research_loop.scope() as run:
            for extra in ("김가상 고객", "010-4444-5555", "０１０-４４４４-５５５５", "가상대로 999",
                          "person@example.invalid", "인물_abcdef123456", str(uuid4()), "매출 99887766원"):
                with self.subTest(extra=extra), self.assertRaises(provider.SearchUnavailable):
                    provider._post("search", dict(body, query="원두 "+extra), run, transport, True)
            self.assertEqual((len(self.sent), run.calls, run.credits), (0, 0, 0))
            provider._post("search", body, run, transport, True)
            extract = dict(format="text", extract_depth="basic", include_usage=True)
            good = "https://data.go.kr/research/doc"
            run.public_links.add(good)
            for suffix in ("010-4444-5555", "invite/hidden-invite", "user%40x", str(uuid4()),
                           "x?email=person@example.invalid"):
                url = "https://data.go.kr/"+suffix
                run.public_links.add(url)
                with self.subTest(suffix=suffix), self.assertRaises(provider.SearchUnavailable):
                    provider._post("extract", dict(extract, urls=[good,url]), run, transport, True)
            self.assertEqual((len(self.sent), run.extracts, run.credits), (1, 0, 1))
            provider._post("extract", dict(extract, urls=[good]), run, transport, True)
            self.assertEqual([body, dict(extract, urls=[good])], self.sent)

    def test_measure_qualifiers_are_not_compound_identities(self):
        from eatlog_api.domains.ai import research_evidence as ev
        for msg, concepts, required, kind, subject in [
            ("한국은행 소비자심리지수 최신 발표일과 기준월을 검색해줘",
             ["소비자심리지수","최신 발표","발표일","기준월"],["한국은행 소비자심리지수"],"statistics","소비자심리지수"),
            ("서빙로봇 렌탈 비용을 검색해줘",["서빙로봇","렌탈"],["서빙로봇 렌탈 비용"],"offer","서빙로봇"),
            ("서빙로봇 월 렌탈료와 약정 기간을 조사",["서빙로봇","약정 기간"],["서빙로봇","약정 기간"],"offer","서빙로봇")]:
            plan=ev.build(msg,concepts,required,kind,True,(),search.CONCEPTS)
            self.assertFalse(plan.blocked)
            self.assertEqual(plan.metrics or plan.must,(subject,))
            if "약정" in msg:
                self.assertIn("contract",plan.requirements)
            if kind=="statistics":
                self.assertIn("한국은행",plan.publishers)
        private=ev.build("김가상 렌탈 비용",[],["김가상 렌탈 비용"],"offer",True,(),search.CONCEPTS)
        self.assertTrue(private.blocked)

    def test_location_and_equipment_requirements_survive_through_egress(self):
        from datetime import date
        from eatlog_api.domains.ai import research_evidence as ev
        today = date(2026,12,17)
        for field, expected in (("광교중앙역에서 커피", "광교중앙역"), ("수원시청역 인근 순대국", "수원시청역")):
            plan = ev.build(field+" 시세", [field],[field],"offer", True, (), search.CONCEPTS)
            query = plan.query("",search.PURPOSES,search.CONCEPTS,today)
            self.assertTrue(provider._public_query(query))
            self.assertIn(expected,query)
            self.assertIn(field.split()[-1],query)
            self.assertFalse(provider._public_query(query+" 김가상"))
        plan = ev.build("서빙로봇 구매비와 월 유지비, 약정 기간과 월 렌탈료 조사",
                        ["서빙로봇"],["서빙로봇"],"case",True,(),search.CONCEPTS)
        tasks = research_loop.tasks(plan)
        for key,term in (("monthly","약정 기간"),("cost","구매 비용"),("maintenance","유지비")):
            query = tasks[key].query("",search.PURPOSES,search.CONCEPTS,today)
            self.assertTrue(provider._public_query(query))
            self.assertIn(term,query)
        from test_ai_research_scopes import Scopes, row
        dispatcher = Scopes()
        docs = ["서빙로봇 구매 가격 150만원","서빙로봇 월 유지비 2만원","서빙로봇 월 임대료 5만원 약정 기간 36개월"]
        result = dispatcher.dispatch("서빙로봇 구매비와 월 유지비, 약정 기간과 월 렌탈료 조사",
            dict(purpose="case", required_entities=["서빙로봇"]),
            [[row(text,key)] for text,key in zip(docs,"abc",strict=True)])
        self.assertEqual(result["status"],"ok")
        self.assertFalse(result.get("missing_tasks"))
        self.assertEqual(len(dispatcher.queries),3)
        self.assertFalse(ev.claim_supported("약정 기간 24개월",docs[-1]))
        args = harness.PublicResearchRequest(required_entities=["별빛기술 냉장설비"],product_label="별빛기술")
        local = ev.plan_request('제품명 "별빛기술" 냉장설비 월 렌탈 비용',args,(),search.CONCEPTS)
        query = local.query("",search.PURPOSES,search.CONCEPTS,today)
        self.assertTrue(provider._public_query(query))
        self.assertIn("냉장설비", query)
        self.assertNotIn("별빛기술", query)
        self.assertTrue(local.product_digest)

    def test_direct_egress_refuses_unsafe_fields_before_charging(self):
        with research_loop.scope() as run:
            for depth in ("basic","advanced"):
                for value in (*FAKES, str(uuid4()), "postgresql://admin:pw@db/test",
                              "매출 99887766원", "직원 초대 토큰", "내부 예약 원문"):
                    with self.subTest(depth=depth, value=value), self.assertRaises(provider.SearchUnavailable):
                        provider.request("공개 자료 "+value, run=run, transport=httpx.MockTransport(self.inspect),
                                         selection=provider.Options(depth,10))
            with self.assertRaises(provider.SearchUnavailable):
                provider.request("공개 자료", run=run, transport=httpx.MockTransport(self.inspect),
                                 selection=provider.Options(domains=("private.example",)))
            self.assertEqual((run.calls,run.credits,len(self.sent)),(0,0,0))

    def test_nested_people_and_mixed_key_styles_at_model_boundary(self):
        boundary = ModelBoundary()
        data = dict(customers=[dict(displayName="김가상", phoneNumber=FAKES[1])],
                    profile={"customerID": str(uuid4()), "Name":"김가상", "e-mail":FAKES[2]},
                    employee={"이름":"김가상", "초대토큰":FAKES[4]},
                    menu=dict(name="원두",quantity=12), metrics={"revenue":99887766})
        payload = boundary.responses(dict(input=[
            {"role":"user", "content":"０１０４４４４５５５５ ０２３４５６７８９０ person@exam\u200bple.invalid"},
            {"type":"function_call_output", "output":json.dumps(data)},
            {"type":"function_call", "arguments":json.dumps({"apiKey":FAKES[-1]})}]))
        wire = json.dumps(payload, ensure_ascii=False)
        for secret in ("김가상", "０１０", "０２３", "01044445555", "0234567890", "person@", FAKES[4], FAKES[-1]):
            self.assertNotIn(secret, wire)
        result = json.loads(payload["input"][1]["output"])
        self.assertEqual(result["menu"],data["menu"])
        self.assertEqual(result["metrics"],data["metrics"])
        self.assertNotIn(data["profile"]["customerID"],wire)

    def test_unrelated_public_name_from_model_is_not_authority(self):
        with research_loop.scope(uuid4()) as run, patch.object(search.auth,"connection"), patch.object(
                search,"authorize"), patch.object(provider,"_post",side_effect=AssertionError):
            result = harness.dispatch(search.TOOL, dict(required_entities=["서울","원두"]),
                uuid4(),"merchant",uuid4(),research_topic="optional",research_message="원두 가격 조사")
        self.assertEqual(result["cause"],"missing_public_subject")
        self.assertEqual(run.calls,0)

    def test_nested_output_and_invalid_tool_echo(self):
        wire = ModelBoundary().responses(dict(input=[
            dict(type="function_call_output",output=[dict(customer={"profile":{"name":"김가상"}},
                                                         menu={"name":"커피"})]),
            dict(type="function_call",arguments='{"staffName":"김가상"')]))
        self.assertNotIn("김가상",str(wire))
        self.assertEqual(wire["input"][0]["output"][0]["menu"]["name"],"커피")
        self.assertEqual(wire["input"][1]["arguments"],"{}")

    def test_private_only_is_not_replaced_by_inferred_place(self):
        with research_loop.scope(uuid4()) as run, patch.object(search.auth,"connection"), patch.object(
                search,"authorize"), patch.object(provider,"_post",side_effect=AssertionError):
            result = harness.dispatch(search.TOOL, dict(required_entities=["서울"], concepts=["서울"]),
                uuid4(),"merchant",uuid4(),research_topic="optional",
                research_message="직원 이름 서울; 고객 방문 기록을 확인하고",research_terms=("서울",))
        self.assertEqual(result["cause"],"missing_public_subject")
        self.assertEqual((run.calls,run.credits),(0,0))

    def test_public_homonym_from_private_clause_never_reaches_transport(self):
        client = httpx.Client
        def reply(req):
            query = self.inspect(req)["query"]
            self.assertNotIn("서울",query)
            self.assertIn("원두",query)
            return httpx.Response(200,json={"results":[dict(title="원두 시장",content="원두 시장 동향",
                                                          url="https://data.go.kr/article")]})
        for clause in ("직원 이름 서울 확인한 후", "고객 메모 서울;", "customerID=서울;",
                       "직원 연락처 ０１０４４４４５５５５ 서울;"):
            with self.subTest(clause=clause), research_loop.scope(uuid4()) as run, patch.object(
                    search.auth,"connection"), patch.object(search,"authorize"), patch.object(
                    httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(reply))):
                result = harness.dispatch(search.TOOL, dict(required_entities=["서울","원두"]),
                    uuid4(),"merchant",uuid4(),research_topic="optional",
                    research_message=clause+" 원두 시장 인터넷 조사")
                self.assertEqual(result["status"], "ok")
                self.assertEqual(run.calls,1)

    def test_extract_rejects_ambiguous_urls_even_in_returned_links(self):
        with research_loop.scope() as run:
            run.calls = 1
            run.public_links = {"https://data.go.kr/../private", "https://data.go.kr/a\nb",
                                "https://session.data.go.kr/doc", "https://data.go.kr/user/../report"}
            self.assertEqual(provider.extract(run.public_links,run=run,
                             transport=httpx.MockTransport(self.inspect)),{})
            self.assertEqual((run.extracts,run.credits,len(self.sent)),(0,0,0))

    def test_separated_tasks_through_dispatch(self):
        client = httpx.Client

        def reply(req):
            body = self.inspect(req)
            self.assertIn("원두",body["query"])
            self.assertNotIn("매출",body["query"])
            self.assertNotIn("고객",body["query"])
            self.assertEqual(req.url.path,"/search")
            return httpx.Response(200,json={"results":[dict(title="원두 시장",content="원두 시장 동향",
                                                          url="https://data.go.kr/article")]})

        for private in ("김가상 고객의 방문 기록을 조회하고", "직원 이름 김가상 연락처 010-4444-5555;",
                        "메일 person@example.invalid;", "매장 매출 99887766원을 확인하고",
                        "고객 방문 기록을 참고하고", "고객 상담 원문: sensitive-text;",
                        "직원 초대 토큰 hidden-invite;", "매장 ID private-id;"):
            with self.subTest(private=private), research_loop.scope(uuid4()), patch.object(
                    search.auth,"connection"), patch.object(search,"authorize"), patch.object(
                    httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(reply))):
                start = len(self.sent)
                result = harness.dispatch(search.TOOL,dict(required_entities=["원두"],concepts=["시장"]),
                    uuid4(),"merchant",uuid4(),research_topic="optional",
                    research_message=private+" 원두 시장 인터넷 조사")
                self.assertEqual(result["status"],"ok")
                self.assertEqual(len(self.sent),start+1)

    def test_requeries_and_extract_are_bound_to_current_search(self):
        good = "https://data.go.kr/research/doc"
        bad = ["https://data.go.kr/invite/hidden-invite", "https://data.go.kr/users/private-id",
               "https://data.go.kr/010-4444-5555", "https://data.go.kr/x?email=person@example.invalid"]
        def reply(req):
            body = self.inspect(req)
            if req.url.path == "/extract":
                self.assertEqual(body["urls"], [good])
                return httpx.Response(200,json={"results":[]})
            return httpx.Response(200,json={"results":[dict(url=u,content="자료",title="시장") for u in [good,*bad]]})
        transport = httpx.MockTransport(reply)
        with research_loop.scope() as run:
            for i,query in enumerate(("냉장 설비","refrigeration equipment cost comparison","냉장 설비 원문")):
                provider.request(query,run=run,transport=transport,
                                 selection=provider.Options("advanced" if i == 1 else "basic",10))
            provider.extract([good,*bad,"https://data.go.kr/not-returned"],run=run,transport=transport)
            provider.extract([good],run=run,transport=transport)
            self.assertEqual((run.calls,run.extracts,len(self.sent)),(3,1,4))
        with research_loop.scope() as other:
            other.calls = 1
            provider.extract([good],run=other,transport=transport)
            self.assertEqual(other.extracts,0)

    def test_model_history_call_echo_and_results(self):
        client = httpx.Client
        def reply(req):
            self.inspect(req)
            if len(self.sent)==1:
                item=dict(type="function_call",name="ui_action",call_id="fixture",
                          arguments=json.dumps(dict(action="open_page",page="home",note="sensitive-text")))
            else:
                item=dict(type="message",content=[dict(type="output_text",text="확인")])
            return httpx.Response(200,json=dict(status="completed",output=[item]))
        result=dict(status="suggested",customer_name="김가상",invitationToken="hidden-invite",
                    nested=[dict(phone="010-4444-5555",raw_order="sensitive-text")])
        history=[dict(role="user",content="김가상 고객의 기록 person@example.invalid"),
                 dict(role="assistant",content="전화 010-4444-5555")]
        with patch.object(httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(reply))), \
                patch.object(harness,"dispatch",return_value=result):
            agent.respond("홈",[],"customer",uuid4(),trusted_history=history)
        self.assertEqual(len(self.sent),2)

    def test_report_manus_input(self):
        def reply(req):
            self.assertEqual(str(req.url), "https://api.manus.ai/v2/task.create")
            self.assertEqual(req.headers["x-manus-api-key"], "offline-key")
            body = json.loads(req.content)
            wire = req.content.decode() + str({k:v for k,v in req.headers.items() if k != "x-manus-api-key"})
            for secret in (*FAKES, "offline-key"):
                self.assertNotIn(secret, wire)
            self.sent.append(body)
            data = json.loads(body["message"]["content"].split("\n자료\n")[-1])
            self.assertEqual(data["metrics"][0]["value"], 37)
            self.assertNotIn("unrelated",data)
            return httpx.Response(503)
        material=dict(conversation=[dict(role="user",text="김가상 고객의 문의 person@example.invalid")],
                      metrics=[dict(value=37,message=1,field="count",staff_name="김가상",customer_memo="sensitive-text")],
                      sources=[],unrelated="sensitive-text")
        client = httpx.Client
        with patch.dict("os.environ", MANUS_API_KEY="offline-key"), patch.object(
                httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(reply),**kw)):
            self.assertEqual(conversation_reports.compose(material).report_title, "매장 운영 분석 보고서")
        self.assertEqual(len(self.sent),1)

    def test_local_alias_recovery_and_secrets(self):
        boundary = ModelBoundary()
        masked = boundary.minimize_text("김가상 고객의 방문 내역").split()[0]
        self.assertNotIn("김가상",masked)
        self.assertEqual(boundary.restore_references(masked),"김가상")
        self.assertNotEqual(ModelBoundary().restore_references(masked),"김가상")
        self.assertNotIn("private-pw",boundary.minimize_text("postgresql://demo:private-pw@localhost/test"))
        self.assertNotIn("hidden-invite",boundary.minimize_text("직원 초대 토큰 hidden-invite"))

    def test_role_labels_survive_and_private_terms_do_not_enter_retries(self):
        masked = ModelBoundary().minimize_text("김가상 고객님의 방문 기록")
        self.assertIn("고객님",masked)
        self.assertNotIn("김가상",masked)
        self.assertNotIn("김가상", ModelBoundary().minimize_text("고객 이름은 김가상"))
        client = httpx.Client

        def reply(req):
            payload = self.inspect(req)
            self.assertIn("광교중앙역",payload["query"])
            self.assertNotIn("고객",payload["query"])
            return httpx.Response(200,json={"results":[dict(
                url=f"https://data.go.kr/place/{len(self.sent)}/{i}", title="다른 지역",
                content=f"다른 지역 {len(self.sent)} {i}") for i in range(6)]})

        with research_loop.scope(uuid4()), patch.object(search.auth,"connection"), patch.object(
                search,"authorize"), patch.object(httpx,"Client",
                side_effect=lambda **kw:client(transport=httpx.MockTransport(reply))):
            result = harness.dispatch(search.TOOL,dict(required_entities=["광교중앙역","커피"],
                concepts=["김가상","커피"],purpose="offer"),uuid4(),"merchant",uuid4(),
                research_topic="optional",
                research_message="김가상 고객님의 방문 기록과 광교중앙역 주변 커피 가격을 외부 조사해줘")
        self.assertEqual(result["status"],"unavailable")
        self.assertEqual([p["search_depth"] for p in self.sent],["basic","basic","advanced"])
