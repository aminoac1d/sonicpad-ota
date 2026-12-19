#!/bin/sh
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts
mount -t devpts devpts /dev/pts
mount -t tmpfs tmpfs /tmp
ip link set lo up
export PATH=/bin:/sbin
export HOME=/tmp
export PYTHONDONTWRITEBYTECODE=1
export LD_LIBRARY_PATH=/opt/sonicpad-runtime/lib:/lib:/usr/lib
R=/opt/sonicpad-runtime
echo "FULL49_BOOT_OK" > /dev/console
uname -a > /dev/console
$R/python/bin/python3.12 -VV > /dev/console 2>&1
$R/python/bin/python3.12 -c "import ssl, sqlite3, ctypes, time; print('ssl', ssl.OPENSSL_VERSION, 'sqlite', sqlite3.sqlite_version); print('clock_get_info', time.get_clock_info('monotonic'))" > /dev/console 2>&1
mkdir -p /tmp/moonraker-logs
cd $R/klipper
PYTHONPATH=$R/site/klipper $R/python/bin/python3.12 klippy/klippy.py $R/config/printer-sim.cfg -o /tmp/klipper.out -d $R/dict/klipper.dict -a /tmp/klippy_uds -I /tmp/klippy_input -l /tmp/klipper.log >/tmp/klipper.stdout 2>&1 &
i=0
while [ ! -S /tmp/klippy_uds ] && [ $i -lt 40 ]; do sleep 1; i=$((i+1)); done
echo "klipper_socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)" > /dev/console
PYTHONPATH=$R/site/moonraker:$R/moonraker LD_LIBRARY_PATH=$R/lib:/lib:/usr/lib $R/python/bin/python3.12 $R/moonraker/moonraker/moonraker.py -d $R/moonraker-data -c $R/config/moonraker.cfg -l /tmp/moonraker.log >/tmp/moonraker.stdout 2>&1 &
sleep 90
echo "moonraker_wait_end" > /dev/console
$R/python/bin/python3.12 - <<'PY' > /dev/console 2>&1
import socket
try:
    s=socket.socket(); s.settimeout(5); s.connect(("127.0.0.1",7125))
    s.sendall(b"GET /server/info HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
    data=s.recv(2048)
    print("HTTP_OK", data[:1200].decode("utf-8","replace"))
    s.close()
except Exception as e:
    print("HTTP_ERR", repr(e))
PY
echo "PROBE_DONE" > /dev/console
echo "PS:" > /dev/console
ps > /dev/console 2>&1
echo "NET:" > /dev/console
$R/python/bin/python3.12 - <<'PY' > /dev/console 2>&1
for line in open('/proc/net/tcp'):
    print(line.rstrip())
PY
echo "KLIPPER_LOG_TAIL:" > /dev/console
tail -12 /tmp/klipper.log > /dev/console 2>&1
echo "MOONRAKER_LOG_TAIL:" > /dev/console
tail -25 /tmp/moonraker.log > /dev/console 2>&1
echo "FULL49_TEST_DONE" > /dev/console
poweroff -f