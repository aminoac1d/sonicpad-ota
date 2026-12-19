#!/usr/bin/env python3
"""Tiny CDP client for the isolated QtWebEngine run (offline, localhost)."""
import asyncio, json, sys, urllib.request, websockets

async def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9222
    expr = sys.argv[2] if len(sys.argv) > 2 else "document.title"
    if expr.startswith("@"):
        expr = open(expr[1:], encoding="utf-8").read()
    targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
    t = next((x for x in targets if x.get("type") == "page" and x.get("url", "").startswith("http")), None)
    if not t:
        print("NO PAGE TARGET"); return 2
    async with websockets.connect(t["webSocketDebuggerUrl"], max_size=16*1024*1024) as ws:
        msg = {"id": 1, "method": "Runtime.evaluate",
               "params": {"expression": expr, "awaitPromise": True, "returnByValue": True, "userGesture": True}}
        await ws.send(json.dumps(msg))
        while True:
            r = json.loads(await ws.recv())
            if r.get("id") == 1:
                res = r.get("result", {})
                if "exceptionDetails" in res:
                    print("EXCEPTION:", json.dumps(res["exceptionDetails"])[:1000])
                print(json.dumps(res.get("result", {}).get("value"), ensure_ascii=False)[:4000])
                break
    return 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
