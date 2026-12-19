#!/usr/bin/env python3
"""Simulated Moonraker + webcam for the isolated SonicPad integration test.

This is a MOCK: it does not talk to Klipper, hardware or the real printer.
It provides the subset of Moonraker HTTP/WebSocket responses that the vendor
fluidd-pad frontend needs to render and navigate, so that the original
frontend + original Django backend + experimental Qt shell can be exercised
together without any hardware.
"""
import asyncio, json, time, base64, sys
from aiohttp import web, WSMsgType

T0 = time.time()
SIM_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")

SERVER_INFO = {
    "klippy_connected": True,
    "klippy_state": "ready",
    "components": ["history", "webcam", "machine", "file_manager", "authorization",
                   "klippy_apis", "shell_command", "update_manager", "announcements",
                   "job_queue", "database", "data_store", "proc_stats", "power"],
    "moonraker_version": "v0.10.0-sim",
    "api_version": ["1.0", "1.0.0", "1.0.0-sim"],
    "websocket_count": 1,
    "missing_klippy_requirements": [],
    "failed_components": [],
}

PRINTER_INFO = {
    "state": "ready",
    "state_message": "Printer is ready (simulated)",
    "hostname": "spad-sim",
    "software_version": "v0.13.0-sim",
    "cpu_info": "ARMv8 simulated",
    "klipper_path": "/usr/share/klipper",
    "python_path": "/usr/share/klippy-env/bin/python",
    "log_file": "/tmp/klippy.log",
    "config_file": "/mnt/UDISK/printer_config/printer.cfg",
}

SYSTEM_INFO = {
    "system_info": {
        "cpu_info": "ARMv8 Processor (simulated)",
        "cpu_count": 4,
        "cpu_desc": "simulated",
        "mem_total": 990000,
        "mem_available": 700000,
        "python_version": "3.7.8",
        "distribution": "Debian GNU/Linux 12 (bookworm)",
        "virtualized": True,
        "service_state": {"moonraker": {"active_state": "active", "sub_state": "running"}},
        "websocket_port": 7125,
        "instance_id": "sim-instance",
    }
}

OBJECTS = ["webhooks", "motion_report", "print_stats", "virtual_sdcard", "display_status",
           "heaters", "extruder", "heater_bed", "toolhead", "gcode_move", "fan",
           "idle_timeout", "save_variables", "temperature_host", "temperature_sensor host"]

def status_for(obj):
    d = {
        "webhooks": {"state": "ready", "state_message": ""},
        "motion_report": {"live_position": [0, 0, 0, 0], "live_velocity": 0, "live_extruder_velocity": 0},
        "print_stats": {"filename": "", "total_duration": 0, "print_duration": 0, "filament_used": 0,
                        "state": "standby", "message": ""},
        "virtual_sdcard": {"file_path": None, "is_active": False, "progress": 0, "file_position": 0,
                           "file_size": 0, "is_paused": False},
        "display_status": {"progress": 0, "message": ""},
        "heaters": {"available_heaters": ["extruder", "heater_bed"], "available_sensors": ["extruder", "heater_bed"]},
        "extruder": {"temperature": 25.0, "target": 0.0, "power": 0.0, "can_extrude": False},
        "heater_bed": {"temperature": 25.0, "target": 0.0, "power": 0.0},
        "toolhead": {"homed_axes": "xyz", "axis_minimum": [-10, -10, -10, -10],
                     "axis_maximum": [310, 310, 310, 50], "position": [0, 0, 0, 0],
                     "max_velocity": 300, "max_accel": 3000, "max_accel_to_decel": 1500,
                     "square_corner_velocity": 5.0},
        "gcode_move": {"speed_factor": 1.0, "extrude_factor": 1.0, "absolute_coordinates": True,
                       "absolute_extrude": True, "homing_origin": [0, 0, 0, 0],
                       "gcode_position": [0, 0, 0, 0], "position": [0, 0, 0, 0]},
        "fan": {"speed": 0.0, "rpm": 0},
        "idle_timeout": {"state": "Idle", "printing_time": 0},
        "save_variables": {"variables": {}},
        "temperature_host": {"temperature": 45.0},
        "temperature_sensor host": {"temperature": 45.0},
    }
    return dict(d.get(obj, {}))

def rpc_result(method, params):
    if method == "server.info":
        return SERVER_INFO
    if method == "printer.info":
        return PRINTER_INFO
    if method == "machine.system_info":
        return SYSTEM_INFO
    if method == "machine.proc_stats":
        return {"proc_stats": {}, "system_uptime": T0 and int(time.time() - T0) + 1000}
    if method == "printer.objects.list":
        return {"objects": OBJECTS}
    if method in ("printer.objects.query", "printer.objects.subscribe"):
        objs = (params or {}).get("objects") or {}
        return {"eventtime": time.time(), "status": {k: status_for(k) for k in objs}}
    if method == "server.history.list":
        return {"jobs": [], "count": 0}
    if method == "server.history.totals":
        return {"jobs": 0, "files": 0, "filament_used": 0, "print_duration": 0, "total_duration": 0}
    if method == "server.files.list":
        return []
    if method == "server.files.get_directory":
        return {"dirs": [], "files": [], "disk_usage": {}, "root_info": {"name": "gcodes", "permissions": "rw"}}
    if method == "server.files.metadata":
        return {}
    if method == "server.config":
        return {"config": {"server": {"host": "0.0.0.0", "port": 7125, "gcode_store_size": 1000,
                                      "temperature_store_size": 1200, "max_upload_size": 0, "max_queue_size": 0},
                           "printer": {"kinematics": "cartesian", "max_velocity": 300, "max_accel": 3000},
                           "authorization": {"enabled": True, "force_logins": False}}}
    if method == "server.temperature_store":
        return {"temperature_store": {"extruder": {"temperature": [25.0], "target": [0.0]},
                                      "heater_bed": {"temperature": [25.0], "target": [0.0]}}}
    if method == "machine.update.status":
        return {"version_info": {}, "busy": False, "github_rate_limit": {}, "github_requests_remaining": 0,
                "github_rate_limit_reset": 0, "refresh": False}
    if method == "machine.device_power.devices":
        return {"devices": []}
    if method == "machine.device_power.status":
        return {}
    if method == "printer.query_endstops.status":
        return {"x": "open", "y": "open", "z": "open"}
    if method in ("printer.gcode.help",):
        return {}
    if method in ("printer.gcode.script", "printer.print.start", "printer.print.pause",
                  "printer.print.resume", "printer.print.cancel", "printer.restart",
                  "printer.firmware_restart", "printer.emergency_stop", "printer.breakheater",
                  "machine.reboot", "machine.shutdown", "server.restart",
                  "machine.services.restart", "machine.device_power.on", "machine.device_power.off",
                  "machine.update.client", "machine.update.klipper", "machine.update.moonraker",
                  "machine.update.system", "machine.update.recover"):
        return "ok"
    if method in ("server.database.post_item",):
        return {}
    return {}

async def moonraker_ws(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    async def pinger():
        # The frontend's socket watchdog treats silence as a lost connection;
        # real Moonraker emits frequent notifications, so simulate that.
        try:
            while not ws.closed:
                await asyncio.sleep(1.0)
                await ws.send_json({"jsonrpc": "2.0", "method": "notify_proc_stat_update",
                                    "params": [{"moonraker_stats": {"time": time.time(),
                                                                    "cpu_usage": 0.0,
                                                                    "mem_usage": 0.0},
                                                "throttled_state": {"bits": 0, "flags": []}}]})
        except Exception:
            pass

    ping_task = asyncio.create_task(pinger())

    async for msg in ws:
        if msg.type != WSMsgType.TEXT:
            continue
        try:
            req = json.loads(msg.data)
        except Exception:
            continue
        mid = req.get("id")
        method = req.get("method", "")
        print("WS", method, json.dumps(req.get("params", {}))[:300], flush=True)
        try:
            result = rpc_result(method, req.get("params"))
            await ws.send_json({"jsonrpc": "2.0", "result": result, "id": mid})
            if method == "printer.objects.subscribe":
                # Fluidd expects an initial status update notification.
                status = result.get("status", {})
                await ws.send_json({"jsonrpc": "2.0", "method": "notify_status_update",
                                    "params": [status, result.get("eventtime", time.time())]})
        except Exception as e:
            await ws.send_json({"jsonrpc": "2.0", "error": {"code": 500, "message": str(e)}, "id": mid})
    return ws

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
}

def json_response(data, status=200):
    return web.json_response(data, status=status, headers=CORS)

def moonraker_http_app():
    app = web.Application()
    app.router.add_get("/websocket", moonraker_ws)

    async def generic(request):
        path = request.path
        print("HTTP", request.method, path, request.query_string, flush=True)
        if request.method == "OPTIONS":
            return web.Response(status=204, headers=CORS)
        if path == "/server/info":
            return json_response({"result": SERVER_INFO})
        if path == "/printer/info":
            return json_response({"result": PRINTER_INFO})
        if path == "/machine/system_info":
            return json_response({"result": SYSTEM_INFO})
        if path == "/machine/proc_stats":
            return json_response({"result": {"proc_stats": {}, "system_uptime": 1000}})
        if path == "/server/config":
            return json_response({"result": {"config": {
                "server": {"host": "0.0.0.0", "port": 7125, "gcode_store_size": 1000,
                           "temperature_store_size": 1200, "max_upload_size": 0, "max_queue_size": 0},
                "printer": {"kinematics": "cartesian", "max_velocity": 300, "max_accel": 3000},
                "authorization": {"enabled": True, "force_logins": False}}}})
        if path == "/server/history/list":
            return json_response({"result": {"jobs": [], "count": 0}})
        if path == "/server/history/totals":
            return json_response({"result": {"jobs": 0, "files": 0, "filament_used": 0,
                                             "print_duration": 0, "total_duration": 0}})
        if path == "/printer/objects/list":
            return json_response({"result": {"objects": OBJECTS}})
        if path == "/printer/query_endstops/status":
            return json_response({"result": {"x": "open", "y": "open", "z": "open"}})
        if path.startswith("/printer/objects/query"):
            return json_response({"result": {"eventtime": time.time(), "status": {"extruder": status_for("extruder"),
                                                                                  "heater_bed": status_for("heater_bed")}}})
        if path == "/server/database/item":
            return json_response({"result": {"namespace": request.query.get("namespace"),
                                             "key": request.query.get("key"), "value": None}})
        if path.startswith("/server/files/"):
            if request.method == "POST":
                return json_response({"result": {"item": {"path": "sim.gcode", "size": 0}, "action": "create_file"}})
            return json_response({"result": [] if path.endswith("/list") else {}})
        if path.startswith("/access/"):
            if path == "/access/user":
                return json_response({"result": {"username": "sim", "roles": ["*"]}})
            if path in ("/access/oneshot_token", "/access/login"):
                return json_response({"result": "sim-token"})
            return json_response({"result": {"username": "sim", "roles": ["*"]}})
        if path.startswith("/api/"):
            return json_response({"code": 0, "msg": "simulated", "data": {}})
        # harmless fallback
        return json_response({"result": {}})

    app.router.add_route("*", "/{tail:.*}", generic)
    return app

def webcam_app():
    app = web.Application()

    async def handler(request):
        if request.path.endswith("input_0.json"):
            return web.json_response({"rotate": "0"})
        action = request.query.get("action", "")
        if action == "snapshot" or request.path != "/":
            return web.Response(body=SIM_PNG, content_type="image/png")
        # root page (mjpg-streamer style)
        return web.Response(body=SIM_PNG, content_type="image/png")

    app.router.add_route("*", "/{tail:.*}", handler)
    return app

async def main():
    runners = []
    m = web.AppRunner(moonraker_http_app())
    await m.setup()
    runners.append(m)
    await web.TCPSite(m, "0.0.0.0", 7125).start()
    c = web.AppRunner(webcam_app())
    await c.setup()
    runners.append(c)
    await web.TCPSite(c, "0.0.0.0", 8080).start()
    print("MOCK ready: moonraker :7125 webcam :8080", flush=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
