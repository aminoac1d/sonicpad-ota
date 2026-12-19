#!/usr/bin/env python3
import re, collections, sys
path = sys.argv[1] if len(sys.argv) > 1 else "/out/backend-django.log"
lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
status = collections.Counter()
for l in lines:
    m = re.search(r'"(GET|POST|PUT|DELETE) ([^"]+)" (\d{3})', l)
    if m:
        path = m.group(2).split("?")[0]
        status[(m.group(1), path, m.group(3))] += 1
print("== endpoint status counts ==")
for (meth, p, code), n in sorted(status.items(), key=lambda x: (-x[1], x[0])):
    print(f"{n:5d} {meth:4s} {code} {p}")
print("\n== last 500 lines ==")
for l in [l for l in lines if re.search(r'" 500 ', l)][-10:]:
    print(l[:300])
print("\n== error types ==")
errs = collections.Counter()
for l in lines:
    m = re.match(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception)): (.*)", l)
    if m:
        errs[m.group(1) + ": " + m.group(2)[:120]] += 1
for e, n in errs.most_common(20):
    print(n, e)
