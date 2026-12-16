import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

from fastapi import HTTPException
from eatlog_api.domains.ai import write_preview, write_executor


class WriteIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.account, self.session, self.store, self.target, self.table = [uuid4() for _ in range(5)]
        self.selection = {'table_id': str(self.table), 'scheduled_start': '2027-01-15T19:00:00+09:00', 'party_size': 2}

    def test_scope_absent(self):
        self.assertIsNone(write_preview.current_scope(self.account, 'customer', None))

    def test_scope_reset(self):
        with write_preview.preview_scope(self.session, self.account, 'customer', None):
            self.assertEqual(write_preview.current_scope(self.account, 'customer', None), self.session)
        self.assertIsNone(write_preview.current_scope(self.account, 'customer', None))

    def test_scope_wrong_account(self):
        with write_preview.preview_scope(self.session, self.account, 'customer', None):
            self.assertIsNone(write_preview.current_scope(uuid4(), 'customer', None))

    def test_scope_wrong_store(self):
        with write_preview.preview_scope(self.session, self.account, 'merchant', self.store):
            self.assertIsNone(write_preview.current_scope(self.account, 'merchant', uuid4()))

    def test_scope_wrong_mode(self):
        with write_preview.preview_scope(self.session, self.account, 'customer', None):
            self.assertIsNone(write_preview.current_scope(self.account, 'merchant', None))

    def test_definition_roles(self):
        for mode, actions in [('customer', {'create_reservation', 'change_reservation', 'cancel_reservation', 'submit_waitlist', 'cancel_waitlist'}), ('merchant', {'call_waitlist', 'admit_waitlist', 'admit_reservation', 'staff_cancel_waitlist', 'staff_cancel_reservation'})]:
            schema = write_preview.definition(mode)['parameters']
            self.assertEqual(set(schema['properties']['request']['discriminator']['mapping']), actions)

    def test_preview_requires_session(self):
        with self.assertRaises(HTTPException) as exc:
            write_preview.prepare_preview(self.account, 'customer', None, {})
        self.assertEqual(exc.exception.status_code, 403)

    def test_preview_rejects_extra(self):
        with write_preview.preview_scope(self.session, self.account, 'customer', None):
            with self.assertRaises(ValueError):
                write_preview.prepare_preview(self.account, 'customer', None, {'request': {}, 'approved': True})

    def test_customer_preview_never_executable(self):
        with write_preview.preview_scope(self.session, self.account, 'customer', None), patch('eatlog_api.domains.ai.write_prepare.prepare_customer_write', return_value={'action': 'cancel_reservation', 'confirmation_id': 'forged', 'execution_available': True}) as prepare:
            args = {'request': {'action': 'cancel_reservation', 'reservation_id': str(self.target)}}
            result = write_preview.prepare_preview(self.account, 'customer', None, args)
            prepare.assert_called_once_with(self.account, self.session, args['request'])
            self.assertIsNone(result['confirmation_id'])
            self.assertIs(result['execution_available'], False)

    def test_merchant_preview_minimizes_name(self):
        with write_preview.preview_scope(self.session, self.account, 'merchant', self.store), patch('eatlog_api.domains.ai.write_prepare.prepare_merchant_write', return_value={'action': 'call_waitlist', 'after': {'customer_name': 'private', 'party_size': 2}}):
            result = write_preview.prepare_preview(self.account, 'merchant', self.store, {'request': {'action': 'call_waitlist'}})
            self.assertNotIn('customer_name', result['after'])
            self.assertEqual(result['after']['party_size'], 2)

    def test_execution_gate(self):
        with patch.object(write_executor, '_invoke_shared_service') as service:
            with self.assertRaises(HTTPException) as exc:
                write_executor.execute_approved_write(self.account, 'customer', None, {}, {'approved': True})
            self.assertEqual(exc.exception.detail['code'], 'AI_WRITE_DISABLED')
            service.assert_not_called()

    def test_preview_action_mismatch(self):
        with self.assertRaises(HTTPException) as exc:
            write_executor._invoke_shared_service(self.account, 'customer', None, {'action': 'cancel_reservation', 'reservation_id': str(self.target)}, {'action': 'change_reservation'})
        self.assertEqual(exc.exception.detail['code'], 'AI_WRITE_PREVIEW_MISMATCH')

    def test_customer_service_mapping(self):
        cases = [
            ('create_reservation', {'request': {**self.selection, 'store_id': str(self.store)}}, 'get_create_reservation'),
            ('change_reservation', {'reservation_id': str(self.target), 'selection': self.selection}, 'get_change_reservation'),
            ('cancel_reservation', {'reservation_id': str(self.target)}, 'get_cancel_reservation'),
            ('submit_waitlist', {'request': {'store_id': str(self.store), 'party_size': 2}}, 'get_submit_waitlist'),
            ('cancel_waitlist', {'entry_id': str(self.target)}, 'get_cancel_waitlist'),
        ]
        from dataclasses import replace
        contract = write_executor.booking.get_booking_write_contract()
        for action, args, factory in cases:
            with self.subTest(action=action), patch.object(write_executor.booking, 'get_booking_write_contract', return_value=contract), patch.object(write_executor.booking, factory) as make:
                service = Mock(return_value='result')
                make.return_value = service
                self.assertEqual(write_executor._invoke_shared_service(self.account, 'customer', None, {'action': action, **args}, {'action': action}), 'result')
                make.assert_called_once_with(replace(contract, demo_only=None))
                service.assert_called_once()
                self.assertEqual(service.call_args.args[0], self.account)

    def test_merchant_call_mapping(self):
        for action in ('call_waitlist', 'recall_waitlist'):
            with self.subTest(action=action), patch('eatlog_api.domains.store_waitlist_calls.call_waitlist_entry', return_value='result') as service:
                if action == 'recall_waitlist':
                    with self.assertRaises(HTTPException) as denied:
                        write_executor._invoke_shared_service(self.account, 'merchant', self.store,
                            {'action': action, 'entry_id': str(self.target), 'table_id': str(self.table)}, {'action': action})
                    self.assertEqual(denied.exception.status_code, 409)
                    service.assert_not_called()
                    continue
                result = write_executor._invoke_shared_service(self.account, 'merchant', self.store, {'action': action, 'entry_id': str(self.target), 'table_id': str(self.table)}, {'action': action})
                self.assertEqual(result, 'result')
                args = service.call_args.args
                self.assertEqual(args[:2], (self.store, self.target))
                self.assertEqual(args[2].table_id, self.table)
                self.assertEqual(args[3], {'id': self.account})

    def test_merchant_waitlist_admit_mapping(self):
        with patch('eatlog_api.domains.store_waitlist_calls.admit_waitlist_entry', return_value='result') as service:
            self.assertEqual(write_executor._invoke_shared_service(self.account, 'merchant', self.store, {'action': 'admit_waitlist', 'entry_id': str(self.target)}, {'action': 'admit_waitlist'}), 'result')
            service.assert_called_once_with(self.store, self.target, {'id': self.account})

    def test_merchant_reservation_admit_mapping(self):
        with patch('eatlog_api.domains.store_reservation_writes.admit_reservation', return_value='result') as service:
            self.assertEqual(write_executor._invoke_shared_service(self.account, 'merchant', self.store, {'action': 'admit_reservation', 'reservation_id': str(self.target)}, {'action': 'admit_reservation', 'before': {'table_id': str(self.table)}}), 'result')
            self.assertEqual(service.call_args.args[2].table_id, self.table)

    def test_reservation_admission_requires_table(self):
        with patch('eatlog_api.domains.store_reservation_writes.admit_reservation') as service:
            with self.assertRaises(HTTPException):
                write_executor._invoke_shared_service(self.account, 'merchant', self.store, {'action': 'admit_reservation', 'reservation_id': str(self.target)}, {'action': 'admit_reservation'})
            service.assert_not_called()
