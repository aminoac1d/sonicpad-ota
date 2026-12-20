#!/usr/bin/env python3
"""Run a read-only shell snippet on the device via PuTTY plink.

The script is provided on stdin to the remote /bin/sh and its combined output is
saved to a local file. Credentials come from the named environment variable.
"""
import argparse
import os
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--host", required=True)
    ap.add_argument("--hostkey", required=True)
    ap.add_argument("--password-env", default="C3_DEVICE_PASSWORD")
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=300)
    args = ap.parse_args()
    password = os.environ.get(args.password_env)
    if not password:
        print("missing environment variable %s" % args.password_env, file=sys.stderr)
        return 2
    with open(args.script, "rb") as f:
        code = f.read()
    p = subprocess.run(
        [args.plink, "-ssh", "-batch", "-hostkey", args.hostkey, "-pw", password,
         "root@%s" % args.host, "/bin/sh"],
        input=code, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=args.timeout)
    with open(args.out, "wb") as f:
        f.write(p.stdout)
    print("remote rc=%s output_bytes=%d" % (p.returncode, len(p.stdout)))
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
