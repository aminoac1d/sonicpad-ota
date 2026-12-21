#!/usr/bin/env python3
"""Private-Python Phase 2D worker: one local STM32F401 build and export.

Runs only inside the owned root, with the staged private Python 3.12 runtime.
It does not flash, connect to an MCU, send printer commands or write outside
the owned root. The parent bootstrap monitors it and owns cleanup.
"""
import argparse
import hashlib
import json
import os
import resource
import shutil
import sys
import time


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path, obj):
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--builder-package", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=1800)
    args = ap.parse_args(argv)
    root = os.path.realpath(args.root)
    result = {
        "schema": "sonicpad-phase2d-worker-result/1",
        "token": args.token, "root": root,
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "running", "physical_flash_performed": False,
        "printer_commands_sent": False,
    }
    try:
        sys.path.insert(0, args.builder_package)
        sys.path.insert(0, os.path.join(root, "scripts"))
        from mcu_builder.core import Builder
        import phase2d_ownership as ownership
        ownership.read_marker(root, args.token)
        cfg = open(args.config, "r", encoding="utf-8").read()
        result["config_path"] = args.config
        result["config_sha256"] = hashlib.sha256(cfg.encode("utf-8")).hexdigest()
        result["source_path"] = args.source
        result["source_sha256"] = sha256_file(args.source)
        b = Builder({
            "source_archive": args.source,
            "workspace_root": os.path.join(root, "workspaces"),
            "output_root": os.path.join(root, "klipper_out"),
            "logs_root": os.path.join(root, "logs"),
            "export_root": os.path.join(root, "export"),
            "toolchain_paths": [os.path.join(args.builder_package, "bin")],
            "jobs": args.jobs,
            "timeout_seconds": args.timeout,
            "min_free_bytes": 512 * 1024 * 1024,
            "version": "v0.14.0+c9559fa",
            "preserve_workspace": True,
        })
        t0 = time.time()
        ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        r = b.build(cfg, build_id="phase2d-" + args.token)
        ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        elapsed = time.time() - t0
        manifest = r["manifest"]
        if manifest.get("status") != "success":
            raise RuntimeError("builder returned non-success")
        primary = os.path.join(r["output_dir"], "klipper.bin")
        expected = manifest["outputs"]["klipper.bin"]["sha256"]
        if sha256_file(primary) != expected:
            raise RuntimeError("built binary hash mismatch")
        export_dir = os.path.join(root, "export")
        os.makedirs(export_dir, exist_ok=True)
        dest = os.path.join(export_dir, "klipper.bin")
        tmp = dest + ".tmp.%d" % os.getpid()
        shutil.copyfile(primary, tmp)
        os.replace(tmp, dest)
        if sha256_file(dest) != expected:
            raise RuntimeError("exported copy hash mismatch")
        result.update({
            "status": "success",
            "build_id": r["build_id"],
            "output_dir": r["output_dir"],
            "manifest": manifest,
            "build_seconds": round(elapsed, 3),
            "resource_metrics": {
                "wall_seconds": round(elapsed, 3),
                "children_user_cpu_seconds": round(ru1.ru_utime - ru0.ru_utime, 3),
                "children_system_cpu_seconds": round(ru1.ru_stime - ru0.ru_stime, 3),
                "children_max_rss_kib": ru1.ru_maxrss,
                "worker_max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "note": "RUSAGE_CHILDREN covers make/gcc/compiler descendants; maxrss is peak child resident set (Linux KiB).",
            },
            "export": {"path": dest, "bytes": os.path.getsize(dest),
                       "sha256": sha256_file(dest), "matches_manifest": True,
                       "simulated_test_directory": True,
                       "real_usb_exported": False},
        })
    except BaseException as e:
        result["status"] = "failed"
        result["error"] = "%s: %s" % (type(e).__name__, e)
        result["log_tail"] = (getattr(e, "log_tail", "") or "")[-4000:]
    finally:
        result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            write_json_atomic(args.result, result)
        except Exception:
            pass
    return 0 if result.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
