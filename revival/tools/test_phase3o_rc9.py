"""Offline RC9 consolidation build/schema and overlay-shadow regressions."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase3_build_rc9 as build_rc9  # noqa: E402
import phase3h_overlay_migration as overlay  # noqa: E402
import phase3h_rc6_hotfixes as rc6_hotfixes  # noqa: E402
import phase3h_rc7_boot as boot  # noqa: E402
import phase3o_rc9_audit as rc9_audit  # noqa: E402
import test_phase3h_rc6_hotfixes as rc6_fixture  # noqa: E402


class RC9BuildDefaults(unittest.TestCase):
    def test_wrapper_sets_rc9_versions_and_flags(self):
        argv = [
            "--runtime", "runtime.tar.gz",
            "--official-rootfs", "rootfs",
            "--official-swu-dir", "swu",
            "--bootguide-assets", "assets",
            "--recovery-template", "recovery.img",
        ]
        with mock.patch.object(build_rc9.build, "main", return_value=0) as call:
            self.assertEqual(build_rc9.main(argv), 0)
        forwarded = call.call_args[0][0]
        self.assertEqual(forwarded[forwarded.index("--version") + 1], "rc9")
        self.assertEqual(forwarded[forwarded.index("--swu-version") + 1],
                         "1.0.6.54.29")
        self.assertEqual(forwarded[forwarded.index("--rootfs-version") + 1],
                         "1.0.6.54.29-rc9")
        for flag in ("--ota-isolation", "--validated-hotfixes",
                     "--rc9-architecture"):
            self.assertIn(flag, forwarded)

    def test_wrapper_requires_recovery_template(self):
        self.assertEqual(build_rc9.main(["--runtime", "x"]), 2)

    def test_rc9_known_shadows_accept_repaired_rc8_files(self):
        self.assertIn(
            "ea36cff579987381943bb75361101c02c2b384d4c43cb646e9c17f72ee050c15",
            overlay.KNOWN_SHADOWS["usr/lib/sonicpad/health_supervisor.py"])
        self.assertIn(
            "5b5f081f5a02bfd2ddb45acb6b87d0549ce4fd5726120125b006c044d146f706",
            overlay.KNOWN_SHADOWS["usr/lib/sonicpad/runtime_boot.sh"])
        self.assertEqual(rc9_audit.VERSION, "1.0.6.54.29")
        self.assertEqual(rc9_audit.RELEASE, "rc9")

    def test_rc9_installer_writes_rc9_markers_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = rc6_fixture.make_tree(tmp)
            rc6_hotfixes.install(root, enforce_release_pins=False)
            for rel in overlay.MANAGED:
                dest = root / rel
                if dest.exists():
                    continue
                src = rc6_fixture.ASSETS / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if src.is_file():
                    shutil.copy2(src, dest)
                elif rel.startswith(("etc/init.d/moonraker_service",
                                      "etc/init.d/klipper_service")):
                    dest.write_text(
                        "#!/bin/sh\n# fixture %s\n"
                        "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/moonraker:$CURRENT/moonraker\n"
                        % rel, "utf-8")
                    dest.chmod(0o755)
                else:
                    dest.write_text("#!/bin/sh\n# fixture %s\n" % rel, "utf-8")
                    dest.chmod(0o755)
            result = boot.install(root, "rc9", "1.0.6.54.29-rc9")
            self.assertEqual(result["schema"], "sonicpad-phase3o-rc9-boot/1")
            self.assertEqual(result["release_version"], "rc9")
            text = (root / "usr/lib/sonicpad/runtime_boot.sh").read_text("utf-8")
            self.assertEqual(text.count("# rc9-transactional-activation:start"), 1)
            self.assertEqual(text.count("# rc9-transactional-activation:end"), 1)
            self.assertNotIn("# rc8-transactional-activation:", text)
            doc = json.loads((root / overlay.MANIFEST_REL).read_text("utf-8"))
            self.assertEqual(doc["rootfs_version"], "1.0.6.54.29-rc9")
            self.assertEqual(doc["runtime_version"], "rc9")


if __name__ == "__main__":
    unittest.main()
