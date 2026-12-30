#!/usr/bin/env python3
"""Version-aware migration of firmware-managed files in the persistent overlay.

The SonicPad keeps one ext4 overlay (``/overlay/upper`` on rootfs_data) shared
by both A/B slots.  Early RC4/RC5/RC6 hotfixes copied patched system files into
that overlay.  A newer read-only rootfs is hidden behind those copies, so the
device can boot new lower files while still running old init scripts.

This module is both:

* a build-time manifest/payload writer (``write_manifest``), called on the
  installable rootfs after every patch and verified before SquashFS creation;
* a Python 3.7-compatible on-device migrator, launched from the new lower
  ``/etc/init.d/sonicpad-runtime`` before any old overlay shell code runs.

Updates are written through the *merged* overlay path with temp-file +
fsync + atomic replace.  This is the same copy-up mechanism used by the
validated physical hotfixes.  It never unlinks files behind a mounted
overlayfs and never creates whiteouts.  Only manifest-listed firmware paths
are touched; printer configs, G-code, logs and databases under /mnt/UDISK are
never migration targets.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time

SCHEMA = "sonicpad-overlay-managed/1"
LEDGER_SCHEMA = "sonicpad-overlay-migration-ledger/1"
BACKUP_SCHEMA = "sonicpad-overlay-migration-backup/1"
LEDGER_NAME = "overlay-migration.json"
MANIFEST_REL = "usr/lib/sonicpad/overlay-managed/current/manifest.json"
PAYLOAD_REL = "usr/lib/sonicpad/overlay-managed/current"
LEGACY_DIR_REL = "usr/lib/sonicpad/legacy-a-init"

# Every firmware-owned path that was ever written into the shared overlay by
# RC4/RC5/RC6 helpers, or that the RC7 boot path may manage in future.
MANAGED = (
    "etc/init.d/sonicpad-builder",
    "etc/init.d/sonicpad-health",
    "etc/init.d/sonicpad-routing-proxy",
    "etc/init.d/klipper_service",
    "etc/init.d/klipper_service.2",
    "etc/init.d/klipper_service.3",
    "etc/init.d/klipper_service.4",
    "etc/init.d/moonraker_service",
    "etc/init.d/moonraker_service.2",
    "etc/init.d/moonraker_service.3",
    "etc/init.d/moonraker_service.4",
    "usr/lib/sonicpad/health_supervisor.py",
    "usr/lib/sonicpad/phase3f_qt_bridge_compat.py",
    "usr/lib/sonicpad/mcu_builder.service_compat.py",
    "usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py",
    "usr/lib/sonicpad/runtime_boot.sh",
    "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js",
    "usr/share/klipper-brain/printer_config/config/cx_printer.cfg",
)

# Klipper/Moonraker init scripts are sourced on both slots.  The RC4 slot-A
# compatibility guard must be retained so a slot without /etc/sonicpad-release
# still executes the original legacy init script stored in the overlay.
GUARDED = (
    "etc/init.d/klipper_service",
    "etc/init.d/klipper_service.2",
    "etc/init.d/klipper_service.3",
    "etc/init.d/klipper_service.4",
    "etc/init.d/moonraker_service",
    "etc/init.d/moonraker_service.2",
    "etc/init.d/moonraker_service.3",
    "etc/init.d/moonraker_service.4",
)

# Exact hashes observed in the real RC4/RC6 persistent overlay on spad-d399
# (see tmp/rc6_physical/04_deployed_hotfixes.json and 10_integrity_logs.json).
# Unknown upper copies are deliberately preserved and reported as conflicts.
KNOWN_SHADOWS = {
    "etc/init.d/sonicpad-builder": [
        "480068e6e912dd2070e892632003cfe603ca5a6fcb085fdd76164e2082294823",
    ],
    "etc/init.d/sonicpad-health": [
        "a4ae1ec61735d803e7a659e8f0d3c2a9a9383efb33a7deb7248510d7e4c0b2ac",
    ],
    "etc/init.d/sonicpad-routing-proxy": [
        "11712d31a0874617add20dae63c15db224c8c6dbf2ef52ddf9e3efd161e5943d",
        "e3dcc7175ee5476ac9c4502031ce4101ef0930ab6d7fb3e484d33e79902796c2",
        "1383dc4ce6f6cfed2d21bb8856059d6c4517203812eddbd84ab3426f6586765c",
    ],
    "etc/init.d/klipper_service": [
        "8bdccab9f17b2f36dbc0107d97858eadcd203e672bc280cc0467ef95bea71f38",
        "a3143f58f8d57f90b675b74aa8dbef6107a40bdb1e881a3b896e70ab09428b56",
    ],
    "etc/init.d/klipper_service.2": [
        "6733cbbfef563ad111c3f74f8fa3a6e25ceeb99d418b8d02fc0d275f72ef9812",
        "51062e0cd41649cecf4fc7b0781cbd44cb7aebdf484e6cf06f3df78a73ae729c",
    ],
    "etc/init.d/klipper_service.3": [
        "f706462027a0a5a1d34a04c0229c8a1868176ebe891ddf0c6d562a393240c7cf",
        "1050c5bb613b4ec7d5882d8397a8601ff321d188a1e4f950776f1c115439aeaf",
    ],
    "etc/init.d/klipper_service.4": [
        "da603d2343c9f697266dfe6e74dd6ddb0bfde7db7269648d17c42b16bb970e83",
        "a292619116e5edd7e1e77dc3bbeab81f6aac3924dca1680150c631261c1577e6",
    ],
    "etc/init.d/moonraker_service": [
        "9407e810a29abd496025ce78b8500d4d59d4e0c5374e31e9542aa3c3e73097b6",
        "3a9a9c8adaeef5004e5e204766abff160bbb7eeb38ddf6c059fe72ffdd34af4f",
        "16d5be44920cc09f0e8a28ce6f48493f5ad4e01132a3e3022a91ae3ca62c5e91",
    ],
    "etc/init.d/moonraker_service.2": [
        "5050edf9e9ebf3f112e52a624c47bf5c180f687c675881d9cc13cb633e28b49e",
        "65d8e0b58b846d89ca81e6f98070ee97478b4552ca824c4872631780e75ffa1b",
        "6017e28d26529018e308af6123eb5f9a8a42772f2f78944f21d707f4558baccc",
    ],
    "etc/init.d/moonraker_service.3": [
        "01539ca1358f271f21f4112ea3105668f053a67e6ca8a032b086196e3195142c",
        "f9f74b5bd92383885728371c8de00db81abebcb2d92500463404ebce91b53412",
        "1d43c4a3bc5204e59c173384b320aba596e116371b7bf9f6f94bcba2e32d1a24",
    ],
    "etc/init.d/moonraker_service.4": [
        "ae4cc27549aada4b8f7188091520210bee5484b410db7a94d5ca5a8e99ef8602",
        "63bafecd1eb29f1ddc061d739a1568d25422cb6560d41a222611fee9e3dd39a3",
        "e954db61a41b32273517b2da2a4f5373253a8989f689374b27a983e98c9e1569",
    ],
    "usr/lib/sonicpad/health_supervisor.py": [
        "70491d9303355858467c6bf1e9d52d2c72b06ddd0a8480439d1da1defb60cabc",
        # Phase 3J live BootGuide compatibility hotfix (health_supervisor).
        "e9f718c757043cf45c661facb2f1498e8b3a577c53884e9dc74a8c39c93d2bfb",
    ],
    "usr/lib/sonicpad/phase3f_qt_bridge_compat.py": [
        "1538e6a1a90d4279de93c2b4b818304bb7d05b2cfc5ab22ff961bcc36b34c69d",
    ],
    "usr/lib/sonicpad/mcu_builder.service_compat.py": [
        "10acd466ed7cae0aef278f4374730a3b3ef1d1dae68474da775d147871bb704f",
    ],
    "usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py": [
        "b73ca7c0d702f461b7c73cbd56a222c13de45053d4ff5ab80524cf260982e1d8",
    ],
    "usr/lib/sonicpad/runtime_boot.sh": [
        "bd5bfd6929ddeadec22f4533c302ade5afc51098ccfd5ac95184fb726c48b35e",
        # Packaged RC7 desired runtime_boot.sh (transactional activation block).
        "3388f195e5d53df172047ef0d37decaa0e948d7305e0748f19ffd2aa7ae607df",
        # Phase 3J live BootGuide compatibility hotfix (runtime_boot.sh).
        "be15e34c0d619917292771193175a1fb0c127809bcd7be07d1d272cc03a95636",
    ],
    "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js": [
        "5ccfcdd5af3ce6555236df102ebd519879441319d5a98d018b198880b2208016",
    ],
    "usr/share/klipper-brain/printer_config/config/cx_printer.cfg": [
        "7814e00eac6cd4e03993a0503cff79d5b3bb5073b0dc149877b6633f84440d1d",
    ],
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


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


def safe_rel(rel):
    require(isinstance(rel, str) and rel and "\x00" not in rel and
            not rel.startswith("/") and "\\" not in rel, "unsafe managed path: %r" % (rel,))
    parts = rel.split("/")
    require(all(p not in ("", ".", "..") for p in parts), "unsafe managed path: %r" % (rel,))
    return rel


def fsync_dir(path):
    fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(path))
        fsync_dir(path.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_write(path, data, mode):
    """Atomically replace a path in the merged filesystem (copy-up on overlay)."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".sonicpad-overlay-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
        fsync_dir(path.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def guard_prefix(name, legacy_dir=None, release_marker="/etc/sonicpad-release"):
    """Return the validated RC4 slot-A guard for one legacy init basename.

    ``name`` must be the legacy script basename (for example
    ``klipper_service``), never a rootfs-relative path: nested
    ``legacy-a-init/etc/init.d/...`` targets do not exist on the device.
    """
    from phase3f_rc4_slot_a_compat import guard_for
    return guard_for(name, legacy_dir=(legacy_dir or ("/" + LEGACY_DIR_REL)),
                     release_marker=release_marker).encode("utf-8")


def validate_managed_payload(rel, data, legacy_dir=None,
                             release_marker="/etc/sonicpad-release"):
    """Validate a desired managed payload before it can be installed."""
    require(isinstance(data, bytes) and data, "managed payload empty: " + rel)
    if rel.startswith("etc/init.d/"):
        require(data.startswith(b"#!/bin/sh"),
                "managed init payload must keep shebang at byte zero: " + rel)
    if rel in GUARDED:
        name = rel.rsplit("/", 1)[-1]
        legacy_root = (legacy_dir or ("/" + LEGACY_DIR_REL)).rstrip("/")
        require(b"exec " + legacy_root.encode("utf-8") + b"/" +
                name.encode("ascii") +
                b' "${action:-start}" "$@"' in data,
                "slot-A legacy exec target missing or wrong basename: " + rel)
        require(b"/legacy-a-init/etc/init.d/" not in data,
                "slot-A legacy exec target is incorrectly nested: " + rel)
    return True


def guarded_payload(rel, lower, legacy_dir=None,
                    release_marker="/etc/sonicpad-release"):
    """Build an executable guarded init payload with the shebang at byte 0.

    RC7's first generator accidentally prepended the guard before the shebang
    and passed the rootfs-relative path into the legacy target.  Keep this
    helper as the single place that inserts the guard after the shebang so
    the generated file can be executed directly by the kernel/native init.
    """
    require(rel in GUARDED, "not a guarded init script: " + rel)
    require(isinstance(lower, bytes) and lower.startswith(b"#!/bin/sh"),
            "guarded init lower script lacks shebang: " + rel)
    newline = lower.find(b"\n")
    require(newline > 0, "guarded init lower script has no first-line newline: " + rel)
    name = rel.rsplit("/", 1)[-1]
    guard = guard_prefix(name, legacy_dir=legacy_dir,
                         release_marker=release_marker)
    desired = lower[:newline + 1] + guard + lower[newline + 1:]
    validate_managed_payload(rel, desired, legacy_dir=legacy_dir,
                             release_marker=release_marker)
    return desired


def write_manifest(tree, release_version, rootfs_version, runtime_version=None):
    """Write canonical managed payloads and manifest into the installable tree."""
    tree = Path(tree)
    require(MANIFEST_REL not in MANAGED, "manifest must not be self-managed")
    payload_root = tree / PAYLOAD_REL
    records = {}
    for rel in MANAGED:
        path = tree / rel
        require(path.is_file() and not path.is_symlink(),
                "managed RC7 file missing: " + rel)
        lower = path.read_bytes()
        mode = stat.S_IMODE(path.stat().st_mode)
        guarded = rel in GUARDED
        desired = guarded_payload(rel, lower) if guarded else lower
        validate_managed_payload(rel, desired)
        # Only write payload bytes when a guarded variant is required.  Writing
        # identical lower copies is harmless and keeps the layout uniform.
        dest = payload_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(desired)
        os.chmod(str(dest), mode)
        known = list(dict.fromkeys(KNOWN_SHADOWS.get(rel, [])))
        if sha_bytes(desired) not in known:
            known.append(sha_bytes(desired))
        records[rel] = {
            "canonical_bytes": len(lower),
            "canonical_sha256": sha_bytes(lower),
            "desired_bytes": len(desired),
            "desired_sha256": sha_bytes(desired),
            "mode": "%04o" % mode,
            "guarded_slot_a": guarded,
            "known_shadow_sha256": known,
        }
    manifest = {
        "schema": SCHEMA,
        "created_utc": utc_now(),
        "release_version": release_version,
        "rootfs_version": rootfs_version,
        "runtime_version": runtime_version or release_version,
        "payload_dir": PAYLOAD_REL,
        "files": records,
    }
    path = tree / MANIFEST_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "schema": SCHEMA,
        "manifest_path": "/" + MANIFEST_REL,
        "manifest_bytes": path.stat().st_size,
        "manifest_sha256": sha_file(path),
        "managed_files": len(records),
        "guarded_slot_a_files": sorted(GUARDED),
        "payload_dir": "/" + PAYLOAD_REL,
        "rootfs_version": rootfs_version,
        "runtime_version": manifest["runtime_version"],
    }


def load_manifest(path):
    path = Path(path)
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    require(data.get("schema") == SCHEMA, "unsupported overlay manifest schema")
    require(isinstance(data.get("files"), dict) and
            set(data["files"]) == set(MANAGED), "overlay manifest managed set differs")
    return data, sha_bytes(raw)


def verify(root, manifest_path, upper="/overlay/upper"):
    root = Path(root)
    upper = Path(upper)
    manifest, digest = load_manifest(manifest_path)
    rows = []
    for rel in MANAGED:
        rec = manifest["files"][rel]
        merged = root / rel
        up = upper / rel
        upper_exists = os.path.lexists(str(up))
        if upper_exists:
            expected = rec["desired_sha256"]
            expected_bytes = rec["desired_bytes"]
        else:
            expected = rec["canonical_sha256"]
            expected_bytes = rec["canonical_bytes"]
        try:
            ok = (merged.is_file() and not merged.is_symlink() and
                  merged.stat().st_size == expected_bytes and
                  sha_file(merged) == expected)
            if ok and rel.startswith("etc/init.d/") and upper_exists:
                validate_managed_payload(rel, merged.read_bytes())
            reason = None if ok else "effective merged file differs from manifest"
        except ValueError as exc:
            ok, reason = False, str(exc)
        except OSError as exc:
            ok, reason = False, str(exc)
        rows.append({"rel": rel, "ok": ok, "upper_present": upper_exists,
                     "reason": reason})
    return {"ok": all(r["ok"] for r in rows), "manifest_sha256": digest,
            "rootfs_version": manifest.get("rootfs_version"), "files": rows}


def _restore_entries(root, entries, backup_files):
    restored = []
    for entry in entries:
        rel = safe_rel(entry["rel"])
        backup = Path(backup_files) / rel
        require(backup.is_file() and not backup.is_symlink(),
                "missing overlay rollback backup: " + rel)
        data = backup.read_bytes()
        require(sha_bytes(data) == entry["old_sha256"],
                "overlay rollback backup hash mismatch: " + rel)
        atomic_write(Path(root) / rel, data, int(entry["old_mode"], 8))
        require(sha_file(Path(root) / rel) == entry["old_sha256"],
                "overlay rollback verification failed: " + rel)
        restored.append(rel)
    return restored


def apply(root="/", upper="/overlay/upper", manifest_path=None, payload_dir=None,
          state_dir="/mnt/UDISK/sonicpad/state", backup_root=None):
    """Reconcile managed overlay files transactionally. No deletion/whiteouts."""
    root = Path(root)
    upper = Path(upper)
    require(root.is_dir(), "root missing")
    require(upper.is_dir() and not upper.is_symlink(), "overlay upper missing or linked")
    manifest_path = Path(manifest_path or (root / MANIFEST_REL))
    payload_dir = Path(payload_dir or (root / PAYLOAD_REL))
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    manifest, manifest_sha = load_manifest(manifest_path)
    ledger_path = state_dir / LEDGER_NAME
    if ledger_path.is_file():
        ledger = json.loads(ledger_path.read_text("utf-8"))
        require(isinstance(ledger, dict), "invalid overlay ledger")
        if ledger.get("status") == "in_progress":
            backup_dir = Path(ledger["backup_dir"])
            bm = json.loads((backup_dir / "manifest.json").read_text("utf-8"))
            _restore_entries(root, bm.get("updated", []), backup_dir / "files")
            ledger["status"] = "rolled_back"
            ledger["recovered_utc"] = utc_now()
            ledger["reason"] = "recovered interrupted transaction before retry"
            write_json(ledger_path, ledger)
        elif ledger.get("status") == "applied" and ledger.get("manifest_sha256") == manifest_sha:
            check = verify(root, manifest_path, upper)
            if check["ok"]:
                return {"ok": True, "status": "already-applied",
                        "manifest_sha256": manifest_sha, "backup_dir": ledger.get("backup_dir"),
                        "rootfs_version": manifest.get("rootfs_version"),
                        "runtime_version": manifest.get("runtime_version")}
            raise ValueError("overlay ledger says applied but effective files fail verification")

    entries = []
    conflicts = []
    updates = []
    for rel in MANAGED:
        rec = manifest["files"][rel]
        up = upper / rel
        merged = root / rel
        entry = {"rel": rel, "action": None, "old_sha256": None, "old_mode": None,
                 "desired_sha256": rec["desired_sha256"],
                 "canonical_sha256": rec["canonical_sha256"]}
        if not os.path.lexists(str(up)):
            try:
                require(merged.is_file() and not merged.is_symlink() and
                        sha_file(merged) == rec["canonical_sha256"],
                        "lower canonical file mismatch")
                entry["action"] = "lower-canonical"
            except Exception as exc:
                conflicts.append({"rel": rel, "reason": "no upper copy; " + str(exc)})
                entries.append(entry)
                continue
            entries.append(entry)
            continue
        if up.is_symlink() or not up.is_file():
            conflicts.append({"rel": rel, "reason": "unexpected upper type"})
            entries.append(entry)
            continue
        old_data = up.read_bytes()
        old_sha = sha_bytes(old_data)
        old_mode = stat.S_IMODE(up.stat().st_mode)
        entry["old_sha256"] = old_sha
        entry["old_mode"] = "%04o" % old_mode
        if old_sha == rec["desired_sha256"]:
            try:
                require(merged.is_file() and not merged.is_symlink() and
                        sha_file(merged) == old_sha,
                        "merged file differs from upper copy")
                entry["action"] = "already-current"
            except Exception as exc:
                conflicts.append({"rel": rel, "reason": str(exc)})
            entries.append(entry)
            continue
        if old_sha not in rec.get("known_shadow_sha256", []):
            conflicts.append({"rel": rel, "reason": "unknown upper hash preserved: " + old_sha})
            entries.append(entry)
            continue
        if rel in GUARDED:
            legacy = upper / LEGACY_DIR_REL / rel.rsplit("/", 1)[1]
            if not legacy.is_file() or legacy.is_symlink():
                conflicts.append({"rel": rel, "reason": "guarded wrapper lacks legacy-A payload"})
                entries.append(entry)
                continue
        try:
            payload_path = payload_dir / rel
            desired = payload_path.read_bytes()
            require(sha_bytes(desired) == rec["desired_sha256"] and
                    len(desired) == rec["desired_bytes"],
                    "managed payload hash mismatch")
            require(merged.is_file() and sha_file(merged) == old_sha,
                    "merged file differs from its upper copy")
        except Exception as exc:
            conflicts.append({"rel": rel, "reason": str(exc)})
            entries.append(entry)
            continue
        entry["action"] = "replace"
        entries.append(entry)
        updates.append({"entry": entry, "old_data": old_data,
                        "old_mode": old_mode, "desired": desired,
                        "desired_mode": int(rec["mode"], 8)})
    if conflicts:
        result = {"ok": False, "status": "conflict",
                  "manifest_sha256": manifest_sha,
                  "rootfs_version": manifest.get("rootfs_version"),
                  "conflicts": conflicts, "files": entries}
        write_json(state_dir / "overlay-migration-conflict.json", result)
        raise ValueError("overlay migration conflicts: " + json.dumps(conflicts, sort_keys=True))

    base_backup = state_dir.parent / "overlay-backups"
    if updates:
        if backup_root is None:
            base_backup.mkdir(parents=True, exist_ok=True)
            backup_dir = base_backup / ("%s-%s-%d" % (
                manifest.get("rootfs_version", "rootfs"),
                time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid()))
            backup_dir.mkdir(parents=False, exist_ok=False)
        else:
            backup_dir = Path(backup_root)
            backup_dir.mkdir(parents=False, exist_ok=False)
        backup_files = backup_dir / "files"
        backup_files.mkdir()
        for u in updates:
            rel = u["entry"]["rel"]
            dest = backup_files / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(u["old_data"])
            os.chmod(str(dest), u["old_mode"])
            require(sha_file(dest) == u["entry"]["old_sha256"],
                    "overlay backup verification failed: " + rel)
        bm = {"schema": BACKUP_SCHEMA, "created_utc": utc_now(),
              "manifest_sha256": manifest_sha,
              "rootfs_version": manifest.get("rootfs_version"),
              "runtime_version": manifest.get("runtime_version"),
              "status": "prepared",
              "updated": [u["entry"] for u in updates]}
        write_json(backup_dir / "manifest.json", bm)
    else:
        backup_dir = None
        backup_files = None
    ledger = {"schema": LEDGER_SCHEMA, "status": "in_progress",
              "started_utc": utc_now(), "manifest_sha256": manifest_sha,
              "rootfs_version": manifest.get("rootfs_version"),
              "runtime_version": manifest.get("runtime_version"),
              "backup_dir": str(backup_dir) if backup_dir else None,
              "files": entries, "changed": len(updates)}
    write_json(ledger_path, ledger)
    try:
        for u in updates:
            rel = u["entry"]["rel"]
            atomic_write(root / rel, u["desired"], u["desired_mode"])
            require(sha_file(root / rel) == u["entry"]["desired_sha256"],
                    "managed overlay update verification failed: " + rel)
        final_check = verify(root, manifest_path, upper)
        require(final_check["ok"], "effective managed files failed post-apply verification")
        ledger["status"] = "applied"
        ledger["completed_utc"] = utc_now()
        ledger["verification"] = final_check
        write_json(ledger_path, ledger)
        if backup_dir:
            bm = json.loads((backup_dir / "manifest.json").read_text("utf-8"))
            bm["status"] = "committed"
            bm["completed_utc"] = utc_now()
            write_json(backup_dir / "manifest.json", bm)
    except BaseException as exc:
        restored = []
        restore_error = None
        try:
            if updates:
                restored = _restore_entries(root, [u["entry"] for u in updates], backup_files)
        except Exception as rexc:
            restore_error = "%s: %s" % (type(rexc).__name__, rexc)
        ledger["status"] = "rolled_back"
        ledger["rolled_back_utc"] = utc_now()
        ledger["reason"] = "%s: %s" % (type(exc).__name__, exc)
        ledger["restored"] = restored
        ledger["restore_error"] = restore_error
        write_json(ledger_path, ledger)
        if backup_dir:
            try:
                bm = json.loads((backup_dir / "manifest.json").read_text("utf-8"))
                bm["status"] = "rolled_back" if restore_error is None else "rollback_failed"
                bm["rolled_back_utc"] = utc_now()
                bm["reason"] = ledger["reason"]
                write_json(backup_dir / "manifest.json", bm)
            except Exception:
                pass
        if restore_error:
            raise ValueError("overlay migration failed (%s) and rollback failed: %s" %
                             (ledger["reason"], restore_error))
        raise
    return {"ok": True, "status": "applied" if updates else "verified-no-changes",
            "changed": len(updates), "manifest_sha256": manifest_sha,
            "rootfs_version": manifest.get("rootfs_version"),
            "runtime_version": manifest.get("runtime_version"),
            "backup_dir": str(backup_dir) if backup_dir else None,
            "files": [{k: e[k] for k in ("rel", "action", "old_sha256", "desired_sha256")}
                      for e in entries]}


def rollback(root, backup_dir):
    """Manually restore the exact upper files captured by one committed backup."""
    root = Path(root)
    backup_dir = Path(backup_dir)
    bm = json.loads((backup_dir / "manifest.json").read_text("utf-8"))
    require(bm.get("schema") == BACKUP_SCHEMA, "invalid overlay backup manifest")
    restored = _restore_entries(root, bm.get("updated", []), backup_dir / "files")
    bm["status"] = "manually_rolled_back"
    bm["rolled_back_utc"] = utc_now()
    write_json(backup_dir / "manifest.json", bm)
    return {"ok": True, "restored": restored, "backup_dir": str(backup_dir)}


def status(state_dir="/mnt/UDISK/sonicpad/state"):
    path = Path(state_dir) / LEDGER_NAME
    if not path.is_file():
        return {"ok": True, "status": "not-run"}
    doc = json.loads(path.read_text("utf-8"))
    return {"ok": doc.get("status") in ("applied", "rolled_back"),
            "ledger_path": str(path), "ledger": doc}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("apply", "verify", "status", "rollback"))
    ap.add_argument("--root", default="/")
    ap.add_argument("--upper", default="/overlay/upper")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--payload-dir", default=None)
    ap.add_argument("--state-dir", default="/mnt/UDISK/sonicpad/state")
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--backup-dir", default=None)
    args = ap.parse_args(argv)
    try:
        root = Path(args.root)
        manifest = args.manifest or str(root / MANIFEST_REL)
        if args.action == "apply":
            result = apply(str(root), args.upper, manifest, args.payload_dir,
                           args.state_dir, args.backup_root)
        elif args.action == "verify":
            result = verify(str(root), manifest, args.upper)
        elif args.action == "status":
            result = status(args.state_dir)
        else:
            require(args.backup_dir, "--backup-dir is required for rollback")
            result = rollback(str(root), args.backup_dir)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)},
                         sort_keys=True), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", False) else 1


if __name__ == "__main__":
    sys.exit(main())
