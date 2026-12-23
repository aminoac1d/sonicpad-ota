#!/usr/bin/env python3
"""End-to-end RC3 original-UI Generate->Export lab flow with CDP reconnect.

QtWebEngine's lab DevTools socket can drop during a long compiler wait. This
driver reconnects for read-only polling and, only if the slow QEMU builder
outlives the frontend's built-in 30x6s poll window, calls the original
component's own ``searchResult`` method to perform the next result poll. The
vendor frontend files are never modified.
"""
import argparse
import asyncio
import json
import sys
import time
import urllib.request

import websockets

sys.path.insert(0, "/tests")
from phase3e_ui_driver import (CDP, JS_CLICK, JS_FIND_FW, JS_INSTALL_STATE,
                               JS_READY, SERIAL, connect_target, select, wait_for)


async def eval_once(expr):
    page = connect_target()
    ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    try:
        await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                  "params": {"expression": expr, "returnByValue": True,
                                             "awaitPromise": True}}))
        while True:
            r = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
            if r.get("id") == 1:
                res = r.get("result", {}).get("result", {})
                if res.get("subtype") == "error":
                    raise RuntimeError(res.get("description", "JS error")[:400])
                return res.get("value")
    finally:
        await ws.close()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/out")
    ap.add_argument("--generate-timeout", type=float, default=330)
    args = ap.parse_args()
    ev = {"schema": "sonicpad-phase3e-ui-full-e2e/1",
          "environment": {
              "frontend": "original vendor Fluidd Pad from official 54.20 extraction",
              "qml": "original /usr/share/web/pad/main.qml",
              "shell": "compatible x86_64 lab sp_shell (not vendor qt-browser)",
              "display": "Xvfb 1024x600 + QtWebEngine CDP in isolated container",
              "web_stack": "RC2 nginx 80/8000, vendor Django 8004, RC3 pooled routing proxy 8005, real local MCU builder 8070 (target ARM64 Python/GCC under QEMU); no Moonraker instance active during this UI run (FirmwareTools Generate/Export does not require it)",
              "lab_state": "serial %s and inserted-USB status simulated in page only" % SERIAL,
              "physical_device": False,
              "external_network": False,
          }, "steps": [], "manual_poll_calls": [], "errors": []}
    started = time.time()
    ws = None
    try:
        page = connect_target()
        ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
        cdp = CDP(ws)
        await cdp.cmd("Page.enable")
        await cdp.cmd("Runtime.enable")
        await cdp.cmd("Page.reload", {"ignoreCache": True})
        await asyncio.sleep(2)
        await wait_for(cdp, JS_READY, 90, "isDjongoOk and no overlay")
        ev["steps"].append({"step": "page_ready", "t": round(time.time() - started, 1)})
        await cdp.eval("window.location.hash='#/FirmwareTools'")
        await asyncio.sleep(2)
        body = await cdp.eval("document.body.innerText")
        if "Printer Firmware Tools" not in body:
            raise RuntimeError("FirmwareTools did not render: " + body[:400])
        await cdp.eval(JS_INSTALL_STATE)
        await asyncio.sleep(0.8)
        await cdp.shot(args.out + "/phase3e-full-01-default.png")
        for label, option in (
                ("Micro-controller Architecture", "STMicroelectronics STM32"),
                ("Processor model", "STM32F401"),
                ("Bootloader offset", "64KiB bootloader"),
                ("Communication interface", "Serial (on USART1 PA10/PA9)")):
            await select(cdp, label, option)
        await asyncio.sleep(1)
        configured = await cdp.eval(JS_FIND_FW)
        ev["configured"] = configured
        await cdp.shot(args.out + "/phase3e-full-02-configured.png")
        if not configured or not configured.get("udiskStatus") or not configured.get("dn"):
            raise RuntimeError("lab state not ready: %r" % (configured,))
        await cdp.eval(JS_INSTALL_STATE)
        await cdp.eval("(()=>{const fw=window.__spFindFw();fw.$store.commit('common/setUdiskStatus',true);fw.dn=%s;return fw.dn})()" % json.dumps(SERIAL))
        await asyncio.sleep(0.2)
        r = await cdp.eval("(()=>{const b=document.querySelector('.generate-btn'); if(!b)return 'no-button'; b.click(); return 'clicked';})()")
        if r != "clicked":
            raise RuntimeError("generate click: %r" % (r,))
        ev["steps"].append({"step": "generate_click", "t": round(time.time() - started, 1)})
        try:
            await ws.close()
        except Exception:
            pass
        ws = None
        click_t = time.time()
        export_state = None
        last_poll = 0.0
        last_manual_poll = 0.0
        while time.time() - click_t < args.generate_timeout:
            await asyncio.sleep(2.5)
            try:
                st = await eval_once(JS_FIND_FW)
            except Exception as ex:
                ev["errors"].append("state poll: %s: %s" % (type(ex).__name__, str(ex)[:120]))
                continue
            now = time.time() - click_t
            if st and st.get("isExportDialogShow"):
                export_state = st
                break
            # The target runs the ARM compiler under QEMU, far slower than the
            # physical device. If the frontend's built-in polls have timed out,
            # ask the original component for one more read-only result poll.
            if now > 190 and time.time() - last_manual_poll > 8:
                last_manual_poll = time.time()
                try:
                    r = await eval_once("(()=>{const fw=window.__spFindFw();if(!fw)return 'no-fw';fw.searchResult();return 'polled';})()")
                    ev["manual_poll_calls"].append({"t": round(now, 1), "result": r})
                except Exception as ex:
                    ev["errors"].append("manual poll: %s: %s" % (type(ex).__name__, str(ex)[:120]))
            if st and not st.get("isRequestLoading") and not st.get("isGenerareDialogShow") and now > 12:
                export_state = st
                break
        ev["generate"] = export_state
        ev["generate_seconds"] = round(time.time() - click_t, 1)
        if not export_state or not export_state.get("isExportDialogShow"):
            ev["errors"].append("Generate did not reach export dialog")
            return 2
        ev["steps"].append({"step": "export_dialog", "t": round(time.time() - started, 1)})

        page = connect_target()
        ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
        cdp = CDP(ws)
        await cdp.cmd("Page.enable")
        await cdp.cmd("Runtime.enable")
        ev["steps"].append({"step": "cdp_reconnected_for_export", "ok": True})
        await cdp.shot(args.out + "/phase3e-full-03-export-dialog.png")
        r = await cdp.eval(JS_CLICK % '"Export"')
        if not r or not r.get("ok"):
            raise RuntimeError("no Export button: %r" % (r,))
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/SelectExportWay"):
                break
        else:
            raise RuntimeError("did not navigate to SelectExportWay")
        await cdp.shot(args.out + "/phase3e-full-04-select-export.png")
        r = await cdp.eval(JS_CLICK % '"Export to USB flash drive"')
        if not r or not r.get("ok"):
            raise RuntimeError("no USB export option: %r" % (r,))
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/FirmwareExport"):
                break
        else:
            raise RuntimeError("did not navigate to FirmwareExport")
        ev["export_page_body"] = (await cdp.eval("document.body.innerText"))[-900:]
        await cdp.shot(args.out + "/phase3e-full-05-export-location.png")
        r = await cdp.eval(JS_CLICK % '"OK"')
        if not r or not r.get("ok"):
            raise RuntimeError("no export OK button: %r" % (r,))
        success = False
        body = ""
        for _ in range(60):
            await asyncio.sleep(0.5)
            try:
                body = await cdp.eval("document.body.innerText")
            except Exception:
                continue
            if "Export successful" in body:
                success = True
                break
        ev["export"] = {"success": success, "url": await cdp.eval("location.href"),
                        "body_tail": body[-700:]}
        ev["steps"].append({"step": "export_usb", "ok": success})
        await cdp.shot(args.out + "/phase3e-full-06-export-result.png")
        ev["ok"] = bool(success)
        ev["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(args.out + "/ui-rc3-full-e2e.json", "w") as f:
            json.dump(ev, f, indent=2, sort_keys=True)
        return 0 if success else 3
    except Exception as ex:
        ev["errors"].append("%s: %s" % (type(ex).__name__, str(ex)[:900]))
        ev["ok"] = False
        ev["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        # best-effort screenshot via a fresh connection
        try:
            page = connect_target()
            ws2 = await websockets.connect(page["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
            cdp2 = CDP(ws2)
            await cdp2.shot(args.out + "/phase3e-full-error.png")
            await ws2.close()
        except Exception:
            pass
        with open(args.out + "/ui-rc3-full-e2e.json", "w") as f:
            json.dump(ev, f, indent=2, sort_keys=True)
        return 1
    finally:
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
