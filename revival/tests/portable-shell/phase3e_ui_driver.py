#!/usr/bin/env python3
"""Phase 3E lab driver: original FirmwareTools Generate -> Export to USB.

Runs inside the disposable x86 QtWebEngine container. The vendor frontend/QML
are unmodified; only lab-only hardware state (serial_number and inserted USB)
is simulated in the page so the original buttons follow their normal code path.
No physical device, USB or printer is used.
"""
import argparse
import asyncio
import base64
import json
import sys
import time
import urllib.request

import websockets

SERIAL = "UI-LAB-RC3-0001"

JS_FIND_FW = r"""
(()=>{
  const root=document.querySelector('#app') && document.querySelector('#app').__vue__;
  if(!root)return null;
  let found=null; const seen=new Set();
  function walk(v){
    if(!v || seen.has(v))return; seen.add(v);
    if(v.$data && v.$data.firmwareObj){found=v;return;}
    for(const c of v.$children||[])walk(c);
  }
  walk(root);
  if(!found)return null;
  const s=found.$store;
  return {
    isExportDialogShow:found.isExportDialogShow,
    isGenerareDialogShow:found.isGenerareDialogShow,
    isRequestLoading:found.isRequestLoading,
    downloadUrl:found.downloadUrl,
    dn:found.dn,
    udiskStatus:!!(s && s.state.common.udiskStatus),
    hash:location.hash,
    body:document.body.innerText.slice(0,1800),
    dialogs:Array.from(document.querySelectorAll('.van-dialog')).map(d=>({
      display:getComputedStyle(d).display,text:d.innerText.slice(0,900)}))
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

JS_INSTALL_STATE = r"""
(()=>{
  window.__spFindFw=function(){
    const root=document.querySelector('#app') && document.querySelector('#app').__vue__;
    if(!root)return null;
    let found=null; const seen=new Set();
    function walk(v){
      if(!v||seen.has(v))return; seen.add(v);
      if(v.$data&&v.$data.firmwareObj){found=v;return;}
      for(const c of v.$children||[])walk(c);
    }
    walk(root); return found;
  };
  if(!window.__spLabTimer){
    window.__spLabTimer=setInterval(()=>{
      try{
        const fw=window.__spFindFw(); if(!fw)return;
        const store=fw.$store;
        if(!store.state.common.udiskStatus)store.commit('common/setUdiskStatus',true);
        const lm=store.getters['common/getLocalMachineInfo'];
        if(!lm || lm.serial_number!==%s){
          store.commit('common/setLocalMachineInfo',{serial_number:%s,machine_type:'Ender-3 S1 Plus'});
        }
        if(fw.dn!==%s)fw.dn=%s;
      }catch(e){}
    },50);
  }
  return true;
})()
""" % (json.dumps(SERIAL), json.dumps(SERIAL), json.dumps(SERIAL), json.dumps(SERIAL))


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.i = 0

    async def cmd(self, method, params=None, timeout=30):
        self.i += 1
        mid = self.i
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            raw = await asyncio.wait_for(self.ws.recv(), timeout=max(1, end - time.time()))
            r = json.loads(raw)
            if r.get("id") == mid:
                return r
        raise TimeoutError(method)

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
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        return path


def connect_target():
    targets = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=5))
    page = next((x for x in targets if x.get("type") == "page" and
                 x.get("url", "").startswith("http://127.0.0.1:8000")), None)
    if not page:
        page = next((x for x in targets if x.get("type") == "page" and x.get("url")), None)
    if not page:
        raise RuntimeError("no CDP page target")
    return page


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
    js = r"""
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
    await asyncio.sleep(0.7)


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


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/out")
    ap.add_argument("--timeout", type=float, default=300)
    args = ap.parse_args()
    ev = {"schema": "sonicpad-phase3e-original-ui-e2e/1",
          "environment": {
              "frontend": "original Fluidd Pad /usr/share/fluidd-pad (official 54.20 extraction)",
              "qml": "original /usr/share/web/pad/main.qml",
              "shell": "compatible x86_64 lab sp_shell (not vendor qt-browser)",
              "display": "Xvfb 1024x600, QtWebEngine CDP inside isolated sp-ui container",
              "web_stack": "RC2 nginx :8000/:80, vendor Django :8004, RC3 pooled routing proxy :8005, real local MCU builder :8070, lab Moonrakers",
              "state_simulation": "lab-only periodic Vuex commit for udiskStatus + serial_number (%s); no vendor file modified" % SERIAL,
              "physical_device": False,
              "external_network": False,
          }, "steps": [], "verified": {}, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    page = connect_target()
    ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    cdp = CDP(ws)
    ok = False
    try:
        await cdp.cmd("Page.enable")
        await cdp.cmd("Runtime.enable")
        await cdp.cmd("Page.reload", {"ignoreCache": True})
        await asyncio.sleep(2)
        await wait_for(cdp, JS_READY, 90, "isDjongoOk and no overlay")
        ev["steps"].append({"step": "page_ready", "ok": True})
        await cdp.eval("window.location.hash='#/FirmwareTools'")
        await asyncio.sleep(2)
        body = await cdp.eval("document.body.innerText")
        if "Printer Firmware Tools" not in body:
            raise RuntimeError("FirmwareTools did not render: " + body[:400])
        await cdp.eval(JS_INSTALL_STATE)
        await asyncio.sleep(0.8)
        await cdp.shot(args.out + "/phase3e-01-default.png")
        for label, option in (
                ("Micro-controller Architecture", "STMicroelectronics STM32"),
                ("Processor model", "STM32F401"),
                ("Bootloader offset", "64KiB bootloader"),
                ("Communication interface", "Serial (on USART1 PA10/PA9)")):
            await select(cdp, label, option)
        await asyncio.sleep(1)
        configured = await cdp.eval(JS_FIND_FW)
        ev["configured"] = configured
        await cdp.shot(args.out + "/phase3e-02-configured.png")
        if not configured or not configured.get("udiskStatus") or not configured.get("dn"):
            raise RuntimeError("lab state not ready: %r" % (configured,))
        # Reinforce state immediately before the real DOM click.
        await cdp.eval(JS_INSTALL_STATE)
        await cdp.eval("(()=>{const fw=window.__spFindFw();fw.$store.commit('common/setUdiskStatus',true);fw.dn=%s;return fw.dn})()" % json.dumps(SERIAL))
        await asyncio.sleep(0.2)
        r = await cdp.eval("(()=>{const b=document.querySelector('.generate-btn'); if(!b)return 'no-button'; b.click(); return 'clicked';})()")
        if r != "clicked":
            raise RuntimeError("generate click: %r" % (r,))
        ev["steps"].append({"step": "generate_click", "ok": True})
        t0 = time.time()
        final = None
        while time.time() - t0 < args.timeout:
            await asyncio.sleep(2)
            st = await cdp.eval(JS_FIND_FW)
            if st and st.get("isExportDialogShow"):
                final = st
                break
            if st and not st.get("isRequestLoading") and not st.get("isGenerareDialogShow") and time.time() - t0 > 12:
                final = st
                break
        ev["generate"] = final
        ev["generate_seconds"] = round(time.time() - t0, 1)
        await cdp.shot(args.out + "/phase3e-03-after-generate.png")
        if not final or not final.get("isExportDialogShow"):
            ev["verified"]["generate_to_export_dialog"] = False
            ev["error"] = "Generate did not reach the original export dialog"
            return 2
        ev["verified"]["generate_to_export_dialog"] = True
        ev["steps"].append({"step": "export_dialog", "ok": True})
        r = await cdp.eval(JS_CLICK % '"Export"')
        if not r or not r.get("ok"):
            raise RuntimeError("no Export button: %r" % (r,))
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/SelectExportWay"):
                break
        else:
            raise RuntimeError("did not navigate to SelectExportWay")
        await cdp.shot(args.out + "/phase3e-04-select-export.png")
        r = await cdp.eval(JS_CLICK % '"Export to USB flash drive"')
        if not r or not r.get("ok"):
            raise RuntimeError("no USB export option: %r" % (r,))
        for _ in range(30):
            await asyncio.sleep(0.5)
            if (await cdp.eval("location.hash")).startswith("#/FirmwareExport"):
                break
        else:
            raise RuntimeError("did not navigate to FirmwareExport")
        await cdp.shot(args.out + "/phase3e-05-export-location.png")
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
                        "body_tail": body[-600:]}
        ev["verified"]["export_to_usb"] = success
        ev["steps"].append({"step": "export_usb", "ok": success})
        await cdp.shot(args.out + "/phase3e-06-export-result.png")
        ok = success
        return 0 if success else 3
    except Exception as ex:
        ev["error"] = "%s: %s" % (type(ex).__name__, str(ex)[:800])
        try:
            await cdp.shot(args.out + "/phase3e-error.png")
        except Exception:
            pass
        return 1
    finally:
        ev["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        ev["ok"] = bool(ok)
        with open(args.out + "/ui-rc3-e2e.json", "w") as f:
            json.dump(ev, f, indent=2, sort_keys=True)
        await ws.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
