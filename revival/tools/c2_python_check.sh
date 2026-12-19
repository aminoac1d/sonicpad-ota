#!/bin/bash
P=/root/c2/python/bin/python3.12
echo "== standalone python module check via qemu + device glibc =="
qemu-aarch64 -L /root/sp_rootfs "$P" - <<'PY'
import sys, ssl, sqlite3, zlib, ctypes, hashlib, asyncio
print("python", sys.version)
print("prefix", sys.prefix)
print("openssl", ssl.OPENSSL_VERSION)
print("sqlite", sqlite3.sqlite_version)
print("ctypes", ctypes.__file__)
# quick sqlite
c=sqlite3.connect(':memory:'); c.execute('create table t(x)'); c.execute('insert into t values(42)'); print("sqlite query", c.execute('select x from t').fetchone()); c.close()
print("ssl wrap", type(ssl.create_default_context()).__name__)
PY
echo "rc=$?"
echo "== qemu host internet HTTPS test =="
qemu-aarch64 -L /root/sp_rootfs "$P" - <<'PY'
import urllib.request
try:
    r=urllib.request.urlopen('https://www.python.org/', timeout=20)
    print('https status', r.status, 'bytes', len(r.read(100)))
except Exception as e:
    print('https error', type(e).__name__, e)
PY
echo "rc=$?"