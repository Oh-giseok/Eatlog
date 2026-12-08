import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from eatlog_api.domains.ai import write_prepare as prepare


class WritePrepareTests(unittest.TestCase):
    def setUp(self):
        self.account = uuid4()
        self.session = uuid4()
        self.store = uuid4()
        self.table = uuid4()
        self.now = datetime(2026, 12, 8, tzinfo=UTC)
        self.conn = MagicMock()
        self.rows = [{"display_name": "테스트 고객"}, {"name": "테스트 매장"}]
        self.policy = {"reservation_enabled": True, "waitlist_enabled": True, "occupancy_minutes": 60,
                       "no_show_grace_minutes": 15, "requested_at": self.now}
        self.start_patch = patch.object(prepare.auth, "connection")
        self.connection = self.start_patch.start()
        self.addCleanup(self.start_patch.stop)
        self.connection.return_value.__enter__.return_value = self.conn
        self.conn.execute.return_value.fetchone.side_effect = lambda: self.rows.pop(0)
        for target, name, value in [
            (prepare, "load_session", {"mode": "customer", "store_id": None}),
            (prepare.schedule, "active_policy_id", uuid4()),
            (prepare.storage, "load_application_policy", self.policy),
            (prepare.schedule, "published_plan_id", uuid4()),
            (prepare.schedule, "validate_reservation_slot", None),
            (prepare.storage, "load_registered_floor_plan", SimpleNamespace(tables=[SimpleNamespace(table_id=self.table, is_available=True, label="T04")])),
            (prepare.schedule, "eligible_waitlist_day", self.now.date()),
        ]:
            p = patch.object(target, name, return_value=value)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        self.reservation = {"action": "create_reservation", "request": {"store_id": str(self.store), "table_id": str(self.table), "party_size": 4, "scheduled_start": (self.now + timedelta(days=1)).isoformat()}}
        self.waitlist = {"action": "submit_waitlist", "request": {"store_id": str(self.store), "party_size": 4}}

    def run_prepare(self, arguments):
        return prepare.prepare_customer_write(self.account, self.session, arguments)

    def assert_rejected(self, arguments, code):
        with self.assertRaises(HTTPException) as caught:
            self.run_prepare(arguments)
        self.assertEqual(caught.exception.detail["code"], code)

    def test_reservation_preview(self):
        result = self.run_prepare(self.reservation)
        self.assertEqual(result["after"]["table_label"], "T04")
        self.assertEqual(result["after"]["customer_name"], "테스트 고객")
        self.assertFalse(result["execution_available"])
        self.assertIsNone(result["confirmation_id"])
        self.load_session.assert_called_once_with(self.conn, self.session, self.account)
        self.validate_reservation_slot.assert_called_once()
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in self.conn.execute.call_args_list))

    def test_waitlist_preview(self):
        self.rows.append(None)
        result = self.run_prepare(self.waitlist)
        self.assertNotIn("table_label", result["after"])
        self.assertFalse(result["execution_available"])
        self.eligible_waitlist_day.assert_called_once()

    def test_wrong_mode(self):
        self.load_session.return_value = {"mode": "merchant", "store_id": self.store}
        self.assert_rejected(self.reservation, "AI_WRITE_MODE_DENIED")

    def test_session_denied(self):
        self.load_session.side_effect = HTTPException(404)
        with self.assertRaises(HTTPException):
            self.run_prepare(self.reservation)
        self.conn.execute.assert_not_called()

    def test_inactive_account(self):
        self.rows[0] = None
        self.assert_rejected(self.reservation, "AI_ACCOUNT_INACTIVE")

    def test_missing_name(self):
        self.rows[0] = {"display_name": ""}
        self.assert_rejected(self.reservation, "AI_CUSTOMER_NAME_REQUIRED")

    def test_unpublished_store(self):
        self.rows[1] = None
        self.assert_rejected(self.reservation, "AI_PUBLIC_STORE_NOT_FOUND")

    def test_reservation_disabled(self):
        self.policy["reservation_enabled"] = False
        self.assert_rejected(self.reservation, "AI_RESERVATION_UNAVAILABLE")

    def test_past_time(self):
        self.reservation["request"]["scheduled_start"] = self.now.isoformat()
        self.assert_rejected(self.reservation, "AI_RESERVATION_TIME_PASSED")

    def test_table_unavailable(self):
        self.load_registered_floor_plan.return_value.tables[0].is_available = False
        self.assert_rejected(self.reservation, "AI_TABLE_UNAVAILABLE")

    def test_waitlist_disabled(self):
        self.policy["waitlist_enabled"] = False
        self.assert_rejected(self.waitlist, "AI_WAITLIST_UNAVAILABLE")

    def test_duplicate_waitlist(self):
        self.rows.append({"exists": 1})
        self.assert_rejected(self.waitlist, "AI_WAITLIST_ALREADY_ACTIVE")

    def test_waitlist_not_eligible(self):
        self.rows.append(None)
        self.eligible_waitlist_day.return_value = None
        self.assert_rejected(self.waitlist, "AI_WAITLIST_NOT_ELIGIBLE")

    def test_origin_not_owned(self):
        self.rows.extend([None, None])
        self.waitlist["request"]["origin_reservation_id"] = str(uuid4())
        self.assert_rejected(self.waitlist, "REWAIT_ORIGIN_NOT_ELIGIBLE")

    def test_unsupported_action(self):
        with self.assertRaises(ValidationError):
            self.run_prepare({"action": "call_waitlist", "entry_id": str(uuid4()), "table_id": str(uuid4())})

    def test_forged_account(self):
        self.reservation["account_id"] = str(uuid4())
        with self.assertRaises(ValidationError):
            self.run_prepare(self.reservation)


    def existing_reservation(self):
        reservation_id = uuid4()
        row = {"id": reservation_id, "store_id": self.store, "store_name": "테스트 매장",
               "policy_id": uuid4(), "status": "confirmed", "party_size": 4,
               "scheduled_start": self.now + timedelta(days=1),
               "scheduled_end": self.now + timedelta(days=1, hours=1),
               "admitted": False, "cancelled_at": None, "no_show_assessed_at": None}
        allocation = {"id": uuid4(), "resource_id": self.table, "floor_plan_id": self.published_plan_id.return_value, "label": "T04"}
        self.rows = [self.rows[0], row]
        self.conn.execute.return_value.fetchall.return_value = [allocation]
        return row, allocation

    def change_request(self, row):
        return {"action": "change_reservation", "reservation_id": str(row["id"]), "selection": {
            "table_id": str(self.table), "party_size": 4,
            "scheduled_start": (row["scheduled_start"] + timedelta(minutes=30)).isoformat()}}

    def test_change_preview(self):
        row, allocation = self.existing_reservation()
        self.rows.extend([self.policy, {"label": "T04"}])
        result = self.run_prepare(self.change_request(row))
        self.assertEqual(result["before"]["table_label"], "T04")
        self.assertEqual(result["after"]["table_label"], "T04")
        self.assertFalse(result["execution_available"])
        self.assertIsNone(result["confirmation_id"])
        self.assertIn(allocation["id"], self.conn.execute.call_args.args[1])
        self.assertTrue(all(c.args[0].lstrip().startswith("SELECT") for c in self.conn.execute.call_args_list))
        self.assertEqual(self.validate_reservation_slot.call_args.args[2], row["policy_id"])

    def test_change_conflict(self):
        row, _ = self.existing_reservation()
        self.rows.extend([self.policy, None])
        self.assert_rejected(self.change_request(row), "AI_TABLE_UNAVAILABLE")

    def test_change_missing_allocation(self):
        row, _ = self.existing_reservation()
        self.conn.execute.return_value.fetchall.return_value = []
        self.assert_rejected(self.change_request(row), "AI_RESERVATION_ALLOCATION_UNAVAILABLE")

    def test_change_unchanged(self):
        row, _ = self.existing_reservation()
        request = self.change_request(row)
        request["selection"]["scheduled_start"] = row["scheduled_start"].isoformat()
        self.assert_rejected(request, "AI_RESERVATION_UNCHANGED")

    def test_change_past(self):
        row, _ = self.existing_reservation()
        self.rows.append(self.policy)
        request = self.change_request(row)
        request["selection"]["scheduled_start"] = self.now.isoformat()
        self.assert_rejected(request, "AI_RESERVATION_TIME_PASSED")

    def test_change_grace_expired(self):
        row, _ = self.existing_reservation()
        row["status"] = "grace_expired"
        self.assert_rejected(self.change_request(row), "AI_RESERVATION_STATE_CONFLICT")

    def test_cancel_reservation_preview(self):
        row, _ = self.existing_reservation()
        result = self.run_prepare({"action": "cancel_reservation", "reservation_id": str(row["id"])})
        self.assertEqual(result["before"]["status"], "confirmed")
        self.assertEqual(result["after"]["status"], "cancelled")
        self.assertFalse(result["execution_available"])

    def test_cancel_grace_expired(self):
        row, allocation = self.existing_reservation()
        row["status"] = "grace_expired"
        self.conn.execute.return_value.fetchall.return_value = []
        self.rows.append(allocation)
        result = self.run_prepare({"action": "cancel_reservation", "reservation_id": str(row["id"])})
        self.assertEqual(result["before"]["table_label"], "T04")

    def test_cancel_admitted_reservation(self):
        row, _ = self.existing_reservation()
        row["admitted"] = True
        self.assert_rejected({"action": "cancel_reservation", "reservation_id": str(row["id"])}, "AI_RESERVATION_STATE_CONFLICT")

    def test_cancel_reservation_not_owned(self):
        self.rows[1] = None
        target = uuid4()
        self.assert_rejected({"action": "cancel_reservation", "reservation_id": str(target)}, "AI_RESERVATION_NOT_FOUND")
        self.assertEqual(self.conn.execute.call_args.args[1], (target, self.account))

    def existing_waitlist(self):
        row = {"id": uuid4(), "store_id": self.store, "store_name": "테스트 매장", "status": "waiting",
               "party_size": 4, "queue_number": 2, "registered_at": self.now,
               "called_at": None, "admitted_at": None, "cancelled_at": None, "admitted": False}
        self.rows = [self.rows[0], row]
        return row

    def test_cancel_waitlist_preview(self):
        row = self.existing_waitlist()
        result = self.run_prepare({"action": "cancel_waitlist", "entry_id": str(row["id"])})
        self.assertEqual(result["before"]["queue_number"], 2)
        self.assertEqual(result["after"]["status"], "cancelled")
        self.assertFalse(result["execution_available"])
        self.assertTrue(all(c.args[0].lstrip().startswith("SELECT") for c in self.conn.execute.call_args_list))

    def test_cancel_called_waitlist(self):
        row = self.existing_waitlist()
        row["status"] = "called"
        self.assertEqual(self.run_prepare({"action": "cancel_waitlist", "entry_id": str(row["id"])})["after"]["status"], "cancelled")

    def test_cancel_admitted_waitlist(self):
        row = self.existing_waitlist()
        row["admitted_at"] = self.now
        self.assert_rejected({"action": "cancel_waitlist", "entry_id": str(row["id"])}, "AI_WAITLIST_STATE_CONFLICT")

    def test_cancel_waitlist_not_owned(self):
        self.rows[1] = None
        target = uuid4()
        self.assert_rejected({"action": "cancel_waitlist", "entry_id": str(target)}, "AI_WAITLIST_NOT_FOUND")
        self.assertEqual(self.conn.execute.call_args.args[1], (target, self.account))


if __name__ == "__main__":
    unittest.main()


class MerchantPrepareTests(unittest.TestCase):
    def setUp(self):
        from eatlog_api.domains import store_reservation_writes as reservation_service
        from eatlog_api.domains import store_waitlist_calls as waitlist_service
        self.account, self.session, self.store, self.entry, self.table = [uuid4() for _ in range(5)]
        self.now = datetime(2026, 12, 8, tzinfo=UTC)
        self.conn = MagicMock()
        self.row = {'id': self.entry, 'store_id': self.store, 'status': 'waiting', 'is_active': True,
                    'display_name': '테스트 고객', 'queue_number': 1, 'party_size': 2, 'called_at': None,
                    'requested_by_account_id': self.account, 'store_customer_id': None,
                    'waitlist_call_grace_minutes': 10, 'occupancy_minutes': 60,
                    'scheduled_start': self.now, 'grace_deadline': self.now + timedelta(minutes=15)}
        self.rows = [{'name': '테스트 매장', 'now': self.now}, self.row]
        self.conn.execute.return_value.fetchone.side_effect = lambda: self.rows.pop(0)
        self.conn.execute.return_value.fetchall.return_value = [{'resource_id': self.table, 'label': 'T01', 'visit_id': None,
                                                               'starts_at': self.now, 'ends_at': self.now + timedelta(hours=1)}]
        for target, name, value in [
            (prepare.auth, 'connection', MagicMock()),
            (prepare, 'load_session', {'mode': 'merchant', 'store_id': self.store}),
            (reservation_service, 'authorize_manager', None),
            (reservation_service, 'admission_window_open', True),
            (waitlist_service, 'require_waiting_turn', None),
            (prepare.schedule, 'published_plan_id', uuid4()),
            (prepare.storage, 'load_registered_floor_plan', SimpleNamespace(tables=[SimpleNamespace(table_id=self.table, is_available=True, label='T01', max_capacity=4)])),
        ]:
            p = patch.object(target, name, return_value=value)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        self.connection.return_value.__enter__.return_value = self.conn

    def run_action(self, action):
        args = {'action': action, 'reservation_id' if action == 'admit_reservation' else 'entry_id': str(self.entry)}
        if action in {'call_waitlist', 'recall_waitlist'}:
            args['table_id'] = str(self.table)
        return prepare.prepare_merchant_write(self.account, self.session, args)

    def reject_action(self, action, code):
        with self.assertRaises(HTTPException) as caught:
            self.run_action(action)
        self.assertEqual(caught.exception.detail['code'], code)

    def test_call_preview(self):
        self.rows.append({'min_capacity': 1})
        result = self.run_action('call_waitlist')
        self.assertEqual(result['after']['table_label'], 'T01')
        self.assertEqual(result['after']['status'], 'called')
        self.assertIsNone(result['after']['called_at'])
        self.assertFalse(result['execution_available'])
        self.assertIsNone(result['confirmation_id'])
        self.authorize_manager.assert_called_once_with(self.conn, self.account, self.store)
        self.require_waiting_turn.assert_called_once()
        self.assertTrue(all(c.args[0].lstrip().startswith('SELECT') for c in self.conn.execute.call_args_list))

    def test_wrong_mode(self):
        self.load_session.return_value = {'mode': 'customer', 'store_id': None}
        self.reject_action('call_waitlist', 'AI_WRITE_MODE_DENIED')
        self.authorize_manager.assert_not_called()

    def test_permission_denied(self):
        self.authorize_manager.side_effect = HTTPException(403, detail={'code': 'STORE_ACCESS_DENIED'})
        self.reject_action('call_waitlist', 'STORE_ACCESS_DENIED')
        self.conn.execute.assert_not_called()

    def test_other_store_target(self):
        self.rows[1] = None
        self.reject_action('call_waitlist', 'WAITLIST_ENTRY_NOT_FOUND')
        self.assertEqual(self.conn.execute.call_args.args[1], (self.entry, self.store))

    def test_call_wrong_state(self):
        self.row['status'] = 'called'
        self.reject_action('call_waitlist', 'WAITLIST_STATE_CONFLICT')

    def test_call_closed(self):
        self.admission_window_open.return_value = False
        self.reject_action('call_waitlist', 'STORE_NOT_OPEN_FOR_CALL')

    def test_call_table_unavailable(self):
        self.load_registered_floor_plan.return_value.tables[0].is_available = False
        self.reject_action('call_waitlist', 'TABLE_UNAVAILABLE')

    def test_call_queue_conflict(self):
        self.rows.append({'min_capacity': 1})
        self.require_waiting_turn.side_effect = HTTPException(409, detail={'code': 'WAITLIST_TURN_NOT_READY'})
        self.reject_action('call_waitlist', 'WAITLIST_TURN_NOT_READY')

    def test_recall_preview(self):
        self.row.update(status='call_expired', is_active=False)
        self.rows.append(None)
        self.assertEqual(self.run_action('recall_waitlist')['after']['status'], 'called')
        self.require_waiting_turn.assert_not_called()

    def test_recall_newer_entry(self):
        self.row.update(status='call_expired', is_active=False)
        self.rows.append({'exists': 1})
        self.reject_action('recall_waitlist', 'WAITLIST_NEWER_ACTIVE_ENTRY')

    def test_recall_walk_in(self):
        self.row.update(status='call_expired', is_active=False, requested_by_account_id=None)
        self.reject_action('recall_waitlist', 'WAITLIST_RECOVERY_APP_ONLY')

    def test_waitlist_admission(self):
        self.row.update(status='called', called_at=self.now)
        self.assertEqual(self.run_action('admit_waitlist')['after']['status'], 'admitted')

    def test_waitlist_admission_expired(self):
        self.row.update(status='called', called_at=self.now - timedelta(minutes=10))
        self.reject_action('admit_waitlist', 'WAITLIST_CALL_EXPIRED_PENDING')

    def test_waitlist_admission_missing_hold(self):
        self.row.update(status='called', called_at=self.now)
        self.conn.execute.return_value.fetchall.return_value = []
        self.reject_action('admit_waitlist', 'AI_ALLOCATION_MISSING')

    def test_waitlist_admission_identity_conflict(self):
        self.row.update(status='called', called_at=self.now, store_customer_id=uuid4())
        self.rows.append({'current_account_id': uuid4()})
        self.reject_action('admit_waitlist', 'WAITLIST_CUSTOMER_IDENTITY_CONFLICT')

    def test_reservation_admission(self):
        self.row['status'] = 'confirmed'
        self.assertEqual(self.run_action('admit_reservation')['after']['table_label'], 'T01')

    def test_reservation_early(self):
        self.row.update(status='confirmed', scheduled_start=self.now + timedelta(minutes=1))
        self.reject_action('admit_reservation', 'RESERVATION_NOT_STARTED')

    def test_reservation_grace_elapsed(self):
        self.row.update(status='confirmed', grace_deadline=self.now)
        self.reject_action('admit_reservation', 'RESERVATION_GRACE_ELAPSED_RETRY')

    def test_reservation_late_requires_table(self):
        self.row['status'] = 'grace_expired'
        self.reject_action('admit_reservation', 'LATE_ADMISSION_TABLE_REQUIRED')

    def test_reservation_already_admitted(self):
        self.row['status'] = 'admitted'
        self.reject_action('admit_reservation', 'RESERVATION_STATE_CONFLICT')
