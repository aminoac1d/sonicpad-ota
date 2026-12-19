#!/usr/bin/env python3
"""Extract API route strings and Qt-bridge method calls from the vendor
fluidd-pad bundle (offline static scan)."""
import os, re, json

ROOT = r"H:\Ai projects\SonicPad"
FE = os.path.join(ROOT, r"artifacts\rootfs-subset\usr\share\fluidd-pad")
OUT = os.path.join(ROOT, r"artifacts\phase0b")

patterns = {
    "printer": re.compile(r"/printer/[A-Za-z0-9_./-]+"),
    "server": re.compile(r"/server/[A-Za-z0-9_./-]+"),
    "access": re.compile(r"/access/[A-Za-z0-9_./-]+"),
    "machine": re.compile(r"/machine/[A-Za-z0-9_./-]+"),
    "api": re.compile(r"/api/[A-Za-z0-9_./-]+"),
    "settings": re.compile(r"/settings/[A-Za-z0-9_./-]+"),
    "files": re.compile(r"/files/[A-Za-z0-9_./-]+"),
    "control": re.compile(r"/control/[A-Za-z0-9_./-]+"),
    "time_lapse": re.compile(r"/time_lapse/[A-Za-z0-9_./-]+"),
    "model": re.compile(r"/model/[A-Za-z0-9_./-]+"),
    "slice": re.compile(r"/slice/[A-Za-z0-9_./-]+"),
    "ws": re.compile(r"/websocket[^\"' ]*"),
    "native_method": re.compile(r'method\s*[:=]\s*"([a-zA-Z0-9_]+)"'),
    "websocket_api": re.compile(r'new WebSocket\("([^"]+)"'),
}
res = {k: set() for k in patterns}
qt_ctx = []
files_scanned = 0
for dirpath, _, files in os.walk(FE):
    for fn in files:
        if not (fn.endswith(".js") or fn.endswith(".html")):
            continue
        p = os.path.join(dirpath, fn)
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        files_scanned += 1
        for k, rx in patterns.items():
            for m in rx.finditer(text):
                val = m.group(1) if m.groups() else m.group(0)
                res[k].add(val)
        # native bridge calls: connect({method:"..." ...})
        for m in re.finditer(r'connect\(\{method:"([A-Za-z0-9_]+)"', text):
            qt_ctx.append((fn, m.group(1), text[max(0, m.start()-80):m.start()+160]))
        for m in re.finditer(r'qtModule[^\n]{0,200}', text):
            qt_ctx.append((fn, "qtModule", m.group(0)[:260]))

with open(os.path.join(OUT, "frontend_routes.json"), "w", encoding="utf-8") as f:
    json.dump({k: sorted(v) for k, v in res.items()}, f, indent=1)
print("files scanned:", files_scanned)
for k in ("printer", "server", "access", "machine", "api", "settings", "files", "control", "time_lapse", "model", "slice", "ws", "websocket_api"):
    print(f"\n== {k} ({len(res[k])}) ==")
    for v in sorted(res[k])[:80]:
        print("  ", v)
print(f"\n== native bridge methods ({len({x[1] for x in qt_ctx})}) ==")
for fn, meth, ctx in qt_ctx[:80]:
    print("  ", meth, "|", ctx.replace("\n", " ")[:200])
