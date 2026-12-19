#!/usr/bin/env python3
"""Generate docs/CYTHON_MODULE_CLASSIFICATION.md from the Phase 0B artifacts."""
import json, os, textwrap

ROOT = r"H:\Ai projects\SonicPad"
PB = os.path.join(ROOT, "artifacts", "phase0b")

PURPOSE = {
"CrealityPrint.base": "Base HTTP handler/response helpers (BaseHandler, Respon, Status).",
"CrealityPrint.config": "Central configuration and path registry: UDISK/CrealityPrint paths, YAML helpers, cloud/MQTT settings, serial paths.",
"CrealityPrint.config_content": "Embedded default printer/machine configuration content (e.g. CR-10 Inspire / cr10_inspire_wu).",
"CrealityPrint.global_settings": "Global constants: cloud/admin/MQTT endpoints, Klipper compile URLs and feature flags.",
"CrealityPrint.settings": "Django settings: INSTALLED_APPS, middleware, logging, root URL, database, host/device constants, MQTT/cloud keys.",
"CrealityPrint.urls": "Root URL routing for all Django apps (/files, /temperature, /ws, /control, /settings, /printer, /model, /slice, /time_lapse).",
"CrealityPrint.wsgi": "WSGI application entry point.",
"control.models": "Control API logic: printhead/tool/command commands; klipper_service init scripts; serial/USB; AI camera snapshot; Moonraker 7126-7128.",
"control.views": "Django views for /control/printhead, /control/tool and /control/command.",
"files.models": "File management: gcode/USB/SD file operations, previews, firmware copy, klipper/moonraker enable scripts, upload dirs.",
"files.upload_img_models": "Image upload/preview helpers for the file/print workflow.",
"files.views": "Django views for /files/, /files/upload_img/ and gcode file upload.",
"plugins.ai_cloud": "Creality cloud AI client (csai.cxswyjy.com) and camera snapshot AI checks.",
"plugins.ai_update_parse": "AI model update checking/downloading from klipper.cxswyjy.com/ai/.",
"plugins.brightness_adjust_imageenhance": "Camera image brightness enhancement (PIL/imaging libraries).",
"plugins.collect_log": "Log collection entry point for diagnostics/upload.",
"plugins.common": "Shared Common handler + response helpers + method verification.",
"plugins.curl": "HTTP client helper: cloud/MQTT URLs, UCI timezone, /etc/init.d/system reload, file/gzip helpers.",
"plugins.encrypt_char": "Zip password / character obfuscation helpers (MD5, random string).",
"plugins.error_code": "Error-code enum, property lookup and response helpers; AI brightness messages.",
"plugins.feedback": "Creality feedback cloud API client (c-smart-cxswyjy endpoints).",
"plugins.file_server": "Local TCP/UDP file server for file transfer (Handler/MyTCPServer/MyUDPServer).",
"plugins.first_laser_detect": "Laser detection plugin; import fails: missing plugins.ai_app_laser.",
"plugins.get_time": "Time-handling plugin; import fails: missing plugins.time_handle.",
"plugins.history": "Root login history monitor and uploader.",
"plugins.logger_buffer": "Buffered logger helper (LoggerBuffer).",
"plugins.mcu_rpi": "MCU/Raspberry-Pi ADXL345 configuration and gsensor/SPI helper commands.",
"plugins.middleware": "Django response middleware (CryptoResponse/JsonResponse).",
"plugins.mqtt": "MQTT client wrapper (Mqtt, mq_print) using MQTT_BROKER_URL.",
"plugins.mqttpad": "MQTT pad bridge/control request handler (MqttPad, MQTTPublish, task queues); imports much of the app.",
"plugins.mqttpad_bak": "Backup/older copy of the mqttpad plugin.",
"plugins.mudp": "UDP/multicast discovery (Zeroconf) with host MAC/type/serial; network commands (ifconfig/ip/wifid) found in strings.",
"plugins.mudp_scan": "Async Zeroconf/multicast discovery scanner; calls the local HTTP API.",
"plugins.mymqtt": "Creality cloud MQTT wrapper (MyMqtt).",
"plugins.params_verify": "Request parameter/method validation; raises METHOD_IS_MUST when 'method' is missing.",
"plugins.pywget": "File/image download helper using wget/check_output.",
"plugins.queue_group": "Printer command queue worker (Queue, main); references /dev/ttyUSB0.",
"plugins.secret": "U-disk encrypted update/printer config generation (Encrypt, create_u_disk_*).",
"plugins.shangyun": "Shangyun P2P/cloud DID client; starts SDK and reloads p2p_proxy.",
"plugins.slice": "Cloud slicer wrapper (CloudSlicer, Slice) via ctypes.",
"plugins.task": "Task manager (Task, TaskManage, TaskOrigin, ThreadPoolExecutor, Encryption).",
"plugins.url_reflect": "URL reflection/network endpoint helper (no public names exposed).",
"plugins.utils": "Large shared utility module: AI snapshots, network (ifconfig/ip), wifi_daemon/cxwatchdog/cxmudp, files, system helpers.",
"printer.bak_com": "Empty backup placeholder for printer comm (no exported names).",
"printer.batch_print_cache": "Batch-print YAML cache (line-up/finish/cancel lists).",
"printer.batch_printer": "Batch printer orchestration (BatchPrinter, BpRequest, Singleton).",
"printer.comm": "Serial printer/MCU communication (MachineCom; /dev/ttyUSB0).",
"printer.comm_bak": "Empty backup placeholder for printer comm.",
"printer.cxprinter": "Core Creality printer manager: Klipper/Moonraker WS 7125-7128, init scripts, serial, MQTT/ThingsBoard, AI/camera, brightness.",
"printer.cxthingsboard": "ThingsBoard MQTT client for printer telemetry/RPC; calls local backend HTTP endpoints.",
"printer.gcode_cmd_info": "Static G-code command information (no exported names).",
"printer.master_cxthingsboard": "Master multi-printer ThingsBoard client; calls backend HTTP 8003/8004.",
"printer.mid": "Django response encryption middleware (CryptoResponse; get_code_property/get_ip).",
"printer.models": "Printer viewer/model: status, history, file/print data, serial/USB; Moonraker HTTP and hardware commands.",
"printer.multi_cxthingsboard": "Multi-printer ThingsBoard client and print-state sync; local backend HTTP 8003/8004.",
"printer.print_decorator": "Decorator helper (set_yaml_info).",
"printer.print_methods": "Print operations (start/pause/resume/cancel etc.) for Printer, local files/storage.",
"printer.recv_front_command": "Front-end command receiver and print-task management.",
"printer.snapshot": "Camera snapshot/timelapse helpers: mjpg stream at 127.0.0.1:8081, ffmpeg video generation.",
"printer.tbwebsocket": "ThingsBoard/Moonraker websocket notification bridge (TbWebsocketMulti).",
"printer.temperature": "Temperature warning/limit checks and parsing; Moonraker/temperature HTTP and klipper_service.2.",
"printer.views": "Django view for /printer/connection (PrinterViewer/PrinterViwerModule).",
"remote_model.models": "Creality cloud model manager: download/check cloud models, MAC/serial, network commands.",
"remote_model.views": "Django views for /model/cxcloud (account/remote model API).",
"settings.AI_Position_Calibration": "Image similarity calculator for AI position calibration (camera snapshot).",
"settings.Brightness_Detection": "Brightness detection from the camera image (brightness_method_1).",
"settings.bed_level": "Bed-mesh default data and probe points for leveling.",
"settings.models": "Main settings API: machine info, WiFi/IP, cameras, materials, printer profiles, firmware, multimachine, screen params, system upgrade.",
"settings.permissions": "User permissions check, administrator information and YAML helpers.",
"settings.printer_list": "Static list of supported printer configuration profiles (no exported names).",
"settings.time_zone": "System timezone configuration via UCI (uci set/commit) and /etc/init.d/system reload.",
"settings.views": "Django views for all /settings/... endpoints.",
"slice.constant": "Slice constants enum (SliceConstant).",
"slice.models": "Local and remote slicing modules (SliceModule, RemoteSliceModule).",
"slice.views": "Django views for /slice/local_slice/ and /slice/remote/.",
"temperature.models": "Bed/tool temperature modules and API logic.",
"temperature.views": "Django views for /temperature/bed and /temperature/tool.",
"time_lapse.constant": "Time-lapse constants enum (TimeLapse).",
"time_lapse.models": "Time-lapse camera/RTSP/WebRTC control, video files, init scripts and configuration.",
"time_lapse.utils": "Time-lapse snapshot/video helpers (camera at 127.0.0.1:8081, file checks).",
"time_lapse.views": "Django views for /time_lapse/time_lapse/.",
"websocket.models": "Small websocket test/model state (TestModel).",
"websocket.views": "Django websocket views (accept_websocket, ws, printer_queue, get_ip_address).",
"run": "Standalone serial CLI script; opens /dev/ttyUSB0 at import (hardware-only).",
"run2": "Standalone serial CLI script; opens /dev/ttyS3 at import (hardware-only).",
"run3": "Standalone serial CLI script; opens /dev/ttyS3 at import (hardware-only).",
"setup": "Cython build/packaging helper (cythonize, get_py).",
}
CATEGORY = {
"CrealityPrint.base": "Framework/helpers", "CrealityPrint.config": "Configuration",
"CrealityPrint.config_content": "Configuration", "CrealityPrint.global_settings": "Configuration",
"CrealityPrint.settings": "Configuration", "CrealityPrint.urls": "Routing", "CrealityPrint.wsgi": "Entrypoint",
"control.models": "Control", "control.views": "Control", "control.urls": "Control",
"files.models": "Files", "files.upload_img_models": "Files", "files.views": "Files", "files.urls": "Files",
"printer.cxprinter": "Printer/Klipper", "printer.models": "Printer/Klipper", "printer.comm": "Printer/serial",
"printer.print_methods": "Printer/Klipper", "printer.recv_front_command": "Printer/Klipper",
"printer.snapshot": "Camera/Time-lapse", "printer.temperature": "Temperature",
"settings.models": "Settings", "settings.time_zone": "Settings/OpenWrt", "settings.AI_Position_Calibration": "Camera/AI",
"settings.Brightness_Detection": "Display/Camera", "settings.bed_level": "Printer/calibration",
"slice.models": "Slicing", "time_lapse.models": "Camera/Time-lapse", "time_lapse.utils": "Camera/Time-lapse",
"temperature.models": "Temperature", "websocket.views": "WebSocket/server",
}

def load(mods, default="Runtime script"):
    d = {m: [] for m in mods}
    return d

def main():
    inv = {e["module"]: e for e in json.load(open(os.path.join(PB, "cython_inventory.json"), encoding="utf-8"))}
    imp = {e["module"]: e for e in json.load(open(os.path.join(PB, "cython_imports_final.json"), encoding="utf-8"))}
    modules = sorted(inv)

    def purpose(m):
        if m in PURPOSE:
            return PURPOSE[m]
        if m.endswith(".admin"):
            return "Django admin stub (no admin registrations exposed)."
        if m.endswith(".apps"):
            return "Django AppConfig for the app."
        if m.endswith(".tests"):
            return "Django TestCase scaffold."
        if m.endswith(".urls"):
            return "URL route table for the app."
        if m.endswith(".views"):
            return "Django view handlers for the app."
        return "(see artifact)"

    def category(m):
        if m in CATEGORY:
            return CATEGORY[m]
        if m.endswith((".admin", ".apps", ".tests")):
            return "Django boilerplate"
        if m.endswith(".urls"):
            return "Routing"
        if m.startswith("plugins."):
            return "Plugin/integration"
        if m.startswith("remote_model."):
            return "Remote model/cloud"
        if m.startswith("time_lapse."):
            return "Camera/Time-lapse"
        if m.startswith("websocket."):
            return "WebSocket/server"
        if m.startswith("printer."):
            return "Printer/Klipper"
        if m.startswith("control."):
            return "Control"
        if m.startswith("files."):
            return "Files"
        if m.startswith("settings."):
            return "Settings"
        if m.startswith("slice."):
            return "Slicing"
        if m.startswith("temperature."):
            return "Temperature"
        return "Framework/script"

    def interfaces(m):
        r = imp.get(m, {})
        names = []
        for n in (r.get("classes", []) + r.get("functions", [])):
            if n not in names:
                names.append(n)
        return ", ".join(names[:7]) if names else "—"

    def evidence(m):
        e = inv[m]
        parts = []
        # prefer commands, then selected paths, then notable cloud/service strings
        cmds = [c for c in e.get("commands", []) if len(c) < 130][:3]
        paths = [p for p in e.get("paths", []) if not p.startswith("/usr/lib") and "python3.7" not in p][:4]
        cloud = e.get("category_hits", {}).get("cloud_https", [])[:2]
        if cmds:
            parts.append("cmd: " + " ; ".join(cmds))
        if paths:
            parts.append("path: " + " ; ".join(paths))
        if cloud and not cmds:
            parts.append("net: " + " ; ".join(c[:80] for c in cloud))
        return "<br>".join(parts) if parts else "—"

    lines = []
    lines.append("# Cython module classification (all 123 modules)\n")
    lines.append("Generated from `artifacts/phase0b/cython_inventory.json` (static strings, SHA-256, paths, commands, keyword categories) and `artifacts/phase0b/cython_imports_final.json` (isolated Debian arm64 import probe with the vendor CPython 3.7.8 + `creality-env`). Import success is **not** functional compatibility: many modules only touch hardware/services lazily; see the dependency matrix below and the feature matrix.\n")
    lines.append("## Import probe summary\n")
    ok = sum(1 for r in imp.values() if r.get("status") == "ok")
    fail = [r for r in imp.values() if r.get("status") != "ok"]
    lines.append(f"- **{ok}/123** modules imported successfully in the isolated Debian arm64 test container (network disabled, read-only vendor rootfs subset, simulated `/mnt/UDISK`).")
    lines.append(f"- **{len(fail)}** failed: " + "; ".join(f"`{r['module']}` ({r.get('error','')[:110]})" for r in fail) + ".\n")
    lines.append("Import-probe notes: import-time side effects/background threads were observed after the imports (shell commands `fw_printenv`, `brightness`, `busybox`, `uci`, `reload_config`, `wifid`, `ifconfig`, `ip` were not found and the probe process stayed alive); the three `run*` scripts open serial devices at import time. These are **hardware/runtime dependencies**, not missing Python symbols.\n")
    lines.append("## Classification table\n")
    lines.append("| Module | Class | Purpose | Import probe | Exposed interfaces (top-level) | Evidence (commands / paths / net) |")
    lines.append("|---|---|---|---|---|---|")
    for m in modules:
        r = imp.get(m, {})
        status = "ok" if r.get("status") == "ok" else ("FAIL: " + r.get("error", "")[:90])
        ev = evidence(m).replace("|", "\\|")
        pur = purpose(m).replace("|", "\\|")
        iface = interfaces(m).replace("|", "\\|")
        lines.append(f"| `{m}` | {category(m)} | {pur} | {status.replace('|','\\|')} | {iface} | {ev} |")
    lines.append("\n## Dependency landmarks (evidence-backed)\n")
    lines.append("| Dependency | Modules (examples) | Evidence in strings |")
    lines.append("|---|---|---|")
    deps = [
        ("OpenWrt UCI", "CrealityPrint.config, CrealityPrint.settings, settings.time_zone, plugins.curl", "`uci set system.@system[0].timezone`, `uci commit`, `/etc/init.d/system reload`, `uci set /etc/config/system.@system[0].zonename`"),
        ("ubus", "none found", "no `ubus` symbol in any of the 123 modules or qt-browser strings"),
        ("init scripts", "CrealityPrint.settings, control.models, files.models, printer.cxprinter, printer.temperature, time_lapse.models, plugins.utils, plugins.shangyun, plugins.curl", "`/etc/init.d/klipper_service`, `klipper_mcu`, `moonraker_service`, `wifi_daemon`, `cxwatchdog`, `cxmudp`, `p2p_proxy`, `system`, `rtsp_server`, `webrtc`, `browser`"),
        ("Wi-Fi / Ethernet", "settings.models (WifiModule/IPModuule), plugins.utils, plugins.mudp, printer.tbwebsocket, remote_model.models, settings.views", "`ifconfig wlan0|eth0`, `ip addr show wlan0`, `wifi_daemon restart`, `wpa_*`, `http://ifconfig.me/ip`, `WIFI_*` error codes"),
        ("Display / brightness", "settings.models, settings.Brightness_Detection, plugins.utils, printer.cxprinter, CrealityPrint.config", "`brightness`, `brightness_method_1`, `set_screen_brightness`, `brightness_value`, `ai_brightness_detect_switch`"),
        ("USB / storage", "CrealityPrint.config, files.models, plugins.utils, plugins.secret, printer.cxprinter, printer.models, remote_model.models", "`/mnt/UDISK`, `/mnt/exUDISK`, `/mnt/UDISK/.crealityprint/upload`, `/dev/serial/by-id/usb_serial_*`, `/dev/ttyUSB0`"),
        ("Camera / audio / AI", "control.models, plugins.ai_cloud, plugins.ai_update_parse, printer.snapshot, printer.cxprinter, time_lapse.*, settings.AI_Position_Calibration, plugins.utils", "`/dev/video0`, `wget http://localhost:8080/?action=snapshot`, `http://127.0.0.1:8081/?action=snapshot`, `ffmpeg -i ...`, `csai.cxswyjy.com`, `rtsp_server`, `webrtc`"),
        ("Printer config / Klipper / Moonraker", "control.models, files.models, printer.cxprinter, printer.models, printer.temperature, printer.print_methods, settings.models, settings.bed_level, settings.printer_list", "`/mnt/UDISK/printer_config*/printer.cfg`, `/usr/share/klipper-brain/printer_config/config/*.cfg`, `ws://127.0.0.1:7125..7128/websocket`, `http://127.0.0.1:7126..7128`, `klipper_service`, `moonraker_service`"),
        ("Multi-printer", "printer.multi_cxthingsboard, printer.master_cxthingsboard, printer.cxthingsboard, settings.models (MultiPrinterModule), settings.views", "`get_current_printer`, `get_multi_printer_info`, `set_current_printer`, `moonraker_port`, `/settings/multimachine/`"),
        ("Cloud / proprietary services", "plugins.ai_cloud, plugins.ai_update_parse, plugins.feedback, plugins.shangyun, plugins.mqtt*, plugins.mymqtt, printer.cxthingsboard*, plugins.curl, remote_model.models", "`MQTT_BROKER_URL`, `c-smart*.cxswyjy.com`, `csai.cxswyjy.com`, `klipper.cxswyjy.com`, `api.crealitycloud.com`, `ThingsBoard`, `p2p_proxy`, `shangyun`"),
        ("Local Django/Moonraker HTTP", "printer.cxthingsboard, printer.master_cxthingsboard, printer.multi_cxthingsboard, plugins.mudp_scan, CrealityPrint.settings", "`http://127.0.0.1:8003/...`, `http://127.0.0.1:8004/...`, `http://localhost:8003/printer/connection`, `http://127.0.0.1:8004/files/?method=...`"),
    ]
    for dep, mods, ev in deps:
        lines.append(f"| {dep} | {mods} | {ev} |")
    lines.append("\n## What the import probe does not prove\n")
    lines.append("- Importability does not prove hardware support. Every command, device node, init script, cloud endpoint and Moonraker/Klipper call above is unexercised by this import-only probe.")
    lines.append("- The vendor Python 3.7.8 runtime and vendor `site-packages` (Django 2.2, Cython 3.7 extensions) were supplied; Debian's Python 3.11 cannot load these modules (segfault, Phase 0A).")
    lines.append("- Two modules are genuinely absent from this firmware (`plugins.ai_app_laser`, `plugins.time_handle`), so `plugins.first_laser_detect` and `plugins.get_time` fail even with the vendor runtime.")
    open(os.path.join(ROOT, "docs", "CYTHON_MODULE_CLASSIFICATION.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("wrote docs/CYTHON_MODULE_CLASSIFICATION.md", len(modules), "modules")

if __name__ == "__main__":
    main()
