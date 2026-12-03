"""Check reusable local fixture accounts through the public auth API."""

import json
import os
import sys
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))


def main():
    path = ROOT / ".private" / "mock-auth-fixtures.json"
    if not path.exists() or os.environ.get("EATLOG_AUTH_DEV_MODE") != "1":
        raise SystemExit("Run the mock seed and enable EATLOG_AUTH_DEV_MODE=1 first")
    fixture = json.loads(path.read_text(encoding="utf-8"))
    from eatlog_api.main import app

    with TestClient(app) as client:
        for label, expected_stores in (("customer", 0), ("merchant", 1)):
            account = fixture["accounts"][label]
            login = client.post("/auth/local/login", json={"email": account["email"], "password": account["password"]})
            assert login.status_code == 200, login.text
            me = client.get("/auth/me")
            assert me.status_code == 200, me.text
            assert me.json()["account"]["id"] == account["id"]
            assert len(me.json()["available_stores"]) == expected_stores
            if label == "customer":
                assert client.get(f"/auth/stores/{fixture['store']['id']}/access").status_code == 403
            if label == "merchant":
                store_id = fixture["store"]["id"]
                assert client.get(f"/auth/stores/{store_id}/access").status_code == 200
                assert client.get(f"/auth/stores/{uuid4()}/access").status_code == 403
            assert client.post("/auth/logout").status_code == 204
            assert client.get("/auth/me").status_code == 401

        proof = client.post("/auth/identity/mock", json={"proof_code": fixture["people"]["customer"]["proof_code"]})
        assert proof.status_code == 201, proof.text
        duplicate = client.post("/auth/local/signup", json={
            "email": f"duplicate-{uuid4().hex}@example.test", "password": "synthetic-password-123",
            "display_name": "가상 중복 회원", "preferred_mode": "customer",
            "verification_ticket": proof.json()["verification_ticket"],
        })
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.json()["error"]["code"] == "PERSON_ALREADY_REGISTERED"
    print("seeded customer/store login, access, logout, and duplicate-person checks passed")


if __name__ == "__main__":
    main()
