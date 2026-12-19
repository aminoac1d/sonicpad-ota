PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S - <<'PY'
import time
print('monotonic', time.get_clock_info('monotonic'))
print('CLOCK_MONOTONIC', time.CLOCK_MONOTONIC)
for name in ('CLOCK_REALTIME','CLOCK_MONOTONIC','CLOCK_PROCESS_CPUTIME_ID','CLOCK_THREAD_CPUTIME_ID'):
    try: print('clock_getres', name, time.clock_getres(getattr(time,name)))
    except Exception as e: print('clock_getres', name, 'ERR', e)
try:
    print('CLOCK_MONOTONIC_RAW value', getattr(time,'CLOCK_MONOTONIC_RAW',None), 'clock_getres', time.clock_getres(getattr(time,'CLOCK_MONOTONIC_RAW',4)))
except Exception as e:
    print('CLOCK_MONOTONIC_RAW ERR', e)
# 100 x 1ms sleeps
d=[]
for i in range(100):
    a=time.monotonic_ns(); time.sleep(0.001); b=time.monotonic_ns(); d.append(b-a)
print('100x sleep(1ms) elapsed ns min/median/max:', min(d), sorted(d)[50], max(d))
print('sleep unique counts:', sorted(set(d))[:20])
# tight spin for 100k samples
vals=[]
for i in range(100000):
    vals.append(time.monotonic_ns())
diffs=[vals[i+1]-vals[i] for i in range(len(vals)-1)]
uniq=sorted(set(diffs))
print('spin 100k calls: unique delta count', len(uniq), 'smallest deltas', uniq[:20], 'largest', uniq[-10:])
print('spin timestamp span ns', vals[-1]-vals[0], 'unique timestamps', len(set(vals)))
# rough 1-second measurement against time.time
a=time.monotonic_ns(); ta=time.time_ns(); time.sleep(1.0); b=time.monotonic_ns(); tb=time.time_ns()
print('sleep 1s: monotonic_ns', b-a, 'realtime_ns', tb-ta)
PY