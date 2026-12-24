#!/usr/bin/env python3
"""Run the unmodified RC4 builder service with the Qt compatibility wrapper.

This file is installed in the writable overlay and launched instead of
``-m mcu_builder.service``.  It leaves the release tree and archive untouched.
Only ``async_complie_klipper`` POSTs that relay a physical vendor Qt request
(``params.qt_request`` with controller STM32) are translated; every other
method and request passes through to the original service untouched.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from mcu_builder import service as svc
from phase3f_qt_bridge_compat import adapt_qt_request_detail


def _state_dir():
    return Path(os.environ.get("MCU_BUILDER_QT_COMPAT_STATE",
                               "/mnt/UDISK/sonicpad/state"))


def _record(entry, config_text=None):
    try:
        state = _state_dir()
        state.mkdir(parents=True, exist_ok=True)
        data = dict(entry)
        data["recorded_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(str(state / "qt_bridge_compat.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(data, sort_keys=True) + "\n")
        if config_text is not None:
            (state / "qt_bridge_compat_last.json").write_text(
                json.dumps({"record": data, "config_text": config_text},
                           indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception:
        pass


def _install():
    original_json_body = svc.Handler._json_body

    def json_body_with_qt_compat(self):
        body = original_json_body(self)
        try:
            params = body.get("params") if isinstance(body, dict) else None
            qt_request = params.get("qt_request") if isinstance(params, dict) else None
            if (isinstance(qt_request, dict) and
                    qt_request.get("controller") in ("STM32", "STMicroelectronics STM32") and
                    body.get("method") == "async_complie_klipper"):
                legacy = params.get("config_text")
                detail = adapt_qt_request_detail(qt_request, legacy)
                modern = detail["config_text"]
                entry = {
                    "status": "applied",
                    "model": detail["model"],
                    "bootloader": detail["bootloader"]["label"],
                    "bootloader_symbol": detail["bootloader"]["symbol"],
                    "bootloader_offset": detail["bootloader"]["offset"],
                    "clock": detail["clock"]["label"],
                    "clock_symbol": detail["clock"]["symbol"],
                    "clock_hz": detail["clock"]["hz"],
                    "interface": detail["interface"]["label"],
                    "interface_symbol": detail["interface"]["symbol"],
                    "interface_kind": detail["interface"]["kind"],
                    "extra_options": bool(qt_request.get("extraOptions", False)),
                    "legacy_config_sha256": hashlib.sha256(
                        legacy.encode("utf-8")).hexdigest() if isinstance(legacy, str) else None,
                    "modern_config_sha256": hashlib.sha256(
                        modern.encode("utf-8")).hexdigest(),
                    "modern_config": modern,
                }
                _record(entry, modern)
                params["config_text"] = modern
                params["qt_compat_applied"] = True
        except Exception as exc:
            _record({"status": "rejected", "error": "%s: %s" % (
                type(exc).__name__, exc)})
            raise ValueError("qt bridge compatibility adapter rejected request: %s" % exc)
        return body

    svc.Handler._json_body = json_body_with_qt_compat
    return svc


def main(argv=None):
    _install()
    args = list(sys.argv[1:] if argv is None else argv)
    # The health supervisor's builder_matcher requires the exact argv token
    # ``mcu_builder.service``.  Keep that token in the procd command line while
    # stripping it before argparse sees the original service's options.
    if "mcu_builder.service" in args:
        args.remove("mcu_builder.service")
    return svc.main(args)


if __name__ == "__main__":
    sys.exit(main())
