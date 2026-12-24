"""Tests for the persistent all-slot Klipper virtual_sdcard path fix."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3g_virtual_sdcard_fix as fix  # noqa: E402


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class RewriteTests(unittest.TestCase):
    def test_preserves_comments_and_other_sections(self):
        old = ("# keep me\n[printer]\nkinematics: cartesian\n\n"
               "[virtual_sdcard]\n# old path comment\npath: /root/printer_data/gcodes\n"
               "[heater_bed]\nheater_pin: PA7\n")
        new_text, changed = fix._rewrite_cx(old, "/mnt/UDISK/.crealityprint/upload")
        self.assertTrue(changed)
        self.assertIn("# keep me\n[printer]\nkinematics: cartesian", new_text)
        self.assertIn("# old path comment", new_text)
        self.assertIn("path: /mnt/UDISK/.crealityprint/upload\n", new_text)
        self.assertNotIn("/root/printer_data/gcodes", new_text)
        self.assertIn("[heater_bed]\nheater_pin: PA7\n", new_text)

    def test_inserts_missing_path_and_missing_section(self):
        new_text, changed = fix._rewrite_cx("[virtual_sdcard]\n", "/mnt/UDISK/.crealityprint/upload")
        self.assertTrue(changed)
        self.assertIn("path: /mnt/UDISK/.crealityprint/upload", new_text)
        new_text, changed = fix._rewrite_cx("[printer]\nkinematics: cartesian\n",
                                            "/mnt/UDISK/.crealityprint/upload")
        self.assertTrue(changed)
        self.assertIn("[virtual_sdcard]\npath: /mnt/UDISK/.crealityprint/upload", new_text)
        self.assertIn("[printer]\nkinematics: cartesian", new_text)


class ApplyTests(unittest.TestCase):
    def make_root(self, tmp):
        root = Path(tmp) / "root"
        udisk = root / "mnt/UDISK"
        upload = udisk / ".crealityprint/upload"
        upload.mkdir(parents=True)
        (upload / "existing_user_print.gcode").write_text("G28\nM104 S0\n", encoding="utf-8")
        (upload / "subdir").mkdir()
        (upload / "subdir/keep.gcode").write_text("; keep\n", encoding="utf-8")
        for name, content in (
            ("printer_config", "[virtual_sdcard]\npath: /root/printer_data/gcodes\n"),
            ("printer_config2", None),
            ("printer_config3", "[printer]\nkinematics: cartesian\n\n[virtual_sdcard]\npath: ~/gcode_files\n# tail\n"),
            ("printer_config4", None),
        ):
            d = udisk / name
            d.mkdir(parents=True)
            if content is not None:
                (d / "cx_printer.cfg").write_text(content, encoding="utf-8")
        default = root / "usr/share/klipper-brain/printer_config/config/cx_printer.cfg"
        default.parent.mkdir(parents=True)
        default.write_text("[virtual_sdcard]\npath: ~/gcode_files\n", encoding="utf-8")
        link = root / "root/gcode_files"
        link.parent.mkdir(parents=True)
        link.symlink_to("/root/printer_data/gcodes")
        return root, udisk

    def test_apply_verify_idempotence_rollback_and_file_preservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, udisk = self.make_root(tmp)
            before = sha(udisk / ".crealityprint/upload/existing_user_print.gcode")
            backup = Path(tmp) / "backup"
            result = fix.apply(root, "/mnt/UDISK", str(backup))
            self.assertTrue(result["ok"])
            self.assertTrue(result["changed"])
            self.assertTrue(result["gcode_files_preserved"])
            self.assertTrue(result["verify"]["ok"])
            canonical = "/mnt/UDISK/.crealityprint/upload"
            for name in fix.SLOT_DIRS:
                text = (udisk / name / "cx_printer.cfg").read_text("utf-8")
                self.assertIn("path: " + canonical, text)
                self.assertNotIn("/root/printer_data/gcodes", text)
                self.assertNotIn("~/gcode_files", text)
            self.assertIn("path: " + canonical,
                          (root / fix.DEFAULT_CX_REL).read_text("utf-8"))
            self.assertEqual(os.readlink(str(root / "root/gcode_files")), canonical)
            self.assertEqual(sha(udisk / ".crealityprint/upload/existing_user_print.gcode"), before)
            self.assertEqual((udisk / ".crealityprint/upload/subdir/keep.gcode").read_text("utf-8"),
                             "; keep\n")
            manifest = json.loads((backup / "manifest.json").read_text("utf-8"))
            self.assertTrue(manifest["gcode_files_preserved"])
            self.assertTrue(manifest["gcode_files_before"])
            # second apply is a no-op and leaves the existing G-code files alone
            second = fix.apply(root, "/mnt/UDISK", str(Path(tmp) / "backup2"))
            self.assertFalse(second["changed"])
            self.assertTrue(second["verify"]["ok"])
            self.assertEqual(sha(udisk / ".crealityprint/upload/existing_user_print.gcode"), before)
            # rollback removes created slot helpers and restores old text/link
            rollback = fix.rollback(root, str(backup))
            self.assertTrue(rollback["ok"])
            self.assertIn("/root/printer_data/gcodes",
                          (udisk / "printer_config/cx_printer.cfg").read_text("utf-8"))
            self.assertFalse((udisk / "printer_config2/cx_printer.cfg").exists())
            self.assertFalse((udisk / "printer_config4/cx_printer.cfg").exists())
            self.assertIn("~/gcode_files",
                          (udisk / "printer_config3/cx_printer.cfg").read_text("utf-8"))
            self.assertEqual(os.readlink(str(root / "root/gcode_files")),
                             "/root/printer_data/gcodes")
            self.assertFalse(fix.verify(root, "/mnt/UDISK")["ok"])
            self.assertEqual(sha(udisk / ".crealityprint/upload/existing_user_print.gcode"), before)

    def test_verify_detects_wrong_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, udisk = self.make_root(tmp)
            fix.apply(root, "/mnt/UDISK", str(Path(tmp) / "backup"))
            (udisk / "printer_config3/cx_printer.cfg").write_text(
                "[virtual_sdcard]\npath: /root/printer_data/gcodes\n", encoding="utf-8")
            v = fix.verify(root, "/mnt/UDISK")
            self.assertFalse(v["ok"])
            self.assertFalse(next(r for r in v["files"] if r["rel"].endswith("printer_config3/cx_printer.cfg"))["ok"])


if __name__ == "__main__":
    unittest.main()
