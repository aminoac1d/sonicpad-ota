"""Regression tests for preserving legacy slot A through the shared overlay."""
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import phase3f_rc4_slot_a_compat as compat  # noqa: E402


class LegacyCompatibilityTests(unittest.TestCase):
    def test_legacy_scripts_match_phase1_slot_a_hashes(self):
        files = compat.load_legacy(HERE / "phase3f_legacy_a_init")
        self.assertEqual(sorted(files), sorted(compat.NAMES))
        self.assertEqual(len(files), 8)

    def test_guard_delegates_to_legacy_only_without_release_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            legacy = tmp / "legacy"
            legacy.mkdir()
            orig = legacy / "klipper_service"
            orig.write_text('#!/bin/sh\nprintf "LEGACY:%s\\n" "$1"\n', encoding="utf-8")
            orig.chmod(0o755)
            marker = tmp / "sonicpad-release"
            wrapper = tmp / "wrapper.sh"
            wrapper.write_text(
                "#!/bin/sh\n" +
                compat.guard_for("klipper_service", str(legacy), str(marker)) +
                'printf "RC4:%s\\n" "${action:-none}"\n', encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin"}
            proc = subprocess.run(
                ["/bin/sh", "-c", 'action=boot; . "$1"', "sh", str(wrapper)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
            self.assertEqual(proc.stdout.decode().strip(), "LEGACY:boot")
            marker.write_text("rootfs=1.0.6.54.24-rc4\nruntime=rc4\n", encoding="ascii")
            proc = subprocess.run(
                ["/bin/sh", "-c", 'action=boot; . "$1"', "sh", str(wrapper)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
            self.assertEqual(proc.stdout.decode().strip(), "RC4:boot")

    def test_add_guard_is_idempotent_and_validates_first_line(self):
        text = "#!/bin/sh /etc/rc.common\nSTART=55\n"
        guarded, already = compat.add_guard(text, "klipper_service")
        self.assertFalse(already)
        self.assertTrue(guarded.startswith("#!/bin/sh /etc/rc.common\n" + compat.BEGIN))
        self.assertIn(compat.END, guarded)
        again, already2 = compat.add_guard(guarded, "klipper_service")
        self.assertTrue(already2)
        self.assertEqual(again, guarded)
        with self.assertRaises(ValueError):
            compat.add_guard("START=55\n", "klipper_service")
        with self.assertRaises(ValueError):
            compat.add_guard(guarded + compat.BEGIN + "\n", "klipper_service")

    def make_root(self, tmp):
        root = Path(tmp) / "root"
        (root / "etc/init.d").mkdir(parents=True)
        (root / "etc/sonicpad-release").write_text(
            "rootfs=1.0.6.54.24-rc4\nruntime=rc4\nbase=1.0.6.54.20\n",
            encoding="ascii")
        original = {}
        for name in compat.NAMES:
            path = root / "etc/init.d" / name
            text = ("#!/bin/sh /etc/rc.common\nUSE_PROCD=1\nstart_service() {\n"
                    "    i=0\n"
                    "    while [ ! -f /mnt/UDISK/sonicpad/state/runtime-ready ] "
                    "&& [ \"$i\" -lt 300 ]; do\n"
                    "        sleep 1\n"
                    "        i=$((i + 1))\n"
                    "    done\n"
                    "}\n")
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755)
            original[name] = text
        return root, original

    def test_apply_verify_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, original = self.make_root(tmp)
            backup = Path(tmp) / "backup"
            manifest = compat.apply(root, HERE / "phase3f_legacy_a_init",
                                    backup, allow_unverified_target=True)
            self.assertEqual(len(manifest["legacy_files"]), 8)
            self.assertEqual(len(manifest["guarded_init_scripts"]), 8)
            self.assertTrue(compat.verify(root, HERE / "phase3f_legacy_a_init")["ok"])
            for name in compat.NAMES:
                text = (root / "etc/init.d" / name).read_text("utf-8")
                self.assertEqual(text.count(compat.BEGIN), 1, name)
                self.assertIn(compat.guard_for(name), text)
                self.assertEqual(stat.S_IMODE((root / "etc/init.d" / name).stat().st_mode), 0o755)
                legacy = root / "usr/lib/sonicpad/legacy-a-init" / name
                self.assertEqual(legacy.stat().st_size, len((HERE / "phase3f_legacy_a_init" / name).read_bytes()))
                self.assertEqual(stat.S_IMODE(legacy.stat().st_mode), 0o755)
            second = compat.apply(root, HERE / "phase3f_legacy_a_init",
                                  Path(tmp) / "backup2", allow_unverified_target=True)
            self.assertEqual(second["guarded_init_scripts"], [])
            compat.rollback(root, backup)
            for name, original_text in original.items():
                self.assertEqual((root / "etc/init.d" / name).read_text("utf-8"), original_text)
            self.assertFalse(compat.verify(root)["ok"])

    def test_refuses_unpatched_wait_or_bad_legacy_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self.make_root(tmp)
            target = root / "etc/init.d/klipper_service"
            target.write_text(target.read_text("utf-8").replace("-lt 300", "-lt 60"),
                              encoding="utf-8")
            with self.assertRaises(ValueError):
                compat.apply(root, HERE / "phase3f_legacy_a_init",
                             Path(tmp) / "backup", allow_unverified_target=True)
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "legacy"
            legacy.mkdir()
            for name in compat.NAMES:
                (legacy / name).write_text("#!/bin/sh\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                compat.load_legacy(legacy)


if __name__ == "__main__":
    unittest.main()
