"""Unit tests for versioned production release archives and pointer trials."""
import tempfile
from pathlib import Path
import unittest

import phase3_release as rel
import test_phase3_release as fixtures


class ProductionReleaseTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.Tests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.addCleanup(self.case.tearDown)
        self.base = Path(tempfile.mkdtemp(prefix="phase3c-release-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.base,
                                                             ignore_errors=True))

    def archive(self, version):
        self.case.stage(version)
        out = self.base / (version + ".tar.gz")
        rel.pack_release(self.case.root, version, out)
        return out

    def test_install_activate_commit_rollback(self):
        root = self.base / "device"
        a = self.archive("A")
        b = self.archive("B")
        rel.install_archive(root, a, version="A")
        rel.install_archive(root, b, version="B")
        rel.activate_release(root, "A")
        self.assertIsNotNone(rel.status(root)["trial"])
        rel.commit_trial(root)
        self.assertEqual(rel.link_value(root, "current"), "A")
        rel.activate_release(root, "B")
        self.assertEqual(rel.link_value(root, "current"), "B")
        self.assertEqual(rel.link_value(root, "previous"), "A")
        rel.rollback_trial(root)
        self.assertEqual(rel.link_value(root, "current"), "A")
        rel.activate_release(root, "B")
        rel.commit_trial(root)
        self.assertEqual(rel.link_value(root, "current"), "B")
        rel.rollback(root)
        self.assertEqual(rel.link_value(root, "current"), "A")
        self.assertEqual(rel.link_value(root, "previous"), "B")

    def test_rollback_from_damaged_trial_release(self):
        root = self.base / "device"
        a = self.archive("A")
        b = self.archive("B")
        rel.install_archive(root, a, version="A")
        rel.install_archive(root, b, version="B")
        rel.activate_release(root, "A")
        rel.commit_trial(root)
        rel.activate_release(root, "B")
        # Damage the candidate after activation (e.g. interrupted extraction).
        (root / "releases/B/python/bin/python3.12").write_bytes(b"broken")
        with self.assertRaises(ValueError):
            rel.verify(root, "B")
        restored = rel.rollback_trial(root)
        self.assertEqual(restored, "A")
        self.assertEqual(rel.link_value(root, "current"), "A")
        self.assertIsNone(rel.link_value(root, "previous"))
        self.assertFalse((root / ".phase3-trial").exists())

    def test_archive_checksum_refused(self):
        root = self.base / "device"
        a = self.archive("A")
        with self.assertRaisesRegex(ValueError, "checksum"):
            rel.install_archive(root, a, expected_sha256="0" * 64, version="A")

    def test_corrupted_release_refused(self):
        root = self.base / "device"
        a = self.archive("A")
        path = rel.install_archive(root, a, version="A")
        (path / "python/bin/python3.12").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "changed file|not executable"):
            rel.verify(root, "A")
        with self.assertRaises(ValueError):
            rel.activate_release(root, "A")

    def test_incomplete_extraction_refused(self):
        root = self.base / "device"
        partial = self.base / "partial.tar.gz"
        import tarfile
        with tarfile.open(partial, "w:gz") as tf:
            data = b"x"
            info = tarfile.TarInfo("A/python/bin/python3.12")
            info.size = len(data)
            tf.addfile(info, __import__("io").BytesIO(data))
        with self.assertRaises(ValueError):
            rel.install_archive(root, partial, version="A")

    def test_insufficient_space_refused(self):
        from types import SimpleNamespace
        from unittest import mock
        root = self.base / "device"
        a = self.archive("A")
        with mock.patch.object(rel.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=1024)):
            with self.assertRaisesRegex(ValueError, "insufficient space"):
                rel.install_archive(root, a, version="A")
        self.assertFalse((root / "releases" / "A").exists())


if __name__ == "__main__":
    unittest.main()
