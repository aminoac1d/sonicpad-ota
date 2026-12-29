"""Moonraker startup hook for the Creality multi-printer compatibility layer.

Installed as ``/usr/lib/sonicpad/moonraker_compat/sitecustomize.py`` and placed
first in the Moonraker services' PYTHONPATH.  It first executes the existing
release clock_getres guard, then installs an import hook that appends the
original Creality ``/machine/multi_machine`` and ``/machine/get_machine_info``
endpoints to the upstream RC7 ``moonraker.components.machine.Machine`` class.
Nothing in the verified RC7 release tree is modified.
"""
import importlib.machinery
import importlib.util
import logging
import os
from pathlib import Path
import sys
import time


def _load_existing_guard():
    guard = os.environ.get(
        "SONICPAD_MOONRAKER_GUARD",
        "/mnt/UDISK/sonicpad/current/site/guard/sitecustomize.py")
    try:
        if not os.path.isfile(guard):
            return False
        spec = importlib.util.spec_from_file_location(
            "_sonicpad_original_sitecustomize", guard)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return True
    except Exception:
        return False


def _mark(message):
    try:
        state = Path(os.environ.get("SONICPAD_MULTIPRINTER_STATE",
                                    "/mnt/UDISK/sonicpad/state"))
        state.mkdir(parents=True, exist_ok=True)
        with open(str(state / "moonraker-compat.log"), "a", encoding="utf-8") as f:
            f.write("%s pid=%d %s\n" % (
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), os.getpid(), message))
    except Exception:
        pass


class _CrealityMachineFinder(object):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != "moonraker.components.machine":
            return None
        try:
            spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        except Exception:
            return None
        if spec is None or spec.loader is None:
            return None
        orig_exec = spec.loader.exec_module

        def patched_exec(module, _orig=orig_exec):
            _orig(module)
            try:
                from phase3k_moonraker_compat import patch_machine_module
                ok = patch_machine_module(module)
                _mark("machine compat loaded ok=%r" % (ok,))
            except Exception as exc:
                logging.exception("phase3k machine compat failed")
                _mark("machine compat failed: %s: %s" % (type(exc).__name__, exc))

        spec.loader.exec_module = patched_exec
        return spec


try:
    _guard_ok = _load_existing_guard()
except Exception:
    _guard_ok = False

try:
    # Shared modules live one directory above moonraker_compat.
    _parent = "/usr/lib/sonicpad"
    if _parent not in sys.path:
        sys.path.insert(0, _parent)
    if not any(isinstance(f, _CrealityMachineFinder) for f in sys.meta_path):
        sys.meta_path.insert(0, _CrealityMachineFinder())
    try:
        import phase3m2_moonraker_compat
        phase3m2_moonraker_compat.install()
        _mark("phase3m2 history/timelapse compat installed")
    except Exception as exc:
        _mark("phase3m2 moonraker compat failed: %s: %s" % (
            type(exc).__name__, exc))
    _mark("sitecustomize installed guard=%r" % (_guard_ok,))
except Exception as exc:
    _mark("sitecustomize install failed: %s: %s" % (type(exc).__name__, exc))
