"""Regression tests for the universal BootGuide preset compatibility layer."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase3j_bootguide_compat as compat  # noqa: E402
import phase3j_bootguide_manifest as manifest_gen  # noqa: E402
import phase3j_bootguide_hotfix as hotfix  # noqa: E402
import printer_state as ps  # noqa: E402
from mcu_builder import profiles  # noqa: E402
import phase3f_qt_bridge_compat as qt_compat  # noqa: E402

ART = REPO / "artifacts/phase3j"
STOCK_ARCHIVE = ART / "stock-presets.tar.gz"
MANIFEST_PATH = ART / "bootguide-compat-manifest.json"
CATALOG = REPO / "artifacts/phase3f/bootguide-catalog.json"
BUILDER_MANIFEST = REPO / "artifacts/phase3f/bootguide-manifest.json"
VALIDATION_INPUT = ART / "stock-preset-validation.json"


def extract_stock(dest):
    with tarfile.open(str(STOCK_ARCHIVE), "r:gz") as tf:
        tf.extractall(str(dest))
    return dest


def mock_validator_ok(path):
    return {"ok": True, "warnings": [], "errors": [], "engine": "mock-klipper-v0.14"}


def mock_validator_bad(path):
    return {"ok": False, "warnings": [], "errors": ["mock config error"],
            "engine": "mock-klipper-v0.14"}


class ManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="bg-stock-")
        cls.stock = extract_stock(Path(cls.tmp.name) / "config")
        cls.manifest = compat.load_manifest(MANIFEST_PATH)
        cls.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_62_presets_and_all_50_catalog_models_are_manifested(self):
        m = self.manifest
        self.assertEqual(m["schema"], compat.SCHEMA)
        stock_presets = sorted(p.name for p in self.stock.glob("printer*.cfg"))
        self.assertEqual(len(stock_presets), 62)
        self.assertEqual(sorted(m["presets"]), stock_presets)
        self.assertEqual(m["total_presets"], 62)
        self.assertEqual(m["total_catalog_models"], 50)
        self.assertEqual(len(m["catalog_models"]), 50)
        catalog_ids = {str(e["id"]) for e in self.catalog["entries"]}
        self.assertEqual(set(m["catalog_models"]), catalog_ids)
        self.assertEqual(sum(m["preset_status_counts"].values()), 62)
        self.assertEqual(sum(m["catalog_status_counts"].values()), 50)
        # No catalog model is silently dropped or left unclassified.
        for mid, row in m["catalog_models"].items():
            self.assertTrue(row["compatibility"])
            self.assertEqual(row["preset"], Path(row["origin_file"]).name)
            self.assertIn(row["preset"], m["presets"])
            self.assertTrue((self.stock / row["preset"]).is_file())

    def test_manifest_matches_stock_hashes_closures_fingerprints_and_migrations(self):
        m = self.manifest
        for name, rec in m["presets"].items():
            raw = (self.stock / name).read_bytes()
            text = raw.decode("utf-8", errors="replace")
            self.assertEqual(rec["bytes"], len(raw), name)
            self.assertEqual(rec["sha256"], compat.sha_bytes(raw), name)
            self.assertEqual(rec["fingerprint_stock"], compat.config_fingerprint(text), name)
            closure = compat.include_closure_from_text(text, self.stock)
            self.assertEqual(rec["helpers"], closure, name)
            adapted, applied = compat.apply_migrations(text, rec)
            self.assertEqual(applied, rec["migrations_applied"], name)
            self.assertEqual(compat.sha_bytes(adapted.encode("utf-8")),
                             rec["adapted_sha256"], name)
            self.assertEqual(compat.config_fingerprint(adapted),
                             rec["fingerprint_adapted"], name)
            if rec["compatibility"] in ("ready", "migrated", "compatible_non_catalog"):
                self.assertTrue(rec["validation"]["adapted"]["ok"], name)
                self.assertEqual(rec["validation"]["adapted"].get("warnings") or [], [], name)
            for helper in rec["helpers"]:
                self.assertIn(helper, m["helpers"])
                self.assertEqual(
                    compat.sha_file(self.stock / helper),
                    m["helpers"][helper]["sha256"], helper)

    def test_all_catalog_models_have_explicit_status(self):
        rows = self.manifest["catalog_models"]
        by_model = {r["printer_model"]: r for r in rows.values()}
        # Upstream Klipper supports the STM32F103 64KiB bootloader; rows 32/35
        # are restored offline with the shared PA0-high build, conditional on
        # physical host/MCU validation.  Only Ender-3 V3 SE remains unsupported.
        for mid in ("32", "35"):
            self.assertEqual(rows[mid]["compatibility"], "ready")
            self.assertEqual(rows[mid]["builder_status"],
                             "restored_offline_conditional")
            self.assertTrue(rows[mid]["builder_supported"])
        self.assertEqual(rows["20"]["compatibility"], "unsupported")
        self.assertFalse(rows["20"]["builder_supported"])
        for mid in ("20",):
            self.assertFalse(rows[mid]["builder_supported"], mid)
        for name in ("printer-Ender-3V3SE.cfg", "printer-Ender-3V3KE.cfg"):
            self.assertEqual(self.manifest["presets"][name]["compatibility"], "unsupported")
        for name in ("printer-Ender3-Laser.cfg", "printer-Ender3s1-103_laser_print.cfg"):
            self.assertEqual(self.manifest["presets"][name]["compatibility"],
                             "disabled_pending_safety")
        for model in ("CR-10 Smart", "CR-10 Smart Pro"):
            self.assertIn(model, by_model)

    def test_migrations_preserve_hardware_values_and_apply_only_to_declared_models(self):
        m = self.manifest
        migrated = sorted(k for k, v in m["presets"].items() if v["migrations"])
        self.assertEqual(migrated, [
            "printer-CrM4-401.cfg", "printer-Ender5plus-AVR2560.cfg",
            "printer-Flsun-Q5-407.cfg", "printer-Flsun-SR-407.cfg"])
        for name in migrated:
            raw = (self.stock / name).read_text(encoding="utf-8", errors="replace")
            rec = m["presets"][name]
            adapted, _ = compat.apply_migrations(raw, rec)
            self.assertNotEqual(raw, adapted)
            # Every line other than the named schema migration must survive.
            removed = sorted(set(raw.splitlines()) - set(adapted.splitlines()))
            added = sorted(set(adapted.splitlines()) - set(raw.splitlines()))
            if name == "printer-CrM4-401.cfg":
                self.assertEqual(removed, ["static_value: 1"])
                self.assertIn("value: 1", added)
                self.assertIn("shutdown_value: 1", added)
            elif name == "printer-Ender5plus-AVR2560.cfg":
                self.assertEqual(removed, ["max_accel_to_decel: 7000"])
                self.assertIn("minimum_cruise_ratio: 0.0", added)
            elif name == "printer-Flsun-Q5-407.cfg":
                self.assertIn("max_accel_to_decel: 2000", [x.rstrip() for x in removed])
                self.assertIn("minimum_cruise_ratio: 0.3333333333333333", added)
                self.assertIn("CX_SAVE_CONFIG", raw)
                self.assertNotIn("CX_SAVE_CONFIG", adapted)
                self.assertIn("SAVE_CONFIG", adapted)
            elif name == "printer-Flsun-SR-407.cfg":
                self.assertIn("max_accel_to_decel: 2000", [x.rstrip() for x in removed])
                self.assertIn("minimum_cruise_ratio: 0.5", added)
                self.assertIn("CX_SAVE_CONFIG", raw)
                self.assertNotIn("CX_SAVE_CONFIG", adapted)
        # Ready presets are byte-identical after zero migrations.
        for name, rec in m["presets"].items():
            if rec["compatibility"] in ("ready", "compatible_non_catalog"):
                self.assertEqual(rec["sha256"], rec["adapted_sha256"], name)
                self.assertEqual(rec["migrations_applied"], [], name)

    def test_generated_manifest_is_reproducible(self):
        out = Path(self.tmp.name) / "rebuilt-manifest.json"
        doc = manifest_gen.build(
            self.stock, CATALOG, BUILDER_MANIFEST, VALIDATION_INPUT, out)
        committed = self.manifest
        for key in ("presets", "catalog_models", "helpers",
                    "known_legacy_helper_sha256", "preset_status_counts",
                    "catalog_status_counts"):
            self.assertEqual(doc[key], committed[key], key)

    def test_health_wsgi_patch_fields_and_boot_hook_are_present(self):
        # Exercise hotfix helper on a small fake root; also validates the
        # middleware wrapper is syntactically valid without importing Django.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "etc").mkdir()
            (root / "etc/sonicpad-release").write_text("runtime=rc7\n", "utf-8")
            for rel in (hotfix.RUNTIME_BOOT_REL, hotfix.MANAGE_REL):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                if rel.endswith("runtime_boot.sh"):
                    p.write_text(
                        "#!/bin/sh\nSEED=\"\"\n"
                        'CURRENT=$(readlink "$ROOT/current" 2>/dev/null || true)\n',
                        "utf-8")
                else:
                    p.write_text("#!/usr/bin/env python\nprint('original')\n", "utf-8")
            for rel in (hotfix.HEALTH_REL, hotfix.PRINTER_STATE_REL):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes((HERE / ("phase3_assets/usr/lib/sonicpad/health_supervisor.py"
                                       if rel == hotfix.HEALTH_REL else "printer_state.py")).read_bytes())
            stage = root / "stage"
            stage.mkdir()
            for src, name in (
                (HERE / "phase3j_bootguide_compat.py", "phase3j_bootguide_compat.py"),
                (HERE / "phase3j_klipper_config_check.py", "phase3j_klipper_config_check.py"),
                (MANIFEST_PATH, "bootguide-compat-manifest.json"),
                (HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py", "health_supervisor.py"),
                (HERE / "printer_state.py", "printer_state.py"),
            ):
                shutil.copy2(src, stage / name)
            result = hotfix.apply(root, stage, backup_root=root / "backup")
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["verify"]["ok"], result["verify"])
            self.assertIn("phase3j-bootguide-compat:start",
                          (root / hotfix.RUNTIME_BOOT_REL).read_text("utf-8"))
            self.assertIn("SonicPadBootGuideConfigMiddleware",
                          (root / hotfix.MANAGE_REL).read_text("utf-8"))
            self.assertTrue(hotfix.rollback(root, root / "backup")["ok"])
            self.assertEqual((root / hotfix.MANAGE_REL).read_text("utf-8"),
                             "#!/usr/bin/env python\nprint('original')\n")


class ReconcileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="bg-reconcile-")
        cls.stock = extract_stock(Path(cls.tmp.name) / "stock")
        cls.manifest = compat.load_manifest(MANIFEST_PATH)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _slot(self, slot, preset, helpers=()):
        root = Path(tempfile.mkdtemp(prefix="slot-%d-" % slot, dir=self.tmp.name))
        udisk = root / "mnt/UDISK"
        d = compat.slot_dir_for(slot, udisk)
        d.mkdir(parents=True)
        (d / "printer.cfg").write_bytes((self.stock / preset).read_bytes())
        for helper in helpers:
            shutil.copy2(self.stock / helper, d / helper)
        return root, udisk, d

    def _reconcile(self, d, root, udisk, preset, validator=mock_validator_ok):
        return compat.reconcile_slot(
            d, origin_file="/usr/share/klipper-brain/printer_config/config/" + preset,
            manifest=self.manifest, root=root, udisk=udisk, stock_dir=self.stock,
            validator=validator)

    def test_fresh_slot_reconcile_works_for_each_of_four_slots(self):
        for slot in (1, 2, 3, 4):
            root, udisk, d = self._slot(slot, "printer-Ender3s1plus-401.cfg")
            result = self._reconcile(
                d, root, udisk, "printer-Ender3s1plus-401.cfg")
            self.assertTrue(result["ok"], (slot, result))
            self.assertEqual(result["preset"], "printer-Ender3s1plus-401.cfg")
            for helper in ("cx_printer.cfg", "cx_gmcro.cfg", "timelapse.cfg"):
                self.assertTrue((d / helper).is_file(), (slot, helper))
                self.assertEqual(compat.sha_file(d / helper),
                                 self.manifest["helpers"][helper]["sha256"])
            self.assertIn("timelapse.cfg", result["changed"])
            self.assertTrue((Path(result["backup_dir"]) / "manifest.json").is_file())
            journal = json.loads((Path(result["backup_dir"]) / "manifest.json").read_text())
            self.assertEqual(journal["status"], "applied")
            # Existing model bytes are preserved; only missing helpers were added.
            self.assertEqual((d / "printer.cfg").read_bytes(),
                             (self.stock / "printer-Ender3s1plus-401.cfg").read_bytes())
        # reconcile-all over an already reconciled tree is a no-op and succeeds.
        root, udisk, d = self._slot(1, "printer-CrM4-401.cfg")
        r = compat.reconcile_all(manifest=self.manifest, root=root, udisk=udisk,
                                 stock_dir=self.stock, validator=mock_validator_ok)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["slots"]["1"]["ok"])
        self.assertIn("timelapse.cfg", r["slots"]["1"]["changed"])

    def test_nested_recursive_helper_closure_installed_transactionally(self):
        with tempfile.TemporaryDirectory() as tmp:
            stock = Path(tmp) / "stock"
            stock.mkdir()
            (stock / "a.cfg").write_text("[include b.cfg]\n[gcode_macro X]\ngcode:\n  G90\n")
            (stock / "b.cfg").write_text("[include c.cfg]\n")
            (stock / "c.cfg").write_text("[gcode_macro Y]\ngcode:\n  G91\n")
            base = Path(tmp) / "udisk"
            d = base / "printer_config2"
            d.mkdir(parents=True)
            (d / "printer.cfg").write_text("[include a.cfg]\n[mcu]\nserial: /dev/serial/by-id/usb_serial_2\n")
            manifest = {
                "schema": compat.SCHEMA,
                "helpers": {
                    "a.cfg": {"sha256": compat.sha_file(stock / "a.cfg")},
                    "b.cfg": {"sha256": compat.sha_file(stock / "b.cfg")},
                    "c.cfg": {"sha256": compat.sha_file(stock / "c.cfg")},
                },
                "presets": {},
                "catalog_models": {},
            }
            result = compat.reconcile_slot(
                d, manifest=manifest, root=Path(tmp), udisk=base,
                stock_dir=stock, validator=mock_validator_ok)
            self.assertTrue(result["ok"], result)
            for name in ("a.cfg", "b.cfg", "c.cfg"):
                self.assertTrue((d / name).is_file(), name)
            self.assertEqual(sorted(result["changed"]), ["a.cfg", "b.cfg", "c.cfg"])

    def test_failed_validation_rolls_back_migration_and_new_helpers(self):
        root, udisk, d = self._slot(2, "printer-CrM4-401.cfg")
        original = (d / "printer.cfg").read_bytes()
        result = self._reconcile(d, root, udisk, "printer-CrM4-401.cfg",
                                 validator=mock_validator_bad)
        self.assertFalse(result["ok"])
        self.assertTrue(any("mock config error" in e for e in result["errors"]))
        self.assertEqual((d / "printer.cfg").read_bytes(), original)
        self.assertFalse((d / "timelapse.cfg").exists())
        self.assertFalse((d / "cx_printer.cfg").exists())
        journal = json.loads((Path(result["backup_dir"]) / "manifest.json").read_text())
        self.assertEqual(journal["status"], "rolled_back")
        # Backup preserves the pre-transaction model config.
        self.assertEqual(
            (Path(result["backup_dir"]) / "files/printer.cfg").read_bytes(), original)

    def test_successful_migration_and_manual_rollback_preserve_user_data(self):
        root, udisk, d = self._slot(3, "printer-CrM4-401.cfg")
        # User-modified helpers with unknown hashes must not be overwritten.
        (d / "cx_printer.cfg").write_bytes(b"[virtual_sdcard]\npath: /user/private\n")
        (d / "timelapse.cfg").write_bytes(b"# user-custom timelapse\n")
        (d / "moonraker.conf").write_text("[server]\nport: 7127\n", "utf-8")
        upload = udisk / ".crealityprint/upload"
        upload.mkdir(parents=True)
        gcode = upload / "user-model.gcode"
        gcode.write_bytes(b"G28\nG1 X1 Y1\n")
        gcode_sha = compat.sha_file(gcode)
        original_cfg = (d / "printer.cfg").read_bytes()
        result = self._reconcile(d, root, udisk, "printer-CrM4-401.cfg")
        self.assertTrue(result["ok"], result)
        self.assertIn("output_pin_static_value", result["migrations_applied"])
        self.assertEqual((d / "cx_printer.cfg").read_bytes(),
                         b"[virtual_sdcard]\npath: /user/private\n")
        self.assertEqual((d / "timelapse.cfg").read_bytes(),
                         b"# user-custom timelapse\n")
        self.assertTrue((d / "cx_gmcro.cfg").is_file())  # missing stock helper added
        self.assertNotIn("static_value", (d / "printer.cfg").read_text("utf-8"))
        self.assertEqual(compat.sha_file(gcode), gcode_sha)
        self.assertEqual((d / "moonraker.conf").read_text("utf-8"),
                         "[server]\nport: 7127\n")
        # Manual rollback restores model config and removes only newly created helper.
        self.assertTrue(compat.rollback_transaction(result["backup_dir"])["ok"])
        self.assertEqual((d / "printer.cfg").read_bytes(), original_cfg)
        self.assertFalse((d / "cx_gmcro.cfg").exists())
        self.assertEqual((d / "cx_printer.cfg").read_bytes(),
                         b"[virtual_sdcard]\npath: /user/private\n")
        self.assertEqual((d / "timelapse.cfg").read_bytes(),
                         b"# user-custom timelapse\n")
        self.assertEqual(compat.sha_file(gcode), gcode_sha)

    def test_old_empty_timelapse_placeholder_is_upgraded_with_backup(self):
        root, udisk, d = self._slot(4, "printer-Ender3s1plus-401.cfg",
                                    helpers=("cx_printer.cfg", "cx_gmcro.cfg"))
        (d / "timelapse.cfg").write_bytes(b"")
        result = self._reconcile(d, root, udisk, "printer-Ender3s1plus-401.cfg")
        self.assertTrue(result["ok"], result)
        self.assertEqual(compat.sha_file(d / "timelapse.cfg"),
                         self.manifest["helpers"]["timelapse.cfg"]["sha256"])
        self.assertEqual(
            (Path(result["backup_dir"]) / "files/timelapse.cfg").read_bytes(), b"")

    def test_unsupported_and_laser_models_fail_closed_without_writes(self):
        for preset in ("printer-Ender-3V3SE.cfg",
                       "printer-Ender3-Laser.cfg",
                       "printer-Ender3s1-103_laser_print.cfg"):
            root, udisk, d = self._slot(2, preset)
            original = (d / "printer.cfg").read_bytes()
            result = self._reconcile(d, root, udisk, preset)
            self.assertFalse(result["ok"], preset)
            self.assertTrue(result["blocked"], preset)
            self.assertFalse(result["changed"], preset)
            self.assertEqual((d / "printer.cfg").read_bytes(), original)
            self.assertIsNone(result["backup_dir"], preset)

    def test_unknown_custom_config_is_validated_without_silent_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "udisk"
            d = base / "printer_config2"
            d.mkdir(parents=True)
            custom = b"[mcu]\nserial: /dev/serial/by-id/usb_serial_2\n[printer]\nkinematics: none\n"
            (d / "printer.cfg").write_bytes(custom)
            # Unknown custom config with no includes: validation mock passes,
            # no manifest preset or migration is selected.
            err = None
            try:
                result = compat.reconcile_slot(
                    d, manifest=self.manifest, root=Path(tmp), udisk=base,
                    stock_dir=self.stock, validator=mock_validator_bad)
            except Exception as exc:
                err = exc
            self.assertIsNone(err)
            self.assertFalse(result["ok"])
            self.assertEqual(result["compatibility"], "custom")
            self.assertEqual((d / "printer.cfg").read_bytes(), custom)

    def test_middleware_preserves_success_and_returns_vendor_error_on_failure(self):
        class FakeResponse(object):
            def __init__(self, payload):
                self.payload = payload
                self.content = json.dumps(payload).encode("utf-8")
        class FakeRequest(object):
            method = "POST"
            path = "/files/"
            body = b""
        class FakeJsonResponse(object):
            def __init__(self, payload):
                self.payload = payload
        fake_http = types.ModuleType("django.http")
        fake_http.JsonResponse = FakeJsonResponse
        fake_http.HttpResponse = FakeJsonResponse
        fake_django = types.ModuleType("django")
        fake_django.http = fake_http
        mw_udisk = Path(tempfile.mkdtemp(prefix="mw-", dir=self.tmp.name))
        target_path = str(mw_udisk / "printer_config2/printer.cfg")
        FakeRequest.body = json.dumps({"method": "copy_file", "params": {
            "origin_file": "/usr/share/klipper-brain/printer_config/config/printer-Ender3s1plus-401.cfg",
            "target_path": target_path}}).encode("utf-8")
        with mock.patch.dict(sys.modules, {"django": fake_django, "django.http": fake_http}):
            mw = compat.SonicPadBootGuideConfigMiddleware.__new__(compat.SonicPadBootGuideConfigMiddleware)
            mw.root, mw.udisk, mw.stock_dir = "/", str(mw_udisk), "/stock"
            mw.manifest = self.manifest
            mw.get_response = lambda req: FakeResponse({"code": "0000", "msg": "success"})
            with mock.patch.object(compat, "reconcile_slot",
                                   return_value={"ok": True}) as rec:
                resp = mw(FakeRequest())
                self.assertIsInstance(resp, FakeResponse)
                self.assertEqual(resp.payload["code"], "0000")
                rec.assert_called_once()
                self.assertEqual(rec.call_args[0][0], mw_udisk / "printer_config2")
                mw_state = json.loads((mw_udisk / "sonicpad/state/bootguide-middleware-last.json").read_text("utf-8"))
                self.assertEqual(mw_state["request"]["slot"], 2)
                self.assertEqual(mw_state["request"]["slot_dir"], str(mw_udisk / "printer_config2"))
            mw.get_response = lambda req: FakeResponse({"code": "0000", "msg": "success"})
            with mock.patch.object(compat, "reconcile_slot",
                                   return_value={"ok": False,
                                                 "errors": ["slot 2: Klipper config invalid"]}):
                resp = mw(FakeRequest())
                self.assertIsInstance(resp, FakeJsonResponse)
                self.assertEqual(resp.payload["code"], "4331")
                self.assertIn("Klipper config invalid", resp.payload["data"]["reason"])
            # Firmware copies (target not printer.cfg) pass through untouched.
            fw = FakeRequest()
            fw.body = json.dumps({"method": "copy_file", "params": {
                "origin_file": "/usr/share/klipper-brain/printer_config/firmware/x.bin",
                "target_path": "/mnt/exUDISK"}}).encode("utf-8")
            mw.get_response = lambda req: FakeResponse({"code": "0000"})
            resp = mw(fw)
            self.assertIsInstance(resp, FakeResponse)

    def test_middleware_rejects_unsupported_model_before_vendor_copy(self):
        class FakeRequest(object):
            method = "POST"
            path = "/files/"
        class FakeJsonResponse(object):
            def __init__(self, payload):
                self.payload = payload
        fake_http = types.ModuleType("django.http")
        fake_http.JsonResponse = FakeJsonResponse
        fake_http.HttpResponse = FakeJsonResponse
        fake_django = types.ModuleType("django")
        fake_django.http = fake_http
        mw_udisk = Path(tempfile.mkdtemp(prefix="mw-reject-", dir=self.tmp.name))
        slot = mw_udisk / "printer_config3"
        slot.mkdir(parents=True)
        (slot / "printer.cfg").write_bytes(b"ORIGINAL SLOT 3")
        req = FakeRequest()
        req.body = json.dumps({"method": "copy_file", "params": {
            "origin_file": "/usr/share/klipper-brain/printer_config/config/printer-Ender-3V3SE.cfg",
            "target_path": str(slot / "printer.cfg")}}).encode("utf-8")
        calls = []
        with mock.patch.dict(sys.modules, {"django": fake_django, "django.http": fake_http}):
            mw = compat.SonicPadBootGuideConfigMiddleware.__new__(compat.SonicPadBootGuideConfigMiddleware)
            mw.root, mw.udisk, mw.stock_dir = "/", str(mw_udisk), "/stock"
            mw.manifest = self.manifest
            mw.get_response = lambda r: calls.append(1) or (_ for _ in ()).throw(AssertionError("vendor called"))
            resp = mw(req)
        self.assertIsInstance(resp, FakeJsonResponse)
        self.assertEqual(resp.payload["code"], "4331")
        self.assertEqual(calls, [])
        self.assertEqual((slot / "printer.cfg").read_bytes(), b"ORIGINAL SLOT 3")
        self.assertFalse((slot / "cx_printer.cfg").exists())

    def test_middleware_restores_slot_when_vendor_copy_writes_then_validation_fails(self):
        class FakeResponse(object):
            def __init__(self, payload):
                self.payload = payload
                self.content = json.dumps(payload).encode("utf-8")
        class FakeRequest(object):
            method = "POST"
            path = "/files/"
        class FakeJsonResponse(object):
            def __init__(self, payload):
                self.payload = payload
        fake_http = types.ModuleType("django.http")
        fake_http.JsonResponse = FakeJsonResponse
        fake_http.HttpResponse = FakeJsonResponse
        fake_django = types.ModuleType("django")
        fake_django.http = fake_http
        mw_udisk = Path(tempfile.mkdtemp(prefix="mw-rollback-", dir=self.tmp.name))
        slot = mw_udisk / "printer_config4"
        slot.mkdir(parents=True)
        (slot / "printer.cfg").write_bytes(b"ORIGINAL CONFIG\n")
        (slot / "moonraker.conf").write_bytes(b"USER MOONRAKER\n")
        req = FakeRequest()
        req.body = json.dumps({"method": "copy_file", "params": {
            "origin_file": "/usr/share/klipper-brain/printer_config/config/printer-Ender3s1plus-401.cfg",
            "target_path": str(slot / "printer.cfg")}}).encode("utf-8")
        def vendor_write(r):
            (slot / "printer.cfg").write_bytes(b"VENDOR-ADAPTED-INVALID\n")
            (slot / "cx_printer.cfg").write_bytes(b"VENDOR CREATED HELPER\n")
            return FakeResponse({"code": "0000", "msg": "success"})
        with mock.patch.dict(sys.modules, {"django": fake_django, "django.http": fake_http}):
            mw = compat.SonicPadBootGuideConfigMiddleware.__new__(compat.SonicPadBootGuideConfigMiddleware)
            mw.root, mw.udisk, mw.stock_dir = "/", str(mw_udisk), "/stock"
            mw.manifest = self.manifest
            mw.get_response = vendor_write
            with mock.patch.object(compat, "reconcile_slot",
                                   return_value={"ok": False,
                                                 "errors": ["Klipper v0.14 validation failed: bad"]}):
                resp = mw(req)
        self.assertIsInstance(resp, FakeJsonResponse)
        self.assertEqual(resp.payload["code"], "4331")
        self.assertIn("validation failed", resp.payload["data"]["reason"])
        self.assertEqual((slot / "printer.cfg").read_bytes(), b"ORIGINAL CONFIG\n")
        self.assertEqual((slot / "moonraker.conf").read_bytes(), b"USER MOONRAKER\n")
        self.assertFalse((slot / "cx_printer.cfg").exists())
        state = json.loads((mw_udisk / "sonicpad/state/bootguide-middleware-last.json").read_text("utf-8"))
        self.assertTrue(state["result"]["vendor_rollback"])

    def test_canonical_registration_validates_vendor_redirect_slot_and_rolls_back_registry(self):
        """Original BootGuide always posts canonical printer_config/printer.cfg.

        With current printer id N selected, vendor copy_file redirects the write
        to printer_configN and creates printer_N.yaml. The middleware must
        validate that actual slot, not slot 1, and restore registry sidecars on
        failure.
        """
        class FakeResponse(object):
            def __init__(self, payload):
                self.payload = payload
                self.content = json.dumps(payload).encode("utf-8")
        class FakeRequest(object):
            method = "POST"
            path = "/files/"
        class FakeJsonResponse(object):
            def __init__(self, payload):
                self.payload = payload
        fake_http = types.ModuleType("django.http")
        fake_http.JsonResponse = FakeJsonResponse
        fake_http.HttpResponse = FakeJsonResponse
        fake_django = types.ModuleType("django")
        fake_django.http = fake_http
        for fail in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                udisk = Path(tmp) / "mnt/UDISK"
                creality = udisk / ".crealityprint"
                creality.mkdir(parents=True)
                (creality / "default_printer.yaml").write_text("3\n...\n", "utf-8")
                (creality / "printer_3.yaml").write_text("{}\n", "utf-8")
                for slot in (1, 3):
                    d = udisk / ("printer_config" if slot == 1 else "printer_config3")
                    d.mkdir(parents=True)
                    (d / "printer.cfg").write_text("ORIGINAL SLOT %d\n" % slot, "utf-8")
                (udisk / "printer_config3" / "moonraker.conf").write_text("USER MOONRAKER\n", "utf-8")
                original_slot1 = (udisk / "printer_config/printer.cfg").read_bytes()
                original_slot3 = (udisk / "printer_config3/printer.cfg").read_bytes()
                req = FakeRequest()
                req.body = json.dumps({"method": "copy_file", "params": {
                    "origin_file": "/usr/share/klipper-brain/printer_config/config/printer-Ender3s1plus-401.cfg",
                    "target_path": str(udisk / "printer_config/printer.cfg")}}).encode("utf-8")
                def vendor_redirect(r):
                    # Vendor redirects the canonical target to current printer 3
                    # and creates the native registry sidecar.
                    d = udisk / "printer_config3"
                    (d / "printer.cfg").write_bytes(b"VENDOR SLOT 3 CONFIG\n")
                    (d / "cx_printer.cfg").write_bytes(b"VENDOR HELPER\n")
                    (creality / "printer_3.yaml").write_text(
                        "name: Ender-3 S1 Plus\ntotal_print_time: 0\n", "utf-8")
                    return FakeResponse({"code": "0000", "msg": "success"})
                with mock.patch.dict(sys.modules, {"django": fake_django, "django.http": fake_http}):
                    mw = compat.SonicPadBootGuideConfigMiddleware.__new__(
                        compat.SonicPadBootGuideConfigMiddleware)
                    mw.root, mw.udisk, mw.stock_dir = "/", str(udisk), str(self.stock)
                    mw.manifest = self.manifest
                    mw.get_response = vendor_redirect
                    rec = mock.Mock(return_value=(
                        {"ok": False, "errors": ["slot 3 validation failed"]} if fail
                        else {"ok": True, "errors": []}))
                    with mock.patch.object(compat, "reconcile_slot", rec):
                        resp = mw(req)
                rec.assert_called_once()
                self.assertEqual(rec.call_args[0][0], udisk / "printer_config3")
                self.assertEqual((udisk / "printer_config/printer.cfg").read_bytes(),
                                 original_slot1)
                state = json.loads((udisk / "sonicpad/state/bootguide-middleware-last.json").read_text("utf-8"))
                self.assertEqual(state["request"]["slot"], 3)
                self.assertEqual(state["request"]["requested_slot"], 1)
                self.assertEqual(state["request"]["changed_slots"], [3])
                if fail:
                    self.assertIsInstance(resp, FakeJsonResponse)
                    self.assertEqual(resp.payload["code"], "4331")
                    self.assertTrue(state["result"]["vendor_rollback"])
                    # Both the slot files and the registration sidecar rolled back.
                    self.assertEqual((udisk / "printer_config3/printer.cfg").read_bytes(),
                                     original_slot3)
                    self.assertFalse((udisk / "printer_config3/cx_printer.cfg").exists())
                    self.assertEqual((creality / "printer_3.yaml").read_text("utf-8"), "{}\n")
                else:
                    self.assertIsInstance(resp, FakeResponse)
                    self.assertEqual(resp.payload["code"], "0000")
                    self.assertEqual((udisk / "printer_config3/printer.cfg").read_bytes(),
                                     b"VENDOR SLOT 3 CONFIG\n")
                    self.assertEqual((creality / "printer_3.yaml").read_text("utf-8").splitlines()[0],
                                     "name: Ender-3 S1 Plus")


class HealthMonitoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "phase3j_health_asset",
            str(HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"))
        cls.hs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.hs)

    def _safety(self, klipper_state, message="Include file missing"):
        return {
            "slots": [{
                "slot": 2, "configured": True, "service_enabled": True,
                "uds": "/tmp/klippy_uds2", "moonraker_cfg": "/mnt/UDISK/printer_config2/moonraker.conf",
                "probe": {"reachable": True, "klippy_connected": True,
                          "klippy_state": klipper_state,
                          "klipper_state": klipper_state,
                          "klipper_state_message": message},
                "state": "idle" if klipper_state == "ready" else "unknown",
            }],
            "unknown_slots": [] if klipper_state == "ready" else [2],
            "busy_slots": [], "failed_slots": [],
        }

    def _check(self, state, message="Include file missing"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sonicpad"
            rel = root / "releases/rc7/python/bin/python3.12"
            rel.parent.mkdir(parents=True)
            rel.write_bytes(b"")
            with mock.patch.object(self.hs, "current_name", return_value="rc7"), \
                    mock.patch.object(self.hs.sc, "expected_versions", return_value={"fake": 1}), \
                    mock.patch.object(self.hs.sc, "verify_all",
                                      return_value={"ok": True, "errors": [],
                                                    "builder": True, "proxy": True}), \
                    mock.patch.object(self.hs.ps, "inspect_all",
                                      return_value=self._safety(state, message)), \
                    mock.patch.object(self.hs, "service_fresh_count", return_value=1):
                return self.hs.check_services(root)

    def test_configured_klipper_error_is_not_healthy(self):
        healthy, details = self._check(
            "error", "Include file '/mnt/UDISK//printer_config2/timelapse.cfg' does not exist\nPrinter is halted")
        self.assertFalse(healthy)
        self.assertTrue(details["klipper_errors"])
        self.assertTrue(any("Klipper not ready" in e for e in details["errors"]))
        self.assertTrue(any("timelapse.cfg" in e for e in details["errors"]))

    def test_configured_klipper_ready_is_healthy(self):
        healthy, details = self._check("ready")
        self.assertTrue(healthy, details)
        self.assertEqual(details["klipper_errors"], [])

    def test_printer_state_probe_captures_klipper_error_message(self):
        responses = {
            "/server/info": {"result": {"moonraker_version": "v0.11.0+985c1d0",
                                         "klippy_connected": True,
                                         "klippy_state": "error"}},
            "/printer/info": {"result": {"state": "error",
                                          "state_message": "Printer is halted\nInclude file missing"}},
            "/printer/objects/query?print_stats": {"result": {"status": {}}},
        }
        with mock.patch.object(ps, "http_json",
                               side_effect=lambda port, path, timeout: responses[path]):
            probe = ps.probe_moonraker(7126)
        self.assertTrue(probe["klipper_error"])
        self.assertEqual(probe["klipper_state"], "error")
        self.assertIn("Include file missing", probe["klipper_state_message"])


class F103UpstreamCompatibilityTests(unittest.TestCase):
    def test_f103_64k_bootloader_geometry_is_upstream_supported(self):
        prof = profiles.PROFILES["STM32F103"]
        self.assertEqual(prof["flash_size"], 0x10000)
        self.assertEqual(prof["app_flash_size"], 0x10000)
        self.assertEqual(prof["physical_flash_size"], 0x80000)
        # The upstream Qt selector must accept the 64KiB bootloader for F103.
        req = {
            "controller": "STM32", "MCU": "STM32F103",
            "Bootloader": "64KiB bootloader", "Clock": "8 MHz crystal",
            "Interface": "Serial (on USART1 PA10/PA9)", "extraOptions": False,
            "GPIO_pins": "", "USB_vendor_ID": "0x1d50",
            "USB_device_ID": "0x614e", "USB_serial_number": "12345",
            "usbSerialNumberChip": False,
        }
        detail = qt_compat.adapt_qt_request_detail(req)
        self.assertEqual(detail["bootloader"]["symbol"],
                         "CONFIG_STM32_FLASH_START_10000")
        self.assertEqual(detail["model"], "STM32F103")
        data_dir = REPO / "artifacts/phase3j"
        manifest = json.loads((data_dir / "bootguide-compat-manifest.json").read_text("utf-8"))
        for mid in ("32", "35"):
            row = manifest["catalog_models"][mid]
            self.assertTrue(row["builder_supported"])
            self.assertEqual(row["builder_status"], "restored_offline_conditional")
            self.assertEqual(row["compatibility"], "ready")
        # Only the GD32F303/no-vendor-module model remains unsupported.
        self.assertEqual(manifest["blocked_models"]["20"]["compatibility"], "unsupported")
        self.assertNotIn("32", manifest["blocked_models"])
        self.assertNotIn("35", manifest["blocked_models"])


@unittest.skipUnless(os.environ.get("SONICPAD_KLIPPER_DIR"), "real Klipper source not configured")
class RealKlipperCatalogTests(unittest.TestCase):
    """Optional strong check: run pinned Klipper loader over all adapted catalog presets."""

    def test_all_49_ready_and_migrated_catalog_configs_load_with_real_klipper(self):
        tmp = tempfile.TemporaryDirectory(prefix="bg-klipper-")
        self.addCleanup(tmp.cleanup)
        work = extract_stock(Path(tmp.name) / "config")
        manifest = compat.load_manifest(MANIFEST_PATH)
        validator = HERE / "phase3j_klipper_config_check.py"
        py = os.environ.get("SONICPAD_KLIPPER_PYTHON", sys.executable)
        env = os.environ.copy()
        klipper_dir = os.environ["SONICPAD_KLIPPER_DIR"]
        if os.environ.get("SONICPAD_KLIPPER_PYTHONPATH"):
            env["PYTHONPATH"] = os.environ["SONICPAD_KLIPPER_PYTHONPATH"]
        checked = 0
        for mid, row in sorted(manifest["catalog_models"].items()):
            if row["compatibility"] not in ("ready", "migrated"):
                continue
            name = row["preset"]
            text = (self._stock_dir(work) / name).read_text(encoding="utf-8", errors="replace")
            adapted, _ = compat.apply_migrations(text, manifest["presets"][name])
            target = self._stock_dir(work) / ("_adapted_" + name)
            target.write_text(adapted, encoding="utf-8")
            p = subprocess.run(
                [py, str(validator), str(target), "--klipper-dir", klipper_dir],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45, text=True)
            line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT_JSON=")), None)
            self.assertIsNotNone(line, (name, p.stderr[-500:]))
            res = json.loads(line[len("RESULT_JSON="):])
            self.assertTrue(res.get("ok"), (name, res.get("error")))
            self.assertEqual(res.get("warnings") or [], [], name)
            checked += 1
        self.assertEqual(checked, 49)

    @staticmethod
    def _stock_dir(work):
        return work


if __name__ == "__main__":
    unittest.main()
