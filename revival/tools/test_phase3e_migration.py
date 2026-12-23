"""Phase 3E tests for legacy SQLite migration and config preservation (offline)."""
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path
import unittest

import legacy_moonraker_migration as mig
import moonraker_config as mc


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class LegacySqliteMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.udisk = self.root / "udisk"
        src_dir = self.udisk / "printer_data" / "database"
        src_dir.mkdir(parents=True)
        self.source = src_dir / "moonraker-sql.db"
        conn = sqlite3.connect(str(self.source))
        try:
            with conn:
                conn.execute("CREATE TABLE namespace_store "
                             "(namespace TEXT, key TEXT, value BLOB, PRIMARY KEY(namespace,key))")
                conn.execute("CREATE TABLE authorized_users (username TEXT, password TEXT)")
                conn.executemany(
                    "INSERT INTO namespace_store VALUES(?,?,?)",
                    [("fluidd", "theme", b"slight"), ("moonraker", "database_version", b"\x04")])
                conn.execute("INSERT INTO authorized_users VALUES(?,?)", ("local", "not-a-real-hash"))
                conn.execute("PRAGMA user_version=4")
        finally:
            conn.close()
        self.source_sha = sha(self.source)
        self.target_root = self.udisk / ".sonicpad_moonraker"

    def test_copy_migration_preserves_source_and_is_idempotent(self):
        result = mig.migrate_sqlite_slot(self.source, self.target_root, 1)
        self.assertEqual(result["status"], "migrated")
        target = Path(result["target"])
        self.assertTrue(target.is_file())
        self.assertEqual(sha(self.source), self.source_sha)
        self.assertEqual(result["counts"]["namespace_store"], 2)
        self.assertEqual(result["counts"]["authorized_users"], 1)
        self.assertEqual(result["namespaces"], ["fluidd", "moonraker"])
        self.assertEqual(result["user_version"], 4)
        conn = sqlite3.connect(str(target))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM authorized_users").fetchone()[0], 1)
        finally:
            conn.close()
        again = mig.migrate_sqlite_slot(self.source, self.target_root, 1)
        self.assertEqual(again["status"], "already-migrated")
        self.assertEqual(sha(self.source), self.source_sha)
        self.assertEqual(sha(target), result["target_sha256"])

    def test_main_falls_back_to_sqlite_when_lmdb_absent(self):
        state = self.udisk / "sonicpad" / "state"
        rc = mig.main(["--udisk", str(self.udisk),
                       "--moonraker-data", str(self.target_root),
                       "--state-dir", str(state)])
        self.assertEqual(rc, 0)
        results = json.loads((state / "legacy-db-migration.json").read_text())
        self.assertFalse(results["errors"])
        slot1 = [r for r in results["results"] if r["slot"] == 1][0]
        self.assertEqual(slot1["status"], "migrated")
        self.assertEqual(slot1["source_kind"], "sqlite")
        self.assertTrue((self.target_root / "slot1" / "database" /
                         "moonraker-sql.db").is_file())
        self.assertEqual(sha(self.source), self.source_sha)

    def test_main_reports_absent_slots_without_creating_databases(self):
        state = self.udisk / "sonicpad" / "state"
        # Remove the slot1 source so all slots are genuinely absent.
        self.source.unlink()
        rc = mig.main(["--udisk", str(self.udisk),
                       "--moonraker-data", str(self.target_root),
                       "--state-dir", str(state)])
        self.assertEqual(rc, 0)
        results = json.loads((state / "legacy-db-migration.json").read_text())
        self.assertTrue(all(r["status"] == "skipped" for r in results["results"]))
        self.assertFalse((self.target_root / "slot1" / "database").exists())


class UpdateManagerPreservationTests(unittest.TestCase):
    def test_real_custom_builtin_sections_survive(self):
        text = (
            "[update_manager]\n"
            "enable_auto_refresh: False\n\n"
            "[update_manager moonraker]\n"
            "channel: stable\n"
            "refresh_interval: 24\n\n"
            "[update_manager klipper]\n"
            "channel: stable\n"
            "report_anomalies: True\n\n"
            "[update_manager client fluidd]\n"
            "type: web\n\n"
            "[update_manager client mainsail]\n"
            "type: web\n"
        )
        out, changed = mc.migrate_text(text)
        self.assertTrue(changed)
        self.assertIn("[update_manager moonraker]", out)
        self.assertIn("[update_manager klipper]", out)
        self.assertIn("channel: stable", out)
        self.assertIn("report_anomalies: True", out)
        self.assertNotIn("\n[update_manager client fluidd]", out)
        self.assertNotIn("\n[update_manager client mainsail]", out)


if __name__ == "__main__":
    unittest.main()
