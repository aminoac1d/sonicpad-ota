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
import uuid
import http.cookiejar
from http.server import ThreadingHTTPServer

sys.path.insert(0, "/opt/sonicpad-mcu-builder")
from mcu_builder.core import Builder, BuildError, ValidationError, DependencyError, sha256_file
from mcu_builder.service import BuildManager, Handler, BuildConflict
from mcu_builder.profiles import PROFILES, profile_by_mcu
from mcu_builder.eligibility import evaluate_eligibility
from mcu_builder.constants import PINNED_SOURCE_VERSION, PINNED_SOURCE_COMMIT, PINNED_SOURCE_SHA256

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

    def test_board_specific_eligibility(self):
        p = profile_by_mcu("stm32f401xc")
        facts = {
            "flash_size": 0x40000, "ram_start": 0x20000000, "ram_size": 0x10000,
            "low_level_options": False,
            "bootloader": {"label": "64KiB bootloader", "offset": 0x10000},
            "clock": {"label": "8 MHz crystal"},
            "interface": {"label": "Serial (on USART1 PA10/PA9)", "kind": "serial", "baud": 250000},
        }
        good = evaluate_eligibility(p, facts, True, True, PINNED_SOURCE_VERSION,
                                    PINNED_SOURCE_COMMIT, PINNED_SOURCE_SHA256)
        self.assertTrue(good["known_board_profile_matched"])
        self.assertTrue(good["physical_flash_eligible"])
        self.assertFalse(good["actual_hardware_validated"])
        # An 8 MHz crystal alone is not enough: different bootloader/interface
        # or an unverified source pin must not match the known board.
        for change in ("bootloader", "interface", "flash_size", "low_level_options"):
            badfacts = json.loads(json.dumps(facts))
            if change == "bootloader":
                badfacts["bootloader"] = {"label": "16KiB bootloader (HID Bootloader)", "offset": 0x4000}
            elif change == "interface":
                badfacts["interface"] = {"label": "USB (on PA11/PA12)", "kind": "usb", "baud": None}
            elif change == "flash_size":
                badfacts["flash_size"] = 0x20000
            elif change == "low_level_options":
                badfacts["low_level_options"] = True
            r = evaluate_eligibility(p, badfacts, True, True, PINNED_SOURCE_VERSION,
                                     PINNED_SOURCE_COMMIT, PINNED_SOURCE_SHA256)
            self.assertFalse(r["physical_flash_eligible"], change)
            self.assertFalse(r["known_board_profile_matched"], change)
        badsrc = evaluate_eligibility(p, facts, True, True, "v0.13.0", PINNED_SOURCE_COMMIT,
                                      PINNED_SOURCE_SHA256)
        self.assertFalse(badsrc["physical_flash_eligible"])
        badstruct = evaluate_eligibility(p, facts, False, True, PINNED_SOURCE_VERSION,
                                         PINNED_SOURCE_COMMIT, PINNED_SOURCE_SHA256)
        self.assertFalse(badstruct["physical_flash_eligible"])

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

    def new_opener(self, user_agent=None):
        op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        if user_agent:
            op.addheaders = [("User-Agent", user_agent)]
        return op

    def post_with(self, opener, body, path="/settings/printer/bin/"):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            return json.load(opener.open(req, timeout=30))
        except urllib.error.HTTPError as e:
            return json.load(e)

    def get_with(self, opener, query):
        return json.load(opener.open(
            "http://127.0.0.1:%d/settings/printer/bin/?%s" % (self.port, query), timeout=30))

    def wait_with(self, opener, timeout=300):
        last = None
        for _ in range(timeout // 2):
            last = self.get_with(opener, "method=get_complie_klipper_result")
            if last.get("data", {}).get("status") in ("success", "failed"):
                return last
            time.sleep(2)
        return last

    def test_session_isolation_missing_cookie_and_repeated_generation(self):
        a = self.new_opener("Phase2C-Session-A")
        b = self.new_opener("Phase2C-Session-B")
        ra = self.post_with(a, {"method": "async_complie_klipper",
                                "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "A"}})
        rb = self.post_with(b, {"method": "async_complie_klipper",
                                "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "B"}})
        self.assertEqual(ra["code"], "0000")
        self.assertEqual(rb["code"], "0000")
        self.assertNotEqual(ra["data"]["session_id"], rb["data"]["session_id"])
        self.assertNotEqual(ra["data"]["build_id"], rb["data"]["build_id"])
        la = self.wait_with(a)
        lb = self.wait_with(b)
        self.assertEqual(la["data"]["status"], "success")
        self.assertEqual(lb["data"]["status"], "success")
        self.assertEqual(la["data"]["build_id"], ra["data"]["build_id"])
        self.assertEqual(lb["data"]["build_id"], rb["data"]["build_id"])
        self.assertNotEqual(la["data"]["config_url"], lb["data"]["config_url"])

        # No cookie and no session_id: never fall back to any global build.
        noop = self.new_opener("Phase2C-NoSession")
        rejected = self.get_with(noop, "method=get_complie_klipper_result")
        self.assertNotEqual(rejected["code"], "0000")
        self.assertFalse(rejected.get("data", {}).get("config_url"))
        rejected_export = self.post_with(noop, {
            "method": "copy_printer_binary_to_disk",
            "params": {"url": la["data"]["config_url"], "u_path": "/mnt/exUDISK"}})
        self.assertNotEqual(rejected_export["code"], "0000")

        # Cookie/session_id conflict and cross-session/cross-build IDs reject.
        ambiguous = self.get_with(
            a, "method=get_complie_klipper_result&session_id=" + rb["data"]["session_id"])
        self.assertNotEqual(ambiguous["code"], "0000")
        wrong_build = self.get_with(
            a, "method=get_complie_klipper_result&build_id=" + rb["data"]["build_id"])
        self.assertNotEqual(wrong_build["code"], "0000")
        cross_export = self.post_with(a, {
            "method": "copy_printer_binary_to_disk",
            "params": {"url": lb["data"]["config_url"], "u_path": "/mnt/exUDISK"}})
        self.assertNotEqual(cross_export["code"], "0000")
        good_export = self.post_with(a, {
            "method": "copy_printer_binary_to_disk",
            "params": {"url": la["data"]["config_url"], "u_path": "/mnt/exUDISK"}})
        self.assertEqual(good_export["code"], "0000", good_export)

        # Repeated generation in one session moves the current build; old
        # results and old output export must no longer resolve.
        r2 = self.post_with(a, {"method": "async_complie_klipper",
                                "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "A2"}})
        self.assertEqual(r2["code"], "0000")
        self.assertNotEqual(r2["data"]["build_id"], ra["data"]["build_id"])
        l2 = self.wait_with(a)
        self.assertEqual(l2["data"]["status"], "success")
        self.assertEqual(l2["data"]["build_id"], r2["data"]["build_id"])
        old = self.get_with(a, "method=get_complie_klipper_result&build_id=" + ra["data"]["build_id"])
        self.assertNotEqual(old["code"], "0000")
        old_export = self.post_with(a, {
            "method": "copy_printer_binary_to_disk",
            "params": {"url": la["data"]["config_url"], "u_path": "/mnt/exUDISK"}})
        self.assertNotEqual(old_export["code"], "0000")
        new_export = self.post_with(a, {
            "method": "copy_printer_binary_to_disk",
            "params": {"url": l2["data"]["config_url"], "u_path": "/mnt/exUDISK"}})
        self.assertEqual(new_export["code"], "0000", new_export)

    def test_legacy_cookieless_session_and_ambiguity(self):
        # Original vendor UI cross-origin XHR has no cookie. With exactly one
        # session for its client scope (IP + User-Agent) polling/export resolve;
        # a second session in the same scope makes legacy lookup ambiguous.
        ua = "SonicPadLegacyUI/2C"
        op = urllib.request.build_opener()
        def post_ua(body):
            req = urllib.request.Request("http://127.0.0.1:%d/settings/printer/bin/" % self.port,
                                         data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "User-Agent": ua})
            return json.load(op.open(req, timeout=30))
        def get_ua(query):
            req = urllib.request.Request("http://127.0.0.1:%d/settings/printer/bin/?%s" % (self.port, query),
                                         headers={"User-Agent": ua})
            return json.load(op.open(req, timeout=30))
        r = post_ua({"method": "async_complie_klipper",
                     "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "LEGACY"}})
        self.assertEqual(r["code"], "0000")
        bid = r["data"]["build_id"]
        # No cookie in this opener; poll must resolve by unique legacy scope.
        last = None
        for _ in range(120):
            last = get_ua("method=get_complie_klipper_result")
            if last.get("data", {}).get("status") in ("success", "failed"):
                break
            time.sleep(2)
        self.assertEqual(last["data"]["status"], "success")
        self.assertEqual(last["data"]["build_id"], bid)
        ex = post_ua({"method": "copy_printer_binary_to_disk",
                      "params": {"url": last["data"]["config_url"], "u_path": "/mnt/exUDISK"}})
        self.assertEqual(ex["code"], "0000", ex)
        # A second session sharing the same legacy client scope makes a
        # cookie-less lookup ambiguous and it must be rejected. An explicit
        # stale session id creates such a second session in the same scope.
        self.manager.start("bad config", session_id="stale-" + uuid.uuid4().hex,
                           client_key=("127.0.0.1", ua))
        clean = self.new_opener(ua)
        amb = json.load(clean.open(
            "http://127.0.0.1:%d/settings/printer/bin/?method=get_complie_klipper_result" % self.port,
            timeout=30))
        self.assertNotEqual(amb["code"], "0000")
        self.assertFalse(amb.get("data", {}).get("config_url"))

    def test_session_ttl_and_build_conflict(self):
        mgr = BuildManager(bcfg(max_concurrent=1, session_ttl_seconds=0.4))
        try:
            sid, bid = mgr.start("bad config", session_id=None)
            self.assertTrue(mgr.session_exists(sid))
            with self.assertRaises(BuildConflict):
                mgr.start("bad config", session_id=sid)
            time.sleep(0.6)
            b, reason = mgr.current_build(sid)
            self.assertIsNone(b)
            self.assertIn("session", reason or "")
        finally:
            mgr.cancel_all()
            mgr.executor.shutdown(wait=False)

    def test_async_poll_export_and_tamper(self):
        op = self.new_opener()
        r = self.post_with(op, {"method": "async_complie_klipper",
                                "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "TEST"}})
        self.assertEqual(r["code"], "0000")
        bid = r["data"]["build_id"]
        last = self.wait_with(op)
        st = last.get("data", {}).get("status")
        self.assertEqual(st, "success", last)
        cu = last["data"]["config_url"]
        exported = self.post_with(op, {"method": "copy_printer_binary_to_disk",
                                       "params": {"url": cu, "u_path": "/mnt/exUDISK"}})
        self.assertEqual(exported["code"], "0000", exported)
        dest = exported["data"]
        self.assertEqual(sha256_file(cu), sha256_file(dest))
        # Deliberately tamper with the validated output: export must refuse.
        with open(cu, "ab") as f:
            f.write(b"stale")
        bad = self.post_with(op, {"method": "copy_printer_binary_to_disk",
                                  "params": {"url": cu, "u_path": "/mnt/exUDISK"}})
        self.assertNotEqual(bad["code"], "0000")
        self.assertEqual(sha256_file(dest), last["data"]["manifest"]["outputs"]["klipper.bin"]["sha256"])

    def test_failed_async_never_returns_stale_url(self):
        # Produce a known-good build first.
        op = self.new_opener()
        r = self.post_with(op, {"method": "async_complie_klipper",
                                "params": {"config_text": cfg("stm32f401-64k-usart1"), "dn": "TEST"}})
        self.assertEqual(r["code"], "0000")
        st = self.wait_with(op)
        self.assertEqual(st["data"]["status"], "success")
        # Then a failed config under a fresh session must not expose the
        # previous successful binary.
        op2 = self.new_opener()
        req = urllib.request.Request("http://127.0.0.1:%d/settings/printer/bin/" % self.port,
                                     data=json.dumps({"method": "async_complie_klipper",
                                                      "params": {"config_text": "bad config", "dn": "TEST"}}).encode(),
                                     headers={"Content-Type": "application/json"})
        op2.open(req, timeout=30).read()
        last = self.wait_with(op2, timeout=240)
        self.assertEqual(last["data"]["status"], "failed")
        self.assertFalse(last["data"].get("config_url"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
