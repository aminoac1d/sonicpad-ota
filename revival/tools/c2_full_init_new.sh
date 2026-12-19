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
echo "moonraker_wait_begin" > /dev/console
sleep 120
echo "moonraker_wait_end" > /dev/console
echo "server_info:" > /dev/console
$R/python/bin/python3.12 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:7125/server/info', timeout=10).read().decode()[:1600])" > /dev/console 2>&1
echo "printer_info:" > /dev/console
$R/python/bin/python3.12 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:7125/printer/info', timeout=10).read().decode()[:1000])" > /dev/console 2>&1
echo "KLIPPER_LOG_TAIL:" > /dev/console
tail -12 /tmp/klipper.log > /dev/console 2>&1
echo "MOONRAKER_LOG_TAIL:" > /dev/console
tail -20 /tmp/moonraker.log > /dev/console 2>&1
echo "FULL49_TEST_DONE" > /dev/console
poweroff -f