import unittest
from uuid import uuid4

from pydantic import ValidationError

from eatlog_api.domains.ai.write_schemas import (
    validate_write_request,
)


class WriteSchemaTests(unittest.TestCase):

    def setUp(self):
        self.store_id = str(uuid4())
        self.table_id = str(uuid4())
        self.reservation_id = str(uuid4())
        self.entry_id = str(uuid4())

        self.reservation_request = {
            "action": "create_reservation",
            "request": {
                "store_id": self.store_id,
                "table_id": self.table_id,
                "scheduled_start": "2026-12-09T19:00:00+09:00",
                "party_size": 4,
            },
        }

    def test_create_reservation(self):
        result = validate_write_request(
            "customer", self.reservation_request
        )
        self.assertEqual(result.action, "create_reservation")

    def test_reservation_requires_table(self):
        del self.reservation_request["request"]["table_id"]

        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer", self.reservation_request
            )

    def test_invalid_party_size(self):
        self.reservation_request["request"]["party_size"] = 0

        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer", self.reservation_request
            )

    def test_reservation_requires_timezone(self):
        self.reservation_request["request"]["scheduled_start"] = (
            "2026-12-09T19:00:00"
        )

        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer", self.reservation_request
            )

    def test_change_reservation(self):
        result = validate_write_request(
            "customer",
            {
                "action": "change_reservation",
                "reservation_id": self.reservation_id,
                "selection": {
                    "table_id": self.table_id,
                    "scheduled_start": "2026-12-09T20:00:00+09:00",
                    "party_size": 4,
                },
            },
        )
        self.assertEqual(result.action, "change_reservation")

    def test_cancel_reservation(self):
        result = validate_write_request(
            "customer",
            {
                "action": "cancel_reservation",
                "reservation_id": self.reservation_id,
            },
        )
        self.assertEqual(result.action, "cancel_reservation")

    def test_submit_waitlist(self):
        result = validate_write_request(
            "customer",
            {
                "action": "submit_waitlist",
                "request": {
                    "store_id": self.store_id,
                    "party_size": 4,
                },
            },
        )
        self.assertEqual(result.action, "submit_waitlist")

    def test_waitlist_rejects_table(self):
        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer",
                {
                    "action": "submit_waitlist",
                    "request": {
                        "store_id": self.store_id,
                        "party_size": 4,
                        "table_id": self.table_id,
                    },
                },
            )

    def test_cancel_waitlist(self):
        result = validate_write_request(
            "customer",
            {
                "action": "cancel_waitlist",
                "entry_id": self.entry_id,
            },
        )
        self.assertEqual(result.action, "cancel_waitlist")

    def test_call_waitlist(self):
        result = validate_write_request(
            "merchant",
            {
                "action": "call_waitlist",
                "entry_id": self.entry_id,
                "table_id": self.table_id,
            },
        )
        self.assertEqual(result.action, "call_waitlist")

    def test_recall_waitlist(self):
        result = validate_write_request(
            "merchant",
            {
                "action": "recall_waitlist",
                "entry_id": self.entry_id,
                "table_id": self.table_id,
            },
        )
        self.assertEqual(result.action, "recall_waitlist")

    def test_call_requires_table(self):
        with self.assertRaises(ValidationError):
            validate_write_request(
                "merchant",
                {
                    "action": "call_waitlist",
                    "entry_id": self.entry_id,
                },
            )

    def test_admit_waitlist(self):
        result = validate_write_request(
            "merchant",
            {
                "action": "admit_waitlist",
                "entry_id": self.entry_id,
            },
        )
        self.assertEqual(result.action, "admit_waitlist")

    def test_admit_reservation(self):
        result = validate_write_request(
            "merchant",
            {
                "action": "admit_reservation",
                "reservation_id": self.reservation_id,
            },
        )
        self.assertEqual(result.action, "admit_reservation")

    def test_customer_cannot_call_waitlist(self):
        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer",
                {
                    "action": "call_waitlist",
                    "entry_id": self.entry_id,
                    "table_id": self.table_id,
                },
            )

    def test_merchant_cannot_create_customer_reservation(self):
        with self.assertRaises(ValidationError):
            validate_write_request(
                "merchant", self.reservation_request
            )

    def test_forged_account_id(self):
        self.reservation_request["account_id"] = str(uuid4())

        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer", self.reservation_request
            )

    def test_forged_nested_account_id(self):
        self.reservation_request["request"]["account_id"] = str(uuid4())

        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer", self.reservation_request
            )

    def test_forged_merchant_store_id(self):
        with self.assertRaises(ValidationError):
            validate_write_request(
                "merchant",
                {
                    "action": "call_waitlist",
                    "entry_id": self.entry_id,
                    "table_id": self.table_id,
                    "store_id": self.store_id,
                },
            )

    def test_unknown_action(self):
        with self.assertRaises(ValidationError):
            validate_write_request(
                "customer",
                {
                    "action": "delete_customer",
                },
            )

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            validate_write_request(
                "admin", self.reservation_request
            )


if __name__ == "__main__":
    unittest.main()