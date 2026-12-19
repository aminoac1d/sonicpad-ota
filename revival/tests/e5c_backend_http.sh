#!/bin/bash
# E5c: vendor Django backend on Debian arm64 — runserver bind + HTTP probe.
set -uo pipefail
APP=/sp/usr/share/klipper-brain/CrealityPrint
SP=/sp/usr/share/creality-env/lib/python3.7/site-packages
export LD_LIBRARY_PATH=/sp/usr/lib
export PYTHONPATH="$APP:$SP"
export PYTHONUNBUFFERED=1
export HOME=/tmp
cd "$APP" || exit 1

/sp/usr/bin/python3.7 manage.py runserver 127.0.0.1:8004 --noreload > /tmp/dj.log 2>&1 &
DJ=$!

bound=no
for i in $(seq 1 45); do
  sleep 2
  if (exec 3<>/dev/tcp/127.0.0.1/8004) 2>/dev/null; then
    echo "server bound after ~$((i*2))s"
    exec 3<&- 2>/dev/null || true
    bound=yes
    break
  fi
done
echo "bound=$bound"
echo "--- django log ---"
head -12 /tmp/dj.log

echo
echo "== HTTP probe =="
/sp/usr/bin/python3.7 - <<'PY' 2>&1 | tail -8
import urllib.request
for path in ("/", "/api/", "/admin/", "/printer/"):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8004" + path, timeout=10)
        b = r.read()
        print("%-10s -> HTTP %s %s bytes server=%s" % (path, r.status, len(b), r.headers.get("Server")))
    except Exception as e:
        print("%-10s -> %s: %s" % (path, type(e).__name__, str(e)[:120]))
PY
kill $DJ 2>/dev/null
sleep 1
echo "django process still alive: $(kill -0 $DJ 2>/dev/null && echo yes || echo no)"
