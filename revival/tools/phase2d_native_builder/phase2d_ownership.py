#!/usr/bin/env python3
"""Phase 2D owned-directory, marker and cleanup primitives.

Python 3.7 compatible (runs with the vendor Python for bootstrap/recovery, and
with the private Python for the worker). No network access, no flashing and no
printer commands are performed here. Cleanup is deliberately strict: it
validates the complete ownership marker, canonical path and matching token
before terminating owned processes or deleting anything.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import sys
import time

MAGIC = "SONICPAD_PHASE2D_OWNED_ROOT"
SCHEMA = "sonicpad-phase2d-owner/1"
ROOT_PREFIX = "sonicpad-phase2d-"
BASE = "/mnt/UDISK"
TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{5,40}$")
ALLOWED_STATES = ("staging", "staged", "running", "aborting", "cleaning")
REQUIRED_FIELDS = ("magic", "schema", "token", "canonical_path",
                   "created_utc", "creator", "state")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def token_valid(token):
    return isinstance(token, str) and bool(TOKEN_RE.match(token))


def validate_base():
    if os.path.realpath(BASE) != BASE or os.path.islink(BASE):
        raise ValueError("unexpected parent path: %s is not a real directory" % BASE)
    parent = os.path.dirname(BASE)
    if os.path.realpath(parent) != parent or os.path.islink(parent):
        raise ValueError("unexpected parent path: %s" % parent)
    if not os.path.isdir(BASE):
        raise ValueError("base directory missing: %s" % BASE)


def expected_root(token):
    if not token_valid(token):
        raise ValueError("invalid owned-root token")
    validate_base()
    root = os.path.join(BASE, ROOT_PREFIX + token)
    if os.path.dirname(root) != BASE:
        raise ValueError("unexpected owned-root parent")
    return root


def validate_canonical_root(root, token):
    want = expected_root(token)
    if root != want:
        raise ValueError("owned-root path is not the token-derived canonical path")
    if os.path.islink(root):
        raise ValueError("owned-root path is a symlink")
    if os.path.realpath(root) != want:
        raise ValueError("owned-root realpath differs from canonical path")
    return want


def marker_path(root):
    return os.path.join(root, "OWNER.json")


def _write_json_atomic(path, obj):
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, sort_keys=True, indent=2)
    os.replace(tmp, path)


def create_owned_root(token, creator="host-orchestrator"):
    root = expected_root(token)
    if os.path.lexists(root):
        raise ValueError("owned-root directory already exists or is a symlink")
    os.mkdir(root, 0o700)
    marker = {
        "magic": MAGIC, "schema": SCHEMA, "token": token,
        "canonical_path": root, "created_utc": utc_now(),
        "creator": creator, "state": "staging",
    }
    try:
        _write_json_atomic(marker_path(root), marker)
    except Exception:
        try:
            os.rmdir(root)
        except Exception:
            pass
        raise
    return root


def _validate_marker(marker, root, token):
    if not isinstance(marker, dict):
        raise ValueError("ownership marker is not an object")
    for key in REQUIRED_FIELDS:
        if key not in marker or marker[key] in (None, ""):
            raise ValueError("ownership marker missing required field: %s" % key)
    if marker["magic"] != MAGIC:
        raise ValueError("ownership marker magic mismatch")
    if marker["schema"] != SCHEMA:
        raise ValueError("ownership marker schema mismatch")
    if marker["token"] != token:
        raise ValueError("ownership marker token mismatch")
    if marker["canonical_path"] != root:
        raise ValueError("ownership marker canonical path mismatch")
    if marker["state"] not in ALLOWED_STATES:
        raise ValueError("ownership marker state invalid: %r" % marker["state"])
    return marker


def read_marker(root, token):
    validate_canonical_root(root, token)
    path = marker_path(root)
    if os.path.islink(path) or not os.path.isfile(path):
        raise ValueError("ownership marker missing or not a regular file")
    with open(path, "r", encoding="utf-8") as f:
        marker = json.load(f)
    return _validate_marker(marker, root, token)


def write_marker(root, token, marker):
    validate_canonical_root(root, token)
    _validate_marker(marker, root, token)
    _write_json_atomic(marker_path(root), marker)


def update_marker(root, token, **fields):
    marker = read_marker(root, token)
    marker.update(fields)
    marker["updated_utc"] = utc_now()
    write_marker(root, token, marker)
    return marker


def _read_text(path, limit=65536):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except Exception:
        return ""


def _proc_stat(pid):
    data = _read_text("/proc/%d/stat" % int(pid), 4096)
    if not data or ")" not in data:
        return None
    rest = data[data.rfind(")") + 2:].split()
    if len(rest) < 20:
        return None
    try:
        return {"state": rest[0], "ppid": int(rest[1]), "pgrp": int(rest[2]),
                "sid": int(rest[3]), "starttime": rest[19]}
    except Exception:
        return None


def starttime(pid):
    st = _proc_stat(pid)
    return st["starttime"] if st else None


def _proc_cmdline(pid):
    try:
        raw = open("/proc/%d/cmdline" % int(pid), "rb").read(32768)
        return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except Exception:
        return ""


def _proc_cwd(pid):
    try:
        return os.readlink("/proc/%d/cwd" % int(pid))
    except Exception:
        return ""


def _proc_environ(pid):
    try:
        raw = open("/proc/%d/environ" % int(pid), "rb").read(262144)
        return raw.split(b"\0")
    except Exception:
        return []


def _pid_list():
    out = []
    for name in os.listdir("/proc"):
        if name.isdigit():
            out.append(int(name))
    return out


def _same_root(pid):
    """Only processes sharing the current root filesystem can be owned.

    On the real device this is the device root. In an isolated test chroot,
    host processes that merely mention the same path are not part of the
    device/test root and must never be signalled.
    """
    try:
        a = os.stat("/proc/%d/root" % int(pid))
        b = os.stat("/")
        return a.st_dev == b.st_dev and a.st_ino == b.st_ino
    except Exception:
        return False


def ancestor_pids():
    out = set()
    pid = os.getpid()
    for _ in range(64):
        out.add(pid)
        st = _proc_stat(pid)
        if not st or st["ppid"] <= 1 or st["ppid"] == pid:
            break
        pid = st["ppid"]
    return out


def owned_processes(root, exclude_pids=None, exclude_ancestors=True):
    """Return processes demonstrably belonging to this owned root.

    Ownership evidence is a cwd under the root, the PHASE2D_OWNED_ROOT
    environment entry, or the canonical root path in the command line.
    Baseline stock processes are not identified by this rule.
    """
    exclude = set(exclude_pids or [])
    if exclude_ancestors:
        exclude |= ancestor_pids()
    exclude.add(os.getpid())
    root_prefix = root.rstrip("/") + os.sep
    owned = []
    for pid in _pid_list():
        if pid in exclude:
            continue
        if not _same_root(pid):
            continue
        cwd = _proc_cwd(pid)
        cmd = _proc_cmdline(pid)
        env_hit = False
        cleanup_env = False
        for entry in _proc_environ(pid):
            if entry.startswith(b"PHASE2D_OWNED_ROOT="):
                try:
                    val = entry.split(b"=", 1)[1].decode("utf-8", "replace")
                except Exception:
                    val = ""
                if val == root:
                    env_hit = True
            if entry.startswith(b"PHASE2D_CLEANUP_EXEMPT=1"):
                cleanup_env = True
        # A concurrent recovery-cleanup shell/process is not an owned target;
        # killing it would break the recovery path after SSH disconnection.
        if cleanup_env or "--cleanup" in cmd:
            continue
        if cwd == root or cwd.startswith(root_prefix) or root in cmd or env_hit:
            st = _proc_stat(pid)
            owned.append({"pid": pid, "cmdline": cmd, "cwd": cwd,
                          "starttime": st["starttime"] if st else None,
                          "ppid": st["ppid"] if st else None,
                          "pgrp": st["pgrp"] if st else None,
                          "env_owned_root": env_hit})
    return owned


def _signal_pid(pid, sig):
    try:
        os.kill(pid, sig)
        return True
    except ProcessLookupError:
        return True
    except PermissionError:
        return False


def terminate_owned_processes(root, token, grace=5.0, kill_wait=5.0):
    """Terminate only marker-owned processes, bounded and verified.

    Parent/bootstrap processes are excluded via the ancestor set. Returns the
    final owned-process list; an empty list confirms all were observed gone.
    """
    read_marker(root, token)
    owned = owned_processes(root)
    pids = sorted({p["pid"] for p in owned})
    for pid in pids:
        _signal_pid(pid, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        if not owned_processes(root):
            return []
        time.sleep(0.2)
    remaining = owned_processes(root)
    for p in remaining:
        _signal_pid(p["pid"], signal.SIGKILL)
    deadline = time.monotonic() + kill_wait
    while time.monotonic() < deadline:
        remaining = owned_processes(root)
        if not remaining:
            return []
        time.sleep(0.2)
    return owned_processes(root)


def cleanup_owned_root(root, token, grace=5.0, kill_wait=5.0):
    """Validate full marker/canonical path/token, terminate owned processes,
    delete only the owned root, and confirm absence."""
    read_marker(root, token)
    try:
        update_marker(root, token, state="cleaning")
    except Exception:
        pass
    remaining = terminate_owned_processes(root, token, grace=grace, kill_wait=kill_wait)
    if remaining:
        raise RuntimeError("owned processes still running: %s" %
                           ", ".join(str(p["pid"]) for p in remaining))
    # Re-validate immediately before deletion after process termination.
    read_marker(root, token)
    validate_canonical_root(root, token)
    shutil.rmtree(root)
    if os.path.lexists(root):
        raise RuntimeError("owned root still exists after deletion")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cleanup", action="store_true")
    ap.add_argument("--create", action="store_true")
    ap.add_argument("--root")
    ap.add_argument("--token", required=True)
    ap.add_argument("--creator", default="host-orchestrator")
    ap.add_argument("--grace", type=float, default=5.0)
    ap.add_argument("--kill-wait", type=float, default=5.0)
    args = ap.parse_args(argv)
    os.chdir("/")
    if args.create:
        try:
            root = create_owned_root(args.token, args.creator)
            print("CREATED_ROOT %s" % root)
            return 0
        except Exception as e:
            print("CREATE_REFUSED %s: %s" % (type(e).__name__, e), file=sys.stderr)
            return 1
    if not args.cleanup or not args.root:
        ap.error("use --create or --cleanup --root PATH")
    try:
        cleanup_owned_root(args.root, args.token, args.grace, args.kill_wait)
        print("CLEANUP_OK root=%s token=%s" % (args.root, args.token))
        return 0
    except Exception as e:
        print("CLEANUP_REFUSED %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
