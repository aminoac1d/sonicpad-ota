"""Regression tests for the RC4 post-boot startup and health fixes."""
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import phase3_rootfs as rootfs  # noqa: E402
import phase3f_rc4_postboot_hotfix as hotfix  # noqa: E402


def load_health_supervisor():
    path = HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"
    spec = importlib.util.spec_from_file_location("phase3f_hotfix_health", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HS = load_health_supervisor()


def mock_init(kind="klipper", slot=1):
    suffix = "" if slot == 1 else ".%d" % slot
    if kind == "klipper":
        prog = "/usr/share/klippy-env/bin/python"
        script = "/usr/share/klipper/klippy/klippy.py"
        extra = " -a /tmp/klippy_uds%d" % slot if slot > 1 else ""
    else:
        prog = "/usr/share/moonraker-env/bin/python"
        script = "/usr/share/moonraker/moonraker/moonraker.py"
        extra = " -c /mnt/UDISK//printer_config%s/moonraker.conf" % suffix
    return (
        "#!/bin/sh /etc/rc.common\n"
        "START=55\n"
        "USE_PROCD=1\n"
        "start_service() {\n"
        "    PROG=%s\n"
        "    procd_open_instance\n"
        "    procd_set_param env HOME=/root\n"
        "    procd_set_param command $PROG %s%s\n"
        "    procd_close_instance\n"
        "}\n" % (prog, script, extra)
    )


class StartupWaitTests(unittest.TestCase):
    def test_central_wait_constant_is_300(self):
        self.assertEqual(rootfs.RUNTIME_WAIT_SECONDS, 300)

    def test_asset_init_scripts_use_300_second_gate(self):
        for name in ("sonicpad-builder", "sonicpad-routing-proxy", "sonicpad-health"):
            path = HERE / "phase3_assets/etc/init.d" / name
            text = path.read_text("utf-8")
            self.assertEqual(text.count("[ \"$i\" -lt 300 ]"), 1, name)
            self.assertEqual(text.count("[ \"$i\" -lt 60 ]"), 0, name)
            self.assertIn("/mnt/UDISK/sonicpad/state/runtime-ready", text, name)
            self.assertIn('|| return 1', text, name)

    def test_patch_one_init_inserts_300_second_gate_for_all_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kind in ("klipper", "moonraker"):
                for slot in (1, 2, 3, 4):
                    path = Path(tmp) / ("%s%s" % (kind, slot))
                    path.write_text(mock_init(kind, slot), encoding="utf-8")
                    rootfs.patch_one_init(path, kind == "moonraker", slot)
                    text = path.read_text("utf-8")
                    self.assertEqual(
                        text.count("[ ! -f /mnt/UDISK/sonicpad/state/runtime-ready ] "
                                   "&& [ \"$i\" -lt 300 ]"), 1,
                        "%s slot %d" % (kind, slot))
                    self.assertIn('|| return 1', text)

    def test_patch_init_text_is_targeted_and_idempotent(self):
        old = "#!/bin/sh\n    while %s; do\n        sleep 1\n    done\n" % hotfix.OLD_GATE
        patched, already, count = hotfix.patch_init_text(old, "test")
        self.assertFalse(already)
        self.assertEqual(count, 1)
        self.assertIn(hotfix.NEW_GATE, patched)
        self.assertNotIn(hotfix.OLD_GATE, patched)
        again, already2, count2 = hotfix.patch_init_text(patched, "test")
        self.assertTrue(already2)
        self.assertEqual(count2, 0)
        self.assertEqual(again, patched)
        with self.assertRaises(ValueError):
            hotfix.patch_init_text(old + old, "duplicate")
        with self.assertRaises(ValueError):
            hotfix.patch_init_text("#!/bin/sh\n", "unrecognized")


class HealthPathMatcherTests(unittest.TestCase):
    CFG = "/mnt/UDISK/printer_config/moonraker.conf"

    def argv(self, cfg_path, include_script=True):
        args = [b"/mnt/UDISK/sonicpad/current/python/bin/python3.12"]
        if include_script:
            args.append(b"/mnt/UDISK/sonicpad/current/moonraker/moonraker/moonraker.py")
        args += [b"-c", cfg_path.encode("utf-8")]
        return args

    def test_single_and_double_slash_config_paths_match(self):
        matcher = HS.moonraker_matcher(self.CFG)
        self.assertTrue(matcher(self.argv("/mnt/UDISK/printer_config/moonraker.conf")))
        self.assertTrue(matcher(self.argv("/mnt/UDISK//printer_config/moonraker.conf")))
        self.assertTrue(matcher(self.argv("/mnt/UDISK/printer_config/../printer_config/moonraker.conf")))

    def test_double_slash_matches_for_all_slots(self):
        for slot in (2, 3, 4):
            cfg = "/mnt/UDISK/printer_config%d/moonraker.conf" % slot
            matcher = HS.moonraker_matcher(cfg)
            self.assertTrue(matcher(self.argv("/mnt/UDISK//printer_config%d/moonraker.conf" % slot)))
            self.assertFalse(matcher(self.argv("/mnt/UDISK//printer_config/moonraker.conf")))

    def test_other_paths_and_non_moonraker_processes_are_rejected(self):
        matcher = HS.moonraker_matcher(self.CFG)
        self.assertFalse(matcher(self.argv("/mnt/UDISK/printer_config2/moonraker.conf")))
        self.assertFalse(matcher(self.argv(self.CFG, include_script=False)))
        self.assertFalse(matcher([b"python", b"-c", b"something.py",
                                  self.CFG.encode("utf-8")]))

    def test_service_fresh_count_accepts_live_double_slash_argv(self):
        args = self.argv("/mnt/UDISK//printer_config3/moonraker.conf")
        matcher = HS.moonraker_matcher("/mnt/UDISK/printer_config3/moonraker.conf")
        with mock.patch.object(HS.os, "listdir", return_value=["101", "not-a-pid"]), \
                mock.patch.object(HS, "process_args", return_value=args), \
                mock.patch.object(HS, "process_uses_release", return_value=True):
            self.assertEqual(HS.service_fresh_count("/mnt/UDISK/sonicpad", "rc4", matcher), 1)

    def test_health_patch_transform_accepts_normalized_source(self):
        original = HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"
        current = original.read_text("utf-8")
        patched, already = hotfix.patch_health_text(current)
        self.assertTrue(already)  # source assets now carry the fixed matcher
        self.assertEqual(patched, current)
        changed, already2 = hotfix.patch_health_text(hotfix.NEW_MATCHER)
        self.assertTrue(already2)
        self.assertEqual(changed, hotfix.NEW_MATCHER)
        with self.assertRaises(ValueError):
            hotfix.patch_health_text("def something_else():\n    pass\n")


class HotfixDeploymentTests(unittest.TestCase):
    def make_root(self, tmp):
        root = Path(tmp) / "root"
        (root / "etc/init.d").mkdir(parents=True)
        (root / "etc").mkdir(parents=True, exist_ok=True)
        (root / "etc/sonicpad-release").write_text(
            "rootfs=1.0.6.54.24-rc4\nruntime=rc4\nbase=1.0.6.54.20\n",
            encoding="ascii")
        for name in hotfix.INIT_TARGETS:
            path = root / "etc/init.d" / name
            path.write_text(
                "#!/bin/sh /etc/rc.common\nUSE_PROCD=1\nstart_service() {\n"
                "    i=0\n"
                "    while %s; do\n"
                "        sleep 1\n"
                "        i=$((i + 1))\n"
                "    done\n"
                "    [ -f /mnt/UDISK/sonicpad/state/runtime-ready ] || return 1\n"
                "}\n" % hotfix.OLD_GATE, encoding="utf-8")
            path.chmod(0o755)
        health = root / hotfix.HEALTH_REL
        health.parent.mkdir(parents=True)
        health.write_text("import os\n\n" + hotfix.OLD_MATCHER, encoding="utf-8")
        health.chmod(0o755)
        return root

    def test_apply_verify_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            backup = Path(tmp) / "backup"
            originals = {
                str(p.relative_to(root)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
                for p in [root / "etc/init.d" / n for n in hotfix.INIT_TARGETS] +
                [root / hotfix.HEALTH_REL]
            }
            manifest = hotfix.apply(root, str(Path(tmp) / "udisk"), str(backup),
                                    allow_unverified_target=True)
            self.assertEqual(sum(1 for r in manifest["files"] if r["changed"]), 12)
            self.assertEqual(sum(1 for r in manifest["files"] if r["already_patched"]), 0)
            self.assertTrue(hotfix.verify(root)["ok"])
            for rel, (original, mode) in originals.items():
                backup_file = backup / "files" / rel
                self.assertEqual(backup_file.read_bytes(), original)
                self.assertEqual(stat.S_IMODE(backup_file.stat().st_mode), mode)
                self.assertTrue((root / rel).read_bytes() != original)
                self.assertEqual(stat.S_IMODE((root / rel).stat().st_mode), mode)
            second = hotfix.apply(root, str(Path(tmp) / "udisk"), str(backup) + "2",
                                  allow_unverified_target=True)
            self.assertEqual(sum(1 for r in second["files"] if r["changed"]), 0)
            self.assertEqual(sum(1 for r in second["files"] if r["already_patched"]), 12)
            result = hotfix.rollback(root, str(backup))
            self.assertTrue(result["ok"])
            for rel, (original, mode) in originals.items():
                self.assertEqual((root / rel).read_bytes(), original)
                self.assertEqual(stat.S_IMODE((root / rel).stat().st_mode), mode)
            self.assertFalse(hotfix.verify(root)["ok"])

    def test_apply_refuses_non_rc4_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            (root / "etc/sonicpad-release").write_text(
                "rootfs=1.0.6.54.20\nruntime=legacy\n", encoding="ascii")
            with self.assertRaises(ValueError):
                hotfix.apply(root, str(Path(tmp) / "udisk"), str(Path(tmp) / "backup"))

    def test_backup_manifest_contains_hashes_and_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            backup = Path(tmp) / "backup"
            hotfix.apply(root, str(Path(tmp) / "udisk"), str(backup),
                         allow_unverified_target=True)
            manifest = json.loads((backup / "manifest.json").read_text("utf-8"))
            self.assertEqual(manifest["schema"], "sonicpad-phase3f-rc4-hotfix/1")
            self.assertEqual(manifest["runtime_wait_seconds"], 300)
            self.assertEqual(len(manifest["files"]), 12)
            rows = {row["path"]: row for row in manifest["files"]}
            self.assertNotEqual(rows["etc/init.d/sonicpad-builder"]["original_sha256"],
                                rows["etc/init.d/sonicpad-builder"]["patched_sha256"])
            self.assertEqual(rows["etc/init.d/sonicpad-builder"]["original_mode"], 0o755)


if __name__ == "__main__":
    unittest.main()
