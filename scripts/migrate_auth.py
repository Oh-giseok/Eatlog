"""Apply versioned PostgreSQL migrations from database/migrations."""

import os
from pathlib import Path

import psycopg


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is required")
    with psycopg.connect(dsn) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        for migration in sorted((ROOT / "database" / "migrations").glob("[0-9]*.sql")):
            if conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (migration.name,)).fetchone():
                print(f"already applied: {migration.name}")
                continue
            conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (migration.name,))
            conn.commit()
            print(f"applied: {migration.name}")


if __name__ == "__main__":
    main()
