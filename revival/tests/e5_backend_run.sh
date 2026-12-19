#!/bin/bash
# E5 (Debian 12 arm64 under qemu): bring the vendor Django backend up far enough
# to prove it executes on Debian with the shipped CPython 3.7 runtime.
set -uo pipefail
APP=/sp/usr/share/klipper-brain/CrealityPrint
SP=/sp/usr/share/creality-env/lib/python3.7/site-packages
export LD_LIBRARY_PATH=/sp/usr/lib
export PYTHONPATH="$APP:$SP"
export HOME=/tmp
cd "$APP" || exit 1

echo "== django system check =="
timeout 180 /sp/usr/bin/python3.7 manage.py check 2>&1 | tail -20
echo "check_rc=$?"

echo
echo "== runserver (12 s) + HTTP probe =="
timeout 40 /sp/usr/bin/python3.7 manage.py runserver 127.0.0.1:8004 --noreload > /tmp/dj.log 2>&1 &
DJ=$!
sleep 12
python3 - <<'PY' 2>&1 | tail -6
import urllib.request
for path in ("/", "/api/", "/admin/"):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8004" + path, timeout=5)
        print(path, "->", r.status, len(r.read()), "bytes")
    except Exception as e:
        print(path, "->", type(e).__name__, str(e)[:120])
PY
kill $DJ 2>/dev/null
echo "--- django log tail ---"
tail -12 /tmp/dj.log
