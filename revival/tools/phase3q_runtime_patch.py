#!/usr/bin/env python3
"""RC10 packaged Moonraker upload/print contract patch.

The stock Moonraker upload handler silently swallows a start-print failure and
returns HTTP 201 with ``print_started:false``.  OrcaSlicer/OctoPrint users see
a successful upload and no print.  RC10 keeps upload-only behaviour unchanged,
but when a print was explicitly requested and not started/queued, returns a
409 JSON error naming the effective slot and the underlying start error.  It
also reports the effective slot on every gcode upload.
"""
from pathlib import Path

OLD = '''        started: bool = False
        queued: bool = False
        if upload_info['start_print']:
            user: Optional[UserInfo] = upload_info.get("user")
            if can_start:
                kapis: APIComp = self.server.lookup_component('klippy_apis')
                try:
                    await kapis.start_print(upload_info['filename'], user=user)
                except self.server.error:
                    # Attempt to start print failed
                    pass
                else:
                    started = True
            if self.queue_gcodes and not started:
                job_queue: JobQueue = self.server.lookup_component('job_queue')
                await job_queue.queue_job(
                    upload_info['filename'], check_exists=False, user=user)
                queued = True
        self.fs_observer.on_item_create("gcodes", upload_info["dest_path"])
        result = dict(self._sched_changed_event(
            "create_file", "gcodes", upload_info["dest_path"],
            immediate=upload_info["is_link"]
        ))
        result.update({"print_started": started, "print_queued": queued})
        return result
'''

NEW = '''        started: bool = False
        queued: bool = False
        start_error: str = ""
        # Per-instance identity: print-start must be attributed to the slot
        # that received this upload.  Never redirect an ambiguous/wrong-slot
        # request to another printer.
        slot = 1
        try:
            cfg_path = str(self.server.get_app_args().get("config_file", "") or "")
            parts = cfg_path.replace("\\\\", "/").split("/")
            parent = parts[-2] if len(parts) >= 2 else ""
            if parent == "printer_config":
                slot = 1
            elif (parent.startswith("printer_config") and
                  parent[len("printer_config"):].isdigit() and
                  1 <= int(parent[len("printer_config"):]) <= 4):
                slot = int(parent[len("printer_config"):])
        except Exception:
            slot = 1
        if upload_info['start_print']:
            user: Optional[UserInfo] = upload_info.get("user")
            if can_start:
                kapis: APIComp = self.server.lookup_component('klippy_apis')
                try:
                    await kapis.start_print(upload_info['filename'], user=user)
                except self.server.error as exc:
                    start_error = str(exc) or type(exc).__name__
                    logging.error(
                        "Gcode upload slot %d could not start print: %s",
                        slot, start_error)
                except Exception as exc:
                    start_error = "%s: %s" % (type(exc).__name__, exc)
                    logging.exception(
                        "Gcode upload slot %d start raised unexpectedly", slot)
                else:
                    started = True
            else:
                start_error = ("printer slot %d is busy, paused, or not ready"
                               % slot)
            if self.queue_gcodes and not started:
                job_queue: JobQueue = self.server.lookup_component('job_queue')
                await job_queue.queue_job(
                    upload_info['filename'], check_exists=False, user=user)
                queued = True
        self.fs_observer.on_item_create("gcodes", upload_info["dest_path"])
        result = dict(self._sched_changed_event(
            "create_file", "gcodes", upload_info["dest_path"],
            immediate=upload_info["is_link"]
        ))
        result.update({"print_started": started, "print_queued": queued,
                       "print_slot": slot, "effective_slot": slot})
        if start_error:
            result["print_error"] = start_error
        if upload_info['start_print'] and not started and not queued:
            # The upload is durable, but the explicit print intent failed.
            # 409 makes the failure visible instead of a misleading 201.
            raise self.server.error(
                "Uploaded gcode to printer slot %d, but print was not started: %s. "
                "Use the explicit Moonraker port for the selected slot "
                "(slot %d = %d) and verify that printer is configured and idle."
                % (slot, start_error or "start not permitted", slot, 7124 + slot),
                409)
        return result
'''


def patch_file_manager(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if "print_slot" in text and "print_error" in text:
        return {"changed": False, "path": str(path)}
    if text.count(OLD) != 1:
        raise ValueError("unexpected Moonraker upload/start handler block")
    path.write_text(text.replace(OLD, NEW, 1), encoding="utf-8")
    return {"changed": True, "path": str(path)}


KLIPPY_APIS_ANCHOR = '''        self.server.register_endpoint(
            "/printer/firmware_restart", RequestType.POST, self._gcode_firmware_restart
        )
        self.server.register_event_handler(
'''
KLIPPY_APIS_NEW = '''        self.server.register_endpoint(
            "/printer/firmware_restart", RequestType.POST, self._gcode_firmware_restart
        )
        # Stock Creality original UI extruder settings methods.  These were
        # present in the official Moonraker fork but absent from pinned
        # upstream v0.11.0; the UI sends JSON-RPC printer.set_extruder_* /
        # printer.extruder_* actions that map to these endpoints.
        self.server.register_endpoint(
            "/printer/extruder_rotation_distance",
            RequestType.GET, self._get_extruder_rotation_distance
        )
        self.server.register_endpoint(
            "/printer/extruder_gear_ratio",
            RequestType.GET, self._get_extruder_gear_ratio
        )
        self.server.register_endpoint(
            "/printer/set_extruder_rotation_distance",
            RequestType.POST, self._set_extruder_rotation_distance
        )
        self.server.register_endpoint(
            "/printer/set_extruder_gear_ratio",
            RequestType.POST, self._set_extruder_gear_ratio
        )
        self.server.register_event_handler(
'''
KLIPPY_APIS_METHOD_ANCHOR = '''    async def _gcode_firmware_restart(self, web_request: WebRequest) -> str:
        return await self.do_restart("FIRMWARE_RESTART")

    async def _send_klippy_request(
'''
KLIPPY_APIS_METHODS = '''    async def _gcode_firmware_restart(self, web_request: WebRequest) -> str:
        return await self.do_restart("FIRMWARE_RESTART")

    async def _get_extruder_rotation_distance(self, web_request: WebRequest) -> str:
        return await self._send_klippy_request("extruder_rotation_distance", {})

    async def _get_extruder_gear_ratio(self, web_request: WebRequest) -> str:
        return await self._send_klippy_request("extruder_gear_ratio", {})

    async def _set_extruder_rotation_distance(self, web_request: WebRequest) -> str:
        params = {"rotation_distance": web_request.get("rotation_distance")}
        return await self._send_klippy_request(
            "set_extruder_rotation_distance", params)

    async def _set_extruder_gear_ratio(self, web_request: WebRequest) -> str:
        params = {
            "Molecule": web_request.get("Molecule"),
            "Denominator": web_request.get("Denominator"),
        }
        return await self._send_klippy_request(
            "set_extruder_gear_ratio", params)

    async def _send_klippy_request(
'''


def patch_klippy_apis(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if "set_extruder_rotation_distance" in text:
        return {"changed": False, "path": str(path)}
    if text.count(KLIPPY_APIS_ANCHOR) != 1:
        raise ValueError("unexpected klippy_apis endpoint registration block")
    if text.count(KLIPPY_APIS_METHOD_ANCHOR) != 1:
        raise ValueError("unexpected klippy_apis endpoint method block")
    text = text.replace(KLIPPY_APIS_ANCHOR, KLIPPY_APIS_NEW, 1)
    text = text.replace(KLIPPY_APIS_METHOD_ANCHOR, KLIPPY_APIS_METHODS, 1)
    path.write_text(text, encoding="utf-8")
    return {"changed": True, "path": str(path)}
