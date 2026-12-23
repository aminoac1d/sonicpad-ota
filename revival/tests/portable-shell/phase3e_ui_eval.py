#!/usr/bin/env python3
"""Evaluate one lab JS expression over CDP in the running UI container."""
import asyncio
import json
import sys
import websockets

sys.path.insert(0, "/tests")
from phase3e_ui_driver import connect_target


async def main():
    expr = sys.stdin.read()
    page = connect_target()
    ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=16 * 1024 * 1024)
    await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                              "params": {"expression": expr, "returnByValue": True,
                                         "awaitPromise": True}}))
    while True:
        r = json.loads(await ws.recv())
        if r.get("id") == 1:
            res = r.get("result", {}).get("result", {})
            if res.get("subtype") == "error":
                print("JSERR", res.get("description", "")[:800])
            else:
                print(json.dumps(res.get("value"), ensure_ascii=False)[:4000])
            break
    await ws.close()


if __name__ == "__main__":
    asyncio.run(main())
