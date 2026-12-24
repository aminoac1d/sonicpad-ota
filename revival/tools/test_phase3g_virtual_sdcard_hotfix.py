"""Tests for the persistent runtime_boot hook installer."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3g_virtual_sdcard_hotfix as hotfix  # noqa: E402


class HookPatchTests(unittest.TestCase):
    def test_patch_is_exact_and_idempotent(self):
        sample = '#!/bin/sh\nPY=/usr/bin/python3.7\nif [ ! -e /root/gcode_files ]; then\n    ln -s x /root/gcode_files\nfi\n\nSEED=""\nfor f in x; do :; done\n'
        patched, changed = hotfix.patch_runtime_boot(sample)
        self.assertTrue(changed)
        self.assertEqual(patched.count(hotfix.HOOK_BLOCK), 1)
        self.assertLess(patched.index(hotfix.HOOK_START), patched.index('SEED=""'))
        self.assertIn("phase3g_virtual_sdcard_fix.py apply --root / --udisk /mnt/UDISK", patched)
        again, changed2 = hotfix.patch_runtime_boot(patched)
        self.assertFalse(changed2)
        self.assertEqual(again, patched)
        with self.assertRaises(ValueError):
            hotfix.patch_runtime_boot("#!/bin/sh\n")
        with self.assertRaises(ValueError):
            hotfix.patch_runtime_boot(hotfix.HOOK_START + "\nSEED=\"\"\n")

    def test_apply_verify_rollback_disposable_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            (root / "etc").mkdir(parents=True)
            (root / "etc/sonicpad-release").write_text("runtime=rc4\n", encoding="ascii")
            boot = root / hotfix.RUNTIME_BOOT_REL
            boot.parent.mkdir(parents=True)
            orig = '#!/bin/sh\nPY=/usr/bin/python3.7\n\nSEED=""\n'
            boot.write_text(orig, encoding="utf-8")
            boot.chmod(0o755)
            backup = Path(tmp) / "backup"
            res = hotfix.apply(root, HERE / "phase3g_virtual_sdcard_fix.py",
                               str(backup), allow_unverified_target=True)
            self.assertTrue(res["ok"])
            self.assertTrue(hotfix.verify(root)["ok"])
            self.assertIn(hotfix.HOOK_BLOCK, boot.read_text("utf-8"))
            self.assertTrue((root / hotfix.FIX_REL).is_file())
            self.assertTrue(json.loads((backup / "manifest.json").read_text("utf-8"))["rows"])
            hotfix.rollback(root, str(backup))
            self.assertEqual(boot.read_text("utf-8"), orig)
            self.assertFalse((root / hotfix.FIX_REL).exists())
            self.assertFalse(hotfix.verify(root)["ok"])


if __name__ == "__main__":
    unittest.main()
