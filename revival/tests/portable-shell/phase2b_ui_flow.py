#!/usr/bin/env python3
"""Original SonicPad UI end-to-end flow: Generate -> Export to simulated USB.

Runs inside the isolated UI container against the local CDP endpoint. The
frontend and main.qml are the vendor files. The firmware endpoints are the
separate local Phase 2B builder; non-firmware lab endpoints are the isolated
compatibility backend.
"""
import argparse
import asyncio
import json
import sys
import time
import urllib.request
import websockets

from phase2b_ui_generate import (CDP, JS_FIND_FW, JS_READY, connect_target,
                                 select, wait_for)

JS_CLICK = r"""
((text)=>{
  const all=Array.from(document.querySelectorAll('button,.btn,.van-button,.van-dialog__confirm,.van-dialog__cancel'));
  const el=all.find(x=>{
    const s=getComputedStyle(x);
    return s.display!=='none' && s.visibility!=='hidden' && x.getBoundingClientRect().width>0 && x.innerText.trim()===text;
  });
  if(!el)return {ok:false,texts:all.filter(x=>getComputedStyle(x).display!=='none').map(x=>x.innerText.trim()).filter(Boolean)};
  el.click(); return {ok:true};
})(%s)
"""


async def shot(cdp, ws, port, path):
    try:
        await cdp.shot(path)
        return ws
    except Exception:
        try:
            await ws.close()
        except Exception:
            pass
        target = await connect_target(port)
        ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
        cdp = CDP(ws)
        await cdp.shot(path)
        return ws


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
        await shot(cdp, ws, args.port, args.out + "/02-firmware-tools-default.png")
        await select(cdp, "Micro-controller Architecture", "STMicroelectronics STM32")
        await select(cdp, "Processor model", "STM32F401")
        await select(cdp, "Bootloader offset", "64KiB bootloader")
        await select(cdp, "Communication interface", "Serial (on USART1 PA10/PA9)")
        await asyncio.sleep(1)
        await shot(cdp, ws, args.port, args.out + "/03-firmware-tools-configured.png")
        await cdp.eval("document.querySelector('.generate-btn').click()")
    finally:
        try:
            await ws.close()
        except Exception:
            pass

    # Original frontend waits 30 seconds before its first result poll.
    await asyncio.sleep(32)
    target = await connect_target(args.port)
    ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    cdp = CDP(ws)
    final = None
    try:
        t0 = time.time()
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
        ws = await shot(cdp, ws, args.port, args.out + "/04-firmware-generated.png")
        cdp = CDP(ws)
        print("GENERATE", json.dumps(final, ensure_ascii=False), flush=True)
        if not final or not final.get("isExportDialogShow"):
            return 2
        r = await cdp.eval(JS_CLICK % '"Export"')
        if not r or not r.get("ok"):
            raise RuntimeError("no Export button: %r" % (r,))
        for _ in range(20):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/SelectExportWay"):
                break
        ws = await shot(cdp, ws, args.port, args.out + "/05-select-export-way.png")
        cdp = CDP(ws)
        r = await cdp.eval(JS_CLICK % '"Export to USB flash drive"')
        if not r or not r.get("ok"):
            raise RuntimeError("no USB export option: %r" % (r,))
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/FirmwareExport"):
                break
        ws = await shot(cdp, ws, args.port, args.out + "/06-firmware-export-location.png")
        cdp = CDP(ws)
        r = await cdp.eval(JS_CLICK % '"OK"')
        if not r or not r.get("ok"):
            raise RuntimeError("no export OK button: %r" % (r,))
        success = False
        for _ in range(40):
            await asyncio.sleep(0.5)
            try:
                body = await cdp.eval("document.body.innerText")
            except Exception:
                continue
            if "Export successful" in body:
                success = True
                break
        ws = await shot(cdp, ws, args.port, args.out + "/07-export-success.png")
        cdp = CDP(ws)
        print("EXPORT", json.dumps({"success": success,
                                     "url": await cdp.eval("location.href"),
                                     "body": (await cdp.eval("document.body.innerText"))[-400:]}),
              flush=True)
        return 0 if success else 3
    finally:
        try:
            await ws.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
