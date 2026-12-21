import unittest
from eatlog_api.domains.ai import contacts, privacy, public_provider


REGISTERED = contacts.Contacts(names="이해솔 미래 강민이나 민정이나 정민이나 류이나 사랑 한새봄 서라온 한결 홍길동 이진우 이서준 가상인 김가상".split())


class MerchantBoundaryTests(unittest.TestCase):
    def test_contacts_are_not_exported(self):
        scope = contacts.Contacts(names=["가상인"])
        self.assertEqual(scope.model_dump(), {})
        self.assertNotIn("가상인", repr(scope))
        for text in ("신제품 매출 12만 원", "신제품 원가: 1,200원", "신제품 인건비, 유지비"):
            self.assertEqual(scope.spans(text), ())

    def test_prior_analysis_does_not_hide_later_person(self):
        first = "얼음컵과 고객 취향을 함께 고려해 주문량을 조절하세요."
        mixed = first + " 미래 고객 반응을 확인하세요."
        with contacts.scope(REGISTERED):
            b = privacy.ModelBoundary()
            for result in (b.responses({"input":[{"role":"user","content":mixed}]})["input"][0]["content"],
                           b.display(mixed), b.display({"measure":mixed})["measure"],
                           b.report_input({"conversation":[{"role":"assistant","text":mixed}]})
                           ["conversation"][0]["text"]):
                self.assertTrue(result.startswith(first))
                self.assertNotIn("미래", result)

    def test_business_prose_with_and_without_private_fields(self):
        for text in ("최근 30일(2026년 11월 22일~12월 21일) 순대국 매출 180만 원을 기준으로, 30% 증가 목표는 234만 원입니다.",
                     "현재 자료만으로는 서빙로봇과 직원 추가 중 어느 쪽이 더 경제적인지 단정할 수 없습니다. 인건비, 유지비를 비교하세요.",
                     "서빙로봇과 직원 추가 중 하나를 선택하세요."):
            with self.subTest(text=text), contacts.scope(REGISTERED):
                b = privacy.ModelBoundary()
                self.assertEqual(b.display({"answer":text,"measure":text}), {"answer":text,"measure":text})
                self.assertEqual(b.responses({"input":text})["input"], text)
                self.assertEqual(b.report_input({"conversation":[{"role":"assistant","text":text}]})
                                 ["conversation"][0]["text"], text)
        mixed = "서빙로봇과 직원 추가 중 하나를 선택하세요. 고객 연락처: 김가상 010-0000-1234"
        for value in (privacy.ModelBoundary().display(mixed), privacy.ModelBoundary().responses({"input":mixed})["input"]):
            self.assertIn("서빙로봇과 직원 추가", value)
            self.assertNotIn("김가상", value)
            self.assertNotIn("010-0000-1234", value)

    @contacts.scope(REGISTERED)
    def test_assistant_address_preserves_query_but_not_private_tail(self):
        for text in ("잇로그야", "잇로그야!", "잇로그야 안녕", "잇로그님", "잇로그야 오늘 매출", "어이", "똑똑"):
            b = privacy.ModelBoundary()
            content = b.minimize_text(text, query=True)
            wire = b.responses({"input":[{"role":"user", "content":content}]})
            self.assertEqual(wire["input"][0]["content"], text)
        privacy.check_merchant_input("잇로그야", previous_views=[{"kind":"store_customers"}])
        mixed = "잇로그야 김가상 고객 예약 010-1234-5678"
        value = privacy.ModelBoundary().minimize_text(mixed, query=True)
        self.assertTrue(value.startswith("잇로그야 "))
        self.assertNotIn("김가상", value)
        self.assertNotIn("1234-5678", value)

    def test_reference_never_visible_even_without_crm_views(self):
        from eatlog_api.domains.ai import presentation
        ref = "인물_fe6165a6d293"
        for field in ("answer", "content", "analysis_text"):
            for suffix in ("에 대해 무엇을 도와드릴까요?", " 고객의 예약입니다.", " 직원입니다."):
                result = presentation.visible({field:ref + suffix})
                self.assertNotIn(ref, result[field])
                self.assertNotIn("고객 고객", result[field])

    def test_direct_merchant_scope_reuses_existing_scan_and_resets_after_call(self):
        @contacts.merchant_scope
        def inspect(message, history, mode):
            return contacts.current()

        with contacts.scope(None):
            direct = inspect("검토", [], "merchant")
            self.assertIsInstance(direct, contacts.Contacts)
            self.assertIsNone(contacts.current())
            self.assertIsNot(inspect("검토", [], "merchant"), direct)
            with contacts.scope(direct):
                self.assertIs(inspect("검토", [], "merchant"), direct)

    def test_prose_and_private_records_across_channels(self):
        cases = ["서빙로봇 도입이 직원 한 명 추가 채용보다 경제적인지 비교하세요.",
                 "가격 변경에 따른 고객 반응은 확인되지 않았습니다.",
                 "객단가 개선은 고객 선택에 달려 있습니다.",
                 "진열대를 옮기면서 직원 동선이 달라질 수 있습니다."]
        for scan in (None, REGISTERED):
            with contacts.scope(scan):
                b = privacy.ModelBoundary()
                for line in cases:
                    self.assertEqual(b.responses({"input":line})["input"],line)
                    self.assertEqual(b.display({"measure":line}),{"measure":line})
                    self.assertEqual(b.report_input({"conversation":[{"role":"assistant","text":line}]})
                                     ["conversation"][0]["text"],line)
                private = "김가상 고객 예약"
                self.assertNotIn("김가상",b.display(private))
                self.assertNotIn("김가상",b.responses({"input":private})["input"])
                self.assertNotIn("김가상",privacy.public_request(private))

    def test_partial_compound_is_never_a_blanket_public_exemption(self):
        for name in ("김가상","한가상","최가상"):
            with contacts.scope(contacts.Contacts(names=[name])):
                self.assertNotIn(name,privacy.public_request(name+"에 대해 인터넷에서 찾아봐"))
        with contacts.scope(contacts.Contacts(names=["용기회수"])):
            self.assertNotIn("용기회수",privacy.public_request("용기회수 고객 연락처"))

    def test_unmarked_label_does_not_seed_cross_message_alias(self):
        with contacts.scope(REGISTERED):
            for question in ("직원 이름 알려줘", "직원 이름은 알려줘", "직원 이름 보여줘", "직원 이름 변경할 수 있어?",
                             "고객 이름 조회해줘", "직원 이름 알려주세요"):
                with self.subTest(question=question):
                    b = privacy.ModelBoundary()
                    privacy.check_merchant_input(question)
                    rows = [{"role":"user", "content":question}, {"role":"user", "content":"매출도 알려줘"}]
                    self.assertEqual(b.responses({"input":rows})["input"], rows)
                    self.assertEqual(b.display(question), question)
                    self.assertEqual(b.report_input({"conversation":[{"role":"user", "text":question}]})
                                     ["conversation"][0]["text"], question)
            for name in ("한새봄", "이서준", "사랑", "가상인"):
                self.assertNotIn(name, privacy.ModelBoundary().minimize_text("직원 이름 " + name, query=True))
            for label in ("직원 이름: ", "직원 이름은 '", "성명: ", "고객명: "):
                self.assertNotIn("알려줘", privacy.ModelBoundary().minimize_text(label + "알려줘", query=True))

    def test_registered_name_is_scoped_to_occurrence(self):
        with contacts.scope(contacts.Contacts(names=["미래", "지원"])):
            b = privacy.ModelBoundary()
            for text in ("미래", "미래 고객 조회", "미래한테 알림 보내", "고객명: 미래", "미래 예약 확인"):
                self.assertNotIn("미래", b.minimize_text(text, query=True))
            for text in ("미래 수요 예측", "고객의 미래 가치를 비교", "미래형 매장 운영", "지원 비용을 계산해줘"):
                self.assertEqual(b.minimize_text(text, query=True), text)
                self.assertEqual(privacy.public_request(text), text)
                self.assertEqual(b.display({"action":text}), {"action":text})
                self.assertEqual(b.report_input({"conversation":[{"role":"assistant","text":text}]})
                                 ["conversation"][0]["text"], text)
            mixed = "미래 직원과 미래 수요를 비교해줘"
            wire = b.responses({"input":[{"role":"user","content":mixed}]})["input"][0]["content"]
            self.assertRegex(wire, r"^인물_[a-f0-9]{12} 직원과 미래 수요를 비교해줘$")
            self.assertNotIn("미래", privacy.ModelBoundary().minimize({"staff_name":"미래"}).values())
            self.assertNotIn("미래", privacy.public_request("미래 고객 조회"))

    def test_registered_collisions_do_not_require_metric_vocabulary(self):
        with contacts.scope(contacts.Contacts(names=["지연", "유지", "수정", "봄", "진주", "지원"])):
            b = privacy.ModelBoundary()
            for text in ("지연", "유지 고객 조회", "수정 직원 권한", "봄에게 연락해줘",
                         "진주 예약 확인", "지원 근무표", "지원의 쿠폰", "지원 좀 찾아줘", "지원 출근 기록"):
                self.assertNotIn(text.split()[0][:2], b.minimize_text(text, query=True))
            for text in ("배송 지연이 늘었어", "현행 유지가 유리할까?", "수정과 가격을 올릴까?",
                         "봄 한정 디저트", "진주역 식당 추천", "정부 지원 사업을 찾아줘"):
                with self.subTest(text=text):
                    request = {"input":[{"role":"user","content":text}]}
                    self.assertEqual(b.responses(request)["input"][0]["content"], text)
                    self.assertEqual(b.display(text), text)

    def test_registered_topic_is_private_without_role(self):
        with contacts.scope(contacts.Contacts(names=["가상인"])):
            for line in ("가상인은 단골이야", "가 상 인을 찾고 있어", "가상인이랑 얘기했어"):
                boundary = privacy.ModelBoundary()
                self.assertNotIn("가상인", boundary.responses({"input":line})["input"].replace(" ", ""))
                self.assertNotIn("가상인", boundary.display(line).replace(" ", ""))
                self.assertFalse(privacy.public_request(line))

    def test_request_isolation(self):
        with contacts.scope(contacts.Contacts(names=["이해솔"])):
            self.assertNotIn("이해솔", privacy.ModelBoundary().minimize_text("이해솔", query=True))
        with contacts.scope(contacts.Contacts()):
            self.assertEqual(privacy.ModelBoundary().minimize_text("이해솔", query=True), "이해솔")

    def test_registered_contacts_and_transmission_boundaries(self):
        with contacts.scope(REGISTERED):
            privacy.check_merchant_input("대기 고객님 목록")
            self.assertEqual(privacy.ModelBoundary().minimize_text("대기 고객님 목록", query=True), "대기 고객님 목록")
            for text in ("대기 고객 목록", "방문한 고객님 목록", "예약한 고객님 목록", "대기중인 고객님 목록 보여줘", "대기 중인 고객님 목록", "호출 중인 고객님들", "재고나 고객 수", "상품이나 고객", "여력이나 고객", "재구매 고객 유지",
                         "선택한 색상이나 고객 반응을 함께 기록하세요.", "포장이나 회원 만족도를 비교하세요.",
                         "원단이나 고객 반응을 점검합니다.", "배송이나 고객 응대", "환불이나 고객 문의",
                         "포장 방식 변경과 직원 추천", "직원 명단 보여줘", "할인도 직원 추가 고용도",
                         "수원시청역 순대국 메뉴 가격", "주문대 위치를 바꾸면 고객 대기 시간이 짧아질까?"):
                with self.subTest(text=text):
                    privacy.check_merchant_input(text)
                    wire = {"input": [{"role": "user", "content": text}]}
                    self.assertEqual(privacy.ModelBoundary().responses(wire), wire)
            for name in ("강민이나", "민정이나", "정민이나", "류이나", "미래", "사랑"):
                text = name + " 고객 반응을 확인하세요."
                self.assertNotIn(name, privacy.ModelBoundary().minimize_text(text, query=True))
            for name, text in (("한새봄", "한새봄"), ("서라온", "서라온의 이용 내역"),
                               ("한 결", "한 결 직원 조회"), ("홍길동", "홍길동 직원 권한"),
                               ("사랑", "사랑 고객 반응을 확인하세요."),
                               ("이 진 우", "이 진 우 고객 전화"),
                               ("한새봄", "직원 추천과 한새봄 고객 방문을 비교"),
                               ("이서준", "업무 관련 질문입니다. " * 50 + "이서준 직원 조회")):
                with self.subTest(name=name):
                    wire = privacy.ModelBoundary().responses({"input": [{"role": "user", "content": text}]})
                    self.assertNotIn(name, str(wire))
                    self.assertNotIn(name, privacy.public_request(text))
            self.assertTrue(public_provider._public_query("수원시청역 순대국 메뉴 가격"))
            self.assertFalse(public_provider._public_query("한새봄 고객 전화 010-0000-1234"))
