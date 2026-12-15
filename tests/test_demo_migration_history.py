"""Offline admission checks for both local catalog registration entry points."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import register_demo_stores as launcher


class DemoHistoryTests(unittest.TestCase):
    def test_history_boundaries(self):
        files = sorted((launcher.seed.ROOT / "database/migrations").glob("[0-9]*.sql"))
        current = {p.name for p in files}
        legacy = {"0037_crm_ai_report_artifacts.sql"}
        for applied, allowed in (
            (current, True),
            (current | legacy, True),
            (current | legacy | {"9999_unrelated.sql"}, False),
            ((current | legacy) - {"0039_crm_ai_report_artifacts.sql"}, False),
            ((current | legacy) - {"0037_campaign_app_visibility.sql"}, False),
        ):
            with self.subTest(extra=applied-current, missing=current-applied):
                def execute(sql, *args):
                    if "SELECT version" in sql:
                        return [{"version": name} for name in applied]
                    result = Mock()
                    result.fetchone.return_value = (
                        {"name": "eatlog", "identity": "local"} if "pg_control_system" in sql
                        else {"id": "schema_migrations", "relation": "present"}
                    )
                    return result

                conn = Mock()
                conn.execute.side_effect = execute
                if allowed:
                    self.assertEqual(launcher.pending_migrations(conn), [])
                    launcher.seed.check_database(conn, "local")
                else:
                    with self.assertRaises(launcher.LaunchError):
                        launcher.pending_migrations(conn)
                    with self.assertRaisesRegex(ValueError, "Migration history differs"):
                        launcher.seed.check_database(conn, "local")
