#!/usr/bin/env python3
"""Chunked read-only acquisition of a device range to the workstation.

Each chunk is read by vendor Python 3.7, hashed remotely, transferred raw and
hashed locally, then retained as a separate part file. No device writes occur.
A watchdog aborts a stalled chunk instead of leaving an unbounded stream.
"""
import argparse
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


def health_loop(stop, args, password):
    script = (
        "echo === $(date) ===\ncat /proc/uptime\ncat /proc/loadavg\n"
        "grep -E '^(MemAvailable|MemTotal|MemFree):' /proc/meminfo\n"
        "cat /sys/block/mmcblk0/device/life_time 2>/dev/null\n"
        "cat /sys/block/mmcblk0/device/pre_eol_info 2>/dev/null\n"
        "dmesg 2>/dev/null | grep -Ei 'mmc0|mmcblk0|sdc2' | tail -n 10\n"
        "echo === end ===\n"
    )
    with open(os.path.join(args.out_dir, args.name + ".health.log"), "a") as out:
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


def acquire_chunk(args, password, offset, length, out_path, timeout):
    code = (
        "import hashlib,sys\n"
        "path=%r\nskip=%d\nlength=%d\n"
        "h=hashlib.sha256(); out=sys.stdout.buffer\n"
        "with open(path,'rb',buffering=0) as f:\n"
        "    f.seek(skip)\n"
        "    remaining=length\n"
        "    while remaining>0:\n"
        "        b=f.read(min(4*1024*1024,remaining))\n"
        "        if not b: break\n"
        "        h.update(b); out.write(b); remaining-=len(b)\n"
        "out.flush()\n"
        "sys.stderr.write('RAW_SHA256=%%s\\n' %% h.hexdigest())\n"
    ) % (args.device, offset, length)
    err_path = out_path + ".stderr"
    timed_out = threading.Event()

    def kill():
        timed_out.set()
        try:
            p.kill()
        except Exception:
            pass
    with open(out_path, "wb") as out, open(err_path, "wb") as err:
        p = subprocess.Popen(
            [args.plink, "-ssh", "-batch", "-hostkey", args.hostkey, "-pw", password,
             "root@%s" % args.host, "/usr/bin/python3.7 -"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
        timer = threading.Timer(timeout, kill)
        timer.start()
        p.stdin.write(code.encode())
        p.stdin.close()
        total = 0
        h = hashlib.sha256()
        while True:
            chunk = p.stdout.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
            total += len(chunk)
        rc = p.wait()
        timer.cancel()
    err_text = open(err_path, "r", encoding="utf-8", errors="replace").read()
    remote_sha = None
    for line in err_text.splitlines():
        if line.startswith("RAW_SHA256="):
            remote_sha = line.split("=", 1)[1].strip()
    if timed_out.is_set():
        raise RuntimeError("chunk timed out at offset %d length %d" % (offset, length))
    if rc != 0 or total != length or h.hexdigest() != remote_sha:
        raise RuntimeError("chunk mismatch offset=%d len=%d got=%d rc=%s host=%s remote=%s" %
                           (offset, length, total, rc, h.hexdigest(), remote_sha))
    return {"offset": offset, "length": length, "sha256": h.hexdigest(),
            "path": out_path}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plink", default=r"C:\Program Files\PuTTY\plink.exe")
    ap.add_argument("--host", required=True)
    ap.add_argument("--hostkey", required=True)
    ap.add_argument("--password-env", default="C3_DEVICE_PASSWORD")
    ap.add_argument("--device", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--size-bytes", type=int, required=True)
    ap.add_argument("--skip-bytes", type=int, default=0)
    ap.add_argument("--chunk-mb", type=int, default=64)
    ap.add_argument("--chunk-timeout", type=int, default=300)
    ap.add_argument("--rate-mbps", type=float, default=2.5)
    ap.add_argument("--health-interval", type=int, default=30)
    args = ap.parse_args()
    password = os.environ.get(args.password_env)
    if not password:
        print("missing password env", file=sys.stderr)
        return 2
    os.makedirs(args.out_dir, exist_ok=True)
    chunks = []
    offset = 0
    stop = threading.Event()
    health = threading.Thread(target=health_loop, args=(stop, args, password), daemon=True)
    health.start()
    chunk_size = args.chunk_mb * 1024 * 1024
    total = 0
    start = time.time()
    try:
        while offset < args.size_bytes:
            length = min(chunk_size, args.size_bytes - offset)
            part = os.path.join(args.out_dir, "%s.part%06d" % (args.name, offset))
            result = acquire_chunk(args, password, args.skip_bytes + offset,
                                   length, part, args.chunk_timeout)
            chunks.append(result)
            offset += length
            total += length
            print("%s chunk offset=%d len=%d total=%.1f MiB at %.2f MiB/s" %
                  (args.name, result["offset"], length, total / 1048576.0,
                   total / 1048576.0 / max(0.001, time.time() - start)), flush=True)
            # Rate limit at chunk granularity.
            if args.rate_mbps > 0:
                expected = (total / 1048576.0) / args.rate_mbps
                elapsed = time.time() - start
                if elapsed < expected:
                    time.sleep(min(5.0, expected - elapsed))
    finally:
        stop.set()
        health.join(timeout=10)
    final = os.path.join(args.out_dir, args.name + ".img")
    h = hashlib.sha256()
    with open(final, "wb") as out:
        for c in chunks:
            with open(c["path"], "rb") as src:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    h.update(chunk)
                    out.write(chunk)
    manifest = {
        "name": args.name, "device": args.device, "skip_bytes": args.skip_bytes,
        "size_bytes": args.size_bytes, "chunk_bytes": chunk_size,
        "chunks": chunks, "raw_sha256": h.hexdigest(), "raw_bytes": total,
        "elapsed_seconds": time.time() - start,
    }
    with open(os.path.join(args.out_dir, args.name + ".manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    print(json.dumps(manifest), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
