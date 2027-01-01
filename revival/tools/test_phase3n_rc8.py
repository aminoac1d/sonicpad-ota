"""RC8 candidate build-architecture and live-overlay regression tests.

These tests are offline.  They cover the RC8 release/schema generalization
and the documented Phase 3J/K live hashes that a real RC7-to-RC8 upgrade must
recognize before replacing them (or must verify as already current).
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase3_build_rc8 as build_rc8  # noqa: E402
import phase3_release as rel  # noqa: E402
import phase3_runtime_manager as manager  # noqa: E402
import phase3h_overlay_migration as overlay  # noqa: E402
import phase3h_rc6_hotfixes as rc6_hotfixes  # noqa: E402
import phase3h_rc7_boot as boot  # noqa: E402
import test_phase3_release as release_fixture  # noqa: E402
import test_phase3h_rc6_hotfixes as rc6_fixture  # noqa: E402
import shutil  # noqa: E402


class RC8BuildDefaults(unittest.TestCase):
    def test_wrapper_sets_rc8_version_schemas_and_architecture(self):
        argv = [
            "--runtime", "runtime.tar.gz",
            "--official-rootfs", "rootfs",
            "--official-swu-dir", "swu",
            "--bootguide-assets", "assets",
            "--recovery-template", "recovery.img",
        ]
        with mock.patch.object(build_rc8.build, "main", return_value=0) as call:
            self.assertEqual(build_rc8.main(argv), 0)
        forwarded = call.call_args[0][0]
        self.assertIn("rc8", forwarded[forwarded.index("--version") + 1])
        self.assertEqual(forwarded[forwarded.index("--swu-version") + 1],
                         "1.0.6.54.28")
        self.assertEqual(forwarded[forwarded.index("--rootfs-version") + 1],
                         "1.0.6.54.28-rc8")
        for flag in ("--ota-isolation", "--validated-hotfixes",
                     "--rc8-architecture"):
            self.assertIn(flag, forwarded)

    def test_wrapper_requires_recovery_template(self):
        self.assertEqual(build_rc8.main(["--runtime", "x"]), 2)


class RC8BootArchitecture(unittest.TestCase):
    def test_versioned_markers_and_unsupported_release(self):
        rc8_start, rc8_end = boot.boot_markers("rc8")
        self.assertEqual(rc8_start, "# rc8-transactional-activation:start")
        self.assertEqual(rc8_end, "# rc8-transactional-activation:end")
        block = boot.boot_block("rc8")
        self.assertIn(rc8_start, block)
        self.assertIn("# boot-activate", block)
        self.assertNotIn(boot.BOOT_START, block)
        rc9_start, rc9_end = boot.boot_markers("rc9")
        self.assertEqual(rc9_start, "# rc9-transactional-activation:start")
        self.assertEqual(rc9_end, "# rc9-transactional-activation:end")
        rc10_start, rc10_end = boot.boot_markers("rc10")
        self.assertEqual(rc10_start, "# rc10-transactional-activation:start")
        self.assertEqual(rc10_end, "# rc10-transactional-activation:end")
        with self.assertRaises(ValueError):
            boot.boot_markers("rc11")

    def test_rc8_installer_writes_rc8_markers_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = rc6_fixture.make_tree(tmp)
            rc6_hotfixes.install(root, enforce_release_pins=False)
            for rel in overlay.MANAGED:
                dest = root / rel
                if dest.exists():
                    continue
                src = rc6_fixture.ASSETS / rel
                if src.is_file():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    import shutil
                    shutil.copy2(src, dest)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if (rel.startswith("etc/init.d/moonraker_service") or
                            rel.startswith("etc/init.d/klipper_service")):
                        dest.write_text(
                            "#!/bin/sh\n# fixture %s\n"
                            "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/moonraker:$CURRENT/moonraker\n"
                            % rel, "utf-8")
                    else:
                        dest.write_text("#!/bin/sh\n# fixture %s\n" % rel,
                                        "utf-8")
                    dest.chmod(0o755)
            result = boot.install(root, "rc8", "1.0.6.54.28-rc8")
            self.assertEqual(result["schema"], "sonicpad-phase3n-rc8-boot/1")
            self.assertTrue(result["verify"]["ok"])
            text = (root / boot.BOOT_REL).read_text("utf-8")
            self.assertEqual(text.count("# rc8-transactional-activation:start"), 1)
            self.assertEqual(text.count("# rc7-transactional-activation:start"), 0)


class RC8OverlayLivePatterns(unittest.TestCase):
    def test_rc7_packaged_and_phase3j_live_hashes_are_known_shadows(self):
        # RC7 packaged runtime_boot, and the Phase 3J BootGuide hotfix runtime
        # boot + health supervisor observed on the real repaired RC7 device.
        self.assertIn(
            "3388f195e5d53df172047ef0d37decaa0e948d7305e0748f19ffd2aa7ae607df",
            overlay.KNOWN_SHADOWS["usr/lib/sonicpad/runtime_boot.sh"])
        self.assertIn(
            "be15e34c0d619917292771193175a1fb0c127809bcd7be07d1d272cc03a95636",
            overlay.KNOWN_SHADOWS["usr/lib/sonicpad/runtime_boot.sh"])
        self.assertIn(
            "e9f718c757043cf45c661facb2f1498e8b3a577c53884e9dc74a8c39c93d2bfb",
            overlay.KNOWN_SHADOWS["usr/lib/sonicpad/health_supervisor.py"])

    def test_documented_phase3k_live_managed_hashes_are_accepted_or_current(self):
        live = REPO / "artifacts/phase3k/live/overlay-managed-manifest.json"
        candidate = REPO / "artifacts/phase3n/rc8-overlay-manifest.json"
        if not live.is_file() or not candidate.is_file():
            self.skipTest("Phase 3K live or RC8 candidate overlay manifest not present")
        doc = json.loads(live.read_text("utf-8"))
        rc8 = json.loads(candidate.read_text("utf-8"))
        self.assertEqual(doc.get("rootfs_version"), "1.0.6.54.27-rc7")
        for rel, rec in doc["files"].items():
            self.assertIn(rel, overlay.MANAGED)
            self.assertIn(rec["desired_sha256"],
                          rc8["files"][rel].get("known_shadow_sha256", []),
                          "live shadow not recognized: " + rel)


class RC8RollbackMarker(unittest.TestCase):
    def test_trial_commit_refreshes_runtime_ready_release_atomically(self):
        case = release_fixture.Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.addCleanup(case.tearDown)
        base = Path(tempfile.mkdtemp(prefix="rc8-commit-marker-"))
        self.addCleanup(lambda: shutil.rmtree(str(base), ignore_errors=True))
        device = base / "device"
        for version in ("rc7", "rc8"):
            case.stage(version)
            archive = base / (version + ".tar.gz")
            rel.pack_release(case.root, version, archive)
            rel.install_archive(device, archive, version=version)
        rel.activate_release(device, "rc7")
        rel.commit_trial(device)
        manager.boot_activate(device, "rc8", require_device_path=False)
        (device / "state").mkdir(parents=True)
        marker = device / "state/runtime-ready"
        marker.write_text(
            "release=releases/rc7\nseed_version=rc8\n"
            "time=2026-01-01T00:00:00Z\n", encoding="utf-8")
        rel.commit_trial(device)
        text = marker.read_text(encoding="utf-8")
        self.assertIn("release=releases/rc8\n", text)
        self.assertIn("seed_version=rc8\n", text)
        self.assertNotIn("release=releases/rc7", text)
        self.assertFalse((device / ".phase3-trial").exists())

    def test_trial_rollback_updates_runtime_ready_release_atomically(self):
        case = release_fixture.Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.addCleanup(case.tearDown)
        base = Path(tempfile.mkdtemp(prefix="rc8-rollback-marker-"))
        self.addCleanup(lambda: shutil.rmtree(str(base), ignore_errors=True))
        device = base / "device"
        for version in ("rc4", "rc8"):
            case.stage(version)
            archive = base / (version + ".tar.gz")
            rel.pack_release(case.root, version, archive)
            rel.install_archive(device, archive, version=version)
        rel.activate_release(device, "rc4")
        rel.commit_trial(device)
        manager.boot_activate(device, "rc8", require_device_path=False)
        (device / "state").mkdir(parents=True)
        marker = device / "state/runtime-ready"
        marker.write_text(
            "release=releases/rc8\nseed_version=rc8\n"
            "time=2026-01-01T00:00:00Z\n", encoding="utf-8")
        rel.rollback_trial(device)
        text = marker.read_text(encoding="utf-8")
        self.assertIn("release=releases/rc4\n", text)
        self.assertIn("seed_version=rc8\n", text)
        self.assertNotIn("release=releases/rc8", text)


if __name__ == "__main__":
    unittest.main()
