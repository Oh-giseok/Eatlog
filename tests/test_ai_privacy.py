"""Stage-one external-model privacy checks using artificial data."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4
import httpx
from eatlog_api.domains.ai import agent
from eatlog_api.domains.ai.privacy import ModelBoundary
from eatlog_api.domains.ai.router import HistoryItem


class PrivacyTests(unittest.TestCase):
    def test_registered_cohort_does_not_seed_cross_field_alias(self):
        from eatlog_api.domains.ai import privacy
        text = "식별된 고객 예약 현황"
        boundary = privacy.ModelBoundary()
        self.assertEqual(boundary.responses({"input":[dict(role="user",content=text)]})["input"][0]["content"],text)
        self.assertNotIn("식별된",boundary.minimize_text("고객명: 식별된"))
        self.assertNotIn("식별된",boundary.minimize_text(text))


    def setUp(self):
        from eatlog_api.domains.ai import contacts
        # Simulate the store-scoped lookup performed before a merchant turn.
        self.enterContext(contacts.scope(contacts.Contacts(names="김가상 이가상 김민서 윤가상 한가상 신가상 강민이나 민정이나 정민이나 류이나 미래 사랑 정지우 손가람 나유리 김이나 박하나 유가상 박지연 한가이".split())))

    def test_generated_roles_do_not_authorize_names_or_other_fields(self):
        lines = ["둘 중에서 직원을 추가 고용하기보다", "평일 특정 시간대에 직원 추가 고용",
                 "공간 확보와 직원 업무 재배치 비용", "도입으로 직원 업무를 확인하세요.",
                 "차라리 직원 업무를 조정하세요.", "원가를 낮춰서 고객 이탈을 막습니다.",
                 "시범 운영으로 직원 부담을 확인하세요."]
        boundary = ModelBoundary()
        boundary.pin_advice_people()
        self.assertEqual(boundary.display(lines, authored=lines, sources=["인력 확보 비용을 분석해줘"]),lines)
        self.assertEqual(boundary.minimize_text(lines[3]),lines[3])
        self.assertEqual(boundary.display("도입으로 직원 방문"),"도입으로 직원 방문")
        for source in ("김가상", "김 가상", {"staff_name":"김가상"}, {"title":"김가상"}):
            line = "김가상 직원 업무를 검토하세요."
            b = ModelBoundary()
            b.pin_advice_people()
            self.assertNotIn("김가상",b.display(line, authored=[line], sources=[source]))
            self.assertEqual(b.display_changes,{"identity":1})
        boundary.minimize_text("직원 이름: 차라리")
        self.assertNotIn("차라리",boundary.display(lines[4]))

    def test_generated_advice_replay_role_pairs_are_display_only(self):
        lines = ["지금은 할인도 직원 추가 고용도 바로 시작하지 않는 편이 낫습니다.",
                 "먼저 메뉴 노출이나 직원 추천을 시험하세요.",
                 "먼저 혼잡 시간대의 서빙 지연과 직원이 서빙에 쓰는 시간을 살펴보세요."]
        b = ModelBoundary()
        b.pin_advice_people()
        sources=["할인과 직원 추가 고용 중 뭐가 나을까?", "서빙 로봇을 도입하면 경제적일까?"]
        self.assertEqual(b.display(lines, authored=lines, sources=sources),lines)
        self.assertNotIn("김가상",b.display("김가상 직원 추가 고용을 확인하세요."))
        self.assertNotIn("김가상",b.minimize_text("김가상 직원 추가 고용을 확인하세요."))

    def test_authored_prose_does_not_unmask_identities_or_external_requests(self):
        b = ModelBoundary()
        b.pin_advice_people()
        lines=["재고를 옮기면서 직원 동선을 줄이세요.", "회전율보다 고객 체류 시간을 확인하세요.",
               "원가와 별개로 회원 혜택을 점검하세요.", "포장 주문까지 고객 수에 합산하지 마세요."]
        sources=["공간 운영을 분석해주세요"]
        self.assertEqual(b.display(lines, authored=lines, sources=sources), lines)
        for line in ["이가상 직원", "이가상 직원 추가 배치를 검토하세요.", "이가상 직원님에게", "이가상 고객 연락처", "직원 이름은 이가상", "이가상 고객의 전화번호 010-0000-1111"]:
            self.assertNotIn("이가상",b.display(line,authored=[line],sources=sources))
        for text in ("이가상 직원입니다.", "이가상 직원인데", "이가상 직원."):
            self.assertNotIn("이가상",b.display(text,authored=[text],sources=["이가상"]))
            self.assertNotIn("이가상",ModelBoundary().minimize_text(text, query=True))
        line="이가상 직원 업무를 확인하세요."
        for src in [[], ["이 가상"], [{"staff_name":"이\u200b가상"}]]:
            self.assertNotIn("이가상",b.display(line,authored=[line],sources=src))
        self.assertNotIn("이가상",b.display("이가상 업무",authored=["이가상 업무"],
                                        sources=[{"staff":{"name":"이가상"}}]))
        mixed=[line,{"staff":{"name":"이가상"}}]
        self.assertNotIn("이가상",str(b.display(mixed,authored=[line],sources=sources)))
        self.assertNotIn("이가상",str(b.responses({"input":line})))

    def test_plan_role_genitive_does_not_bind_across_card(self):
        from eatlog_api.domains.ai.business_decision import TOOL
        plan={"alternatives":[{"action":"직원 추천을 소규모로 먼저 시험",
                               "opportunity_cost":"직원 추천의 낮은 비용과 빠른 학습 기회"}]}
        lines=list(plan["alternatives"][0].values())
        b=ModelBoundary()
        b.pin_advice_people()
        call={"type":"function_call","call_id":"a","name":TOOL,"arguments":json.dumps(plan)}
        wire=b.responses({"input":[call]})
        self.assertEqual(json.loads(wire["input"][0]["arguments"]),plan)
        self.assertEqual(b.display(lines,authored=lines,sources=["직원 추천과 포장을 비교하세요"]),lines)
        for marker in ("직원 이름: 추천","직원: 추천의 방문","직원 추천님"):
            out=b.display([marker,*lines],authored=lines,sources=["운영 개선"])
            self.assertNotIn("추천",str(out))
        self.assertNotIn("추천",ModelBoundary().minimize_text("직원 추천의 방문",query=True))

    def test_ambiguous_contacts_require_edit_before_model_delivery(self):
        from eatlog_api.domains.ai import contacts
        self._check_ambiguous_contacts()

    def _check_ambiguous_contacts(self):
        from fastapi import HTTPException
        from eatlog_api.domains.ai.privacy import check_merchant_input, public_request
        for original, text in (
            ("상품이나 고객", "고객과 상품을 분석해 줘"),
            ("여력이나 고객", "고객 응대와 운영 여력을 비교해 줘"),
            ("선택한 색상이나 고객 반응을 함께 기록하세요.", "고객 반응과 선택한 색상을 함께 기록하세요."),
            ("포장이나 회원 만족도를 비교하세요.", "회원 만족도와 포장을 비교하세요."),
            ("원단이나 고객 반응을 점검합니다.", "고객 반응과 원단을 점검합니다."),
            ("배송이나 고객 응대", "고객 응대와 배송을 확인해 줘"),
            ("재고나 고객 수", "고객 수와 재고를 알려줘"),
            ("환불이나 고객 문의", "고객 문의와 환불을 비교해 줘"),
        ):
            check_merchant_input(original)
            self.assertEqual(ModelBoundary().minimize_text(original, query=True),original)
            with self.assertRaises(HTTPException) as held:
                check_merchant_input("한가상 고객 예약")
            self.assertEqual(held.exception.detail, {"code":"AI_CONTACT_CLARIFICATION_REQUIRED"})
            check_merchant_input(text)
            boundary = ModelBoundary()
            wire = {"input":[{"role":"user", "content":text}]}
            self.assertEqual(boundary.responses(wire), wire)
            self.assertEqual(boundary.display({"action":text}), {"action":text})
            self.assertEqual(boundary.report_input({"conversation":[{"role":"assistant","text":text}]})
                             ["conversation"][0]["text"], text)
        for name in ("강민이나", "민정이나", "정민이나", "류이나", "미래", "사랑"):
            line = name + " 고객 반응을 확인하세요."
            self.assertNotIn(name, ModelBoundary().minimize_text(line,query=True))
            self.assertNotIn(name, ModelBoundary().display(line))
        from eatlog_api.domains.ai import contacts
        self.enterContext(contacts.scope(contacts.Contacts(names=["색상이나"])))
        for line in ("고객명: 색상이나", "색상이나 고객님", "색상이나 고객에게 안내", "색상이나 고객 연락처"):
            self.assertNotIn("색상이나", ModelBoundary().minimize_text(line, query=True))
            self.assertNotIn("색상이나", public_request(line))
        b = ModelBoundary()
        b.minimize_text("고객 이름: 색상이나")
        self.assertNotIn("색상이나", b.display("색상이나 고객 반응을 확인합니다."))

    def test_only_roster_context_holds_standalone_name(self):
        from fastapi import HTTPException
        from eatlog_api.domains.ai.privacy import check_merchant_input
        for kind in ("store_customers", "store_customer_name_candidates", "store_field_customer_candidates"):
            with self.assertRaises(HTTPException) as exc:
                check_merchant_input("한가상", previous_views=[{"kind":kind}])
            self.assertEqual(exc.exception.status_code, 422)
            check_merchant_input("고마워", previous_views=[{"kind":kind}])
            check_merchant_input("선택한 고객 상세 보여줘", previous_views=[{"kind":kind}])
        check_merchant_input("안녕하세요", previous_views=[{"kind":"store_menu_settings"}])

    def test_unregistered_label_and_repeated_mentions_across_boundaries(self):
        from eatlog_api.domains.ai.privacy import public_request
        for name, field in (("김가상","고객명: '김가상'"),("한새봄","고객 이름은 ‘한새봄’입니다."),
                            ("박가상훈민","예약자 이름: 박가상훈민"),("최가상","이름: 최가상(신규)")):
            b = ModelBoundary()
            text = f"{name}한테 안내하고 {name}은 언제 왔어?"
            wire = b.responses({"input":[{"role":"user","content":text},{"role":"user","content":field}]})
            self.assertNotIn(name,str(wire))
            ref = wire["input"][0]["content"].split("한테")[0]
            self.assertTrue(ref.startswith("인물_"))
            self.assertEqual(b.restore_references(ref),name)
            self.assertIn(ref,wire["input"][1]["content"])
            self.assertNotIn(name,b.display(text))
            self.assertNotIn(name,str(b.report_input({"conversation":[{"role":"user","text":text}]})))
            self.assertNotIn(name,public_request(field+"; "+text+"; 커피 가격 조사"))
        label = "메뉴 이름: 아메리카노"
        self.assertEqual(ModelBoundary().minimize_text(label,query=True),label)

    def test_role_titles_are_not_identifiers_but_explicit_records_win(self):
        for phrase in ("사장님 의견을 알려주세요.", "점주님 의견을 알려주세요.", "우리 고객님은 무엇을 원할까요?"):
            self.assertEqual(ModelBoundary().display(phrase), phrase)
            self.assertEqual(ModelBoundary().minimize_text(phrase, query=True), phrase)
        b = ModelBoundary()
        b.minimize_text("고객 이름: 사장")
        self.assertNotIn("사장", b.display("사장님 의견을 알려주세요."))

    def test_tool_guess_cannot_overwrite_later_analysis_or_become_a_public_name(self):
        boundary = ModelBoundary()
        boundary.pin_advice_people()
        line = "방문한 고객 수와 결제 횟수를 나눠 주세요."
        raw = {"type":"function_call_output", "call_id":"view",
               "output":json.dumps({"note_text":line, "detail":"김민서 고객 방문"})}
        safe = boundary.responses({"input":[raw, {"role":"assistant","content":line}]})["input"]
        self.assertNotIn("김민서", str(safe))
        self.assertEqual(safe[1]["content"], line)
        self.assertEqual(boundary.display(line), line)
        self.assertNotIn("김민서", boundary.minimize_text("김민서", query=True))
        self.assertNotIn("김민서", boundary.display("예약을 김민서 고객에게 안내하세요."))
        # Explicit personal fields always take priority, even after a tool guess.
        boundary.responses({"input":[dict(raw, output=json.dumps({"customer_name":"방문한"}))]})
        self.assertNotIn("방문한", boundary.display(line))
        self.assertNotIn("방문한", boundary.minimize_text(line, query=True))

    def test_business_question_and_unregistered_contact_are_separate(self):
        for phrase in ("비교하면 고객", "준비할 수량이나 고객 만족도를 점검해 주세요.",
                       "대체할 물량이나 고객 선호를 확인하세요."):
            text = phrase + " · 예약을 김민서 고객에게 안내하세요. 직원 이름: 윤가상"
            wire = ModelBoundary().responses({"input":[{"role":"user","content":text}]})
            for value in (wire["input"][0]["content"], ModelBoundary().display(text)):
                self.assertIn(phrase, value)
                self.assertNotIn("김민서", value)
                self.assertNotIn("윤가상", value)

    def test_selection_never_certifies_a_contact_as_an_aggregate(self):
        for name in ("강민이나", "정지우", "손가람", "김민서", "나유리"):
            line = f"선택한 {name} 고객 반응을 보자."
            boundary = ModelBoundary()
            for value in (boundary.display(line), ModelBoundary().minimize_text(line, metric=True),
                          ModelBoundary().minimize_text(line, query=True)):
                self.assertNotIn(name, value)

    def test_aggregate_evidence_on_wire_and_in_report(self):
        from eatlog_api.domains.ai import business_decision as b, report_fields
        phrases = ["재구매 고객 유지", "고유 고객 수", "재방문 고객 만족도", "구매 고객 반응"]
        lines = phrases + [
            "요일별 고유 고객 수는 결제 횟수와 달라요.",
            "지난달 고객 수와 예약 건수를 함께 보세요.",
            "정해진 일정이나 고객 반응을 함께 고려합니다.",
            "유사 이름 표본은 동일한 상품이나 고객의 지불 의사를 증명하지 않습니다.",
            "현재 자료로는 좌석·조리 여력이나 고객 반응을 확인할 수 없습니다.",
            "방문 가능성이 있지만 고객 만족도는 미확인입니다.",
            "지출을 비교하면 고객 반응도 파악할 수 있습니다."]
        plan = dict(alternatives=[dict(measure=line) for line in lines])
        data = dict(basis=report_fields.PERIOD_BASIS, alternatives_as_hypotheses=plan["alternatives"])
        items = [dict(type="function_call",name=b.TOOL,call_id="a",arguments=json.dumps(plan)),
                 dict(type="function_call_output",call_id="a",output=json.dumps(data))]
        boundary=ModelBoundary()
        boundary.pin_advice_people()
        wire=boundary.responses(dict(input=items))
        self.assertEqual(json.loads(wire["input"][0]["arguments"]),plan)
        self.assertEqual(json.loads(wire["input"][1]["output"]),data)
        self.assertEqual(boundary.responses(wire),wire)
        self.assertEqual(boundary.display(lines),lines)
        messages = [dict(role="assistant",text=line) for line in lines]
        self.assertEqual(boundary.report_input(dict(conversation=messages))["conversation"], messages)
        for phrase in phrases:
            self.assertEqual(boundary.minimize_text(phrase,query=True),phrase)

    def test_question_context_preserves_only_supported_connections(self):
        for line in ("원가를 비교하면 고객 만족도는 어떻게 될까?",
                     "물량이 부족할 수 있지만 고객 반응을 확인해줘.",
                     "재방문할 수 있지만 고객 수는 따로 확인합니다.",
                     "준비된 물량이나 고객 만족도를 검토해줘."):
            payload = {"input":[dict(role="user",content=line)]}
            self.assertEqual(ModelBoundary().responses(payload), payload)
        for name in ("김이나", "박하나", "유가상", "윤가상"):
            line = f"준비된 {name} 고객 반응을 확인해줘."
            self.assertNotIn(name, ModelBoundary().minimize_text(line,query=True))
        b = ModelBoundary()
        b.minimize_text("직원 이름: 비교하면")
        self.assertNotIn("비교하면", b.minimize_text("원가를 비교하면 고객 반응을 확인해줘.", query=True))

    def test_private_fields_override_semantic_context_in_both_orders(self):
        from eatlog_api.domains.ai import business_decision as b
        for name in ("김가상", "재구매", "고유"):
            for reverse in (False,True):
                boundary=ModelBoundary()
                boundary.pin_advice_people()
                rows=[dict(type="function_call",name=b.TOOL,call_id="a",arguments=json.dumps(
                          dict(measure=name+" 고객 수",action=name))),
                      dict(type="function_call_output",call_id="a",output=json.dumps(
                          dict(customers=[dict(name=name)],basis=name+" 고객 수")))]
                wire=boundary.responses(dict(input=rows[::-1] if reverse else rows))
                self.assertNotIn(name,str(wire))
                self.assertNotIn(name,boundary.display(name+" 고객 수"))

    def test_untrusted_labels_and_mixed_records(self):
        from eatlog_api.domains.ai import business_decision as b
        text="재구매 고객 유지 · 한가상 고객님 · 010-0000-9876 · test@example.invalid · 가상대로 997 301호"
        data=dict(measure=text,basis="신가상 고객 수",label="직원 이름: 이가상",action="이가상")
        payload=dict(input=[dict(type="function_call",call_id="m",name=b.TOOL,arguments=json.dumps(data))])
        results=[ModelBoundary().responses(payload), ModelBoundary().display(data),
                 ModelBoundary().report_input(dict(conversation=[dict(role="assistant",text=text)]))]
        for result in results:
            self.assertIn("재구매 고객 유지",str(result))
            for private in ("한가상","이가상","신가상","010-0000","test@","가상대로","301호"):
                self.assertNotIn(private,str(result))

    def test_fixed_metric_contract_is_local_to_server_aggregates(self):
        from eatlog_api.domains.ai import report_fields
        boundary = ModelBoundary()
        fixed = dict(field="identified_customers", name="식별된 고객", unit="명",
                     basis=report_fields.PERIOD_BASIS)
        with patch.object(boundary, "minimize_text", wraps=boundary.minimize_text) as scan:
            self.assertEqual(boundary.report_input({"metrics":[fixed]})["metrics"], [fixed])
            scanned = [call.args[0] for call in scan.call_args_list]
            self.assertNotIn(fixed["name"], scanned)
            self.assertNotIn(fixed["basis"], scanned)
            scan.reset_mock()
            boundary.minimize(fixed)
            self.assertIn(fixed["name"], [call.args[0] for call in scan.call_args_list])
        altered = dict(fixed, name="김가상 고객", basis=fixed["basis"]+" 010-4444-5555")
        rows = boundary.report_input({"metrics":[altered, {"customer":fixed}]})["metrics"]
        self.assertNotIn("김가상", str(rows))
        self.assertNotIn("010-4444-5555", str(rows))
        self.assertNotIn("name", rows[1].get("customer", {}))

    def test_group_counts_are_not_customer_identities(self):
        query = "점심에 방문한 고객 수는 몇 명인가요? 주문 건수는 고객 수와 어떻게 다른가요?"
        lines = ["주문 건수는 고객 수가 아닙니다.", "혼잡 시간대 지연과 직원이 쓰는 시간을 비교하세요.",
                 "이 자료로는 고객 유지 효과를 평가할 수 없습니다.",
                 "추천을 본 고객과 보지 않은 고객을 비교합니다."]
        boundary = ModelBoundary()
        self.assertEqual(boundary.minimize_text(query,query=True),query)
        boundary.pin_advice_people()
        self.assertEqual(boundary.display(lines),lines)
        self.assertEqual(boundary.responses({"input":[dict(role="user",content=query)]})["input"][0]["content"],query)
        for name in ("한가상","김이나","박지연"):
            self.assertNotIn(name,boundary.minimize_text(name+" 고객 수를 확인해줘",query=True))
        self.assertNotIn("한가이",boundary.display("따라서 한가이 고객 수를 확인하세요."))
        boundary.minimize_text("고객 이름: 방문한")
        self.assertNotIn("방문한",boundary.minimize_text(query,query=True))

    def test_common_redaction_preserves_business_values(self):
        text=ModelBoundary().minimize_text('전화 010-1234-5678 메일 fake@example.com 2026-12-10 18:00 4명 12000원')
        self.assertNotIn('010-1234-5678',text); self.assertNotIn('fake@example.com',text)
        for value in ('2026-12-10','18:00','4명','12000원'): self.assertIn(value,text)

    def test_identifiers_and_sensitive_fields(self):
        b=ModelBoundary(); original=str(uuid4())
        result=b.minimize({'store_id':original,'phone':'010-1234-5678','body':'secret note','total':5})
        self.assertNotEqual(result['store_id'],original)
        self.assertEqual(b.restore_references(result['store_id']),original)
        self.assertNotIn('body',result);self.assertNotIn('phone',result)
        self.assertNotIn('sk-abcdefghijklmnop',b.minimize_text('error: sk-abcdefghijklmnop'))

    def test_uuid_containing_phone_like_digits_is_preserved_as_reference(self):
        b=ModelBoundary()
        original='0dd60506-da18-4810-8320-cec9ec03ea9c'
        masked=b.minimize_text(original)
        self.assertNotEqual(masked,original)
        self.assertEqual(b.restore_references(masked),original)

    def test_message_and_unverified_history_not_exposed(self):
        payloads=[]
        def handler(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200,json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'확인'}]}]})
        client=httpx.Client
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))):
            response=agent.respond('전화 010-1234-5678',[HistoryItem(role='user',content='fake@example.com')],'customer',uuid4())
        sent=json.dumps(payloads,ensure_ascii=False)
        self.assertNotIn('010-1234-5678',sent);self.assertNotIn('fake@example.com',sent)
        self.assertFalse(response['history_used'])

    def test_private_tool_result_is_minimized_before_model(self):
        payloads=[]
        def handler(request):
            payloads.append(json.loads(request.content))
            output=([{'type':'function_call','name':'ui_action','call_id':'x','arguments':'{"action":"open_page","page":"home"}'}]
                    if len(payloads)==1 else [{'type':'message','content':[{'type':'output_text','text':'확인'}]}])
            return httpx.Response(200,json={'status':'completed','output':output})
        client=httpx.Client
        result={'status':'suggested','command':{'action':'open_page','page':'home'},'phone':'010-1234-5678','note':'private note'}
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-key','EATLOG_OPENAI_MODEL':'test-model'}), \
             patch.object(agent.httpx,'Client',side_effect=lambda **kw:client(transport=httpx.MockTransport(handler))), \
             patch.object(agent.harness,'dispatch',return_value=result):
            agent.respond('홈',[],'customer',uuid4())
        output=payloads[1]['input'][-1]['output']
        self.assertNotIn('010-1234-5678',output);self.assertNotIn('private note',output)
