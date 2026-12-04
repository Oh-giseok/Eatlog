"""Read-only aggregate baseline before switching A01 to social-only auth.

Requires DATABASE_URL in the process environment. Never prints account IDs,
provider subjects, proof codes, credentials, or the connection string.
"""

import os

import psycopg


REQUIRED_TABLES = (
    "accounts", "auth_identities", "account_person_keys", "store_staff",
    "reservations", "waitlist_entries", "visits", "schema_migrations",
)


def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    try:
        with psycopg.connect(dsn, connect_timeout=3) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            missing = [name for name in REQUIRED_TABLES if conn.execute("SELECT to_regclass(%s)", (name,)).fetchone()[0] is None]
            if missing:
                raise SystemExit("Missing tables: " + ", ".join(missing) + ". Run versioned migrations first.")
            version = conn.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]
            counts = conn.execute("""
                WITH account_flags AS (
                    SELECT a.id,
                        EXISTS (SELECT 1 FROM auth_identities i WHERE i.account_id=a.id AND i.provider='local') AS has_local,
                        EXISTS (SELECT 1 FROM auth_identities i WHERE i.account_id=a.id AND i.provider IN ('google','naver','kakao')) AS has_social,
                        EXISTS (SELECT 1 FROM account_person_keys k WHERE k.account_id=a.id AND k.mock_person_id IS NOT NULL) AS has_mock_key
                    FROM accounts a
                )
                SELECT count(*) AS accounts,
                    count(*) FILTER (WHERE has_local AND NOT has_social) AS local_only_accounts,
                    count(*) FILTER (WHERE has_local AND has_social) AS linked_local_and_social_accounts,
                    count(*) FILTER (WHERE has_social AND NOT has_local) AS social_only_accounts,
                    count(*) FILTER (WHERE NOT has_local AND NOT has_social) AS accounts_without_login,
                    count(*) FILTER (WHERE has_local AND NOT has_social AND NOT has_mock_key) AS local_only_without_mock_key,
                    count(*) FILTER (WHERE has_local AND NOT has_social AND EXISTS (
                        SELECT 1 FROM store_staff ss WHERE ss.account_id=account_flags.id
                    )) AS local_only_with_store_staff,
                    count(*) FILTER (WHERE has_local AND NOT has_social AND EXISTS (
                        SELECT 1 FROM reservations r WHERE r.booked_by_account_id=account_flags.id
                    )) AS local_only_with_reservations,
                    count(*) FILTER (WHERE has_local AND NOT has_social AND EXISTS (
                        SELECT 1 FROM waitlist_entries w WHERE w.requested_by_account_id=account_flags.id
                    )) AS local_only_with_waitlist,
                    count(*) FILTER (WHERE has_local AND NOT has_social AND EXISTS (
                        SELECT 1 FROM visits v
                        LEFT JOIN reservations r ON r.id=v.reservation_id
                        LEFT JOIN waitlist_entries w ON w.id=v.waitlist_entry_id
                        WHERE r.booked_by_account_id=account_flags.id OR w.requested_by_account_id=account_flags.id
                    )) AS local_only_with_visits
                FROM account_flags
            """).fetchone()
            print("schema_version:", version or "none")
            for name, value in zip((
                "accounts", "local_only_accounts", "linked_local_and_social_accounts",
                "social_only_accounts", "accounts_without_login", "local_only_without_mock_key",
                "local_only_with_store_staff", "local_only_with_reservations",
                "local_only_with_waitlist", "local_only_with_visits",
            ), counts):
                print(f"{name}: {value}")
    except psycopg.OperationalError:
        raise SystemExit("PostgreSQL is unavailable; no account counts were collected") from None


if __name__ == "__main__":
    main()
