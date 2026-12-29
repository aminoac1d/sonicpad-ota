#!/usr/bin/env python3
"""Phase 3M.2 offline local feature parity regression tests."""
import ast
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import phase3m2_tool as tool  # noqa: E402
import phase3m2_klipper_compat as m2k  # noqa: E402
import phase3m2_moonraker_compat as m2m  # noqa: E402
import phase3m_compat_hotfix as mhotfix  # noqa: E402
import phase3k_multiprinter_hotfix as khotfix  # noqa: E402

STOCK_ROOT = Path("/root/phase2/official-1.0.6.54.20")
RC7_BASE = Path("/root/phase3h-rc7-build/rootfs-rc7")
RC7_RELEASE = Path("/root/phase3h-rc7-build/lab/releases/rc7")


class ToolLocalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.udisk = Path(self.tmp.name) / "UDISK"
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(self.udisk)})
        self.env.start()
        self.addCleanup(self.env.stop)
        tool.configure(slot=None, udisk=self.udisk, transport=None)
        self.addCleanup(lambda: tool.configure(slot=None, udisk=None,
                                               transport=None))

    def _events(self, slot):
        path = self.udisk / "sonicpad" / "state" / (
            "print-events-slot%d.jsonl" % slot)
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(
            encoding="utf-8").splitlines() if line]

    def test_per_slot_local_spool_bounded_and_mock_transport(self):
        captured = []
        tool.configure(slot=2, udisk=self.udisk, transport=captured.append,
                       max_bytes=4096)
        tool.reportInformation("key601,", {})
        tool.record_local_log("printer_ready")
        self.assertEqual(len(captured), 2)
        self.assertTrue(all(r["slot"] == 2 for r in captured))
        self.assertEqual(captured[0]["code"], "key601")
        self.assertEqual(captured[1]["message"], "printer_ready")
        # Another slot writes a separate file and never shares the first slot's
        # event stream or payload.
        tool.configure(slot=3, udisk=self.udisk, transport=captured.append)
        tool.reportInformation("key602,", {})
        self.assertTrue(all(r["slot"] == 3 for r in captured[2:]))
        self.assertEqual([e["slot"] for e in self._events(2)], [2, 2])
        self.assertEqual([e["code"] for e in self._events(3)], ["key602"])
        # No stock cloud pipe or vendor status file is written by this bridge.
        self.assertFalse((self.udisk / "pipe").exists())
        self.assertFalse((self.udisk / ".crealityprint" /
                          "printer2_stat").exists())
        # Unbounded repeated events rotate into a bounded backup, not growth.
        for i in range(600):
            tool.record_event(2, "probe", data={"i": i, "pad": "x" * 80})
        base = self.udisk / "sonicpad" / "state" / "print-events-slot2.jsonl"
        backup = base.with_name(base.name + ".1")
        self.assertTrue(backup.is_file())
        self.assertLessEqual(base.stat().st_size, 4096 + 2048)
        self.assertLessEqual(backup.stat().st_size, 4096 + 2048)
        # Local spool is the only transport unless a caller installs a mock.
        tool.set_transport(None)
        self.assertEqual(tool.status()["external_transport"], "disabled")
        self.assertTrue(tool.status()["local_only"])

    def test_compress_key701_exact_stock_field_order(self):
        data = {"jobs": [{
            "end_time": 200.0, "filament_used": 12.5,
            "filename": "part.gcode", "print_duration": 90.0,
            "start_time": 100.0, "status": "completed", "error_msg": "",
            "total_duration": 100.0,
            "metadata": {
                "estimated_time": 80, "filament_total": 10,
                "filament_weight_total": 3, "first_layer_bed_temp": 60,
                "first_layer_extr_temp": 200, "first_layer_height": 0.2,
                "gcode_end_byte": 999, "gcode_start_byte": 10,
                "layer_count": 20, "layer_height": 0.2, "modified": 1,
                "object_height": 3, "size": 4, "slicer": "S",
                "slicer_version": "1",
                "model_info": {"MaterialType": "PLA",
                               "MaterialName": "PLA", "MAXX": 1,
                               "MAXY": 2, "MAXZ": 3, "MINX": 4,
                               "MINY": 5, "MINZ": 6},
            },
        }]}
        out = tool.compress_key701("key701,", data)
        fields = out.split("|")
        self.assertEqual(len(fields), 31)
        self.assertEqual(fields[:8], [
            "200.0", "12.5", "part.gcode", "90.0", "100.0", "completed",
            "", "100.0"])
        self.assertEqual(fields[9:15], ["10", "3", "60", "200", "0.2", "999"])
        self.assertEqual(fields[23:], ["PLA", "PLA", "1", "2", "3", "4", "5",
                                      "6"])
        self.assertIsNone(tool.compress_key701("key602,", data))
        self.assertIsNone(tool.compress_key701("key701,", None))

    def test_metadata_parser_is_local_bounded_and_safe(self):
        path = Path(self.tmp.name) / "part.gcode"
        path.write_text(
            ";MINX:1.5\n;MINY:2\n;MINZ:0\n;MAXX:100\n;MAXY:101\n"
            ";MAXZ:20\n;Machine Height:250\n;Material name:PLA\n"
            + "G1 X1\n" * 5000, encoding="utf-8")
        meta = tool.parse_print_file_metadata(path, max_lines=20)
        self.assertEqual(meta["file"], "part.gcode")
        md = meta["metadata"]
        self.assertEqual(md["MINX"], 1.5)
        self.assertEqual(md["MAXZ"], 20.0)
        self.assertEqual(md["MachineHeight"], 250.0)
        self.assertEqual(md["MaterialName"], "PLA")
        # Missing/unreadable files are explicit empty metadata, never subprocess
        # or network failures.
        missing = tool.parse_print_file_metadata(
            Path(self.tmp.name) / "missing.gcode")
        self.assertEqual(missing["metadata"], {})
        tool.configure(slot=2, udisk=self.udisk)
        tool.reportPrintFileInfo("key701,", path)
        events = self._events(2)
        self.assertEqual(events[-1]["kind"], "print_file_info")
        self.assertIn("metadata", events[-1]["data"])

    def test_local_bridge_has_no_network_or_shell_execution_imports(self):
        forbidden = {"socket", "urllib", "urllib.request", "http.client",
                     "requests", "aiohttp", "subprocess", "ftplib",
                     "telnetlib", "smtplib"}
        for name in ("phase3m2_tool.py", "phase3m2_klipper_compat.py",
                     "phase3m2_moonraker_compat.py"):
            tree = ast.parse((HERE / name).read_text(encoding="utf-8"))
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module)
            self.assertFalse(imported & forbidden, (name, imported & forbidden))
            calls = [node.func.attr for node in ast.walk(tree)
                     if isinstance(node, ast.Call) and
                     isinstance(node.func, ast.Attribute)]
            self.assertNotIn("system", calls, name)
            self.assertNotIn("check_output", calls, name)
            self.assertNotIn("Popen", calls, name)
        # Document-only mentions of the stock cloud endpoint do not create a
        # transport; no stock cloud pipe path is used by the adapters.
        for name in ("phase3m2_tool.py", "phase3m2_klipper_compat.py",
                     "phase3m2_moonraker_compat.py"):
            text = (HERE / name).read_text(encoding="utf-8")
            self.assertNotIn('"/mnt/UDISK/pipe"', text)


class EventBridgeUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.udisk = Path(self.tmp.name) / "UDISK"
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(self.udisk),
            "SONICPAD_M2_DEV_ROOT": str(Path(self.tmp.name) / "dev")})
        self.env.start()
        self.addCleanup(self.env.stop)
        tool.configure(slot=None, udisk=self.udisk, transport=None)
        m2k.INSTALLED = False
        m2k._RUNTIME["patches"].clear()
        m2k._RUNTIME["errors"].clear()
        m2k._ACTIVE.clear()
        self.addCleanup(self._reset)
        self.ps = SimpleNamespace(filename="", state="printing",
                                  total_duration=0.0, print_duration=0.0,
                                  filament_used=0.0,
                                  get_status=lambda t: {
                                      "filename": self.ps.filename,
                                      "total_duration": self.ps.total_duration,
                                      "print_duration": self.ps.print_duration,
                                      "filament_used": self.ps.filament_used,
                                      "state": self.ps.state})
        self.events = {}
        udisk_root = self.udisk

        class Printer:
            def __init__(self):
                self.handlers = {}
                self.reactor = SimpleNamespace(monotonic=lambda: 12.0)
                self.udisk = udisk_root

            def get_start_args(self):
                return {"config_file": str(self.udisk / "printer_config2" /
                                           "printer.cfg")}

            def lookup_object(self, name, default=None):
                if name == "print_stats":
                    return self.ps
                if name == "virtual_sdcard":
                    return SimpleNamespace(
                        current_file=SimpleNamespace(name="/tmp/part.gcode"),
                        file_size=1234)
                return default

            def get_reactor(self):
                return self.reactor

            def register_event_handler(self, event, callback):
                self.handlers.setdefault(event, []).append(callback)

            def send_event(self, event, *args):
                for cb in list(self.handlers.get(event, [])):
                    cb(*args)

        self.printer = Printer()
        self.printer.ps = self.ps
        self.owner = SimpleNamespace(printer=self.printer)
        m2k.INSTALLED = True

    def _reset(self):
        m2k.INSTALLED = False
        m2k._ACTIVE.clear()
        tool.configure(slot=None, udisk=None, transport=None)

    def _events(self):
        path = (self.udisk / "sonicpad" / "state" /
                "print-events-slot2.jsonl")
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(
            encoding="utf-8").splitlines() if line]

    def test_lifecycle_edge_triggered_and_key_mapping(self):
        m2k.on_connect(self.printer)
        self.printer.send_event("klippy:ready")
        m2k.emit_for_owner(self.owner, "print_start")
        m2k.emit_for_owner(self.owner, "print_start")  # resume re-entry
        m2k.emit_for_owner(self.owner, "print_pause", source="pause")
        m2k.emit_for_owner(self.owner, "print_pause", source="m600")
        m2k.emit_for_owner(self.owner, "print_resume", source="resume")
        self.ps.total_duration = 90.0
        self.ps.print_duration = 80.0
        self.ps.filament_used = 7.0
        m2k.emit_for_owner(self.owner, "print_complete")
        # A second completion without an active print is ignored (no false
        # completion/duplicate job summary).
        m2k.emit_for_owner(self.owner, "print_complete")
        events = self._events()
        kinds = [e["kind"] for e in events]
        self.assertEqual(kinds.count("print_start"), 1)
        self.assertIn("local_log", kinds)
        self.assertEqual([e["code"] for e in events if e["kind"] ==
                          "print_pause"], ["key601", None])
        self.assertEqual([e["code"] for e in events if e["kind"] ==
                          "print_resume"], ["key602"])
        complete = [e for e in events if e["kind"] == "print_complete"]
        self.assertEqual(len(complete), 1)
        self.assertEqual(complete[0]["code"], "key701")
        self.assertIn("compressed_key701", complete[0]["data"])
        self.assertIn("part.gcode", complete[0]["data"]["print"]["jobs"][0]
                      ["filename"])
        # New active print -> explicit error/cancel summaries; idle cancel only
        # emits an acknowledgement and never a 701 summary.
        m2k.emit_for_owner(self.owner, "print_start")
        self.ps.state = "error"
        m2k.emit_for_owner(self.owner, "print_error", error="key341 bad")
        m2k.emit_for_owner(self.owner, "print_cancel")
        m2k.emit_for_owner(self.owner, "print_start")
        m2k.emit_for_owner(self.owner, "print_cancel")
        events = self._events()
        self.assertEqual([e["data"]["status"] for e in events
                          if e["kind"] == "print_error"], ["error"])
        self.assertEqual([e["data"]["status"] for e in events
                          if e["kind"] == "print_cancel"], ["cancelled"])
        self.assertIn("print_cancel_ack", [e["kind"] for e in events])
        # Recovery abort is a distinct local event, not a fake 701 summary.
        m2k.emit_for_owner(self.owner, "print_start")
        m2k.emit_for_owner(self.owner, "recovery_abort", stage="config",
                           reason="changed")
        self.assertEqual(self._events()[-1]["kind"], "recovery_abort")
        self.assertIsNone(self._events()[-1]["code"])
        # Status reports explicit local-only/cloud-disabled state.
        self.printer.send_event("klippy:shutdown")
        self.printer.send_event("klippy:disconnect")
        self.assertIn("disconnect",
                      [e["message"] for e in self._events()
                       if e["kind"] == "local_log"])
        status = json.loads((self.udisk / "sonicpad" / "state" /
                             "klipper-m2-slot2.json").read_text(
                                 encoding="utf-8"))
        self.assertEqual(status["schema"], m2k.STATUS_SCHEMA)
        self.assertTrue(status["local_only"])
        self.assertFalse(status["external_network"])
        self.assertEqual(status["capabilities"]["cloud"]["external_transport"],
                         "disabled")

    def test_patch_hooks_emit_local_diagnostic_events(self):
        class Runout:
            def _runout_event_handler(self, eventtime):
                return "orig"

        class Probe:
            def probe_calibrate_finalize(self, mpresult):
                return None

        class Mesh:
            class Z:
                def get_probed_matrix(self):
                    return [[1.0, 2.0], [3.0, 4.0]]

            def __init__(self):
                self.bedmesh = SimpleNamespace(get_mesh=lambda: self.Z())

            def save_profile(self, prof_name):
                return None

        class GCode:
            def _respond_error(self, msg):
                return "resp"

        self.printer.objects = {"print_stats": self.ps}
        runout = Runout()
        runout.printer = self.printer
        m2k._patch_filament(SimpleNamespace(RunoutHelper=Runout))
        self.assertEqual(runout._runout_event_handler(0.0), "orig")
        probe = Probe()
        probe.printer = self.printer
        probe.probe_calibrate_info = (
            SimpleNamespace(bed_z=0.2), [0.0, 0.0, 1.5])
        m2k._patch_probe(SimpleNamespace(ProbeCommandHelper=Probe))
        probe.probe_calibrate_finalize(
            SimpleNamespace(bed_z=0.1))
        mesh = Mesh()
        mesh.printer = self.printer
        m2k._patch_bed_mesh(SimpleNamespace(ProfileManager=Mesh))
        mesh.save_profile("default")
        gcode = GCode()
        gcode.printer = self.printer
        m2k._patch_gcode(SimpleNamespace(GCodeDispatch=GCode))
        self.assertEqual(gcode._respond_error("key341 quality"), "resp")
        events = self._events()
        self.assertEqual([e["code"] for e in events],
                         ["key605", "key607", "key606", "key341"])
        self.assertAlmostEqual(events[1]["data"]["z_offset"], 1.6)
        self.assertIn("1.000000, 2.000000", events[2]["data"]["points"])

    def test_capabilities_explicitly_block_missing_hardware_and_ai(self):
        base = Path(self.tmp.name) / "udisk"
        dev = Path(self.tmp.name) / "dev"
        dev.mkdir()
        base.mkdir()
        caps = m2k.capabilities(udisk=base, dev_root=dev, path_env="")
        self.assertEqual(caps["lida"]["mode"], "not_configured")
        self.assertEqual(caps["slr"]["mode"], "unavailable")
        self.assertEqual(caps["camera"]["mode"], "unavailable")
        self.assertEqual(caps["cloud"]["external_transport"], "disabled")
        (base / ".crealityprint").mkdir()
        (base / ".crealityprint" / "lida_config.yaml").write_text(
            "first_layer_switch: true\nflow_switch: true\n"
            "is_error_pause: true\n", encoding="utf-8")
        caps = m2k.capabilities(udisk=base, dev_root=dev, path_env="")
        self.assertEqual(caps["lida"]["mode"], "unavailable")
        self.assertFalse(caps["lida"]["auto_pause_enabled"])
        (dev / "ttyLaser").touch()
        (dev / "video0").touch()
        (base / ".crealityprint" / "slr_camera.yaml").write_text(
            "1: {enable: true}\n", encoding="utf-8")
        caps = m2k.capabilities(udisk=base, dev_root=dev, path_env="")
        self.assertEqual(caps["lida"]["mode"], "blocked")
        self.assertFalse(caps["lida"]["auto_pause_enabled"])
        self.assertEqual(caps["slr"]["mode"], "blocked")
        self.assertFalse(caps["slr"]["motion_injection"])
        self.assertFalse(caps["timelapse"]["motion_injection"])
        self.assertEqual(caps["camera"]["mode"],
                         "device_present_unverified")


@unittest.skipUnless(
    Path("/root/phase3h-rc7-build/lab/releases/rc7/klipper/klippy").is_dir(),
    "pinned RC7 Klipper source not available")
class KlipperLifecycleIntegrationTests(unittest.TestCase):
    def setUp(self):
        import test_phase3m1_safety as m1
        self.m1 = m1
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.udisk = Path(self.tmp.name) / "UDISK"
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(self.udisk)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.old_meta = list(sys.meta_path)
        self.addCleanup(self._restore)
        tool.configure(slot=None, udisk=None, transport=None)
        m2k.INSTALLED = False
        m2k._ACTIVE.clear()
        m2k.install()

    def _restore(self):
        sys.meta_path[:] = self.old_meta
        m2k.INSTALLED = False
        m2k._ACTIVE.clear()
        for name in list(sys.modules):
            if name == "extras" or name.startswith("extras."):
                if name == "extras.tool":
                    sys.modules.pop(name, None)
        tool.configure(slot=None, udisk=None, transport=None)

    def test_pinned_klipper_work_handler_emits_start_and_complete_once(self):
        h = self.m1.Harness(self.tmp.name)
        h.build()
        self.addCleanup(h.close)
        h.printer.send_event("klippy:ready")
        h.open_file()
        self.assertEqual(h.vsd.work_handler(0.0), h.reactor.NEVER)
        self.assertEqual(h.ps.state, "complete")
        path = (self.udisk / "sonicpad" / "state" /
                "print-events-slot2.jsonl")
        events = [json.loads(x) for x in path.read_text(
            encoding="utf-8").splitlines() if x]
        kinds = [e["kind"] for e in events]
        self.assertEqual(kinds.count("print_start"), 1)
        self.assertEqual(kinds.count("print_complete"), 1)
        self.assertIn("printer_ready", [e["message"] for e in events])
        complete = [e for e in events if e["kind"] == "print_complete"][0]
        self.assertEqual(complete["code"], "key701")
        self.assertIn("part.gcode", complete["data"]["print"]["jobs"][0]
                      ["filename"])

    def test_config_closure_change_rejects_recovery(self):
        h = self.m1.Harness(self.tmp.name)
        h.build()
        self.addCleanup(h.close)
        extra = h.root / "cx_extra.cfg"
        extra.write_text("[gcode_macro PAUSE]\nrename_existing: PAUSE_BASE\n"
                         "gcode:\n  PAUSE_BASE\n", encoding="utf-8")
        with h.config_path.open("a", encoding="utf-8") as fh:
            fh.write("\n[include cx_extra.cfg]\n")
        manifest = h.write_checkpoint(5)
        self.assertEqual(len(manifest["config"]["closure_sha256"]), 64)
        valid = self.m1.compat._validate_checkpoint(h.vsd, 0.0)
        self.assertTrue(valid["ok"], valid)
        extra.write_text(extra.read_text(encoding="utf-8") +
                         "[gcode_macro HOMING_OVERRIDE]\ngcode:\n  G28\n",
                         encoding="utf-8")
        changed = self.m1.compat._validate_checkpoint(h.vsd, 0.0)
        self.assertFalse(changed["ok"])
        self.assertEqual(changed["stage"], "config")
        extra.unlink()
        missing = self.m1.compat._validate_checkpoint(h.vsd, 0.0)
        self.assertFalse(missing["ok"])
        self.assertIn(missing["stage"], ("validation", "config"))

    def test_config_closure_rejects_recursive_or_conflicting_config(self):
        h = self.m1.Harness(self.tmp.name)
        h.build()
        self.addCleanup(h.close)
        extra = h.root / "cx_extra.cfg"
        with h.config_path.open("a", encoding="utf-8") as fh:
            fh.write("\n[include cx_extra.cfg]\n")
        extra.write_text("[include printer.cfg]\n", encoding="utf-8")
        h.write_policy()
        h.prepare_state_before_boundary(5)
        with self.assertRaises(self.m1.compat.RecoveryError):
            self.m1.compat._capture_checkpoint(h.vsd, 0.0)
        extra.write_text("[printer]\nkinematics: delta\n", encoding="utf-8")
        with self.assertRaises(self.m1.compat.RecoveryError):
            self.m1.compat._capture_checkpoint(h.vsd, 0.0)


def _make_fake_history_module():
    class Cursor:
        def __init__(self, value):
            self.value = value

        async def fetchone(self):
            return (self.value,)

    class Table:
        def __init__(self):
            self.calls = []

        async def execute(self, sql, values):
            self.calls.append((sql, list(values)))
            return Cursor(7)

    class Server:
        port = 7126

        def __init__(self):
            self.endpoints = {}
            self.table = Table()

        def register_endpoint(self, path, method, handler):
            self.endpoints[path] = (method, handler)

    class Request:
        def __init__(self, before=-1, since=-1):
            self.values = {"before": before, "since": since}

        def get_float(self, name, default=-1):
            return self.values.get(name, default)

        def get_int(self, name, default=0):
            return default

        def get_str(self, name, default=""):
            return default

    class History:
        def __init__(self, config):
            self.server = config.get_server()
            self.history_table = self.server.table
            self.job_totals = {"total_print_time": 125.0}
            self.server.register_endpoint(
                "/server/history/list", "GET", self._handle_jobs_list)

        async def _handle_jobs_list(self, web_request):
            return {"count": 2, "jobs": [
                {"job_id": "000001", "filename": "a.gcode"},
                {"job_id": "000002", "filename": "b.gcode"}]}

        async def component_init(self):
            return {"component": "ready"}

        async def finish_job(self, status, pstats):
            self.job_totals["total_print_time"] += 60.0
            return None

        async def _handle_job_total_reset(self, web_request):
            self.job_totals["total_print_time"] = 0.0
            return {}

    module = SimpleNamespace(
        HIST_TABLE="job_history", RequestType=SimpleNamespace(GET="GET"),
        History=History)
    return module, Server, Request


class MoonrakerHistoryCompatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.udisk = Path(self.tmp.name) / "UDISK"
        self.env = mock.patch.dict(os.environ, {
            "SONICPAD_UDISK": str(self.udisk)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_list_objs_alias_and_stock_count_semantics(self):
        module, Server, Request = _make_fake_history_module()
        self.assertTrue(m2m.patch_history_module(module))
        self.assertFalse(m2m.patch_history_module(module))
        server = Server()
        config = SimpleNamespace(get_server=lambda: server)
        history = module.History(config)
        self.assertIn("/server/history/list", server.endpoints)
        self.assertIn("/server/history/list_objs", server.endpoints)
        list_result = asyncio.run(history._handle_jobs_list(
            Request(before=500.0, since=100.0)))
        self.assertEqual(list_result["count"], 7)
        self.assertEqual(len(list_result["jobs"]), 2)
        list_objs_handler = server.endpoints["/server/history/list_objs"][1]
        objs_result = asyncio.run(list_objs_handler(Request()))
        self.assertEqual(objs_result["count"], 7)
        self.assertEqual(objs_result["jobs"], list_result["jobs"])
        count_sql, count_values = server.table.calls[-1]
        self.assertIn("COUNT(*)", count_sql)
        self.assertIn("instance_id", count_sql)
        # finish_job writes the derived legacy per-slot totaltime mirror
        # (125 + 60 seconds -> 3 whole active-print minutes), atomically.
        asyncio.run(history.finish_job("completed", {}))
        mirror = self.udisk / ".crealityprint" / "printer2_totaltime"
        self.assertEqual(mirror.read_text(encoding="ascii"), "3")
        asyncio.run(history.component_init())
        self.assertEqual(mirror.read_text(encoding="ascii"), "3")

    def test_totaltime_mirror_per_slot_and_invalid_inputs(self):
        self.assertEqual(m2m.write_totaltime_mirror(
            3, {"total_print_time": 3599}, self.udisk), 59)
        self.assertEqual((self.udisk / ".crealityprint" /
                          "printer3_totaltime").read_text(encoding="ascii"),
                         "59")
        self.assertIsNone(m2m.write_totaltime_mirror(
            0, {"total_print_time": 1}, self.udisk))
        self.assertIsNone(m2m.write_totaltime_mirror(
            2, {"total_print_time": -1}, self.udisk))
        self.assertFalse((self.udisk / ".crealityprint" /
                          "printer2_totaltime").exists())

    def test_count_query_on_real_sqlite_job_history_fixture(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute(
            "CREATE TABLE job_history ("
            "job_id INTEGER PRIMARY KEY ASC, user TEXT NOT NULL, "
            "filename TEXT, status TEXT NOT NULL, start_time REAL NOT NULL, "
            "end_time REAL, print_duration REAL NOT NULL, "
            "total_duration REAL NOT NULL, filament_used REAL NOT NULL, "
            "metadata TEXT, auxiliary_data TEXT NOT NULL, "
            "instance_id TEXT NOT NULL)")
        rows = [
            (1, "No User", "a.gcode", "completed", 100, 200, 90, 100, 1,
             "{}", "[]", "default"),
            (2, "No User", "b.gcode", "completed", 300, 400, 90, 100, 1,
             "{}", "[]", "default"),
            (3, "No User", "c.gcode", "completed", 500, 600, 90, 100, 1,
             "{}", "[]", "default"),
            (4, "No User", "d.gcode", "completed", 120, 220, 90, 100, 1,
             "{}", "[]", "other"),
        ]
        conn.executemany(
            "INSERT INTO job_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.commit()

        class Cursor:
            def __init__(self, cur):
                self.cur = cur

            async def fetchone(self):
                return self.cur.fetchone()

        class Table:
            async def execute(self, sql, values):
                return Cursor(conn.execute(sql, values))

        class Request:
            def __init__(self, before=-1, since=-1):
                self.values = {"before": before, "since": since}

            def get_float(self, name, default=-1):
                return self.values.get(name, default)

        module = SimpleNamespace(HIST_TABLE="job_history")
        history = SimpleNamespace(history_table=Table())
        count = asyncio.run(m2m._count_history_jobs(
            history, Request(before=450.0, since=50.0), module))
        self.assertEqual(count, 2)
        count = asyncio.run(m2m._count_history_jobs(
            history, Request(), module))
        self.assertEqual(count, 3)


class MoonrakerTimelapseCompatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.frames = Path(self.tmp.name) / "frames"
        self.out = Path(self.tmp.name) / "out"
        self.frames.mkdir()
        self.out.mkdir()
        frames_root = self.frames
        out_root = self.out
        for idx in (1, 2, 3):
            (self.frames / ("frame%06d.jpg" % idx)).write_bytes(
                b"\xff\xd8\xff\xd9")

        class FakeTimelapse:
            def __init__(self):
                self.temp_dir = str(frames_root) + "/"
                self.out_dir = str(out_root) + "/"
                self.config = {"time_format_code": "%Y%m%d_%H%M"}
                self.saveisrunning = False
                self.framecount = 0
                self.klippy_apis = SimpleNamespace(
                    query_objects=self._query)

            async def _query(self, *args, **kwargs):
                return {"print_stats": {"filename": "part.gcode"}}

        self.module = SimpleNamespace(Timelapse=FakeTimelapse)
        self.assertTrue(m2m.patch_timelapse_module(self.module))
        self.assertFalse(m2m.patch_timelapse_module(self.module))
        self.inst = FakeTimelapse()

    def test_saveframes_fixed_nameerror_and_zip_contents(self):
        result = asyncio.run(self.inst.saveFramesZip())
        self.assertEqual(result["status"], "finished")
        self.assertIn("zipfile", result)
        path = self.out / result["zipfile"]
        self.assertTrue(path.is_file())
        names = sorted(zipfile.ZipFile(path).namelist())
        self.assertEqual(names, ["frame000001.jpg", "frame000002.jpg",
                                 "frame000003.jpg"])
        self.assertFalse(self.inst.saveisrunning)
        self.assertRegex(result["zipfile"],
                         r"^timelapse_part\.gcode_\d{8}_\d{4}_frames\.zip$")

    def test_saveframes_skip_running_and_error_cleanup(self):
        for path in self.frames.iterdir():
            path.unlink()
        self.assertEqual(asyncio.run(self.inst.saveFramesZip())["status"],
                         "skipped")
        (self.frames / "frame000001.jpg").write_bytes(b"x")
        self.inst.saveisrunning = True
        self.assertEqual(asyncio.run(self.inst.saveFramesZip())["status"],
                         "running")
        self.inst.saveisrunning = False
        blocker = Path(self.tmp.name) / "not_a_dir"
        blocker.write_text("x", encoding="utf-8")
        self.inst.out_dir = str(blocker)
        result = asyncio.run(self.inst.saveFramesZip())
        self.assertEqual(result["status"], "error")
        self.assertFalse(self.inst.saveisrunning)


class IntegrationWiringTests(unittest.TestCase):
    def test_installers_and_sitecustomize_wire_phase3m2(self):
        self.assertTrue(mhotfix.M2_COMPAT_REL.endswith(
            "phase3m2_klipper_compat.py"))
        self.assertTrue(mhotfix.M2_TOOL_REL.endswith("phase3m2_tool.py"))
        self.assertIn("phase3m2_klipper_compat",
                      (HERE / "phase3m_klipper_sitecustomize.py").read_text(
                          encoding="utf-8"))
        self.assertIn("phase3m2_moonraker_compat",
                      (HERE / "phase3k_moonraker_sitecustomize.py").read_text(
                          encoding="utf-8"))
        self.assertIn("phase3m2_moonraker_compat.py",
                      (HERE / "phase3k_multiprinter_hotfix.py").read_text(
                          encoding="utf-8"))
        self.assertIn("phase3m2_klipper_compat.py",
                      (HERE / "phase3m_compat_hotfix.py").read_text(
                          encoding="utf-8"))

    def test_extras_tool_import_alias_uses_local_module(self):
        old_meta = list(sys.meta_path)
        self.addCleanup(lambda: (sys.meta_path.__setitem__(
            slice(None), old_meta)))
        sys.modules.pop("extras.tool", None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        extras = Path(tmp.name) / "extras"
        extras.mkdir()
        (extras / "__init__.py").write_text("", encoding="utf-8")
        old_path = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), old_path))
        sys.path.insert(0, tmp.name)
        old_installed = m2k.INSTALLED
        self.addCleanup(lambda: setattr(m2k, "INSTALLED", old_installed))
        m2k.install()
        try:
            import extras.tool as compat_tool
            self.assertIs(compat_tool, tool)
            self.assertTrue(callable(compat_tool.reportInformation))
        finally:
            for name in list(sys.modules):
                if name == "extras" or name.startswith("extras."):
                    sys.modules.pop(name, None)


@unittest.skipUnless(STOCK_ROOT.is_dir() and RC7_BASE.is_dir(),
                     "preserved stock/RC7 rootfs unavailable")
class StockContractEvidenceTests(unittest.TestCase):
    def _hash(self, path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def test_stock_backend_history_and_camera_assets_preserved(self):
        stock_backend = (STOCK_ROOT / "usr/share/klipper-brain/CrealityPrint")
        rc7_backend = RC7_BASE / "usr/share/klipper-brain/CrealityPrint"
        for rel in ("printer/cxprinter.cpython-37.so",
                    "control/models.cpython-37.so",
                    "time_lapse/models.cpython-37.so",
                    "plugins/first_laser_detect.cpython-37.so"):
            self.assertEqual(self._hash(stock_backend / rel),
                             self._hash(rc7_backend / rel), rel)
        for rel in ("usr/bin/capture", "usr/bin/gphoto2"):
            self.assertEqual(self._hash(STOCK_ROOT / rel),
                             self._hash(RC7_BASE / rel), rel)
        # The stock backend explicitly calls the missing history alias.
        cx = (stock_backend / "printer/cxprinter.cpython-37.so").read_bytes()
        self.assertIn(b"/server/history/list_objs", cx)
        # Camera/LIDA backend routes remain in the preserved RC7 nginx config.
        nginx = (RC7_BASE / "etc/nginx/nginx.conf").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("/time_lapse", nginx)
        self.assertIn("/control", nginx)
        self.assertIn("/webcam", nginx)
        for cfg in ("printer_config/timelapse.cfg",
                    "printer_config2/timelapse.cfg",
                    "printer_config3/timelapse.cfg",
                    "printer_config4/timelapse.cfg"):
            self.assertTrue((STOCK_ROOT / "usr/share/klipper-brain" / cfg).is_file())
            self.assertTrue((RC7_BASE / "usr/share/klipper-brain" / cfg).is_file())
        self.assertFalse((RC7_BASE / "usr/share/klipper-brain/CrealityPrint" /
                          "plugins/ai_app_laser.cpython-37.so").exists())
        self.assertFalse((RC7_BASE / "usr/share/klipper-brain/CrealityPrint" /
                          "plugins/orbbec.cpython-37.so").exists())

    def test_stock_ui_contracts_and_moonraker_timelapse_identity(self):
        js = STOCK_ROOT / "usr/share/fluidd-pad/js"
        app = (js / "app.45351586.js").read_text(
            encoding="utf-8", errors="replace")
        for needle in ("server.history.list", "server.history.totals",
                       "server.history.delete_job"):
            self.assertIn(needle, app)
        chunk3 = (js / "chunk-3afc44a0.eef27586.js").read_text(
            encoding="utf-8", errors="replace")
        for needle in ("/time_lapse/time_lapse/", "get_config_params",
                       "set_config_params"):
            self.assertIn(needle, chunk3)
        chunkb = (js / "chunk-b0c0061e.93045042.js").read_text(
            encoding="utf-8", errors="replace")
        for needle in ("get_slr_camera_config", "set_slr_camera_config"):
            self.assertIn(needle, chunkb)
        chunkc = (js / "chunk-c74a81b8.c794a29c.js").read_text(
            encoding="utf-8", errors="replace")
        for needle in ("get_lida_config", "set_lida_config",
                       "lida_flow_detect"):
            self.assertIn(needle, chunkc)
        stock_tl = STOCK_ROOT / "usr/share/moonraker/moonraker/components/timelapse.py"
        rc7_tl = RC7_BASE / "usr/share/moonraker/moonraker/components/timelapse.py"
        # The component is stock-identical (and therefore retains the fixed
        # saveframes NameError until the Phase 3M.2 compatibility patch runs).
        if rc7_tl.is_file():
            self.assertEqual(self._hash(stock_tl), self._hash(rc7_tl))
        self.assertIn(b"filename_extend", stock_tl.read_bytes())
        # Pinned RC7 upstream VirtualSD contains no stock capture/LIDA hooks.
        rel_vsd = (RC7_RELEASE / "klipper/klippy/extras/virtual_sdcard.py")
        if rel_vsd.is_file():
            text = rel_vsd.read_text(encoding="utf-8", errors="replace")
            for needle in ("lida_detect", "check_slr_camera",
                           "timelapse_move"):
                self.assertNotIn(needle, text)


if __name__ == "__main__":
    unittest.main()
