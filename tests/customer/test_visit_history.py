import unittest
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from eatlog_api.domains.customer_crm.visit_history import (
    PersonalMenuItem,
    VisitHistoryEntry,
    create_visit_history_router,
)


class VisitHistoryTests(unittest.TestCase):
    def setUp(self):
        self.account_id = uuid4()
        self.other_account_id = uuid4()
        self.authenticated_account = self.account_id
        self.visit = VisitHistoryEntry(
            id=uuid4(),
            store_id=uuid4(),
            store_name="EatLog Kitchen",
            visited_at=datetime(2026, 12, 3, 3, tzinfo=UTC),
            menu_items=[PersonalMenuItem(name="비빔밥")],
        )
        history = {self.account_id: [self.visit], self.other_account_id: []}
        self.lookup = Mock(side_effect=lambda account_id: history[account_id])

        def require_account_id() -> UUID:
            if self.authenticated_account is None:
                raise HTTPException(status_code=401, detail="Authentication required")
            return self.authenticated_account

        app = FastAPI()
        app.include_router(create_visit_history_router(require_account_id, lambda: self.lookup))
        self.client = self.enterContext(TestClient(app))

    def test_returns_own_visits_using_only_the_authenticated_account(self):
        response = self.client.get(
            "/customer/me/visits", params={"account_id": str(self.other_account_id)}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [self.visit.model_dump(mode="json")])
        self.lookup.assert_called_once_with(self.account_id)

    def test_other_account_cannot_read_the_first_accounts_history(self):
        self.authenticated_account = self.other_account_id
        response = self.client.get(
            "/customer/me/visits", params={"account_id": str(self.account_id)}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
        self.lookup.assert_called_once_with(self.other_account_id)

    def test_unauthenticated_request_does_not_run_lookup(self):
        self.authenticated_account = None
        response = self.client.get("/customer/me/visits")

        self.assertEqual(response.status_code, 401)
        self.lookup.assert_not_called()
