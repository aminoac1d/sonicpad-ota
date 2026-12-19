#!/usr/bin/env python3
"""Offline runtime lifecycle prototype for SonicPad Phase 0C-3.

Layout:
  <root>/releases/<version>/   immutable version trees
  <root>/current -> releases/<version>
  <root>/previous -> releases/<version>
  <root>/config/                user configuration, never touched by updates
  <root>/data/                  logs/gcodes/database, never touched by updates
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

VERSION_RE = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fsync_dir(path):
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def layout(root):
    root = Path(root).resolve()
    return {
        "root": root,
        "releases": root / "releases",
        "config": root / "config",
        "data": root / "data",
        "current": root / "current",
        "previous": root / "previous",
    }


def ensure_layout(root):
    L = layout(root)
    for p in (L["releases"], L["config"], L["data"]):
        p.mkdir(parents=True, exist_ok=True)
    fsync_dir(L["root"])
    return L


def read_link(path):
    try:
        if Path(path).is_symlink():
            return os.readlink(path)
    except OSError:
        pass
    return None


def release_for_link(root, link):
    target = read_link(link)
    if target is None:
        return None
    return Path(target).name


def atomic_symlink(target, link):
    link = Path(link)
    tmp = link.with_name(f".{link.name}.tmp.{os.getpid()}")
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    os.symlink(target, tmp)
    os.replace(tmp, link)


def archive_info(archive, strip_components=0):
    with tarfile.open(archive, "r:*") as tf:
        members = tf.getmembers()
    total = sum(m.size for m in members if m.isfile())
    count = len(members)
    if count == 0:
        raise RuntimeError("archive is empty")
    return total, count


def safe_extract(archive, dest):
    with tarfile.open(archive, "r:*") as tf:
        # filter='data' (available in modern Python) rejects path traversal,
        # absolute links and dangerous device nodes while preserving normal
        # relative symlinks used by the CPython distribution.
        try:
            tf.extractall(dest, filter="data")
        except TypeError:
            tf.extractall(dest)


def install(root, archive, version, checksum=None, min_free_bytes=0,
            reserve_bytes=32 * 1024 * 1024, strip_top=False, skip_space_check=False):
    L = ensure_layout(root)
    if not version or any(c not in VERSION_RE for c in version):
        raise ValueError("invalid version")
    if (L["releases"] / version).exists():
        raise RuntimeError(f"release already exists: {version}")
    archive = Path(archive).resolve()
    if not archive.is_file():
        raise FileNotFoundError(archive)
    digest = sha256_file(archive)
    if checksum and digest.lower() != checksum.lower():
        raise RuntimeError(f"checksum mismatch: expected={checksum} actual={digest}")
    uncompressed, count = archive_info(archive)
    free = shutil.disk_usage(L["root"]).free
    need = max(min_free_bytes, uncompressed + reserve_bytes)
    if not skip_space_check and free < need:
        raise RuntimeError(f"insufficient space: free={free} need={need} "
                           f"(uncompressed={uncompressed}, reserve={reserve_bytes})")
    staging = L["releases"] / f".staging-{version}-{os.getpid()}"
    tmp_root = Path(tempfile.mkdtemp(prefix=".extract-", dir=L["root"]))
    extract_root = tmp_root
    try:
        safe_extract(archive, extract_root)
        source_root = extract_root
        if strip_top:
            entries = list(extract_root.iterdir())
            if len(entries) == 1 and entries[0].is_dir():
                source_root = entries[0]
        staging.mkdir()
        # Move extracted content into the staging directory.
        for entry in source_root.iterdir():
            os.replace(entry, staging / entry.name)
        manifest = {
            "version": version,
            "archive": str(archive),
            "archive_sha256": digest,
            "uncompressed_bytes": uncompressed,
            "member_count": count,
            "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        with open(staging / ".release-manifest.json", "w") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
        fsync_dir(staging)
        os.replace(staging, L["releases"] / version)
        fsync_dir(L["releases"])
        return manifest
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(extract_root, ignore_errors=True)


def activate(root, version):
    L = ensure_layout(root)
    target = L["releases"] / version
    if not target.is_dir():
        raise FileNotFoundError(target)
    old_current = read_link(L["current"])
    if old_current:
        atomic_symlink(old_current, L["previous"])
    atomic_symlink(f"releases/{version}", L["current"])
    fsync_dir(L["root"])
    return {"previous": old_current, "current": f"releases/{version}"}


def rollback(root):
    L = ensure_layout(root)
    prev = read_link(L["previous"])
    if not prev:
        raise RuntimeError("no previous release")
    old_current = read_link(L["current"])
    atomic_symlink(prev, L["current"])
    if old_current:
        atomic_symlink(old_current, L["previous"])
    fsync_dir(L["root"])
    return {"previous": read_link(L["previous"]), "current": read_link(L["current"])}


def status(root):
    L = layout(root)
    releases = {}
    for p in sorted(L["releases"].glob("*")) if L["releases"].exists() else []:
        if p.is_dir() and not p.name.startswith("."):
            manifest = None
            mf = p / ".release-manifest.json"
            if mf.is_file():
                try:
                    manifest = json.loads(mf.read_text())
                except Exception:
                    manifest = {"error": "bad manifest"}
            releases[p.name] = {"manifest": manifest, "size_bytes": sum(
                f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())}
    return {
        "root": str(L["root"]),
        "current": read_link(L["current"]),
        "previous": read_link(L["previous"]),
        "config_dir": str(L["config"]),
        "data_dir": str(L["data"]),
        "releases": releases,
    }


def health_url(url, timeout=10.0):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read().decode("utf-8", "replace")
        if r.status != 200:
            return False, f"status={r.status}"
    try:
        obj = json.loads(data)
    except Exception:
        return False, "non-json"
    res = obj.get("result", {}) if isinstance(obj, dict) else {}
    ok = bool(res.get("klippy_connected")) and res.get("klippy_state") == "ready"
    return ok, f"klippy_connected={res.get('klippy_connected')} state={res.get('klippy_state')}"


def health_cmd(cmd, timeout=20.0):
    p = subprocess.run(cmd, shell=True, timeout=timeout, capture_output=True, text=True)
    return p.returncode == 0, f"rc={p.returncode} out={p.stdout[-200:]!r} err={p.stderr[-200:]!r}"


def check_health(url=None, cmd=None, timeout=10.0):
    if url:
        try:
            return health_url(url, timeout)
        except Exception as e:
            return False, repr(e)
    if cmd:
        try:
            return health_cmd(cmd, timeout)
        except Exception as e:
            return False, repr(e)
    return False, "no health check configured"


def update(root, archive, version, checksum=None, health_url_value=None,
           health_cmd_value=None, reload_cmd=None, min_free_bytes=0,
           strip_top=False, health_timeout=10.0):
    L = ensure_layout(root)
    before = read_link(L["current"])
    manifest = install(root, archive, version, checksum=checksum,
                       min_free_bytes=min_free_bytes, strip_top=strip_top)
    activate(root, version)
    started = time.monotonic()
    try:
        if reload_cmd:
            p = subprocess.run(reload_cmd, shell=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, timeout=60)
            if p.returncode != 0:
                raise RuntimeError(f"reload command failed: rc={p.returncode} out={p.stdout[-400:]}")
        elapsed = time.monotonic() - started
        ok = False
        detail = ""
        for _ in range(20):
            ok, detail = check_health(url=health_url_value, cmd=health_cmd_value,
                                      timeout=health_timeout)
            if ok:
                break
            time.sleep(0.25)
        if not ok:
            raise RuntimeError(f"health failed after {elapsed:.2f}s: {detail}")
        return {"installed": manifest, "health": detail, "health_seconds": time.monotonic() - started}
    except Exception as exc:
        # Automatic rollback. Do not delete the failed release.
        if before:
            rollback(root)
            if reload_cmd:
                try:
                    subprocess.run(reload_cmd, shell=True, timeout=60)
                except Exception:
                    pass
            rollback_ok = False
            rollback_detail = ""
            for _ in range(20):
                rollback_ok, rollback_detail = check_health(
                    url=health_url_value, cmd=health_cmd_value, timeout=health_timeout)
                if rollback_ok:
                    break
                time.sleep(0.25)
            raise RuntimeError(
                f"{exc}; rolled back to {before}, rollback_health={rollback_ok} {rollback_detail}")
        fsync_dir(L["root"])
        raise RuntimeError(f"{exc}; no previous release to roll back to")


def cleanup(root):
    L = ensure_layout(root)
    removed = []
    for p in list(L["root"].glob(".current.tmp.*")) + list(L["root"].glob(".previous.tmp.*")):
        try:
            p.unlink(); removed.append(str(p))
        except OSError:
            pass
    for p in list(L["releases"].glob(".staging-*")):
        shutil.rmtree(p, ignore_errors=True)
        removed.append(str(p))
    for p in list(L["root"].glob(".extract-*")):
        shutil.rmtree(p, ignore_errors=True)
        removed.append(str(p))
    return removed


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("install"); p.add_argument("root"); p.add_argument("archive"); p.add_argument("version")
    p.add_argument("--sha256"); p.add_argument("--min-free-bytes", type=int, default=0)
    p.add_argument("--reserve-bytes", type=int, default=32 * 1024 * 1024)
    p.add_argument("--strip-top", action="store_true"); p.add_argument("--skip-space-check", action="store_true")
    p = sub.add_parser("activate"); p.add_argument("root"); p.add_argument("version")
    p = sub.add_parser("rollback"); p.add_argument("root")
    p = sub.add_parser("status"); p.add_argument("root")
    p = sub.add_parser("health"); p.add_argument("--url"); p.add_argument("--cmd"); p.add_argument("--timeout", type=float, default=10)
    p = sub.add_parser("cleanup"); p.add_argument("root")
    p = sub.add_parser("update"); p.add_argument("root"); p.add_argument("archive"); p.add_argument("version")
    p.add_argument("--sha256"); p.add_argument("--url"); p.add_argument("--cmd"); p.add_argument("--reload")
    p.add_argument("--min-free-bytes", type=int, default=0); p.add_argument("--strip-top", action="store_true")
    p.add_argument("--timeout", type=float, default=10)
    args = ap.parse_args()
    try:
        if args.cmd == "install":
            print(json.dumps(install(args.root, args.archive, args.version, checksum=args.sha256,
                                     min_free_bytes=args.min_free_bytes, reserve_bytes=args.reserve_bytes,
                                     strip_top=args.strip_top, skip_space_check=args.skip_space_check), indent=2))
        elif args.cmd == "activate":
            print(json.dumps(activate(args.root, args.version), indent=2))
        elif args.cmd == "rollback":
            print(json.dumps(rollback(args.root), indent=2))
        elif args.cmd == "status":
            print(json.dumps(status(args.root), indent=2))
        elif args.cmd == "health":
            ok, detail = check_health(url=args.url, cmd=args.cmd, timeout=args.timeout)
            print(json.dumps({"ok": ok, "detail": detail}, indent=2))
            return 0 if ok else 2
        elif args.cmd == "cleanup":
            print(json.dumps(cleanup(args.root), indent=2))
        elif args.cmd == "update":
            print(json.dumps(update(args.root, args.archive, args.version, checksum=args.sha256,
                                    health_url_value=args.url, health_cmd_value=args.cmd,
                                    reload_cmd=args.reload, min_free_bytes=args.min_free_bytes,
                                    strip_top=args.strip_top, health_timeout=args.timeout), indent=2))
    except Exception as e:
        print(json.dumps({"error": repr(e)}, indent=2), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
