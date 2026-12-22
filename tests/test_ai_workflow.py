from datetime import date, timedelta
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from eatlog_api.domains.ai import workflow, slots, agent, harness


class WorkflowTests(unittest.TestCase):
    def test_option_binding_is_separate_from_campaign_terms(self):
        history=[dict(role="assistant",read_views=[dict(kind="decision_options",options=[
            dict(action="기존안",scope="pilot",coupon_amount=1000)])])]
        form=dict(operation="new",coupon=True,analyze=True,terms_quote=None,option_quote=None)
        with patch.object(workflow,"context",return_value=dict(name="가상",timezone="Asia/Seoul")):
            draft=workflow.campaign_draft("1안은 빼고 새 쿠폰도 검토",history,None,None,form=form)
            self.assertEqual(draft["read_views"][0]["fields"],{})
            form["option_quote"]="1안"
            draft=workflow.campaign_draft("1안으로 준비",history,None,None,form=form)
            self.assertEqual(draft["read_views"][0]["fields"]["discount_amount"],1000)
            self.assertFalse(draft["confirmations"])
            with self.assertRaises(ValueError):
                workflow.campaign_draft("2안으로 준비",history,None,None,form=form)

    @patch.object(workflow,"context",return_value=dict(name="가상",timezone="Asia/Seoul"))
    def test_last_recommendation_only_prepares_form(self,context):
        form=dict(operation="new",coupon=True,analyze=False,terms_quote=None,option_quote=None,
                  recommendation_ref="추천한 쿠폰",discount_quote=None,minimum_quote=None)
        def prepare(last,**kwargs):
            return workflow.campaign_draft("추천한 쿠폰을 발급할 수 있게 준비해줘",
                [dict(role="assistant",**last)],None,None,form={**form,**kwargs})
        option=dict(action="재방문",coupon_amount=3000,coupon_minimum=20000)
        card=dict(kind="decision_options",selected_index=2,options=[dict(action="다른 안"),option])
        result=prepare(dict(read_views=[card]))
        self.assertFalse(result["confirmations"])
        fields=result["read_views"][0]["fields"]
        self.assertEqual(fields["discount_amount"],3000)
        self.assertEqual(fields["minimum_payment_amount"],20000)
        option["blocked"]=True
        self.assertFalse(prepare(dict(read_views=[card]))["read_views"])
        last=dict(content="2만원 이상 3천원 할인 쿠폰을 추천합니다.")
        self.assertEqual(prepare(last,discount_quote="3천원",minimum_quote="2만원")["read_views"][0]["fields"],fields)
        with self.assertRaises(workflow.UnverifiedAmount):
            prepare(last,discount_quote="9천원")
        self.assertFalse(prepare(dict(content="30% 할인"))["read_views"])

    def test_mixed_form_uses_only_model_bound_terms(self):
        message = "매출 30% 성장하려면 어떨까? 2만원 이상 3천원 할인 쿠폰도 준비해줘"
        form = dict(operation="new", coupon=True, analyze=True, terms_quote="2만원 이상 3천원 할인")
        with patch.object(workflow,"context",return_value=dict(name="가상",timezone="Asia/Seoul")), \
                patch.object(workflow,"preview") as preview:
            draft = workflow.campaign_draft(message, [], None, None, form=form)
            self.assertEqual(draft["read_views"][0]["fields"],
                             dict(minimum_payment_amount=20000,discount_amount=3000))
            self.assertFalse(draft["confirmations"])
            for quote in (None, "9천원 할인"):
                draft = workflow.campaign_draft(message, [], None, None, form={**form,"terms_quote":quote})
                self.assertEqual(draft["read_views"][0]["fields"], {})
            preview.assert_not_called()

    def test_campaign_amount_roles_follow_scoped_user_quotes(self):
        terms = "기존 5천원 할인 대신 3천원으로 변경, 4만원 이상"
        form = dict(operation="new", coupon=True, analyze=False, terms_quote=terms,
                    option_quote=None, discount_quote="3천원", minimum_quote="4만원")
        with patch.object(workflow, "context", return_value=dict(name="가상", timezone="Asia/Seoul")):
            result = workflow.campaign_draft(terms, [], None, None, form=form)
            self.assertEqual(result["read_views"][0]["fields"],
                             dict(discount_amount=3000, minimum_payment_amount=40000))
            self.assertFalse(result["confirmations"])
            with self.assertRaises(ValueError):
                workflow.campaign_draft(terms, [], None, None, form={**form,"discount_quote":"9천원"})

    def test_only_structured_campaign_actions_start_drafts(self):
        with patch.object(workflow, "context") as context:
            self.assertIsNone(workflow.campaign_draft("쿠폰 만들어줘", [], None, None))
            for args in (dict(request={"action":"issue_coupon"}), dict(form={"operation":"new"}),
                         dict(form={},request={"action":"create_campaign"})):
                with self.assertRaises(ValueError):
                    workflow.campaign_draft("쿠폰", [], None, None, **args)
            context.assert_not_called()

    def test_campaign_range_and_amounts(self):
        data=workflow.fields("다음 주 월요일부터 일주일 동안 3만원 이상 결제하면 5천원 할인하는 쿠폰을 만들고 싶어.",date(2026,12,14))
        self.assertEqual(data,dict(start_date="2026-12-21",end_date="2026-12-27",minimum_payment_amount=30000,discount_amount=5000))
        self.assertEqual(workflow.fields("내일부터 3일간 25,000원 이상 2천원 할인",date(2027,1,30)),
                         dict(start_date="2027-01-31",end_date="2027-02-02",minimum_payment_amount=25000,discount_amount=2000))
        card=workflow.CampaignInput(action="create_campaign",title="지역 축제",start_date=data["start_date"],end_date=data["end_date"])
        self.assertEqual(card.proposal(ZoneInfo("Asia/Seoul"))["ends_at"],"2026-12-28T00:00:00+09:00")

    def test_intent(self):
        for expected,messages in {
            "advice":["할인 쿠폰 만드는 거 어때?","적절한 할인 쿠폰 추천해줘.","쿠폰 만들 필요가 있을까?","쿠폰 만드는 것이 수익성에 도움이 될까?"],
            "prepare":["할인 쿠폰 만들어줘.","할인 쿠폰 만들고 싶어.","쿠폰 등록하려고 하는데.","새로운 캠페인을 등록하고 싶어.","단골 대상 행사를 준비해 주세요"],
            "mixed":["매출 분석하고 적절한 쿠폰도 만들어줘.","할인 효과를 분석하고 쿠폰도 만들어줘."],
            "no_write":["쿠폰은 만들지 말고 분석만 해줘.","후기는 수정하지 말고 조회만 해줘."]}.items():
            for text in messages:
                self.assertEqual(workflow.intent(text),expected,text)

    def test_new_reservation_boundary(self):
        history=[dict(role="assistant",read_views=[dict(kind="reservation_floor_plan",store_id="s",party_size=2,
            timezone="Asia/Seoul",scheduled_start="2026-12-15T13:00:00+09:00")])]
        for status in ("completed","cancelled","expired","changed","failed","pending"):
            h=history+[dict(role="assistant",booking_state=status,_slots=dict(action="create_reservation",approval="pending"))]
            values=slots.booking("왕큰순대국 내일 2명 예약해줘",h,"s","Asia/Seoul")
            self.assertNotIn("requested_time",values)
            self.assertEqual(slots.booking("내일 오후 6시 2명 예약해줘",h,"s","Asia/Seoul")["requested_time"],"18:00")
            if status!="pending":
                self.assertFalse(agent.customer_read_context(h))
                self.assertEqual(slots.previous_booking(h,"s"),{})
            else:
                self.assertEqual(slots.booking("3명으로 바꿔줘",h,"s","Asia/Seoul")["requested_time"],"13:00")
                self.assertNotIn("requested_time",slots.booking("시간을 다시 선택할게",h,"s","Asia/Seoul"))

    def test_period_boundaries(self):
        for today in [date(2026,12,14),date(2028,3,31),date(2027,1,1)]:
            old,new,matching=workflow.periods(today)
            self.assertEqual(old[2]+timedelta(days=1),new[1])
            self.assertEqual(new[2],today)
            self.assertEqual(matching[2].day,min(today.day,old[2].day))
        def read(name,args,*rest):
            p={k:args[k] for k in ("start_date","end_date")}
            current=[] if p["end_date"].endswith("30") else [dict(currency="KRW",paid_amount="0.00",refund_amount="0",net_amount="0.00")]
            return dict(status="ok",current=current,period=p,segments=[],hourly_arrivals=[],guest_count=0,visit_count=0)
        with patch.object(harness,"dispatch",side_effect=read) as call:
            report=workflow.calendar_comparison(None,None,date(2026,12,14),harness.Budget(),orders=False,visits=False)
        self.assertEqual(call.call_count,3)
        self.assertIn("기록 없음",report["answer"])
        self.assertIn("0원",report["answer"])
        self.assertNotIn("%",report["answer"])

    def test_input_view_never_requests_private_target(self):
        state=dict(tool=slots.PREVIEW,action="register_pos_arrival",
                   missing=["request.party_size","request.contact_name","request.customer_id"])
        self.assertEqual(slots.input_view(state)["inputs"],[dict(label="인원",type="number")])
        self.assertFalse(slots.input_view(dict(state,valid=True)))
        self.assertFalse(slots.input_view(dict(state,action="create_reservation")))

    def test_distinct_monthly_peaks(self):
        def read(name,args,*rest):
            return dict(status="ok",current=[],period=dict(start_date=args["start_date"],end_date=args["end_date"]),
                segments=[dict(bucket=10,orders=1,units="17.000",currency="KRW")],
                hourly_arrivals=[dict(hour=13,guest_count=2,visit_count=1)],visit_count=1,guest_count=2)
        with patch.object(harness,"dispatch",side_effect=read):
            report=workflow.calendar_comparison(None,None,date(2026,12,14),harness.Budget(),orders=True,visits=True)
        for term in ["최다 10시 1건","최다 13시 2명","판매 17개","2026-11-14"]:
            self.assertIn(term,report["answer"])
