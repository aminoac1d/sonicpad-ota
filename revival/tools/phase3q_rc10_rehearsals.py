#!/usr/bin/env python3
"""Offline upgrade/boot rehearsals for the RC10 consolidated candidate.

This tool is intended for a disposable, root-owned WSL/Linux test host.  It
mounts the extracted RC10 rootfs as a read-only overlayfs lower layer, stages
real RC4/RC6/RC7/live overlay files into the upper layer, and runs the RC10
overlay migrator and runtime manager inside a chroot.  It never opens a device,
USB media, network socket or block device; all mutable state is temporary.

Example:
  python3 phase3q_rc10_rehearsals.py \
    --rootfs /root/phase3o-rc10-verify-rootfs \
    --work /root/phase3o-rc10-rehearsal/cases \
    --inputs /root/phase3n-rc10-inputs \
    --rc7-overlay /root/phase3h-rc7-build/rootfs-rc7/usr/lib/sonicpad/overlay-managed/current \
    --rc6-rootfs /root/phase3h-rc6-build/rootfs-rc6 \
    --out /root/phase3o-rc10-rehearsal/rehearsals.json
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time


def sha_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def read_text(path, limit=200000):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")[-limit:]
    except Exception:
        return ""


def run(cmd, timeout=300, cwd=None, env=None, check=False):
    started = time.time()
    proc = subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None,
                          env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout)
    return {
        "cmd": [str(c) for c in cmd],
        "returncode": proc.returncode,
        "seconds": round(time.time() - started, 3),
        "stdout": proc.stdout.decode("utf-8", "replace"),
        "stderr": proc.stderr.decode("utf-8", "replace"),
    }


def json_stdout(result):
    try:
        return json.loads(result["stdout"])
    except Exception:
        return None


class Sandbox:
    DJANGO = "never"

    def __init__(self, rootfs, work, name, inputs=None, upper_src=None,
                 only_accepted=None, manifest=None, legacy_src=None,
                 helper_src=None):
        self.rootfs = Path(rootfs).resolve()
        self.work = Path(work).resolve()
        self.name = name
        self.base = self.work / name
        self.upper = self.base / "upper"
        self.workdir = self.base / "work"
        self.merged = self.base / "merged"
        self.inputs = Path(inputs).resolve() if inputs else None
        self.upper_src = Path(upper_src).resolve() if upper_src else None
        self.only_accepted = only_accepted
        self.manifest = manifest
        self.legacy_src = Path(legacy_src).resolve() if legacy_src else None
        self.helper_src = Path(helper_src).resolve() if helper_src else None
        self.mounted = False

    def _mknode(self, name, major, minor, mode=0o666):
        os.mknod(str(self.merged / "dev" / name),
                 stat.S_IFCHR | mode, os.makedev(major, minor))
        os.chmod(str(self.merged / "dev" / name), mode)

    def setup(self):
        if self.base.exists():
            shutil.rmtree(str(self.base))
        for d in (self.upper, self.workdir, self.merged):
            d.mkdir(parents=True)
        if self.upper_src:
            self._copy_upper()
        (self.upper / "etc").mkdir(parents=True, exist_ok=True)
        (self.upper / "etc/sonicpad-user-marker.conf").write_text(
            "user-owned-marker=rc10-rehearsal\n", encoding="utf-8")
        os.chmod(str(self.upper / "etc/sonicpad-user-marker.conf"), 0o644)
        opts = ("lowerdir=%s,upperdir=%s,workdir=%s" %
                (self.rootfs, self.upper, self.workdir))
        r = run(["mount", "-t", "overlay", "overlay", "-o", opts, self.merged])
        if r["returncode"] != 0:
            raise RuntimeError("overlay mount failed: " + r["stderr"])
        self.mounted = True
        # RC10's fixed migrator validates and reads the trusted lower rootfs at
        # /rom. Expose the extracted rootfs read-only at that path.
        (self.merged / "rom").mkdir(parents=True, exist_ok=True)
        r = run(["mount", "-o", "bind,ro", self.rootfs, self.merged / "rom"])
        if r["returncode"] != 0:
            raise RuntimeError("trusted lower /rom bind mount failed: " + r["stderr"])
        # The stock rootfs has an /overlay directory.  In this chroot the
        # overlayfs upper layer is external, so expose it at the path the real
        # init script and migrator use (/overlay/upper).
        (self.merged / "overlay/upper").mkdir(parents=True, exist_ok=True)
        r = run(["mount", "--bind", self.upper, self.merged / "overlay/upper"])
        if r["returncode"] != 0:
            raise RuntimeError("upper bind mount failed: " + r["stderr"])
        for fs, target in (("proc", "proc"), ("sysfs", "sys")):
            r = run(["mount", "-t", fs, fs, self.merged / target])
            if r["returncode"] != 0 and fs == "proc":
                raise RuntimeError("proc mount failed: " + r["stderr"])
        r = run(["mount", "-t", "tmpfs", "-o", "size=64m", "tmpfs",
                 self.merged / "dev"])
        if r["returncode"] != 0:
            raise RuntimeError("dev mount failed: " + r["stderr"])
        (self.merged / "dev/pts").mkdir(exist_ok=True)
        r = run(["mount", "-t", "devpts", "devpts", self.merged / "dev/pts"])
        if r["returncode"] != 0:
            raise RuntimeError("devpts mount failed: " + r["stderr"])
        for name, minor in (("null", 3), ("zero", 5), ("full", 7),
                            ("random", 8), ("urandom", 9)):
            self._mknode(name, 1, minor)
        self._mknode("ptmx", 5, 2)
        self._mknode("console", 5, 1, 0o600)
        r = run(["mount", "-t", "tmpfs", "-o", "size=2048m", "tmpfs",
                 self.merged / "mnt/UDISK"])
        if r["returncode"] != 0:
            raise RuntimeError("UDISK tmpfs mount failed: " + r["stderr"])
        if self.inputs:
            stage = self.merged / "opt/phase3n-inputs"
            stage.mkdir(parents=True, exist_ok=True)
            r = run(["mount", "-o", "bind,ro", self.inputs, stage])
            if r["returncode"] != 0:
                raise RuntimeError("input bind mount failed: " + r["stderr"])

    def _copy_upper(self):
        manifest = self.manifest or {}
        copied = 0
        skipped = []
        src = self.upper_src
        if src.is_file():
            rel = "etc/init.d/sonicpad-routing-proxy"
            dest = self.upper / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(dest))
            return
        for rel in manifest.get("files", {}):
            p = src / rel
            if not p.is_file():
                continue
            if self.only_accepted is not None:
                accepted = set(self.manifest["files"][rel].get(
                    "known_shadow_sha256", []))
                if sha_file(p) not in accepted:
                    skipped.append(rel)
                    continue
            dest = self.upper / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(p), str(dest))
            copied += 1
        if self.helper_src and self.helper_src.is_dir():
            for rel in ("usr/lib/sonicpad/phase3k_multiprinter.py",
                        "usr/lib/sonicpad/moonraker_compat/sitecustomize.py"):
                p = self.helper_src / rel
                if p.is_file():
                    dest = self.upper / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(p), str(dest))
        if self.legacy_src and self.legacy_src.is_dir():
            legacy_dest = self.upper / "usr/lib/sonicpad/legacy-a-init"
            legacy_dest.mkdir(parents=True, exist_ok=True)
            for p in sorted(self.legacy_src.iterdir()):
                if p.is_file():
                    shutil.copy2(str(p), str(legacy_dest / p.name))
        if self.only_accepted is not None and skipped:
            (self.base / "skipped-not-accepted.json").write_text(
                json.dumps(skipped, indent=2) + "\n", encoding="utf-8")

    def chroot(self, argv, timeout=300, env=None):
        base_env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": "/root",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "LANG": "C",
        }
        if env:
            base_env.update(env)
        return run(["chroot", self.merged] + list(argv), timeout=timeout,
                   env=base_env)

    def python(self, code, args=None, timeout=300):
        return self.chroot(["/usr/bin/python3.7", "-B", "-c", code] +
                           list(args or []), timeout=timeout)

    def udisk(self):
        return self.merged / "mnt/UDISK"

    def device(self):
        return self.udisk() / "sonicpad"

    def cleanup(self):
        if not self.mounted:
            return
        targets = [
            self.merged / "opt/phase3n-inputs",
            self.merged / "mnt/UDISK",
            self.merged / "dev/pts",
            self.merged / "dev",
            self.merged / "sys",
            self.merged / "proc",
            self.merged / "overlay/upper",
            self.merged / "rom",
            self.merged,
        ]
        for target in targets:
            if os.path.ismount(str(target)):
                run(["umount", str(target)], timeout=60)
        self.mounted = False


MIGRATOR = "/usr/lib/sonicpad/phase3h_overlay_migration.py"
MANAGER = "/usr/lib/sonicpad/phase3_runtime_manager.py"


def overlay_apply(sb):
    return sb.chroot(["/usr/bin/python3.7", "-B", MIGRATOR, "apply", "--root", "/",
                      "--upper", "/overlay/upper", "--state-dir",
                      "/mnt/UDISK/sonicpad/state"])


def overlay_verify(sb):
    return sb.chroot(["/usr/bin/python3.7", "-B", MIGRATOR, "verify", "--root", "/",
                      "--upper", "/overlay/upper", "--state-dir",
                      "/mnt/UDISK/sonicpad/state"])


def overlay_status(sb):
    return sb.chroot(["/usr/bin/python3.7", "-B", MIGRATOR, "status", "--root", "/",
                      "--upper", "/overlay/upper", "--state-dir",
                      "/mnt/UDISK/sonicpad/state"])


def overlay_rollback(sb, backup_dir):
    return sb.chroot(["/usr/bin/python3.7", "-B", MIGRATOR, "rollback", "--root", "/",
                      "--upper", "/overlay/upper", "--backup-dir", backup_dir])


def check_sentinels(sb):
    udisk_sentinel = sb.udisk() / "printer_config/user-custom.cfg"
    return {
        "upper_user_marker": (sha_file(sb.upper / "etc/sonicpad-user-marker.conf")
                              if (sb.upper / "etc/sonicpad-user-marker.conf").is_file()
                              else None),
        "udisk_user_sentinel": (sha_file(udisk_sentinel)
                                if udisk_sentinel.is_file() else None),
        "upper_user_marker_present": (sb.merged / "etc/sonicpad-user-marker.conf").is_file(),
        "udisk_user_sentinel_text": read_text(udisk_sentinel, 200) if udisk_sentinel.is_file() else None,
    }


def overlay_case(args, name, upper_src=None, only_accepted=False,
                 expect="applied", rollback=False, extra_unknown=False):
    manifest = read_json(Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json")
    sb = Sandbox(args.rootfs, args.work, name, upper_src=upper_src,
                 only_accepted=(manifest if only_accepted else None),
                 manifest=manifest, legacy_src=args.legacy_src)
    result = {"case": name, "kind": "overlay"}
    try:
        sb.setup()
        (sb.udisk() / "printer_config").mkdir(parents=True, exist_ok=True)
        sentinel = sb.udisk() / "printer_config/user-custom.cfg"
        sentinel.write_text("; user-owned printer file sentinel\n", encoding="utf-8")
        if extra_unknown:
            rel = "etc/init.d/klipper_service"
            src = sb.rootfs / rel
            dest = sb.upper / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = src.read_bytes()
            dest.write_bytes(data + b"\n# unknown user edit\n")
        before = check_sentinels(sb)
        before_upper = {}
        for rel in (manifest or {}).get("files", {}):
            p = sb.upper / rel
            if p.is_file():
                before_upper[rel] = sha_file(p)
        legacy_dir = sb.upper / "usr/lib/sonicpad/legacy-a-init"
        before_legacy = {}
        if legacy_dir.is_dir():
            for p in sorted(legacy_dir.iterdir()):
                if p.is_file():
                    before_legacy[p.name] = sha_file(p)
        result["legacy_files_prepopulated"] = len(before_legacy)
        result["upper_prepopulated"] = len(before_upper)
        result["before"] = before
        applied = overlay_apply(sb)
        result["apply"] = {
            "returncode": applied["returncode"],
            "seconds": applied["seconds"],
            "json": json_stdout(applied),
            "stderr": applied["stderr"][-2000:],
        }
        result["after"] = check_sentinels(sb)
        after_legacy = {}
        if legacy_dir.is_dir():
            for p in sorted(legacy_dir.iterdir()):
                if p.is_file():
                    after_legacy[p.name] = sha_file(p)
        result["legacy_files_unchanged"] = before_legacy == after_legacy
        result["sentinels_unchanged"] = (
            result["before"]["upper_user_marker"] == result["after"]["upper_user_marker"] and
            result["before"]["udisk_user_sentinel"] == result["after"]["udisk_user_sentinel"])
        result["ledger"] = read_json(sb.device() / "state/overlay-migration.json")
        conflict = read_json(sb.device() / "state/overlay-migration-conflict.json")
        if conflict is not None:
            result["conflict"] = conflict
        if extra_unknown:
            p = sb.upper / "etc/init.d/klipper_service"
            result["unknown_upper_preserved"] = p.is_file()
            result["unknown_upper_sha256"] = sha_file(p) if p.is_file() else None
            result["unknown_upper_expected"] = hashlib.sha256(
                (sb.rootfs / "etc/init.d/klipper_service").read_bytes() +
                b"\n# unknown user edit\n").hexdigest()
            result["ok"] = (applied["returncode"] != 0 and
                            bool(conflict) and
                            result["unknown_upper_preserved"] and
                            result["unknown_upper_sha256"] == result["unknown_upper_expected"] and
                            result["sentinels_unchanged"] and
                            result["legacy_files_unchanged"])
            return result
        verify = overlay_verify(sb)
        result["verify"] = {
            "returncode": verify["returncode"],
            "json": json_stdout(verify),
            "stderr": verify["stderr"][-2000:],
        }
        applied_doc = result["apply"]["json"] or {}
        result["changed"] = applied_doc.get("changed")
        result["status"] = applied_doc.get("status")
        result["upper_after"] = {}
        result["upper_matches_desired"] = True
        for rel, rec in (manifest or {}).get("files", {}).items():
            p = sb.upper / rel
            if p.is_file():
                h = sha_file(p)
                result["upper_after"][rel] = h
                if h != rec["desired_sha256"] and h not in rec.get("known_shadow_sha256", []):
                    result["upper_matches_desired"] = False
        if rollback and applied_doc.get("backup_dir"):
            rb = overlay_rollback(sb, applied_doc["backup_dir"])
            result["rollback"] = {
                "returncode": rb["returncode"],
                "json": json_stdout(rb),
                "stderr": rb["stderr"][-2000:],
            }
            restored = {}
            for rel, old_sha in before_upper.items():
                p = sb.upper / rel
                restored[rel] = sha_file(p) if p.is_file() else None
            result["rollback_restored_old_hashes"] = all(
                restored.get(rel) == old_sha for rel, old_sha in before_upper.items())
            result["after_rollback"] = check_sentinels(sb)
        if expect == "verified-no-changes":
            result["ok"] = (
                applied["returncode"] == 0 and
                applied_doc.get("status") == "verified-no-changes" and
                applied_doc.get("changed") == 0 and
                verify["returncode"] == 0 and
                result["sentinels_unchanged"] and
                result["legacy_files_unchanged"] and
                result["upper_matches_desired"])
        elif expect == "conflict":
            result["ok"] = applied["returncode"] != 0 and bool(result.get("conflict"))
        else:
            result["ok"] = (
                applied["returncode"] == 0 and
                applied_doc.get("status") in ("applied", "verified-no-changes") and
                verify["returncode"] == 0 and
                result["sentinels_unchanged"] and
                result["legacy_files_unchanged"] and
                result["upper_matches_desired"] and
                (not rollback or result.get("rollback_restored_old_hashes", False)))
    except Exception as exc:
        result["ok"] = False
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        sb.cleanup()
    return result


def inspect_device(sb):
    root = sb.device()
    def link(name):
        p = root / name
        if not p.is_symlink():
            return None
        try:
            return os.readlink(str(p))
        except OSError:
            return None
    ready = read_text(root / "state/runtime-ready", 1000)
    release_dirs = sorted(p.name for p in (root / "releases").iterdir()
                          if p.is_dir() and not p.name.startswith(".")) \
        if (root / "releases").is_dir() else []
    return {
        "current": link("current"),
        "previous": link("previous"),
        "trial": read_json(root / ".phase3-trial"),
        "rejected": read_json(root / ".phase3-activation-rejected"),
        "runtime_ready": ready,
        "release_dirs": release_dirs,
        "pending_exists": os.path.lexists(str(root / ".phase3-pending")),
        "runtime_boot_log_tail": read_text(root / "state/runtime_boot.log", 6000),
        "overlay_ledger_status": (read_json(root / "state/overlay-migration.json") or {}).get("status"),
        "overlay_log_tail": read_text(root / "state/overlay-migration.log", 4000),
    }


PREINSTALL_CODE = r'''
import json, os, sys
sys.path.insert(0, "/usr/lib/sonicpad")
import phase3_release as rel
root = "/mnt/UDISK/sonicpad"
os.makedirs(root, exist_ok=True)
spec = json.loads(sys.argv[1])
for item in spec["install"]:
    rel.install_archive(root, item["archive"], item["sha256"], item["version"],
                        allow_device=True)
base = spec["activate"]
rel.activate_release(root, base, allow_device=True)
rel.commit_trial(root, allow_device=True)
print(json.dumps(rel.status(root, allow_device=True), sort_keys=True))
'''

VERIFY_CODE = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, "/usr/lib/sonicpad")
import phase3_release as rel
root = Path("/mnt/UDISK/sonicpad")
out = {"status": rel.status(root, allow_device=True)}
for name in sys.argv[1:]:
    try:
        rel.verify(root, name)
        out[name] = {"ok": True}
    except Exception as exc:
        out[name] = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
print(json.dumps(out, sort_keys=True))
'''

ROLLBACK_CODE = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, "/usr/lib/sonicpad")
import phase3_release as rel
import phase3_runtime_manager as manager
root = Path("/mnt/UDISK/sonicpad")
out = {}
if sys.argv[1] == "rollback-trial":
    out["rolled_back_to"] = rel.rollback_trial(root, allow_device=True)
elif sys.argv[1] == "commit-trial":
    out["committed"] = rel.commit_trial(root, allow_device=True)
elif sys.argv[1] == "boot-activate":
    out["boot_activate"] = manager.boot_activate(root, sys.argv[2])
out["status"] = rel.status(root, allow_device=True)
print(json.dumps(out, sort_keys=True))
'''


def preinstall(sb, versions, activate):
    specs = []
    for version in versions:
        filename = "release-%s.tar.gz" % version
        archive = "/opt/phase3n-inputs/" + filename
        sha = sha_file(Path(sb.inputs) / filename)
        specs.append({"version": version, "archive": archive, "sha256": sha})
    return sb.python(PREINSTALL_CODE,
                     [json.dumps({"install": specs, "activate": activate})],
                     timeout=600)


def runtime_case(args, name, upper_src=None, preinstall_versions=(),
                 activate=None, stale_ready=False, do_commit=False,
                 do_rollback=False, reboot_after=False, verify_versions=(),
                 helper_src=None):
    manifest = read_json(Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json")
    sb = Sandbox(args.rootfs, args.work, name, inputs=args.inputs,
                 upper_src=upper_src, manifest=manifest,
                 legacy_src=args.legacy_src, helper_src=helper_src)
    result = {"case": name, "kind": "runtime"}
    try:
        sb.setup()
        (sb.udisk() / "printer_config").mkdir(parents=True, exist_ok=True)
        (sb.udisk() / "printer_config/user-custom.cfg").write_text(
            "; user-owned printer file sentinel\n", encoding="utf-8")
        if stale_ready:
            (sb.device() / "state").mkdir(parents=True, exist_ok=True)
            (sb.device() / "state/runtime-ready").write_text(
                "release=releases/stale\nseed_version=stale\n", encoding="utf-8")
        pre = None
        if preinstall_versions:
            pre = preinstall(sb, preinstall_versions, activate)
            result["preinstall"] = {
                "returncode": pre["returncode"],
                "json": json_stdout(pre),
                "stderr": pre["stderr"][-1500:],
            }
            if pre["returncode"] != 0:
                raise RuntimeError("preinstall failed: " + pre["stderr"])
        result["before"] = inspect_device(sb)
        boot = sb.chroot(["/etc/init.d/sonicpad-runtime", "start"],
                         timeout=args.boot_timeout)
        result["boot"] = {
            "returncode": boot["returncode"],
            "seconds": boot["seconds"],
            "stderr": boot["stderr"][-3000:],
            "stdout": boot["stdout"][-2000:],
        }
        result["after_boot"] = inspect_device(sb)
        verify = sb.python(VERIFY_CODE, ["rc10", "rc9", "rc8", "rc7", "rc4"])
        result["verify_releases"] = {
            "returncode": verify["returncode"],
            "json": json_stdout(verify),
            "stderr": verify["stderr"][-1500:],
        }
        if do_commit:
            c = sb.python(ROLLBACK_CODE, ["commit-trial"])
            result["commit"] = {
                "returncode": c["returncode"],
                "json": json_stdout(c),
                "stderr": c["stderr"][-1500:],
            }
            result["after_commit"] = inspect_device(sb)
        if do_rollback:
            rb = sb.python(ROLLBACK_CODE, ["rollback-trial"])
            result["rollback"] = {
                "returncode": rb["returncode"],
                "json": json_stdout(rb),
                "stderr": rb["stderr"][-2000:],
            }
            result["after_rollback"] = inspect_device(sb)
        if reboot_after:
            boot2 = sb.chroot(["/etc/init.d/sonicpad-runtime", "start"],
                              timeout=args.boot_timeout)
            result["reboot"] = {
                "returncode": boot2["returncode"],
                "seconds": boot2["seconds"],
                "stderr": boot2["stderr"][-3000:],
                "stdout": boot2["stdout"][-2000:],
            }
            result["after_reboot"] = inspect_device(sb)
        after_boot = result["after_boot"]
        if name == "factory_reset_stale_ready":
            ready = after_boot.get("runtime_ready") or ""
            result["ok"] = (
                result["boot"]["returncode"] == 0 and
                after_boot.get("current") == "releases/rc10" and
                "release=releases/rc10" in ready and
                "stale" not in ready and
                after_boot.get("trial") is None and
                after_boot.get("rejected") is None and
                (not reboot_after or (
                    (result.get("after_reboot") or {}).get("current") == "releases/rc10" and
                    "release=releases/rc10" in ((result.get("after_reboot") or {}).get("runtime_ready") or ""))))
        else:
            after_rb = result.get("after_rollback") or {}
            after_reboot = result.get("after_reboot") or {}
            ready = after_reboot.get("runtime_ready") or ""
            result["ok"] = (
                result["boot"]["returncode"] == 0 and
                after_boot.get("current") == "releases/rc10" and
                after_boot.get("previous") == "releases/" + str(activate) and
                bool(after_boot.get("trial")) and
                (not do_rollback or (
                    after_rb.get("current") == "releases/" + str(activate) and
                    (after_rb.get("rejected") or {}).get("release") == "rc10" and
                    (after_rb.get("rejected") or {}).get("fallback") == activate and
                    "release=releases/" + str(activate) in
                    (after_rb.get("runtime_ready") or ""))) and
                (not reboot_after or (
                    after_reboot.get("current") == "releases/" + str(activate) and
                    "release=releases/" + str(activate) in ready and
                    after_reboot.get("rejected", {}).get("release") == "rc10")))
    except Exception as exc:
        result["ok"] = False
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        sb.cleanup()
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--rc7-overlay", required=True)
    ap.add_argument("--rc6-rootfs", required=True)
    ap.add_argument("--legacy-src", required=True,
                    help="dir of stage legacy-a-init guarded fallback scripts")
    ap.add_argument("--rc9-overlay", required=True)
    ap.add_argument("--rc9-rootfs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--boot-timeout", type=int, default=900)
    ap.add_argument("--cases", default="all")
    args = ap.parse_args(argv)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    selected = set(args.cases.split(","))
    manifest = read_json(Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json")
    if not manifest or manifest.get("rootfs_version") != "1.0.6.54.30-rc10":
        print("RC10 rootfs manifest missing or wrong version", file=sys.stderr)
        return 2
    live_src = Path(args.inputs) / "live-overlay"
    rc4_routing = (Path(__file__).resolve().parent /
                   "phase3_assets/etc/init.d/sonicpad-routing-proxy")
    cases = []
    overlay_cases = [
        ("clean_empty_upper", lambda: overlay_case(
            args, "clean_empty_upper", expect="verified-no-changes")),
        ("rc9_packaged_overlay", lambda: overlay_case(
            args, "rc9_packaged_overlay", upper_src=args.rc9_overlay,
            only_accepted=True)),
        ("rc7_packaged_overlay", lambda: overlay_case(
            args, "rc7_packaged_overlay", upper_src=args.rc7_overlay,
            rollback=True)),
        ("phase3k_live_overlay", lambda: overlay_case(
            args, "phase3k_live_overlay", upper_src=live_src)),
        ("rc6_packaged_overlay", lambda: overlay_case(
            args, "rc6_packaged_overlay", upper_src=args.rc6_rootfs,
            only_accepted=True)),
        ("rc4_live_routing_proxy", lambda: overlay_case(
            args, "rc4_live_routing_proxy", upper_src=rc4_routing)),
        ("unknown_custom_upper", lambda: overlay_case(
            args, "unknown_custom_upper", extra_unknown=True,
            expect="conflict")),
    ]
    runtime_cases = [
        ("factory_reset_stale_ready", lambda: runtime_case(
            args, "factory_reset_stale_ready", stale_ready=True,
            do_commit=False, reboot_after=True)),
        ("rc7_live_overlay_to_rc10", lambda: runtime_case(
            args, "rc7_live_overlay_to_rc10", upper_src=live_src,
            preinstall_versions=("rc7",), activate="rc7",
            do_rollback=True, reboot_after=True)),
        ("rc4_fallback_to_rc10", lambda: runtime_case(
            args, "rc4_fallback_to_rc10", upper_src=live_src,
            preinstall_versions=("rc4",), activate="rc4",
            do_rollback=True, reboot_after=True)),
        ("rc8_fallback_to_rc10", lambda: runtime_case(
            args, "rc8_fallback_to_rc10", upper_src=live_src,
            preinstall_versions=("rc8",), activate="rc8",
            do_rollback=True, reboot_after=True)),
        ("rc9_fallback_to_rc10", lambda: runtime_case(
            args, "rc9_fallback_to_rc10", upper_src=args.rc9_overlay,
            helper_src=args.rc9_rootfs,
            preinstall_versions=("rc9",), activate="rc9",
            do_rollback=True, reboot_after=True)),
    ]
    overlay_names = {n for n, _ in overlay_cases}
    runtime_names = {n for n, _ in runtime_cases}
    wanted = set(selected)
    if "all" in selected:
        wanted = overlay_names | runtime_names
    else:
        if "overlay" in selected:
            wanted |= overlay_names
            wanted.discard("overlay")
        if "runtime" in selected:
            wanted |= runtime_names
            wanted.discard("runtime")
    cases = overlay_cases + runtime_cases
    cases = [(n, fn) for n, fn in cases if n in wanted]
    results = []
    for name, fn in cases:
        print("== " + name, flush=True)
        res = fn()
        print(json.dumps({"ok": res.get("ok"), "changed": res.get("changed"),
                          "status": res.get("status"),
                          "error": res.get("error")}, sort_keys=True), flush=True)
        results.append(res)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps({
            "schema": "sonicpad-phase3q-rc10-rehearsals/1",
            "rootfs": str(args.rootfs),
            "rootfs_manifest_sha256": sha_file(
                Path(args.rootfs) / "usr/lib/sonicpad/overlay-managed/current/manifest.json"),
            "rc10_manifest": manifest,
            "results": results,
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if all(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
