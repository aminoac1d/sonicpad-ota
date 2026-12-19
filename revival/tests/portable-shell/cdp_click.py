#!/usr/bin/env python3
"""Real CDP mouse click on an element returned by a JS expression."""
import asyncio, json, sys, urllib.request, websockets

async def main():
    port = int(sys.argv[1]); js = sys.argv[2]
    if js.startswith("@"):
        js = open(js[1:], encoding="utf-8").read()
    targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
    t = next(x for x in targets if x.get("type") == "page" and x.get("url", "").startswith("http"))
    async with websockets.connect(t["webSocketDebuggerUrl"], max_size=8*1024*1024) as ws:
        async def cmd(i, method, params=None):
            await ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i: return r
        r = await cmd(1, "Runtime.evaluate", {"expression": js, "returnByValue": True})
        v = r.get("result", {}).get("result", {}).get("value")
        print("RECT", v)
        if not v: return 1
        x, y = v.get("x"), v.get("y")
        await cmd(2, "Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})
        await cmd(3, "Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1})
        print("CLICKED", x, y)
    return 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
