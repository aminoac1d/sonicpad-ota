"""Offline tests for RC6 online-OTA isolation applied to the rootfs tree."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import phase3_rootfs as rootfs  # noqa: E402
from mcu_builder import routing_proxy  # noqa: E402


ALLOWED = (
    "udisk_upgrade_file", "udisk_ignore_upgrade", "udisk_update_faq",
    "udisk_update_faq_cancel", "udisk_update_faq_complete",
    "udisk_display_upgrade", "restore_factory", "cancel_upgrade",
    "clear_upgrade", "get_system_upgrade_progess",
)
OLD_PORTS = ("8004", "8003", "8003")


def make_tree(root):
    root = Path(root)
    init = root / "etc/init.d/sonicpad-routing-proxy"
    init.parent.mkdir(parents=True)
    init.write_text(
        "#!/bin/sh /etc/rc.common\n"
        "start_service() {\n"
        "    procd_open_instance\n"
        "    procd_set_param command $PROG -m mcu_builder.routing_proxy "
        "--port 8005 --upstream http://127.0.0.1:8004 "
        "--local-origin http://127.0.0.1 --local-port 80 --dynamic-origin\n"
        "    procd_close_instance\n"
        "}\n", encoding="utf-8")
    init.chmod(0o755)
    hosts = root / "etc/hosts"
    hosts.parent.mkdir(parents=True, exist_ok=True)
    hosts.write_text("127.0.0.1 localhost\n::1 localhost\n", encoding="utf-8")
    for rel, port in zip(rootfs.OTA_THINGSBOARD_MODULES, OLD_PORTS):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (
            b"unrelated-prefix\x00" +
            b"http://127.0.0.1:" + port.encode() + b"/settings/machine_info/\x00" +
            (b"http://127.0.0.1:" + port.encode() +
             b"/settings/system_upgrade/report\x00") * 3 +
            b"http://127.0.0.1:8004/other/keep\x00"
        )
        path.write_bytes(data)
    manual = {
        "etc/init.d/S99swupdate_autorun": b"#!/bin/sh\n# manual USB entry point\n",
        "sbin/swupdate_cmd.sh": b"#!/bin/sh\n# manual swu command\n",
    }
    for rel, data in manual.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root, manual


class OtaBuildPolicyTests(unittest.TestCase):
    def test_policy_constants_are_shared_by_builder_and_proxy(self):
        self.assertEqual(set(rootfs.OTA_ALLOWED_METHODS),
                         set(routing_proxy.OTA_ALLOWED_METHODS))
        self.assertEqual(rootfs.OTA_ALLOWED_METHODS, ALLOWED)
        self.assertEqual(rootfs.OTA_ISOLATION_HOST,
                         "upgrade-pkg-yjy.creality.com")

    def test_apply_is_idempotent_and_preserves_manual_usb_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, manual = make_tree(tmp)
            originals = {k: (tree / k).read_bytes() for k in manual}
            result = rootfs.enable_ota_isolation(tree)
            self.assertEqual(result["schema"], "sonicpad-ota-isolation-build/1")
            self.assertTrue(result["service_args_include_flag"])
            self.assertTrue(result["service_flag_conditional_on_runtime_capability"])
            self.assertTrue(result["fallback_without_flag"])
            self.assertEqual(result["init_script_status"], "patched")
            text = (tree / "etc/init.d/sonicpad-routing-proxy").read_text("utf-8")
            self.assertEqual(text.count("--ota-isolation"), 2)
            self.assertIn('OTA_FLAG=""', text)
            self.assertIn('OTA_FLAG="--ota-isolation"', text)
            self.assertIn("--dynamic-origin $OTA_FLAG\n", text)
            self.assertNotIn("--dynamic-origin --ota-isolation\n", text)
            self.assertIn("grep -q -- '--ota-isolation'", text)

            for row in result["modules"]:
                path = tree / row["path"]
                data = path.read_bytes()
                self.assertEqual(row["status"], "patched")
                self.assertEqual(row["replacements"], 3)
                self.assertTrue(row["same_length"])
                self.assertEqual(data.count(b"8005/settings/system_upgrade"), 3)
                self.assertEqual(data.count(b"8004/settings/system_upgrade"), 0)
                self.assertEqual(data.count(b"8003/settings/system_upgrade"), 0)
                self.assertIn(b"/settings/machine_info/", data)
                self.assertIn(b"http://127.0.0.1:8004/other/keep", data)
                self.assertEqual(row["sha256_after"],
                                 hashlib.sha256(data).hexdigest())

            hosts = (tree / "etc/hosts").read_text("utf-8")
            self.assertEqual(hosts.count("0.0.0.0 upgrade-pkg-yjy.creality.com"), 1)
            self.assertIn("127.0.0.1 localhost", hosts)
            marker = json.loads((tree / rootfs.OTA_ISOLATION_MARKER).read_text("utf-8"))
            self.assertEqual(marker["schema"], "sonicpad-ota-isolation/1")
            self.assertTrue(marker["enabled"])
            self.assertEqual(set(marker["manual_usb_and_factory_allowlist"]), set(ALLOWED))
            self.assertEqual(marker["secondary_hosts_sink"]["address"], "0.0.0.0")
            for rel, original in originals.items():
                self.assertEqual((tree / rel).read_bytes(), original)

            second = rootfs.enable_ota_isolation(tree)
            self.assertEqual(second["init_script_status"], "already-patched")
            self.assertTrue(all(row["status"] == "already-patched"
                                for row in second["modules"]))
            self.assertEqual(second["hosts"]["status"], "already-patched")
            self.assertEqual(
                (tree / "etc/hosts").read_text("utf-8").count(
                    "0.0.0.0 upgrade-pkg-yjy.creality.com"), 1)

    def test_missing_thingsboard_module_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, _ = make_tree(tmp)
            (tree / rootfs.OTA_THINGSBOARD_MODULES[0]).unlink()
            with self.assertRaises(ValueError):
                rootfs.enable_ota_isolation(tree)

    def test_unexpected_marker_count_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, _ = make_tree(tmp)
            path = tree / rootfs.OTA_THINGSBOARD_MODULES[0]
            path.write_bytes(path.read_bytes() + b"8004/settings/system_upgrade")
            with self.assertRaises(ValueError):
                rootfs.enable_ota_isolation(tree)

    def test_unknown_module_keeps_module_length_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, _ = make_tree(tmp)
            path = tree / rootfs.OTA_THINGSBOARD_MODULES[0]
            path.write_bytes(b"no-upgrade-marker")
            with self.assertRaises(ValueError):
                rootfs.enable_ota_isolation(tree)

    def test_conflicting_hosts_mapping_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, _ = make_tree(tmp)
            hosts = tree / "etc/hosts"
            hosts.write_text(hosts.read_text("utf-8") +
                             "127.0.0.1 upgrade-pkg-yjy.creality.com\n", "utf-8")
            with self.assertRaises(ValueError):
                rootfs.enable_ota_isolation(tree)


if __name__ == "__main__":
    unittest.main()
