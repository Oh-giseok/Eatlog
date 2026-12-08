import unittest
from unittest.mock import patch
from uuid import uuid4

from eatlog_api.domains.ai import read_views
from eatlog_api.domains.ai.merchant import comparison_reads


class MerchantReadViewTests(unittest.TestCase):
    def test_comparison_is_scoped_and_counts_people_separately(self):
        class Connection:
            def transaction(self):
                return self
            def __enter__(self):
                return self
            def __exit__(self, *_):
                return False
            def execute(self, sql, params):
                self.sql, self.params = sql, params
                return self
            def fetchone(self):
                return dict(current_visits=2, previous_visits=1, current_guests=5, previous_guests=2)

        conn = Connection()
        account_id, store_id = uuid4(), uuid4()
        with patch.object(comparison_reads.auth, 'connection', return_value=conn), \
                patch.object(comparison_reads, 'authorize') as authorize:
            result = comparison_reads.store_visit_comparison(account_id, store_id, 7)
        authorize.assert_called_once_with(conn, account_id, store_id, 'reports.read')
        self.assertEqual(conn.params[4], store_id)
        self.assertEqual((result['current']['visit_count'], result['current']['guest_count']), (2, 5))
        self.assertEqual(result['guest_difference'], 3)
        self.assertEqual(result['guest_change_percent'], 150.0)
        self.assertEqual(result['previous']['end_exclusive'], result['current']['start'])

    def test_zero_previous_guests_has_no_percentage(self):
        class Connection:
            def transaction(self): return self
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def execute(self, *_): return self
            def fetchone(self):
                return dict(current_visits=0, previous_visits=0, current_guests=0, previous_guests=0)

        with patch.object(comparison_reads.auth, 'connection', return_value=Connection()), \
                patch.object(comparison_reads, 'authorize'):
            result = comparison_reads.store_visit_comparison(uuid4(), uuid4(), 15)
        self.assertEqual(result['current']['guest_count'], 0)
        self.assertIsNone(result['guest_change_percent'])

    def test_today_counts_are_store_scoped_and_require_both_permissions(self):
        class Connection:
            def __init__(self): self.calls = []
            def transaction(self): return self
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def execute(self, sql, params):
                self.calls.append((sql, params))
                return self
            def fetchone(self):
                return [dict(total=3, not_admitted=2), dict(waiting=1, called=1),
                        dict(visits=2, guests=5)][len(self.calls) - 1]

        conn = Connection()
        account_id, store_id = uuid4(), uuid4()
        with patch.object(comparison_reads.auth, 'connection', return_value=conn), \
                patch.object(comparison_reads, 'authorize') as authorize:
            result = comparison_reads.store_today_operations(account_id, store_id)
        self.assertEqual([call.args[3] for call in authorize.call_args_list],
                         ['reservations.manage', 'visits.read'])
        self.assertTrue(all(params[0] == store_id for _, params in conn.calls))
        self.assertEqual((result['guest_count'], result['waiting_teams']), (5, 1))

    def test_view_removes_unapproved_identity_and_failed_lookups(self):
        result = {'status': 'ok', 'entries': [{'entry_id': 'id', 'queue_number': 3,
                  'applicant_name': 'secret', 'phone': 'secret'}], 'shown': 1}
        view = read_views.project('store_waitlist', result)
        self.assertEqual(view['data'], [{'entry_id': 'id', 'queue_number': 3}])
        self.assertIsNone(read_views.project('store_waitlist', {'status': 'error', 'entries': result['entries']}))


if __name__ == '__main__':
    unittest.main()
