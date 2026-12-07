"""Delete expired AI conversations and their messages. Schedule daily in deployment."""

import os

import psycopg


def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    with psycopg.connect(dsn) as conn, conn.transaction():
        removed = conn.execute("DELETE FROM ai_sessions WHERE expires_at<=now()").rowcount
        audit_removed = conn.execute("DELETE FROM ai_execution_runs WHERE expires_at<=now()").rowcount
    print(f"Expired AI conversations removed: {removed}")
    print(f"Expired AI execution records removed: {audit_removed}")


if __name__ == "__main__":
    main()
