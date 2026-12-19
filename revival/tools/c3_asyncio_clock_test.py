import asyncio
import time

async def main():
    loop = asyncio.get_running_loop()
    print("loop._clock_resolution", repr(getattr(loop, "_clock_resolution", None)), flush=True)
    start = time.monotonic()
    async def sleeper(delay):
        await asyncio.sleep(delay)
        print(f"timer {delay:.2f}s fired at {time.monotonic() - start:.4f}s", flush=True)
    await asyncio.gather(*(sleeper(d) for d in (0.2, 0.5, 1.0)))
    print(f"all timers completed in {time.monotonic() - start:.4f}s", flush=True)

asyncio.run(main())
