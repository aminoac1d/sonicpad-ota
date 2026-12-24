"""Regression tests for the reversible Qt bridge overlay hotfix."""
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO)):
    if path not in sys.path:
        sys.path.insert(0, path)

import phase3f_qt_bridge_hotfix as hotfix  # noqa: E402
import phase3f_mcu_builder_qt_service as service_wrapper  # noqa: E402
from mcu_builder import service as builder_service  # noqa: E402

FIXTURE_JS = REPO / "artifacts/phase3f/qt-bridge/frontend-methods-original.js"
FIXTURE_REQ = REPO / "artifacts/phase3f/qt-bridge/physical-requests.json"


class FrontendPatchTests(unittest.TestCase):
    def test_builder_command_keeps_health_matcher_token(self):
        self.assertIn(" mcu_builder.service ", hotfix.NEW_INIT_CMD)

    def test_real_frontend_method_fixture_patches_and_is_idempotent(self):
        original = FIXTURE_JS.read_text("utf-8")
        patched, already = hotfix.patch_frontend_js(original)
        self.assertFalse(already)
        self.assertIn("qt_request:this.qtRequest", patched)
        self.assertIn('"failed"===t.data.status', patched)
        self.assertIn("klipper mcu compile fail: ", patched)
        self.assertIn("e.isRequestLoading=!1;e.isGenerareDialogShow=!1", patched)
        self.assertNotIn("e.searchCount<30?setTimeout", patched)
        again, already2 = hotfix.patch_frontend_js(patched)
        self.assertTrue(already2)
        self.assertEqual(again, patched)
        with self.assertRaises(ValueError):
            hotfix.patch_frontend_js(original.replace('{key:"searchResult"', '{key:"other"', 1))

    def test_partial_patch_is_rejected(self):
        original = FIXTURE_JS.read_text("utf-8")
        partial, _ = hotfix.patch_frontend_js(original)
        partial = partial.replace(hotfix.NEW_SEARCH_RESULT, "", 1)
        with self.assertRaises(ValueError):
            hotfix.patch_frontend_js(partial)

    def test_success_dialog_path_still_present(self):
        original = FIXTURE_JS.read_text("utf-8")
        patched, _ = hotfix.patch_frontend_js(original)
        self.assertIn("e.isExportDialogShow=!0", patched)
        self.assertIn("e.downloadUrl=t.data.config_url", patched)
        self.assertIn("e.$setLog(\"klipper mcu compile ok\")", patched)


class HotfixApplyTests(unittest.TestCase):
    def make_root(self, tmp):
        root = Path(tmp) / "root"
        (root / "etc/init.d").mkdir(parents=True)
        (root / "usr/share/fluidd-pad/js").mkdir(parents=True)
        (root / "etc/sonicpad-release").write_text(
            "rootfs=1.0.6.54.24-rc4\nruntime=rc4\nbase=1.0.6.54.20\n",
            encoding="ascii")
        init = root / "etc/init.d/sonicpad-builder"
        init.write_text("#!/bin/sh /etc/rc.common\nstart_service() {\n    "
                        + hotfix.OLD_INIT_CMD + "\n}\n", encoding="utf-8")
        init.chmod(0o755)
        js = root / hotfix.FRONTEND_REL
        js.write_text(FIXTURE_JS.read_text("utf-8"), encoding="utf-8")
        js.chmod(0o711)
        return root

    def test_apply_verify_and_rollback_in_disposable_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            backup = Path(tmp) / "backup"
            manifest = hotfix.apply(
                root, HERE / "phase3f_qt_bridge_compat.py",
                HERE / "phase3f_mcu_builder_qt_service.py",
                backup, allow_unverified_target=True)
            self.assertTrue(manifest["verify"]["ok"])
            self.assertTrue(hotfix.verify(root)["ok"])
            self.assertEqual(set(manifest["changed"]),
                             {hotfix.FRONTEND_REL, hotfix.INIT_REL,
                              hotfix.ADAPTER_REL, hotfix.WRAPPER_REL})
            self.assertIn(hotfix.NEW_INIT_CMD,
                          (root / hotfix.INIT_REL).read_text("utf-8"))
            self.assertNotIn(hotfix.OLD_INIT_CMD,
                             (root / hotfix.INIT_REL).read_text("utf-8"))
            self.assertTrue((root / hotfix.ADAPTER_REL).is_file())
            self.assertTrue((root / hotfix.WRAPPER_REL).is_file())
            self.assertEqual(stat.S_IMODE((root / hotfix.FRONTEND_REL).stat().st_mode), 0o711)
            rows = {r["rel"]: r for r in manifest["manifest"]["rows"]}
            self.assertTrue(rows[hotfix.FRONTEND_REL]["existed"])
            self.assertFalse(rows[hotfix.ADAPTER_REL]["existed"])
            self.assertTrue((backup / "files" / hotfix.FRONTEND_REL).is_file())
            hotfix.rollback(root, backup)
            self.assertEqual((root / hotfix.FRONTEND_REL).read_text("utf-8"),
                             FIXTURE_JS.read_text("utf-8"))
            self.assertIn(hotfix.OLD_INIT_CMD,
                          (root / hotfix.INIT_REL).read_text("utf-8"))
            self.assertFalse((root / hotfix.ADAPTER_REL).exists())
            self.assertFalse((root / hotfix.WRAPPER_REL).exists())
            self.assertFalse(hotfix.verify(root)["ok"])

    def test_refuses_non_rc4_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            (root / "etc/sonicpad-release").write_text(
                "rootfs=1.0.6.54.20\nruntime=legacy\n", encoding="ascii")
            with self.assertRaises(ValueError):
                hotfix.apply(root, HERE / "phase3f_qt_bridge_compat.py",
                             HERE / "phase3f_mcu_builder_qt_service.py",
                             Path(tmp) / "backup")

    def test_verify_detects_reverted_frontend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_root(tmp)
            hotfix.apply(root, HERE / "phase3f_qt_bridge_compat.py",
                         HERE / "phase3f_mcu_builder_qt_service.py",
                         Path(tmp) / "backup", allow_unverified_target=True)
            (root / hotfix.FRONTEND_REL).write_text(FIXTURE_JS.read_text("utf-8"),
                                                    encoding="utf-8")
            self.assertFalse(hotfix.verify(root)["ok"])


class BuilderWrapperTests(unittest.TestCase):
    def test_wrapper_translates_qt_request_and_records(self):
        original = builder_service.Handler._json_body
        old_env = os.environ.get("MCU_BUILDER_QT_COMPAT_STATE")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["MCU_BUILDER_QT_COMPAT_STATE"] = tmp
                fixture = json.loads(FIXTURE_REQ.read_text("utf-8"))["attempts"][1]
                payload = {"method": "async_complie_klipper", "params": {
                    "config_text": fixture["legacy_response"]["data"],
                    "dn": "TEST", "qt_request": fixture["request"]["params"]}}
                raw = json.dumps(payload).encode("utf-8")

                class FakeHandler:
                    headers = {"Content-Length": str(len(raw))}
                    rfile = io.BytesIO(raw)

                service_wrapper._install()
                body = builder_service.Handler._json_body(FakeHandler())
                self.assertTrue(body["params"]["qt_compat_applied"])
                cfg = body["params"]["config_text"]
                self.assertIn("CONFIG_STM32_FLASH_START_10000=y", cfg)
                self.assertIn("CONFIG_STM32_SERIAL_USART1=y", cfg)
                self.assertTrue((Path(tmp) / "qt_bridge_compat.jsonl").is_file())
                rec = json.loads((Path(tmp) / "qt_bridge_compat.jsonl").read_text("utf-8"))
                self.assertEqual(rec["status"], "applied")
                self.assertEqual(rec["model"], "STM32F401")
                self.assertEqual(rec["bootloader_symbol"], "CONFIG_STM32_FLASH_START_10000")

                bad = dict(payload)
                bad["params"] = dict(payload["params"])
                bad["params"]["qt_request"] = dict(payload["params"]["qt_request"])
                bad["params"]["qt_request"].pop("Bootloader")
                raw2 = json.dumps(bad).encode("utf-8")

                class BadHandler:
                    headers = {"Content-Length": str(len(raw2))}
                    rfile = io.BytesIO(raw2)

                with self.assertRaises(ValueError):
                    builder_service.Handler._json_body(BadHandler())
                recs = (Path(tmp) / "qt_bridge_compat.jsonl").read_text("utf-8").splitlines()
                self.assertEqual(json.loads(recs[-1])["status"], "rejected")
        finally:
            builder_service.Handler._json_body = original
            if old_env is None:
                os.environ.pop("MCU_BUILDER_QT_COMPAT_STATE", None)
            else:
                os.environ["MCU_BUILDER_QT_COMPAT_STATE"] = old_env


if __name__ == "__main__":
    unittest.main()
