"""Phase 3Q RC10 corrective regression tests (offline only)."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import phase3q_boot  # noqa: E402
import phase3q_rc10_patches  # noqa: E402
import phase3q_runtime_patch  # noqa: E402
import phase3_release as rel  # noqa: E402


class BootGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "device"
        (self.root / "state").mkdir(parents=True)
        (self.root / "releases").mkdir()
        os.symlink("releases/rc10", self.root / "current")
        self.gate = Path(self.temp.name) / "boot_gate.sh"
        self.gate.write_text(phase3q_boot.BOOT_GATE, encoding="utf-8")
        self.env = dict(os.environ, SONICPAD_RUNTIME_ROOT=str(self.root),
                        SONICPAD_BOOT_ID="test-boot-current")

    def ready(self, release="releases/rc10", boot_id="test-boot-current"):
        (self.root / "state/runtime-ready").write_text(
            "release=%s\nseed_version=rc10\nboot_id=%s\ntime=now\n" %
            (release, boot_id), encoding="utf-8")

    def valid(self):
        p = subprocess.run(
            ["sh", "-c", '. "$1"; sp_runtime_ready_valid; echo $?',
             "sh", str(self.gate)],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=10)
        return p.stdout.decode().strip() == "0"

    def test_stale_boot_or_wrong_release_is_rejected(self):
        (self.root / "state/runtime-ready").write_text(
            "release=releases/rc9\nseed_version=rc10\nboot_id=old-boot\n",
            encoding="utf-8")
        self.assertFalse(self.valid())
        self.ready(boot_id="old-boot")
        self.assertFalse(self.valid())
        self.ready(release="releases/rc8")
        self.assertFalse(self.valid())
        self.ready()
        self.assertTrue(self.valid())

    def test_waiter_blocks_until_current_boot_release_is_ready(self):
        (self.root / "state/runtime-ready").write_text(
            "release=releases/rc10\nseed_version=rc10\nboot_id=old-boot\n",
            encoding="utf-8")
        started = time.monotonic()
        proc = subprocess.Popen(
            ["sh", "-c", '. "$1"; sp_wait_runtime_ready 5; echo $?',
             "sh", str(self.gate)],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(0.4)
        self.assertIsNone(proc.poll())
        self.ready()
        out, _ = proc.communicate(timeout=10)
        self.assertEqual(out.decode().strip(), "0")
        self.assertGreaterEqual(time.monotonic() - started, 0.35)


class BootPatchTests(unittest.TestCase):
    def test_real_boot_asset_gets_gate_early_invalidation_and_boot_id(self):
        text = (HERE / "phase3_assets/usr/lib/sonicpad/runtime_boot.sh").read_text(
            encoding="utf-8")
        patched = phase3q_boot.patch_runtime_boot(text)
        self.assertIn(". /usr/lib/sonicpad/boot_gate.sh", patched)
        self.assertIn("BOOT_ID=$(sp_boot_id)", patched)
        self.assertIn('rm -f "$READY" 2>/dev/null || true', patched)
        self.assertIn('echo "boot_id=$BOOT_ID"', patched)

    def test_consumer_gate_is_idempotent_and_requires_boot_gate(self):
        text = (HERE / "phase3_assets/etc/init.d/sonicpad-health").read_text(
            encoding="utf-8")
        patched = phase3q_boot.patch_consumer(text)
        self.assertIn(". /usr/lib/sonicpad/boot_gate.sh", patched)
        self.assertIn("sp_wait_runtime_ready 300 || return 1", patched)
        self.assertIn('/mnt/UDISK/sonicpad/state/runtime-ready', text)
        self.assertNotIn('/mnt/UDISK/sonicpad/state/runtime-ready', patched)
        self.assertEqual(phase3q_boot.patch_consumer(patched), patched)


class RuntimeIdentityTests(unittest.TestCase):
    def test_installed_rootfs_does_not_hide_effective_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "device"
            (root / "state").mkdir(parents=True)
            (root / "releases").mkdir()
            os.symlink("releases/rc8", root / "current")
            os.symlink("releases/rc7", root / "previous")
            rootfs = base / "rootfs"
            (rootfs / "etc").mkdir(parents=True)
            (rootfs / "etc/sonicpad-release").write_text(
                "rootfs=1.0.6.54.30-rc10\nruntime=rc10\nbase=1.0.6.54.20\n",
                encoding="utf-8")
            (root / ".phase3-activation-rejected").write_text(
                '{"release":"rc10","fallback":"rc8"}', encoding="utf-8")
            doc = rel.runtime_identity(root, rootfs=rootfs)
            self.assertEqual(doc["installed_rootfs"], "1.0.6.54.30-rc10")
            self.assertEqual(doc["installed_runtime"], "rc10")
            self.assertEqual(doc["effective_runtime"], "rc8")
            self.assertTrue(doc["fallback"])
            self.assertTrue(doc["mismatch"])
            self.assertEqual(doc["rejected"]["release"], "rc10")

    def test_runtime_ready_and_identity_carry_current_boot_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "device"
            (root / "state").mkdir(parents=True)
            (root / "releases").mkdir()
            os.symlink("releases/rc10", root / "current")
            (root / "state/runtime-ready").write_text(
                "release=releases/rc10\nseed_version=rc10\n"
                "boot_id=old\ntime=old\n", encoding="utf-8")
            rootfs = base / "rootfs"
            (rootfs / "etc").mkdir(parents=True)
            (rootfs / "etc/sonicpad-release").write_text(
                "rootfs=1.0.6.54.30-rc10\nruntime=rc10\nbase=1.0.6.54.20\n",
                encoding="utf-8")
            with mock.patch.dict(os.environ, {
                    "SONICPAD_BOOT_ID": "new-boot",
                    "SONICPAD_ROOTFS": str(rootfs)}):
                self.assertTrue(rel.sync_runtime_ready(root))
                ready = (root / "state/runtime-ready").read_text(encoding="utf-8")
                self.assertIn("boot_id=new-boot", ready)
                self.assertIn("seed_version=rc10", ready)
                ident = (root / "state/runtime-identity.json").read_text(
                    encoding="utf-8")
                self.assertIn('"effective_runtime": "rc10"', ident)
                self.assertIn('"mismatch": false', ident)


class PatchesTests(unittest.TestCase):
    def test_sprite_ui_sends_selected_rotation_distance(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            target = tree / phase3q_rc10_patches.SPRITE_UI_REL
            target.parent.mkdir(parents=True)
            target.write_bytes(b"prefix rotation_distance:this.rotationDistanceValue suffix")
            out = phase3q_rc10_patches.patch_sprite_ui(tree)
            self.assertTrue(out["changed"])
            self.assertIn(b"rotation_distance:this.rotation_distance", target.read_bytes())
            self.assertFalse(phase3q_rc10_patches.patch_sprite_ui(tree)["changed"])

    def test_moonraker_upload_patch_makes_start_failure_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file_manager.py"
            path.write_text("class FileManager:\n" + phase3q_runtime_patch.OLD,
                            encoding="utf-8")
            out = phase3q_runtime_patch.patch_file_manager(path)
            self.assertTrue(out["changed"])
            text = path.read_text(encoding="utf-8")
            self.assertIn("print_slot", text)
            self.assertIn("print_error", text)
            self.assertIn("409", text)
            self.assertIn("print_started", text)
            self.assertFalse(phase3q_runtime_patch.patch_file_manager(path)["changed"])

    def test_moonraker_klippy_apis_patch_restores_stock_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "klippy_apis.py"
            path.write_text(
                "class KlippyAPI:\n    def __init__(self, config):\n"
                + phase3q_runtime_patch.KLIPPY_APIS_ANCHOR +
                "            self._dummy = True\n\n"
                + phase3q_runtime_patch.KLIPPY_APIS_METHOD_ANCHOR +
                "        pass\n", encoding="utf-8")
            out = phase3q_runtime_patch.patch_klippy_apis(path)
            self.assertTrue(out["changed"])
            text = path.read_text(encoding="utf-8")
            for name in ("/printer/extruder_rotation_distance",
                         "/printer/extruder_gear_ratio",
                         "/printer/set_extruder_rotation_distance",
                         "/printer/set_extruder_gear_ratio"):
                self.assertIn(name, text)
            self.assertIn("_get_extruder_rotation_distance", text)
            self.assertFalse(phase3q_runtime_patch.patch_klippy_apis(path)["changed"])


if __name__ == "__main__":
    unittest.main()
