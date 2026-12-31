"""Phase 3N-C recovery regressions: layered overlay bootstrap and service lifecycle."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import phase3h_overlay_migration as overlay  # noqa: E402
import printer_state as ps  # noqa: E402
import service_control as sc  # noqa: E402


def load_health():
    spec = importlib.util.spec_from_file_location(
        "phase3n_c_health_asset",
        str(HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HS = load_health()


def sha(path):
    return overlay.sha_file(path)


def make_managed_tree(tree, label, release, runtime):
    tree = Path(tree)
    for rel in overlay.MANAGED:
        p = tree / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if rel.startswith("etc/init.d/"):
            data = ("#!/bin/sh /etc/rc.common\n# %s %s\n" %
                    (label, rel)).encode("ascii")
            mode = 0o755
        elif rel == "usr/lib/sonicpad/runtime_boot.sh":
            data = ("#!/bin/sh\n# %s runtime_boot\n" % label).encode("ascii")
            mode = 0o755
        else:
            data = ("# %s %s\n" % (label, rel)).encode("ascii")
            mode = 0o644
        p.write_bytes(data)
        p.chmod(mode)
    for rel in overlay.HELPER_PATHS:
        p = tree / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(("# %s helper %s\n" % (label, rel)).encode("ascii"))
        p.chmod(0o644)
    marker = tree / "etc/sonicpad-release"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("rootfs=%s\nruntime=%s\nbase=1.0.6.54.20\n" %
                      (release, runtime), "utf-8")


class LayeredOverlayBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="phase3n-c-overlay-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.lower = self.base / "lower"
        self.old = self.base / "old"
        self.upper = self.base / "upper"
        self.root = self.base / "merged"
        self.state = self.base / "state"
        make_managed_tree(self.lower, "rc8-lower", "1.0.6.54.28-rc8", "rc8")
        make_managed_tree(self.old, "rc7-old", "1.0.6.54.27-rc7", "rc7")
        self.old_manifest = overlay.write_manifest(
            self.old, "rc7", "1.0.6.54.27-rc7", "rc7")
        self.lower_manifest = overlay.write_manifest(
            self.lower, "rc8", "1.0.6.54.28-rc8", "rc8")
        self.old_manifest_path = self.old / overlay.MANIFEST_REL
        self.lower_manifest_path = self.lower / overlay.MANIFEST_REL
        self.old_doc = json.loads(self.old_manifest_path.read_text("utf-8"))
        self.lower_doc = json.loads(self.lower_manifest_path.read_text("utf-8"))
        self.old_sha = overlay.sha_file(self.old_manifest_path)
        # The real RC8 manifest predates auxiliary fields; keep the live shape
        # and provide the old helper hashes through the reviewed known set.
        self.lower_doc.pop("auxiliary", None)
        # Newer managed files must explicitly accept the old upper hashes.
        for rel, rec in self.lower_doc["files"].items():
            old_hash = self.old_doc["files"][rel]["desired_sha256"]
            if old_hash not in rec["known_shadow_sha256"]:
                rec["known_shadow_sha256"].append(old_hash)
        self.old_helper_hashes = {}
        for rel in overlay.HELPER_PATHS:
            old_data = (self.old / rel).read_bytes()
            self.old_helper_hashes[rel] = overlay.sha_bytes(old_data)
        self._helper_patch = mock.patch.dict(
            overlay.KNOWN_HELPER_SHADOWS,
            {rel: list(overlay.KNOWN_HELPER_SHADOWS.get(rel, [])) +
             [self.old_helper_hashes[rel]] for rel in overlay.HELPER_PATHS})
        self._helper_patch.start()
        self.addCleanup(self._helper_patch.stop)
        self.lower_manifest_path.write_text(
            json.dumps(self.lower_doc, indent=2, sort_keys=True) + "\n", "utf-8")
        self.lower_sha = overlay.sha_file(self.lower_manifest_path)
        # Publish the old bootstrap manifest/payload into the persistent upper.
        stale_rels = [
            "etc/init.d/klipper_service",
            "etc/init.d/klipper_service.2",
            "etc/init.d/klipper_service.3",
            "etc/init.d/klipper_service.4",
            "usr/lib/sonicpad/health_supervisor.py",
            "usr/lib/sonicpad/phase3f_qt_bridge_compat.py",
            "usr/lib/sonicpad/runtime_boot.sh",
        ]
        self.upper.mkdir(parents=True)
        (self.upper / overlay.MANIFEST_REL).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.old_manifest_path, self.upper / overlay.MANIFEST_REL)
        shutil.copytree(self.old / overlay.PAYLOAD_REL,
                        self.upper / overlay.PAYLOAD_REL, dirs_exist_ok=True)
        # On the real device only the 7 stale payload files differ from lower;
        # the remaining 11 were already byte-identical.
        for rel in overlay.MANAGED:
            if rel not in stale_rels:
                shutil.copy2(self.lower / overlay.PAYLOAD_REL / rel,
                             self.upper / overlay.PAYLOAD_REL / rel)
        # Only the 7 stale managed files and 2 helpers are shadowed, matching
        # the physical RC8 post-flash upper layer.
        for rel in stale_rels + list(overlay.HELPER_PATHS):
            dest = self.upper / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            src = (self.old / overlay.PAYLOAD_REL / rel
                   if rel in overlay.GUARDED else self.old / rel)
            shutil.copy2(src, dest)
        legacy = self.upper / overlay.LEGACY_DIR_REL
        legacy.mkdir(parents=True, exist_ok=True)
        for rel in overlay.GUARDED:
            (legacy / rel.rsplit("/", 1)[1]).write_text(
                "#!/bin/sh\n# legacy slot A fallback\n", "utf-8")
        # Merged view: lower tree with the old upper layer shadowing it.
        shutil.copytree(self.lower, self.root)
        for rel in stale_rels + list(overlay.HELPER_PATHS):
            dest = self.root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.upper / rel, dest)
        shutil.copy2(self.upper / overlay.MANIFEST_REL,
                     self.root / overlay.MANIFEST_REL)
        shutil.rmtree(self.root / overlay.PAYLOAD_REL)
        shutil.copytree(self.upper / overlay.PAYLOAD_REL,
                        self.root / overlay.PAYLOAD_REL)
        # A custom file and legacy-A payload are not migration targets.
        self.custom_upper = self.upper / "etc/sonicpad-user-custom.conf"
        self.custom_upper.parent.mkdir(parents=True, exist_ok=True)
        self.custom_upper.write_text("user-custom=keep\n", "utf-8")
        self.custom_merged = self.root / "etc/sonicpad-user-custom.conf"
        shutil.copy2(self.custom_upper, self.custom_merged)
        # Stale RC7 ledger pretends the old migration was already applied.
        self.state.mkdir(parents=True)
        (self.state / overlay.LEDGER_NAME).write_text(json.dumps({
            "schema": overlay.LEDGER_SCHEMA, "status": "applied",
            "manifest_sha256": self.old_sha,
            "rootfs_version": "1.0.6.54.27-rc7", "changed": 0,
        }), "utf-8")
        # Emulate overlayfs copy-up for tests that do not mount overlayfs.
        self._orig_atomic = overlay.atomic_write

        def mirrored_write(path, data, mode):
            self._orig_atomic(path, data, mode)
            p = Path(path)
            try:
                rel = str(p.relative_to(self.root)).replace("\\", "/")
            except ValueError:
                return
            if os.path.lexists(str(self.upper / rel)):
                self._orig_atomic(self.upper / rel, data, mode)

        self._write_patch = mock.patch.object(overlay, "atomic_write", mirrored_write)
        self._write_patch.start()
        self.addCleanup(self._write_patch.stop)

    def apply(self, **kw):
        return overlay.apply(str(self.root), str(self.upper), lower=str(self.lower),
                             state_dir=str(self.state), **kw)

    def test_live_shadowed_bootstrap_and_helpers_are_repaired_from_lower(self):
        self.assertEqual(sha(self.root / overlay.MANIFEST_REL), self.old_sha)
        result = self.apply(expected_manifest_sha256=self.lower_sha)
        self.assertEqual(result["status"], "applied")
        self.assertEqual(result["changed"], 17)
        self.assertEqual(result["bootstrap_old_manifest_sha256"], self.old_sha)
        self.assertEqual(result["source"]["trusted_lower"], True)
        self.assertEqual(sha(self.root / overlay.MANIFEST_REL), self.lower_sha)
        self.assertEqual(sha(self.upper / overlay.MANIFEST_REL), self.lower_sha)
        ledger = json.loads((self.state / overlay.LEDGER_NAME).read_text("utf-8"))
        self.assertEqual(ledger["status"], "applied")
        self.assertEqual(ledger["source"]["lower"], str(self.lower.resolve()))
        self.assertEqual(ledger["changed"], 17)
        for rel, rec in self.lower_doc["files"].items():
            upper = self.upper / rel
            if os.path.lexists(str(upper)):
                self.assertEqual(sha(upper), rec["desired_sha256"], rel)
                self.assertEqual(sha(self.root / rel), rec["desired_sha256"], rel)
            payload = self.root / overlay.PAYLOAD_REL / rel
            self.assertEqual(sha(payload), rec["desired_sha256"], rel)
        for rel in overlay.HELPER_PATHS:
            self.assertEqual(sha(self.root / rel), overlay.sha_file(self.lower / rel), rel)
            self.assertEqual(sha(self.upper / rel), overlay.sha_file(self.lower / rel), rel)
        self.assertEqual(self.custom_upper.read_text("utf-8"), "user-custom=keep\n")
        self.assertEqual(self.custom_merged.read_text("utf-8"), "user-custom=keep\n")
        legacy = self.upper / overlay.LEGACY_DIR_REL / "klipper_service"
        self.assertIn("legacy slot A fallback", legacy.read_text("utf-8"))
        # Idempotent second boot: manifest/payload are already trusted lower.
        again = self.apply(expected_manifest_sha256=self.lower_sha)
        self.assertEqual(again["status"], "already-applied")
        check = overlay.verify(str(self.root), None, str(self.upper), str(self.lower),
                               self.lower_sha)
        self.assertTrue(check["ok"], check["errors"])
        # Explicit rollback restores the old bootstrap, payload and helpers.
        rb = overlay.rollback(str(self.root), result["backup_dir"])
        self.assertTrue(rb["ok"])
        self.assertEqual(sha(self.root / overlay.MANIFEST_REL), self.old_sha)
        self.assertEqual(sha(self.upper / overlay.MANIFEST_REL), self.old_sha)
        for rel in overlay.HELPER_PATHS:
            self.assertEqual(sha(self.upper / rel), self.old_helper_hashes[rel], rel)

    def test_unknown_helper_shadow_fails_closed_without_changes(self):
        rel = "usr/lib/sonicpad/phase3k_multiprinter.py"
        unknown = b"# local unreviewed helper edit\n"
        (self.upper / rel).write_bytes(unknown)
        (self.root / rel).write_bytes(unknown)
        with self.assertRaisesRegex(ValueError, "unknown upper helper hash preserved"):
            self.apply()
        self.assertEqual((self.upper / rel).read_bytes(), unknown)
        self.assertEqual(sha(self.upper / overlay.MANIFEST_REL), self.old_sha)
        self.assertFalse(list(self.state.parent.glob("overlay-backups/*")))

    def test_unreviewed_upper_payload_entry_fails_closed(self):
        extra = self.upper / overlay.PAYLOAD_REL / "unreviewed.txt"
        extra.write_text("not firmware managed\n", "utf-8")
        with self.assertRaisesRegex(ValueError, "unreviewed upper payload entry"):
            self.apply()
        self.assertEqual(sha(self.upper / overlay.MANIFEST_REL), self.old_sha)
        self.assertFalse(list(self.state.parent.glob("overlay-backups/*")))

    def test_tampered_lower_payload_is_refused_before_writes(self):
        payload = self.lower / overlay.PAYLOAD_REL / "usr/lib/sonicpad/health_supervisor.py"
        payload.write_bytes(b"tampered lower payload\n")
        with self.assertRaisesRegex(ValueError, "trusted lower payload differs"):
            self.apply()
        self.assertEqual(sha(self.upper / overlay.MANIFEST_REL), self.old_sha)


def make_release_root(base):
    root = Path(base) / "device"
    rel = root / "releases/rc7"
    (rel / "klipper/klippy").mkdir(parents=True)
    (rel / "moonraker/moonraker").mkdir(parents=True)
    (rel / "builder/mcu_builder").mkdir(parents=True)
    (rel / "klipper/klippy/.version").write_text("v0.14.0\n", "utf-8")
    (rel / "moonraker/moonraker/.version").write_text("v0.9.0\n", "utf-8")
    (rel / "builder/mcu_builder/source.json").write_text(
        json.dumps({"commit": "abc"}), "utf-8")
    (root / "releases/rc8").mkdir()
    (root / "current").symlink_to("releases/rc7")
    (root / "state").mkdir()
    return root


def slot_state(uds, stale=True):
    return {
        "slot": 2, "configured": True, "service_enabled": True,
        "port": 7126, "uds": str(uds),
        "moonraker_service": "moonraker_service.2",
        "klipper_service": "klipper_service.2",
        "moonraker_cfg": str(Path(uds).with_name("printer.cfg")),
        "printer_cfg": str(Path(uds).with_name("printer.cfg")),
        "stale_uds": stale, "klipper_processes": 0,
        "moonraker_reachable": False, "probe": {"reachable": False},
        "service_failure": True, "state": "failed",
    }


def make_stale_socket(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(str(path))
    s.close()
    return path


class ServiceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="phase3n-c-service-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = make_release_root(self.base)
        self.state = self.root / "state"
        self.init_dir = self.base / "init.d"
        self.init_dir.mkdir()
        for name in ("sonicpad-routing-proxy", "sonicpad-builder",
                     "moonraker_service", "moonraker_service.2",
                     "moonraker_service.3", "moonraker_service.4",
                     "klipper_service", "klipper_service.2",
                     "klipper_service.3", "klipper_service.4"):
            (self.init_dir / name).write_text("#!/bin/sh\n# mock init\n", "utf-8")
        self.uds = self.base / "klippy_uds2"
        self.slot = slot_state(self.uds)
        self.klipper_running = False
        self.state_doc = {
            "slots": [self.slot], "busy_slots": [], "unknown_slots": [],
            "failed_slots": [2], "stale_uds_slots": [2],
            "configured_slots": [2], "safe_to_restart": True,
        }
        self.patches = [
            mock.patch.object(sc, "INIT", self.init_dir),
            mock.patch.object(ps, "inspect_all", side_effect=lambda *a, **k: self.state_doc),
            mock.patch.object(ps, "klipper_process_count",
                              side_effect=lambda uds: 1 if self.klipper_running else 0),
            mock.patch.object(ps, "uds_exists", return_value=True),
            mock.patch.object(sc, "port_open", return_value=False),
            mock.patch.object(sc, "slot_ready", return_value=(True, "ok", {})),
            mock.patch.object(sc, "builder_identity", return_value=True),
            mock.patch.object(sc, "proxy_ready", return_value=True),
            mock.patch.object(sc, "verify_all", return_value={"ok": True, "errors": []}),
            mock.patch.object(sc, "_service_process_counts", return_value={
                "klipper": 0, "moonraker": 0, "builder": 0, "proxy": 0}),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_stale_socket_is_failed_not_unknown(self):
        make_stale_socket(self.uds)
        with mock.patch.object(ps, "slot_info", return_value={
                "slot": 2, "configured": True, "service_enabled": True,
                "port": 7126, "uds": str(self.uds),
                "moonraker_service": "moonraker_service.2",
                "klipper_service": "klipper_service.2",
                "printer_cfg": str(self.base / "printer.cfg"),
                "moonraker_cfg": str(self.base / "moonraker.cfg")}), \
                mock.patch.object(ps, "probe_moonraker", return_value={
                    "reachable": False, "print_state": None,
                    "klippy_connected": False, "klipper_state": None,
                    "klippy_state": None, "klipper_state_message": None,
                    "moonraker_version": None, "error": "connection refused"}):
            out = ps.inspect_slot(2)
            self.assertEqual(out["state"], "failed")
            self.assertTrue(out["stale_uds"])
            self.assertEqual(out["klipper_processes"], 0)
        all_state = ps.inspect_all()
        self.assertEqual(all_state["unknown_slots"], [])
        self.assertIn(2, all_state["stale_uds_slots"])
        self.assertTrue(all_state["safe_to_restart"])

    def test_regular_file_at_uds_path_stays_unknown(self):
        self.uds.write_text("not a socket", "utf-8")
        with mock.patch.object(ps, "slot_info", return_value={
                "slot": 2, "configured": True, "service_enabled": True,
                "port": 7126, "uds": str(self.uds),
                "moonraker_service": "moonraker_service.2",
                "klipper_service": "klipper_service.2",
                "printer_cfg": str(self.base / "printer.cfg"),
                "moonraker_cfg": str(self.base / "moonraker.cfg")}), \
                mock.patch.object(ps, "probe_moonraker", return_value={
                    "reachable": False, "print_state": None,
                    "klippy_connected": False, "klipper_state": None,
                    "klippy_state": None, "klipper_state_message": None,
                    "moonraker_version": None, "error": "connection refused"}):
            out = ps.inspect_slot(2)
        self.assertEqual(out["state"], "unknown")
        self.assertFalse(out["stale_uds"])

    def test_bounded_recovery_cleans_stale_socket_and_starts_services(self):
        make_stale_socket(self.uds)
        calls = []

        def fake_init(name, action, timeout=60):
            calls.append((name, action))
            if name.startswith("klipper_service"):
                self.klipper_running = action == "start"
            return {"name": name, "action": action, "rc": 0, "output": ""}

        with mock.patch.object(sc, "run_init", side_effect=fake_init):
            code, result = sc.restart(self.root, recover_stopped=True,
                                      stop_timeout=0.05, ready_timeout=0.05)
        self.assertEqual(code, 0, result["errors"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["recovery_mode"], "proven-stopped")
        self.assertIn(str(self.uds), result["stale_uds_removed"])
        self.assertFalse(os.path.lexists(str(self.uds)))
        self.assertTrue(any(a == ("klipper_service.2", "start") for a in calls))
        self.assertTrue(any(a == ("moonraker_service.2", "start") for a in calls))
        self.assertFalse(any(a[1] == "stop" for a in calls))
        self.assertFalse((self.root / ".phase3-restart-pending").exists())

    def test_bounded_recovery_refuses_non_quiescent_stack(self):
        calls = []
        with mock.patch.object(sc, "port_open", side_effect=lambda p: p == 8070), \
                mock.patch.object(sc, "run_init",
                                  side_effect=lambda *a, **k: calls.append(a)):
            code, result = sc.restart(self.root, recover_stopped=True,
                                      stop_timeout=0.05, ready_timeout=0.05)
        self.assertEqual(code, 13)
        self.assertIn("not proven stopped", result["errors"][0])
        self.assertEqual(calls, [])
        self.assertFalse((self.root / ".phase3-restart-pending").exists())

    def test_stop_timeout_marks_pending_and_never_starts_duplicates(self):
        calls = []
        with mock.patch.object(ps, "klipper_process_count", return_value=1), \
                mock.patch.object(sc, "run_init",
                                  side_effect=lambda name, action, timeout=60: (
                                      calls.append((name, action)) or
                                      {"name": name, "action": action, "rc": 0,
                                       "output": ""})):
            code, result = sc.restart(self.root, stop_timeout=0.05,
                                      ready_timeout=0.05)
        self.assertEqual(code, 1)
        self.assertIn("did not stop", result["errors"][0])
        self.assertTrue(result["restart_pending"])
        pending = json.loads((self.root / ".phase3-restart-pending").read_text("utf-8"))
        self.assertEqual(pending["current"], "rc7")
        self.assertTrue(pending["reason"].startswith("stop_timeout"))
        self.assertFalse(any(action == "start" for _, action in calls))

    def test_partial_start_writes_pending_and_visible_error(self):
        make_stale_socket(self.uds)

        def fake_init(name, action, timeout=60):
            if name.startswith("klipper_service"):
                self.klipper_running = action == "start"
            rc = 1 if (action == "start" and name == "sonicpad-builder") else 0
            return {"name": name, "action": action, "rc": rc, "output": "injected"}

        with mock.patch.object(sc, "run_init", side_effect=fake_init):
            code, result = sc.restart(self.root, stop_timeout=0.05,
                                      ready_timeout=0.05)
        self.assertEqual(code, 1)
        self.assertTrue(any("start failed: sonicpad-builder" in e
                            for e in result["errors"]))
        self.assertTrue(result["restart_pending"])
        self.assertTrue((self.root / ".phase3-restart-pending").is_file())

    def test_health_retry_pending_uses_bounded_recovery(self):
        (self.root / ".phase3-restart-pending").write_text(json.dumps({
            "current": "rc7", "reason": "restart_failed:1",
            "requested_utc": "2026-12-31T00:00:00Z"}), "utf-8")
        state = {}
        with mock.patch.object(HS.ps, "inspect_all", return_value=dict(
                self.state_doc, busy_slots=[], unknown_slots=[])), \
                mock.patch.object(HS.sc, "stack_is_stopped", return_value=True), \
                mock.patch.object(HS.sc, "restart",
                                  return_value=(0, {"ok": True})) as restart:
            HS.retry_restart_pending(self.root, state)
        restart.assert_called_once_with(self.root, allow_unknown=False, force=False,
                                        recover_stopped=True)
        self.assertEqual(state["restart_retry_result"], "restarted")
        self.assertEqual(state["restart_retry_mode"], "proven-stopped")
        self.assertFalse((self.root / ".phase3-restart-pending").exists())
        self.assertEqual(HS.DEFAULT_TRIAL_TIMEOUT, 180.0)


if __name__ == "__main__":
    unittest.main()
