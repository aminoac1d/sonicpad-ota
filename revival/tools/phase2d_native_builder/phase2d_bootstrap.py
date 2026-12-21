#!/usr/bin/env python3
"""Phase 2D device bootstrap/monitor parent (vendor Python 3.7 compatible).

This script is started inside an already-created, token-derived owned root.
It validates the complete ownership marker and pinned manifest, starts the
continuous safety monitor before extraction, extracts the staged runtime and
builder, and launches the private-Python worker. It owns finally-based cleanup
for SystemExit, ordinary exceptions, signal termination and failed startup, and
kills the worker process group with bounded SIGTERM/SIGKILL waiting before
deleting the owned root.
"""
import argparse
import base64
import gzip
import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import tarfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from phase2d_ownership import (cleanup_owned_root, create_owned_root, owned_processes,
                               read_marker, starttime, update_marker, validate_canonical_root)
from phase2d_monitor import Monitor, MonitorError

MAGIC = "SONICPAD_PHASE2D_OWNED_ROOT"
SCHEMA = "sonicpad-phase2d-bundle/1"
ALLOWED_CPP_TARGET = "/usr/share/gcc-arm-none-eabi/bin/arm-none-eabi-cpp"


class BootstrapError(Exception):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_relpath(rel):
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        raise BootstrapError("unsafe manifest path: %r" % (rel,))
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise BootstrapError("unsafe manifest path: %r" % (rel,))
    return rel


def full_path(root, rel):
    safe_relpath(rel)
    path = os.path.join(root, rel)
    real_root = os.path.realpath(root)
    parent = os.path.realpath(os.path.dirname(path))
    if parent != real_root and not parent.startswith(real_root + os.sep):
        raise BootstrapError("manifest path escapes owned root: %s" % rel)
    return path


def verify_entry(root, entry):
    if not isinstance(entry, dict) or "path" not in entry:
        raise BootstrapError("malformed manifest entry")
    path = full_path(root, entry["path"])
    typ = entry.get("type", "file")
    if typ == "symlink":
        target = entry.get("target")
        if not isinstance(target, str) or not target:
            raise BootstrapError("symlink manifest entry missing target")
        if not os.path.islink(path) or os.readlink(path) != target:
            raise BootstrapError("manifest symlink mismatch: %s" % entry["path"])
        return
    if typ != "file":
        raise BootstrapError("unsupported manifest entry type: %r" % typ)
    if os.path.islink(path) or not os.path.isfile(path):
        raise BootstrapError("manifest file missing or not regular: %s" % entry["path"])
    size = os.path.getsize(path)
    digest = sha256_file(path)
    if size != entry.get("bytes") or digest != entry.get("sha256"):
        raise BootstrapError("hash/size mismatch: %s (got %d/%s)" %
                             (entry["path"], size, digest))


def extract_archive(archive, dest, allow_absolute_cpp=False):
    os.makedirs(dest, exist_ok=True)
    real_dest = os.path.realpath(dest)
    with tarfile.open(archive, "r:gz") as tf:
        for m in tf.getmembers():
            raw = m.name.replace("\\", "/")
            if raw.startswith("/") or ".." in [p for p in raw.split("/") if p]:
                raise BootstrapError("unsafe archive member: %r" % raw)
            name = "/".join(p for p in raw.split("/") if p not in ("", "."))
            if not name:
                continue
            target = os.path.join(dest, name)
            parent = os.path.dirname(target)
            os.makedirs(parent, exist_ok=True)
            real_parent = os.path.realpath(parent)
            if real_parent != real_dest and not real_parent.startswith(real_dest + os.sep):
                raise BootstrapError("archive path escapes destination: %s" % name)
            if m.isdir():
                os.makedirs(target, exist_ok=True)
                try:
                    os.chmod(target, m.mode & 0o777)
                except OSError:
                    pass
                continue
            if m.issym():
                link = m.linkname
                if os.path.isabs(link):
                    if not (allow_absolute_cpp and name == "builder/bin/cpp" and
                            link == ALLOWED_CPP_TARGET):
                        raise BootstrapError("unsafe absolute symlink: %s -> %s" % (name, link))
                else:
                    resolved = os.path.normpath(os.path.join(os.path.dirname(name), link))
                    if resolved.startswith("..") or os.path.isabs(resolved):
                        raise BootstrapError("unsafe symlink: %s -> %s" % (name, link))
                if os.path.lexists(target):
                    os.unlink(target)
                os.symlink(link, target)
                continue
            if m.islnk():
                link = m.linkname
                if os.path.isabs(link) or ".." in [p for p in link.split("/") if p]:
                    raise BootstrapError("unsafe hardlink: %s -> %s" % (name, link))
                src = os.path.join(dest, link)
                if not os.path.isfile(src):
                    raise BootstrapError("hardlink source missing: %s" % link)
                if os.path.lexists(target):
                    os.unlink(target)
                os.link(src, target)
                continue
            if not m.isfile():
                raise BootstrapError("unsupported archive member type for %s" % name)
            if os.path.lexists(target):
                if os.path.isdir(target) and not os.path.islink(target):
                    raise BootstrapError("file would overwrite directory: %s" % name)
                os.unlink(target)
            with tf.extractfile(m) as src, open(target, "wb") as out:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
            try:
                os.chmod(target, m.mode & 0o777)
            except OSError:
                pass


def evidence_tar_bytes(root, worker_result, manifest, monitor_summary):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        def add_bytes(name, data):
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            ti.mode = 0o600
            ti.mtime = int(time.time())
            tf.addfile(ti, io.BytesIO(data))
        add_bytes("worker_result.json", json.dumps(worker_result, indent=2, sort_keys=True).encode())
        add_bytes("monitor_summary.json", json.dumps(monitor_summary, indent=2, sort_keys=True).encode())
        add_bytes("manifest.json", json.dumps(manifest, indent=2, sort_keys=True).encode())
        outdir = worker_result.get("output_dir")
        if outdir and os.path.isdir(outdir) and os.path.realpath(outdir).startswith(os.path.realpath(root) + os.sep):
            for name in ("manifest.json", "klipper.bin", "klipper.elf", "build.log"):
                p = os.path.join(outdir, name)
                if os.path.isfile(p):
                    add_bytes(name, open(p, "rb").read())
        eff = None
        ws = os.path.join(root, "workspaces")
        if os.path.isdir(ws):
            for d in sorted(os.listdir(ws)):
                p = os.path.join(ws, d, "klipper", ".config")
                if os.path.isfile(p):
                    eff = p
                    break
        if eff:
            add_bytes("effective.config", open(eff, "rb").read())
    return buf.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--manifest-sha256", required=True)
    ap.add_argument("--bundle-sha256", required=True)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--bundle", default=None)
    ap.add_argument("--config-relpath", default="config/stm32f401-64k-usart1.config")
    ap.add_argument("--offline-rehearsal", action="store_true")
    ap.add_argument("--test-meminfo", default=None)
    ap.add_argument("--test-thermal-root", default=None)
    ap.add_argument("--test-hwmon-root", default=None)
    ap.add_argument("--test-fw-printenv", default=None)
    ap.add_argument("--test-update-state-dir", default=None)
    ap.add_argument("--test-proc-root", default=None)
    args = ap.parse_args(argv)
    test_args = [args.test_meminfo, args.test_thermal_root, args.test_hwmon_root,
                 args.test_fw_printenv, args.test_update_state_dir, args.test_proc_root]
    if any(test_args) and not args.offline_rehearsal:
        print("PHASE2D_ERROR test path overrides require --offline-rehearsal", file=sys.stderr)
        return 2
    root = args.root
    token = args.token
    manifest_path = args.manifest or os.path.join(root, "MANIFEST.json")
    bundle_path = args.bundle or os.path.join(root, "bundle.tar.gz")
    result = {
        "schema": "sonicpad-phase2d-final/1", "token": token, "root": root,
        "ok": False, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "physical_flash_performed": False, "printer_commands_sent": False,
        "physical_hardware_accessed": False,
    }
    monitor = None
    worker_proc = None
    worker_result = None
    manifest = None
    worker_started = False
    termination = {"event": threading.Event(), "reason": None}

    def on_signal(signum, frame):
        termination["reason"] = "signal %d" % signum
        termination["event"].set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    except Exception:
        pass
    try:
        validate_canonical_root(root, token)
        marker = read_marker(root, token)
        result["marker_before"] = marker
        if not os.path.isfile(manifest_path) or os.path.islink(manifest_path):
            raise BootstrapError("manifest missing")
        if sha256_file(manifest_path) != args.manifest_sha256:
            raise BootstrapError("manifest SHA-256 mismatch")
        if not os.path.isfile(bundle_path) or os.path.islink(bundle_path):
            raise BootstrapError("bundle missing")
        if sha256_file(bundle_path) != args.bundle_sha256:
            raise BootstrapError("bundle SHA-256 mismatch")
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        if manifest.get("schema") != SCHEMA:
            raise BootstrapError("manifest schema mismatch")
        if manifest.get("token") != token:
            raise BootstrapError("manifest token mismatch")
        if manifest.get("bundle_sha256") not in (None, args.bundle_sha256):
            raise BootstrapError("manifest bundle hash mismatch")
        entries = manifest.get("files")
        if not isinstance(entries, list) or not entries:
            raise BootstrapError("manifest file list empty")
        # Verify trusted scripts/pins before starting the monitor.
        for entry in entries:
            if entry.get("path", "").startswith("scripts/"):
                verify_entry(root, entry)
        # Start monitor only after ownership and script/manifest verification.
        update_script = os.path.join(root, "scripts", "c3_physical_update_check.sh")
        monitor = Monitor(
            root=root, token=token, owned_root=root,
            update_script=update_script,
            meminfo_path=args.test_meminfo or "/proc/meminfo",
            psi_path=("/proc/pressure/memory" if not args.test_meminfo else os.path.join(os.path.dirname(args.test_meminfo), "psi-memory")),
            thermal_root=args.test_thermal_root or "/sys/class/thermal",
            hwmon_root=args.test_hwmon_root or "/sys/class/hwmon",
            fw_printenv=args.test_fw_printenv or "/sbin/fw_printenv",
            state_dir=args.test_update_state_dir or "/tmp",
            update_proc_root=args.test_proc_root or "/proc",
            interval=5.0,
        )
        baseline = monitor.baseline_snapshot()
        result["monitor_baseline"] = baseline
        update_marker(root, token, state="staged", bootstrap_pid=os.getpid(),
                      bootstrap_start=starttime(os.getpid()), phase="baseline_ok")
        monitor.abort_reason = None
        monitor.start(abort_callback=lambda reason: None)
        # Extract the verified bundle while the monitor runs.
        extract_archive(bundle_path, root, allow_absolute_cpp=True)
        for entry in entries:
            verify_entry(root, entry)
        runtime_archive = os.path.join(root, "runtime.tar.gz")
        if not os.path.isfile(runtime_archive):
            raise BootstrapError("staged C3 runtime archive missing after bundle extraction")
        extract_archive(runtime_archive, os.path.join(root, "runtime"), allow_absolute_cpp=False)
        for entry in manifest.get("post_extract", []):
            verify_entry(root, entry)
        cfg_rel = safe_relpath(args.config_relpath)
        if not any(e.get("path") == cfg_rel for e in entries):
            raise BootstrapError("config path is not in pinned manifest: %s" % cfg_rel)
        if not os.path.isfile(os.path.join(root, cfg_rel)):
            raise BootstrapError("config missing after extraction")
        runtime_python = os.path.join(root, "runtime", "sonicpad-runtime", "python", "bin", "python3.12")
        if not os.path.isfile(runtime_python) or not os.access(runtime_python, os.X_OK):
            raise BootstrapError("staged private Python runtime missing or not executable")
        runtime_sha = None
        for entry in manifest.get("post_extract", []):
            if entry.get("path") == "runtime/sonicpad-runtime/python/bin/python3.12":
                runtime_sha = entry.get("sha256")
        if not runtime_sha or sha256_file(runtime_python) != runtime_sha:
            raise BootstrapError("private Python runtime hash mismatch")
        if monitor.abort_reason:
            raise MonitorError("monitor abort before build: %s" % monitor.abort_reason)
        if termination["event"].is_set():
            raise BootstrapError("termination before build: %s" % termination["reason"])
        update_marker(root, token, state="running", phase="starting_worker")
        builder_pkg = os.path.join(root, "builder")
        source_archive = os.path.join(builder_pkg, "mcu_builder", "sources", "klipper-v0.14.0.tar.gz")
        worker_script = os.path.join(root, "scripts", "phase2d_worker.py")
        worker_result_path = os.path.join(root, "worker_result.json")
        worker_log = os.path.join(root, "worker.log")
        env = os.environ.copy()
        env["PHASE2D_OWNED_ROOT"] = root
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with open(worker_log, "ab") as wl:
            worker_proc = subprocess.Popen(
                [runtime_python, worker_script, "--root", root, "--token", token,
                 "--builder-package", builder_pkg, "--source", source_archive,
                 "--config", os.path.join(root, cfg_rel), "--result", worker_result_path,
                 "--jobs", "1", "--timeout", "1800"],
                cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=wl,
                stderr=subprocess.STDOUT, start_new_session=True)
        worker_started = True
        update_marker(root, token, state="running", phase="worker_started",
                      worker_pid=worker_proc.pid, worker_start=starttime(worker_proc.pid),
                      worker_pgid=worker_proc.pid)
        result["worker_pid"] = worker_proc.pid
        abort_reason = None
        while worker_proc.poll() is None:
            if termination["event"].is_set():
                abort_reason = "termination: %s" % termination["reason"]
                break
            if monitor.abort_reason:
                abort_reason = "monitor: %s" % monitor.abort_reason
                break
            time.sleep(0.2)
        if abort_reason:
            update_marker(root, token, state="aborting", phase=abort_reason[:200])
            raise MonitorError(abort_reason)
        if worker_proc.returncode not in (0, None) and not os.path.isfile(worker_result_path):
            raise BootstrapError("worker exited %s without a result" % worker_proc.returncode)
        if not os.path.isfile(worker_result_path):
            raise BootstrapError("worker result missing")
        with open(worker_result_path, "r", encoding="utf-8") as f:
            worker_result = json.load(f)
        result["worker_result"] = worker_result
        if worker_result.get("status") != "success":
            raise BootstrapError("worker failed: %s" % worker_result.get("error"))
        # Stop the periodic thread and take one final synchronous sample.
        monitor.stop()
        if monitor._thread:
            monitor._thread.join(timeout=10)
        final_failures = monitor._sample()
        if final_failures:
            monitor.abort_reason = "; ".join(final_failures)
            monitor.failures = final_failures
            raise MonitorError("final monitor check failed: %s" % monitor.abort_reason)
        if monitor.abort_reason:
            raise MonitorError("monitor failed: %s" % monitor.abort_reason)
        monitor_summary = monitor.summary()
        result["monitor"] = monitor_summary
        # Evidence is collected before cleanup and returned privately in the
        # final JSON line; no firmware binary is written outside the owned root.
        try:
            ev = evidence_tar_bytes(root, worker_result, manifest, monitor_summary)
            result["evidence_tar_gz_b64"] = base64.b64encode(ev).decode("ascii")
            result["evidence_tar_gz_bytes"] = len(ev)
            result["evidence_sha256"] = hashlib.sha256(ev).hexdigest()
        except Exception as e:
            result["evidence_error"] = "%s: %s" % (type(e).__name__, e)
        result["ok"] = True
        result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    except BaseException as e:
        result["ok"] = False
        result["error"] = "%s: %s" % (type(e).__name__, e)
        result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if isinstance(e, MonitorError):
            result["monitor_abort"] = str(e)
    finally:
        # Stop/terminate the worker first, bounded, then confirm owned children
        # are gone before deleting the owned root.
        if monitor is not None:
            try:
                monitor.stop()
                if monitor._thread:
                    monitor._thread.join(timeout=10)
                if "monitor" not in result:
                    result["monitor"] = monitor.summary()
                if monitor.abort_reason:
                    result["monitor_abort"] = result.get("monitor_abort") or monitor.abort_reason
            except Exception as e:
                result["monitor_stop_error"] = "%s: %s" % (type(e).__name__, e)
        if worker_started and worker_proc is not None and worker_proc.poll() is None:
            try:
                os.killpg(worker_proc.pid, signal.SIGTERM)
            except Exception:
                pass
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and worker_proc.poll() is None:
                time.sleep(0.2)
            if worker_proc.poll() is None:
                try:
                    os.killpg(worker_proc.pid, signal.SIGKILL)
                except Exception:
                    pass
            try:
                worker_proc.wait(timeout=5.0)
            except Exception:
                pass
        try:
            result["owned_processes_before_cleanup"] = owned_processes(root)
        except Exception:
            pass
        try:
            # cleanup_owned_root re-validates marker and terminates any remaining
            # marker-owned processes before deletion.
            cleanup_owned_root(root, token)
            result["cleanup_ok"] = True
            result["root_absent"] = not os.path.lexists(root)
        except BaseException as e:
            result["cleanup_ok"] = False
            result["cleanup_error"] = "%s: %s" % (type(e).__name__, e)
            result["root_absent"] = not os.path.lexists(root)
        result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            print("PHASE2D_FINAL_JSON " + json.dumps(result, sort_keys=True), flush=True)
        except Exception:
            pass
    return 0 if result.get("ok") and result.get("cleanup_ok") else 1


if __name__ == "__main__":
    sys.exit(main())
