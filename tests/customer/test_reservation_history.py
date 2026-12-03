import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from eatlog_api.domains.booking.customer_reservations import (
    BookingPolicy,
    FloorPlanTable,
    ReservationFloorPlan,
    ReservationSummary,
    create_booking_policy_router,
    create_reservation_floor_plan_router,
    create_reservation_history_router,
    create_reservation_request_router,
)


class ReservationHistoryTests(unittest.TestCase):
    def setUp(self):
        self.account_id = uuid4()
        self.other_account_id = uuid4()
        self.authenticated_account: UUID | None = self.account_id
        start = datetime(2026, 12, 3, 9, tzinfo=UTC)
        self.reservation = ReservationSummary(
            id=uuid4(),
            store_id=uuid4(),
            store_name="EatLog Kitchen",
            scheduled_start=start,
            scheduled_end=start + timedelta(hours=1),
            party_size=2,
            status="example-store-status",
        )
        reservations = {self.account_id: [self.reservation], self.other_account_id: []}
        self.lookup = Mock(side_effect=reservations.__getitem__)

        def require_account_id() -> UUID:
            if self.authenticated_account is None:
                raise HTTPException(status_code=401, detail="Authentication required")
            return self.authenticated_account

        app = FastAPI()
        app.include_router(create_reservation_history_router(require_account_id, lambda: self.lookup))
        self.create = Mock(return_value=self.reservation)
        self.change = Mock(side_effect=HTTPException(status_code=409, detail="Table unavailable"))
        self.cancel = Mock(return_value=self.reservation.model_copy(update={"status": "example-canceled"}))
        app.include_router(create_reservation_request_router(
            require_account_id, lambda: self.create, lambda: self.change, lambda: self.cancel
        ))
        self.client = self.enterContext(TestClient(app))

    def test_returns_own_reservation_with_the_status_supplied_by_lookup(self):
        response = self.client.get("/customer/me/reservations")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [self.reservation.model_dump(mode="json")])
        self.lookup.assert_called_once_with(self.account_id)

    def test_provided_account_id_cannot_override_the_authenticated_account(self):
        self.authenticated_account = self.other_account_id
        response = self.client.get(
            "/customer/me/reservations", params={"account_id": str(self.account_id)}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
        self.lookup.assert_called_once_with(self.other_account_id)

    def test_unauthenticated_request_does_not_run_lookup(self):
        self.authenticated_account = None
        response = self.client.get("/customer/me/reservations")

        self.assertEqual(response.status_code, 401)
        self.lookup.assert_not_called()

    def test_request_passes_table_time_and_authenticated_account_to_create(self):
        payload = {
            "store_id": str(self.reservation.store_id), "table_id": str(uuid4()),
            "scheduled_start": "2026-12-03T18:00:00+09:00", "party_size": 2,
            "account_id": str(self.other_account_id),
        }
        response = self.client.post("/customer/me/reservations", json=payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), self.reservation.model_dump(mode="json"))
        account, selection = self.create.call_args.args
        self.assertEqual(account, self.account_id)
        self.assertEqual(selection.table_id, UUID(payload["table_id"]))
        self.assertEqual(selection.scheduled_start, self.reservation.scheduled_start)

        payload["scheduled_start"] = "2026-12-03T18:00:00"
        self.assertEqual(self.client.post("/customer/me/reservations", json=payload).status_code, 422)
        self.assertEqual(self.create.call_count, 1)

    def test_change_conflict_preserves_error_and_original_read_result(self):
        url = f"/customer/me/reservations/{self.reservation.id}"
        response = self.client.patch(url, json={
            "table_id": str(uuid4()), "scheduled_start": "2026-12-03T18:30:00+09:00", "party_size": 2,
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.change.call_args.args[:2], (self.account_id, self.reservation.id))
        self.assertEqual(self.client.get("/customer/me/reservations").json(),
                         [self.reservation.model_dump(mode="json")])

    def test_cancel_is_scoped_to_the_authenticated_account_and_reservation(self):
        response = self.client.post(f"/customer/me/reservations/{self.reservation.id}/cancel")
        self.assertEqual(response.status_code, 200)
        self.cancel.assert_called_once_with(self.account_id, self.reservation.id)


class BookingPolicyTests(unittest.TestCase):
    def test_reads_store_configured_limits_before_application(self):
        selected_store_id = uuid4()
        policy = BookingPolicy(
            reservation_duration_minutes=75, reservation_interval_minutes=15,
            reservation_grace_minutes=5, waitlist_call_grace_minutes=10,
        )

        def load_policy(store_id: UUID) -> BookingPolicy:
            self.assertEqual(store_id, selected_store_id)
            return policy

        app = FastAPI()
        app.include_router(create_booking_policy_router(load_policy))
        with TestClient(app) as client:
            response = client.get(f"/customer/stores/{selected_store_id}/booking-policy")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), policy.model_dump(mode="json"))


class ReservationFloorPlanTests(unittest.TestCase):
    def test_reads_selected_slot_and_rejects_a_floor_plan_for_another_store(self):
        floor_plan = ReservationFloorPlan(
            id=uuid4(), store_id=uuid4(), canvas_width=200, canvas_height=100,
            tables=[FloorPlanTable(
                table_id=uuid4(), label="T1", max_capacity=4, x=10, y=10,
                width=20, height=20, rotation=0, shape_code="example-shape", is_available=False,
            )],
        )
        lookup = Mock(return_value=floor_plan)
        app = FastAPI()
        app.include_router(create_reservation_floor_plan_router(lambda: lookup))
        params = {"scheduled_start": "2026-12-03T18:00:00+09:00", "party_size": 4}

        with TestClient(app) as client:
            result = client.get(f"/customer/stores/{floor_plan.store_id}/reservation-floor-plan", params=params)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), floor_plan.model_dump(mode="json"))
            lookup.assert_called_once_with(floor_plan.store_id, datetime(2026, 12, 3, 9, tzinfo=UTC), 4)
            result = client.get(f"/customer/stores/{uuid4()}/reservation-floor-plan", params=params)
            self.assertEqual(result.status_code, 404)
