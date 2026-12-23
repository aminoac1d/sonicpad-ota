"""Section-aware Moonraker config migration tests (no device access)."""
import configparser
import unittest

import moonraker_config as mc

SAMPLE = """[server]
host: 0.0.0.0
port: 7125
enable_debug_logging: True
klippy_uds_address: /tmp/klippy_uds

[file_manager]
config_path: /mnt/UDISK/printer_config
queue_gcode_uploads: False

[update_manager]
enable_auto_refresh: False

[update_manager client fluidd]
type: web
path: ~/fluidd

[update_manager client mainsail]
type: web

[printer_1]
custom_key: keep-me
"""


class ConfigMigrationTests(unittest.TestCase):
    def test_migrates_warnings_and_is_idempotent(self):
        out, changed = mc.migrate_text(SAMPLE)
        self.assertTrue(changed)
        self.assertEqual(out.count("enable_system_updates: False"), 1)
        self.assertIn("custom_key: keep-me", out)
        self.assertIn("queue_gcode_uploads: False", out)
        self.assertNotIn("\n[update_manager client fluidd]", out)
        self.assertIn("# sonicpad-rc2: disabled obsolete section [update_manager client fluidd]", out)
        self.assertIn("# sonicpad-rc2: enable_debug_logging: True", out)
        self.assertIn("# sonicpad-rc2: config_path: /mnt/UDISK/printer_config", out)
        again, changed2 = mc.migrate_text(out)
        self.assertFalse(changed2)
        self.assertEqual(again, out)

    def test_existing_system_updates_not_duplicated(self):
        text = "[update_manager]\nenable_system_updates: False\nenable_auto_refresh: False\n"
        out, changed = mc.migrate_text(text)
        self.assertFalse(changed)
        self.assertEqual(out.count("enable_system_updates"), 1)

    def test_section_without_trailing_newline(self):
        out, changed = mc.migrate_text("[update_manager]\nenable_auto_refresh: False")
        self.assertIn("enable_system_updates: False\n", out)
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.read_string(out)
        self.assertFalse(cp.getboolean("update_manager", "enable_system_updates"))

    def test_section_with_inline_comment(self):
        out, changed = mc.migrate_text("[update_manager] ; comment\nenable_auto_refresh: False\n")
        self.assertTrue(changed)
        self.assertIn("enable_system_updates: False", out)

    def test_result_parses(self):
        out, _ = mc.migrate_text(SAMPLE)
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.read_string(out)
        self.assertFalse(cp.getboolean("update_manager", "enable_system_updates"))
        self.assertIn("printer_1", cp.sections())

    def test_builtin_update_manager_sections_are_preserved(self):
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
            "type: web\n"
            "path: ~/fluidd\n"
        )
        out, changed = mc.migrate_text(text)
        self.assertTrue(changed)
        cp = configparser.ConfigParser(strict=False, interpolation=None)
        cp.read_string(out)
        self.assertIn("update_manager moonraker", cp.sections())
        self.assertIn("update_manager klipper", cp.sections())
        self.assertEqual(cp.get("update_manager moonraker", "channel"), "stable")
        self.assertEqual(cp.get("update_manager klipper", "channel"), "stable")
        self.assertNotIn("update_manager client fluidd", cp.sections())
        self.assertIn("disabled obsolete section [update_manager client fluidd]", out)


if __name__ == "__main__":
    unittest.main()
