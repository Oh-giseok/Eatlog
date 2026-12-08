import unittest
from eatlog_api.domains.ai.read_views import select_today_metrics


class ReadViewSelectionTests(unittest.TestCase):
    def setUp(self):
        self.view = {"kind": "store_today_operations", "not_admitted_reservations": 0, "reservation_count": 5, "waiting_teams": 2, "called_teams": 1, "visit_count": 3, "guest_count": 8}

    def test_narrow_reservation(self):
        result = select_today_metrics(self.view, "아직 입장하지 않은 예약 고객이 있나요?")
        self.assertEqual(result["display_metrics"], ["not_admitted_reservations"])
        self.assertEqual(result["not_admitted_reservations"], 0)

    def test_visit(self):
        self.assertEqual(select_today_metrics(self.view, "오늘 방문 현황을 정리해 주세요.")["display_metrics"], ["guest_count", "visit_count"])

    def test_waitlist(self):
        self.assertEqual(select_today_metrics(self.view, "오늘 웨이팅 현황을 알려주세요.")["display_metrics"], ["waiting_teams", "called_teams"])

    def test_total(self):
        self.assertEqual(select_today_metrics(self.view, "오늘 매장 운영 현황을 정리해 주세요."), self.view)

    def test_multi_question(self):
        self.assertEqual(select_today_metrics(self.view, "아직 입장하지 않은 예약 고객이 있나요? 그리고 방문 인원은?"), self.view)

    def test_non_today(self):
        view = {"kind": "store_visit_comparison"}
        self.assertEqual(select_today_metrics(view, "오늘 방문 현황"), view)

    def test_no_mutation(self):
        select_today_metrics(self.view, "오늘 방문 현황")
        self.assertNotIn("display_metrics", self.view)

    def test_missing_metric(self):
        view = {"kind": "store_today_operations"}
        self.assertEqual(select_today_metrics(view, "오늘 방문 현황"), view)
