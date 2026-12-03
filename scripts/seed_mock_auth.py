"""Create reusable synthetic customer/merchant identities in local PostgreSQL.

The generated proof codes and passwords live only under ignored .private/.
This is a demonstration identity registry, not legal identity verification.
"""

import hashlib
import json
import os
import secrets
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from pwdlib import PasswordHash

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_FILE = ROOT / ".private" / "mock-auth-fixtures.json"
PERSON_LABELS = ("customer", "merchant", "newcomer_1", "newcomer_2")


def new_fixtures():
    return {
        "people": {
            label: {"id": str(uuid4()), "proof_code": secrets.token_urlsafe(32)}
            for label in PERSON_LABELS
        },
        "store": {"id": str(uuid4()), "name": "EatLog 가상 매장"},
        "accounts": {
            label: {"id": str(uuid4()), "email": f"demo-{label}@eatlog.test", "password": secrets.token_urlsafe(24)}
            for label in ("customer", "merchant")
        },
    }


def main():
    if os.environ.get("EATLOG_AUTH_DEV_MODE") != "1":
        raise SystemExit("EATLOG_AUTH_DEV_MODE=1 is required for synthetic fixtures")
    dsn = os.environ.get("DATABASE_URL")
    secret = os.environ.get("EATLOG_PERSON_KEY_SECRET")
    if not dsn or not secret or len(secret) < 32:
        raise SystemExit("DATABASE_URL and a stable 32+ character EATLOG_PERSON_KEY_SECRET are required")
    if FIXTURE_FILE.exists():
        data = json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))
    else:
        with psycopg.connect(dsn) as conn:
            existing = conn.execute("SELECT 1 FROM auth_mock_people WHERE label=ANY(%s) LIMIT 1", (list(PERSON_LABELS),)).fetchone()
        if existing:
            raise SystemExit("Existing mock people found but .private/mock-auth-fixtures.json is missing; restore the private fixture before seeding")
        data = new_fixtures()
        FIXTURE_FILE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    # Import after validating the environment, so this script and the API use
    # exactly the same HMAC derivation for the seeded person key.
    from eatlog_api.auth import person_digest

    password_hash = PasswordHash.recommended()
    with psycopg.connect(dsn) as conn:
        for label, person in data["people"].items():
            conn.execute(
                "INSERT INTO auth_mock_people(id,label,proof_hash,status) VALUES (%s,%s,%s,'active') "
                "ON CONFLICT (id) DO UPDATE SET proof_hash=EXCLUDED.proof_hash, status='active'",
                (UUID(person["id"]), label, hashlib.sha256(person["proof_code"].encode()).hexdigest()),
            )
        store = data["store"]
        conn.execute(
            "INSERT INTO stores(id,name,address,timezone,status) VALUES (%s,%s,'가상 주소','Asia/Seoul','active') ON CONFLICT (id) DO NOTHING",
            (UUID(store["id"]), store["name"]),
        )
        for label, mode in (("customer", "customer"), ("merchant", "store")):
            account = data["accounts"][label]
            person = data["people"][label]
            account_id = UUID(account["id"])
            exists = conn.execute("SELECT 1 FROM accounts WHERE id=%s", (account_id,)).fetchone()
            if not exists:
                conn.execute("INSERT INTO accounts(id,status,preferred_mode,display_name) VALUES (%s,'active',%s,%s)", (account_id, mode, f"가상 {label}"))
                conn.execute("INSERT INTO account_profiles(id,account_id) VALUES (%s,%s)", (uuid4(), account_id))
                conn.execute("INSERT INTO account_person_keys(id,account_id,key_scope,key_digest,mock_person_id) VALUES (%s,%s,'eatlog-dev-person',%s,%s)",
                             (uuid4(), account_id, person_digest("eatlog-dev-person", person["id"]), UUID(person["id"])))
                conn.execute("INSERT INTO auth_identities(id,account_id,provider,provider_subject,credential_hash,verified_at) VALUES (%s,%s,'local',%s,%s,now())",
                             (uuid4(), account_id, account["email"], password_hash.hash(account["password"])))
                conn.execute("INSERT INTO identity_verifications(id,account_id,purpose,verifier,status,verified_at) VALUES (%s,%s,'seed','mock','verified',now())", (uuid4(), account_id))
            else:
                conn.execute("UPDATE account_person_keys SET mock_person_id=%s WHERE account_id=%s AND mock_person_id IS NULL",
                             (UUID(person["id"]), account_id))
        merchant_id = UUID(data["accounts"]["merchant"]["id"])
        conn.execute(
            "INSERT INTO store_staff(id,store_id,account_id,role_code,status) VALUES (%s,%s,%s,'owner','active') ON CONFLICT (store_id,account_id) DO NOTHING",
            (uuid4(), UUID(store["id"]), merchant_id),
        )
        rows = conn.execute(
            "SELECT a.preferred_mode, count(ss.id) AS stores FROM accounts a LEFT JOIN store_staff ss ON ss.account_id=a.id AND ss.status='active' "
            "WHERE a.id IN (%s,%s) GROUP BY a.preferred_mode ORDER BY a.preferred_mode",
            (UUID(data["accounts"]["customer"]["id"]), merchant_id),
        ).fetchall()
    print("mock identities and account fixtures ready")
    print(f"private fixture file: {FIXTURE_FILE}")
    print(f"customer/store account check: {rows}")


if __name__ == "__main__":
    main()
