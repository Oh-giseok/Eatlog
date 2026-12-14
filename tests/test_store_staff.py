"""A02 staff invitation and permission checks on a dedicated migrated *_test DB."""

import hashlib
import os
import secrets
import sys
import unittest
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))


class StoreStaffInvitationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dsn = os.environ.get("EATLOG_TEST_DATABASE_URL")
        if not cls.dsn or not psycopg.conninfo.conninfo_to_dict(cls.dsn).get("dbname", "").endswith("_test"):
            raise RuntimeError("EATLOG_TEST_DATABASE_URL must name a dedicated *_test database")
        os.environ.update({"DATABASE_URL": cls.dsn, "EATLOG_COOKIE_SECURE": "0"})
        from eatlog_api.main import app
        cls.app = app

    def account(self):
        account_id, token = uuid4(), secrets.token_urlsafe(32)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active','customer',%s)",
                         (account_id, "직원 검증 " + account_id.hex[:6]))
            conn.execute("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,now()+interval '1 day')",
                         (hashlib.sha256(token.encode()).hexdigest(), account_id))
        client = TestClient(self.app)
        client.cookies.set("eatlog_session", token)
        return client, account_id

    def test_invite_accept_manage_and_revoke(self):
        owner, owner_id = self.account()
        employee, employee_id = self.account()
        stranger, _ = self.account()
        store_id = uuid4()
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,'초대 검증 매장','테스트','Asia/Seoul','active')", (store_id,))
            conn.execute("INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active')",
                         (uuid4(), store_id, owner_id))
        base = f"/stores/{store_id}/staff"
        self.assertEqual(employee.get(base).status_code, 403)
        self.assertEqual(stranger.post(base + "/invitations", json={"role_code": "hall", "permissions": []}).status_code, 403)
        self.assertEqual(owner.post(base + "/invitations", json={"role_code": "owner", "permissions": []}).status_code, 422)
        self.assertEqual(owner.post(base + "/invitations", json={"role_code": "hall", "permissions": ["unknown"]}).status_code, 422)
        created = owner.post(base + "/invitations", json={"role_code": "hall", "permissions": ["reservations.manage"]})
        self.assertEqual(created.status_code, 201, created.text)
        token = created.json()["token"]
        with psycopg.connect(self.dsn) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM store_staff_invitations WHERE token_hash=%s", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()[0], 1)
            self.assertNotIn(token, str(conn.execute("SELECT * FROM store_staff_invitations WHERE token_hash=%s", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()))
        self.assertEqual(employee.post("/staff/invitations/preview", json={"token": token}).json()["store_id"], str(store_id))
        accepted = employee.post("/staff/invitations/accept", json={"token": token})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(employee.post("/staff/invitations/accept", json={"token": token}).status_code, 404)
        self.assertEqual(employee.get(f"/auth/stores/{store_id}/access").status_code, 200)
        self.assertEqual(employee.get(base).status_code, 403)
        record_path = f"/stores/{store_id}/reservations/{uuid4()}"
        self.assertEqual(employee.get(record_path).status_code, 404)
        staff_id = next(row["id"] for row in owner.get(base).json()["staff"] if row["account_id"] == str(employee_id))
        changed = owner.patch(base + f"/{staff_id}", json={"role_code": "manager", "permissions": ["reports.read"]})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["permissions"], {"reports.read": True})
        self.assertEqual(employee.get(record_path).status_code, 403)
        self.assertEqual(owner.delete(base + f"/{staff_id}").status_code, 204)
        self.assertEqual(employee.get(f"/auth/stores/{store_id}/access").status_code, 403)
        self.assertEqual(owner.patch(base + f"/{staff_id}", json={"role_code": "hall", "permissions": []}).status_code, 404)
        pending = owner.post(base + "/invitations", json={"role_code": "hall", "permissions": []}).json()
        self.assertEqual(owner.delete(base + "/invitations/" + pending["invitation_id"]).status_code, 204)
        self.assertEqual(stranger.post("/staff/invitations/accept", json={"token": pending["token"]}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
