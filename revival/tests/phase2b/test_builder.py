#!/usr/bin/env python3
"""Automated regression tests for the SonicPad offline MCU builder."""
import gc
import glob
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
import http.cookiejar
from http.server import ThreadingHTTPServer

sys.path.insert(0, "/opt/sonicpad-mcu-builder")
from mcu_builder.core import Builder, BuildError, ValidationError, DependencyError, sha256_file
from mcu_builder.service import BuildManager, Handler

SOURCE_ARCHIVE = os.environ.get(
    "MCU_BUILDER_TEST_SOURCE_ARCHIVE",
    "/opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz")
CONFIG_DIR = os.environ.get("MCU_BUILDER_TEST_CONFIG_DIR", "/configs")
ROOT = tempfile.mkdtemp(prefix="phase2b-builder-tests-")
CONFIGS = {}


def cfg(name):
    if name not in CONFIGS:
        with open(os.path.join(CONFIG_DIR, name + ".config")) as f:
            CONFIGS[name] = f.read()
    return CONFIGS[name]


def bcfg(**overrides):
    d = {
        "source_archive": SOURCE_ARCHIVE,
        "workspace_root": os.path.join(ROOT, "work"),
        "output_root": os.path.join(ROOT, "out"),
        "logs_root": os.path.join(ROOT, "logs"),
        "export_root": os.path.join(ROOT, "exUDISK"),
        "jobs": 4,
        "timeout_seconds": 600,
        "min_free_bytes": 64 * 1024 * 1024,
        "version": "v0.14.0+c9559fa",
        "max_concurrent": 2,
    }
    d.update(overrides)
    return d


def new_builder(**overrides):
    return Builder(bcfg(**overrides))


def build(name, **kw):
    b = new_builder(**kw)
    return b.build(cfg(name), build_id=name + "-" + str(time.time_ns()))


class BuilderTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(ROOT, ignore_errors=True)

    def test_pinned_source_manifest(self):
        with open("/opt/sonicpad-mcu-builder/mcu_builder/source.json") as f:
            d = json.load(f)
        self.assertEqual(d["release"], "v0.14.0")
        self.assertEqual(d["commit"], "c9559fa04ec6b11fb1a9a1610903546319fcf310")
        self.assertEqual(d["archive_sha256"], sha256_file(SOURCE_ARCHIVE))
        self.assertEqual(d["excluded_paths"], [])

    def assert_no_output(self, build_id):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "out", build_id)),
                         "failed build published an output directory")

    def test_stm32f401_success_and_validation(self):
        r = build("stm32f401-64k-usart1")
        m = r["manifest"]
        self.assertEqual(m["source"]["commit"], "c9559fa04ec6b11fb1a9a1610903546319fcf310")
        self.assertEqual(m["selected"]["interface"]["baud"], 250000)
        self.assertEqual(m["selected"]["bootloader"]["offset"], 65536)
        self.assertEqual(m["validation"]["entry"], "0x8010000")
        self.assertEqual(m["validation"]["application_addr"], "0x8010000")
        self.assertTrue(m["flash_eligibility"]["offline_build_valid"])
        self.assertTrue(m["flash_eligibility"]["crystal_verified"])
        self.assertTrue(m["flash_eligibility"]["physical_flash_eligible"])
        self.assertTrue(m["version"]["embedded"].startswith("v0.14.0+c9559fa-"))
        self.assertEqual(m["outputs"]["klipper.bin"]["sha256"],
                         sha256_file(os.path.join(r["output_dir"], "klipper.bin")))
        self.assertGreater(m["outputs"]["klipper.bin"]["bytes"], 1000)

    def test_stm32f103_and_f407_builds(self):
        for name in ("stm32f103-8k-usart1", "stm32f407-32k-usart1"):
            r = build(name)
            self.assertEqual(r["status"], "success")
            self.assertIn("klipper.bin", r["manifest"]["outputs"])
            self.assertEqual(r["manifest"]["validation"]["machine"], "ARM")

    def test_avr_build(self):
        for name in ("avr-atmega2560", "avr-ui-atmega2560", "avr-at90usb1286"):
            r = build(name)
            m = r["manifest"]
            self.assertEqual(m["status"], "success")
            self.assertIn("klipper.elf.hex", m["outputs"])
            self.assertEqual(m["validation"]["machine"], "AVR")
            self.assertTrue(r["config_url"].endswith("klipper.elf.hex"))

    def test_atsam_builds(self):
        for name in ("atsam-sam3x8e-usb", "atsam-same70q20b-usb"):
            r = build(name)
            self.assertEqual(r["status"], "success", name)
            self.assertIn("klipper.bin", r["manifest"]["outputs"])
            self.assertEqual(r["manifest"]["validation"]["machine"], "ARM")

    def test_rp2040_build(self):
        r = build("rp2040-usb")
        m = r["manifest"]
        self.assertEqual(m["status"], "success")
        self.assertIn("klipper.uf2", m["outputs"])
        self.assertTrue(r["config_url"].endswith("klipper.uf2"))
        self.assertEqual(m["validation"]["flash_base"], "0x10000000")

    def test_lpc1768_and_atsamd21_builds(self):
        for name in ("lpc1768-usb", "atsamd21g18-usb"):
            r = build(name)
            self.assertEqual(r["status"], "success")
            self.assertIn("klipper.bin", r["manifest"]["outputs"])

    def test_invalid_configs_rejected(self):
        cases = {
            "missing_mcu": "CONFIG_MACH_STM32=y\n",
            "unknown_mcu": "CONFIG_MACH_STM32=y\nCONFIG_MCU=\"stm32f999xx\"\n",
            "invalid_bootloader": cfg("stm32f401-64k-usart1").replace(
                "CONFIG_STM32_FLASH_START_10000=y", "CONFIG_STM32_FLASH_START_7000=y"),
            "garbage": "this is not a Klipper config\n",
        }
        for tag, text in cases.items():
            bid = "invalid-" + tag + "-" + str(time.time_ns())
            with self.assertRaises(BuildError):
                new_builder().build(text, build_id=bid)
            self.assert_no_output(bid)

    def test_missing_dependency(self):
        empty = tempfile.mkdtemp(prefix="empty-path-")
        bid = "missing-dep-" + str(time.time_ns())
        try:
            with self.assertRaises(DependencyError):
                new_builder(path=empty).build(cfg("stm32f401-64k-usart1"), build_id=bid)
            self.assert_no_output(bid)
        finally:
            shutil.rmtree(empty, ignore_errors=True)

    def test_low_disk(self):
        bid = "low-disk-" + str(time.time_ns())
        with self.assertRaises(DependencyError):
            new_builder(min_free_bytes=10 ** 15).build(cfg("stm32f401-64k-usart1"), build_id=bid)
        self.assert_no_output(bid)

    def test_compile_failure(self):
        src = os.path.join(ROOT, "broken-source")
        shutil.rmtree(src, ignore_errors=True)
        os.makedirs(src)
        subprocess.check_call(["tar", "-xzf", SOURCE_ARCHIVE, "-C", src, "--strip-components=1"])
        with open(os.path.join(src, "src", "sched.c"), "a") as f:
            f.write("\n#error deliberate Phase 2B compile-failure test\n")
        bid = "compile-fail-" + str(time.time_ns())
        with self.assertRaises(BuildError):
            new_builder().build(cfg("stm32f401-64k-usart1"), build_id=bid, source_dir=src)
        self.assert_no_output(bid)

    def test_cancelled_build(self):
        bid = "cancel-" + str(time.time_ns())
        ev = threading.Event()
        b = new_builder()
        result = {}

        def run():
            try:
                b.build(cfg("stm32f401-64k-usart1"), build_id=bid, cancel_event=ev)
                result["status"] = "success"
            except Exception as ex:
                result["status"] = type(ex).__name__
        t = threading.Thread(target=run)
        t.start()
        time.sleep(1.0)
        ev.set()
        t.join(timeout=90)
        self.assertFalse(t.is_alive())
        self.assertNotEqual(result.get("status"), "success")
        self.assert_no_output(bid)

    def test_repeated_and_concurrent(self):
        results = []
        lock = threading.Lock()

        def one(tag):
            try:
                r = build("stm32f401-64k-usart1")
                with lock:
                    results.append((tag, r["build_id"], r["manifest"]["outputs"]["klipper.bin"]["sha256"]))
            except Exception as ex:
                with lock:
                    results.append((tag, "ERROR:" + str(ex), None))
        threads = [threading.Thread(target=one, args=("a",)), threading.Thread(target=one, args=("b",))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=180)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(x[1] and not str(x[1]).startswith("ERROR") for x in results))
        self.assertNotEqual(results[0][1], results[1][1])
        for _, bid, digest in results:
            d = os.path.join(ROOT, "out", bid)
            self.assertTrue(os.path.isdir(d))
            self.assertEqual(sha256_file(os.path.join(d, "klipper.bin")), digest)


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manager = BuildManager(bcfg(max_concurrent=2))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.manager = cls.manager
        cls.server.daemon_threads = True
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.cj = http.cookiejar.CookieJar()
        cls.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cls.cj))
        os.makedirs(os.path.join(ROOT, "exUDISK"), exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.manager.cancel_all()
        cls.manager.executor.shutdown(wait=False)
        cls.server.server_close()

    def post(self, body, path="/settings/printer/bin/"):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            return json.load(self.opener.open(req, timeout=30))
        except urllib.error.HTTPError as e:
            return json.load(e)

    def get(self, query):
        return json.load(urllib.request.urlopen(
            "http://127.0.0.1:%d/settings/printer/bin/?%s" % (self.port, query), timeout=30))

    def test_async_poll_export_and_tamper(self):
        r = self.post({"method": "async_complie_klipper",
                       "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "TEST"}})
        self.assertEqual(r["code"], "0000")
        bid = r["data"]["build_id"]
        last = None
        for _ in range(240):
            last = self.get("method=get_complie_klipper_result")
            st = last.get("data", {}).get("status")
            if st in ("success", "failed"):
                break
            time.sleep(1)
        self.assertEqual(st, "success", last)
        cu = last["data"]["config_url"]
        exported = self.post({"method": "copy_printer_binary_to_disk",
                              "params": {"url": cu, "u_path": "/mnt/exUDISK"}})
        self.assertEqual(exported["code"], "0000", exported)
        dest = exported["data"]
        self.assertEqual(sha256_file(cu), sha256_file(dest))
        # Deliberately tamper with the validated output: export must refuse.
        with open(cu, "ab") as f:
            f.write(b"stale")
        bad = self.post({"method": "copy_printer_binary_to_disk",
                         "params": {"url": cu, "u_path": "/mnt/exUDISK"}})
        self.assertNotEqual(bad["code"], "0000")
        self.assertEqual(sha256_file(dest), last["data"]["manifest"]["outputs"]["klipper.bin"]["sha256"])

    def test_failed_async_never_returns_stale_url(self):
        # Produce a known-good build first.
        r = self.post({"method": "async_complie_klipper",
                       "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "TEST"}})
        for _ in range(240):
            st = self.get("method=get_complie_klipper_result")
            if st.get("data", {}).get("status") in ("success", "failed"):
                break
            time.sleep(1)
        self.assertEqual(st["data"]["status"], "success")
        # Then a failed config under a fresh cookie/session must not expose the
        # previous successful binary.
        cj2 = http.cookiejar.CookieJar()
        op2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj2))
        req = urllib.request.Request("http://127.0.0.1:%d/settings/printer/bin/" % self.port,
                                     data=json.dumps({"method": "async_complie_klipper",
                                                      "params": {"config_text": "bad config", "dn": "TEST"}}).encode(),
                                     headers={"Content-Type": "application/json"})
        op2.open(req, timeout=30).read()
        last = None
        for _ in range(120):
            last = json.load(op2.open("http://127.0.0.1:%d/settings/printer/bin/?method=get_complie_klipper_result" % self.port,
                                      timeout=30))
            if last.get("data", {}).get("status") in ("success", "failed"):
                break
            time.sleep(1)
        self.assertEqual(last["data"]["status"], "failed")
        self.assertFalse(last["data"].get("config_url"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
