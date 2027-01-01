#!/usr/bin/env python3
"""Offline packaged-nginx route lab for the RC10 candidate.

Starts the stock ARM64 nginx binary from the extracted RC10 rootfs inside a
disposable chroot/network namespace, then verifies the generated configuration,
the read-only /sonicpad/runtime-status alias and the packaged UI root.
No device, external network, live state or vendor UI process is touched.
"""
import argparse
import http.client
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3o_rc9_rehearsals as rehearsal  # noqa: E402

FIXTURE = {
    "schema": "sonicpad-runtime-identity/1",
    "installed_rootfs": "1.0.6.54.30-rc10",
    "installed_runtime": "rc10",
    "effective_runtime": "rc10",
    "fallback": False,
    "mismatch": False,
    "trial": None,
    "rejected": None,
    "boot_id": "nginx-lab-fixture",
    "updated_utc": "2027-01-01T00:00:00Z",
}


def http_get(port, path, timeout=5):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path, headers={"Host": "127.0.0.1"})
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", "replace")
        return {"port": port, "path": path, "status": resp.status,
                "content_type": resp.getheader("Content-Type"),
                "cache_control": resp.getheader("Cache-Control"),
                "body": body[:2000]}
    except Exception as exc:
        return {"port": port, "path": path,
                "error": "%s: %s" % (type(exc).__name__, exc)}
    finally:
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args()
    manifest = rehearsal.read_json(
        Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json")
    sb = rehearsal.Sandbox(args.rootfs, args.work, "nginx_lab",
                           inputs=args.inputs, manifest=manifest)
    result = {
        "schema": "sonicpad-phase3q-rc10-nginx-lab/1",
        "network_isolation": "caller must provide loopback-only network namespace",
        "rootfs_manifest_sha256": rehearsal.sha_file(
            Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json"),
        "steps": {},
    }
    proc = None
    log_handle = None
    try:
        sb.setup()
        merged = sb.merged
        # In this stock rootfs /var is an absolute symlink to /tmp, so create
        # the paths inside the chroot's /tmp (host-side merged/var would follow
        # the absolute symlink outside the disposable root).
        (merged / "tmp/log/nginx").mkdir(parents=True, exist_ok=True)
        (merged / "tmp/run").mkdir(parents=True, exist_ok=True)
        for sub in ("body", "fastcgi", "proxy", "scgi", "uwsgi"):
            (merged / "tmp/lib/nginx" / sub).mkdir(
                parents=True, exist_ok=True)
        identity_path = merged / "mnt/UDISK/sonicpad/state/runtime-identity.json"
        identity_path.parent.mkdir(parents=True, exist_ok=True)
        identity_path.write_text(
            json.dumps(FIXTURE, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        test = rehearsal.run([
            "chroot", str(merged), "/usr/sbin/nginx", "-t",
            "-c", "/etc/nginx/nginx.conf"], timeout=120)
        result["steps"]["nginx_t"] = {
            "returncode": test["returncode"],
            "stdout": test["stdout"][-2000:],
            "stderr": test["stderr"][-2000:],
        }
        if test["returncode"] != 0:
            raise RuntimeError("packaged nginx config test failed")
        log_path = Path(args.work) / "nginx_lab" / "nginx.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = open(str(log_path), "wb")
        env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root",
            "TMPDIR": "/tmp", "LANG": "C",
            "LD_LIBRARY_PATH": "/lib:/usr/lib",
        }
        proc = subprocess.Popen(
            ["chroot", str(merged), "/usr/sbin/nginx",
             "-c", "/etc/nginx/nginx.conf", "-g", "daemon off;"],
            env=env, stdin=subprocess.DEVNULL, stdout=log_handle,
            stderr=subprocess.STDOUT)
        deadline = time.time() + args.timeout
        ready = False
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            probe = http_get(8000, "/sonicpad/runtime-status", timeout=1)
            if probe.get("status") == 200:
                ready = True
                break
            time.sleep(0.5)
        result["processes_alive"] = {
            "nginx": proc.poll() is None}
        if not ready:
            raise RuntimeError("packaged nginx did not become ready on loopback")
        routes = {}
        for port in (8000, 8819, 80, 8012, 8013, 8014):
            routes[str(port)] = http_get(port, "/sonicpad/runtime-status")
        result["steps"]["runtime_status"] = routes
        roots = {}
        for port in (8000, 8819, 80, 8012, 8013, 8014):
            roots[str(port)] = http_get(port, "/")
        result["steps"]["ui_root"] = roots
        result["steps"]["ui_assets"] = {
            "fluidd_pad_exists": (merged / "usr/share/fluidd-pad").is_dir(),
            "fluidd_exists": (merged / "usr/share/fluidd").is_dir(),
            "mainsail_exists": (merged / "usr/share/mainsail").is_dir(),
            "vendor_web_root_exists": (merged / "usr/share/web").is_dir(),
        }
        def matches(resp):
            try:
                doc = json.loads(resp.get("body") or "")
                return (doc.get("installed_rootfs") == FIXTURE["installed_rootfs"] and
                        doc.get("effective_runtime") == "rc10" and
                        doc.get("boot_id") == FIXTURE["boot_id"])
            except Exception:
                return False
        result["ok"] = bool(
            test["returncode"] == 0 and ready and
            all(routes[str(p)].get("status") == 200 and matches(routes[str(p)])
                for p in (8000, 8819, 80, 8012, 8013, 8014)) and
            all(roots[str(p)].get("status") == 200 and
                (roots[str(p)].get("content_type") or "").startswith("text/html")
                for p in (8000, 8819, 80, 8012, 8013, 8014)) and
            result["steps"]["ui_assets"]["fluidd_pad_exists"] and
            result["steps"]["ui_assets"]["fluidd_exists"] and
            result["steps"]["ui_assets"]["mainsail_exists"])
        result["conclusion"] = (
            "Packaged ARM64 nginx config passes; all six UI server blocks expose "
            "the read-only runtime-identity JSON alias and serve packaged HTML. "
            "No vendor Qt UI or physical browser was launched."
            if result["ok"] else
            "Packaged nginx lab did not satisfy all expected routes; inspect steps.")
        Path(args.out).write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print(json.dumps({"ok": result["ok"],
                          "conclusion": result["conclusion"]}, sort_keys=True))
        return 0 if result["ok"] else 2
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        if log_handle is not None:
            log_handle.close()
        try:
            sb.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
