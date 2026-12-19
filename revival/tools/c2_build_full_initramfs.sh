#!/bin/bash
set -e
I=/root/c2/initramfs49-full
R=/opt/sonicpad-runtime
rm -rf "$I"
mkdir -p "$I/bin" "$I/sbin" "$I/lib" "$I/proc" "$I/sys" "$I/dev" "$I/dev/pts" "$I/tmp" "$I${R}/site" "$I${R}/config" "$I${R}/dict" "$I${R}/tools" "$I${R}/lib" "$I${R}/logs" "$I${R}/moonraker-data" "$I${R}/gcodes"
# busybox and applets
cp -L /root/sp_rootfs/bin/busybox "$I/bin/busybox"
for app in sh mount umount uname cat ls echo poweroff reboot sleep dmesg ip mkdir rm cp mv ps kill; do ln -sf busybox "$I/bin/$app"; done
ln -sf ../bin/busybox "$I/sbin/poweroff"; ln -sf ../bin/busybox "$I/sbin/reboot"
# glibc libs from stock rootfs
for lib in libc.so.6 libm.so.6 libpthread.so.0 libdl.so.2 librt.so.1 libutil.so.1 libgcc_s.so.1 libcrypt.so.1 libresolv.so.2 libnss_files.so.2; do
  if [ -e "/root/sp_rootfs/lib/$lib" ]; then cp -L "/root/sp_rootfs/lib/$lib" "$I/lib/$lib"; fi
done
cp -L /root/sp_rootfs/lib/ld-linux-aarch64.so.1 "$I/lib/ld-linux-aarch64.so.1"
# copy minimal libsodium from device (libnacl supports .so.18)
cp -L /root/sp_rootfs/usr/lib/libsodium.so.18 "$I${R}/lib/libsodium.so.18"
# runtime python and deps
cp -a /root/c2/python "$I${R}/python"
cp -a "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/klipper" "$I${R}/site/klipper"
cp -a "/mnt/h/Ai projects/SonicPad/artifacts/phase0c2/proto/site/moonraker" "$I${R}/site/moonraker"
# Klipper runtime code, c_helper, dictionary
mkdir -p "$I${R}/klipper/klippy"
cp -a /root/c2/src/klipper-0.14.0/klippy/. "$I${R}/klipper/klippy/"
cp /root/c2/src/klipper-0.14.0/out/klipper.dict "$I${R}/dict/klipper.dict"
# Moonraker package
mkdir -p "$I${R}/moonraker/moonraker"
cp -a /root/c2/src/moonraker-0.11.0/moonraker/. "$I${R}/moonraker/moonraker/"
# configs and probe
cp /root/c2/runtime/config/printer-sim.cfg "$I${R}/config/printer-sim.cfg"
cat > "$I${R}/config/moonraker.cfg" <<'EOF'
[server]
host: 127.0.0.1
port: 7125
klippy_uds_address: /tmp/klippy_uds

[authorization]
trusted_clients:
  127.0.0.1
  ::1
cors_domains:
  http://127.0.0.1:8000
  http://localhost:8000

[file_manager]
config_path: /opt/sonicpad-runtime/config
log_path: /opt/sonicpad-runtime/logs

[machine]
provider: system

[history]
[octoprint_compat]
EOF
cp "/mnt/h/Ai projects/SonicPad/tools/c2_ws_probe.py" "$I${R}/tools/c2_ws_probe.py"
cat > "$I/init" <<'EOF'
#!/bin/sh
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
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
$R/python/bin/python3.12 -c "import ssl, sqlite3, ctypes; print('ssl', ssl.OPENSSL_VERSION, 'sqlite', sqlite3.sqlite_version)" > /dev/console 2>&1
cd $R/klipper
PYTHONPATH=$R/site/klipper $R/python/bin/python3.12 klippy/klippy.py $R/config/printer-sim.cfg -o /tmp/klipper.out -d $R/dict/klipper.dict -a /tmp/klippy_uds -I /tmp/klippy_input -l /tmp/klipper.log >/tmp/klipper.stdout 2>&1 &
i=0
while [ ! -S /tmp/klippy_uds ] && [ $i -lt 40 ]; do sleep 1; i=$((i+1)); done
echo "klipper_socket=$([ -S /tmp/klippy_uds ] && echo yes || echo no)" > /dev/console
PYTHONPATH=$R/site/moonraker:$R/moonraker LD_LIBRARY_PATH=$R/lib:/lib:/usr/lib $R/python/bin/python3.12 $R/moonraker/moonraker/moonraker.py -d $R/moonraker-data -c $R/config/moonraker.cfg -l /tmp/moonraker.log >/tmp/moonraker.stdout 2>&1 &
i=0
while [ $i -lt 40 ]; do
  $R/python/bin/python3.12 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7125/server/info', timeout=1).read()" >/dev/null 2>&1 && break
  sleep 1; i=$((i+1))
done
sleep 2
echo "moonraker_info:" > /dev/console
$R/python/bin/python3.12 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:7125/server/info', timeout=3).read().decode()[:1200])" > /dev/console 2>&1
echo "printer_info:" > /dev/console
$R/python/bin/python3.12 -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:7125/printer/info', timeout=3).read().decode()[:800])" > /dev/console 2>&1
$R/python/bin/python3.12 $R/tools/c2_ws_probe.py 12 /tmp/ws.json > /tmp/ws.out 2>&1
echo "WS_RESULT:" > /dev/console
cat /tmp/ws.out > /dev/console 2>&1
echo "KLIPPER_LOG_TAIL:" > /dev/console
tail -8 /tmp/klipper.log > /dev/console 2>&1
echo "MOONRAKER_LOG_TAIL:" > /dev/console
tail -8 /tmp/moonraker.log > /dev/console 2>&1
echo "FULL49_TEST_DONE" > /dev/console
poweroff -f
EOF
chmod +x "$I/init"
cd "$I"
find . -print0 | cpio --null -o -H newc 2>/dev/null | gzip -1 > /root/c2/initramfs49-full.cpio.gz
ls -lh /root/c2/initramfs49-full.cpio.gz
du -sh "$I"