"""RC3 full-tree release integrity and lifecycle tamper tests (offline, no device)."""
import io
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import unittest

import phase3_release as rel
import test_phase3_release as fixtures


def add_runtime_entries(archive, dirs=(), files=(), symlinks=()):
    """Rebuild a fixture runtime tar with extra directories/files/links."""
    tmp = archive.with_name(archive.name + ".new")
    with tarfile.open(archive, "r:gz") as src, tarfile.open(tmp, "w:gz") as dst:
        for member in src.getmembers():
            data = src.extractfile(member) if member.isfile() else None
            dst.addfile(member, data)
        for name in dirs:
            info = tarfile.TarInfo(name)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            dst.addfile(info)
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.mode = 0o755
            info.size = len(data)
            dst.addfile(info, io.BytesIO(data))
        for name, target in symlinks:
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.mode = 0o777
            info.linkname = target
            dst.addfile(info)
    os.replace(tmp, archive)


class FullTreeTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.Tests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root
        add_runtime_entries(
            self.case.rt,
            dirs=["sonicpad-runtime/tools", "sonicpad-runtime/config",
                  "sonicpad-runtime/empty-dir"],
            files=[("sonicpad-runtime/tools/example.cfg", b"example\n"),
                   ("sonicpad-runtime/config/extra.cfg", b"extra\n")],
            symlinks=[("sonicpad-runtime/tools/current.cfg", "../config/extra.cfg")],
        )
        self.case.expected["runtime_sha256"] = rel.lc.sha256_file(self.case.rt)

    def stage(self, version="rc3"):
        return self.case.stage(version)

    def manifest(self, path):
        return json.loads((path / ".phase3.json").read_text())

    def device(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name) / "device"

    def archive(self, version, base):
        self.stage(version)
        out = base / (version + ".tar.gz")
        rel.pack_release(self.root, version, out)
        return out

    def test_full_manifest_covers_every_entry(self):
        path = self.stage()
        manifest = self.manifest(path)
        self.assertEqual(manifest["schema"], rel.FULL_MANIFEST_SCHEMA)
        self.assertEqual(set(manifest["files"]), set(rel.TRACKED))
        self.assertTrue(set(rel.TRACKED) <= set(manifest["full_files"]))
        self.assertNotIn(".phase3.json", manifest["full_files"])
        self.assertIn("tools/example.cfg", manifest["full_files"])
        self.assertNotIn("tools/example.cfg", rel.TRACKED)
        self.assertIn("tools/current.cfg", manifest["symlinks"])
        self.assertIn("empty-dir", manifest["directories"])
        summary = manifest["full_tree"]
        self.assertEqual(summary["regular_files"], len(manifest["full_files"]))
        self.assertEqual(summary["symlinks"], len(manifest["symlinks"]))
        self.assertEqual(summary["directories"], len(manifest["directories"]))
        files, symlinks, dirs = rel._scan_tree(path)
        self.assertEqual(summary["total_bytes"],
                         sum(v["bytes"] for v in files.values()))
        self.assertEqual(summary["sha256"],
                         rel._tree_digest(manifest["full_files"],
                                          manifest["symlinks"], dirs))
        self.assertEqual(rel.verify(self.root, "rc3"), path)

    def test_modified_untracked_file_detected(self):
        path = self.stage()
        self.assertNotIn("tools/example.cfg", rel.TRACKED)
        (path / "tools/example.cfg").write_text("modified\n")
        with self.assertRaisesRegex(ValueError, "changed file: tools/example.cfg"):
            rel.verify(self.root, "rc3")

    def test_extra_file_detected(self):
        path = self.stage()
        (path / "tools/extra.txt").write_text("extra")
        with self.assertRaisesRegex(ValueError, "unexpected file: tools/extra.txt"):
            rel.verify(self.root, "rc3")

    def test_missing_file_detected(self):
        path = self.stage()
        (path / "tools/example.cfg").unlink()
        with self.assertRaisesRegex(ValueError, "missing file: tools/example.cfg"):
            rel.verify(self.root, "rc3")

    def test_truncated_or_modified_tracked_file_detected(self):
        path = self.stage()
        (path / "builder/mcu_builder/core.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "changed file: builder/mcu_builder/core.py"):
            rel.verify(self.root, "rc3")

    def test_extra_and_missing_directory_detected(self):
        path = self.stage()
        (path / "tools/extra-dir").mkdir()
        with self.assertRaisesRegex(ValueError, "unexpected directory: tools/extra-dir"):
            rel.verify(self.root, "rc3")
        (path / "tools/extra-dir").rmdir()
        (path / "empty-dir").rmdir()
        with self.assertRaisesRegex(ValueError, "missing directory: empty-dir"):
            rel.verify(self.root, "rc3")

    def test_allowed_internal_symlink_can_be_changed_or_escaped(self):
        path = self.stage()
        link = path / "tools/current.cfg"
        self.assertTrue(link.is_symlink())
        rel.verify(self.root, "rc3")
        link.unlink()
        os.symlink("example.cfg", link)
        with self.assertRaisesRegex(ValueError, "changed symlink: tools/current.cfg"):
            rel.verify(self.root, "rc3")
        link.unlink()
        os.symlink("../../../../etc/passwd", link)
        with self.assertRaisesRegex(ValueError, "unsafe symlink: tools/current.cfg"):
            rel.verify(self.root, "rc3")

    def test_extra_symlink_and_unsafe_symlink_detected(self):
        path = self.stage()
        os.symlink("example.cfg", path / "tools/extra-link")
        with self.assertRaisesRegex(ValueError, "unexpected symlink: tools/extra-link"):
            rel.verify(self.root, "rc3")
        (path / "tools/extra-link").unlink()
        os.symlink("/etc/passwd", path / "tools/escape")
        with self.assertRaisesRegex(ValueError, "unsafe symlink: tools/escape"):
            rel.verify(self.root, "rc3")

    def test_tracked_file_replaced_by_symlink_detected(self):
        path = self.stage()
        core = path / "builder/mcu_builder/core.py"
        core.unlink()
        os.symlink("source.json", core)
        with self.assertRaisesRegex(ValueError, "changed file: builder/mcu_builder/core.py"):
            rel.verify(self.root, "rc3")

    def test_unsafe_symlink_refused_during_stage(self):
        case = fixtures.Tests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.addCleanup(case.tearDown)
        add_runtime_entries(
            case.rt,
            dirs=["sonicpad-runtime/tools"],
            symlinks=[("sonicpad-runtime/tools/escape", "/etc/passwd")],
        )
        case.expected["runtime_sha256"] = rel.lc.sha256_file(case.rt)
        with self.assertRaisesRegex(ValueError, "unsafe archive link|unsafe symlink"):
            case.stage("rc3")

    def test_manifest_downgrade_only_allowed_for_legacy_rc1_rc2(self):
        path = self.stage("rc3")
        manifest = self.manifest(path)
        legacy = {"version": "rc3", "pins": manifest["pins"],
                  "files": manifest["files"]}
        rel.write_json(path / ".phase3.json", legacy)
        with self.assertRaisesRegex(ValueError, "legacy manifest not accepted"):
            rel.verify(self.root, "rc3")
        # An old RC1/RC2 archive keeps the historical tracked-only verification.
        target = self.root / "releases/rc2"
        path.rename(target)
        legacy["version"] = "rc2"
        rel.write_json(target / ".phase3.json", legacy)
        rel.verify_path(target, "rc2")
        (target / "builder/mcu_builder/core.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "changed file"):
            rel.verify_path(target, "rc2")

    def test_install_rejects_archive_with_untracked_file(self):
        path = self.stage()
        (path / "tools/extra.txt").write_text("extra")
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))
        bad = base / "bad.tar.gz"
        with tarfile.open(bad, "w:gz") as tf:
            tf.add(path, arcname="rc3")
        root = self.device()
        with self.assertRaisesRegex(ValueError, "unexpected file: tools/extra.txt"):
            rel.install_archive(root, bad, version="rc3")
        self.assertFalse((root / "releases/rc3").exists())

    def test_pack_install_and_verify_preserve_symlinks_and_extra_files(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))
        archive = self.archive("rc3", base)
        with tarfile.open(archive, "r:gz") as tf:
            names = tf.getnames()
            member = tf.getmember("rc3/tools/current.cfg")
            self.assertTrue(member.issym())
            self.assertEqual(member.linkname, "../config/extra.cfg")
        self.assertIn("rc3/tools/example.cfg", names)
        self.assertIn("rc3/empty-dir", names)
        root = self.device()
        path = rel.install_archive(root, archive, version="rc3")
        self.assertTrue((path / "tools/current.cfg").is_symlink())
        self.assertEqual(os.readlink(path / "tools/current.cfg"), "../config/extra.cfg")
        self.assertTrue(os.access(path / "builder/bin/cpp", os.X_OK))
        self.assertEqual(rel.verify(root, "rc3"), path)

    def test_install_activate_commit_rejects_tamper(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))
        archive = self.archive("rc3", base)
        root = self.device()
        path = rel.install_archive(root, archive, version="rc3")
        (path / "tools/extra.txt").write_text("extra")
        with self.assertRaisesRegex(ValueError, "unexpected file"):
            rel.activate_release(root, "rc3")
        self.assertIsNone(rel.link_value(root, "current"))
        (path / "tools/extra.txt").unlink()
        rel.activate_release(root, "rc3")
        rel.commit_trial(root)
        self.assertEqual(rel.link_value(root, "current"), "rc3")
        self.assertFalse((root / ".phase3-trial").exists())

    def test_trial_commit_and_manifest_anchor(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(base, ignore_errors=True))
        a = self.archive("rc3", base)
        b = self.archive("rc3b", base)
        root = self.device()
        rel.install_archive(root, a, version="rc3")
        bpath = rel.install_archive(root, b, version="rc3b")
        rel.activate_release(root, "rc3")
        rel.commit_trial(root)
        # Offline trial verifies the candidate tree before touching pointers.
        (bpath / "tools/extra.txt").write_text("extra")
        with self.assertRaisesRegex(ValueError, "unexpected file"):
            rel.trial(root, "rc3b", lambda p: True)
        self.assertEqual(rel.link_value(root, "current"), "rc3")
        (bpath / "tools/extra.txt").unlink()
        # Activation verifies, but a later untracked-file change blocks commit.
        rel.activate_release(root, "rc3b")
        (bpath / "tools/example.cfg").write_text("tampered\n")
        with self.assertRaisesRegex(ValueError, "changed file: tools/example.cfg"):
            rel.commit_trial(root)
        # link_value() verifies by design, so inspect the raw pointer while the
        # active candidate is intentionally damaged.
        self.assertEqual(rel.raw_link_value(root, "current"), "rc3b")
        self.assertEqual(rel.rollback_trial(root), "rc3")
        self.assertEqual(rel.link_value(root, "current"), "rc3")
        # Reinstall a fresh candidate and swap the manifest (still valid JSON
        # and still a consistent tree) between activation and commit.
        shutil.rmtree(bpath)
        rel.install_archive(root, b, version="rc3b")
        rel.activate_release(root, "rc3b")
        with open(bpath / ".phase3.json", "ab") as f:
            f.write(b"\n")
        rel.verify(root, "rc3b")  # tree itself is still intact
        with self.assertRaisesRegex(ValueError, "manifest changed since trial"):
            rel.commit_trial(root)
        rel.rollback_trial(root)
        self.assertEqual(rel.link_value(root, "current"), "rc3")


if __name__ == "__main__":
    unittest.main()
