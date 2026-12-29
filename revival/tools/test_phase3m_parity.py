#!/usr/bin/env python3
"""Offline regression tests for Phase 3M parity restorations (no device)."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
RC7_KLIPPY = Path("/root/phase3h-rc7-build/lab/releases/rc7/klipper/klippy")

sys.path.insert(0, str(HERE))
import phase3m_klipper_compat as compat  # noqa: E402
import phase3m_compat_hotfix as hotfix  # noqa: E402
import phase3k_multiprinter as mp  # noqa: E402
import phase3h_rc6_hotfixes as rc6_hotfixes  # noqa: E402
import phase3h_overlay_migration as overlay  # noqa: E402


def load_real(filename, name):
    spec = importlib.util.spec_from_file_location(
        name, str(RC7_KLIPPY / "extras" / filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeGCode:
    Coord = list

    class Error(Exception):
        pass

    error = Error

    def __init__(self):
        self.commands = {}
        self.scripts = []
        self.responses = []
        self.mutex = mock.Mock()
        self.mutex.test.return_value = False

    def register_command(self, name, func, when_not_ready=False, desc=None):
        self.commands[name] = func

    def get_mutex(self):
        return self.mutex

    def run_script(self, script):
        self.scripts.append(script)

    def run_script_from_command(self, script):
        self.scripts.append(script)

    def respond_raw(self, message):
        self.responses.append(message)

    def respond_info(self, message):
        self.responses.append(message)


class FakeToolhead:
    def __init__(self):
        self.positions = []
        self.position = [0.0, 0.0, 0.0, 0.0]

    def set_position(self, newpos, homing_axes=""):
        self.positions.append((list(newpos), homing_axes))
        self.position = list(newpos)

    def get_position(self):
        return list(self.position)


class FakeConfig:
    def __init__(self, printer, path, kinematics="cartesian"):
        self.printer = printer
        self.path = str(path)
        self.kinematics = kinematics

    def get_printer(self):
        return self.printer

    def get(self, key, default=None):
        if key == "path":
            return self.path
        return default

    def getsection(self, name):
        if name == "printer":
            return {"kinematics": self.kinematics}
        return {}


class FakePrinter:
    def __init__(self, gcode, objects, config_path):
        self.gcode = gcode
        self.objects = objects
        self.config_path = str(config_path)
        self.events = []

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def load_object(self, config, name):
        return self.objects[name]

    def register_event_handler(self, name, callback):
        self.events.append(name)

    def get_start_args(self):
        return {"config_file": self.config_path}

    def send_event(self, name, *args):
        self.events.append((name, args))

    def get_reactor(self):
        return self.objects.get("reactor")


class FakeReactor:
    NEVER = 1e30
    NOW = 0.0

    def monotonic(self):
        return 0.0

    def pause(self, when):
        return None

    def register_timer(self, callback, when):
        return object()

    def unregister_timer(self, timer):
        return None


class FakePrintStats:
    def __init__(self):
        self.calls = []

    def set_current_file(self, filename):
        self.calls.append(("set_current_file", filename))

    def note_start(self):
        self.calls.append(("note_start",))

    def note_pause(self):
        self.calls.append(("note_pause",))

    def note_complete(self):
        self.calls.append(("note_complete",))

    def note_error(self, message):
        self.calls.append(("note_error", message))

    def note_cancel(self):
        self.calls.append(("note_cancel",))

    def reset(self):
        self.calls.append(("reset",))


class FakeTemplate:
    def render(self):
        return ""


class FakeGCodeMacro:
    def load_template(self, config, name, default=""):
        return FakeTemplate()


class FakeExecutor:
    def submit(self, fn, *args):
        return fn(*args)

    def wrap_obj(self, obj):
        return obj


class FakeAIO:
    def allocate_executor(self, name):
        return FakeExecutor()


class FakeWebhooks:
    def __init__(self):
        self.endpoints = {}

    def register_endpoint(self, name, callback):
        self.endpoints[name] = callback


class FakeMcu:
    class _Serial:
        class serial_dev:
            port = "/dev/serial/by-id/usb_serial_2"

        serial_dev = serial_dev()

    _serial = _Serial()


class FakeHeater:
    max_temp = 300.0


def build_gcode_move(kinematics="cartesian"):
    mod = load_real("gcode_move.py", "phase3m_real_gcode_move")
    compat.patch_gcode_move(mod)
    gcode = FakeGCode()
    toolhead = FakeToolhead()
    printer = FakePrinter(gcode, {}, __file__)

    class Config:
        def get_printer(self):
            return printer

        def getsection(self, name):
            return {"kinematics": kinematics} if name == "printer" else {}

    printer.objects["gcode"] = gcode
    printer.objects["toolhead"] = toolhead
    cfg = Config()
    gm = mod.GCodeMove(cfg)
    gm.move_with_transform = lambda pos, speed: (
        gm.__dict__.setdefault("_moves", []).append((list(pos), speed)))
    gm.position_with_transform = lambda: list(gm.last_position)
    gm.is_printer_ready = True
    return mod, gm, gcode, toolhead, printer


class TouchStatusTests(unittest.TestCase):
    def test_saved_bltouch_z_offset_enables_touch_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "printer.cfg"
            cfg.write_text(
                "# !Ender-3 S1 Plus\n"
                "[mcu]\nserial: /dev/serial/by-id/usb_serial_2\n"
                "[bltouch]\n#z_offset: 0\n"
                "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
                "#*# [bltouch]\n"
                "#*# z_offset = 2.100\n"
                "#*# [extruder]\n#*# rotation_distance = 33.5\n",
                encoding="utf-8")
            info = mp.read_config_info(cfg)
        self.assertEqual(info["model"], "Ender-3 S1 Plus")
        self.assertEqual(info["serial"], "/dev/serial/by-id/usb_serial_2")
        self.assertAlmostEqual(info["bltouch_z_offset"], 2.100)

    def test_active_bltouch_offset_and_plain_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "printer.cfg"
            cfg.write_text(
                "# !Custom\n[mcu]\nserial: /dev/serial/by-id/usb_serial_1\n"
                "[bltouch]\nz_offset: 1.25\n#z_offset: 99\n",
                encoding="utf-8")
            info = mp.read_config_info(cfg)
        self.assertAlmostEqual(info["bltouch_z_offset"], 1.25)


class HealthSemanticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "phase3m_health_asset",
            str(HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"))
        cls.hs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.hs)

    def _safety(self, message="mcu 'mcu': Unable to connect", state="idle",
                unknown=False, busy=False):
        return {
            "slots": [{
                "slot": 2, "configured": True, "service_enabled": True,
                "uds": "/tmp/klippy_uds2",
                "moonraker_cfg": "/mnt/UDISK/printer_config2/moonraker.conf",
                "printer_cfg": "/mnt/UDISK/printer_config2/printer.cfg",
                "probe": {"reachable": True, "klippy_connected": True,
                          "klippy_state": "error", "klipper_state": "error",
                          "klipper_state_message": message,
                          "print_state": "standby",
                          "print_stats_present": True},
                "state": state,
            }],
            "configured_slots": [2], "unused_slots": [1, 3, 4],
            "busy_slots": [2] if busy else [],
            "unknown_slots": [2] if unknown else [],
            "failed_slots": [],
        }

    def _check(self, safety, link_present=False):
        real_exists = os.path.exists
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
                    mock.patch.object(self.hs.ps, "inspect_all", return_value=safety), \
                    mock.patch.object(self.hs, "service_fresh_count", return_value=1), \
                    mock.patch.object(self.hs.os.path, "exists",
                                      side_effect=lambda p: (link_present if "usb_serial_2" in str(p)
                                                             else real_exists(p))):
                return self.hs.check_services(root)

    def test_expected_offline_printer_is_not_healthy_but_infrastructure_is_ok(self):
        safety = self._safety()
        healthy, details = self._check(safety, link_present=False)
        self.assertFalse(healthy)
        self.assertEqual(details["expected_offline_slots"], [2])
        self.assertEqual(details["unexpected_klipper_errors"], [])
        self.assertTrue(details["infrastructure_ok"])
        self.assertTrue(self.hs.trial_eligible(details, {"healthy_samples": 0}))

    def test_real_klipper_error_is_unexpected_even_with_link_absent(self):
        safety = self._safety(
            "Include file '/mnt/UDISK/printer_config2/timelapse.cfg' does not exist\nPrinter is halted")
        healthy, details = self._check(safety, link_present=False)
        self.assertFalse(healthy)
        self.assertEqual(details["expected_offline_slots"], [])
        self.assertEqual(details["unexpected_klipper_errors"], [2])
        self.assertFalse(details["infrastructure_ok"])
        self.assertFalse(self.hs.trial_eligible(details, {}))

    def test_mcu_unable_to_connect_with_link_present_is_unexpected(self):
        safety = self._safety()
        healthy, details = self._check(safety, link_present=True)
        self.assertFalse(healthy)
        self.assertEqual(details["expected_offline_slots"], [])
        self.assertEqual(details["unexpected_klipper_errors"], [2])
        self.assertFalse(details["infrastructure_ok"])

    def test_busy_or_unknown_blocks_trial_even_if_infrastructure_ok(self):
        safety = self._safety()
        safety["busy_slots"] = [2]
        healthy, details = self._check(safety)
        self.assertFalse(details["infrastructure_ok"])
        self.assertFalse(self.hs.trial_eligible(details, {}))
        self.assertFalse(self.hs.trial_eligible({"infrastructure_ok": True},
                                                {"rollback_requested": True}))

    def test_attempt_rollback_defers_only_expected_offline(self):
        safety = self._safety()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sonicpad"
            (root / "releases/rc7").mkdir(parents=True)
            (root / "current").symlink_to("releases/rc7")
            called = {"rollback": 0}
            with mock.patch.object(self.hs.ps, "inspect_all", return_value=safety), \
                    mock.patch.object(self.hs.rel, "rollback_trial",
                                      side_effect=lambda *a, **k: called.update(rollback=called["rollback"] + 1)) as rb:
                outcome, _ = self.hs.attempt_rollback(root, {"current": "rc7"},
                                                      restart_script="/bin/true")
            self.assertEqual(outcome, "deferred_expected_offline")
            self.assertEqual(called["rollback"], 0)
            # A failed release verification must still roll back.
            restart = Path(tmp) / "restart.sh"
            restart.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            with mock.patch.object(self.hs.ps, "inspect_all", return_value=safety), \
                    mock.patch.object(self.hs.rel, "rollback_trial",
                                      side_effect=lambda *a, **k: called.update(rollback=called["rollback"] + 1)), \
                    mock.patch.object(self.hs.sc, "operation_lock") as lock:
                lock.return_value.__enter__.return_value = None
                lock.return_value.__exit__.return_value = False
                outcome2, _ = self.hs.attempt_rollback(
                    root, {"current": "rc7"}, restart_script=str(restart),
                    allow_expected_offline=False)
            self.assertEqual(outcome2, "rolled_back")
            self.assertEqual(called["rollback"], 1)

    def test_main_commits_trial_with_expected_offline_printer(self):
        details = {
            "current": "rc7", "errors": ["slot 2: Klipper not ready: mcu 'mcu': Unable to connect"],
            "klipper_errors": ["slot 2: Klipper not ready: mcu 'mcu': Unable to connect"],
            "expected_offline_slots": [2], "unexpected_klipper_errors": [],
            "busy_slots": [], "unknown_slots": [], "failed_slots": [],
            "infrastructure_ok": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sonicpad"
            (root / "releases/rc7").mkdir(parents=True)
            (root / "current").symlink_to("releases/rc7")
            (root / ".phase3-trial").write_text(json.dumps({
                "current": "rc7", "healthy_samples": 0,
                "started_utc": "2026-01-01T00:00:00Z"}), encoding="utf-8")
            calls = {"commit": 0, "rollback": 0}
            with mock.patch.object(self.hs, "check_services", return_value=(False, details)), \
                    mock.patch.object(self.hs.rel, "verify", return_value=None), \
                    mock.patch.object(self.hs.rel, "commit_trial",
                                      side_effect=lambda *a, **k: calls.update(commit=calls["commit"] + 1)), \
                    mock.patch.object(self.hs, "attempt_rollback",
                                      side_effect=lambda *a, **k: (calls.update(rollback=calls["rollback"] + 1) or ("rolled_back", {}))):
                for _ in range(3):
                    rc = self.hs.main(["--root", str(root), "--once",
                                       "--trial-samples", "3", "--trial-timeout", "0",
                                       "--state-file", str(root / "state/health.json")])
                    self.assertEqual(rc, 1)  # healthy remains honestly false
            self.assertEqual(calls["commit"], 1)
            self.assertEqual(calls["rollback"], 0)
            state = json.loads((root / "state/health.json").read_text(encoding="utf-8"))
            self.assertEqual(state["trial_result"], "committed")
            self.assertTrue(state["infrastructure_ok"])


class SourceDriftTests(unittest.TestCase):
    def test_current_adapter_matches_hotfix_pin_and_old_live_hash_is_migratable(self):
        source = HERE / "phase3f_qt_bridge_compat.py"
        self.assertEqual(rc6_hotfixes.sha256_file(source),
                         rc6_hotfixes.ADAPTER_SHA256)
        self.assertEqual(rc6_hotfixes.sha256_file(source),
                         hotfix.sha_file(hotfix.ADAPTER_SOURCE))
        self.assertIn("1538e6a1a90d4279de93c2b4b818304bb7d05b2cfc5ab22ff961bcc36b34c69d",
                      overlay.KNOWN_SHADOWS[hotfix.ADAPTER_REL])
        self.assertNotEqual(rc6_hotfixes.ADAPTER_SHA256,
                            "1538e6a1a90d4279de93c2b4b818304bb7d05b2cfc5ab22ff961bcc36b34c69d")

    def test_build_installer_installs_current_adapter_and_klipper_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "rootfs"
            for rel in hotfix.KLIPPER_INITS:
                p = tree / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("#!/bin/sh\n# fixture\n"
                             "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/klipper:$CURRENT/site/python-can\n",
                             encoding="utf-8")
                p.chmod(0o755)
            # An intentionally stale adapter in the tree must be replaced.
            adapter = tree / hotfix.ADAPTER_REL
            adapter.parent.mkdir(parents=True, exist_ok=True)
            adapter.write_text("# stale live RC7 adapter 1538e6a1\n", encoding="utf-8")
            result = hotfix.install_rootfs(tree)
            self.assertTrue(result["ok"], result)
            self.assertEqual(hotfix.sha_file(adapter),
                             hotfix.sha_file(hotfix.ADAPTER_SOURCE))
            for rel in hotfix.KLIPPER_INITS:
                text = (tree / rel).read_text(encoding="utf-8")
                self.assertEqual(text.count("PYTHONPATH=/usr/lib/sonicpad/klipper_compat:"), 1)
                self.assertIn("$CURRENT/site/guard:$CURRENT/site/klipper:$CURRENT/site/python-can", text)
            # Idempotent build-time install.
            first = (tree / hotfix.KLIPPER_INITS[0]).read_bytes()
            self.assertTrue(hotfix.install_rootfs(tree)["ok"])
            self.assertEqual((tree / hotfix.KLIPPER_INITS[0]).read_bytes(), first)


class KlipperCompatGCodeTests(unittest.TestCase):
    def test_record_save_and_restore_power_loss_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, gm, gcode, toolhead, printer = build_gcode_move()
            fstate = Path(tmp) / "usb_serial_2_print_file_name.save"
            cstate = Path(tmp) / "usb_serial_2_gcode_coordinate.save"
            gm.base_position = [0.0, 0.0, 0.0, 5.0]
            gm.last_position = [10.0, 20.0, 30.0, 4.0]
            gm.homing_position = [0.0, 0.0, 0.0, 0.0]
            gm.absolute_coord = True
            gm.allow_absolute_extrude = True
            gm.speed = 25.0
            gm.extrude_factor = 1.0
            gm.speed_factor = 1.0 / 60.0
            gm.gcode = gcode
            gm.move_with_transform = lambda pos, speed: None
            gm.cmd_CX_SAVE_GCODE_STATE(1234, str(cstate))
            self.assertEqual(len(cstate.read_text(encoding="utf-8").splitlines()), 2)
            saved = compat.read_gcode_coordinate_state(cstate)
            self.assertEqual(saved["file_position"], 1234)
            self.assertAlmostEqual(saved["base_position_e"], 5.0)
            gm.recordPrintFileName(str(fstate), "/root/gcode_files/part.gcode",
                                   fan_state="M106 S255", filament_used=12,
                                   last_print_duration=34)
            data = json.loads(fstate.read_text(encoding="utf-8"))
            self.assertEqual(data["file_path"], "/root/gcode_files/part.gcode")
            self.assertEqual(data["fan_state"], "M106 S255")
            self.assertTrue(data["absolute_coord"])
            # Make saved coordinate filename correspond to the file info.
            xyze = {"X": 12.0, "Y": 14.0, "Z": 0.6, "E": 3.0}
            gm.last_position = [0.0, 0.0, 0.0, 0.0]
            ok = gm.cmd_CX_RESTORE_GCODE_STATE(str(cstate), str(fstate), xyze)
            self.assertTrue(ok)
            self.assertEqual(len(toolhead.positions), 1)
            self.assertEqual(toolhead.positions[0][1], "Z")
            self.assertIn("G28 X0 Y0", gcode.scripts)
            self.assertTrue(any(s.startswith("M221 S") for s in gcode.scripts))
            # Corrupt/injected state must fail closed without eval.
            cstate.write_text("__import__('os').system('false')\n", encoding="utf-8")
            self.assertIsNone(compat.read_gcode_coordinate_state(cstate))
            self.assertFalse(gm.cmd_CX_RESTORE_GCODE_STATE(
                str(cstate), str(fstate), xyze))

    def test_swap_resume_matches_stock_behavior(self):
        mod, gm, gcode, toolhead, printer = build_gcode_move()
        gm.saved_states = {}
        class Gcmd:
            def get(self, name, default=None):
                return default
            def respond_info(self, msg):
                pass
        gm.cmd_SWAP_RESUME(Gcmd())
        self.assertIn("RESUME", gcode.scripts)
        gcode.scripts.clear()
        gm.saved_states = {"M600_state": {"x": 1}}
        gm.cmd_SWAP_RESUME(Gcmd())
        self.assertEqual(gcode.scripts, [])
        self.assertIn("SWAP_RESUME", gcode.commands)


class KlipperCompatPauseTests(unittest.TestCase):
    def _make_pause(self):
        mod = load_real("pause_resume.py", "phase3m_real_pause_resume")
        compat.patch_pause_resume(mod)
        gcode = FakeGCode()
        v_sd = mock.Mock()
        v_sd.is_active.return_value = True
        v_sd.do_pause = mock.Mock()
        v_sd.do_resume = mock.Mock()
        webhooks = FakeWebhooks()
        objects = {"gcode": gcode, "webhooks": webhooks, "virtual_sdcard": v_sd}

        class Config:
            def __init__(self):
                self.printer = None
            def get_printer(self):
                return self.printer
            def getfloat(self, key, default):
                return default

        cfg = Config()
        cfg.printer = FakePrinter(gcode, objects, __file__)
        pr = mod.PauseResume(cfg)
        pr.v_sd = v_sd
        return pr, gcode, v_sd

    def test_m600_registered_and_pause_sequence(self):
        pr, gcode, v_sd = self._make_pause()
        self.assertIn("M600", gcode.commands)
        class Gcmd:
            def get_float(self, name, default):
                return default
            def respond_info(self, msg):
                pass
        pr.cmd_M600(Gcmd())
        self.assertTrue(pr.is_paused)
        v_sd.do_pause.assert_called_once()
        self.assertTrue(any(s.startswith("SAVE_GCODE_STATE NAME=M600_state") for s in gcode.scripts))
        self.assertTrue(any("G1 E-5 F4000" in s for s in gcode.scripts))
        # A normal RESUME marks the next VirtualSD start as manual (not power-loss).
        v_sd._phase3m_manual_resume = False
        pr.is_paused = True
        pr.sd_paused = True
        class Rcmd:
            def get_float(self, name, default):
                return default
        pr.cmd_RESUME(Rcmd())
        self.assertTrue(v_sd._phase3m_manual_resume)
        v_sd.do_resume.assert_called()


@unittest.skipUnless(RC7_KLIPPY.is_dir(), "pinned RC7 Klipper source not available")
class KlipperCompatVirtualSDTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.udisk = self.root / "UDISK"
        self.upload = self.udisk / ".crealityprint" / "upload"
        self.upload.mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {"SONICPAD_UDISK": str(self.udisk)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.gcode_file = self.upload / "part.gcode"
        self.gcode_file.write_text(
            "M140 S60\nM104 S200\nG90\nG28\n"
            "G1 X10 Y20 Z1 E1 F1200\nG1 X30 Y40 Z2 E2 F1200\n",
            encoding="utf-8")
        self.cfg_file = self.root / "printer.cfg"
        self.cfg_file.write_text("# !Ender-3 S1 Plus\n", encoding="utf-8")
        self.gm_mod, self.gm, self.gcode, self.toolhead, printer = build_gcode_move()
        printer.objects.update({
            "gcode_move": self.gm, "toolhead": self.toolhead,
            "mcu": FakeMcu(), "print_stats": FakePrintStats(),
            "gcode_macro": FakeGCodeMacro(), "aio_executor": FakeAIO(),
            "reactor": FakeReactor(),
            "heaters": mock.Mock(heaters={"heater_bed": FakeHeater(),
                                          "extruder": FakeHeater()}),
        })
        self.gm.gcode = self.gcode
        self.gm.printer = printer
        self.gm.move_with_transform = lambda pos, speed: None
        self.vmod = load_real("virtual_sdcard.py", "phase3m_real_virtual_sdcard")
        compat.patch_virtual_sdcard(self.vmod)
        cfg = FakeConfig(printer, self.upload)
        self.vsd = self.vmod.VirtualSD(cfg)
        self.vsd.current_file = io.open(str(self.gcode_file), "r", encoding="utf-8",
                                        newline="")
        self.vsd.file_size = self.gcode_file.stat().st_size
        self.vsd.file_position = 0

    def tearDown(self):
        try:
            if getattr(self.vsd, "current_file", None):
                self.vsd.current_file.close()
        except Exception:
            pass

    def _write_resume_files(self, pos, base_e=5.0, name="part.gcode",
                            switch=True):
        (self.udisk / ".crealityprint" / "print_switch.txt").write_text(
            json.dumps({"switch": switch}), encoding="utf-8")
        compat.write_gcode_coordinate_state(
            self.udisk / "usb_serial_2_gcode_coordinate.save", pos, base_e)
        compat.write_print_file_state(
            self.udisk / "usb_serial_2_print_file_name.save", {
                "file_path": "/root/gcode_files/" + name,
                "absolute_coord": True, "absolute_extrude": True,
                "speed_factor": 1.0 / 60.0, "extrude_factor": 1.0,
                "fan_state": "M106 S255", "filament_used": 12,
                "last_print_duration": 34,
            })

    def test_valid_saved_state_resumes_at_position_with_preheat_and_state_restore(self):
        pos = self.gcode_file.read_bytes().index(b"G1 X30")
        self._write_resume_files(pos)
        compat._prepare_resume(self.vsd)
        self.assertEqual(self.vsd.file_position, pos)
        self.assertTrue(any(s == "M140 S60" for s in self.gcode.scripts))
        self.assertTrue(any(s == "M109 S200" for s in self.gcode.scripts))
        self.assertIn("G28 X0 Y0", self.gcode.scripts)
        self.assertTrue(any(s.startswith("M221 S") for s in self.gcode.scripts))

    def test_mismatched_file_or_disabled_switch_does_not_resume(self):
        pos = self.gcode_file.stat().st_size
        self._write_resume_files(pos, name="other.gcode")
        compat._prepare_resume(self.vsd)
        self.assertEqual(self.vsd.file_position, 0)
        self.assertFalse((self.udisk / "usb_serial_2_gcode_coordinate.save").exists())
        # Disabled switch leaves files alone and never moves position.
        self._write_resume_files(pos, switch=False)
        compat._prepare_resume(self.vsd)
        self.assertEqual(self.vsd.file_position, 0)
        self.assertTrue((self.udisk / "usb_serial_2_gcode_coordinate.save").exists())

    def test_out_of_range_position_fails_closed_and_manual_resume_skips(self):
        self._write_resume_files(self.gcode_file.stat().st_size + 100)
        compat._prepare_resume(self.vsd)
        self.assertEqual(self.vsd.file_position, 0)
        self.assertFalse((self.udisk / "usb_serial_2_gcode_coordinate.save").exists())
        pos = self.gcode_file.stat().st_size
        self._write_resume_files(pos)
        self.vsd._phase3m_manual_resume = True
        compat._prepare_resume(self.vsd)
        self.assertEqual(self.vsd.file_position, 0)
        self.assertTrue((self.udisk / "usb_serial_2_gcode_coordinate.save").exists())

    def test_saver_writes_stock_compatible_files_and_cancel_clears(self):
        self._write_resume_files(1)
        self.vsd.work_timer = object()
        self.vsd.file_position = self.gcode_file.stat().st_size - 10
        compat._save_once(self.vsd)
        coord = compat.read_gcode_coordinate_state(
            self.udisk / "usb_serial_2_gcode_coordinate.save")
        fstate = compat.read_print_file_state(
            self.udisk / "usb_serial_2_print_file_name.save")
        self.assertEqual(coord["file_position"], self.vsd.file_position)
        self.assertEqual(fstate["file_path"], "/root/gcode_files/part.gcode")
        self.assertEqual(fstate["fan_state"], "M106 S255")
        self.vsd.work_timer = None
        self.vsd.do_cancel()
        self.assertFalse((self.udisk / "usb_serial_2_gcode_coordinate.save").exists())
        self.assertFalse((self.udisk / "usb_serial_2_print_file_name.save").exists())

    def test_work_handler_normal_completion_keeps_upstream_flow(self):
        # No resume files and print switch disabled: normal fresh print runs
        # through the upstream work_handler and clears any stale resume state.
        self.vsd.work_timer = object()
        self.vsd.work_handler(0.0)
        self.assertIsNone(self.vsd.work_timer)
        self.assertIsNone(self.vsd.current_file)
        self.assertIn(("note_complete",), self.vsd.print_stats.calls)
        self.assertIn("G28", self.gcode.scripts)
        self.assertFalse((self.udisk / "usb_serial_2_gcode_coordinate.save").exists())


@unittest.skipUnless(RC7_KLIPPY.is_dir(), "pinned RC7 Klipper source not available")
class SitecustomizeLoadingTests(unittest.TestCase):
    def test_loader_patches_real_rc7_extras_at_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            shutil.copy2(str(HERE / "phase3m_klipper_compat.py"),
                         str(d / "phase3m_klipper_compat.py"))
            shutil.copy2(str(HERE / "phase3m_klipper_sitecustomize.py"),
                         str(d / "sitecustomize.py"))
            env = dict(os.environ)
            env["PYTHONPATH"] = str(d) + os.pathsep + str(RC7_KLIPPY)
            env["SONICPAD_UDISK"] = str(d / "UDISK")
            code = (
                "import extras.gcode_move as g, extras.pause_resume as p, extras.virtual_sdcard as v\n"
                "print('PATCHED', hasattr(g.GCodeMove, 'cmd_SWAP_RESUME'), "
                "hasattr(p.PauseResume, 'cmd_M600'), hasattr(v.VirtualSD, '_phase3m_patched'))\n"
            )
            p = subprocess.run([sys.executable, "-c", code], env=env,
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("PATCHED True True True", p.stdout)


if __name__ == "__main__":
    unittest.main()
