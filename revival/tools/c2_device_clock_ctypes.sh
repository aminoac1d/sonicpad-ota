echo "uptime:"; cat /proc/uptime
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S - <<'PY'
import time, ctypes
print('python time.clock_getres:')
for name in ('CLOCK_REALTIME','CLOCK_MONOTONIC'):
    try: print(' ', name, time.clock_getres(getattr(time,name)))
    except Exception as e: print(' ', name, 'ERR', e)
class TS(ctypes.Structure):
    _fields_=[('tv_sec',ctypes.c_long),('tv_nsec',ctypes.c_long)]
libc=ctypes.CDLL('libc.so.6', use_errno=True)
for clk,name in [(0,'REALTIME'),(1,'MONOTONIC'),(4,'MONOTONIC_RAW')]:
    ts=TS(123456789,987654321)
    r=libc.clock_getres(clk, ctypes.byref(ts))
    print('libc.clock_getres', name, 'ret', r, 'errno', ctypes.get_errno(), 'ts', ts.tv_sec, ts.tv_nsec)
for clk,name in [(0,'REALTIME'),(1,'MONOTONIC'),(4,'MONOTONIC_RAW')]:
    ts=TS(0,0)
    r=libc.clock_gettime(clk, ctypes.byref(ts))
    print('libc.clock_gettime', name, 'ret', r, 'errno', ctypes.get_errno(), 'ts', ts.tv_sec, ts.tv_nsec)
PY