import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from eatlog_api.domains.booking.customer_waitlist import (
    WaitlistStatus,
    WaitlistTable,
    can_join_waitlist,
    create_waitlist_request_router,
    create_waitlist_status_router,
)


class WaitlistEligibilityTests(unittest.TestCase):
    def test_rejects_a_minimum_larger_than_maximum_capacity(self):
        with self.assertRaises(ValidationError):
            WaitlistTable(
                capacity=2, min_capacity=3, occupied=False,
                reserved=False, assigned_to_called_party=False,
            )

    def test_only_a_free_fitting_table_prevents_waitlist_entry(self):
        free = WaitlistTable(capacity=4, occupied=False, reserved=False, assigned_to_called_party=False)
        small = free.model_copy(update={"capacity": 2})
        self.assertFalse(can_join_waitlist([free, small], 4))
        self.assertFalse(can_join_waitlist([], 4))
        self.assertFalse(can_join_waitlist([small], 4))
        self.assertFalse(can_join_waitlist([free.model_copy(update={"min_capacity": 3})], 2))
        for excluded in ("occupied", "reserved", "assigned_to_called_party"):
            with self.subTest(excluded=excluded):
                self.assertTrue(can_join_waitlist([small, free.model_copy(update={excluded: True})], 4))


class WaitlistStatusTests(unittest.TestCase):
    def setUp(self):
        self.account_id: UUID | None = uuid4()
        self.other_account_id = uuid4()
        self.entry = WaitlistStatus(
            id=uuid4(), store_id=uuid4(), position=2, is_called=False,
            status="example-waiting", waiting_team_count=2,
        )
        self.other_entry = WaitlistStatus(
            id=uuid4(), store_id=self.entry.store_id, position=1, is_called=False,
            status="example-waiting", waiting_team_count=2,
        )
        self.entries = {
            (self.account_id, self.entry.id): self.entry,
            (self.other_account_id, self.other_entry.id): self.other_entry,
        }

        def require_account_id() -> UUID:
            if self.account_id is None:
                raise HTTPException(status_code=401, detail="Authentication required")
            return self.account_id

        app = FastAPI()
        app.include_router(create_waitlist_status_router(require_account_id, lambda: self.lookup))
        def submit(account_id, request):
            if any(owner == account_id and entry.store_id == request.store_id
                   for (owner, _), entry in self.entries.items()):
                raise HTTPException(status_code=409, detail="Existing entry")
            entry = self.entry.model_copy(update={"id": uuid4(), "store_id": request.store_id})
            self.entries[(account_id, entry.id)] = entry
            return entry

        def cancel(account_id, entry_id):
            entry = self.lookup(account_id, entry_id)
            if entry is None:
                raise HTTPException(status_code=404)
            return entry.model_copy(update={"status": "example-canceled"})

        app.include_router(create_waitlist_request_router(require_account_id, lambda: submit, lambda: cancel))
        self.client = self.enterContext(TestClient(app))

    def lookup(self, account_id: UUID, entry_id: UUID) -> WaitlistStatus | None:
        return self.entries.get((account_id, entry_id))

    def test_returns_position_and_reflects_latest_store_call_information(self):
        url = f"/customer/me/waitlist/{self.entry.id}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.entry.model_dump(mode="json"))

        called = self.entry.model_copy(update={
            "position": None, "is_called": True, "status": "example-called",
            "waiting_team_count": 1,
        })
        self.entries[(self.account_id, self.entry.id)] = called
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), called.model_dump(mode="json"))

    def test_missing_and_other_accounts_entries_return_identical_404s(self):
        other = self.client.get(
            f"/customer/me/waitlist/{self.other_entry.id}",
            params={"account_id": str(self.other_account_id)},
        )
        missing = self.client.get(f"/customer/me/waitlist/{uuid4()}")

        self.assertEqual(other.status_code, 404)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(other.json(), missing.json())

    def test_unauthenticated_caller_cannot_read_status(self):
        self.account_id = None
        response = self.client.get(f"/customer/me/waitlist/{self.entry.id}")

        self.assertEqual(response.status_code, 401)

    def test_submit_and_cancel_use_the_authenticated_account(self):
        store_id = uuid4()
        payload = {"store_id": str(store_id), "party_size": 4, "account_id": str(self.other_account_id)}
        response = self.client.post("/customer/me/waitlist", json=payload)
        self.assertEqual(response.status_code, 201)
        entry_id = UUID(response.json()["id"])
        self.assertIn((self.account_id, entry_id), self.entries)

        duplicate = self.client.post("/customer/me/waitlist", json=payload)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.client.post(f"/customer/me/waitlist/{entry_id}/cancel").status_code, 200)
        self.assertEqual(self.client.post(f"/customer/me/waitlist/{self.other_entry.id}/cancel").status_code, 404)
