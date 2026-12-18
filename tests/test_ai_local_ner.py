"""Run real inference when the pinned Korean model is provisioned."""
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from eatlog_api.domains.ai import local_ner, privacy, public_provider


class MerchantBoundaryTests(unittest.TestCase):
    @unittest.skipUnless(local_ner.ROOT.is_dir(), "Install optional merchant NER assets")
    def test_unmarked_label_does_not_seed_cross_message_alias(self):
        with local_ner.scope(local_ner.Scan()):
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

    @unittest.skipUnless(local_ner.ROOT.is_dir(), "Install optional merchant NER assets")
    def test_registered_name_is_scoped_to_occurrence(self):
        with local_ner.scope(local_ner.Scan(["미래", "지원"])):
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

    @unittest.skipUnless(local_ner.ROOT.is_dir(), "Install optional merchant NER assets")
    def test_registered_collisions_do_not_require_metric_vocabulary(self):
        with local_ner.scope(local_ner.Scan(["지연", "유지", "수정", "봄", "진주", "지원"])):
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

    def test_registered_match_without_complete_coverage_stays_private(self):
        def partial(text, ordinary):
            ordinary.add(0)
            return []
        with patch.object(local_ner, "_detect", side_effect=partial):
            scan = local_ner.Scan(["지원"])
            self.assertEqual(scan.spans("지원 사업"), ((0, 2),))
            self.assertFalse(scan.ordinary_use("지원 사업", 0, 2))

    def test_runtime_failure_never_releases_raw_input(self):
        previous = local_ner.current()
        with local_ner.scope(local_ner.Scan()), patch.object(local_ner, "_detect", side_effect=RuntimeError):
            with self.assertRaises(HTTPException) as error:
                privacy.check_merchant_input("고객 검색")
            self.assertEqual(error.exception.status_code, 503)
        self.assertIs(local_ner.current(), previous)

    def test_request_cache_and_isolation(self):
        with patch.object(local_ner, "_detect", return_value=[]) as detect:
            with local_ner.scope(local_ner.Scan(["이해솔"])):
                for _ in range(2):
                    self.assertNotIn("이해솔", privacy.ModelBoundary().minimize_text("이해솔", query=True))
                self.assertEqual(detect.call_count, 1)
            with local_ner.scope(local_ner.Scan()):
                self.assertEqual(privacy.ModelBoundary().minimize_text("이해솔", query=True), "이해솔")

    @unittest.skipUnless(local_ner.ROOT.is_dir(), "Install optional merchant NER assets")
    def test_actual_local_model_and_transmission_boundaries(self):
        with local_ner.scope(local_ner.Scan()):
            privacy.check_merchant_input("대기 고객님 목록")
            self.assertEqual(privacy.ModelBoundary().minimize_text("대기 고객님 목록", query=True), "대기 중인 고객님 목록")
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
