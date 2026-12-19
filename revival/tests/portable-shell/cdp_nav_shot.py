#!/usr/bin/env python3
"""Navigate the isolated QtWebEngine page to a hash route, wait, record DOM
text and capture a PNG via CDP. Offline/localhost only."""
import asyncio, json, sys, base64, urllib.request, websockets

async def main():
    port = int(sys.argv[1]); route = sys.argv[2]; out = sys.argv[3]; wait = float(sys.argv[4]) if len(sys.argv) > 4 else 5
    targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
    t = next((x for x in targets if x.get("type") == "page" and x.get("url", "").startswith("http")), None)
    if not t:
        print("NO PAGE"); return 2
    async with websockets.connect(t["webSocketDebuggerUrl"], max_size=32*1024*1024) as ws:
        async def cmd(i, method, params=None):
            await ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i:
                    return r
        if route:
            await cmd(1, "Runtime.evaluate", {"expression": f"window.location.hash = {json.dumps(route)}", "userGesture": True})
        await asyncio.sleep(wait)
        r = await cmd(2, "Runtime.evaluate", {"expression": "location.href + '\\n' + document.body.innerText.slice(0,1200)", "returnByValue": True})
        print("PAGE:", r.get("result", {}).get("result", {}).get("value", ""))
        r = await cmd(3, "Page.captureScreenshot", {"format": "png"})
        data = r.get("result", {}).get("data")
        if data:
            open(out, "wb").write(base64.b64decode(data))
            print("SHOT:", out)
        else:
            print("SHOT FAIL:", json.dumps(r)[:400])
    return 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
