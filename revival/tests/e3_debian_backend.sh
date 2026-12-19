#!/bin/bash
# E3 (Debian 12 arm64 under qemu): can the CrealityPrint Django backend execute
# on Debian? The app modules are Cython builds for CPython 3.7 (arm64).
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
echo "== os =="; head -2 /etc/os-release
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3 python3-minimal >/dev/null 2>&1
echo "debian python: $(python3 -V 2>&1)"

APP=/sp/usr/share/klipper-brain/CrealityPrint
export LD_LIBRARY_PATH=/sp/usr/lib

echo
echo "== E3a: Debian python3 imports the shipped cpython-37 module =="
cd "$APP" || exit 1
python3 - <<'PY' 2>&1 | tail -12
import importlib.util, sys, traceback
p = "/sp/usr/share/klipper-brain/CrealityPrint/CrealityPrint/settings.cpython-37.so"
try:
    spec = importlib.util.spec_from_file_location("settings", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    print("UNEXPECTED: import succeeded on", sys.version.split()[0])
except Exception as e:
    print("EXPECTED FAILURE on python", sys.version.split()[0], "->", type(e).__name__ + ":", str(e)[:300])
PY

echo
echo "== E3b: vendor CPython 3.7 (firmware) imports the same module =="
if [ -x /sp/usr/bin/python3.7 ]; then
  /sp/usr/bin/python3.7 -V 2>&1
  cd "$APP" || exit 1
  PYTHONPATH="$APP" /sp/usr/bin/python3.7 - <<'PY' 2>&1 | tail -12
import sys
print("python", sys.version.split()[0])
try:
    import CrealityPrint.settings as s
    print("IMPORT OK:", s.__file__)
except Exception as e:
    print("IMPORT FAILED ->", type(e).__name__ + ":", str(e)[:400])
PY
else
  echo "vendor python3.7 not present in subset"
fi

echo
echo "== E3c: Django version pinned by the app =="
grep -rIl "django" /sp/usr/share/creality-env/lib/python3.7/site-packages/*.dist-info/METADATA 2>/dev/null | head -3
ls -d /sp/usr/share/creality-env/lib/python3.7/site-packages/Django-*.dist-info 2>/dev/null
cat /sp/usr/share/creality-env/lib/python3.7/site-packages/Django-*.dist-info/METADATA 2>/dev/null | sed -n '1,4p'
