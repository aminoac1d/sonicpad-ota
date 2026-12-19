#!/bin/bash
# Isolated x86_64 UI container: real vendor frontend bundle (nginx), simulated
# Moonraker/webcam, experimental Debian Qt shell with compiled MyClass.
set -u
export PATH=/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

# local simulated Moonraker + webcam for the frontend origin
python3 /tests/mock_moonraker.py > /out/ui-mock.log 2>&1 &
sleep 1

# nginx: vendor fluidd-pad static + same-origin API/WebSocket proxying
nginx -c /tests/nginx-ui.conf -g 'daemon off;' > /out/ui-nginx.log 2>&1 &
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8000/ || true)
  [ "$code" = "200" ] && break
  sleep 1
done
echo "nginx home=$code" > /out/ui-ready.txt

# wait for the arm64 Django container (qemu) to answer
for i in $(seq 1 120); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://sp-backend:8004/settings/machine_info/ || true)
  if [ "$code" != "000" ] && [ "$code" != "502" ]; then
    echo "backend machine_info=$code after ${i}x2s" >> /out/ui-ready.txt
    break
  fi
  sleep 2
done
echo "backend final=$code" >> /out/ui-ready.txt

# Xvfb for the Qt shell
Xvfb :99 -screen 0 1024x600x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
sleep 1
export DISPLAY=:99
export QML2_IMPORT_PATH=/qmlstubs
export SP_QML=/sp/usr/share/web/pad/main.qml
export QT_QPA_PLATFORM=xcb
export QTWEBENGINE_DISABLE_SANDBOX=1
export LIBGL_ALWAYS_SOFTWARE=1
export QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox"
export SP_UDISK=/mnt/UDISK

# baseline Qt shell run + screenshot
SP_SHOT=/out/ui-shell-home.png SP_SHOT_DELAY_MS=18000 SP_AUTO_QUIT_MS=26000 SP_SHOT_ONLY=1 \
  /build/sp_shell > /out/ui-shell-home.log 2>&1
echo "SHELL_RC=$?" >> /out/ui-shell-home.log

echo "UI READY" >> /out/ui-ready.txt
# stay alive so docker exec can run more checks
exec sleep infinity
