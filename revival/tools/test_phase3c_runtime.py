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

    def test_archive_checksum_refused(self):
        root = self.base / "device"
        a = self.archive("A")
        with self.assertRaisesRegex(ValueError, "checksum"):
            rel.install_archive(root, a, expected_sha256="0" * 64, version="A")


if __name__ == "__main__":
    unittest.main()
