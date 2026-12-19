PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.7 -B -S - <<'PY'
import time, collections
vals=collections.Counter(); gres=collections.Counter()
for i in range(200):
    vals[time.get_clock_info('monotonic').resolution]+=1
    gres[time.clock_getres(time.CLOCK_MONOTONIC)]+=1
print('get_clock_info monotonic resolution values:', dict(vals))
print('time.clock_getres values:', dict(gres))
print('monotonic samples:', [time.monotonic_ns() for _ in range(5)])
try:
    import asyncio
    loop=asyncio.AbstractEventLoop()
    print('asyncio clock_resolution', loop._clock_resolution)
except Exception as e:
    print('asyncio probe error', repr(e))
PY