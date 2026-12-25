"""Tests for embedding the validated RC4/RC5 hotfixes in the RC6 rootfs."""
from pathlib import Path
import hashlib
import shutil
import stat
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO)):
    if path not in sys.path:
        sys.path.insert(0, path)

import phase3f_qt_bridge_hotfix as qt_hotfix  # noqa: E402
import phase3g_virtual_sdcard_fix as vd_fix  # noqa: E402
import phase3g_virtual_sdcard_hotfix as vd_hotfix  # noqa: E402
import phase3h_rc6_hotfixes as hotfixes  # noqa: E402
import phase3_rootfs as rootfs  # noqa: E402

FIXTURE_JS = REPO / "artifacts/phase3f/qt-bridge/frontend-methods-original.js"
ASSETS = HERE / "phase3_assets"


def make_tree(tmp):
    root = Path(tmp) / "rootfs"
    (root / "etc/init.d").mkdir(parents=True)
    (root / "usr/lib/sonicpad").mkdir(parents=True)
    (root / "usr/share/fluidd-pad/js").mkdir(parents=True)
    (root / "usr/share/klipper-brain/printer_config/config").mkdir(parents=True)

    shutil.copy2(FIXTURE_JS, root / qt_hotfix.FRONTEND_REL)
    shutil.copy2(ASSETS / "etc/init.d/sonicpad-builder",
                 root / qt_hotfix.INIT_REL)
    shutil.copy2(ASSETS / "usr/lib/sonicpad/runtime_boot.sh",
                 root / vd_hotfix.RUNTIME_BOOT_REL)
    template = root / vd_fix.DEFAULT_CX_REL
    template.write_text(
        "[virtual_sdcard]\npath: ~/gcode_files\n", encoding="utf-8")
    (root / vd_hotfix.FIX_REL).write_text(
        "# original placeholder\n", encoding="utf-8")
    return root


class ValidatedHotfixPinTests(unittest.TestCase):
    def test_sources_and_expected_hashes_match_physical_validation(self):
        self.assertEqual(hotfixes.sha256_file(hotfixes.ADAPTER_SOURCE),
                         hotfixes.ADAPTER_SHA256)
        self.assertEqual(hotfixes.sha256_file(hotfixes.WRAPPER_SOURCE),
                         hotfixes.WRAPPER_SHA256)
        self.assertEqual(hotfixes.sha256_file(hotfixes.RECONCILER_SOURCE),
                         hotfixes.RECONCILER_SHA256)
        init = (ASSETS / "etc/init.d/sonicpad-builder").read_text("utf-8")
        patched_init = init.replace(qt_hotfix.OLD_INIT_CMD,
                                    qt_hotfix.NEW_INIT_CMD, 1)
        self.assertEqual(
            hashlib.sha256(patched_init.encode("utf-8")).hexdigest(),
            hotfixes.BUILDER_INIT_SHA256)
        boot = (ASSETS / "usr/lib/sonicpad/runtime_boot.sh").read_text("utf-8")
        patched_boot, changed = vd_hotfix.patch_runtime_boot(boot)
        self.assertTrue(changed)
        self.assertEqual(
            hashlib.sha256(patched_boot.encode("utf-8")).hexdigest(),
            hotfixes.RUNTIME_BOOT_SHA256)

    def test_rootfs_key_files_include_hotfix_targets(self):
        expected = {
            qt_hotfix.FRONTEND_REL, qt_hotfix.INIT_REL,
            qt_hotfix.ADAPTER_REL, qt_hotfix.WRAPPER_REL,
            vd_hotfix.FIX_REL, vd_hotfix.RUNTIME_BOOT_REL,
            vd_fix.DEFAULT_CX_REL,
        }
        self.assertTrue(expected.issubset(set(rootfs.KEY_FILES)))


class ValidatedHotfixInstallTests(unittest.TestCase):
    def test_install_embeds_every_hotfix_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            result = hotfixes.install(root, enforce_release_pins=False)
            self.assertEqual(result["schema"],
                             "sonicpad-phase3h-validated-hotfixes/1")
            self.assertTrue(result["verification"]["ok"])
            self.assertTrue(result["qt_bridge"]["verify"]["ok"])
            self.assertTrue(result["virtual_sdcard"]["verify"]["ok"])
            self.assertTrue(result["virtual_sdcard"]["reconcile_on_boot"])

            js = (root / qt_hotfix.FRONTEND_REL).read_text("utf-8")
            self.assertIn("qt_request:this.qtRequest", js)
            self.assertIn('"failed"===t.data.status', js)
            self.assertIn("e.isRequestLoading=!1;e.isGenerareDialogShow=!1", js)

            init = (root / qt_hotfix.INIT_REL).read_text("utf-8")
            self.assertEqual(init.count(qt_hotfix.NEW_INIT_CMD), 1)
            self.assertEqual(init.count(qt_hotfix.OLD_INIT_CMD), 0)
            self.assertIn("mcu_builder.service", qt_hotfix.NEW_INIT_CMD)
            self.assertTrue((root / qt_hotfix.ADAPTER_REL).is_file())
            self.assertTrue((root / qt_hotfix.WRAPPER_REL).is_file())
            self.assertEqual(
                stat.S_IMODE((root / qt_hotfix.WRAPPER_REL).stat().st_mode),
                0o755)
            self.assertEqual(
                stat.S_IMODE((root / qt_hotfix.ADAPTER_REL).stat().st_mode),
                0o644)

            boot = (root / vd_hotfix.RUNTIME_BOOT_REL).read_text("utf-8")
            self.assertEqual(boot.count(vd_hotfix.HOOK_START), 1)
            self.assertEqual(boot.count(vd_hotfix.HOOK_END), 1)
            self.assertIn("phase3g_virtual_sdcard_fix.py apply --root /",
                          boot)
            self.assertTrue((root / vd_hotfix.FIX_REL).is_file())
            self.assertEqual(
                stat.S_IMODE((root / vd_hotfix.FIX_REL).stat().st_mode),
                0o755)
            template = (root / vd_fix.DEFAULT_CX_REL).read_text("utf-8")
            self.assertTrue(vd_fix._cx_has_canonical(
                template, vd_fix.canonical_path("/mnt/UDISK")))

            second = hotfixes.install(root, enforce_release_pins=False)
            self.assertTrue(second["verification"]["ok"])
            init2 = (root / qt_hotfix.INIT_REL).read_text("utf-8")
            boot2 = (root / vd_hotfix.RUNTIME_BOOT_REL).read_text("utf-8")
            self.assertEqual(init2.count(qt_hotfix.NEW_INIT_CMD), 1)
            self.assertEqual(boot2.count(vd_hotfix.HOOK_START), 1)

    def test_missing_hotfix_target_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            (root / qt_hotfix.FRONTEND_REL).unlink()
            with self.assertRaises(ValueError):
                hotfixes.install(root, enforce_release_pins=False)

    def test_release_pin_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp)
            # The fixture deliberately differs from the real production chunk;
            # verify() still checks the patch structure separately from pins.
            hotfixes.install(root, enforce_release_pins=False)
            verification = hotfixes.verify(root, enforce_release_pins=True)
            self.assertFalse(verification["ok"])
            self.assertFalse(verification["release_pins_ok"])
            self.assertTrue(verification["qt_bridge_ok"])
            self.assertTrue(verification["virtual_sdcard_hook_ok"])
            self.assertTrue(verification["default_template_ok"])
            with self.assertRaises(ValueError):
                hotfixes.install(root, enforce_release_pins=True)


if __name__ == "__main__":
    unittest.main()
