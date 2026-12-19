#!/bin/bash
# E5b: run the vendor Django backend on Debian arm64 and probe it over HTTP.
set -uo pipefail
APP=/sp/usr/share/klipper-brain/CrealityPrint
SP=/sp/usr/share/creality-env/lib/python3.7/site-packages
export LD_LIBRARY_PATH=/sp/usr/lib
export PYTHONPATH="$APP:$SP"
export HOME=/tmp
cd "$APP" || exit 1

echo "== runserver on 127.0.0.1:8004 =="
/sp/usr/bin/python3.7 manage.py runserver 127.0.0.1:8004 --noreload > /tmp/dj.log 2>&1 &
DJ=$!
for i in $(seq 1 24); do sleep 2; grep -q "Starting development server" /tmp/dj.log && break; done
sleep 3
echo "--- django log ---"
tail -15 /tmp/dj.log

echo
echo "== HTTP probe =="
/sp/usr/bin/python3.7 - <<'PY' 2>&1 | tail -8
import urllib.request
for path in ("/", "/api/", "/admin/", "/printer/"):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8004" + path, timeout=8)
        body = r.read()
        print(f"{path:10s} -> HTTP {r.status}  {len(body)} bytes  server={r.headers.get('Server')}")
    except Exception as e:
        print(f"{path:10s} -> {type(e).__name__}: {str(e)[:140]}")
PY
kill $DJ 2>/dev/null
wait $DJ 2>/dev/null
echo "done"
