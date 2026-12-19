#!/usr/bin/env python3
"""Probe the four vendor printer-instance mappings (7125-7128)."""
import json
import sys

sys.path.insert(0, "/mnt/h/Ai projects/SonicPad/tests/portable-shell")
import c3_extended_stability as C

PORTS = [7125, 7126, 7127, 7128]
for index, port in enumerate(PORTS, 1):
    C.HOST = "127.0.0.1"
    C.PORT = port
    try:
        st, body, elapsed = C.http_raw("GET", "/printer/info", 5)
        info = json.loads(body.decode("utf-8", "replace")).get("result", {})
        token = C.get_token()
        ws = C.WS(token)
        ws.send_text(json.dumps({"jsonrpc": "2.0", "method": "printer.info", "id": 1}))
        ws_result = None
        for _ in range(100):
            frame = ws.poll(0.2)
            if frame is None:
                continue
            kind, payload = frame
            if kind != "text":
                continue
            obj = json.loads(payload)
            if obj.get("id") == 1:
                ws_result = obj.get("result")
                break
        ws.close()
        print(json.dumps({
            "index": index,
            "port": port,
            "http_status": st,
            "klipper_config": info.get("config_file"),
            "klipper_log": info.get("log_file"),
            "klipper_state": info.get("state"),
            "ws_printer_info_state": (ws_result or {}).get("state"),
            "ws_printer_info_config": (ws_result or {}).get("config_file"),
        }))
    except Exception as e:
        print(json.dumps({"index": index, "port": port, "error": repr(e)}))
