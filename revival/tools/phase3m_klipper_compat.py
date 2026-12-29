#!/usr/bin/env python3
"""Phase 3M Creality Klipper compatibility for pinned upstream Klipper v0.14.

Restores the P1 stock Creality print workflows that upstream Klipper lacks:

* power-loss / continue-print state saving and safe resume
  (stock VirtualSD + GCodeMove ``CX_SAVE_GCODE_STATE`` /
  ``CX_RESTORE_GCODE_STATE`` / ``recordPrintFileName``);
* ``M600`` filament-swap pause and ``SWAP_RESUME`` material-break resume
  (stock PauseResume + GCodeMove).

The release Klipper tree is not edited.  ``sitecustomize.py`` installs an
import hook which wraps these three modules read-only in memory after they
load.  All file writes are atomic; resume state parsing never uses eval() and
only resumes when the saved file matches, the position is inside the file,
the print switch is enabled, temperatures/coordinates are sane, and the
expected MCU serial symlink exists.  Any failure to restore position safely
falls back to a normal start from byte 0 (which runs the G-code's own homing),
logs the reason, and discards stale resume state.
"""
import ast
import json
import logging
import math
import os
import re
from pathlib import Path
import threading

_PATCH_MARK = "_phase3m_patched"
_SAVE_INTERVAL_S = 0.8
_TARGET_MODULES = ("extras.gcode_move", "extras.pause_resume",
                   "extras.virtual_sdcard")


def _udisk():
    return Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK"))


def _creality_dir():
    return _udisk() / ".crealityprint"


def utc_now():
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _finite(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def print_switch_enabled():
    """Stock ``set_print_switch`` flag (missing/invalid means disabled)."""
    try:
        data = json.loads((_creality_dir() / "print_switch.txt").read_text(
            encoding="utf-8", errors="replace"))
        return bool(isinstance(data, dict) and data.get("switch") is True)
    except Exception:
        return False


def mcu_serial_name(printer):
    """Basename of the MCU serial port (e.g. ``usb_serial_2``)."""
    try:
        mcu = printer.lookup_object("mcu", None)
        serial = getattr(mcu, "_serial", None)
        dev = getattr(serial, "serial_dev", None)
        port = getattr(dev, "port", None)
        if not port:
            return None
        name = str(port).rstrip("/").split("/")[-1]
        if not name or "/" in name or name in (".", ".."):
            return None
        return name
    except Exception:
        return None


def save_paths(printer):
    name = mcu_serial_name(printer)
    if not name:
        return None
    base = _udisk()
    return {
        "serial": name,
        "coord": base / (name + "_gcode_coordinate.save"),
        "file": base / (name + "_print_file_name.save"),
    }


def _atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".phase3m.%d.%d" % (
        os.getpid(), threading.get_ident()))
    try:
        with open(str(tmp), "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def read_gcode_coordinate_state(path):
    """Parse stock two-line coordinate save file without eval()."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    best = None
    for raw in text.splitlines():
        line = raw.strip().strip("'\"")
        if len(line) < 8:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            try:
                obj = ast.literal_eval(line)
            except Exception:
                continue
        if not isinstance(obj, dict):
            continue
        pos = _finite(obj.get("file_position"))
        base_e = _finite(obj.get("base_position_e", 0))
        if pos is None or base_e is None or pos < 0:
            continue
        candidate = {"file_position": int(pos), "base_position_e": base_e}
        if best is None or candidate["file_position"] >= best["file_position"]:
            best = candidate
    return best


def write_gcode_coordinate_state(path, file_position, base_position_e):
    """Write a stock-compatible two-line coordinate save file atomically."""
    pos = _finite(file_position)
    base_e = _finite(base_position_e)
    if pos is None or base_e is None or pos < 0:
        raise ValueError("invalid power-loss coordinate state")
    data = {"base_position_e": round(base_e, 2),
            "file_position": int(pos)}
    line = json.dumps(data, sort_keys=True)
    _atomic_write_text(path, line + "\n" + line + "\n")


def read_print_file_state(path):
    try:
        obj = json.loads(Path(path).read_text(
            encoding="utf-8", errors="replace"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def write_print_file_state(path, data):
    if not isinstance(data, dict):
        raise ValueError("invalid print file resume state")
    _atomic_write_text(path, json.dumps(data, sort_keys=True) + "\n")


def _safe_fan_command(value):
    text = str(value or "").strip()
    if re.match(r"^M10[67](?:\s+S\d+)?$", text):
        return text
    return ""


def record_print_filename(gcode_move, path, file_name, fan_state="",
                          filament_used=0, last_print_duration=0):
    """Stock GCodeMove.recordPrintFileName with safe JSON persistence."""
    old = read_print_file_state(path) or {}
    old_fan = old.get("fan_state", "")
    old_filament = old.get("filament_used", 0)
    old_duration = old.get("last_print_duration", 0)
    fan = _safe_fan_command(fan_state) or _safe_fan_command(old_fan)
    if filament_used and filament_used != old_filament:
        used = filament_used
    else:
        used = old_filament
    if last_print_duration and last_print_duration != old_duration:
        duration = last_print_duration
    else:
        duration = old_duration
    data = {
        "file_path": str(file_name),
        "absolute_coord": bool(getattr(gcode_move, "absolute_coord", True)),
        "absolute_extrude": bool(getattr(
            gcode_move, "allow_absolute_extrude",
            getattr(gcode_move, "absolute_extrude", True))),
        "speed_factor": _finite(getattr(gcode_move, "speed_factor", 1.0 / 60.0)),
        "extrude_factor": _finite(getattr(gcode_move, "extrude_factor", 1.0)),
        "fan_state": fan,
        "filament_used": used,
        "last_print_duration": duration,
    }
    # Preserve pause z helpers written by M600/stock pause paths.
    for key in ("z_pause", "z_toolhead_moved"):
        if key in old:
            data[key] = old[key]
    write_print_file_state(path, data)
    return data


def scan_xyze(file_path, file_position, window=262144):
    """Find the last X/Y/Z/E values at or before file_position."""
    out = {"X": None, "Y": None, "Z": None, "E": None}
    try:
        with open(str(file_path), "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            pos = max(0, min(int(file_position), size))
            start = max(0, pos - window)
            f.seek(start)
            data = f.read(pos - start)
        text = data.decode("utf-8", errors="replace")
    except Exception:
        return out
    token_re = re.compile(
        r"(?<![A-Za-z0-9_])([XYZE])([-+]?(?:\d+(?:\.\d*)?|\.\d+))")
    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        for axis, value in token_re.findall(stripped):
            if out[axis] is None:
                parsed = _finite(value)
                if parsed is not None:
                    out[axis] = parsed
        if all(out[a] is not None for a in "XYZE"):
            break
    return out


def scan_fan_state(file_path, file_position, window=131072):
    """Return the last safe M106/M107 line at or before file_position."""
    try:
        with open(str(file_path), "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            pos = max(0, min(int(file_position), size))
            start = max(0, pos - window)
            f.seek(start)
            data = f.read(pos - start)
        text = data.decode("utf-8", errors="replace")
    except Exception:
        return ""
    last = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("M106") or line.startswith("M107"):
            safe = _safe_fan_command(line)
            if safe:
                last = safe
    return last


def scan_temperatures(file_path, max_lines=50000):
    """Stock-like first-layer bed/nozzle target scan (no heating commands)."""
    bed = 0
    nozzle = 0
    try:
        with open(str(file_path), "r", encoding="utf-8", errors="replace") as f:
            count = max_lines
            while count > 0:
                count -= 1
                line = f.readline()
                if not line:
                    break
                m = re.search(r"M109 S(\d+)", line)
                if m:
                    nozzle = int(m.group(1))
                    if nozzle < 180:
                        nozzle = 0
                    continue
                m = re.search(r"M190 S(\d+)", line)
                if m:
                    bed = int(m.group(1))
                    continue
                m = re.search(r"M104 S(\d+)", line)
                if m:
                    nozzle = int(m.group(1))
                    if nozzle < 180:
                        nozzle = 0
                    continue
                m = re.search(r"M140 S(\d+)", line)
                if m:
                    bed = int(m.group(1))
                    continue
                if bed and nozzle:
                    break
    except Exception:
        return 0, 0
    return bed, nozzle


def _heater_limits(printer):
    """Conservative per-heater maximums from Klipper's live heater objects."""
    bed_max = nozzle_max = 300.0
    try:
        heaters = printer.lookup_object("heaters", None)
        table = getattr(heaters, "heaters", {}) if heaters is not None else {}
        if "heater_bed" in table:
            bed_max = float(getattr(table["heater_bed"], "max_temp", bed_max))
        for name in ("extruder", "extruder1", "extruder2"):
            if name in table:
                nozzle_max = float(getattr(table[name], "max_temp", nozzle_max))
                break
    except Exception:
        pass
    return bed_max, nozzle_max


def _first_config_line(printer):
    try:
        cfg = printer.get_start_args().get("config_file")
        if cfg:
            with open(str(cfg), "r", encoding="utf-8", errors="replace") as f:
                return f.readline().strip()
    except Exception:
        pass
    return ""


def _is_laser_printer(printer):
    return "laser" in _first_config_line(printer).lower()


def _restore_gcode_state(gcode_move, coord_path, file_state_path, xyze):
    """Port of stock cmd_CX_RESTORE_GCODE_STATE (safe parsing, no eval)."""
    state = read_gcode_coordinate_state(coord_path)
    file_info = read_print_file_state(file_state_path)
    if not state or not file_info:
        return False
    if not isinstance(xyze, dict):
        return False
    sx, sy, sz, se = (_finite(xyze.get(k)) for k in ("X", "Y", "Z", "E"))
    if None in (sx, sy, sz, se):
        return False
    base_e = state["base_position_e"]
    is_delta = bool(getattr(gcode_move, "is_delta", False))
    gcode = gcode_move.printer.lookup_object("gcode")
    toolhead = gcode_move.printer.lookup_object("toolhead", None)
    if toolhead is None or not callable(getattr(gcode_move, "move_with_transform", None)):
        return False
    saved = {
        "file_position": state["file_position"],
        "last_position": [sx, sy, sz, se + base_e],
        "z_pause": _finite(file_info.get("z_pause", 0)) or 0.0,
        "z_toolhead_moved": _finite(file_info.get("z_toolhead_moved", 0)) or 0.0,
        "fan_state": _safe_fan_command(file_info.get("fan_state", "")),
        "speed_factor": _finite(file_info.get("speed_factor", 1.0 / 60.0)) or (1.0 / 60.0),
        "extrude_factor": _finite(file_info.get("extrude_factor", 1.0)) or 1.0,
        "absolute_coord": bool(file_info.get("absolute_coord", True)),
        "absolute_extrude": bool(file_info.get("absolute_extrude", True)),
    }
    logging.info("phase3m power-loss restore state: %s xyze=%s",
                 json.dumps(saved, sort_keys=True), xyze)
    gcode_move.absolute_coord = saved["absolute_coord"]
    gcode_move.base_position = [0.0, 0.0, 0.0, base_e]
    gcode_move.homing_position_bak = list(gcode_move.homing_position)
    gcode_move.homing_position = [0.0, 0.0, 0.0, 0.0]
    gcode_move.speed = 25.0
    gcode_move.speed_factor = saved["speed_factor"]
    gcode_move.extrude_factor = 1.0
    if is_delta:
        e_diff = gcode_move.last_position[3] - saved["last_position"][3] + 6.0
    else:
        e_diff = gcode_move.last_position[3] - saved["last_position"][3] - 0.2
    gcode_move.base_position[3] += e_diff
    if saved["fan_state"]:
        gcode.run_script(saved["fan_state"])
    if is_delta:
        gcode.run_script("G28")
    else:
        gcode.run_script("G28 X0 Y0")
    if not is_delta:
        gcode.run_script("G0 X%.4f Y%.4f F16000" % (saved["last_position"][0],
                                                    saved["last_position"][1]))
    x = gcode_move.last_position[0]
    y = gcode_move.last_position[1]
    z = (gcode_move.last_position[2] + saved["last_position"][2] +
         saved["z_pause"] + saved["z_toolhead_moved"] + 0.05)
    logging.info("phase3m power-loss move target x=%s y=%s z=%s", x, y, z)
    if is_delta:
        gcode_move.is_power_loss = True
    else:
        toolhead.set_position([x, y, z, gcode_move.last_position[3]],
                              homing_axes="Z")
    speed = gcode_move.speed
    gcode_move.last_position[:3] = saved["last_position"][:3]
    if is_delta:
        gcode_move.last_position[2] = saved["last_position"][2]
    gcode_move.move_with_transform(gcode_move.last_position, speed)
    gcode.run_script("G0 X%.4f Y%.4f F3000" % (saved["last_position"][0],
                                               saved["last_position"][1]))
    gcode.run_script("M400")
    if is_delta:
        down_step = abs(gcode_move.homing_position_bak[2]) + 0.2
        gcode.run_script("G91\nG0 Z-%.4f\nG90" % down_step)
        toolhead.set_position(
            [saved["last_position"][0], saved["last_position"][1],
             saved["last_position"][2], gcode_move.last_position[3]],
            homing_axes="xyz")
        gcode.run_script("M400")
    gcode_move.allow_absolute_extrude = saved["absolute_extrude"]
    gcode.run_script("M221 S%d" % int(saved["extrude_factor"] * 100))
    return True


def patch_gcode_move(module):
    cls = getattr(module, "GCodeMove", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__

    def init(self, config):
        orig_init(self, config)
        self.is_delta = False
        self.is_power_loss = False
        self.homing_position_bak = list(getattr(self, "homing_position",
                                                [0.0, 0.0, 0.0, 0.0]))
        try:
            section = config.getsection("printer")
            if section and section.get("kinematics") == "delta":
                self.is_delta = True
        except Exception:
            pass
        try:
            self.gcode = self.printer.lookup_object("gcode")
            self.gcode.register_command(
                "SWAP_RESUME", self.cmd_SWAP_RESUME, False,
                getattr(self, "cmd_SWAP_RESUME_help", None))
        except Exception:
            logging.exception("phase3m SWAP_RESUME registration failed")

    def cmd_swap_resume(self, gcmd):
        if self.saved_states.get("M600_state") is None:
            self.gcode.run_script_from_command("RESUME")

    def record(self, path, file_name, fan_state="", filament_used=0,
               last_print_duration=0):
        return record_print_filename(self, path, file_name, fan_state,
                                     filament_used, last_print_duration)

    def cmd_cx_save(self, file_position, path, line_pos=None):
        pos = _finite(file_position)
        if pos is None or pos < 0:
            raise ValueError("invalid save position")
        write_gcode_coordinate_state(path, int(pos), self.base_position[3])

    def cmd_cx_restore(self, path, file_name_path, xyze):
        try:
            return _restore_gcode_state(self, path, file_name_path, xyze)
        except Exception:
            logging.exception("phase3m cmd_CX_RESTORE_GCODE_STATE failed")
            return False

    cls.__init__ = init
    cls.cmd_SWAP_RESUME = cmd_swap_resume
    cls.cmd_SWAP_RESUME_help = "Resume after filament swap"
    cls.recordPrintFileName = record
    cls.cmd_CX_SAVE_GCODE_STATE = cmd_cx_save
    cls.cmd_CX_RESTORE_GCODE_STATE = cmd_cx_restore
    setattr(cls, _PATCH_MARK, True)


def patch_pause_resume(module):
    cls = getattr(module, "PauseResume", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__
    orig_send_resume = getattr(cls, "send_resume_command", None)

    def init(self, config):
        orig_init(self, config)
        try:
            self.gcode.register_command(
                "M600", self.cmd_M600, desc=self.cmd_M600_help)
        except Exception:
            logging.exception("phase3m M600 registration failed")

    def send_resume_command(self):
        if self.v_sd is not None and getattr(self, "sd_paused", False):
            try:
                self.v_sd._phase3m_manual_resume = True
            except Exception:
                pass
        if orig_send_resume is not None:
            return orig_send_resume(self)
        if self.sd_paused:
            self.v_sd.do_resume()
            self.sd_paused = False
        else:
            self.gcode.respond_info("action:resumed")
        self.pause_command_sent = False

    def cmd_M600(self, gcmd):
        x = gcmd.get_float("X", 0.)
        y = gcmd.get_float("Y", 0.)
        z = gcmd.get_float("Z", 10.)
        e = gcmd.get_float("E", -20.)
        if self.is_paused:
            gcmd.respond_info("Print already paused")
            return
        self.send_pause_command()
        self.gcode.run_script_from_command("SAVE_GCODE_STATE NAME=M600_state")
        self.gcode.run_script_from_command("SAVE_GCODE_STATE NAME=PAUSE_STATE")
        self.gcode.run_script_from_command(
            "G91\n"
            "G1 E-5 F4000\n"
            "G1 Z%s\n"
            "G90\n"
            "G1 X%s Y%s F3000\n"
            "G0 E10 F6000\n"
            "G0 E%s F6000\n"
            "G92 E0" % (z, x, y, e))
        self.is_paused = True

    cls.__init__ = init
    cls.send_resume_command = send_resume_command
    cls.cmd_M600 = cmd_M600
    cls.cmd_M600_help = "Pauses the current print for filament swap"
    setattr(cls, _PATCH_MARK, True)


def _clear_resume_files(vsd):
    paths = save_paths(vsd.printer)
    if not paths:
        return
    for key in ("coord", "file"):
        try:
            Path(paths[key]).unlink()
        except OSError:
            pass


def _prepare_resume(vsd):
    """Apply stock power-loss resume before upstream work_handler starts."""
    if getattr(vsd, "_phase3m_manual_resume", False):
        vsd._phase3m_manual_resume = False
        return
    if not print_switch_enabled():
        return
    paths = save_paths(vsd.printer)
    if not paths:
        return
    current_file = getattr(vsd, "current_file", None)
    if current_file is None or getattr(current_file, "name", None) is None:
        return
    coord = read_gcode_coordinate_state(paths["coord"])
    file_state = read_print_file_state(paths["file"])
    if not coord or not file_state:
        _clear_resume_files(vsd)
        return
    saved_name = file_state.get("file_path", "")
    if os.path.basename(str(saved_name)) != os.path.basename(str(current_file.name)):
        logging.warning("phase3m power-loss resume ignored: file mismatch %r vs %r",
                        saved_name, current_file.name)
        _clear_resume_files(vsd)
        return
    pos = int(coord["file_position"])
    file_size = int(getattr(vsd, "file_size", 0) or 0)
    if pos <= 0 or pos >= file_size:
        logging.warning("phase3m power-loss resume ignored: position %s outside %s",
                        pos, file_size)
        _clear_resume_files(vsd)
        return
    if _is_laser_printer(vsd.printer):
        logging.warning("phase3m power-loss resume skipped for laser config")
        _clear_resume_files(vsd)
        return
    xyze = scan_xyze(current_file.name, pos)
    if any(xyze.get(axis) is None for axis in "XYZE"):
        logging.warning("phase3m power-loss resume ignored: no XYZE before position")
        _clear_resume_files(vsd)
        return
    bed, nozzle = scan_temperatures(current_file.name)
    bed_max, nozzle_max = _heater_limits(vsd.printer)
    if bed < 0 or nozzle < 0 or bed > bed_max or nozzle > nozzle_max:
        logging.warning("phase3m power-loss resume ignored: temps %s/%s exceed limits %s/%s",
                        bed, nozzle, bed_max, nozzle_max)
        _clear_resume_files(vsd)
        return
    gcode = vsd.printer.lookup_object("gcode")
    gcode_move = vsd.printer.lookup_object("gcode_move", None)
    if gcode_move is None or not hasattr(gcode_move, "cmd_CX_RESTORE_GCODE_STATE"):
        logging.warning("phase3m power-loss resume unavailable: gcode_move patch missing")
        _clear_resume_files(vsd)
        return
    try:
        try:
            # Stock enters the printing state before preheating; the upstream
            # work_handler will call note_start() again harmlessly.
            vsd.print_stats.note_start()
        except Exception:
            pass
        if bed > 0:
            gcode.run_script("M140 S%s" % int(bed))
        if nozzle > 0:
            gcode.run_script("M109 S%s" % int(nozzle))
        ok = gcode_move.cmd_CX_RESTORE_GCODE_STATE(
            paths["coord"], paths["file"], xyze)
        if not ok:
            raise RuntimeError("coordinate restore returned false")
        vsd.file_position = pos
        vsd._phase3m_resumed = True
        logging.info("phase3m power-loss resume accepted at %d/%d (%s)",
                     pos, file_size, current_file.name)
    except Exception:
        logging.exception("phase3m power-loss resume failed; restarting file from byte 0")
        _clear_resume_files(vsd)
        try:
            vsd.file_position = 0
            current_file.seek(0)
        except Exception:
            pass


def _save_once(vsd):
    if getattr(vsd, "_phase3m_cancelled", False):
        return
    if vsd.work_timer is None or vsd.current_file is None:
        return
    if getattr(vsd, "must_pause_work", False):
        return
    if not print_switch_enabled():
        return
    paths = save_paths(vsd.printer)
    if not paths:
        return
    pos = int(getattr(vsd, "file_position", 0) or 0)
    if pos <= 0 or pos > int(getattr(vsd, "file_size", 0) or 0):
        return
    try:
        gcode_move = vsd.printer.lookup_object("gcode_move", None)
        if gcode_move is None or not hasattr(gcode_move, "cmd_CX_SAVE_GCODE_STATE"):
            return
        fan = scan_fan_state(vsd.current_file.name, pos)
        if hasattr(gcode_move, "recordPrintFileName"):
            # Match the stock virtual_sdcard path the original UI expects.
            canonical = "/root/gcode_files/" + os.path.basename(vsd.current_file.name)
            gcode_move.recordPrintFileName(paths["file"], canonical, fan_state=fan)
        gcode_move.cmd_CX_SAVE_GCODE_STATE(pos, paths["coord"], 1)
    except Exception:
        logging.exception("phase3m power-loss save failed")


class _Saver(threading.Thread):
    def __init__(self, vsd):
        threading.Thread.__init__(self, name="phase3m-powerloss-saver")
        self.daemon = True
        self.vsd = vsd
        self.stop_event = threading.Event()

    def run(self):
        while not self.stop_event.wait(_SAVE_INTERVAL_S):
            try:
                _save_once(self.vsd)
            except Exception:
                logging.exception("phase3m saver loop")


def patch_virtual_sdcard(module):
    cls = getattr(module, "VirtualSD", None)
    if cls is None or getattr(cls, _PATCH_MARK, False):
        return
    orig_init = cls.__init__
    orig_work = cls.work_handler
    orig_cancel = cls.do_cancel

    def init(self, config):
        orig_init(self, config)
        self._phase3m_manual_resume = False
        self._phase3m_resumed = False
        self._phase3m_cancelled = False

    def work_handler(self, eventtime):
        self._phase3m_cancelled = False
        try:
            _prepare_resume(self)
        except Exception:
            logging.exception("phase3m prepare_resume failed")
            _clear_resume_files(self)
            try:
                self.file_position = 0
                self.current_file.seek(0)
            except Exception:
                pass
        saver = _Saver(self)
        saver.start()
        try:
            result = orig_work(self, eventtime)
        finally:
            saver.stop_event.set()
            saver.join(timeout=1.0)
            try:
                if self.work_timer is None:
                    if self.current_file is None or not self.must_pause_work:
                        _clear_resume_files(self)
            except Exception:
                pass
        return result

    def do_cancel(self):
        self._phase3m_cancelled = True
        try:
            return orig_cancel(self)
        finally:
            try:
                _clear_resume_files(self)
            except Exception:
                pass
            self._phase3m_manual_resume = False

    cls.__init__ = init
    cls.work_handler = work_handler
    cls.do_cancel = do_cancel
    setattr(cls, _PATCH_MARK, True)


_PATCHERS = {
    "extras.gcode_move": patch_gcode_move,
    "extras.pause_resume": patch_pause_resume,
    "extras.virtual_sdcard": patch_virtual_sdcard,
}


def patch_loaded(module):
    fn = _PATCHERS.get(getattr(module, "__name__", ""))
    if fn is not None:
        fn(module)


def install_import_hook():
    """Install a narrow import hook; idempotent and failure-tolerant."""
    import importlib.abc
    import importlib.util
    import sys

    for name, fn in list(_PATCHERS.items()):
        mod = sys.modules.get(name)
        if mod is not None:
            fn(mod)

    class WrappedLoader(importlib.abc.Loader):
        def __init__(self, orig, fullname):
            self.orig = orig
            self.fullname = fullname

        def create_module(self, spec):
            fn = getattr(self.orig, "create_module", None)
            return fn(spec) if fn is not None else None

        def exec_module(self, module):
            self.orig.exec_module(module)
            try:
                fn = _PATCHERS.get(self.fullname)
                if fn is not None:
                    fn(module)
            except Exception:
                logging.exception("phase3m patch failed for %s", self.fullname)

    class Finder(importlib.abc.MetaPathFinder):
        def __init__(self):
            self._busy = set()

        def find_spec(self, fullname, path=None, target=None):
            if fullname not in _PATCHERS or fullname in self._busy:
                return None
            if getattr(sys.modules.get(fullname), _PATCH_MARK, False):
                return None
            self._busy.add(fullname)
            try:
                spec = importlib.util.find_spec(fullname)
            finally:
                self._busy.discard(fullname)
            if spec is None or spec.loader is None:
                return None
            spec.loader = WrappedLoader(spec.loader, fullname)
            return spec

    if not any(getattr(f, "_phase3m_finder", False) for f in sys.meta_path):
        finder = Finder()
        finder._phase3m_finder = True
        sys.meta_path.insert(0, finder)


def install():
    install_import_hook()


__all__ = [
    "install", "install_import_hook", "patch_loaded", "patch_gcode_move",
    "patch_pause_resume", "patch_virtual_sdcard", "print_switch_enabled",
    "save_paths", "read_gcode_coordinate_state", "write_gcode_coordinate_state",
    "read_print_file_state", "record_print_filename", "scan_xyze",
    "scan_temperatures", "scan_fan_state",
]
