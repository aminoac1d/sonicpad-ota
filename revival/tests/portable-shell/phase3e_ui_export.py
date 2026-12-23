#!/usr/bin/env python3
"""Continue the Phase 3E original UI flow from the generated/export dialog."""
import argparse
import asyncio
import json
import sys
import time

import websockets

sys.path.insert(0, "/tests")
from phase3e_ui_driver import CDP, JS_CLICK, connect_target


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/out")
    args = ap.parse_args()
    ev = {"schema": "sonicpad-phase3e-original-ui-export/1", "steps": [],
          "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    page = connect_target()
    ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    cdp = CDP(ws)
    ok = False
    try:
        await cdp.cmd("Page.enable")
        await cdp.cmd("Runtime.enable")
        body = await cdp.eval("document.body.innerText")
        ev["before"] = body[-700:]
        if "The firmware file has been generated" not in body:
            raise RuntimeError("not at generated/export dialog: " + body[-400:])
        await cdp.shot(args.out + "/phase3e-04-export-dialog.png")
        r = await cdp.eval(JS_CLICK % '"Export"')
        if not r or not r.get("ok"):
            raise RuntimeError("no Export button: %r" % (r,))
        ev["steps"].append({"step": "click_export", "ok": True})
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/SelectExportWay"):
                break
        else:
            raise RuntimeError("did not navigate to SelectExportWay")
        await cdp.shot(args.out + "/phase3e-05-select-export.png")
        r = await cdp.eval(JS_CLICK % '"Export to USB flash drive"')
        if not r or not r.get("ok"):
            raise RuntimeError("no USB export option: %r" % (r,))
        ev["steps"].append({"step": "select_usb", "ok": True})
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/FirmwareExport"):
                break
        else:
            raise RuntimeError("did not navigate to FirmwareExport")
        ev["export_page_body"] = (await cdp.eval("document.body.innerText"))[-900:]
        await cdp.shot(args.out + "/phase3e-06-export-location.png")
        r = await cdp.eval(JS_CLICK % '"OK"')
        if not r or not r.get("ok"):
            raise RuntimeError("no export OK button: %r" % (r,))
        ev["steps"].append({"step": "click_ok", "ok": True})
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
        ev["ok"] = success
        await cdp.shot(args.out + "/phase3e-07-export-result.png")
        ok = success
        return 0 if success else 3
    except Exception as ex:
        ev["error"] = "%s: %s" % (type(ex).__name__, str(ex)[:900])
        try:
            await cdp.shot(args.out + "/phase3e-export-error.png")
        except Exception:
            pass
        return 1
    finally:
        ev["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        ev["ok"] = bool(ok)
        with open(args.out + "/ui-rc3-export.json", "w") as f:
            json.dump(ev, f, indent=2, sort_keys=True)
        await ws.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
