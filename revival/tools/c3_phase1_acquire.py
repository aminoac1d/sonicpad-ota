#!/usr/bin/env python3
"""Read-only device acquisition to the workstation via a bounded-rate stream.

The remote side runs vendor Python 3.7, reads one block device, writes a gzip
stream (or raw bytes) to stdout, and reports the SHA-256 of the exact raw bytes
on stderr. Nothing is written on the device. The host rate-limits its reads and
optionally logs device health during the transfer.
"""
import argparse
import gzip
import hashlib
import json
import os
import subprocess
import sys
import threading
import time


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def health_loop(stop, args, password, log_path):
    script = (
        "echo === $(date) ===\n"
        "cat /proc/uptime\n"
        "cat /proc/loadavg\n"
        "grep -E '^(MemAvailable|MemTotal|MemFree):' /proc/meminfo\n"
        "cat /sys/block/mmcblk0/device/life_time 2>/dev/null\n"
        "cat /sys/block/mmcblk0/device/pre_eol_info 2>/dev/null\n"
        "dmesg 2>/dev/null | grep -Ei 'mmc0|mmcblk0|sdc2' | tail -n 20\n"
        "echo === end ===\n"
    )
    with open(log_path, "a") as out:
        while not stop.is_set():
            try:
                p = subprocess.run(
                    [args.plink, "-ssh", "-batch", "-hostkey", args.hostkey,
                     "-pw", password, "root@%s" % args.host, "/bin/sh"],
                    input=script.encode(), stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, timeout=60)
                out.write(p.stdout.decode("utf-8", "replace"))
                out.flush()
            except Exception as e:
                out.write("HEALTH_PROBE_ERROR %r\n" % (e,))
                out.flush()
            stop.wait(args.health_interval)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--host", required=True)
    ap.add_argument("--hostkey", required=True)
    ap.add_argument("--password-env", default="C3_DEVICE_PASSWORD")
    ap.add_argument("--device", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--compress", action="store_true")
    ap.add_argument("--rate-mbps", type=float, default=2.0)
    ap.add_argument("--health-interval", type=int, default=30)
    args = ap.parse_args()
    password = os.environ.get(args.password_env)
    if not password:
        print("missing password env", file=sys.stderr)
        return 2
    os.makedirs(args.out_dir, exist_ok=True)
    suffix = ".img.gz" if args.compress else ".img"
    out_path = os.path.join(args.out_dir, args.name + suffix)
    sha_path = os.path.join(args.out_dir, args.name + suffix + ".sha256")
    manifest_path = os.path.join(args.out_dir, args.name + ".manifest.json")
    health_path = os.path.join(args.out_dir, args.name + ".health.log")
    raw_temp = os.path.join(args.out_dir, args.name + ".raw.tmp") if args.compress else out_path
    code = (
        "import gzip, hashlib, sys\n"
        "path = %r\n"
        "compress = %r\n"
        "h = hashlib.sha256()\n"
        "out = sys.stdout.buffer\n"
        "sink = gzip.GzipFile(fileobj=out, mode='wb', compresslevel=1) if compress else out\n"
        "with open(path, 'rb', buffering=0) as f:\n"
        "    while True:\n"
        "        b = f.read(4 * 1024 * 1024)\n"
        "        if not b:\n"
        "            break\n"
        "        h.update(b)\n"
        "        sink.write(b)\n"
        "if compress:\n"
        "    sink.close()\n"
        "out.flush()\n"
        "sys.stderr.write('RAW_SHA256=%%s\\n' %% h.hexdigest())\n"
        "sys.stderr.flush()\n"
    ) % (args.device, args.compress)
    err_path = os.path.join(args.out_dir, args.name + ".remote.stderr")
    stop = threading.Event()
    health = threading.Thread(target=health_loop,
                              args=(stop, args, password, health_path), daemon=True)
    health.start()
    start = time.time()
    comp_sha = hashlib.sha256()
    total = 0
    limit = args.rate_mbps * 1024 * 1024 if args.rate_mbps > 0 else None
    with open(out_path, "wb") as out, open(err_path, "wb") as err:
        p = subprocess.Popen(
            [args.plink, "-ssh", "-batch", "-hostkey", args.hostkey, "-pw", password,
             "root@%s" % args.host, "/usr/bin/python3.7 -"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
        p.stdin.write(code.encode())
        p.stdin.close()
        while True:
            chunk = p.stdout.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            comp_sha.update(chunk)
            total += len(chunk)
            if total % (100 * 1024 * 1024) < len(chunk):
                print("%s transferred %.1f MiB at %.2f MiB/s" %
                      (args.name, total / 1048576.0,
                       total / 1048576.0 / max(0.001, time.time() - start)), flush=True)
            if limit:
                elapsed = time.time() - start
                expected = total / limit
                if elapsed < expected:
                    time.sleep(min(1.0, expected - elapsed))
        rc = p.wait()
    stop.set()
    health.join(timeout=10)
    end = time.time()
    if rc != 0:
        print("remote stream failed rc=%d" % rc, file=sys.stderr)
        return rc
    err_text = open(err_path, "r", encoding="utf-8", errors="replace").read()
    remote_raw_sha = None
    for line in err_text.splitlines():
        if line.startswith("RAW_SHA256="):
            remote_raw_sha = line.split("=", 1)[1].strip()
    if not remote_raw_sha:
        print("remote stream did not report RAW_SHA256: %s" % err_text[-1000:], file=sys.stderr)
        return 3
    compressed_sha = comp_sha.hexdigest()
    raw_sha = None
    raw_bytes = None
    if args.compress:
        h = hashlib.sha256()
        size = 0
        with gzip.open(out_path, "rb") as src, open(raw_temp, "wb") as dst:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                h.update(chunk)
                dst.write(chunk)
                size += len(chunk)
        raw_sha = h.hexdigest()
        raw_bytes = size
    else:
        raw_sha = sha256_file(out_path)
        raw_bytes = os.path.getsize(out_path)
    manifest = {
        "name": args.name,
        "device": args.device,
        "compress": args.compress,
        "stream_path": out_path,
        "raw_temp_path": raw_temp if args.compress else None,
        "raw_sha256": raw_sha,
        "remote_raw_sha256": remote_raw_sha,
        "raw_sha256_match": raw_sha == remote_raw_sha,
        "compressed_sha256": compressed_sha if args.compress else None,
        "raw_bytes": raw_bytes,
        "compressed_bytes": os.path.getsize(out_path) if args.compress else None,
        "start_epoch": start,
        "end_epoch": end,
        "elapsed_seconds": end - start,
        "rate_limit_mbps": args.rate_mbps,
        "health_log": health_path,
    }
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)
    with open(sha_path, "w") as f:
        f.write("%s  %s\n" % (raw_sha, os.path.basename(out_path)))
    print(json.dumps(manifest), flush=True)
    return 0 if raw_sha == remote_raw_sha else 4


if __name__ == "__main__":
    sys.exit(main())
