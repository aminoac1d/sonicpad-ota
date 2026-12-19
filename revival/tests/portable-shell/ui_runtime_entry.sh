#!/bin/bash
# Phase 0C-2: original Creality frontend + vendor Django + modern runtime.
set -u
export PATH=/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

# Forward the vendor-expected port 80 to nginx on 8000.
socat TCP-LISTEN:80,fork,reuseaddr TCP:127.0.0.1:8000 > /out/ui-socat80.log 2>&1 &

# CORS reverse proxy for modern Moonraker. The original Creality frontend adds a
# custom CXSW-OS-LANG header, which stock Moonraker does not allow in preflight.
nginx -c /tests/nginx-moonraker-cors.conf -g 'daemon off;' > /out/ui-nginx-moonraker.log 2>&1 &

# nginx serves the original fluidd-pad bundle and proxies Django /settings etc.
nginx -c /tests/nginx-ui.conf -g 'daemon off;' > /out/ui-nginx.log 2>&1 &
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8000/ || true)
  [ "$code" = "200" ] && break
  sleep 1
done
echo "nginx home=$code" > /out/ui-ready.txt

# Wait for the vendor Django app on sp-backend.
for i in $(seq 1 240); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 'http://sp-backend:8004/settings/machine_info/?method=get_first_boot_device_status' || true)
  if [ "$code" != "000" ] && [ "$code" != "502" ]; then
    echo "backend machine_info=$code after ${i}x2s" >> /out/ui-ready.txt
    break
  fi
  sleep 2
done
echo "backend final=$code" >> /out/ui-ready.txt

# Wait for the modern Moonraker to answer.
for i in $(seq 1 180); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://sp-runtime:7125/server/info || true)
  if [ "$code" = "200" ]; then echo "runtime moonraker=200 after ${i}x2s" >> /out/ui-ready.txt; break; fi
  sleep 2
done
echo "runtime final=$code" >> /out/ui-ready.txt

# Qt shell / Xvfb, same as Phase 0B but without mock Moonraker.
Xvfb :99 -screen 0 1024x600x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
sleep 1
export DISPLAY=:99
export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/sp/usr/share/web/pad/main.qml
export QT_QPA_PLATFORM=xcb
export QTWEBENGINE_DISABLE_SANDBOX=1
export LIBGL_ALWAYS_SOFTWARE=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox"
export QTWEBENGINE_REMOTE_DEBUGGING=127.0.0.1:9222
export SP_UDISK=/mnt/UDISK
export SP_SHOT=/out/ui-c2-initial.png
export SP_SHOT_DELAY_MS=35000
export SP_AUTO_QUIT_MS=86400000
/build/sp_shell > /out/ui-shell-live.log 2>&1 &
echo "UI READY" >> /out/ui-ready.txt
exec sleep infinity
