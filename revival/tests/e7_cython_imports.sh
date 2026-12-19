#!/bin/bash
# E7: import each vendor Cython module under the vendor CPython 3.7 on Debian
# arm64 (qemu), recording success/failure, new sys.modules dependencies, and
# the module's exposed names. Isolated: no network, read-only rootfs subset.
set -uo pipefail
APP=/sp/usr/share/klipper-brain/CrealityPrint
SP=/sp/usr/share/creality-env/lib/python3.7/site-packages
export LD_LIBRARY_PATH=/sp/usr/lib
export PYTHONPATH="$APP:$SP"
export HOME=/tmp
export DJANGO_SETTINGS_MODULE=CrealityPrint.settings
cd "$APP" || exit 1

/sp/usr/bin/python3.7 - "${SP_MODULES:-}" <<'PY' 2>&1
import sys, json, os, signal, traceback
APP="/sp/usr/share/klipper-brain/CrealityPrint"
SP="/sp/usr/share/creality-env/lib/python3.7/site-packages"
sys.path.insert(0, APP); sys.path.insert(0, SP)
import django
django.setup()
import importlib

mods = os.environ.get("SP_MODULES","").split()
if not mods:
    mods = [l.strip() for l in open("/tools/cython_modules.txt") if l.strip()]

class Timeout(Exception): pass
def handler(signum, frame): raise Timeout("import exceeded 25s")
signal.signal(signal.SIGALRM, handler)

results = []
for m in mods:
    before = set(sys.modules)
    rec = {"module": m}
    old = signal.alarm(25)
    try:
        mod = importlib.import_module(m)
        signal.alarm(0)
        rec["status"] = "ok"
        names = sorted(n for n in vars(mod).keys() if not n.startswith("__"))
        rec["names"] = names[:120]
        rec["functions"] = sorted(n for n in names if callable(getattr(mod, n, None)))[:80]
        rec["classes"] = sorted(n for n in names if isinstance(getattr(mod, n, None), type))[:80]
        rec["modules_attr"] = sorted(n for n in names if type(getattr(mod, n, None)).__module__ == "types" or hasattr(getattr(mod, n, None), "__spec__"))[:40]
        rec["doc"] = (getattr(mod, "__doc__", "") or "")[:200]
    except BaseException as e:
        signal.alarm(0)
        rec["status"] = "fail"
        rec["error"] = f"{type(e).__name__}: {str(e)[:400]}"
        rec["trace_tail"] = traceback.format_exc()[-800:]
    finally:
        signal.alarm(0)
    added = sorted(set(sys.modules) - before)
    rec["new_modules"] = [x for x in added if x.startswith(("CrealityPrint", "control", "files", "plugins", "printer", "remote_model", "settings", "slice", "temperature", "time_lapse", "websocket"))][:60]
    results.append(rec)
    print("RESULT " + json.dumps(rec, ensure_ascii=False), flush=True)
print("DONE", len(results))
PY
