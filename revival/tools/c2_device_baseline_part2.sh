echo "===== clocksource ====="
cat /sys/devices/system/clocksource/clocksource0/current_clocksource 2>&1
cat /sys/devices/system/clocksource/clocksource0/available_clocksource 2>&1
echo "===== timer/clock python ====="
which python3.7 python3 2>&1
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S - <<'PY'
import time
print('monotonic', time.get_clock_info('monotonic'))
print('monotonic_raw', time.get_clock_info('monotonic_raw'))
print('realtime', time.get_clock_info('realtime'))
print('clock_getres MONOTONIC', time.clock_getres(time.CLOCK_MONOTONIC))
print('clock_getres MONOTONIC_RAW', time.clock_getres(getattr(time,'CLOCK_MONOTONIC_RAW',4)))
print('clock_getres REALTIME', time.clock_getres(time.CLOCK_REALTIME))
d=[]
for i in range(100):
    a=time.monotonic_ns(); time.sleep(0.001); b=time.monotonic_ns(); d.append(b-a)
print('100x sleep(1ms) elapsed ns min/median/max:', min(d), sorted(d)[50], max(d))
print('unique elapsed values:', sorted(set(d))[:20])
vals=[]
a=time.monotonic_ns()
while time.monotonic_ns()-a < 20000000:
    vals.append(time.monotonic_ns())
print('20ms spin samples:', len(vals), 'unique timestamps:', len(set(vals)), 'first spans:', [v-vals[0] for v in vals[:10]])
PY
echo "===== memory ====="
cat /proc/meminfo | head -25
free -m 2>&1
echo "===== storage / mount ====="
df -hT 2>&1
df -h /mnt/UDISK /mnt/exUDISK / /overlay 2>&1
df -i /mnt/UDISK / 2>&1
grep -E "UDISK|overlay|rootfs|/mnt|mmcblk" /proc/mounts | head -40
echo "===== UDISK filesystem details ====="
stat -f /mnt/UDISK 2>&1
stat -f /mnt/exUDISK 2>&1
mount 2>&1 | grep -E "UDISK|exUDISK|overlay|rootfs" | head -30
echo "===== key process memory/load ====="
cat /proc/loadavg
ps 2>&1 | head -40
echo "===== sizes ====="
du -sh /usr /mnt/UDISK /overlay 2>/dev/null
echo "===== end ====="