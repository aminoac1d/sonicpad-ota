#!/bin/bash
set -e
M=/root/c2/src/moonraker-0.11.0
PY=/root/c2/python/bin/python3.12
SITE="/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker"
mkdir -p /root/c2/runtime/moonraker-data /root/c2/runtime/config /root/c2/runtime/logs
cat > /root/c2/runtime/config/moonraker.cfg <<'EOF'
[server]
host: 127.0.0.1
port: 7125
klippy_uds_address: /tmp/klippy_uds
enable_debug_logging: False

[authorization]
enabled: True
trusted_clients:
  127.0.0.1
  ::1
cors_domains:
  http://127.0.0.1:8000
  http://localhost:8000
  http://127.0.0.1:7125

[file_manager]
config_path: /root/c2/runtime/config
log_path: /root/c2/runtime/logs

[history]

[octoprint_compat]
EOF
if [ -f /root/c2/moonraker.pid ]; then kill $(cat /root/c2/moonraker.pid) 2>/dev/null || true; sleep 1; fi
pkill -f "moonraker/moonraker.py" 2>/dev/null || true
rm -f /root/c2/moonraker-live.log
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SITE:$M" LD_LIBRARY_PATH="/root/c2/runtime/lib:/root/sp_rootfs/usr/lib" nohup qemu-aarch64 -L /root/sp_rootfs "$PY" "$M/moonraker/moonraker.py" -d /root/c2/runtime/moonraker-data -c /root/c2/runtime/config/moonraker.cfg -l /root/c2/moonraker-live.log > /root/c2/moonraker-live.stdout 2>&1 &
echo $! > /root/c2/moonraker.pid
for i in $(seq 1 30); do curl -s --max-time 2 http://127.0.0.1:7125/server/info >/tmp/moonraker-info.json 2>/dev/null && break; sleep 1; done
echo "pid $(cat /root/c2/moonraker.pid)"; echo "== log tail =="; tail -40 /root/c2/moonraker-live.log 2>/dev/null; echo "== stdout tail =="; tail -30 /root/c2/moonraker-live.stdout; echo "== server info =="; head -c 1000 /tmp/moonraker-info.json 2>/dev/null; echo