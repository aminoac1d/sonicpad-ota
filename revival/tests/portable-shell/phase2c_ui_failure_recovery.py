#!/usr/bin/env python3
"""Original-UI failure and recovery validation (Phase 2C).

Selects the real STM32F042 profile whose pinned Klipper v0.14 image overflows
flash, submits the original Generate action, observes the original failure
toast after the frontend's polling window, cancels, and recovers by generating
the STM32F401 Ender-3 S1 Plus profile. No frontend code is modified.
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
from phase2b_ui_flow import JS_CLICK, shot


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--out", default="/out")
    ap.add_argument("--failure-timeout", type=float, default=300)
    ap.add_argument("--success-timeout", type=float, default=240)
    args = ap.parse_args()
    target = await connect_target(args.port)
    ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    cdp = CDP(ws)
    try:
        await wait_for(cdp, JS_READY, 90, "isDjongoOk and no overlay")
        await cdp.eval("window.location.hash='#/FirmwareTools'")
        await asyncio.sleep(2)
        await select(cdp, "Micro-controller Architecture", "STMicroelectronics STM32")
        await select(cdp, "Processor model", "STM32F042")
        await asyncio.sleep(1)
        body = await cdp.eval("document.body.innerText")
        print("FAILURE_SETUP", json.dumps(body[-700:], ensure_ascii=False), flush=True)
        ws = await shot(cdp, ws, args.port, args.out + "/08-failure-profile-selected.png")
        cdp = CDP(ws)
        await cdp.eval("document.querySelector('.generate-btn').click()")
        t0 = time.time()
        failure_seen = False
        last_body = ""
        while time.time() - t0 < args.failure_timeout:
            await asyncio.sleep(1)
            try:
                body = await cdp.eval("document.body.innerText")
                toast = await cdp.eval("(()=>{const t=Array.from(document.querySelectorAll('.van-toast')).filter(x=>getComputedStyle(x).display!=='none').map(x=>x.innerText.trim()).filter(Boolean);return t.join(' | ');})()")
            except Exception:
                try:
                    await ws.close()
                except Exception:
                    pass
                target = await connect_target(args.port)
                ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
                cdp = CDP(ws)
                continue
            last_body = body
            if toast and ("fail" in toast.lower() or "失败" in toast):
                failure_seen = True
                print("FAILURE_TOAST", json.dumps({"seconds": round(time.time() - t0, 1), "toast": toast}, ensure_ascii=False), flush=True)
                ws = await shot(cdp, ws, args.port, args.out + "/09-generate-failure.png")
                cdp = CDP(ws)
                break
        if not failure_seen:
            print("FAILURE_NOT_OBSERVED", json.dumps({"seconds": round(time.time() - t0, 1), "body": last_body[-600:]}, ensure_ascii=False), flush=True)
            return 2
        # The original frontend leaves the generate dialog up after the failure
        # toast; the original Cancel button is the recovery action.
        r = await cdp.eval(JS_CLICK % '"Cancel"')
        print("CANCEL", json.dumps(r, ensure_ascii=False), flush=True)
        await asyncio.sleep(1)
        await select(cdp, "Processor model", "STM32F401")
        await select(cdp, "Bootloader offset", "64KiB bootloader")
        await select(cdp, "Communication interface", "Serial (on USART1 PA10/PA9)")
        await cdp.eval("document.querySelector('.generate-btn').click()")
        t0 = time.time()
        final = None
        while time.time() - t0 < args.success_timeout:
            await asyncio.sleep(2)
            try:
                st = await cdp.eval(JS_FIND_FW)
            except Exception:
                try:
                    await ws.close()
                except Exception:
                    pass
                target = await connect_target(args.port)
                ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
                cdp = CDP(ws)
                continue
            if st and st.get("isExportDialogShow"):
                final = st
                break
        ws = await shot(cdp, ws, args.port, args.out + "/10-recovered-generate.png")
        cdp = CDP(ws)
        print("RECOVERY", json.dumps({"seconds": round(time.time() - t0, 1), "final": final}, ensure_ascii=False)[:1500], flush=True)
        return 0 if final else 3
    finally:
        try:
            await ws.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
