"""RC7 regressions for the real RC4-to-RC6 upgrade failures.

The fixture reproduces the physical state: the firmware rootfs contains the
new guarded routing-proxy init, but the shared persistent overlay still holds
the old 1,048-byte init (SHA 11712d31...) without --ota-isolation.  All tests
are offline and use temporary directories only.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase3_rootfs as rootfs  # noqa: E402
import phase3_runtime_manager as manager  # noqa: E402
import phase3_release as rel  # noqa: E402
import phase3_swu  # noqa: E402
import phase3h_overlay_migration as overlay  # noqa: E402
import phase3h_rc6_hotfixes as rc6_hotfixes  # noqa: E402
import phase3h_rc7_boot as rc7_boot  # noqa: E402
import test_phase3_release as release_fixture  # noqa: E402
import test_phase3f_rc4_postboot_hotfix as init_fixture  # noqa: E402
import test_phase3h_rc6_hotfixes as rc6_fixture  # noqa: E402

REAL_RC4_ROUTING = HERE / "phase3_assets/etc/init.d/sonicpad-routing-proxy"
REAL_RC4_ROUTING_SHA = "11712d31a0874617add20dae63c15db224c8c6dbf2ef52ddf9e3efd161e5943d"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha(Path(path).read_bytes())


class OverlayMigrationRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="rc7-overlay-test-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "device"
        self.upper = self.root / "overlay/upper"
        self.state = self.base / "state"
        self.upper.mkdir(parents=True)
        # Canonical RC7 lower files for every managed path.
        self.lower = {}
        for rel in overlay.MANAGED:
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if rel.startswith("etc/init.d/"):
                data = (b"#!/bin/sh /etc/rc.common\n# rc7 canonical " +
                        rel.encode("ascii") + b"\n")
            else:
                data = ("rc7 canonical " + rel + "\n").encode("ascii")
            self.lower[rel] = data
            p.write_bytes(data)
            p.chmod(0o755 if rel.startswith("etc/init.d/") else 0o644)
        # The fixed RC7 routing-proxy lower is capability-aware and compatible
        # with both the RC4 fallback and the RC7 runtime.
        lower_routing, status = rootfs.patch_routing_proxy_init_text(
            REAL_RC4_ROUTING.read_text("utf-8"))
        self.assertEqual(status, "patched")
        self.root.joinpath("etc/init.d/sonicpad-routing-proxy").write_text(lower_routing, "utf-8")
        self.lower["etc/init.d/sonicpad-routing-proxy"] = lower_routing.encode("utf-8")
        self.info = overlay.write_manifest(self.root, "rc7", "1.0.6.54.27-rc7")
        self.manifest_path = self.root / overlay.MANIFEST_REL
        self.manifest = json.loads(self.manifest_path.read_text("utf-8"))
        # Add the real persistent RC4 upper routing proxy (no isolation flag).
        old_routing = REAL_RC4_ROUTING.read_bytes()
        self.assertEqual(sha(old_routing), REAL_RC4_ROUTING_SHA)
        self.assertEqual(self.manifest["files"]["etc/init.d/sonicpad-routing-proxy"]["known_shadow_sha256"].count(REAL_RC4_ROUTING_SHA), 1)
        self._put_upper("etc/init.d/sonicpad-routing-proxy", old_routing)
        self.old_routing = old_routing
        # A second real class: guarded shared Klipper init with an older body.
        guarded_name = "etc/init.d/klipper_service"
        old_body = b"#!/bin/sh /etc/rc.common\n# old shared body\n"
        self.old_guarded = overlay.guarded_payload(guarded_name, old_body)
        legacy = self.upper / overlay.LEGACY_DIR_REL / "klipper_service"
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_bytes(b"legacy slot A original\n")
        self._put_upper(guarded_name, self.old_guarded)
        # Old overlay runtime_boot differs from RC7's activation-aware script.
        self.old_boot = b"#!/bin/sh\n# old overlay RC6 runtime_boot\n"
        self._put_upper("usr/lib/sonicpad/runtime_boot.sh", self.old_boot)
        self._add_known("etc/init.d/klipper_service", self.old_guarded)
        self._add_known("usr/lib/sonicpad/runtime_boot.sh", self.old_boot)
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2, sort_keys=True) + "\n", "utf-8")
        # Printer data is outside the managed set and must stay byte-identical.
        self.printer_data = self.base / "UDISK/printer_config/printer.cfg"
        self.printer_data.parent.mkdir(parents=True)
        self.printer_data.write_text("[printer]\nkinematics: none\n", "utf-8")
        self.gcode = self.base / "UDISK/.crealityprint/upload/job.gcode"
        self.gcode.parent.mkdir(parents=True)
        self.gcode.write_bytes(b"G28\n")

    def _put_upper(self, rel, data):
        p = self.upper / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        # In a real overlay the merged path presents the upper copy.
        merged = self.root / rel
        merged.parent.mkdir(parents=True, exist_ok=True)
        merged.write_bytes(data)

    def _add_known(self, rel, data):
        known = self.manifest["files"][rel]["known_shadow_sha256"]
        if sha(data) not in known:
            known.append(sha(data))

    def _apply(self, **kw):
        return overlay.apply(str(self.root), str(self.upper), str(self.manifest_path),
                             str(self.root / overlay.PAYLOAD_REL), str(self.state), **kw)

    def test_actual_rc4_overlay_routing_proxy_is_reconciled_and_backed_up(self):
        before_printer = self.printer_data.read_bytes()
        before_gcode = self.gcode.read_bytes()
        backup = self.base / "backup"
        result = self._apply(backup_root=str(backup))
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "applied")
        self.assertEqual(result["changed"], 3)
        merged = self.root / "etc/init.d/sonicpad-routing-proxy"
        desired = self.manifest["files"]["etc/init.d/sonicpad-routing-proxy"]["desired_sha256"]
        self.assertEqual(sha_file(merged), desired)
        routing_text = merged.read_text("utf-8")
        self.assertEqual(routing_text.count("--ota-isolation"), 2)
        self.assertIn('OTA_FLAG=""', routing_text)
        self.assertIn('OTA_FLAG="--ota-isolation"', routing_text)
        self.assertIn("--dynamic-origin $OTA_FLAG", routing_text)
        self.assertNotIn("--dynamic-origin --ota-isolation", routing_text)
        self.assertEqual(sha_file(backup / "files/etc/init.d/sonicpad-routing-proxy"), REAL_RC4_ROUTING_SHA)
        saved = json.loads((backup / "manifest.json").read_text("utf-8"))
        self.assertEqual(saved["status"], "committed")
        rows = {r["rel"]: r for r in saved["updated"]}
        self.assertEqual(rows["etc/init.d/sonicpad-routing-proxy"]["old_sha256"], REAL_RC4_ROUTING_SHA)
        # Guarded shared script gets the audited body while retaining slot-A dispatch.
        k = (self.root / "etc/init.d/klipper_service").read_bytes()
        self.assertTrue(k.startswith(b"#!/bin/sh /etc/rc.common\n"))
        self.assertIn(b"# begin RC4 slot-A compatibility\n", k)
        self.assertIn(b"exec /usr/lib/sonicpad/legacy-a-init/klipper_service ", k)
        self.assertNotIn(b"/legacy-a-init/etc/init.d/", k)
        self.assertTrue(k.endswith(self.lower["etc/init.d/klipper_service"].split(b"\n", 2)[1] + b"\n"))
        self.assertEqual((self.upper / overlay.LEGACY_DIR_REL / "klipper_service").read_bytes(),
                         b"legacy slot A original\n")
        self.assertEqual((self.root / "usr/lib/sonicpad/runtime_boot.sh").read_bytes(),
                         b"rc7 canonical usr/lib/sonicpad/runtime_boot.sh\n")
        self.assertEqual(self.printer_data.read_bytes(), before_printer)
        self.assertEqual(self.gcode.read_bytes(), before_gcode)
        ledger = json.loads((self.state / overlay.LEDGER_NAME).read_text("utf-8"))
        self.assertEqual(ledger["status"], "applied")
        self.assertEqual(ledger["rootfs_version"], "1.0.6.54.27-rc7")
        self.assertTrue(ledger["verification"]["ok"])
        # A second boot is a verified no-op, not another backup.
        again = self._apply()
        self.assertEqual(again["status"], "already-applied")
        self.assertFalse((self.state.parent / "overlay-backups").exists())
        # Explicit recovery can restore the exact pre-migration upper files.
        restored = overlay.rollback(str(self.root), str(backup))
        self.assertTrue(restored["ok"])
        self.assertEqual(sha_file(merged), REAL_RC4_ROUTING_SHA)
        self.assertEqual(sha((self.root / "etc/init.d/klipper_service").read_bytes()), sha(self.old_guarded))
        self.assertEqual((self.root / "usr/lib/sonicpad/runtime_boot.sh").read_bytes(), self.old_boot)

    def test_unknown_upper_hash_is_preserved_and_fails_closed(self):
        unknown = b"#!/bin/sh\n# local unknown modification\n"
        self._put_upper("etc/init.d/sonicpad-routing-proxy", unknown)
        # Merged view initially reflects the upper modification.
        (self.root / "etc/init.d/sonicpad-routing-proxy").write_bytes(unknown)
        backup_root = self.base / "must-not-exist"
        with self.assertRaisesRegex(ValueError, "unknown upper hash preserved"):
            self._apply(backup_root=str(backup_root))
        self.assertEqual((self.upper / "etc/init.d/sonicpad-routing-proxy").read_bytes(), unknown)
        self.assertEqual((self.root / "etc/init.d/sonicpad-routing-proxy").read_bytes(), unknown)
        self.assertFalse(backup_root.exists())
        conflict = json.loads((self.state / "overlay-migration-conflict.json").read_text("utf-8"))
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["conflicts"][0]["rel"], "etc/init.d/sonicpad-routing-proxy")

    def test_interrupted_transaction_is_restored_before_retry(self):
        interrupted = self.base / "interrupted-backup"
        old_dir = interrupted / "files/etc/init.d"
        old_dir.mkdir(parents=True)
        (old_dir / "sonicpad-routing-proxy").write_bytes(self.old_routing)
        entry = {"rel": "etc/init.d/sonicpad-routing-proxy", "action": "replace",
                 "old_sha256": REAL_RC4_ROUTING_SHA, "old_mode": "0755",
                 "desired_sha256": self.manifest["files"]["etc/init.d/sonicpad-routing-proxy"]["desired_sha256"]}
        (interrupted / "manifest.json").write_text(json.dumps({
            "schema": overlay.BACKUP_SCHEMA, "status": "prepared", "updated": [entry]}), "utf-8")
        self.state.mkdir(parents=True)
        (self.state / overlay.LEDGER_NAME).write_text(json.dumps({
            "schema": overlay.LEDGER_SCHEMA, "status": "in_progress",
            "manifest_sha256": self.info["manifest_sha256"], "backup_dir": str(interrupted),
            "rootfs_version": "1.0.6.54.27-rc7"}), "utf-8")
        # Simulate a crash after merged routing was partially replaced but before commit.
        (self.root / "etc/init.d/sonicpad-routing-proxy").write_bytes(
            b"partial crash write")
        new_backup = self.base / "retry-backup"
        result = self._apply(backup_root=str(new_backup))
        self.assertEqual(result["status"], "applied")
        self.assertTrue((new_backup / "files/etc/init.d/sonicpad-routing-proxy").is_file())
        self.assertEqual(sha((new_backup / "files/etc/init.d/sonicpad-routing-proxy").read_bytes()),
                         REAL_RC4_ROUTING_SHA)
        self.assertIn("--ota-isolation",
                      (self.root / "etc/init.d/sonicpad-routing-proxy").read_text("utf-8"))
        ledger = json.loads((self.state / overlay.LEDGER_NAME).read_text("utf-8"))
        self.assertEqual(ledger["status"], "applied")
        self.assertEqual(ledger["backup_dir"], str(new_backup))

    def test_bad_guard_first_upper_is_repaired_to_executable_payload(self):
        rel = "etc/init.d/klipper_service"
        lower = self.lower[rel]
        bad = (b"# begin RC4 slot-A compatibility\n"
               b"# Overlay is shared by slots A/B; preserve the original legacy slot-A init behavior.\n"
               b"if [ ! -f /etc/sonicpad-release ]; then\n"
               b"    exec /usr/lib/sonicpad/legacy-a-init/etc/init.d/klipper_service "
               b"\"${action:-start}\" \"$@\"\n"
               b"fi\n# end RC4 slot-A compatibility\n" + lower)
        self._put_upper(rel, bad)
        self._add_known(rel, bad)
        self.manifest_path.write_text(
            json.dumps(self.manifest, indent=2, sort_keys=True) + "\n", "utf-8")
        backup = self.base / "repair-bad-guard"
        result = self._apply(backup_root=str(backup))
        self.assertEqual(result["status"], "applied")
        repaired = (self.root / rel).read_bytes()
        self.assertEqual(sha(repaired), self.manifest["files"][rel]["desired_sha256"])
        self.assertTrue(repaired.startswith(b"#!/bin/sh /etc/rc.common\n"))
        self.assertIn(b"exec /usr/lib/sonicpad/legacy-a-init/klipper_service ", repaired)
        self.assertNotIn(b"/legacy-a-init/etc/init.d/", repaired)
        self.assertEqual(sha_file(backup / "files" / rel), sha(bad))

    def test_guarded_payloads_are_directly_executable_and_dispatch_legacy(self):
        with tempfile.TemporaryDirectory(prefix="rc7-direct-exec-") as tmp:
            base = Path(tmp)
            legacy_dir = base / "usr/lib/sonicpad/legacy-a-init"
            legacy_dir.mkdir(parents=True)
            release_marker = base / "etc/sonicpad-release"
            release_marker.parent.mkdir(parents=True)
            for rel in overlay.GUARDED:
                name = rel.rsplit("/", 1)[-1]
                lower = (b"#!/bin/sh\necho rc7-body-" + name.encode("ascii") +
                         b' "$@"\n')
                guarded = overlay.guarded_payload(
                    rel, lower, legacy_dir=str(legacy_dir),
                    release_marker=str(release_marker))
                script = base / "bin" / name
                script.parent.mkdir(parents=True, exist_ok=True)
                script.write_bytes(guarded)
                script.chmod(0o755)
                legacy = legacy_dir / name
                legacy.write_bytes(
                    b"#!/bin/sh\necho legacy-body-" + name.encode("ascii") +
                    b' "$@"\n')
                legacy.chmod(0o755)
                # With /etc/sonicpad-release present (RC7/new-slot path), the
                # real kernel executes the generated file using its byte-0 shebang.
                release_marker.write_text("runtime=rc7\n", "utf-8")
                r7 = subprocess.run([str(script), "enabled"], capture_output=True,
                                    text=True, timeout=10)
                self.assertEqual(r7.returncode, 0, r7.stderr)
                self.assertEqual(r7.stdout.strip(), "rc7-body-" + name + " enabled")
                # Without the release marker (legacy slot-A path), the guard
                # must exec the legacy payload by its correct basename.
                release_marker.unlink()
                rlegacy = subprocess.run([str(script), "enabled"],
                                         capture_output=True, text=True, timeout=10)
                self.assertEqual(rlegacy.returncode, 0, rlegacy.stderr)
                self.assertTrue(rlegacy.stdout.strip().startswith(
                    "legacy-body-" + name + " "))
                self.assertIn("enabled", rlegacy.stdout)
                self.assertNotIn("rc7-body", rlegacy.stdout)
                self.assertFalse(release_marker.exists())

    def test_generated_routing_proxy_init_selects_flag_for_rc7_and_not_rc4(self):
        with tempfile.TemporaryDirectory(prefix="rc7-routing-exec-") as tmp:
            base = Path(tmp)
            current = base / "current"
            prog = current / "python/bin/python3.12"
            prog.parent.mkdir(parents=True)
            prog.write_text("#!/bin/sh\nexit 0\n", "utf-8")
            prog.chmod(0o755)
            ready = base / "state/runtime-ready"
            ready.parent.mkdir(parents=True)
            ready.write_text("release=releases/rc7\n", "utf-8")
            text, status = rootfs.patch_routing_proxy_init_text(
                REAL_RC4_ROUTING.read_text("utf-8"))
            self.assertEqual(status, "patched")
            harness = text.replace("#!/bin/sh /etc/rc.common\n", "#!/bin/sh\n", 1)
            harness = harness.replace("CURRENT=/mnt/UDISK/sonicpad/current",
                                      "CURRENT=" + str(current))
            harness = harness.replace("/mnt/UDISK/sonicpad/state/runtime-ready",
                                      str(ready))
            harness += (
                "\nprocd_open_instance() { :; }\n"
                "procd_set_param() { printf 'PROCD_ARG:%s\\n' \"$@\"; }\n"
                "procd_close_instance() { :; }\n"
                "start_service\n")
            runner = base / "routing-proxy-harness"
            runner.write_text(harness, "utf-8")
            runner.chmod(0o755)
            moddir = current / "builder/mcu_builder"
            moddir.mkdir(parents=True)
            module = moddir / "routing_proxy.py"
            # RC4 fallback module has no --ota-isolation option.
            module.write_text("ap.add_argument('--port')\n", "utf-8")
            r4 = subprocess.run([str(runner)], capture_output=True, text=True, timeout=10)
            self.assertEqual(r4.returncode, 0, r4.stderr)
            self.assertIn("PROCD_ARG:--dynamic-origin\n", r4.stdout)
            self.assertNotIn("PROCD_ARG:--ota-isolation\n", r4.stdout)
            # RC7 module declares the option; the guarded flag must be passed.
            module.write_text(
                "ap.add_argument('--ota-isolation', action='store_true')\n", "utf-8")
            r7 = subprocess.run([str(runner)], capture_output=True, text=True, timeout=10)
            self.assertEqual(r7.returncode, 0, r7.stderr)
            self.assertIn("PROCD_ARG:--dynamic-origin\n", r7.stdout)
            self.assertIn("PROCD_ARG:--ota-isolation\n", r7.stdout)

    def test_tampered_manifest_set_is_refused(self):
        self.manifest["files"].pop("etc/init.d/sonicpad-health")
        self.manifest_path.write_text(json.dumps(self.manifest), "utf-8")
        with self.assertRaisesRegex(ValueError, "managed set differs"):
            self._apply()


class RuntimeBootActivationTests(unittest.TestCase):
    def setUp(self):
        self.case = release_fixture.Tests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.addCleanup(self.case.tearDown)
        self.base = Path(tempfile.mkdtemp(prefix="rc7-runtime-test-"))
        self.addCleanup(lambda: shutil.rmtree(str(self.base), ignore_errors=True))
        self.device = self.base / "device"

    def install(self, version):
        self.case.stage(version)
        out = self.base / (version + ".tar.gz")
        rel.pack_release(self.case.root, version, out)
        return rel.install_archive(self.device, out, version=version)

    def current(self):
        return rel.link_value(self.device, "current")

    def test_boot_activates_new_seed_even_when_old_release_is_valid(self):
        self.install("rc4")
        self.install("rc7")
        rel.activate_release(self.device, "rc4")
        rel.commit_trial(self.device)
        self.assertEqual(self.current(), "rc4")
        result = manager.boot_activate(self.device, "rc7", require_device_path=False)
        self.assertEqual(result["action"], "activated-trial")
        self.assertEqual(result["active"], "rc7")
        self.assertEqual(result["previous"], "rc4")
        self.assertEqual(self.current(), "rc7")
        self.assertEqual(rel.link_value(self.device, "previous"), "rc4")
        trial = json.loads((self.device / ".phase3-trial").read_text("utf-8"))
        self.assertEqual(trial["current"], "rc7")
        self.assertEqual(trial["old_current"], "rc4")
        self.assertEqual(trial["manifest_sha256"], rel.manifest_sha256(self.device / "releases/rc7"))
        # Same seed on next boot after commit is a strict no-op.
        rel.commit_trial(self.device)
        again = manager.boot_activate(self.device, "rc7", require_device_path=False)
        self.assertEqual(again["action"], "already-active")
        self.assertFalse((self.device / ".phase3-trial").exists())
        self.assertEqual(rel.link_value(self.device, "previous"), "rc4")

    def test_failed_trial_is_rejected_once_and_falls_back_without_reboot_loop(self):
        self.install("rc4")
        self.install("rc7")
        rel.activate_release(self.device, "rc4")
        rel.commit_trial(self.device)
        manager.boot_activate(self.device, "rc7", require_device_path=False)
        # Health supervisor timeout / failed restart restores rc4.
        restored = rel.rollback_trial(self.device)
        self.assertEqual(restored, "rc4")
        self.assertEqual(self.current(), "rc4")
        rejected = rel.rejected_activation(self.device)
        self.assertEqual(rejected["release"], "rc7")
        self.assertEqual(rejected["fallback"], "rc4")
        # Next boot must not retry the same failed manifest.
        stayed = manager.boot_activate(self.device, "rc7", require_device_path=False)
        self.assertEqual(stayed["action"], "stayed-on-rejected-fallback")
        self.assertEqual(stayed["active"], "rc4")
        self.assertEqual(self.current(), "rc4")
        self.assertFalse((self.device / ".phase3-trial").exists())
        # An explicitly approved activation clears rejection and creates a new trial.
        rel.activate_release(self.device, "rc7")
        self.assertFalse((self.device / rel.REJECTED_MARKER).exists())
        self.assertEqual(self.current(), "rc7")
        rel.commit_trial(self.device)
        self.assertEqual(self.current(), "rc7")

    def test_explicit_rollback_prevents_automatic_reactivation(self):
        self.install("rc4")
        self.install("rc7")
        rel.activate_release(self.device, "rc4")
        rel.commit_trial(self.device)
        manager.boot_activate(self.device, "rc7", require_device_path=False)
        rel.commit_trial(self.device)
        self.assertEqual(rel.rollback(self.device), "rc4")
        stayed = manager.boot_activate(self.device, "rc7", require_device_path=False)
        self.assertEqual(stayed["action"], "stayed-on-rejected-fallback")
        self.assertEqual(self.current(), "rc4")

    def test_rc7_boot_installer_requires_validated_rc6_boot_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = rc6_fixture.make_tree(tmp)
            rc6_hotfixes.install(root, enforce_release_pins=False)
            # Complete the full installable shape for every managed init/lib
            # (make_tree only carries the hotfix targets).
            for rel in overlay.MANAGED:
                dest = root / rel
                if dest.exists():
                    continue
                src = rc6_fixture.ASSETS / rel
                if src.is_file():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if (rel.startswith("etc/init.d/moonraker_service") or
                            rel.startswith("etc/init.d/klipper_service")):
                        # Realistic lower fixture: the multiprinter build step
                        # patches the existing PYTHONPATH line in this script.
                        dest.write_text(
                            "#!/bin/sh\n# fixture %s\n"
                            "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/moonraker:$CURRENT/moonraker\n"
                            % rel, "utf-8")
                    else:
                        dest.write_text("#!/bin/sh\n# fixture %s\n" % rel, "utf-8")
                    dest.chmod(0o755)
            result = rc7_boot.install(root, "rc7", "1.0.6.54.27-rc7")
            self.assertEqual(result["schema"], "sonicpad-phase3i-rc7-boot/1")
            self.assertTrue(result["verify"]["ok"])
            init = (root / "etc/init.d/sonicpad-runtime").read_text("utf-8")
            self.assertLess(init.index("phase3h_overlay_migration.py"),
                            init.index("/usr/lib/sonicpad/runtime_boot.sh"))
            boot = (root / "usr/lib/sonicpad/runtime_boot.sh").read_text("utf-8")
            self.assertEqual(boot.count(rc7_boot.BOOT_START), 1)
            self.assertIn('boot-activate --root "$ROOT" --version "$SEED_VERSION"', boot)
            self.assertIn('verify --root "$ROOT" --version "$BOOT_ACTIVE_VERSION"', boot)
            manifest = json.loads((root / overlay.MANIFEST_REL).read_text("utf-8"))
            self.assertEqual(manifest["schema"], overlay.SCHEMA)
            self.assertEqual(len(manifest["files"]), 18)
            for rel, rec in manifest["files"].items():
                self.assertEqual(sha_file(root / rel), rec["canonical_sha256"], rel)
                self.assertEqual(sha_file(root / overlay.PAYLOAD_REL / rel), rec["desired_sha256"], rel)


class MoonrakerTLSEnvironmentTests(unittest.TestCase):
    def test_all_moonraker_slots_use_modern_pinned_ca_bundle_with_verification_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            for slot in (1, 2, 3, 4):
                path = Path(tmp) / ("moonraker%d" % slot)
                path.write_text(init_fixture.mock_init("moonraker", slot), "utf-8")
                rootfs.patch_one_init(path, True, slot)
                text = path.read_text("utf-8")
                self.assertEqual(text.count("SSL_CERT_FILE=$CURRENT/site/moonraker/certifi/cacert.pem"), 1)
                self.assertEqual(text.count("REQUESTS_CA_BUNDLE=$CURRENT/site/moonraker/certifi/cacert.pem"), 1)
                self.assertNotIn("/usr/share/moonraker-env", text)
                for forbidden in ("CERT_NONE", "check_hostname = False", "verify=False",
                                  "check_hostname=False"):
                    self.assertNotIn(forbidden, text)
            for slot in (1, 2, 3, 4):
                path = Path(tmp) / ("klipper%d" % slot)
                path.write_text(init_fixture.mock_init("klipper", slot), "utf-8")
                rootfs.patch_one_init(path, False, slot)
                self.assertNotIn("SSL_CERT_FILE", path.read_text("utf-8"))

    def test_tls_override_is_scoped_to_moonraker_not_global_disabling(self):
        source = (HERE / "phase3_rootfs.py").read_text("utf-8")
        self.assertIn("SSL_CERT_FILE=$CURRENT/site/moonraker/certifi/cacert.pem", source)
        self.assertNotIn("CERT_NONE", source)
        self.assertNotIn("_create_unverified_context", source)


class SlotSemanticsMetadataTests(unittest.TestCase):
    SAMPLE = '''
    stable = {
        now_A_next_B = {
            images: (
                { filename = "kernel"; device = "/dev/by-name/bootB"; },
                { filename = "rootfs"; device = "/dev/by-name/rootfsB"; },
                { filename = "uboot"; type = "awuboot"; }
            );
            bootenv: (
                { name = "swu_mode"; value = ""; },
                { name = "boot_partition"; value = "bootB"; },
                { name = "root_partition"; value = "rootfsB"; },
                { name = "systemAB_next"; value = "B"; },
                { name = "swu_version"; value = "1.0.6.54.27"; },
                { name = "build_type"; value = "release"; },
                { name = "swu_next"; value = "reboot"; }
            );
        };
        now_B_next_A = {
            images: (
                { filename = "kernel"; device = "/dev/by-name/bootA"; },
                { filename = "rootfs"; device = "/dev/by-name/rootfsA"; }
            );
            bootenv: (
                { name = "swu_mode"; value = ""; },
                { name = "boot_partition"; value = "bootA"; },
                { name = "root_partition"; value = "rootfsA"; },
                { name = "systemAB_next"; value = "A"; },
                { name = "swu_version"; value = "1.0.6.54.27"; },
                { name = "build_type"; value = "release"; },
                { name = "swu_next"; value = "reboot"; }
            );
        };
    };
'''

    def test_swu_metadata_truthfully_reports_inactive_slot_overwrite(self):
        fx = phase3_swu.slot_effects(self.SAMPLE, "1.0.6.54.27")
        self.assertFalse(fx["automatic_boot_fallback"])
        self.assertFalse(fx["legacy_slot_a_preserved_from_bootB"])
        b = fx["from_boot"]["B"]
        self.assertEqual(b["target_slot"], "A")
        self.assertEqual(b["writes_boot"], "/dev/by-name/bootA")
        self.assertEqual(b["writes_rootfs"], "/dev/by-name/rootfsA")
        self.assertEqual(b["active_root_after"], "mmcblk0p7")
        self.assertFalse(b["writes_uboot"])
        self.assertEqual(b["previous_project_release_slot"], "B")
        a = fx["from_boot"]["A"]
        self.assertEqual(a["target_slot"], "B")
        self.assertTrue(a["writes_uboot"])
        self.assertEqual(a["active_root_after"], "mmcblk0p8")
        self.assertIn("not recoverable", b["note"])


if __name__ == "__main__":
    unittest.main()
