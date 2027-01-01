#!/usr/bin/env python3
"""Phase 3M.1 safety/integration regression tests using pinned RC7 modules.

Hardware effects (motion, heaters, MCU clock) are controlled fakes; the
GCodeMove, PauseResume, VirtualSD and PrintStats classes are the real pinned
Klipper v0.14.0 sources loaded from the RC7 release tree.
"""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
RC7_KLIPPY = Path("/root/phase3h-rc7-build/lab/releases/rc7/klipper/klippy")
STOCK = Path("/root/phase2/official-1.0.6.54.20")
sys.path.insert(0, str(HERE))
import phase3m_klipper_compat as compat  # noqa: E402
import phase3m_compat_hotfix as hotfix  # noqa: E402
import phase3h_rc6_hotfixes as rc6_hotfixes  # noqa: E402
import phase3h_overlay_migration as overlay  # noqa: E402


def load_real(filename, name):
    spec = importlib.util.spec_from_file_location(
        name, str(RC7_KLIPPY / "extras" / filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeError(Exception):
    pass


class FakeConfigError(Exception):
    pass


class FakeGcmd:
    error = FakeError

    def __init__(self, params, line=""):
        self.params = dict(params)
        self.line = line
        self.responses = []

    def get(self, name, default=None):
        return self.params.get(name, default)

    def get_float(self, name, default=None, minval=None, maxval=None,
                  above=None, below=None):
        if name not in self.params:
            if default is None:
                return None
            raw = default
        else:
            raw = self.params.get(name)
        val = float(raw)
        if minval is not None and val < minval:
            raise FakeError("below min")
        if maxval is not None and val > maxval:
            raise FakeError("above max")
        if above is not None and val <= above:
            raise FakeError("not above")
        if below is not None and val >= below:
            raise FakeError("not below")
        return val

    def get_int(self, name, default=None, minval=None, maxval=None):
        if name not in self.params:
            if default is None:
                return None
            raw = default
        else:
            raw = self.params.get(name)
        val = int(raw)
        if minval is not None and val < minval:
            raise FakeError("below min")
        if maxval is not None and val > maxval:
            raise FakeError("above max")
        return val

    def get_command_parameters(self):
        return self.params

    def get_commandline(self):
        return self.line

    def respond_info(self, msg):
        self.responses.append(msg)

    def respond_raw(self, msg):
        self.responses.append(msg)


class Coord(tuple):
    __slots__ = ()
    def __new__(cls, t):
        if len(t) < 4:
            t = tuple(t) + (0,) * (4 - len(t))
        return tuple.__new__(cls, t)
    x = property(lambda self: self[0])
    y = property(lambda self: self[1])
    z = property(lambda self: self[2])
    e = property(lambda self: self[3])


class FakeReactor:
    NOW = 0.0
    NEVER = 1e30

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def pause(self, when):
        self.t = max(self.t, float(when))
        return self.t

    def register_timer(self, callback, when=NEVER):
        return object()

    def unregister_timer(self, timer):
        return None


class FakeHeater:
    def __init__(self, max_temp=300.0):
        self.min_temp = 0.0
        self.max_temp = max_temp
        self.target_temp = 0.0
        self.temperature = 0.0


class FakeHeaters:
    def __init__(self):
        self.heaters = {"extruder": FakeHeater(), "heater_bed": FakeHeater()}
        self.turn_off_calls = 0

    def turn_off_all_heaters(self):
        self.turn_off_calls += 1
        for h in self.heaters.values():
            h.target_temp = 0.0


class FakeExtruder:
    def __init__(self):
        self.can_extrude = True

    def get_status(self, eventtime):
        return {"can_extrude": self.can_extrude}


class FakeMcu:
    class _Serial:
        class serial_dev:
            port = "/dev/serial/by-id/usb_serial_2"
        serial_dev = serial_dev()
    _serial = _Serial()

    def estimated_print_time(self, eventtime):
        return 0.0


class FakeToolhead:
    def __init__(self):
        self.position = [0.0, 0.0, 0.0, 0.0]
        self.commanded_pos = [0.0, 0.0, 0.0, 0.0]
        self.print_time = 0.0
        self.homed_axes = "xyz"
        self.axis_minimum = [0.0, 0.0, 0.0, 0.0]
        self.axis_maximum = [220.0, 220.0, 250.0, 0.0]
        self.moves = []
        self.extruder = "extruder"

    def move(self, newpos, speed):
        self.position = list(newpos)
        self.commanded_pos = list(newpos)
        self.moves.append((list(newpos), speed))

    def get_position(self):
        return list(self.position)

    def get_status(self, eventtime=0.0):
        return {
            "position": Coord(self.position),
            "homed_axes": self.homed_axes,
            "axis_minimum": Coord(self.axis_minimum),
            "axis_maximum": Coord(self.axis_maximum),
            "extra_axes": {"extruder": 3},
            "extruder": self.extruder,
        }

    def home(self):
        e = self.position[3] if len(self.position) > 3 else 0.0
        self.position = [0.0, 0.0, 0.0, e]
        self.commanded_pos = list(self.position)
        self.homed_axes = "xyz"
        self.print_time = 0.0

    def wait_moves(self):
        self.print_time = 0.0


class HomingState:
    def __init__(self, axes):
        self.axes = axes

    def get_axes(self):
        return self.axes


class FakeWebhooks:
    def __init__(self):
        self.endpoints = {}

    def register_endpoint(self, name, callback):
        self.endpoints[name] = callback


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


class RecordingVSD:
    """Small SD collaborator for PauseResume tests (no blocking reactor wait)."""
    def __init__(self):
        self.active = True
        self.paused = False
        self.cancelled = False
        self.do_pause_calls = 0
        self.do_resume_calls = 0
        self._phase3m_manual_resume = False

    def is_active(self):
        return self.active and not self.cancelled

    def do_pause(self):
        self.do_pause_calls += 1
        self.paused = True

    def do_resume(self):
        self.do_resume_calls += 1
        self.paused = False

    def do_cancel(self):
        self.cancelled = True
        self.paused = False


class FakePrinter:
    def __init__(self, objects, config_path):
        self.objects = objects
        self.config_path = str(config_path)
        self.handlers = {}

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def load_object(self, config, name):
        return self.objects[name]

    def register_event_handler(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def send_event(self, event, *params):
        return [cb(*params) for cb in list(self.handlers.get(event, []))]

    def get_start_args(self):
        return {"config_file": self.config_path}

    def get_reactor(self):
        return self.objects["reactor"]


class FakeGCode:
    Coord = Coord
    error = FakeError

    def __init__(self, toolhead, mcu, heaters, reactor):
        self.toolhead = toolhead
        self.mcu = mcu
        self.heaters = heaters
        self.reactor = reactor
        self.ready_gcode_handlers = {}
        self.gcode_help = {}
        self.scripts = []
        self.responses = []
        self.gm = None
        self.ps = None
        self.vsd = None
        self.fail_on = None
        self.fail_after = None
        self.execute_count = 0
        self.line_hook = None
        self.fan_state = ""
        self.mutex = mock.Mock()
        self.mutex.test.return_value = False

    def register_command(self, cmd, func, when_not_ready=False, desc=None):
        if cmd in self.ready_gcode_handlers:
            raise FakeConfigError("gcode command %s already registered" % cmd)
        self.ready_gcode_handlers[cmd] = func
        if desc is not None:
            self.gcode_help[cmd] = desc
        return func

    def get_mutex(self):
        return self.mutex

    def run_script(self, script):
        for raw in str(script).split("\n"):
            line = raw.split(";", 1)[0].strip()
            if not line or line.startswith("{"):
                continue
            self._execute_line(line)

    def run_script_from_command(self, script):
        return self.run_script(script)

    def respond_raw(self, message):
        self.responses.append(message)

    def respond_info(self, message):
        self.responses.append(message)

    def _execute_line(self, line):
        self.execute_count += 1
        parts = line.split()
        cmd = parts[0].upper()
        if self.fail_on and cmd == self.fail_on and self.fail_after is None:
            raise FakeError("injected failure: " + cmd)
        if self.fail_after is not None and self.execute_count >= self.fail_after:
            raise FakeError("injected failure at command %d" % self.execute_count)
        params = {}
        for tok in parts[1:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                params[k.upper()] = v
            elif tok[:1].isalpha():
                k = tok[0].upper()
                v = tok[1:]
                params[k] = v if v else True
            elif tok.startswith(("-", "+", ".")) or tok[0].isdigit():
                # bare positional token; not used by scripts in these tests
                params["_"] = tok
        self.scripts.append(line)
        gcmd = FakeGcmd(params, line)
        if cmd in self.ready_gcode_handlers:
            try:
                result = self.ready_gcode_handlers[cmd](gcmd)
            except TypeError:
                result = self.ready_gcode_handlers[cmd](gcmd)
            if self.line_hook:
                self.line_hook(cmd, params)
            return result
        gm = self.gm
        if cmd in ("G0", "G1"):
            gm.cmd_G1(gcmd)
        elif cmd == "G28":
            self.toolhead.home()
            gm._handle_homing_home_axes(HomingState([0, 1, 2]))
        elif cmd in ("G90", "G91", "G21", "G20"):
            getattr(gm, "cmd_" + cmd)(gcmd)
        elif cmd in ("M82", "M83", "M221", "G92"):
            getattr(gm, "cmd_" + cmd)(gcmd)
        elif cmd in ("SAVE_GCODE_STATE", "RESTORE_GCODE_STATE"):
            getattr(gm, "cmd_" + cmd)(gcmd)
        elif cmd == "M400":
            self.toolhead.wait_moves()
        elif cmd in ("M140", "M190", "M104", "109".replace("109", "M109")):
            name = "heater_bed" if cmd in ("M140", "M190") else "extruder"
            h = self.heaters.heaters[name]
            target = float(params.get("S", 0))
            if target > h.max_temp:
                raise FakeError("heater target above max")
            h.target_temp = target
            if cmd in ("M190", "M109"):
                h.temperature = target
        elif cmd == "M106":
            self.fan_state = line
        elif cmd == "M107":
            self.fan_state = line
        elif cmd == "TURN_OFF_HEATERS":
            self.heaters.turn_off_all_heaters()
        elif cmd in ("M105", "M117", "M118"):
            pass
        else:
            raise FakeError("unsupported test G-code: " + cmd)
        if self.line_hook:
            self.line_hook(cmd, params)


class FakeConfig:
    def __init__(self, printer, upload, kinematics="cartesian"):
        self.printer = printer
        self.upload = str(upload)
        self.kinematics = kinematics

    def get_printer(self):
        return self.printer

    def get(self, key, default=None):
        return self.upload if key == "path" else default

    def getfloat(self, key, default=0.0):
        return default

    def getsection(self, name):
        if name == "printer":
            return {"kinematics": self.kinematics}
        return {}


class Harness:
    """Real pinned GCodeMove/PauseResume/VirtualSD/PrintStats + controlled I/O."""

    def __init__(self, tmp, gcode_text=None, model="Ender-3 S1 Plus",
                 kinematics="cartesian", serial="usb_serial_2", existing=False):
        self.root = Path(tmp)
        self.udisk = self.root / "UDISK"
        self.upload = self.udisk / ".crealityprint" / "upload"
        self.state = self.udisk / "sonicpad" / "state"
        self.upload.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, exist_ok=True)
        self.config_path = self.root / "printer.cfg"
        self.gcode_path = self.upload / "part.gcode"
        if not existing:
            self.config_path.write_text(
                "# !%s\n[printer]\nkinematics: %s\n[stepper_x]\n"
                "position_min: 0\nposition_max: 220\n[stepper_y]\n"
                "position_min: 0\nposition_max: 220\n[stepper_z]\n"
                "position_min: 0\nposition_max: 250\n[mcu]\n"
                "serial: /dev/serial/by-id/%s\n" % (model, kinematics, serial),
                encoding="utf-8")
            self.gcode_path.write_text(gcode_text or (
                "M140 S60\nM190 S60\nM104 S200\nM109 S200\nG90\nG28\n"
                "G1 X10 Y20 Z1 E1 F1200\nG1 X30 Y40 Z2 E2 F1200\n"
                "G1 X40 Y50 Z3 E3 F1200\n"), encoding="utf-8")
        self.reactor = FakeReactor()
        self.toolhead = FakeToolhead()
        self.mcu = FakeMcu()
        self.heaters = FakeHeaters()
        self.extruder = FakeExtruder()
        self.gcode = FakeGCode(self.toolhead, self.mcu, self.heaters,
                               self.reactor)
        objects = {
            "gcode": self.gcode, "toolhead": self.toolhead, "mcu": self.mcu,
            "heaters": self.heaters, "extruder": self.extruder,
            "reactor": self.reactor, "webhooks": FakeWebhooks(),
            "gcode_macro": FakeGCodeMacro(), "aio_executor": FakeAIO(),
        }
        self.printer = FakePrinter(objects, self.config_path)
        self.gcode.gm = None
        self.gm = None
        self.ps = None
        self.vsd = None
        self.pr = None
        self.modules = {}

    def build(self, switch=True):
        if switch:
            (self.udisk / ".crealityprint" / "print_switch.txt").write_text(
                '{"switch": true}', encoding="utf-8")
        # Load and instantiate the real pinned components.
        gm_mod = load_real("gcode_move.py", "p3m1_gm_%d" % id(self))
        compat.patch_gcode_move(gm_mod)
        cfg = FakeConfig(self.printer, self.upload)
        self.gm = gm_mod.GCodeMove(cfg)
        self.gm.move_with_transform = self.toolhead.move
        self.gm.position_with_transform = self.toolhead.get_position
        self.gm.is_printer_ready = True
        self.gm.last_position = [0.0, 0.0, 0.0, 0.0]
        self.gm.base_position = [0.0, 0.0, 0.0, 0.0]
        self.gm.homing_position = [0.0, 0.0, 0.0, 0.0]
        self.gm.speed = 25.0
        self.gm.speed_factor = 1.0 / 60.0
        self.gm.extrude_factor = 1.0
        self.gm.absolute_coord = True
        self.gm.allow_absolute_extrude = True
        self.gm.saved_states = {}
        self.gcode.gm = self.gm
        self.printer.objects["gcode_move"] = self.gm
        # Real PrintStats.
        ps_mod = load_real("print_stats.py", "p3m1_ps_%d" % id(self))
        self.ps = ps_mod.PrintStats(cfg)
        self.gcode.ps = self.ps
        self.printer.objects["print_stats"] = self.ps
        # Real VirtualSD and PauseResume, patched.
        v_mod = load_real("virtual_sdcard.py", "p3m1_vsd_%d" % id(self))
        compat.patch_virtual_sdcard(v_mod)
        self.vsd = v_mod.VirtualSD(cfg)
        self.gcode.vsd = self.vsd
        self.printer.objects["virtual_sdcard"] = self.vsd
        p_mod = load_real("pause_resume.py", "p3m1_pr_%d" % id(self))
        compat.patch_pause_resume(p_mod)
        self.pr = p_mod.PauseResume(cfg)
        self.pr.v_sd = self.vsd
        self.printer.objects["pause_resume"] = self.pr
        # Simulate klippy:connect (config macros already loaded).
        self.printer.send_event("klippy:connect")
        self.open_file()

    def open_file(self):
        self.vsd.current_file = io.open(str(self.gcode_path), "r",
                                        encoding="utf-8", newline="")
        self.vsd.file_size = self.gcode_path.stat().st_size
        self.vsd.file_position = 0
        self.vsd.work_timer = object()
        self.ps.set_current_file("part.gcode")

    def close(self):
        try:
            if self.vsd.current_file:
                self.vsd.current_file.close()
        except Exception:
            pass

    def write_policy(self, safe_z=50.0, clearance=10.0, model="Ender-3 S1 Plus",
                     kinematics="cartesian"):
        doc = {
            "schema": compat.POLICY_SCHEMA, "enabled": True,
            "models": [{"model": model, "kinematics": kinematics,
                        "safe_z_mm": safe_z, "clearance_mm": clearance,
                        "resume_retract_mm": 0.2,
                        "checkpoint_interval_s": 1.0}],
        }
        p = self.state / compat.POLICY_FILENAME
        p.write_text(json.dumps(doc), encoding="utf-8")
        p.chmod(0o600)

    def prepare_state_before_boundary(self, line_index=5):
        """Run the file's real GCodeMove handling to a complete boundary."""
        lines = self.gcode_path.read_text(encoding="utf-8").splitlines(True)
        for raw in lines[:line_index]:
            self.gcode.run_script(raw.rstrip("\n"))
        self.vsd.file_position = sum(len(x.encode()) for x in lines[:line_index])
        self.vsd._phase3m_completed_lines = line_index
        # Executed queue drained, G-code and toolhead positions agree.
        self.toolhead.print_time = 0.0
        self.gm.last_position = list(self.toolhead.position)
        # Keep homed state and actual limits from the real GCodeMove state.
        self.gm.last_position = [float(x) for x in self.gm.last_position]

    def write_checkpoint(self, line_index=5):
        self.write_policy()
        self.prepare_state_before_boundary(line_index)
        snap = compat._capture_checkpoint(self.vsd, 0.0)
        self.assertIsNotNone(snap)
        return compat._write_checkpoint(self.vsd, snap)

    def assertIsNotNone(self, value):
        if value is None:
            raise AssertionError("expected non-None")

    def reboot(self):
        """Create a fresh printer in the same rootfs/UDISK (power cycle)."""
        other = Harness(self.root, existing=True)
        other.build(switch=False)
        other.open_file()
        return other


def load_health():
    spec = importlib.util.spec_from_file_location(
        "phase3m1_health_asset",
        str(HERE / "phase3_assets/usr/lib/sonicpad/health_supervisor.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(RC7_KLIPPY.is_dir(), "pinned RC7 Klipper source not available")
class CheckpointSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(Path(self.tmp.name) / "UDISK")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.h = Harness(self.tmp.name)
        self.h.build()
        self.addCleanup(self.h.close)

    def test_policy_missing_disables_auto_recovery_and_blocks_stale_artifacts(self):
        # Missing policy: no checkpoint can be captured, and stale stock files
        # make recovery requested -> abort, never a normal fresh start.
        self.assertIsNone(compat._capture_checkpoint(self.h.vsd, 0.0))
        paths = compat.save_paths(self.h.printer)
        paths["coord"].write_text("{\"file_position\": 10}\n", encoding="utf-8")
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertTrue(dec["requested"])
        self.assertFalse(dec["ok"])
        self.assertEqual(dec["stage"], "manifest")
        self.h.vsd.work_timer = object()
        result = self.h.vsd.work_handler(0.0)
        self.assertIsNone(self.h.vsd.work_timer)
        self.assertEqual(self.h.ps.state, "error")
        self.assertIn("POWER_LOSS_RECOVERY_ABORTED", self.h.ps.error_message)
        self.assertEqual(self.h.gcode.execute_count, 0)
        self.assertEqual(self.h.heaters.turn_off_calls, 1)
        self.assertFalse(paths["coord"].exists())
        self.assertTrue(list((self.h.state / "power-loss-recovery-failures").iterdir()))

    def test_valid_checkpoint_requires_drained_executed_state_and_policy(self):
        self.h.write_policy()
        self.h.prepare_state_before_boundary(5)
        # Queue not drained -> no checkpoint.
        self.h.toolhead.print_time = 1.0
        with self.assertRaises(compat.CheckpointDeferred):
            compat._capture_checkpoint(self.h.vsd, 0.0)
        self.h.toolhead.print_time = 0.0
        # G-code state differs from toolhead -> no checkpoint.
        self.h.gm.last_position = [99.0, 99.0, 99.0, 0.0]
        with self.assertRaises(compat.CheckpointDeferred):
            compat._capture_checkpoint(self.h.vsd, 0.0)
        self.h.gm.last_position = list(self.h.toolhead.position)
        manifest = self.h.write_checkpoint(5)
        self.assertEqual(manifest["schema"], compat.CHECKPOINT_SCHEMA)
        self.assertEqual(len(manifest["file"]["sha256"]), 64)
        self.assertFalse((self.h.state / "power-loss-recovery-failures").exists())
        # The full-file hash is cached while the print file stat is unchanged,
        # so normal checkpointing does not re-read a large file every interval.
        with mock.patch.object(compat, "_file_hash", wraps=compat._file_hash) as hashed:
            again = compat._capture_checkpoint(self.h.vsd, 0.0)
            self.assertIsNotNone(again)
            self.assertEqual(again["file"]["sha256"], manifest["file"]["sha256"])
            self.assertEqual(hashed.call_count, 0)
        # All four checkpoint files exist (manifest + pair + no other active).
        paths = compat.save_paths(self.h.printer)
        self.assertTrue(paths["coord"].is_file())
        self.assertTrue(paths["file"].is_file())
        self.assertTrue(paths["manifest"].is_file())

    def test_torn_legacy_cross_slot_config_file_and_policy_rejected(self):
        self.h.write_checkpoint(5)
        paths = compat.save_paths(self.h.printer)
        manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
        valid = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertTrue(valid["ok"], valid)
        # Torn pair (manifest hash mismatch).
        original = paths["file"].read_bytes()
        paths["file"].write_bytes(original + b" ")
        self.assertEqual(compat._validate_checkpoint(self.h.vsd, 0.0)["stage"], "integrity")
        paths["file"].write_bytes(original)
        # Legacy/no manifest.
        paths["manifest"].unlink()
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertFalse(dec["ok"])
        self.assertEqual(dec["stage"], "manifest")
        # Restore manifest, test cross-slot.
        paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
        bad = dict(manifest); bad["slot"] = 3
        paths["manifest"].write_text(json.dumps(bad), encoding="utf-8")
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "slot")
        paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
        # File content changed.
        self.h.gcode_path.write_text(
            self.h.gcode_path.read_text(encoding="utf-8").replace("X40", "X41"),
            encoding="utf-8")
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "file-identity")
        # Restore original content is now a new inode identity; regenerate for
        # the remaining checks.
        self.h.gcode_path.write_text(
            self.h.gcode_path.read_text(encoding="utf-8").replace("X41", "X40"),
            encoding="utf-8")
        self.h.open_file()
        self.h.write_checkpoint(5)
        paths = compat.save_paths(self.h.printer)
        manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
        # Config model change.
        cfg_orig = self.h.config_path.read_text(encoding="utf-8")
        self.h.config_path.write_text(cfg_orig.replace("# !Ender-3 S1 Plus", "# !Other"), encoding="utf-8")
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "config")
        self.h.config_path.write_text(cfg_orig, encoding="utf-8")
        # Policy changed.
        self.h.write_policy(safe_z=80.0)
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "policy")
        self.h.write_policy()
        # Safe Z insufficient for the current checkpoint Z (saved Z=2,
        # clearance 10, safe_z 5) is refused already at capture.
        self.h.write_policy(safe_z=5.0, clearance=10.0)
        with self.assertRaises(compat.RecoveryError):
            compat._capture_checkpoint(self.h.vsd, 0.0)
        self.h.write_policy()

    def test_power_loss_during_checkpoint_write_leaves_rejectable_state(self):
        self.h.write_policy()
        self.h.prepare_state_before_boundary(5)
        snap = compat._capture_checkpoint(self.h.vsd, 0.0)
        paths = compat.save_paths(self.h.printer)
        real_replace = os.replace
        calls = {"n": 0}
        def failing_replace(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:  # replaced coordinate, fail before file
                raise OSError("simulated power loss during checkpoint")
            return real_replace(src, dst)
        with mock.patch.object(compat.os, "replace", side_effect=failing_replace):
            with self.assertRaises(OSError):
                compat._write_checkpoint(self.h.vsd, snap)
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertFalse(dec["ok"])
        # No auto-start / no G-code on a rejected torn checkpoint.
        self.h.vsd.work_timer = object()
        self.h.gcode.execute_count = 0
        self.h.vsd.work_handler(0.0)
        self.assertEqual(self.h.gcode.execute_count, 0)
        self.assertEqual(self.h.ps.state, "error")

    def test_unsupported_kinematics_transform_heaters_and_limits_reject(self):
        self.h.write_checkpoint(5)
        paths = compat.save_paths(self.h.printer)
        manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
        # Unknown heater (remove extruder) at validation.
        saved_ext = self.h.heaters.heaters.pop("extruder")
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "heaters")
        self.h.heaters.heaters["extruder"] = saved_ext
        # Active bed mesh transform is unqualified.
        class BedMesh:
            z_mesh = object()
        self.h.gm.move_transform = BedMesh()
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "transform")
        self.h.gm.move_transform = None
        # Delta config identity is not qualified (config hash mismatch caught
        # first; also policy selection rejects).  Check direct policy select.
        ident = dict(self.h._printer_identity_for_test() if False else {})
        # Unsupported kinematics explicitly rejected by policy selection.
        with self.assertRaises(compat.RecoveryError):
            compat._select_policy({"models": [{"model": "Ender-3 S1 Plus",
                                               "kinematics": "delta",
                                               "safe_z_mm": 50, "clearance_mm": 10}]},
                                  {"model": "Ender-3 S1 Plus", "kinematics": "delta"})
        # Axis limit mismatch.
        self.h.toolhead.axis_maximum = [200.0, 200.0, 250.0, 0.0]
        dec = compat._validate_checkpoint(self.h.vsd, 0.0)
        self.assertEqual(dec["stage"], "geometry")


@unittest.skipUnless(RC7_KLIPPY.is_dir(), "pinned RC7 Klipper source not available")
class LaserAndPauseCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(Path(self.tmp.name) / "UDISK")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.h = Harness(self.tmp.name)
        self.h.build()
        self.addCleanup(self.h.close)

    def test_laser_config_rejected(self):
        cfg = self.h.config_path.read_text(encoding="utf-8")
        self.h.config_path.write_text(
            cfg.replace("# !Ender-3 S1 Plus", "# !Ender-3 Laser"), encoding="utf-8")
        self.h.write_policy(model="Ender-3 Laser")
        self.h.prepare_state_before_boundary(5)
        with self.assertRaises(compat.RecoveryError):
            compat._capture_checkpoint(self.h.vsd, 0.0)

    def test_pause_invalidates_active_checkpoint(self):
        self.h.write_checkpoint(5)
        paths = compat.save_paths(self.h.printer)
        self.assertTrue(paths["manifest"].exists())
        self.h.pr.v_sd = RecordingVSD()
        self.h.pr.cmd_PAUSE(FakeGcmd({}))
        self.assertFalse(paths["manifest"].exists())
        self.assertFalse(paths["coord"].exists())
        self.assertFalse(paths["file"].exists())


@unittest.skipUnless(RC7_KLIPPY.is_dir(), "pinned RC7 Klipper source not available")
class RecoveryTransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(Path(self.tmp.name) / "UDISK")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.h = Harness(self.tmp.name)
        self.h.build()
        self.addCleanup(self.h.close)
        self.h.write_checkpoint(8)
        self.expected_pos = self.h.vsd.file_position

    def _reboot(self):
        other = self.h.reboot()
        self.addCleanup(other.close)
        return other

    def test_valid_recovery_uses_real_g28_then_continues_once(self):
        h = self._reboot()
        # Fresh boot state: unhomed, old position, no heater targets.
        h.toolhead.homed_axes = ""
        h.toolhead.position = [0.0, 0.0, 0.0, 0.0]
        h.heaters.heaters["extruder"].target_temp = 0
        h.heaters.heaters["heater_bed"].target_temp = 0
        h.gm.last_position = [0.0, 0.0, 0.0, 0.0]
        h.vsd.work_timer = object()
        h.vsd.work_handler(0.0)
        self.assertIsNone(h.vsd.work_timer)
        # Real homing occurred; safe Z clearance and final checkpoint position
        # were requested; the file's first 5 lines were not re-executed.
        self.assertIn("G28", h.gcode.scripts)
        self.assertIn("G0 Z50.000 F600", h.gcode.scripts)
        self.assertIn("G0 X30.000 Y40.000 F6000", h.gcode.scripts)
        self.assertIn("G0 Z2.000 F600", h.gcode.scripts)
        self.assertIn("M190 S60", h.gcode.scripts)
        self.assertIn("M109 S200", h.gcode.scripts)
        # Only the remaining "G1 X40" line should execute after recovery.
        self.assertEqual(sum(1 for s in h.gcode.scripts if s.startswith("G1 X40")), 1)
        self.assertEqual(sum(1 for s in h.gcode.scripts if s.startswith("G1 X30")), 0)
        self.assertEqual(h.ps.state, "complete")
        # No active checkpoint remains after completion.
        paths = compat.save_paths(h.printer)
        self.assertFalse(paths["manifest"].exists())

    def test_fault_at_every_recovery_stage_aborts_without_file_gcode(self):
        for fail_on in ("M190 S60", "M109 S200", "G28", "G0 Z50.000 F600",
                        "G0 X30.000 Y40.000 F6000", "G0 Z2.000 F600"):
            with self.subTest(fail_on=fail_on):
                # Rebuild a fresh checkpoint for each subtest.
                if (compat.save_paths(self.h.printer)["manifest"]).exists() is False:
                    self.h.open_file()
                    self.h.write_checkpoint(8)
                h = self._reboot()
                h.toolhead.homed_axes = ""
                h.toolhead.position = [0.0, 0.0, 0.0, 0.0]
                h.gm.last_position = [0.0, 0.0, 0.0, 0.0]
                h.gcode.fail_on = fail_on.split()[0]
                # For M190/M109 commands, fail_on check is command token only;
                # set fail_on command names and remove after.
                if fail_on.startswith("M190"):
                    h.gcode.fail_on = "M190"
                elif fail_on.startswith("M109"):
                    h.gcode.fail_on = "M109"
                elif fail_on.startswith("G0 Z50"):
                    h.gcode.fail_on = "G0"
                    self._configure_g0_failure(h, "Z50")
                elif fail_on.startswith("G0 X30"):
                    h.gcode.fail_on = "G0"
                    self._configure_g0_failure(h, "X30")
                elif fail_on.startswith("G0 Z2"):
                    h.gcode.fail_on = "G0"
                    self._configure_g0_failure(h, "Z2")
                h.vsd.work_timer = object()
                h.vsd.work_handler(0.0)
                self.assertIsNone(h.vsd.work_timer)
                self.assertTrue(h.vsd._phase3m_recovery_failed)
                self.assertEqual(h.ps.state, "error")
                self.assertIn("POWER_LOSS_RECOVERY_ABORTED", h.ps.error_message)
                # No complete-command line from file executes; no file G1.
                self.assertFalse(any(s.startswith("G1 X40") for s in h.gcode.scripts))
                self.assertEqual(h.vsd._phase3m_completed_lines, 0)
                # Cleanup turned heaters off directly; active checkpoint is
                # preserved as evidence, not active.
                self.assertGreaterEqual(h.heaters.turn_off_calls, 1)
                for heater in h.heaters.heaters.values():
                    self.assertEqual(heater.target_temp, 0.0)
                paths = compat.save_paths(h.printer)
                self.assertFalse(paths["manifest"].exists())
                evidence = list((h.state / "power-loss-recovery-failures").iterdir())
                self.assertTrue(evidence)
                # Restore original checkpoint for next subtest.
                self.h.open_file()
                self.h.write_checkpoint(8)

    def _configure_g0_failure(self, h, token):
        # Controlled mock: fail only when the requested G0 line is reached.
        orig = h.gcode._execute_line
        def execute(line):
            if line.startswith("G0") and token in line:
                raise FakeError("injected failure: " + token)
            return orig(line)
        h.gcode._execute_line = execute

    def test_abort_before_preheat_on_invalid_checkpoint_runs_no_commands(self):
        paths = compat.save_paths(self.h.printer)
        paths["manifest"].unlink()
        h = self._reboot()
        h.toolhead.homed_axes = ""
        h.vsd.work_timer = object()
        h.vsd.work_handler(0.0)
        self.assertEqual(h.gcode.execute_count, 0)
        self.assertEqual(h.ps.state, "error")
        self.assertEqual(h.heaters.heaters["extruder"].target_temp, 0.0)


@unittest.skipUnless(RC7_KLIPPY.is_dir(), "pinned RC7 Klipper source not available")
class PauseResumeWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(Path(self.tmp.name) / "UDISK")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.h = Harness(self.tmp.name)
        self.h.build()
        self.addCleanup(self.h.close)
        self.rec = RecordingVSD()
        self.h.pr.v_sd = self.rec
        # Put the machine in a printing/idle homed state at a known position.
        self.h.gm.last_position = [30.0, 40.0, 2.0, 5.0]
        self.h.toolhead.position = [30.0, 40.0, 2.0, 5.0]
        self.h.toolhead.commanded_pos = [30.0, 40.0, 2.0, 5.0]
        self.h.vsd.work_timer = object()
        self.h.ps.set_current_file("part.gcode")
        self.h.ps.note_start()
        self.h.vsd._phase3m_manual_resume = False

    def test_standard_pause_resume_preserves_state_and_manual_resume_flag(self):
        before = list(self.h.gm.last_position)
        self.h.pr.cmd_PAUSE(FakeGcmd({}))
        self.assertTrue(self.h.pr.is_paused)
        self.assertTrue(self.h.pr.sd_paused)
        self.assertIn("PAUSE_STATE", self.h.gm.saved_states)
        self.h.pr.cmd_RESUME(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.assertTrue(self.rec._phase3m_manual_resume)
        self.assertAlmostEqual(self.h.gm.last_position[0], before[0], places=2)
        self.assertAlmostEqual(self.h.gm.last_position[2], before[2], places=2)
        # Exactly-once: a second RESUME is refused with a visible error and
        # does not restart SD.  The old implementation only responded with
        # informational text, which Moonraker surfaced as HTTP success.
        before_calls = self.h.gcode.execute_count
        with self.assertRaises(FakeError):
            self.h.pr.cmd_RESUME(FakeGcmd({}))
        self.assertEqual(self.h.gcode.execute_count, before_calls)
        # Pause invalidation removes any active checkpoint and marks manual
        # pause; a later work_handler must not treat it as power-loss recovery.
        self.assertFalse(compat.save_paths(self.h.printer)["manifest"].exists())

    def test_m25_enters_pause_resume_state_and_standard_resume_continues(self):
        self.h.pr.v_sd = self.rec
        self.h.vsd.cmd_from_sd = True
        self.h.vsd.work_timer = object()
        self.h.vsd.cmd_M25(FakeGcmd({}))
        self.assertTrue(self.h.pr.is_paused)
        self.assertTrue(self.h.pr.sd_paused)
        self.assertTrue(self.rec.paused)
        self.assertIn("PAUSE_STATE", self.h.gm.saved_states)
        # The real work_handler exits its loop after M25 returns; simulate
        # that complete state before the touchscreen/Moonraker RESUME.
        self.h.vsd.work_timer = None
        self.h.vsd.cmd_from_sd = False
        self.h.pr.cmd_RESUME(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.assertFalse(self.rec.paused)
        self.assertTrue(self.rec._phase3m_manual_resume)

    def test_m600_guards_no_print_cold_and_unhomed(self):
        # No active print.
        self.rec.active = False
        with self.assertRaises(FakeError):
            self.h.gm.gcode.run_script("M600") if False else self.h.pr.cmd_M600(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.rec.active = True
        # Cold extruder.
        self.h.extruder.can_extrude = False
        with self.assertRaises(FakeError):
            self.h.pr.cmd_M600(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.h.extruder.can_extrude = True
        # Unhomed.
        self.h.toolhead.homed_axes = ""
        with self.assertRaises(FakeError):
            self.h.pr.cmd_M600(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.assertEqual(self.h.toolhead.position, [30.0, 40.0, 2.0, 5.0])

    def test_m600_swap_resume_complete_sequence_exactly_once(self):
        before = [30.0, 40.0, 2.0, 5.0]
        self.h.gm.last_position = list(before)
        self.h.toolhead.position = list(before)
        # An active pre-pause checkpoint must be invalidated by M600 before
        # any filament maneuver; otherwise power loss during the swap could
        # auto-resume from stale geometry.
        paths = compat.save_paths(self.h.printer)
        for key in ("coord", "file", "manifest"):
            paths[key].write_text("stale", encoding="utf-8")
        self.h.pr.cmd_M600(FakeGcmd({}))
        for key in ("coord", "file", "manifest"):
            self.assertFalse(paths[key].exists())
        self.assertTrue(self.h.pr.is_paused)
        self.assertTrue(self.h.pr.sd_paused)
        self.assertIn("M600_state", self.h.gm.saved_states)
        self.assertIn("PAUSE_STATE", self.h.gm.saved_states)
        # The maneuver actually executes retract/lift/park over the real
        # GCodeMove state (physical mocks), not just registration.
        self.assertTrue(any(s.startswith("G1 E-5") for s in self.h.gcode.scripts))
        self.assertTrue(any(s.startswith("G1 X0.0 Y0.0") or s.startswith("G1 X0 Y0")
                            for s in self.h.gcode.scripts))
        # Complete M600 -> SWAP_RESUME (without a prior RESUME) restores state
        # and resumes exactly once.
        self.h.pr.cmd_M600(FakeGcmd({}))  # already paused -> refused
        self.h.gm.cmd_SWAP_RESUME(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.assertFalse(self.h.pr.sd_paused)
        self.assertTrue(self.rec._phase3m_manual_resume)
        # State restoration: XY/Z/E coordinate state restored close to saved.
        self.assertAlmostEqual(self.h.gm.last_position[0], before[0], places=1)
        self.assertAlmostEqual(self.h.gm.last_position[1], before[1], places=1)
        self.assertAlmostEqual(self.h.gm.last_position[2], before[2], places=1)
        # Relative/absolute extrusion and coordinate mode restored; travel
        # returned to the paused physical position.
        self.assertIs(self.h.gm.absolute_coord, True)
        self.assertIs(self.h.gm.allow_absolute_extrude, True)
        self.assertAlmostEqual(self.h.gm.extrude_factor, 1.0, places=6)
        self.assertAlmostEqual(self.h.toolhead.position[0], before[0], places=1)
        self.assertAlmostEqual(self.h.toolhead.position[1], before[1], places=1)
        # A second SWAP_RESUME is a no-op (exactly-once continuation).
        n_scripts = len(self.h.gcode.scripts)
        self.h.gm.cmd_SWAP_RESUME(FakeGcmd({}))
        self.assertEqual(len(self.h.gcode.scripts), n_scripts)
        # Repeated swap works again.
        self.h.pr.cmd_M600(FakeGcmd({}))
        self.assertTrue(self.h.pr.is_paused)
        self.h.gm.cmd_SWAP_RESUME(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)

    def test_m600_script_failure_leaves_paused_and_resumable(self):
        self.h.gcode.fail_on = "G1"  # fail during maneuver
        with self.assertRaises(FakeError):
            self.h.pr.cmd_M600(FakeGcmd({}))
        self.assertTrue(self.h.pr.is_paused)
        self.assertTrue(self.h.pr.sd_paused)
        self.assertIn("PAUSE_STATE", self.h.gm.saved_states)
        self.h.gcode.fail_on = None
        self.h.gm.cmd_SWAP_RESUME(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)

    def test_standard_pause_and_cancel(self):
        self.h.pr.cmd_PAUSE(FakeGcmd({}))
        self.assertTrue(self.h.pr.is_paused)
        self.h.pr.cmd_CANCEL_PRINT(FakeGcmd({}))
        self.assertFalse(self.h.pr.is_paused)
        self.assertTrue(self.rec.cancelled)
        self.assertFalse(compat.save_paths(self.h.printer)["manifest"].exists())

    def test_macro_conflicts_preserved_and_runtime_status_reports_commands(self):
        # Simulate user macros already registered before connect.
        user_m600 = lambda gcmd: "user"
        user_swap = lambda gcmd: "user"
        self.h.gcode.ready_gcode_handlers["M600"] = user_m600
        self.h.gcode.ready_gcode_handlers["SWAP_RESUME"] = user_swap
        compat._RUNTIME["commands"] = {}
        compat._RUNTIME["connect_called"] = False
        compat._runtime_on_connect(self.h.printer)
        self.assertIs(self.h.gcode.ready_gcode_handlers["M600"], user_m600)
        self.assertIs(self.h.gcode.ready_gcode_handlers["SWAP_RESUME"], user_swap)
        self.assertEqual(compat._RUNTIME["commands"]["M600"], "existing")
        self.assertEqual(compat._RUNTIME["commands"]["SWAP_RESUME"], "existing")
        status = json.loads((self.h.state / "klipper-compat-slot2.json").read_text(encoding="utf-8"))
        self.assertEqual(status["commands"]["M600"], "existing")
        self.assertTrue(status["patches"]["gcode_move"])
        self.assertTrue(status["ok"])

    def test_vendor_ui_trace_and_preset_macros(self):
        chunk = STOCK / "usr/share/fluidd-pad/js/chunk-31668f64.54476b1e.js"
        if not chunk.is_file():
            self.skipTest("stock reference not available")
        text = chunk.read_text(encoding="utf-8", errors="replace")
        self.assertIn('F["a"].printerPrintPause(),this.addConsoleEntry("M600")', text)
        self.assertIn('F["a"].printerPrintResume(),this.addConsoleEntry("SWAP_RESUME")', text)
        app = (STOCK / "usr/share/fluidd-pad/js/app.45351586.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn('addConsoleEntry",value:function(t){this.$store.dispatch("console/onAddConsoleEntry"', app)
        self.assertIn('printerPrintPause:function()', app)
        preset = (STOCK / "usr/share/klipper-brain/printer_config/config/printer-Ender3s1plus-401.cfg").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("[gcode_macro PAUSE]", preset)
        self.assertIn("rename_existing: PAUSE_BASE", preset)
        self.assertIn("PAUSE_BASE", preset)
        self.assertIn("G1 X{x_park} Y{y_park}", preset)
        self.assertIn("rename_existing: RESUME_BASE", preset)
        self.assertIn("RESUME_BASE {get_params}", preset)


class HealthCompatIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hs = load_health()
        self.root = Path(self.tmp.name) / "sonicpad"
        (self.root / "releases/rc7").mkdir(parents=True)
        (self.root / "current").symlink_to("releases/rc7")
        self.rootfs = Path(self.tmp.name) / "rootfs"
        (self.rootfs / "etc").mkdir(parents=True)
        (self.rootfs / "etc/sonicpad-klipper-compat.json").write_text(
            json.dumps({"schema": "sonicpad-klipper-compat-requirement/1", "runtime": "rc7"}),
            encoding="utf-8")
        self.safety = {"slots": [{"slot": 2, "configured": True, "service_enabled": True}]}

    def _write_status(self, ok=True, patches=None, commands=None, errors=None,
                      slot=2, pid=123):
        (self.root / "state").mkdir(exist_ok=True)
        doc = {
            "schema": compat.STATUS_SCHEMA, "ok": ok, "pid": pid, "slot": slot,
            "serial": "usb_serial_2",
            "patches": patches or {"gcode_move": True, "pause_resume": True, "virtual_sdcard": True},
            "commands": commands or {"M600": "registered", "SWAP_RESUME": "registered"},
            "errors": errors or [],
        }
        (self.root / "state" / ("klipper-compat-slot%d.json" % slot)).write_text(
            json.dumps(doc), encoding="utf-8")

    def test_compat_required_status_partial_missing_and_fallback(self):
        with mock.patch.object(self.hs, "_pid_is_klipper", return_value=True):
            res = self.hs.check_klipper_compat(self.root, self.safety, rootfs=self.rootfs)
            self.assertTrue(res["expected"])
            self.assertFalse(res["ok"])
            self.assertTrue(res["errors"])
            self._write_status(ok=False, patches={"gcode_move": True})
            res = self.hs.check_klipper_compat(self.root, self.safety, rootfs=self.rootfs)
            self.assertFalse(res["ok"])
            self._write_status()
            res = self.hs.check_klipper_compat(self.root, self.safety, rootfs=self.rootfs)
            self.assertTrue(res["ok"], res)
            # Active fallback release is exempt from the new compat gate.
            (self.root / "current").unlink()
            (self.root / "releases/rc4").mkdir()
            (self.root / "current").symlink_to("releases/rc4")
            res = self.hs.check_klipper_compat(self.root, self.safety, rootfs=self.rootfs)
            self.assertFalse(res["expected"])
            self.assertTrue(res["ok"])


class HealthCompatAndServiceGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hs = load_health()
        self.root = Path(self.tmp.name) / "sonicpad"
        (self.root / "releases/rc7/python/bin").mkdir(parents=True)
        (self.root / "releases/rc7/python/bin/python3.12").write_bytes(b"")
        (self.root / "current").symlink_to("releases/rc7")
        self.rootfs = Path(self.tmp.name) / "rootfs"
        (self.rootfs / "etc").mkdir(parents=True)
        (self.rootfs / "etc/sonicpad-klipper-compat.json").write_text(
            json.dumps({"schema": "sonicpad-klipper-compat-requirement/1", "runtime": "rc7"}),
            encoding="utf-8")
        self.safety = {
            "slots": [{
                "slot": 2, "configured": True, "service_enabled": True,
                "uds": "/tmp/klippy_uds2",
                "moonraker_cfg": "/mnt/UDISK/printer_config2/moonraker.conf",
                "printer_cfg": "/mnt/UDISK/printer_config2/printer.cfg",
                "probe": {"reachable": True, "klippy_connected": True,
                          "klippy_state": "ready", "klipper_state": "ready",
                          "print_state": "standby",
                          "print_stats_present": True},
                "state": "idle",
            }],
            "configured_slots": [2], "unused_slots": [1, 3, 4],
            "busy_slots": [], "unknown_slots": [], "failed_slots": [],
        }

    def _write_status(self, ok=True, patches=None):
        (self.root / "state").mkdir(parents=True, exist_ok=True)
        (self.root / "state/klipper-compat-slot2.json").write_text(json.dumps({
            "schema": compat.STATUS_SCHEMA, "ok": ok, "pid": 99999, "slot": 2,
            "serial": "usb_serial_2",
            "patches": patches or {"gcode_move": True, "pause_resume": True, "virtual_sdcard": True},
            "commands": {"M600": "registered", "SWAP_RESUME": "registered"},
            "errors": [],
        }), encoding="utf-8")

    def _check(self, fresh=None):
        env = mock.patch.dict(os.environ, {"SONICPAD_ROOTFS": str(self.rootfs)})
        with env, \
                mock.patch.object(self.hs, "current_name", return_value="rc7"), \
                mock.patch.object(self.hs.sc, "expected_versions", return_value={"fake": 1}), \
                mock.patch.object(self.hs.sc, "verify_all",
                                  return_value={"ok": True, "errors": [],
                                                "builder": True, "proxy": True}), \
                mock.patch.object(self.hs.ps, "inspect_all", return_value=self.safety), \
                mock.patch.object(self.hs, "service_fresh_count",
                                  side_effect=(lambda *a, **k: fresh(*a, **k)) if fresh else (lambda *a, **k: 1)), \
                mock.patch.object(self.hs, "_pid_is_klipper", return_value=True):
            return self.hs.check_services(self.root)

    def test_missing_or_partial_compat_cannot_pass_health_or_trial(self):
        healthy, details = self._check()
        self.assertFalse(healthy)
        self.assertFalse(details["infrastructure_ok"])
        self.assertTrue(details["compat_errors"])
        self.assertFalse(self.hs.trial_eligible(details, {}))
        self._write_status(patches={"gcode_move": True, "virtual_sdcard": False})
        healthy, details = self._check()
        self.assertFalse(healthy)
        self.assertFalse(details["infrastructure_ok"])
        self._write_status()
        healthy, details = self._check()
        self.assertTrue(healthy, details)
        self.assertTrue(details["infrastructure_ok"])

    def test_missing_service_freshness_is_real_infrastructure_failure(self):
        self._write_status()
        healthy, details = self._check(
            fresh=lambda root, name, matcher, not_before=None: 0)
        self.assertFalse(healthy)
        self.assertFalse(details["infrastructure_ok"])
        self.assertTrue(any("fresh active-release process" in e for e in details["errors"]))

    def test_real_klipper_error_with_disconnected_slot_is_not_trial_eligible(self):
        offline = {
            "slot": 2, "configured": True, "service_enabled": True,
            "uds": "/tmp/klippy_uds2",
            "moonraker_cfg": "/mnt/UDISK/printer_config2/moonraker.conf",
            "printer_cfg": "/mnt/UDISK/printer_config2/printer.cfg",
            "probe": {"reachable": True, "klippy_connected": True,
                      "klippy_state": "error", "klipper_state": "error",
                      "klipper_state_message": "mcu 'mcu': Unable to connect",
                      "print_state": "standby", "print_stats_present": True},
            "state": "idle",
        }
        real_error = dict(offline)
        real_error.update({
            "slot": 3, "uds": "/tmp/klippy_uds3",
            "moonraker_cfg": "/mnt/UDISK/printer_config3/moonraker.conf",
            "printer_cfg": "/mnt/UDISK/printer_config3/printer.cfg",
            "probe": dict(offline["probe"], klipper_state_message=(
                "Include file '/mnt/UDISK/printer_config3/timelapse.cfg' does not exist\nPrinter is halted")),
        })
        self.safety["slots"] = [offline, real_error]
        real_exists = os.path.exists
        with mock.patch.object(self.hs.os.path, "exists",
                               side_effect=lambda p: (False if "usb_serial_2" in str(p)
                                                      else real_exists(p))):
            # No compat requirement marker needed for this classification test.
            env = mock.patch.dict(os.environ, {"SONICPAD_ROOTFS": str(Path(self.tmp.name) / "nomarker")})
            with env, \
                    mock.patch.object(self.hs, "current_name", return_value="rc7"), \
                    mock.patch.object(self.hs.sc, "expected_versions", return_value={"fake": 1}), \
                    mock.patch.object(self.hs.sc, "verify_all",
                                      return_value={"ok": True, "errors": [], "builder": True, "proxy": True}), \
                    mock.patch.object(self.hs.ps, "inspect_all", return_value=self.safety), \
                    mock.patch.object(self.hs, "service_fresh_count", return_value=1):
                healthy, details = self.hs.check_services(self.root)
        self.assertFalse(healthy)
        self.assertEqual(details["expected_offline_slots"], [2])
        self.assertEqual(details["unexpected_klipper_errors"], [3])
        self.assertFalse(details["infrastructure_ok"])
        self.assertFalse(self.hs.trial_eligible(details, {}))


class BuildAndDriftTests(unittest.TestCase):
    def test_build_installer_current_adapter_marker_and_klipper_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "rootfs"
            for rel in hotfix.KLIPPER_INITS:
                p = tree / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("#!/bin/sh\n# fixture\n"
                             "PYTHONPATH=$CURRENT/site/guard:$CURRENT/site/klipper:$CURRENT/site/python-can\n",
                             encoding="utf-8")
                p.chmod(0o755)
            adapter = tree / hotfix.ADAPTER_REL
            adapter.parent.mkdir(parents=True, exist_ok=True)
            adapter.write_text("# stale live RC7 adapter 1538e6a1\n", encoding="utf-8")
            release = tree / "etc/sonicpad-release"
            release.parent.mkdir(parents=True, exist_ok=True)
            release.write_text("rootfs=1.0.6.54.27-rc7\nruntime=rc7\n",
                               encoding="utf-8")
            result = hotfix.install_rootfs(tree)
            self.assertTrue(result["ok"], result)
            self.assertEqual(hotfix.sha_file(adapter),
                             hotfix.sha_file(hotfix.ADAPTER_SOURCE))
            marker = json.loads((tree / hotfix.MARKER_REL).read_text(encoding="utf-8"))
            self.assertEqual(marker["schema"], "sonicpad-klipper-compat-requirement/1")
            self.assertEqual(marker["runtime"], "rc7")
            for rel in hotfix.KLIPPER_INITS:
                self.assertEqual(
                    (tree / rel).read_text(encoding="utf-8").count(
                        "PYTHONPATH=/usr/lib/sonicpad/klipper_compat:"), 1)
            self.assertTrue(hotfix.install_rootfs(tree)["ok"])
            # A missing/unrecognized release marker must fail closed rather
            # than defaulting to rc7 and silently exempting a future runtime.
            release.unlink()
            with self.assertRaises(ValueError):
                hotfix.install_rootfs(tree)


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



if __name__ == "__main__":
    unittest.main()
