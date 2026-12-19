#!/bin/bash
# E4 (Debian 12 x86_64): does the vendor Fluidd-pad frontend EXECUTE on Debian?
# Serve the shipped static bundle and load it in Debian's headless Chromium.
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends chromium python3 >/dev/null 2>&1
echo "chromium: $(chromium --version 2>&1)"

cd /sp/usr/share/fluidd-pad || exit 1
python3 -m http.server 8088 --bind 127.0.0.1 >/tmp/http.log 2>&1 &
HTTP_PID=$!
sleep 2
curl -s -o /dev/null -w "index.html -> %{http_code}\n" http://127.0.0.1:8088/index.html
curl -s http://127.0.0.1:8088/index.html | head -c 400; echo

echo
echo "== headless chromium: DOM after boot =="
timeout 90 chromium --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage \
  --virtual-time-budget=8000 --dump-dom http://127.0.0.1:8088/index.html 2>/tmp/chromium.err \
  > /tmp/dom.html
echo "rc=$?  dom_bytes=$(wc -c </tmp/dom.html)"
grep -o '<div id="app"[^>]*>.\{0,200\}' /tmp/dom.html | head -2
echo "--- app markers ---"
grep -oE '(fluidd|app-|v-application|class="[^"]{0,40}")' /tmp/dom.html | sort | uniq -c | sort -rn | head -12
echo "--- fatal console/network errors ---"
grep -iE "ERR_|Failed to load|Uncaught|fatal" /tmp/chromium.err | head -8

echo
echo "== screenshot =="
timeout 90 chromium --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage \
  --virtual-time-budget=8000 --window-size=1024,600 --screenshot=/tmp/fluidd-pad.png \
  http://127.0.0.1:8088/index.html >/dev/null 2>&1
ls -l /tmp/fluidd-pad.png 2>/dev/null && cp /tmp/fluidd-pad.png /out/fluidd-pad-debian.png
kill $HTTP_PID 2>/dev/null
