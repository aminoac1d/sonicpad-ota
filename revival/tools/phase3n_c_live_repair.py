#!/usr/bin/env python3
"""Transactional live repair for the RC8 overlay bootstrap and service tools.

Run as root on the SonicPad (or inside the Phase 3N-C chroot rehearsal) AFTER
stopping the health supervisor.  It backs up the upper overlay, state and
affected merged files, installs the fixed migrator/service-control/printer
state files, reconciles the RC8 managed bootstrap/helpers from immutable /rom,
and verifies the result.  It does not start services or touch release pointers,
trial/rejection markers or user configuration.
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
import tarfile
import tempfile
import time


LIVE_AUX = {
    "phase3h_overlay_migration.py":
        "d402136dcdaf79f4656efefba77f63fb442688c12cbe3e27708c94c6b08e3bd9",
    "service_control.py":
        "e977b359858441d1c88e9f14121014cc8ec6e9fee1b732c3b840996ed88b00c3",
    "printer_state.py":
        "14cce0fd0133db11058fdb7b94ce2dd294759851be27125d4bb4d8ad5c7aea4c",
}
LIVE_OLD_MANIFEST = "9d16545745cb818d7bb41ec0a4fe83224a7ccc51f27a4b395ff153c346f40798"
RC8_MANIFEST = "866b3c71292d28c64185cbc5a3cade33c5c9d04ab5ae771fe3fb7899324a2d68"


def utc_tag():
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def atomic_write(path, data, mode=0o755):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".phase3n-c-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
        try:
            d = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(d)
            finally:
                os.close(d)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_json(path):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except Exception:
        return None


def run(argv, timeout=600, stdin=None):
    try:
        p = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout, input=stdin)
    except OSError as exc:
        return {"argv": [str(x) for x in argv], "rc": 127,
                "stdout": "", "stderr": "%s: %s" % (type(exc).__name__, exc)}
    return {"argv": [str(x) for x in argv], "rc": p.returncode,
            "stdout": p.stdout.decode("utf-8", "replace"),
            "stderr": p.stderr.decode("utf-8", "replace")}


def json_stdout(result):
    try:
        return json.loads(result["stdout"])
    except Exception:
        return None


def health_pids():
    pids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            args = Path("/proc/%s/cmdline" % name).read_bytes().split(b"\0")
        except OSError:
            continue
        if any(b"health_supervisor.py" in a for a in args):
            pids.append(int(name))
    return pids


def collect_user_checksums(udisk, out_path):
    roots = ["printer_config", "printer_config2", "printer_config22",
             "printer_config3", "printer_config33", "printer_config4",
             ".sonicpad_moonraker", ".config", ".crealityprint", "test_stl"]
    files = ["QtStorage.json", "info.txt"]
    lines = []
    for name in files:
        p = Path(udisk) / name
        if p.is_file():
            lines.append("%s  %s" % (sha_file(p), str(p)))
    for name in roots:
        root = Path(udisk) / name
        if not root.exists():
            continue
        if root.is_file():
            lines.append("%s  %s" % (sha_file(root), str(root)))
            continue
        for base, dirs, names in os.walk(str(root)):
            dirs[:] = sorted(d for d in dirs if d != "lost+found")
            for fname in sorted(names):
                p = Path(base) / fname
                if p.is_file() and not p.is_symlink():
                    try:
                        lines.append("%s  %s" % (sha_file(p), str(p)))
                    except OSError as exc:
                        lines.append("ERROR %s %s" % (p, exc))
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": len(lines), "manifest_sha256": sha_file(out_path)}


def slot_superblocks():
    out = {}
    for part in ("mmcblk0p7", "mmcblk0p8"):
        path = Path("/dev") / part
        if not os.path.exists(str(path)):
            continue
        try:
            with open(str(path), "rb") as f:
                b = f.read(96)
            import struct
            vals = struct.unpack_from("<5I6H2Q", b, 0)
            out[part] = {"magic": b[:4].decode("latin1"),
                         "inode_count": vals[1], "mkfs_time": vals[2],
                         "block_size": vals[3], "fragment_count": vals[4],
                         "compression": vals[5], "bytes_used": vals[12]}
        except Exception as exc:
            out[part] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    return out


def backup_tar(backup, device_root, state_dir, upper):
    # upper overlay tree
    with tarfile.open(str(backup / "upper-snapshot.tar.gz"), "w:gz") as tf:
        tf.add(str(upper), arcname="overlay/upper")
    # persistent state, markers and pointers (not the backup directory)
    names = []
    for rel in ("state", ".phase3-trial", ".phase3-pending",
                ".phase3-activation-rejected", ".phase3-restart-pending",
                "current", "previous"):
        p = Path(device_root) / rel
        if os.path.lexists(str(p)):
            names.append(rel)
    with tarfile.open(str(backup / "state-snapshot.tar.gz"), "w:gz") as tf:
        for rel in names:
            tf.add(str(Path(device_root) / rel),
                   arcname="mnt/UDISK/sonicpad/" + rel)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage-dir", default="/mnt/UDISK/sonicpad/state/phase3n-c-stage")
    ap.add_argument("--device-root", default="/mnt/UDISK/sonicpad")
    ap.add_argument("--state-dir", default="/mnt/UDISK/sonicpad/state")
    ap.add_argument("--upper", default="/overlay/upper")
    ap.add_argument("--lower", default="/rom")
    ap.add_argument("--backup-base", default="/mnt/UDISK/sonicpad/overlay-backups")
    ap.add_argument("--expected-manifest-sha256", default=RC8_MANIFEST)
    ap.add_argument("--expected-old-manifest-sha256", default=LIVE_OLD_MANIFEST)
    ap.add_argument("--expected-changed", type=int, default=17)
    args = ap.parse_args(argv)
    stage = Path(args.stage_dir)
    device_root = Path(args.device_root)
    state_dir = Path(args.state_dir)
    upper = Path(args.upper)
    lower = Path(args.lower)
    backup_base = Path(args.backup_base)
    result = {"schema": "sonicpad-phase3n-c-live-repair/1",
              "started_utc": utc_now(), "ok": False, "stage_dir": str(stage),
              "device_root": str(device_root), "upper": str(upper),
              "lower": str(lower)}
    backup = None
    installed_aux = []
    apply_doc = None
    try:
        require(stage.is_dir() and not stage.is_symlink(), "stage directory missing")
        for name in list(LIVE_AUX) + ["phase3n_c_live_repair.py"]:
            p = stage / name
            require(p.is_file() and not p.is_symlink(),
                    "staged file missing: " + name)
        require(not health_pids(),
                "health supervisor is still running; stop it before repair: %r" %
                health_pids())
        sys.path.insert(0, str(stage))
        import phase3h_overlay_migration as overlay
        import printer_state as ps
        import service_control as sc
        src = overlay.load_trusted_lower("/", lower,
                                         args.expected_manifest_sha256)
        require(src["manifest"]["rootfs_version"] == "1.0.6.54.28-rc8",
                "unexpected lower rootfs version")
        old_bootstrap = overlay._validate_old_bootstrap(upper, src)
        require(old_bootstrap is not None and
                old_bootstrap.get("sha256") == args.expected_old_manifest_sha256,
                "unexpected upper bootstrap manifest; refusing repair")
        result["before_manifest_sha256"] = old_bootstrap["sha256"]
        result["lower_manifest_sha256"] = src["manifest_sha256"]
        # Only an already-quiescent stack may be repaired; stale sockets are
        # classified as failed (not unknown/busy) by the fixed printer state.
        safety = ps.inspect_all()
        require(not safety.get("busy_slots") and not safety.get("unknown_slots"),
                "active/unknown printer state; refusing repair: %r" %
                {"busy": safety.get("busy_slots"),
                 "unknown": safety.get("unknown_slots")})
        require(sc.stack_is_stopped(safety),
                "service stack is not proven stopped; refusing repair")
        result["printer_safety_ok"] = True
        require(not Path("/etc/sonicpad-release").is_symlink(),
                "release marker is linked")
        result["rootfs_marker"] = overlay._release_marker(Path("/"))
        result["cmdline"] = Path("/proc/cmdline").read_text("utf-8").strip()
        result["mounts"] = [l for l in Path("/proc/self/mounts").read_text(
            "utf-8").splitlines() if " /rom " in l or " /overlay " in l]
        # Backup the exact affected state and files before any write.
        backup_base.mkdir(parents=True, exist_ok=True)
        backup = backup_base / ("phase3n-c-backup-" + utc_tag() + "-" + str(os.getpid()))
        backup.mkdir(mode=0o700)
        result["backup_dir"] = str(backup)
        backup_tar(backup, device_root, state_dir, upper)
        files_root = backup / "files"
        files_root.mkdir()
        affected = list(overlay.MANAGED) + list(overlay.HELPER_PATHS)
        affected += [overlay.MANIFEST_REL] + [
            overlay.PAYLOAD_REL + "/" + rel for rel in overlay.MANAGED]
        for name in LIVE_AUX:
            affected.append("usr/lib/sonicpad/" + name)
        pre_hashes = {}
        for rel in affected:
            p = Path("/") / rel
            if p.is_file() and not p.is_symlink():
                data = p.read_bytes()
                dest = files_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                os.chmod(str(dest), stat.S_IMODE(p.stat().st_mode))
                pre_hashes[rel] = {"sha256": sha_bytes(data), "bytes": len(data),
                                   "mode": "%04o" % stat.S_IMODE(p.stat().st_mode)}
        # Also copy the lower manifest/payload as the authoritative source.
        for rel in [overlay.MANIFEST_REL] + [
                overlay.PAYLOAD_REL + "/" + r for r in overlay.MANAGED]:
            p = lower / rel
            if p.is_file():
                dest = backup / "lower-source" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(p), str(dest))
        user_info = collect_user_checksums("/mnt/UDISK", backup / "user-data-sha256.txt")
        result["user_data_checksums"] = user_info
        result["slots_before"] = slot_superblocks()
        fw = run(["/usr/sbin/fw_printenv", "boot_partition", "root_partition",
                  "systemAB_next", "swu_version"], timeout=30)
        result["fw_printenv"] = fw["stdout"].strip() if fw["rc"] == 0 else None
        pre = {"schema": "sonicpad-phase3n-c-prewrite/1", "time_utc": utc_now(),
               "affected": pre_hashes, "slots": result["slots_before"],
               "user_data_checksums": user_info,
               "current": os.readlink(str(device_root / "current"))
               if (device_root / "current").is_symlink() else None,
               "previous": os.readlink(str(device_root / "previous"))
               if (device_root / "previous").is_symlink() else None,
               "ledger": read_json(state_dir / overlay.LEDGER_NAME),
               "restart_pending": read_json(device_root / ".phase3-restart-pending"),
               "rejected": read_json(device_root / ".phase3-activation-rejected")}
        (backup / "prewrite.json").write_text(
            json.dumps(pre, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result["prewrite_sha256"] = sha_file(backup / "prewrite.json")
        # Install the three fixed runtime helpers through the merged path.
        for name, old_sha in sorted(LIVE_AUX.items()):
            target = Path("/usr/lib/sonicpad") / name
            desired = (stage / name).read_bytes()
            require(desired.startswith(b"#!/usr/bin/env python3"),
                    "fixed helper lacks shebang: " + name)
            old_data = target.read_bytes()
            old_hash = sha_bytes(old_data)
            require(old_hash == old_sha or old_hash == sha_bytes(desired),
                    "unexpected current hash for %s: %s" % (name, old_hash))
            if old_hash == sha_bytes(desired):
                result.setdefault("aux_already_current", []).append(name)
                continue
            # Preserve original bytes in the backup for aux rollback.
            aux_dest = backup / "files" / target.relative_to("/")
            aux_dest.parent.mkdir(parents=True, exist_ok=True)
            aux_dest.write_bytes(old_data)
            os.chmod(str(aux_dest), stat.S_IMODE(target.stat().st_mode))
            atomic_write(target, desired, 0o755)
            require(sha_file(target) == sha_bytes(desired),
                    "fixed helper verification failed: " + name)
            installed_aux.append({"name": name, "old_sha256": old_hash,
                                  "new_sha256": sha_bytes(desired),
                                  "old_mode": "%04o" % stat.S_IMODE(target.stat().st_mode)})
            result["aux_installed"] = installed_aux
        # Run the fixed migrator against immutable /rom.
        apply_cmd = ["/usr/bin/python3.7", "-B",
                     "/usr/lib/sonicpad/phase3h_overlay_migration.py", "apply",
                     "--root", "/", "--upper", str(upper), "--lower", str(lower),
                     "--lower-manifest-sha256", args.expected_manifest_sha256,
                     "--state-dir", str(state_dir), "--backup-root",
                     str(backup_base / ("phase3n-c-overlay-apply-" + utc_tag()))]
        applied = run(apply_cmd, timeout=600)
        result["overlay_apply"] = {"rc": applied["rc"],
                                    "json": json_stdout(applied),
                                    "stderr": applied["stderr"][-4000:]}
        apply_doc = result["overlay_apply"]["json"] or {}
        require(applied["rc"] == 0 and apply_doc.get("ok") is True,
                "overlay apply failed: %s" % result["overlay_apply"]["stderr"])
        require(apply_doc.get("status") in ("applied", "already-applied") and
                apply_doc.get("changed") == args.expected_changed,
                "unexpected overlay apply result: %r" % apply_doc)
        verify_cmd = ["/usr/bin/python3.7", "-B",
                      "/usr/lib/sonicpad/phase3h_overlay_migration.py", "verify",
                      "--root", "/", "--upper", str(upper), "--lower", str(lower),
                      "--lower-manifest-sha256", args.expected_manifest_sha256,
                      "--state-dir", str(state_dir)]
        verified = run(verify_cmd, timeout=300)
        result["overlay_verify"] = {"rc": verified["rc"],
                                     "json": json_stdout(verified),
                                     "stderr": verified["stderr"][-4000:]}
        require(verified["rc"] == 0 and
                (result["overlay_verify"]["json"] or {}).get("ok") is True,
                "overlay verify failed")
        # Idempotence: second apply must be a no-op.
        again = run(apply_cmd, timeout=600)
        again_doc = json_stdout(again) or {}
        result["overlay_second_apply"] = {"rc": again["rc"], "json": again_doc,
                                          "stderr": again["stderr"][-2000:]}
        require(again["rc"] == 0 and again_doc.get("status") == "already-applied",
                "overlay second apply was not an idempotent no-op")
        # Independent effective hash verification.
        mismatches = []
        after = {}
        for rel in overlay.MANAGED:
            rec = src["manifest"]["files"][rel]
            up = upper / rel
            expected = rec["desired_sha256"] if up.is_file() else rec["canonical_sha256"]
            got = sha_file(Path("/") / rel)
            after[rel] = got
            if got != expected:
                mismatches.append(rel)
            if up.is_file() and sha_file(up) != expected:
                mismatches.append("upper:" + rel)
        for rel in overlay.HELPER_PATHS:
            got = sha_file(Path("/") / rel)
            after[rel] = got
            if got != sha_file(lower / rel):
                mismatches.append(rel)
        if sha_file(Path("/") / overlay.MANIFEST_REL) != args.expected_manifest_sha256:
            mismatches.append(overlay.MANIFEST_REL)
        if sha_file(upper / overlay.MANIFEST_REL) != args.expected_manifest_sha256:
            mismatches.append("upper:" + overlay.MANIFEST_REL)
        for name in LIVE_AUX:
            got = sha_file(Path("/usr/lib/sonicpad") / name)
            after["usr/lib/sonicpad/" + name] = got
            if got != sha_file(stage / name):
                mismatches.append("aux:" + name)
        require(not mismatches, "effective hash mismatches: %r" % mismatches)
        ledger = read_json(state_dir / overlay.LEDGER_NAME) or {}
        require(ledger.get("status") == "applied" and
                ledger.get("manifest_sha256") == args.expected_manifest_sha256 and
                (ledger.get("source") or {}).get("trusted_lower") is True,
                "overlay ledger not applied from trusted lower")
        result["after_hashes"] = after
        result["ledger"] = {"status": ledger.get("status"),
                            "changed": ledger.get("changed"),
                            "manifest_sha256": ledger.get("manifest_sha256"),
                            "source": ledger.get("source"),
                            "backup_dir": ledger.get("backup_dir")}
        result["slots_after"] = slot_superblocks()
        require(result["slots_after"] == result.get("slots_before"),
                "slot superblock changed during repair")
        after_user = collect_user_checksums(
            "/mnt/UDISK", backup / "user-data-sha256-after.txt")
        result["user_data_after"] = after_user
        require(after_user == result.get("user_data_checksums"),
                "user data checksum changed during repair")
        # Reload backup prewrite/result files with hashes.
        result["result_sha256"] = None
        result["ok"] = True
        result["finished_utc"] = utc_now()
        result_path = state_dir / "phase3n-c-repair-result.json"
        result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        result["result_sha256"] = sha_file(result_path)
        result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        print(json.dumps({"ok": True, "backup_dir": str(backup),
                          "changed": apply_doc.get("changed"),
                          "result": str(result_path)}, sort_keys=True))
        return 0
    except Exception as exc:
        result["ok"] = False
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
        result["finished_utc"] = utc_now()
        # If overlay apply already committed but later verification failed,
        # restore the overlay backup and the pre-repair helper bytes.
        if apply_doc and apply_doc.get("status") == "applied" and \
                apply_doc.get("backup_dir"):
            try:
                rb = run(["/usr/bin/python3.7", "-B",
                          "/usr/lib/sonicpad/phase3h_overlay_migration.py",
                          "rollback", "--root", "/", "--upper", str(upper),
                          "--backup-dir", apply_doc["backup_dir"]], timeout=300)
                result["overlay_rollback"] = {"rc": rb["rc"],
                                               "json": json_stdout(rb),
                                               "stderr": rb["stderr"][-2000:]}
            except Exception as rexc:
                result["overlay_rollback_error"] = "%s: %s" % (
                    type(rexc).__name__, rexc)
        if backup:
            for item in installed_aux:
                try:
                    old = backup / "files/usr/lib/sonicpad" / item["name"]
                    data = old.read_bytes()
                    atomic_write(Path("/usr/lib/sonicpad") / item["name"],
                                 data, int(item["old_mode"], 8))
                    result.setdefault("aux_restored", []).append(item["name"])
                except Exception as rexc:
                    result.setdefault("aux_restore_errors", []).append(
                        "%s: %s" % (item["name"], rexc))
            try:
                result["prewrite"] = read_json(backup / "prewrite.json")
            except Exception:
                pass
        try:
            result_path = state_dir / "phase3n-c-repair-result.json"
            result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
        except Exception:
            pass
        print(json.dumps({"ok": False, "error": result["error"],
                          "backup_dir": str(backup) if backup else None},
                         sort_keys=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
