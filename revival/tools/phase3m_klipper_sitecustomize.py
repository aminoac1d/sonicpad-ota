"""Klipper startup compatibility loader for the restored Creality workflows.

Runs before klippy.py imports ``extras.*``.  First executes the release's
original clock guard (the next sitecustomize.py on PYTHONPATH), then installs
the Phase 3M import hook.  Any error is logged and swallowed so Klipper still
starts with its upstream behavior if compatibility cannot load.
"""
import os
from pathlib import Path
import runpy
import sys
import time


def _log(message):
    try:
        state = Path(os.environ.get("SONICPAD_UDISK", "/mnt/UDISK")) / "sonicpad/state"
        if state.is_dir():
            with open(str(state / "klipper-compat.log"), "a", encoding="utf-8") as f:
                f.write("%s pid=%s %s\n" % (
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    os.getpid(), message))
    except Exception:
        pass


def _run_original_guard():
    try:
        ours = os.path.realpath(__file__)
    except Exception:
        ours = __file__
    for entry in sys.path:
        try:
            candidate = Path(entry or ".") / "sitecustomize.py"
            if not candidate.is_file():
                continue
            if os.path.realpath(str(candidate)) == ours:
                continue
            runpy.run_path(str(candidate), run_name="__sonicpad_original_guard__")
            return str(candidate)
        except Exception as exc:
            _log("original guard failed from %r: %s: %s" % (
                entry, type(exc).__name__, exc))
    return None


_run_original_guard()
try:
    import phase3m_klipper_compat
    phase3m_klipper_compat.install()
    _log("installed import hook; guard executed")
except Exception as exc:
    _log("compat install failed: %s: %s" % (type(exc).__name__, exc))
try:
    import phase3m2_klipper_compat
    phase3m2_klipper_compat.install()
    _log("installed Phase 3M.2 local event bridge")
except Exception as exc:
    # The Phase 3M.1 compatibility layer remains installed and health-gated;
    # missing local reporting hooks are recorded for diagnostics.
    _log("Phase 3M.2 local bridge failed: %s: %s" % (
        type(exc).__name__, exc))
