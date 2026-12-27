#!/usr/bin/env python3
"""Validate one printer.cfg with the pinned Klipper v0.14 config loader.

Run with the active release Python (python3.12).  This performs the real
Klipper ``Printer._read_config()`` load - includes, all module option reads,
unused-option checks and deprecation collection - but never connects to an
MCU, never starts a service and never issues G-code.  A real Reactor is
instantiated only because Klipper's config objects expect one; the reactor
loop is never run.  A cached aio_executor file operation is executed
synchronously so validation does not depend on a running event loop.
"""
import argparse
import faulthandler
import json
import logging
import os
import sys
import traceback

faulthandler.dump_traceback_later(25, exit=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config")
    ap.add_argument("--klipper-dir", required=True,
                    help="path to the active release klipper/klippy directory")
    args = ap.parse_args(argv)
    klippy_dir = os.path.abspath(args.klipper_dir)
    sys.path.insert(0, klippy_dir)
    os.chdir(klippy_dir)
    result = {"ok": False}
    try:
        import klippy
        import reactor
        import extras.aio_executor as aio_executor

        def _sync_submit(self, fn, *a, **kw):
            return fn(*a, **kw)

        aio_executor.Executor.submit = _sync_submit
        loop = reactor.Reactor()
        printer = klippy.Printer(loop, None, {
            "config_file": os.path.abspath(args.config),
            "apiserver": None,
            "start_reason": "startup",
            "gcode_fd": 0,
            "debuginput": "/dev/null",
        })
        printer._read_config()
        pconfig = printer.objects.get("configfile")
        warnings = list(getattr(pconfig, "status_warnings", []) or [])
        result = {
            "ok": True,
            "warnings": warnings,
            "deprecated": list(getattr(pconfig, "deprecated", {}).keys()) if pconfig else [],
            "sections": sorted((getattr(pconfig, "status_raw_config", {}) or {}).keys())
                        if pconfig else [],
            "engine": "klipper-v0.14",
        }
    except Exception as exc:
        result = {
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "warnings": [],
            "traceback_tail": traceback.format_exc().splitlines()[-8:],
            "engine": "klipper-v0.14",
        }
    print("RESULT_JSON=" + json.dumps(result, sort_keys=True))
    sys.stdout.flush()
    sys.stderr.flush()
    # Klipper creates background helper threads (virtual_sdcard/aio); exit the
    # process directly after flushing instead of waiting on their shutdown.
    os._exit(0)


if __name__ == "__main__":
    main()
