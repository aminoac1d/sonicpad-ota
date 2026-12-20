#!/bin/bash
# Isolated Phase 2B original-UI container: vendor fluidd-pad + original QML
# shell (with a compatible MyClass compileConfig for STM32) + nginx. The
# original /settings/printer/bin/ path is proxied to the separate local builder.
set -u
export PATH=/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

python3 /tests/mock_moonraker.py > /out/ui-mock.log 2>&1 &
sleep 1

nginx -c /tests/nginx-ui-phase2b.conf -g 'daemon off;' > /out/ui-nginx.log 2>&1 &
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8000/ || true)
  [ "$code" = "200" ] && break
  sleep 1
done
echo "nginx home=$code" > /out/ui-ready.txt
# The original frontend uses http://127.0.0.1:<serverPort=80> for its Django/
# Moonraker APIs, while this lab serves nginx on 8000. Forward 80 inside the
# container to the same nginx (same as the previous Phase 0B lab).
socat TCP-LISTEN:80,fork,reuseaddr TCP:127.0.0.1:8000 > /out/ui-socat80.log 2>&1 &

for i in $(seq 1 180); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://sp-backend:8004/settings/machine_info/ || true)
  if [ "$code" != "000" ] && [ "$code" != "502" ]; then
    echo "backend machine_info=$code after ${i}x2s" >> /out/ui-ready.txt
    break
  fi
  sleep 2
done
echo "backend final=$code" >> /out/ui-ready.txt

Xvfb :99 -screen 0 1024x600x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
sleep 1
export DISPLAY=:99
export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/sp/usr/share/web/pad/main.qml
export QT_QPA_PLATFORM=xcb
export QTWEBENGINE_DISABLE_SANDBOX=1
export LIBGL_ALWAYS_SOFTWARE=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox"
export QTWEBENGINE_REMOTE_DEBUGGING=0.0.0.0:9222
export SP_UDISK=/mnt/UDISK
export SP_AUTO_QUIT_MS=86400000
/build/sp_shell > /out/ui-shell.log 2>&1 &
echo "UI READY" >> /out/ui-ready.txt
exec sleep infinity
