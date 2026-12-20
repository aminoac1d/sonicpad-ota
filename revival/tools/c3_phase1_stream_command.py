#!/usr/bin/env python3
"""Stream a remote read-only command's stdout to a local file.

The remote command is supplied as a shell script over stdin; stderr is kept
separate so binary output is not contaminated. The host rate-limits reads.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--host", required=True)
    ap.add_argument("--hostkey", required=True)
    ap.add_argument("--password-env", default="C3_DEVICE_PASSWORD")
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rate-mbps", type=float, default=2.0)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()
    password = os.environ.get(args.password_env)
    if not password:
        print("missing password env", file=sys.stderr)
        return 2
    code = open(args.script, "rb").read()
    err_path = args.out + ".stderr"
    start = time.time()
    h = hashlib.sha256()
    total = 0
    limit = args.rate_mbps * 1024 * 1024 if args.rate_mbps > 0 else None
    with open(args.out, "wb") as out, open(err_path, "wb") as err:
        p = subprocess.Popen(
            [args.plink, "-ssh", "-batch", "-hostkey", args.hostkey, "-pw", password,
             "root@%s" % args.host, "/bin/sh"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
        p.stdin.write(code)
        p.stdin.close()
        while True:
            chunk = p.stdout.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
            total += len(chunk)
            if limit:
                expected = total / limit
                elapsed = time.time() - start
                if elapsed < expected:
                    time.sleep(min(1.0, expected - elapsed))
        rc = p.wait()
    manifest = {
        "out": args.out, "bytes": total, "sha256": h.hexdigest(),
        "elapsed_seconds": time.time() - start, "rc": rc,
        "stderr": open(err_path, "r", encoding="utf-8", errors="replace").read()[-4000:],
    }
    open(args.out + ".manifest.json", "w").write(json.dumps(manifest, indent=2))
    print(json.dumps(manifest), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
