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
export PYTHONHASHSEED=0
export PYTHONFAULTHANDLER=1
export LD_LIBRARY_PATH=/opt/sonicpad-runtime/lib:/lib:/usr/lib
R=/opt/sonicpad-runtime
echo "C3_FULL49_BOOT_OK" > /dev/console
# Provide an entropy source to the offline VM.  Without this, a blocking
# getrandom() during Python/Moonraker startup can block because the initramfs
# has no disk/network/CRNG seed.  The image has no insmod applet, so use the
# init_module syscall from the private Python runtime.
$R/python/bin/python3.12 $R/tools/c3_load_modules.py \
  /lib/modules/4.9.0-13-arm64/kernel/drivers/char/hw_random/rng-core.ko \
  /lib/modules/4.9.0-13-arm64/kernel/drivers/virtio/virtio.ko \
  /lib/modules/4.9.0-13-arm64/kernel/drivers/virtio/virtio_ring.ko \
  /lib/modules/4.9.0-13-arm64/kernel/drivers/virtio/virtio_pci.ko \
  /lib/modules/4.9.0-13-arm64/kernel/drivers/char/hw_random/virtio-rng.ko \
  > /dev/console 2>&1
echo "C3_RNG entropy_avail=$(cat /proc/sys/kernel/random/entropy_avail 2>/dev/null)" > /dev/console
read UP REST < /proc/uptime; echo "C3_UPTIME_BOOT=$UP" > /dev/console
uname -a > /dev/console
$R/python/bin/python3.12 -VV > /dev/console 2>&1
echo "C3_SYSCALL_PROBE_BEGIN" > /dev/console
$R/python/bin/python3.12 $R/tools/c3_syscall_probe.py > /dev/console 2>&1
echo "C3_SYSCALL_PROBE_END" > /dev/console
mkdir -p /tmp/moonraker-logs
cd $R/klipper
PYTHONPATH=$R/site/klipper:$R/site/python-can $R/python/bin/python3.12 klippy/klippy.py $R/config/printer-sim.cfg -o /tmp/klipper.out -d $R/dict/klipper.dict -a /tmp/klippy_uds -I /tmp/klippy_input -l /tmp/klipper.log >/tmp/klipper.stdout 2>&1 &
read UP REST < /proc/uptime; echo "C3_KLIPPER_START=$UP" > /dev/console
i=0
while [ ! -S /tmp/klippy_uds ] && [ $i -lt 120 ]; do sleep 1; i=$((i+1)); done
read UP REST < /proc/uptime; echo "C3_KLIPPER_SOCKET=$UP socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)" > /dev/console
PYTHONPATH=$R/site/moonraker:$R/moonraker LD_LIBRARY_PATH=$R/lib:/lib:/usr/lib $R/python/bin/python3.12 $R/moonraker/moonraker/moonraker.py -d $R/moonraker-data -c $R/config/moonraker.cfg -l /tmp/moonraker.log >/tmp/moonraker.stdout 2>&1 &
read UP REST < /proc/uptime; echo "C3_MOONRAKER_START=$UP" > /dev/console
read UP REST < /proc/uptime; echo "C3_WAIT_BEGIN=$UP" > /dev/console
$R/python/bin/python3.12 $R/tools/c3_wait_http.py 1800 > /dev/console 2>&1
WRC=$?
read UP REST < /proc/uptime; echo "C3_WAIT_END=$UP rc=$WRC" > /dev/console
if [ "$WRC" = "0" ]; then
  echo "C3_HTTP_PROBE_BEGIN" > /dev/console
  $R/python/bin/python3.12 $R/tools/c3_full_http_probe.py > /dev/console 2>&1
  echo "C3_HTTP_PROBE_END" > /dev/console
  echo "C3_PYCAN_BEGIN" > /dev/console
  $R/python/bin/python3.12 $R/tools/c3_python_can_test.py > /dev/console 2>&1
  echo "C3_PYCAN_END" > /dev/console
  echo "C3_WS_BEGIN" > /dev/console
  $R/python/bin/python3.12 $R/tools/c2_ws_probe.py 15 /tmp/ws.json > /tmp/ws.out 2>&1
  cat /tmp/ws.out > /dev/console 2>&1
  echo "C3_WS_END" > /dev/console
fi
read UP REST < /proc/uptime; echo "C3_DIAGNOSTICS=$UP" > /dev/console
ps > /dev/console 2>&1
head -6 /proc/meminfo > /dev/console 2>&1
echo "C3_MOONRAKER_STDOUT_TAIL" > /dev/console
tail -60 /tmp/moonraker.stdout > /dev/console 2>&1
echo "C3_MOONRAKER_LOG_TAIL" > /dev/console
tail -80 /tmp/moonraker.log > /dev/console 2>&1
echo "C3_KLIPPER_LOG_TAIL" > /dev/console
tail -20 /tmp/klipper.log > /dev/console 2>&1
echo "C3_FULL49_TEST_DONE" > /dev/console
poweroff -f