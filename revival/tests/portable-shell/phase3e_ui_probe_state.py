#!/usr/bin/env python3
"""Read current FirmwareTools state from the running UI lab via CDP (no clicks)."""
import asyncio
import json
import sys
import urllib.request
import websockets

sys.path.insert(0, "/tests")
from phase3e_ui_driver import JS_FIND_FW, connect_target


async def main():
    page = connect_target()
    ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=16 * 1024 * 1024)
    mid = 1
    await ws.send(json.dumps({"id": mid, "method": "Runtime.evaluate",
                              "params": {"expression": JS_FIND_FW, "returnByValue": True}}))
    while True:
        r = json.loads(await ws.recv())
        if r.get("id") == mid:
            print(json.dumps(r.get("result", {}).get("result", {}).get("value"), ensure_ascii=False)[:5000])
            break
    await ws.close()


if __name__ == "__main__":
    asyncio.run(main())
