"""Offline Phase 3F BootGuide restoration, guard and packaging tests."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))

import phase3_rootfs as rootfs  # noqa: E402
from mcu_builder import service as builder_service  # noqa: E402


class BootGuideArtifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog_path = REPO / "artifacts/phase3f/bootguide-catalog.json"
        cls.manifest_path = REPO / "artifacts/phase3f/bootguide-manifest.json"
        cls.catalog = json.loads(cls.catalog_path.read_text(encoding="utf-8"))
        cls.manifest = json.loads(cls.manifest_path.read_text(encoding="utf-8"))
        cls.assets = cls.manifest["assets"]
        cls.directories = cls.manifest["directory_assets"]

    def test_catalog_is_clean_utf8_and_inventory_is_complete(self):
        raw = self.catalog_path.read_bytes()
        self.assertEqual(raw.count(0), 0)
        self.assertNotIn(raw[:2], (b"\xff\xfe", b"\xfe\xff"))
        raw.decode("utf-8")
        self.assertEqual(self.catalog["schema"], "sonicpad-phase3f-bootguide-catalog/1")
        self.assertEqual(self.catalog["entry_count"], 50)
        self.assertEqual(len(self.catalog["entries"]), 50)

    def test_all_fifty_models_have_a_manifest_row(self):
        self.assertEqual(self.manifest["schema"], "sonicpad-phase3f-bootguide-manifest/1")
        self.assertEqual([m["catalog_id"] for m in self.manifest["models"]],
                         [e["id"] for e in self.catalog["entries"]])
        self.assertEqual(self.manifest["summary"]["models"], 50)
        self.assertEqual(self.manifest["summary"]["assets_files"], len(self.assets))
        self.assertEqual(self.manifest["summary"]["directory_assets"],
                         len(self.directories))
        self.assertEqual(sum(self.manifest["summary"]["status_counts"].values()), 50)
        self.assertEqual(self.manifest["source"]["commit"],
                         "c9559fa04ec6b11fb1a9a1610903546319fcf310")

    def test_generated_asset_references_exist_and_are_not_quarantine_paths(self):
        self.assertEqual(len(self.assets), 20)
        self.assertEqual(len(self.directories), 2)
        for path, rec in self.assets.items():
            self.assertTrue(path.startswith(
                "/usr/share/klipper-brain/printer_config/firmware/"))
            self.assertNotIn("legacy-mcu-quarantine", path)
            self.assertEqual(rec["kind"], "file")
            self.assertEqual(len(rec["sha256"]), 64)
            self.assertGreater(rec["bytes"], 0)
        for path, rec in self.directories.items():
            self.assertNotIn("legacy-mcu-quarantine", path)
            self.assertEqual(rec["kind"], "directory")
            self.assertTrue(rec["files"])
            for name, frec in rec["files"].items():
                self.assertEqual(len(frec["sha256"]), 64)
                self.assertGreater(frec["bytes"], 0)

    def test_each_generated_status_has_a_manifest_asset(self):
        for model in self.manifest["models"]:
            card = model["card_firmware"]
            if card["applicable"] and card["status"] == "generated":
                origin = card["origin"]
                self.assertIn(origin, set(self.assets) | set(self.directories))
                if card.get("asset_kind") == "file":
                    self.assertEqual(card["sha256"], self.assets[origin]["sha256"])
                    self.assertEqual(card["bytes"], self.assets[origin]["bytes"])
                else:
                    self.assertEqual(card["files"], self.directories[origin]["files"])
            serial = model["serial_firmware"]
            if serial["applicable"] and serial["status"] == "generated":
                self.assertEqual(serial["sha256"],
                                 self.assets[serial["origin"]]["sha256"])
            line = model["direct_flash"]
            if line["applicable"] and line["status"] == "generated":
                self.assertIn(line["usb"]["origin"], self.assets)
                self.assertEqual(line["usb"]["sha256"],
                                 self.assets[line["usb"]["origin"]]["sha256"])

    def test_unknown_or_ambiguous_targets_fail_closed(self):
        blocked = {m["catalog_id"] for m in self.manifest["models"]
                   if m["overall_status"].startswith("blocked_")}
        self.assertEqual(blocked, {20})
        for model in self.manifest["models"]:
            if not model["overall_status"].startswith("blocked_"):
                continue
            self.assertNotEqual(model["card_firmware"]["status"], "generated")
            self.assertNotEqual(model["serial_firmware"]["status"], "generated")
            self.assertNotEqual(model["direct_flash"]["status"], "generated")
            self.assertTrue(model["conditions"])
        # Upstream Klipper supports STM32F103 64KiB bootloader; rows 32/35 are
        # generated from the shared PA0-high build once the builder models
        # application-region vs physical flash geometry correctly.
        self.assertNotIn("f103_64k_usart1", self.manifest["blocked_builds"])
        for mid in ("bg-32", "bg-35"):
            m = next(x for x in self.manifest["models"] if x["id"] == mid)
            self.assertEqual(m["card_firmware"]["status"], "generated")
            self.assertEqual(m["card_firmware"]["build"], "f103_64k_usart1_pa0")
            self.assertEqual(m["serial_firmware"]["status"], "generated")


class RootfsBootGuideInstall(unittest.TestCase):
    def _stage(self, root):
        stage = root / "stage"
        (stage / "firmware/Q5-klipper").mkdir(parents=True)
        (stage / "firmware/a.bin").write_bytes(b"generated-a")
        (stage / "firmware/Q5-klipper/Robin_nano.bin").write_bytes(b"generated-q5")
        def rec(path, rel):
            data = path.read_bytes()
            return {"kind": "file", "rel": rel, "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest()}
        manifest = {
            "schema": "sonicpad-phase3f-bootguide-manifest/1",
            "assets": {"/usr/share/klipper-brain/printer_config/firmware/a.bin":
                       rec(stage / "firmware/a.bin", "a.bin")},
            "directory_assets": {
                "/usr/share/klipper-brain/printer_config/firmware/Q5-klipper": {
                    "kind": "directory", "rel": "Q5-klipper",
                    "files": {"Robin_nano.bin": {
                        "bytes": 12,
                        "sha256": hashlib.sha256(b"generated-q5").hexdigest()}}}},
            "models": [{"id": "bg-01"}],
        }
        (stage / "bootguide-manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        return stage

    def test_quarantine_then_install_generated_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "rootfs"
            old = tree / "usr/share/klipper-brain/printer_config/firmware"
            old.mkdir(parents=True)
            (old / "legacy.bin").write_bytes(b"legacy")
            stage = self._stage(Path(tmp))
            q = rootfs.quarantine_legacy_mcu(tree)
            self.assertEqual(q["status"], "quarantined")
            self.assertTrue((tree / "usr/share/klipper-brain/legacy-mcu-quarantine/"
                             "firmware/legacy.bin").is_file())
            result = rootfs.install_bootguide_assets(tree, stage)
            self.assertEqual(result["status"], "installed")
            self.assertEqual(result["asset_files"], 1)
            self.assertEqual(result["directory_assets"], 1)
            dest = tree / "usr/share/klipper-brain/printer_config/firmware"
            self.assertEqual((dest / "a.bin").read_bytes(), b"generated-a")
            self.assertEqual((dest / "Q5-klipper/Robin_nano.bin").read_bytes(),
                             b"generated-q5")
            self.assertFalse((dest / "legacy.bin").exists())
            self.assertTrue((tree / "usr/share/klipper-brain/bootguide-manifest.json")
                            .is_file())

    def test_tampered_stage_member_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "rootfs"
            (tree / "usr/share/klipper-brain").mkdir(parents=True)
            stage = self._stage(Path(tmp))
            (stage / "firmware/a.bin").write_bytes(b"tampered-a")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                rootfs.install_bootguide_assets(tree, stage)


class DirectFlashTests(unittest.TestCase):
    class Vendor(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        calls = []
        response = {"code": "0000", "msg": "forwarded"}
        status = 200

        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(n) if n else b""
            DirectFlashTests.Vendor.calls.append(
                (self.path, body, self.headers.get("Content-Type")))
            raw = json.dumps(DirectFlashTests.Vendor.response).encode("utf-8")
            self.send_response(DirectFlashTests.Vendor.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    def setUp(self):
        DirectFlashTests.Vendor.calls = []
        DirectFlashTests.Vendor.response = {"code": "0000", "msg": "forwarded"}
        DirectFlashTests.Vendor.status = 200
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.asset = self.root / "generated.bin"
        self.asset.write_bytes(b"generated-v014-direct-flash")
        self.manifest = self.root / "bootguide-manifest.json"
        self.manifest.write_text(json.dumps({
            "schema": "sonicpad-phase3f-bootguide-manifest/1",
            "assets": {str(self.asset): {
                "kind": "file", "bytes": self.asset.stat().st_size,
                "sha256": hashlib.sha256(self.asset.read_bytes()).hexdigest()}},
            "directory_assets": {},
        }), encoding="utf-8")
        self.vendor = ThreadingHTTPServer(("127.0.0.1", 0), DirectFlashTests.Vendor)
        self.vendor.daemon_threads = True
        threading.Thread(target=self.vendor.serve_forever, daemon=True).start()
        self.addCleanup(self.vendor.server_close)
        self.addCleanup(self.vendor.shutdown)

    def _start(self, upstream=True):
        cfg = {
            "max_concurrent": 1, "session_ttl_seconds": 60,
            "bootguide_manifest": str(self.manifest),
            "vendor_flash_upstream": (
                "http://127.0.0.1:%d" % self.vendor.server_address[1]
                if upstream else ""),
            "output_root": str(self.root), "export_root": str(self.root),
        }
        manager = builder_service.BuildManager(cfg)
        self.addCleanup(manager.executor.shutdown, wait=False)
        server = ThreadingHTTPServer(("127.0.0.1", 0), builder_service.Handler)
        server.manager = manager
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def _post(self, server, config_url):
        body = {"method": "line_write_printer",
                "params": {"config_url": config_url, "chip_model": "stm32f103"}}
        req = urllib.request.Request(
            "http://127.0.0.1:%d/settings/printer/bin/?method=line_write_printer"
            % server.server_address[1],
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            finally:
                exc.close()

    def test_direct_flash_disabled_without_vendor_upstream(self):
        server = self._start(upstream=False)
        status, doc = self._post(server, str(self.asset))
        self.assertEqual(status, 403)
        self.assertEqual(doc["code"], "1005")
        self.assertEqual(DirectFlashTests.Vendor.calls, [])

    def test_direct_flash_requires_manifest_listed_generated_asset(self):
        server = self._start()
        status, doc = self._post(server, str(self.root / "legacy.bin"))
        self.assertEqual(status, 200)
        self.assertEqual(doc["code"], "1005")
        self.assertIn("blocked", doc["msg"])
        self.assertEqual(DirectFlashTests.Vendor.calls, [])

    def test_direct_flash_refuses_tampered_asset(self):
        server = self._start()
        self.asset.write_bytes(b"stale-legacy-bytes")
        status, doc = self._post(server, str(self.asset))
        self.assertEqual(status, 200)
        self.assertEqual(doc["code"], "1005")
        self.assertIn("failed verification", doc["msg"])
        self.assertEqual(DirectFlashTests.Vendor.calls, [])

    def test_direct_flash_forwards_verified_asset_to_vendor(self):
        server = self._start()
        status, doc = self._post(server, str(self.asset))
        self.assertEqual(status, 200)
        self.assertEqual(doc["code"], "0000")
        self.assertEqual(len(DirectFlashTests.Vendor.calls), 1)
        path, raw, ctype = DirectFlashTests.Vendor.calls[0]
        self.assertEqual(path, "/settings/printer/bin/?method=line_write_printer")
        self.assertIn("application/json", ctype)
        body = json.loads(raw.decode("utf-8"))
        self.assertEqual(body["params"]["config_url"], str(self.asset))
        self.assertEqual(body["params"]["chip_model"], "stm32f103")


if __name__ == "__main__":
    unittest.main(verbosity=2)
