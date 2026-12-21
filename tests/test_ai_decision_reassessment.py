"""Counterfactual tests for the decision path. No network or live data."""
import unittest

from test_ai_decision_support import BASE, PILOT, evaluate, finalize
from eatlog_api.domains.ai import business_decision as b, economic_analysis as economy


class Reassessment(unittest.TestCase):
    def setUp(self):
        from eatlog_api.domains.ai import contacts
        # Simulate the store-scoped lookup performed before a merchant turn.
        self.enterContext(contacts.scope(contacts.Contacts(names="김가상".split())))

    def test_distinct_controls_do_not_displace_model_selection(self):
        result=evaluate("운영 조건 비교",alternatives=[BASE,dict(BASE,action="현행 영업일 유지"),PILOT])
        self.assertEqual(b.selectable(result),[0,1,2,3])
        self.assertEqual(b.reasoning_input(result)["economic_analysis"][-1]["result"]["baseline_options"],[1,2])
        self.assertIsNone(result["validation"]["baseline"])
        b.resolve_choice(result,3,"")
        self.assertEqual(b.choice_view(result)["recommendation"],PILOT["action"])
        self.assertEqual(result["action_plan"]["rollback"],PILOT["stop_condition"])

    def test_menu_mention_does_not_select_unrequested_pos_reads(self):
        def reads(**kwargs):
            plan=b.DecisionPlan(goal="설명 개선",proposal="메뉴 설명",menu_name="가상제품",**kwargs)
            decision=b.Decision(plan, "상품 소개", [])
            return [n for n,_ in decision.menu_reads({b.MENU,b.POS})]
        self.assertEqual(reads(),[])
        self.assertEqual(reads(evidence_tools=[b.MENU]),[b.MENU])
        self.assertEqual(reads(price_question="assess"),[b.MENU,b.POS])

    def test_legacy_price_prose_binds_real_fields_without_losing_advice(self):
        from eatlog_api.domains.ai import presentation, privacy
        boundary = privacy.ModelBoundary()
        facts = dict(registered_price=150000, pos_units_before_refunds=12, item_record={"orders":8},
                     catalog_reference=dict(test_stores=4, stores=4, mean=10625, own_to_mean=14.12))
        def render(text):
            return presentation.price_appraisal(text, boundary, facts=facts)
        advice = "가상 비교 표본 평균이 10,625원이므로 가격 인하를 권합니다."
        for line in (advice, "판매 수량은 12개입니다.", "메뉴 주문 건수는 8건입니다.", "하지만 인상에 반대합니다."):
            self.assertEqual(render(line),line)
        for line in (advice.replace("10,625","11,000"),advice.replace("가상 ",""),
                     "판매 수량은 8개입니다.","메뉴 주문 건수는 12건입니다.","전체 판매량은 12개입니다.",
                     "전국 평균은 10,625원입니다.","판매 수량은 12건입니다."):
            self.assertFalse(render(line),line)
        self.assertEqual(render("판매 수량은 8개입니다. " + advice),advice)

    def test_price_grounding_preserves_qualitative_part_and_drops_orphan(self):
        from eatlog_api.domains.ai import presentation,privacy,external_search
        boundary=privacy.ModelBoundary()
        line="일반 한 그릇에 15만원이라면 선택 부담이 큽니다."
        self.assertEqual(presentation.price_appraisal(line+" 전국 평균은 9천원입니다.",boundary,150000),line)
        self.assertFalse(presentation.price_appraisal(line,boundary,120000))
        self.assertEqual(boundary.minimize_text("가격을 낮추지 않고 고객 반응 확인"),"가격을 낮추지 않고 고객 반응 확인")
        answer=external_search.unavailable_answer({"cause":"insufficient"},
            "전국 가격은 8천원입니다. 이는 이익이 아닙니다. 구성을 검토하세요.",True)
        self.assertNotIn("이는",answer)
        self.assertIn("구성을",answer)

    def test_model_scope_and_substitution_are_not_inferred_from_action_or_goal(self):
        result=evaluate("가격 검토",price_question="raise",alternatives=[
            dict(PILOT,scope="review",action="현재 가격 유지",substitution=False),
            dict(PILOT,substitution=True),dict(BASE)])
        state=b.synthesis_evidence(result)
        self.assertEqual([a["scope"] for a in state["alternatives_as_hypotheses"]],["review","pilot","baseline"])
        stages={s["stage"]:s["result"] for s in state["economic_analysis"]}
        self.assertIs(stages["소비자 선택"][0]["substitution"],False)
        self.assertIs(stages["소비자 선택"][1]["substitution"],True)
        self.assertIsNone(stages["소비자 선택"][2].get("substitution"))
        self.assertEqual(stages["게임이론"]["substitution_options"],[2,3])
        self.assertEqual(stages["행동경제학"][1]["check"],PILOT["measure"])

    def test_explicit_model_segments_win_over_keyword_defaults(self):
        result=evaluate("평일과 비교해줘",pos_dimension="weekday",buckets=[6,7])
        self.assertEqual(result["scope"]["buckets"],[6,7])
        result=evaluate("점심 메뉴 이름만 바꾸면?",pos_dimension=None)
        self.assertIsNone(result["scope"]["dimension"])

    def test_single_baseline_and_review(self):
        result=evaluate("현재 조건 평가",price_question="compare",market_basis="local_offer",
                        alternatives=[dict(BASE,action="현재 가격 유지"),dict(PILOT,scope="review",action="구성 평가")])
        self.assertEqual([a["scope"] for a in result["alternatives_as_hypotheses"]],["baseline","review"])
        self.assertEqual(b.selectable(result),[0,1,2])
        self.assertEqual(b.match_step(result,1,"review"),0)  # Never infer a different choice.
        self.assertEqual(b.match_step(result,2,"review"),2)
        self.assertEqual(b.match_step(result,2,"defer"),0)
        self.assertEqual(b.match_step(result,2,"pilot"),0)
        self.assertEqual(b.match_step(result,0,"review"),0)

    def test_reprice_direction_clears_stale_offer_and_suppresses_no_change(self):
        for intent in ("lower","compare","assess"):
            prior=dict(menu_name="제품",price_question="raise",inputs=dict(proposed_price=210000,discount=10,unit_cost=80000))
            result=evaluate("다시 평가", [dict(role="assistant",_slots=dict(decision=prior))],
                            price_question=intent,continuation=True,reuse_inputs=["unit_cost"])
            self.assertIsNone(result["price_scenario"])
            self.assertIsNone(result["price_change"])
            self.assertEqual(result["inputs"]["unit_cost"],80000)
        same=evaluate("15만원",proposed_price="15만원",price_question="raise",
                      alternatives=[BASE,dict(PILOT,trial_price="15만원")])
        self.assertIsNone(same["price_scenario"])
        self.assertNotIn("trial_basis",same["alternatives_as_hypotheses"][1])
        cost=evaluate("15만원 3만원 4만원",proposed_price="15만원",unit_cost="3만원",new_unit_cost="4만원")
        self.assertIsNotNone(cost["price_scenario"])

    def test_numeric_alias_cannot_be_redacted_as_phone(self):
        from unittest.mock import patch
        from eatlog_api.domains.ai import presentation,privacy
        boundary=privacy.ModelBoundary()
        with patch.object(privacy,"uuid4") as token:
            token.return_value.hex="a01012345678eeeeeeeeeeeeeeeeeeee"
            masked=boundary.minimize_text("김가상 고객 유지")
        self.assertRegex(masked,r"^인물_[a-f0-9]{12} 고객 유지$")
        self.assertEqual(boundary.minimize_text(masked),masked)
        self.assertEqual(presentation.decision_prose(masked),"고객 유지")
        self.assertNotIn("01012345678",boundary.minimize_text("인물_a01012345678"))

    def test_masked_modifier_never_restores_identity(self):
        from eatlog_api.domains.ai import presentation,privacy
        boundary=privacy.ModelBoundary()
        boundary.minimize_text("고객 이름: 김가상")
        card=presentation.clean_decision(boundary.minimize({"cost_or_risk":"재료 관리 김가상","measure":"김가상 고객 방문"}))
        self.assertEqual(card,dict(cost_or_risk="재료 관리",measure="고객 방문"))
        self.assertNotIn("김가상",boundary.minimize_text("김가상 고객"))
        self.assertFalse(presentation.price_appraisal("전국 평균의 두 배입니다.",boundary))
        self.assertFalse(presentation.price_appraisal("경쟁점 500원입니다.",boundary))
        self.assertTrue(presentation.price_appraisal("등록가가 1인분 기준이라면 부담이 큽니다.",boundary,8000))
        self.assertFalse(presentation.price_appraisal("등록가가 전국 평균보다 높습니다.",boundary,8000))

    def test_direction_and_hold_are_model_choices(self):
        for proposal in ("단가 인상", "단가 인하"):
            for index in (0, 1):
                result=evaluate(proposal,proposal=proposal,market_basis="local_offer")
                answer="현행 가격 유지를 검토합니다. 다른 메뉴로 옮겨갈 수 있습니다."
                text, card = finalize(result, answer, (index,None), failed=True)
                self.assertEqual(text,answer)
                self.assertEqual(card["selected_index"],index)
                self.assertIn(card["reason"],text)
                self.assertIn("status_quo", b.reasoning_input(result)["economic_analysis"][-1]["result"])

    def test_observation_is_not_a_trial_stop_or_a_server_recommendation(self):
        for choice in (None, (0,None), (99,None), (True,None)):
            result=evaluate("20만원",proposed_price="20만원")
            self.assertTrue(result["price_change"])
            line="인상에 반대합니다. 12개 판매만으로는 수요가 검증되지 않아 현재 가격부터 재검토하세요."
            text,card=finalize(result,line,choice)
            self.assertEqual(text,line)
            self.assertIsNone(card["recommendation"])
            self.assertIsNone(card["experiment"])
            self.assertEqual(card["selected_index"],0)

    def test_selected_trial_preserves_observation_and_model_judgment(self):
        result=evaluate("20만원",proposed_price="20만원")
        line="전면 인상에 반대합니다. 12개 판매만으로는 수요가 검증되지 않아 일부 구간만 시험하세요."
        text,card=finalize(result,line,(2,None))
        self.assertEqual(text,line)
        self.assertEqual(card["selected_index"],2)
        self.assertIsNotNone(card["experiment"])

    def test_unspecified_price_stresses_volume_without_predicting_demand(self):
        result=evaluate("가격을 조정할까요?",market_basis="local_offer")
        loss=result["one_unit_loss"]
        self.assertEqual(loss,dict(units=12,remaining=11,list_revenue=1800000,minimum_krw=163637))
        stage=b.reasoning_input(result)["economic_analysis"][4]["result"]
        self.assertEqual(stage["one_unit_loss"],loss)
        self.assertIsNone(stage["observed_elasticity"])
        answer="판매 수량만으로 인상 후 수요를 예측할 수 없습니다."
        self.assertEqual(finalize(result,answer)[0], answer)
        self.assertIsNone(result["price_scenario"])

    def test_stress_does_not_invent_units_or_override_quoted_price(self):
        for q in (None,0,1,"2.5"):
            self.assertIsNone(evaluate("가격 검토",units=q,market_basis="local_offer")["one_unit_loss"])
        self.assertIsNone(evaluate("20만원",proposed_price="20만원",market_basis="local_offer")["one_unit_loss"])
        self.assertIsNone(evaluate("가격 검토")["one_unit_loss"])
        self.assertEqual(b._one_unit_loss(dict(registered_price="7100.00"),
            dict(buckets=[],units=4))["minimum_krw"],9467)

    def test_change_cost_only(self):
        def run(cost):
            return evaluate("20만원 8만원 "+cost, proposed_price="20만원",
                            unit_cost="8만원",new_unit_cost=cost)
        cheap, expensive = run("6만원"),run("19만원")
        self.assertIsNone(cheap["validation"]["recommended_trial"])
        self.assertIn(2, b.selectable(expensive))
        self.assertIn("84개", b.choice_view(expensive)["options"][1]["cost_or_risk"])
        gaps = b.reasoning_input(expensive)["economic_analysis"][-1]["result"]["tradeoffs"]
        self.assertTrue(any(gap.get("goals_diverge") for gap in gaps))
        b.resolve_choice(cheap,2,"제한 시험")
        self.assertEqual(cheap["validation"]["recommended_trial"],PILOT["action"])
        self.assertEqual(cheap["action_plan"]["volume_buffer"],3)
        self.assertIn("6개",cheap["action_plan"]["success"])
        self.assertIsNone(expensive["validation"]["recommended_trial"])
        self.assertIsNone(expensive["action_plan"])
        self.assertEqual(b.reasoning_input(expensive)["price_scenario"]["contribution_required_units"],84)
        self.assertEqual(cheap["price_scenario"]["required_units"],expensive["price_scenario"]["required_units"])

    def test_serialized_units_preserve_original(self):
        result=evaluate("20만원",units="12.000",proposed_price="20만원")
        b.resolve_choice(result,2,"한정 시험")
        self.assertEqual(result["action_plan"]["volume_buffer"],3)
        self.assertEqual(result["verified_facts"]["pos_units_before_refunds"],"12.000")

    def test_selected_pilot_retains_its_thresholds_and_can_be_deferred(self):
        result=evaluate("20만원",units="12.000",proposed_price="20만원")
        self.assertIsNone(result["action_plan"])
        index=next(i for i,r in enumerate(result["alternatives_as_hypotheses"],1) if r["scope"]=="pilot")
        b.resolve_choice(result,index,"한정 시험")
        self.assertEqual(result["action_plan"]["trial"],PILOT["action"])
        b.resolve_choice(result,0,"판단 보류")
        self.assertIsNone(result["action_plan"])
        self.assertIsNone(result["validation"]["recommended_trial"])

    def test_switch_trial_and_recover(self):
        plan=b.DecisionPlan(goal="이익",proposal="판매조건",menu_name="제품",unit_cost="100원",
            new_unit_cost="200원",alternatives=[BASE,dict(PILOT,action="첫 시험",trial_price="350원"),
                                               dict(PILOT,action="둘째 시험",trial_price="500원")])
        d=b.Decision(plan,"100원 200원 350원 500원",[])
        d.observe(b.MENU,dict(status="ok",menus=[dict(name="제품",price=300,currency="KRW",is_active=True)]))
        d.observe(b.POS,dict(status="ok",popular_menu=[dict(name="제품",quantity=30,currency="KRW")]))
        d.observe("external_public_search",dict(status="ok",conflicting_metrics=["지표"],public_evidence=[]))
        out=d.evaluate()
        self.assertIsNone(out["validation"]["recommended_trial"])
        b.resolve_choice(out,3,"둘째 시험")
        self.assertEqual(out["validation"]["recommended_trial"],"둘째 시험")
        self.assertIn("첫 시험",out["validation"]["reconsidered"])
        b.resolve_choice(out,2,"수요 증가를 검증하는 조건부 시험")
        self.assertIn("40개",out["action_plan"]["success"])
        self.assertIn("40개",b.choice_view(out)["options"][1]["prerequisite"])
        from eatlog_api.domains.ai import workflow
        history = [dict(role="assistant",read_views=[b.choice_view(out)])]
        self.assertFalse(workflow.campaign_draft("1안으로 쿠폰 만들어줘",history,None,None,
            form=dict(operation="new",coupon=True,analyze=False,terms_quote="1안"))["read_views"])
        self.assertEqual(b.reasoning_input(out)["validation"]["conflicting_metrics"],["지표"])
        stages=[s["result"] for s in out["economic_analysis"]]
        self.assertTrue(stages[0]["market_uncertain"])
        self.assertTrue(stages[1]["test_without_growth"])
        self.assertEqual(stages[2][1]["test_units"],30)
        self.assertEqual(stages[3][1]["check"],stages[4]["conditional_tests"][0]["monitor"])
        self.assertEqual(stages[6]["reconsidered"],stages[7]["reconsidered"])
        d.observe(b.MENU,dict(status="ok",menus=[dict(name="제품",price=240,currency="KRW",is_active=True)]))
        self.assertFalse(d.evaluate()["validation"]["reconsidered"])

    def test_coupon_uses_own_margin(self):
        trial=dict(PILOT,coupon_amount=500,coupon_minimum=4000,comparison_period="월",
                   incremental_period_cost="6000원",incremental_unit_margin="1500원")
        for options in ([trial,BASE],[BASE,trial]):
            result=evaluate("6000원 1500원",alternatives=options)
            row=next(r for r in result["alternatives_as_hypotheses"] if r["scope"]=="pilot")
            self.assertEqual(row["incremental_units_to_cover_cost"],6)
            self.assertEqual(row["coupon_exposure"]["new_orders_to_cover_fixed_only"],6)

    def test_market_sample_is_context_not_a_price_ceiling(self):
        for explicit in (True, False):
            trial = dict(PILOT,trial_price="16000원")
            if not explicit:
                trial.pop("scope")
            plan=b.DecisionPlan(goal="수익",proposal="가격 실험",menu_name="강습권",
                                market_basis="local_offer",price_question="raise",proposed_price="16000원",
                                alternatives=[BASE,trial])
            d=b.Decision(plan,"16000원으로 시험하려면?",[])
            d.observe(b.MENU,dict(status="ok",menus=[dict(name="강습권",price=12000,currency="KRW",is_active=True)]))
            d.observe(b.POS,dict(status="ok",popular_menu=[dict(name="강습권",quantity=12,currency="KRW")]))
            d.benchmark=dict(own=12000,high=13000,rows=[dict(price=12500),dict(price=13000)])
            out=d.evaluate()
            model=b.reasoning_input(out)
            self.assertEqual(model["market_limit"],"proposal_above_sample")
            self.assertIn(trial["action"],model["economic_analysis"][5]["result"]["above_sample"])
            self.assertEqual(model["selectable_options"],[0,1,2])
            self.assertIsNone(out["validation"]["recommended_trial"])
            b.resolve_choice(out,2,"구성 차이를 설명할 수 있을 때만 시험")
            self.assertEqual(out["action_plan"]["volume_buffer"],3)
            b.resolve_choice(out,0,"수요 근거 부족")
            self.assertIsNone(out["action_plan"])

    def test_loss_warning_survives_model_selection(self):
        out=evaluate("900원 원가 1200원",unit_cost="1200원",
                     alternatives=[BASE,dict(PILOT,trial_price="900원")])
        self.assertEqual(b.metrics.answer_values(out)["trial_2.effective_price"],"900원")
        self.assertIn(2,b.selectable(out))
        b.resolve_choice(out,2,"손실이 발생하는 시험")
        self.assertEqual(out["validation"]["selected_index"],2)
        self.assertIn("공헌이익",out["validation"]["reconsidered"][PILOT["action"]])

    def test_payback_horizon(self):
        option=dict(PILOT,investment="120만원",periodic_cash="10만원",comparison_period="월")
        for months in (8,12):
            out=evaluate(f"120만원 10만원 {months}개월",alternatives=[dict(option,target_periods=months)])
            self.assertIsNone(out["action_plan"])
            self.assertIn(1,b.selectable(out))
            self.assertEqual("prerequisite" in out["alternatives_as_hypotheses"][0],months==8)
            if months==12:
                b.resolve_choice(out,1,"한정 시험")
                self.assertIsNotNone(out["action_plan"])

    def test_no_general_veto_for_non_increase(self):
        result=evaluate("14만원",market_basis="local_offer",
            alternatives=[BASE,dict(PILOT,trial_price="14만원")])
        b.resolve_choice(result,2,"가격 조정 시험")
        self.assertEqual(result["validation"]["recommended_trial"],PILOT["action"])
        self.assertIn("comparable_local_offers",result["missing_data"])
        self.assertIsNone(result["market_sample"])

    def test_fixed_cost_alone_is_not_promotion_spend(self):
        text="평일 전체 고객 10% 할인. 객단가 15000원 고객당 변동비 6000원 기존 고객 40명 추가 고정비 0원 예산 "
        for amount in (71999,72000):
            out=economy.PromotionAnalysis(text+str(amount)+"원",dict(discounts=["10%"],budget=str(amount)+"원",
                spend_per_guest="15000원",cost_per_guest="6000원",existing_guests="40명",fixed_cost="0원",all_guests_quote="전체 고객")).evaluate()
            option=out["choice_and_behavior"][1]
            self.assertEqual(option["contribution_scenario"]["expense_at_floor"],72000)
            self.assertNotIn("decision",option)
            self.assertEqual(option.get("constraint"),"minimum_spend_exceeds_budget" if amount<72000 else None)
