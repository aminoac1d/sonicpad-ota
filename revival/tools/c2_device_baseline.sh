echo "===== uname ====="
uname -a
cat /proc/version
echo "===== cpu ====="
grep -E "^(processor|model name|Hardware|Revision|CPU architecture|Features)" /proc/cpuinfo | head -40
echo "===== glibc / loader ====="
getconf GNU_LIBC_VERSION 2>&1
ls -l /lib/libc.so.6 /lib/ld-linux-aarch64.so.1 2>&1
/lib/ld-linux-aarch64.so.1 2>&1 | head -3
echo "===== os release ====="
cat /etc/openwrt_release 2>/dev/null
cat /etc/os-release 2>/dev/null
echo "===== config.gz ====="
ls -l /proc/config.gz 2>&1
if [ -r /proc/config.gz ]; then zcat /proc/config.gz | grep -E "CONFIG_(LOCALVERSION|IKCONFIG|PREEMPT|HZ|HIGH_RES_TIMERS|POSIX_TIMERS|FUTEX|EPOLL|SIGNALFD|TIMERFD|EVENTFD|INOTIFY_USER|FANOTIFY|SECCOMP|SECCOMP_FILTER|CGROUP|NAMESPACES|USER_NS|NET_NS|PID_NS|IPC_NS|UTS_NS|CHECKPOINT_RESTORE|MEMCG|BLK_DEV_INITRD|DEVTMPFS|PROC_FS|SYSFS|TMPFS|SQUASHFS|EXT4_FS|VFAT_FS|VIRTIO|RTC|ARCH_TIMER|ARM_ARCH_TIMER|GENERIC_CLOCKEVENTS|NO_HZ|TICK_ONESHOT|POSIX_CPU_TIMERS|FUTEX_PI)" | head -120; fi
echo "===== clocksource ====="
cat /sys/devices/system/clocksource/clocksource0/current_clocksource 2>&1
cat /sys/devices/system/clocksource/clocksource0/available_clocksource 2>&1
echo "===== python clock info (read-only, no bytecode) ====="
which python3.7 python3 2>&1
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S -c "import time; print('monotonic', time.get_clock_info('monotonic')); print('monotonic_raw', time.get_clock_info('monotonic_raw')); print('realtime', time.get_clock_info('realtime')); print('clock_getres MONOTONIC', time.clock_getres(time.CLOCK_MONOTONIC)); print('clock_getres MONOTONIC_RAW', time.clock_getres(getattr(time,'CLOCK_MONOTONIC_RAW',4))); print('clock_getres REALTIME', time.clock_getres(time.CLOCK_REALTIME))" 2>&1
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S -c "import time; d=[]; 
for i in range(100):
 a=time.monotonic_ns(); time.sleep(0.001); b=time.monotonic_ns(); d.append(b-a)
print('100x sleep(1ms) elapsed ns min/median/max:', min(d), sorted(d)[50], max(d), 'unique=', sorted(set(d))[:10])" 2>&1
echo "===== memory ====="
cat /proc/meminfo | head -25
free -m 2>&1
echo "===== storage / mount ====="
df -hT 2>&1
df -h /mnt/UDISK /mnt/exUDISK / /overlay 2>&1
df -i /mnt/UDISK / 2>&1
grep -E "UDISK|overlay|rootfs|/mnt|mmcblk" /proc/mounts | head -30
echo "===== UDISK filesystem details ====="
stat -f /mnt/UDISK 2>&1
stat -f /mnt/exUDISK 2>&1
mount 2>&1 | grep -E "UDISK|exUDISK|overlay|rootfs" | head -20
echo "===== key process memory/load ====="
cat /proc/loadavg
ps 2>&1 | head -30
echo "===== sizes ====="
du -sh /usr /mnt/UDISK /overlay 2>/dev/null
echo "===== end ====="