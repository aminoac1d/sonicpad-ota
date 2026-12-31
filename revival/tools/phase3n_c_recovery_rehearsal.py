#!/usr/bin/env python3
"""Chroot rehearsal of the real RC8 live-upper overlay repair.

Required root on a disposable Linux host.  It mounts the extracted RC8 rootfs
read-only as /rom, the real post-flash upper snapshot as the overlay upper
layer, stages the fixed migrator/service files, and executes the actual
Python 3.7 migrator with --lower /rom.  No device, block device or network is
used; only the supplied temporary directory is modified.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(argv, timeout=300):
    started = time.time()
    p = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout)
    return {"argv": [str(x) for x in argv], "rc": p.returncode,
            "seconds": round(time.time() - started, 3),
            "stdout": p.stdout.decode("utf-8", "replace"),
            "stderr": p.stderr.decode("utf-8", "replace")}


def json_out(result):
    try:
        return json.loads(result["stdout"])
    except Exception:
        return None


class Sandbox:
    def __init__(self, work, rootfs, upper_tar, state_tar, fixed_dir):
        self.work = Path(work).resolve()
        self.rootfs = Path(rootfs).resolve()
        self.upper_tar = Path(upper_tar).resolve()
        self.state_tar = Path(state_tar).resolve() if state_tar else None
        self.fixed_dir = Path(fixed_dir).resolve()
        self.upper = self.work / "upper"
        self.merged = self.work / "merged"
        self.workdir = self.work / "overlay-work"
        self.state = self.work / "state"
        self.mounted = []

    def mount(self, argv, target=None):
        r = run(["mount"] + argv)
        if r["rc"] != 0:
            raise RuntimeError("mount failed: %r\n%s" % (argv, r["stderr"]))
        if target:
            self.mounted.append(Path(target))

    def setup(self):
        for d in (self.work, self.upper, self.merged, self.workdir, self.state):
            d.mkdir(parents=True, exist_ok=True)
        r = run(["tar", "-xzf", self.upper_tar, "-C", self.upper,
                 "--strip-components=2"])
        if r["rc"] != 0:
            raise RuntimeError("upper extract failed: " + r["stderr"])
        self.mount(["-t", "overlay", "overlay", "-o",
                    "lowerdir=%s,upperdir=%s,workdir=%s" %
                    (self.rootfs, self.upper, self.workdir), self.merged],
                   self.merged)
        (self.merged / "overlay/upper").mkdir(parents=True, exist_ok=True)
        self.mount(["--bind", self.upper, self.merged / "overlay/upper"],
                   self.merged / "overlay/upper")
        (self.merged / "rom").mkdir(exist_ok=True)
        self.mount(["-o", "bind,ro", self.rootfs, self.merged / "rom"],
                   self.merged / "rom")
        for fs, target in (("proc", "proc"), ("sysfs", "sys")):
            self.mount(["-t", fs, fs, self.merged / target], self.merged / target)
        self.mount(["-t", "tmpfs", "-o", "size=256m", "tmpfs",
                    self.merged / "mnt/UDISK"], self.merged / "mnt/UDISK")
        os.makedirs(self.merged / "mnt/UDISK/sonicpad/state", exist_ok=True)
        if self.state_tar:
            r = run(["tar", "-xzf", self.state_tar, "-C", self.merged])
            if r["rc"] != 0:
                raise RuntimeError("state extract failed: " + r["stderr"])
        else:
            self.write_stale_ledger()
        (self.merged / "mnt/UDISK/printer_config").mkdir(
            parents=True, exist_ok=True)
        (self.merged / "mnt/UDISK/printer_config/user-custom.cfg").write_text(
            "; user-owned sentinel\n", encoding="utf-8")
        # Install the fixed hotfix files through the merged overlay path, as
        # the live repair does before invoking the migrator.
        self.before_tools = {}
        for name in ("phase3h_overlay_migration.py", "service_control.py",
                     "printer_state.py"):
            dest = self.merged / "usr/lib/sonicpad" / name
            self.before_tools[name] = sha(dest) if dest.is_file() else None
            tmp = dest.with_name("." + dest.name + ".phase3n-c")
            shutil.copyfile(str(self.fixed_dir / name), str(tmp))
            os.chmod(str(tmp), 0o755)
            os.replace(str(tmp), str(dest))

    def write_stale_ledger(self):
        old_manifest = self.upper / "usr/lib/sonicpad/overlay-managed/current/manifest.json"
        (self.merged / "mnt/UDISK/sonicpad/state").mkdir(
            parents=True, exist_ok=True)
        (self.merged / "mnt/UDISK/sonicpad/state/overlay-migration.json").write_text(
            json.dumps({"schema": "sonicpad-overlay-migration-ledger/1",
                        "status": "applied", "manifest_sha256": sha(old_manifest),
                        "rootfs_version": "1.0.6.54.27-rc7", "changed": 0}),
            encoding="utf-8")

    def chroot(self, argv, timeout=300):
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
               "LANG": "C"}
        p = subprocess.run(["chroot", str(self.merged)] + [str(x) for x in argv],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout, env=env)
        return {"argv": [str(x) for x in argv], "rc": p.returncode,
                "stdout": p.stdout.decode("utf-8", "replace"),
                "stderr": p.stderr.decode("utf-8", "replace")}

    def cleanup(self):
        for target in reversed(self.mounted):
            run(["umount", target], timeout=60)
        self.mounted = []


INSPECT = r'''
import json, os, sys
from pathlib import Path
sys.path.insert(0, "/usr/lib/sonicpad")
import phase3h_overlay_migration as o
root = Path("/")
out = {
  "manifest_sha256": o.sha_file(root / o.MANIFEST_REL),
  "upper_manifest_sha256": o.sha_file(Path("/overlay/upper") / o.MANIFEST_REL),
  "helpers": {r: o.sha_file(root / r) for r in o.HELPER_PATHS},
  "managed": {r: o.sha_file(root / r) for r in o.MANAGED},
  "tools": {n: o.sha_file(root / "usr/lib/sonicpad" / n) for n in
            ("phase3h_overlay_migration.py", "service_control.py", "printer_state.py")},
  "user_sentinel": o.sha_file("/mnt/UDISK/printer_config/user-custom.cfg"),
  "rom_mount": [l for l in open("/proc/self/mounts").read().splitlines()
                if " /rom " in l],
}
ledger = root / "mnt/UDISK/sonicpad/state/overlay-migration.json"
if ledger.is_file():
    d = json.loads(ledger.read_text())
    out["ledger"] = {"status": d.get("status"), "changed": d.get("changed"),
                     "manifest_sha256": d.get("manifest_sha256"),
                     "source": d.get("source")}
print(json.dumps(out, sort_keys=True))
'''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--upper-tar", required=True)
    ap.add_argument("--state-tar", default=None)
    ap.add_argument("--fixed-dir",
                    default=str(Path(__file__).resolve().parent))
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    sb = Sandbox(args.work, args.rootfs, args.upper_tar, args.state_tar,
                 args.fixed_dir)
    result = {"schema": "sonicpad-phase3n-c-overlay-rehearsal/1",
              "rootfs": str(Path(args.rootfs).resolve()),
              "upper_tar_sha256": sha(args.upper_tar),
              "state_tar_sha256": sha(args.state_tar) if args.state_tar else None,
              "checks": {}}
    try:
        sb.setup()
        before_raw = sb.chroot(["/usr/bin/python3.7", "-B", "-c", INSPECT])
        result["before_raw"] = before_raw
        result["before"] = json_out(before_raw)
        lower_manifest = Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json"
        lower_sha = sha(lower_manifest)
        state = "/mnt/UDISK/sonicpad/state"
        apply_cmd = ["/usr/bin/python3.7", "-B",
                     "/usr/lib/sonicpad/phase3h_overlay_migration.py", "apply",
                     "--root", "/", "--upper", "/overlay/upper",
                     "--lower", "/rom", "--lower-manifest-sha256", lower_sha,
                     "--state-dir", state, "--backup-root",
                     "/mnt/UDISK/overlay-backups/rehearsal"]
        applied = sb.chroot(apply_cmd, timeout=300)
        result["apply"] = {"rc": applied["rc"], "json": json_out(applied),
                           "stderr": applied["stderr"][-4000:]}
        applied_doc = result["apply"]["json"] or {}
        after_raw = sb.chroot(["/usr/bin/python3.7", "-B", "-c", INSPECT])
        result["after_raw"] = after_raw
        result["after"] = json_out(after_raw)
        verify = sb.chroot(["/usr/bin/python3.7", "-B",
                            "/usr/lib/sonicpad/phase3h_overlay_migration.py",
                            "verify", "--root", "/", "--upper", "/overlay/upper",
                            "--lower", "/rom", "--lower-manifest-sha256",
                            lower_sha, "--state-dir", state])
        result["verify"] = {"rc": verify["rc"], "json": json_out(verify),
                            "stderr": verify["stderr"][-4000:]}
        again = sb.chroot(apply_cmd, timeout=300)
        result["second_apply"] = {"rc": again["rc"], "json": json_out(again),
                                  "stderr": again["stderr"][-4000:]}
        backup = applied_doc.get("backup_dir")
        if backup:
            rb = sb.chroot(["/usr/bin/python3.7", "-B",
                            "/usr/lib/sonicpad/phase3h_overlay_migration.py",
                            "rollback", "--root", "/", "--upper", "/overlay/upper",
                            "--backup-dir", backup])
            result["rollback"] = {"rc": rb["rc"], "json": json_out(rb),
                                  "stderr": rb["stderr"][-4000:]}
            rolled = sb.chroot(["/usr/bin/python3.7", "-B", "-c", INSPECT])
            result["after_rollback_raw"] = rolled
            result["after_rollback"] = json_out(rolled)
        # Check expected live RC8 state and invariants.
        b = result["before"] or {}
        a = result["after"] or {}
        old_manifest_sha = b.get("manifest_sha256")
        expected_rc8_manifest_sha = sha(lower_manifest)
        checks = {
            "before_old_manifest": old_manifest_sha != expected_rc8_manifest_sha,
            "before_rom_readonly_mount": any("ro," in x or " ro" in x
                                             for x in b.get("rom_mount", [])),
            "apply_ok": applied["rc"] == 0 and applied_doc.get("status") == "applied",
            "apply_changed_17": applied_doc.get("changed") == 17,
            "apply_source_lower": (applied_doc.get("source") or {}).get("trusted_lower") is True,
            "manifest_repaired": (a.get("manifest_sha256") == expected_rc8_manifest_sha and
                                  a.get("upper_manifest_sha256") == expected_rc8_manifest_sha),
            "verify_ok": verify["rc"] == 0 and (result["verify"]["json"] or {}).get("ok") is True,
            "helpers_at_lower": (
                a.get("helpers") == {
                    r: sha(Path(args.rootfs) / r)
                    for r in ("usr/lib/sonicpad/phase3k_multiprinter.py",
                              "usr/lib/sonicpad/moonraker_compat/sitecustomize.py")}),
            "fixed_tools_installed": a.get("tools") == {
                n: sha(Path(args.fixed_dir) / n) for n in
                ("phase3h_overlay_migration.py", "service_control.py", "printer_state.py")},
            "user_sentinel_unchanged": b.get("user_sentinel") == a.get("user_sentinel"),
            "ledger_applied": (a.get("ledger") or {}).get("status") == "applied",
            "ledger_lower_source": (a.get("ledger") or {}).get("source", {}).get("trusted_lower") is True,
            "ledger_lower_manifest": (a.get("ledger") or {}).get("manifest_sha256") == expected_rc8_manifest_sha,
            "second_apply_already_applied": (
                again["rc"] == 0 and
                (result["second_apply"]["json"] or {}).get("status") == "already-applied"),
            "rollback_restores_old_manifest": (
                not backup or (result.get("after_rollback") or {}).get("manifest_sha256") == old_manifest_sha),
        }
        result["checks"] = checks
        result["ok"] = all(checks.values())
    except Exception as exc:
        result["ok"] = False
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        sb.cleanup()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                              encoding="utf-8")
    print(json.dumps({"ok": result.get("ok"), "checks": result.get("checks"),
                      "error": result.get("error")}, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
