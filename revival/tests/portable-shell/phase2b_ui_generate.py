#!/usr/bin/env python3
"""Drive the original SonicPad UI through Generate (and optionally Export).

Runs inside the isolated UI container and talks only to its local CDP endpoint.
It uses the unmodified frontend and main.qml; the lab MyClass compatibility
implementation returns a Klipper config to the original frontend, which then
uses the original /settings/printer/bin/ JSON contract against the local
Phase 2B builder.
"""
import argparse
import asyncio
import base64
import json
import sys
import time
import urllib.request
import websockets

JS_FIND_FW = r"""
(()=>{
  const root=document.querySelector('#app').__vue__;
  let found=null; const seen=new Set();
  function walk(v){
    if(!v||seen.has(v))return; seen.add(v);
    if(v.$data&&v.$data.firmwareObj){found=v;return;}
    for(const c of v.$children||[])walk(c);
  }
  walk(root);
  if(!found)return null;
  return {
    isExportDialogShow:found.isExportDialogShow,
    isGenerareDialogShow:found.isGenerareDialogShow,
    isRequestLoading:found.isRequestLoading,
    downloadUrl:found.downloadUrl,
    dn:found.dn,
    body:document.body.innerText.slice(0,1200),
    dialogs:Array.from(document.querySelectorAll('.van-dialog')).map(d=>({display:getComputedStyle(d).display,text:d.innerText.slice(0,500)}))
  };
})()
"""

JS_READY = r"""
(()=>{
  const root=document.querySelector('#app') && document.querySelector('#app').__vue__;
  return !!(root && root.$store && root.$store.state.common.isDjongoOk &&
            !document.querySelector('.system-reading'));
})()
"""


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.i = 0

    async def cmd(self, method, params=None):
        self.i += 1
        mid = self.i
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            r = json.loads(await self.ws.recv())
            if r.get("id") == mid:
                return r

    async def eval(self, expr):
        r = await self.cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                                "awaitPromise": True})
        res = r.get("result", {}).get("result", {})
        if res.get("subtype") == "error":
            raise RuntimeError(res.get("description", "JS error"))
        return res.get("value")

    async def shot(self, path):
        r = await self.cmd("Page.captureScreenshot", {"format": "png"})
        data = r.get("result", {}).get("data")
        if not data:
            raise RuntimeError("screenshot failed: %s" % json.dumps(r)[:200])
        open(path, "wb").write(base64.b64decode(data))
        return path


async def wait_for(cdp, sf, timeout, label):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        try:
            last = await cdp.eval(sf)
        except Exception as ex:
            last = str(ex)
        if last:
            return last
        await asyncio.sleep(1)
    raise RuntimeError("timeout waiting for %s; last=%r" % (label, last))


async def select(cdp, label, option):
    js = """
    (()=>{
      const items=Array.from(document.querySelectorAll('.firmware-tools_item'));
      const item=items.find(e=>{const d=e.querySelector(':scope > div');return d&&d.innerText.trim()===%s;});
      if(!item)return 'no label '+%s;
      const sel=item.querySelector('.select'); if(!sel)return 'no select';
      sel.click();
      const wrap=item.querySelector('.select_item_wrap');
      if(!wrap)return 'no wrap';
      const opt=Array.from(wrap.querySelectorAll('.select_item')).find(x=>x.innerText.trim()===%s);
      if(!opt)return 'no option '+%s+' in '+Array.from(wrap.querySelectorAll('.select_item')).map(x=>x.innerText.trim()).join('|');
      opt.click(); return 'ok';
    })()
    """ % (json.dumps(label), json.dumps(label), json.dumps(option), json.dumps(option))
    r = await cdp.eval(js)
    if r != "ok":
        raise RuntimeError("selection failed: %s (%s -> %s)" % (r, label, option))
    await asyncio.sleep(0.6)


async def connect_target(port):
    targets = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json" % port))
    target = next((x for x in targets if x.get("type") == "page" and
                   x.get("url", "").startswith("http://127.0.0.1:8000")), None)
    if not target:
        target = next(x for x in targets if x.get("type") == "page" and x.get("url", "").startswith("http"))
    return target


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--out", default="/out")
    ap.add_argument("--timeout", type=float, default=300)
    args = ap.parse_args()
    target = await connect_target(args.port)
    ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    cdp = CDP(ws)
    try:
        await wait_for(cdp, JS_READY, 90, "isDjongoOk and no overlay")
        await cdp.eval("window.location.hash='#/FirmwareTools'")
        await asyncio.sleep(2)
        body = await cdp.eval("document.body.innerText")
        if "Printer Firmware Tools" not in body:
            raise RuntimeError("FirmwareTools did not render: %s" % body[:300])
        await cdp.shot(args.out + "/02-firmware-tools-default.png")
        await select(cdp, "Micro-controller Architecture", "STMicroelectronics STM32")
        await select(cdp, "Processor model", "STM32F401")
        await select(cdp, "Bootloader offset", "64KiB bootloader")
        await select(cdp, "Communication interface", "Serial (on USART1 PA10/PA9)")
        await asyncio.sleep(1)
        state = await cdp.eval(JS_FIND_FW)
        await cdp.shot(args.out + "/03-firmware-tools-configured.png")
        print("CONFIGURED", json.dumps(state, ensure_ascii=False)[:1200], flush=True)
        await cdp.eval("document.querySelector('.generate-btn').click()")
    finally:
        await ws.close()
    # The original frontend deliberately waits 30 seconds before its first
    # result poll. Close the CDP socket during that wait, then reconnect to the
    # still-running original UI for the result/export observation.
    await asyncio.sleep(32)
    target = await connect_target(args.port)
    ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    cdp = CDP(ws)
    try:
        t0 = time.time()
        final = None
        while time.time() - t0 < args.timeout:
            try:
                st = await cdp.eval(JS_FIND_FW)
            except Exception:
                await ws.close()
                target = await connect_target(args.port)
                ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
                cdp = CDP(ws)
                continue
            if st and st.get("isExportDialogShow"):
                final = st
                break
            if st and not st.get("isRequestLoading") and not st.get("isGenerareDialogShow") and time.time() - t0 > 8:
                final = st
                break
            await asyncio.sleep(2)
        print("GENERATE", json.dumps(final, ensure_ascii=False), flush=True)
        try:
            await cdp.shot(args.out + "/04-after-generate.png")
        except Exception:
            try:
                await ws.close()
            except Exception:
                pass
            target = await connect_target(args.port)
            ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
            cdp = CDP(ws)
            await cdp.shot(args.out + "/04-after-generate.png")
        if not final or not final.get("isExportDialogShow"):
            return 2
        return 0
    finally:
        try:
            await ws.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
