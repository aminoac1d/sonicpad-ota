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
        # RC8 generated rootfs / repaired-live health supervisor.
        "ea36cff579987381943bb75361101c02c2b384d4c43cb646e9c17f72ee050c15",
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
        # RC8 generated rootfs / repaired-live runtime_boot.sh.
        "5b5f081f5a02bfd2ddb45acb6b87d0549ce4fd5726120125b006c044d146f706",
    ],
    "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js": [
        "5ccfcdd5af3ce6555236df102ebd519879441319d5a98d018b198880b2208016",
    ],
    "usr/share/klipper-brain/printer_config/config/cx_printer.cfg": [
        "7814e00eac6cd4e03993a0503cff79d5b3bb5073b0dc149877b6633f84440d1d",
    ],
}

# RC9 desired payload hashes observed after the owner's USB installation.
# RC10 must be able to replace those generated upper files without treating
# them as unknown user content.  Keep these additive so historical RC7/RC8
# shadow acceptance remains unchanged.
RC9_SHADOWS = {
    "etc/init.d/klipper_service": [
        "718c1abf28b56f8b7b8db77015371bed91c533d4c6d975512bfc55d7c66ab673"],
    "etc/init.d/klipper_service.2": [
        "4bce1b558a254975bd5fc9e0612814dd649ffa36cc463b73d5b4ef817c2ac0a7"],
    "etc/init.d/klipper_service.3": [
        "c1ad6097e5303456ca9dc7a21f471d8d72dc4c6b5148ccfb0cf2fee188134879"],
    "etc/init.d/klipper_service.4": [
        "ec962c33d89a54aa21bcac5da4cbd552f5da18a1e44611fd96d90fff556d0f78"],
    "etc/init.d/moonraker_service": [
        "88b7e8ff27607046cc3f975fcb7c62359484e209139d91b430abc74f1d8fdb9e"],
    "etc/init.d/moonraker_service.2": [
        "f036030ce4799ab07c8116cda28434fa09d0ab6e0f2768226927761f28d583f8"],
    "etc/init.d/moonraker_service.3": [
        "264ab47c459f1b93fb288d5cf1a8cba4bfa6568c9b59361a60f822fb681fb923"],
    "etc/init.d/moonraker_service.4": [
        "894a8623cef05ad1cf7973490eae47dad0e31b97f3dcc4e6be9a85efd8ac2279"],
    "etc/init.d/sonicpad-builder": [
        "480068e6e912dd2070e892632003cfe603ca5a6fcb085fdd76164e2082294823"],
    "etc/init.d/sonicpad-health": [
        "a4ae1ec61735d803e7a659e8f0d3c2a9a9383efb33a7deb7248510d7e4c0b2ac"],
    "etc/init.d/sonicpad-routing-proxy": [
        "1383dc4ce6f6cfed2d21bb8856059d6c4517203812eddbd84ab3426f6586765c"],
    "usr/lib/sonicpad/health_supervisor.py": [
        "5dbf156c34a4513e78edfa4d6051c559b62a29c416cb0abf56936e563e7ce31c"],
    "usr/lib/sonicpad/mcu_builder.service_compat.py": [
        "10acd466ed7cae0aef278f4374730a3b3ef1d1dae68474da775d147871bb704f"],
    "usr/lib/sonicpad/phase3f_qt_bridge_compat.py": [
        "01f2075b43eb99d6d37abd689e8ad55e92de87010cde5805ba93b16e35ffba70"],
    "usr/lib/sonicpad/phase3g_virtual_sdcard_fix.py": [
        "b73ca7c0d702f461b7c73cbd56a222c13de45053d4ff5ab80524cf260982e1d8"],
    "usr/lib/sonicpad/runtime_boot.sh": [
        "5639d49131283296df7e5fa986fb23ddc212f1a18cbbeeba7aa313dee98d5a86"],
    "usr/share/fluidd-pad/js/chunk-26ea2ad3.1462fec7.js": [
        "5ccfcdd5af3ce6555236df102ebd519879441319d5a98d018b198880b2208016"],
    "usr/share/klipper-brain/printer_config/config/cx_printer.cfg": [
        "7814e00eac6cd4e03993a0503cff79d5b3bb5073b0dc149877b6633f84440d1d"],
}
for _rel, _values in RC9_SHADOWS.items():
    KNOWN_SHADOWS[_rel] = list(dict.fromkeys(
        list(KNOWN_SHADOWS.get(_rel, [])) + _values))

# Firmware-owned helper files that were copied into the shared upper layer by
# earlier hotfixes but are not part of the 18-file managed activation set.
# The RC8 lower rootfs contains the authoritative copies; the old upper copies
# must be reconciled in the same transaction as the managed files or Klipper /
# Moonraker keep importing stale compatibility code.
HELPER_PATHS = (
    "usr/lib/sonicpad/phase3k_multiprinter.py",
    "usr/lib/sonicpad/moonraker_compat/sitecustomize.py",
)

KNOWN_HELPER_SHADOWS = {
    "usr/lib/sonicpad/phase3k_multiprinter.py": [
        "6594ac9a6b67fdf8f8e626fcc14583e5a30312e8fefaa785ee65dc1fed69cdc0",
    ],
    "usr/lib/sonicpad/moonraker_compat/sitecustomize.py": [
        "123304d83f1f2425ea9526119eb4137d8d28b56d4d1b0fa1391904a7ebef1c87",
    ],
}
RC9_HELPER_SHADOWS = {
    "usr/lib/sonicpad/phase3k_multiprinter.py": [
        "1ecb4424591cf43eb726e28478de649dd82ded0e1b53fb40418bb5fce08c61aa"],
    "usr/lib/sonicpad/moonraker_compat/sitecustomize.py": [
        "0ee6a320a19279333239a8debb26e6b4fd060fdc2ffe830923b3a6c758fe2239"],
}
for _rel, _values in RC9_HELPER_SHADOWS.items():
    KNOWN_HELPER_SHADOWS[_rel] = list(dict.fromkeys(
        list(KNOWN_HELPER_SHADOWS.get(_rel, [])) + _values))

# Known old overlay-managed bootstrap manifests observed on physical devices.
# A coherent previous manifest is also accepted when its own desired hashes
# match every upper payload copy; malformed, unknown or incoherent bootstrap
# content still fails closed.
KNOWN_BOOTSTRAP_MANIFEST_SHADOWS = {
    "9d16545745cb818d7bb41ec0a4fe83224a7ccc51f27a4b395ff153c346f40798":
        "RC7/Phase3J live overlay manifest",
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


def validate_guarded_canonical(rel, canonical, desired):
    """Validate a guarded payload without importing build-only helpers.

    The on-device migrator must be self-contained; the build helper
    ``phase3f_rc4_slot_a_compat`` is not present in every installed rootfs.
    """
    require(rel in GUARDED, "not a guarded init script: " + rel)
    require(canonical.startswith(b"#!/bin/sh") and desired.startswith(b"#!/bin/sh"),
            "guarded init payload lacks shebang: " + rel)
    c_nl = canonical.find(b"\n")
    d_nl = desired.find(b"\n")
    require(c_nl > 0 and d_nl > 0, "guarded init payload has no newline: " + rel)
    begin = b"# begin RC4 slot-A compatibility\n"
    end = b"# end RC4 slot-A compatibility\n"
    require(desired.startswith(canonical[:c_nl + 1] + begin),
            "guarded init payload first line or guard prefix mismatch: " + rel)
    end_at = desired.find(end)
    require(end_at > 0, "guarded init payload guard end missing: " + rel)
    require(desired[end_at + len(end):] == canonical[c_nl + 1:],
            "guarded init payload body differs from canonical lower: " + rel)
    name = rel.rsplit("/", 1)[-1]
    legacy_root = "/" + LEGACY_DIR_REL
    require(b"exec " + legacy_root.encode("utf-8") + b"/" +
            name.encode("ascii") + b' "${action:-start}" "$@"' in
            desired[:end_at], "guarded init payload legacy exec target mismatch: " + rel)
    validate_managed_payload(rel, desired)
    return True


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
    auxiliary = {}
    for rel in HELPER_PATHS:
        path = tree / rel
        if not (path.is_file() and not path.is_symlink()):
            continue
        data = path.read_bytes()
        require(data, "auxiliary firmware helper empty: " + rel)
        known = list(dict.fromkeys(
            list(KNOWN_HELPER_SHADOWS.get(rel, [])) + [sha_bytes(data)]))
        auxiliary[rel] = {
            "canonical_bytes": len(data),
            "canonical_sha256": sha_bytes(data),
            "desired_bytes": len(data),
            "desired_sha256": sha_bytes(data),
            "mode": "%04o" % stat.S_IMODE(path.stat().st_mode),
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
        "auxiliary": auxiliary,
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
    require(data.get("payload_dir") == PAYLOAD_REL,
            "overlay manifest payload_dir differs from canonical payload root")
    aux = data.get("auxiliary")
    if aux is not None:
        require(isinstance(aux, dict) and set(aux) <= set(HELPER_PATHS),
                "overlay manifest auxiliary set differs")
        for rel, rec in aux.items():
            require(isinstance(rec, dict) and
                    isinstance(rec.get("desired_sha256"), str) and
                    isinstance(rec.get("known_shadow_sha256"), list),
                    "invalid auxiliary manifest record: " + rel)
    return data, sha_bytes(raw)


def _release_marker(root):
    path = Path(root) / "etc/sonicpad-release"
    marker = {}
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return marker
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            marker[key.strip()] = value.strip()
    return marker


def _mount_entry(path):
    target = os.path.realpath(str(path))
    try:
        with open("/proc/self/mounts", "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) < 4:
            continue
        mountpoint = fields[1].replace("\\040", " ").replace("\\011", "\t")
        if os.path.realpath(mountpoint) == target:
            return {"source": fields[0], "fstype": fields[2],
                    "options": fields[3].split(",")}
    return None


def resolve_lower(root, lower=None):
    """Resolve the immutable source rootfs and whether bootstrap is trusted."""
    root = Path(root).resolve()
    if lower is not None:
        lower = Path(lower).resolve()
        require(lower != root, "trusted lower rootfs must differ from merged root")
        require(lower.is_dir() and not lower.is_symlink(),
                "trusted lower rootfs missing or linked: " + str(lower))
        return lower, True
    if root == Path("/") and (root / "rom").is_dir():
        candidate = (root / "rom").resolve()
        require(candidate != root, "trusted lower rootfs is the merged root")
        return candidate, True
    return root, False


def load_trusted_lower(root, lower, expected_manifest_sha256=None):
    """Load and verify manifest, payload and helper closure from lower rootfs.

    The merged/upper manifest is deliberately never consulted here: an old
    upper manifest shadowing a new lower rootfs was the RC8 bootstrap defect.
    """
    root = Path(root).resolve()
    lower = Path(lower).resolve()
    require(lower.is_dir() and not lower.is_symlink(),
            "trusted lower rootfs missing or linked: " + str(lower))
    if root == Path("/"):
        require(lower == Path("/rom").resolve(),
                "live rootfs must source trusted lower /rom, got " + str(lower))
        mount = _mount_entry(lower)
        require(mount is not None and "ro" in mount["options"],
                "trusted lower /rom is not a read-only mount")
    manifest_path = lower / MANIFEST_REL
    require(manifest_path.is_file() and not manifest_path.is_symlink(),
            "trusted lower manifest missing or linked")
    manifest_bytes = manifest_path.read_bytes()
    digest = sha_bytes(manifest_bytes)
    if expected_manifest_sha256:
        require(digest == expected_manifest_sha256,
                "trusted lower manifest hash mismatch: " + digest)
    manifest, loaded_digest = load_manifest(manifest_path)
    require(loaded_digest == digest, "trusted lower manifest changed while reading")
    marker = _release_marker(lower)
    require(marker.get("rootfs") == manifest.get("rootfs_version"),
            "lower release marker rootfs %r != manifest rootfs_version %r" %
            (marker.get("rootfs"), manifest.get("rootfs_version")))
    if marker.get("runtime") is not None and manifest.get("runtime_version") is not None:
        require(marker.get("runtime") == manifest.get("runtime_version"),
                "lower release runtime marker != manifest runtime_version")
    payload_root = lower / PAYLOAD_REL
    for rel in MANAGED:
        rec = manifest["files"][rel]
        lower_file = lower / rel
        payload_file = payload_root / rel
        require(lower_file.is_file() and not lower_file.is_symlink() and
                payload_file.is_file() and not payload_file.is_symlink(),
                "trusted lower managed file missing or linked: " + rel)
        canonical = lower_file.read_bytes()
        desired = payload_file.read_bytes()
        require(len(canonical) == rec["canonical_bytes"] and
                sha_bytes(canonical) == rec["canonical_sha256"],
                "trusted lower canonical file differs from manifest: " + rel)
        require(len(desired) == rec["desired_bytes"] and
                sha_bytes(desired) == rec["desired_sha256"],
                "trusted lower payload differs from manifest: " + rel)
        validate_managed_payload(rel, desired)
        if rel in GUARDED:
            require(canonical.startswith(b"#!/bin/sh"),
                    "trusted lower guarded init lacks shebang: " + rel)
            validate_guarded_canonical(rel, canonical, desired)
    aux_manifest = manifest.get("auxiliary") or {}
    helpers = {}
    for rel in HELPER_PATHS:
        lower_file = lower / rel
        if not (lower_file.is_file() and not lower_file.is_symlink()):
            require(rel not in aux_manifest,
                    "manifest auxiliary lists missing lower helper: " + rel)
            continue
        data = lower_file.read_bytes()
        require(data, "trusted lower helper empty: " + rel)
        sha = sha_bytes(data)
        rec = aux_manifest.get(rel)
        if rec is not None:
            require(len(data) == rec.get("desired_bytes") and
                    sha == rec.get("desired_sha256"),
                    "trusted lower helper differs from manifest: " + rel)
            known = list(rec.get("known_shadow_sha256") or [])
        else:
            known = list(KNOWN_HELPER_SHADOWS.get(rel, []))
        if sha not in known:
            known.append(sha)
        helpers[rel] = {
            "rel": rel,
            "desired_sha256": sha,
            "desired_bytes": len(data),
            "desired_mode": stat.S_IMODE(lower_file.stat().st_mode),
            "known_shadow_sha256": list(dict.fromkeys(known)),
        }
    return {
        "root": root,
        "lower": lower,
        "manifest": manifest,
        "manifest_sha256": digest,
        "manifest_bytes": manifest_bytes,
        "manifest_mode": stat.S_IMODE(manifest_path.stat().st_mode),
        "payload_dir": payload_root,
        "helpers": helpers,
        "lower_marker": marker,
    }


def _validate_old_bootstrap(upper, source):
    """Validate an old upper manifest + payload closure or fail closed."""
    upper = Path(upper)
    manifest_path = upper / MANIFEST_REL
    if not os.path.lexists(str(manifest_path)):
        return None
    require(manifest_path.is_file() and not manifest_path.is_symlink(),
            "upper bootstrap manifest is not a regular file")
    old_bytes = manifest_path.read_bytes()
    old_sha = sha_bytes(old_bytes)
    if old_sha == source["manifest_sha256"]:
        return {"sha256": old_sha, "manifest": source["manifest"],
                "digest_matches_lower": True}
    old_manifest, _ = load_manifest(manifest_path)
    payload_root = upper / PAYLOAD_REL
    expected_payload_rels = set(MANAGED)
    manifest_payload_rel = MANIFEST_REL[len(PAYLOAD_REL) + 1:]
    expected_payload_rels.add(manifest_payload_rel)
    seen = set()
    if payload_root.is_dir():
        for base, dirs, files in os.walk(str(payload_root)):
            for name in files + [d for d in dirs
                                 if os.path.islink(os.path.join(base, d))]:
                p = Path(base) / name
                rel = str(p.relative_to(payload_root)).replace("\\", "/")
                require(rel in expected_payload_rels,
                        "unreviewed upper payload entry: " + rel)
                seen.add(rel)
    for rel in MANAGED:
        up = payload_root / rel
        if not os.path.lexists(str(up)):
            continue
        require(up.is_file() and not up.is_symlink(),
                "upper bootstrap payload is not a regular file: " + rel)
        got = sha_file(up)
        coherent = {old_manifest["files"][rel]["desired_sha256"],
                    source["manifest"]["files"][rel]["desired_sha256"]}
        require(got in coherent or
                got in source["manifest"]["files"][rel].get("known_shadow_sha256", []),
                "unreviewed upper bootstrap payload hash for %s: %s" % (rel, got))
    # Still require that the old manifest itself is a real prior firmware
    # manifest (known hash or schema/rootfs marker consistent with upper).
    require(old_sha in KNOWN_BOOTSTRAP_MANIFEST_SHADOWS or
            old_manifest.get("rootfs_version") != source["manifest"].get("rootfs_version"),
            "unreviewed upper bootstrap manifest")
    return {"sha256": old_sha, "manifest": old_manifest,
            "digest_matches_lower": False}


def _verify_effective(root, upper, manifest, source, helpers=None,
                      bootstrap=False, old_bootstrap=None):
    root = Path(root)
    upper = Path(upper)
    rows = []
    problems = []
    if bootstrap:
        merged_manifest = root / MANIFEST_REL
        up_manifest = upper / MANIFEST_REL
        try:
            ok = (merged_manifest.is_file() and not merged_manifest.is_symlink() and
                  sha_file(merged_manifest) == source["manifest_sha256"] and
                  (not os.path.lexists(str(up_manifest)) or
                   (up_manifest.is_file() and not up_manifest.is_symlink() and
                    sha_file(up_manifest) == source["manifest_sha256"])))
            reason = None if ok else "effective bootstrap manifest differs from trusted lower"
        except OSError as exc:
            ok, reason = False, str(exc)
        rows.append({"rel": MANIFEST_REL, "ok": ok, "kind": "bootstrap-manifest",
                     "upper_present": os.path.lexists(str(up_manifest)),
                     "reason": reason})
        for rel in MANAGED:
            up = upper / PAYLOAD_REL / rel
            merged = root / PAYLOAD_REL / rel
            want = source["manifest"]["files"][rel]["desired_sha256"]
            upper_exists = os.path.lexists(str(up))
            try:
                ok = (merged.is_file() and not merged.is_symlink() and
                      sha_file(merged) == want and
                      (not upper_exists or
                       (up.is_file() and not up.is_symlink() and
                        sha_file(up) == want)))
                reason = None if ok else "effective bootstrap payload differs from trusted lower"
            except OSError as exc:
                ok, reason = False, str(exc)
            rows.append({"rel": PAYLOAD_REL + "/" + rel, "ok": ok,
                         "kind": "bootstrap-payload",
                         "upper_present": upper_exists, "reason": reason})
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
            if ok and upper_exists and bootstrap:
                require(up.is_file() and not up.is_symlink() and
                        sha_file(up) == expected,
                        "upper copy differs from effective managed payload")
            reason = None if ok else "effective merged file differs from manifest"
        except (ValueError, OSError) as exc:
            ok, reason = False, str(exc)
        rows.append({"rel": rel, "ok": ok, "upper_present": upper_exists,
                     "kind": "managed", "reason": reason})
    if helpers:
        for rel, hrec in helpers.items():
            merged = root / rel
            up = upper / rel
            upper_exists = os.path.lexists(str(up))
            try:
                ok = (merged.is_file() and not merged.is_symlink() and
                      sha_file(merged) == hrec["desired_sha256"] and
                      (not upper_exists or
                       (up.is_file() and not up.is_symlink() and
                        sha_file(up) == hrec["desired_sha256"])))
                reason = None if ok else "effective helper differs from trusted lower"
            except OSError as exc:
                ok, reason = False, str(exc)
            rows.append({"rel": rel, "ok": ok, "upper_present": upper_exists,
                         "kind": "helper", "reason": reason})
    for row in rows:
        if not row["ok"]:
            problems.append("%s: %s" % (row["rel"], row["reason"]))
    return {"ok": not problems, "manifest_sha256": source["manifest_sha256"],
            "rootfs_version": manifest.get("rootfs_version"),
            "files": rows, "errors": problems,
            "bootstrap_verified": bool(bootstrap)}


def verify(root, manifest_path=None, upper="/overlay/upper", lower=None,
           expected_manifest_sha256=None):
    root = Path(root)
    upper = Path(upper)
    lower_path, trusted = resolve_lower(root, lower)
    if trusted:
        source = load_trusted_lower(root, lower_path, expected_manifest_sha256)
        old_bootstrap = _validate_old_bootstrap(upper, source)
        return _verify_effective(root, upper, source["manifest"], source,
                                 helpers=source["helpers"], bootstrap=True,
                                 old_bootstrap=old_bootstrap)
    manifest_path = Path(manifest_path or (root / MANIFEST_REL))
    manifest, digest = load_manifest(manifest_path)
    source = {"manifest": manifest, "manifest_sha256": digest,
              "manifest_bytes": manifest_path.read_bytes(),
              "manifest_mode": stat.S_IMODE(manifest_path.stat().st_mode),
              "payload_dir": root / PAYLOAD_REL, "helpers": {},
              "lower": root}
    # Legacy/direct-root callers still get helper verification when present.
    helpers = {}
    for rel in HELPER_PATHS:
        p = root / rel
        if p.is_file() and not p.is_symlink():
            data = p.read_bytes()
            helpers[rel] = {"rel": rel, "desired_sha256": sha_bytes(data),
                            "desired_bytes": len(data),
                            "desired_mode": stat.S_IMODE(p.stat().st_mode),
                            "known_shadow_sha256": [sha_bytes(data)]}
    return _verify_effective(root, upper, manifest, source, helpers=helpers,
                             bootstrap=False)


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


def _upper_payload_paths(upper):
    payload_root = Path(upper) / PAYLOAD_REL
    seen = set()
    if payload_root.is_dir() and not payload_root.is_symlink():
        for base, dirs, files in os.walk(str(payload_root)):
            entries = list(files)
            for d in dirs:
                if os.path.islink(os.path.join(base, d)):
                    entries.append(d)
            for name in entries:
                p = Path(base) / name
                rel = str(p.relative_to(payload_root)).replace("\\", "/")
                seen.add(rel)
    return seen


def apply(root="/", upper="/overlay/upper", manifest_path=None, payload_dir=None,
          state_dir="/mnt/UDISK/sonicpad/state", backup_root=None, lower=None,
          expected_manifest_sha256=None):
    """Reconcile overlay bootstrap, managed files and helpers transactionally.

    With a trusted lower rootfs the manifest and payload are read only from
    that immutable rootfs.  The previous upper bootstrap is backed up and
    atomically replaced; unknown upper content is never overwritten.
    """
    root = Path(root)
    upper = Path(upper)
    require(root.is_dir(), "root missing")
    require(upper.is_dir() and not upper.is_symlink(), "overlay upper missing or linked")
    lower_path, trusted = resolve_lower(root, lower)
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    if trusted:
        if manifest_path is not None:
            supplied = Path(manifest_path).resolve()
            require(supplied == (lower_path / MANIFEST_REL).resolve(),
                    "manifest must be sourced from the trusted lower rootfs")
        source = load_trusted_lower(root, lower_path, expected_manifest_sha256)
        manifest = source["manifest"]
        manifest_sha = source["manifest_sha256"]
        manifest_path = lower_path / MANIFEST_REL
        payload_dir = source["payload_dir"]
        old_bootstrap = _validate_old_bootstrap(upper, source)
    else:
        manifest_path = Path(manifest_path or (root / MANIFEST_REL))
        payload_dir = Path(payload_dir or (root / PAYLOAD_REL))
        manifest, manifest_sha = load_manifest(manifest_path)
        helpers = {}
        for rel in HELPER_PATHS:
            p = root / rel
            if p.is_file() and not p.is_symlink():
                data = p.read_bytes()
                helpers[rel] = {
                    "rel": rel, "desired_sha256": sha_bytes(data),
                    "desired_bytes": len(data),
                    "desired_mode": stat.S_IMODE(p.stat().st_mode),
                    "known_shadow_sha256": [sha_bytes(data)],
                }
        source = {"root": root, "lower": root, "manifest": manifest,
                  "manifest_sha256": manifest_sha,
                  "manifest_bytes": manifest_path.read_bytes(),
                  "manifest_mode": stat.S_IMODE(manifest_path.stat().st_mode),
                  "payload_dir": payload_dir, "helpers": helpers,
                  "lower_marker": _release_marker(root)}
        old_bootstrap = None
    ledger_path = state_dir / LEDGER_NAME
    if ledger_path.is_file():
        ledger = json.loads(ledger_path.read_text("utf-8"))
        require(isinstance(ledger, dict), "invalid overlay ledger")
        if ledger.get("status") == "in_progress":
            require(ledger.get("backup_dir"), "interrupted ledger lacks backup_dir")
            backup_dir = Path(ledger["backup_dir"])
            bm = json.loads((backup_dir / "manifest.json").read_text("utf-8"))
            require(bm.get("schema") == BACKUP_SCHEMA,
                    "invalid interrupted backup manifest")
            _restore_entries(root, bm.get("updated", []), backup_dir / "files")
            ledger["status"] = "rolled_back"
            ledger["recovered_utc"] = utc_now()
            ledger["reason"] = "recovered interrupted transaction before retry"
            write_json(ledger_path, ledger)
        elif ledger.get("status") == "applied" and ledger.get("manifest_sha256") == manifest_sha:
            if trusted:
                check = verify(root, None, upper, lower_path, manifest_sha)
            else:
                check = verify(root, manifest_path, upper)
            if check["ok"]:
                return {"ok": True, "status": "already-applied",
                        "manifest_sha256": manifest_sha,
                        "backup_dir": ledger.get("backup_dir"),
                        "rootfs_version": manifest.get("rootfs_version"),
                        "runtime_version": manifest.get("runtime_version"),
                        "source": {"trusted_lower": trusted,
                                   "lower": str(lower_path) if trusted else None}}
            raise ValueError("overlay ledger says applied but effective files fail verification")

    entries = []
    conflicts = []
    updates = []

    def conflict(rel, reason, kind, entry=None):
        conflicts.append({"rel": rel, "kind": kind, "reason": reason})
        if entry is not None:
            entries.append(entry)

    bootstrap_manifest_update = None
    if trusted:
        # Bootstrap manifest: the merged path is the old upper file until this
        # transaction commits.  Source the replacement from lower only.
        up_manifest = upper / MANIFEST_REL
        merged_manifest = root / MANIFEST_REL
        entry = {"rel": MANIFEST_REL, "kind": "bootstrap-manifest",
                 "action": None, "old_sha256": None, "old_mode": None,
                 "desired_sha256": manifest_sha}
        if os.path.lexists(str(up_manifest)):
            try:
                require(up_manifest.is_file() and not up_manifest.is_symlink(),
                        "upper bootstrap manifest is not a regular file")
                old_data = up_manifest.read_bytes()
                old_sha = sha_bytes(old_data)
                old_mode = stat.S_IMODE(up_manifest.stat().st_mode)
                entry["old_sha256"] = old_sha
                entry["old_mode"] = "%04o" % old_mode
                if old_sha == manifest_sha:
                    require(merged_manifest.is_file() and
                            not merged_manifest.is_symlink() and
                            sha_bytes(merged_manifest.read_bytes()) == manifest_sha,
                            "merged bootstrap manifest differs from upper copy")
                    entry["action"] = "already-current"
                else:
                    require(old_bootstrap is not None and
                            old_bootstrap.get("sha256") == old_sha,
                            "unreviewed upper bootstrap manifest changed during scan")
                    require(merged_manifest.is_file() and
                            not merged_manifest.is_symlink() and
                            sha_bytes(merged_manifest.read_bytes()) == old_sha,
                            "merged bootstrap manifest differs from its upper copy")
                    entry["action"] = "replace"
                    bootstrap_manifest_update = {
                        "entry": entry, "old_data": old_data,
                        "old_mode": old_mode,
                        "desired": source["manifest_bytes"],
                        "desired_mode": source["manifest_mode"],
                    }
            except Exception as exc:
                conflict(MANIFEST_REL, str(exc), "bootstrap-manifest", entry)
                entry = None
        else:
            try:
                require(merged_manifest.is_file() and
                        not merged_manifest.is_symlink() and
                        sha_bytes(merged_manifest.read_bytes()) == manifest_sha,
                        "no upper bootstrap manifest but merged manifest differs from lower")
                entry["action"] = "lower-canonical"
            except Exception as exc:
                conflict(MANIFEST_REL, str(exc), "bootstrap-manifest", entry)
                entry = None
        if entry is not None:
            entries.append(entry)
        # Bootstrap payload tree must match lower or the coherent previous
        # manifest; any other file is an unreviewed conflict.
        seen_payload = _upper_payload_paths(upper)
        manifest_payload_rel = MANIFEST_REL[len(PAYLOAD_REL) + 1:]
        allowed_payload_entries = set(MANAGED) | {manifest_payload_rel}
        for rel in sorted(seen_payload - allowed_payload_entries):
            conflict(PAYLOAD_REL + "/" + rel,
                     "unreviewed upper payload entry", "bootstrap-payload")
        for rel in MANAGED:
            up = upper / PAYLOAD_REL / rel
            merged = root / PAYLOAD_REL / rel
            desired_path = source["payload_dir"] / rel
            desired = desired_path.read_bytes()
            want = sha_bytes(desired)
            entry = {"rel": PAYLOAD_REL + "/" + rel, "kind": "bootstrap-payload",
                     "action": None, "old_sha256": None, "old_mode": None,
                     "desired_sha256": want}
            if os.path.lexists(str(up)):
                try:
                    require(up.is_file() and not up.is_symlink(),
                            "upper bootstrap payload is not a regular file")
                    old_data = up.read_bytes()
                    old_sha = sha_bytes(old_data)
                    old_mode = stat.S_IMODE(up.stat().st_mode)
                    entry["old_sha256"] = old_sha
                    entry["old_mode"] = "%04o" % old_mode
                    if old_sha == want:
                        require(merged.is_file() and not merged.is_symlink() and
                                sha_bytes(merged.read_bytes()) == want,
                                "merged bootstrap payload differs from upper copy")
                        entry["action"] = "already-current"
                    else:
                        allowed = {want}
                        allowed.update(manifest["files"][rel].get(
                            "known_shadow_sha256", []))
                        if old_bootstrap:
                            allowed.add(old_bootstrap["manifest"]["files"][rel][
                                "desired_sha256"])
                        require(old_sha in allowed,
                                "unreviewed upper bootstrap payload hash: " + old_sha)
                        require(merged.is_file() and not merged.is_symlink() and
                                sha_bytes(merged.read_bytes()) == old_sha,
                                "merged bootstrap payload differs from its upper copy")
                        entry["action"] = "replace"
                        updates.append({
                            "entry": entry, "old_data": old_data,
                            "old_mode": old_mode, "desired": desired,
                            "desired_mode": stat.S_IMODE(desired_path.stat().st_mode),
                        })
                except Exception as exc:
                    conflict(PAYLOAD_REL + "/" + rel, str(exc),
                             "bootstrap-payload", entry)
                    entry = None
            else:
                try:
                    require(merged.is_file() and not merged.is_symlink() and
                            sha_bytes(merged.read_bytes()) == want,
                            "no upper bootstrap payload but merged payload differs from lower")
                    entry["action"] = "lower-canonical"
                except Exception as exc:
                    conflict(PAYLOAD_REL + "/" + rel, str(exc),
                             "bootstrap-payload", entry)
                    entry = None
            if entry is not None:
                entries.append(entry)

    # Managed activation files.
    for rel in MANAGED:
        rec = manifest["files"][rel]
        up = upper / rel
        merged = root / rel
        entry = {"rel": rel, "kind": "managed", "action": None,
                 "old_sha256": None, "old_mode": None,
                 "desired_sha256": rec["desired_sha256"],
                 "canonical_sha256": rec["canonical_sha256"]}
        if not os.path.lexists(str(up)):
            try:
                require(merged.is_file() and not merged.is_symlink() and
                        sha_file(merged) == rec["canonical_sha256"],
                        "lower canonical file mismatch")
                entry["action"] = "lower-canonical"
            except Exception as exc:
                conflict(rel, "no upper copy; " + str(exc), "managed", entry)
                entry = None
            if entry is not None:
                entries.append(entry)
            continue
        if up.is_symlink() or not up.is_file():
            conflict(rel, "unexpected upper type", "managed", entry)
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
                conflict(rel, str(exc), "managed", entry)
                entry = None
            if entry is not None:
                entries.append(entry)
            continue
        if old_sha not in rec.get("known_shadow_sha256", []):
            conflict(rel, "unknown upper hash preserved: " + old_sha,
                     "managed", entry)
            continue
        if rel in GUARDED:
            legacy = upper / LEGACY_DIR_REL / rel.rsplit("/", 1)[1]
            if not legacy.is_file() or legacy.is_symlink():
                conflict(rel, "guarded wrapper lacks legacy-A payload",
                         "managed", entry)
                continue
        try:
            payload_path = Path(payload_dir) / rel
            desired = payload_path.read_bytes()
            require(sha_bytes(desired) == rec["desired_sha256"] and
                    len(desired) == rec["desired_bytes"],
                    "managed payload hash mismatch")
            require(merged.is_file() and not merged.is_symlink() and
                    sha_file(merged) == old_sha,
                    "merged file differs from its upper copy")
        except Exception as exc:
            conflict(rel, str(exc), "managed", entry)
            continue
        entry["action"] = "replace"
        entries.append(entry)
        updates.append({"entry": entry, "old_data": old_data,
                        "old_mode": old_mode, "desired": desired,
                        "desired_mode": int(rec["mode"], 8)})

    # Firmware-owned helper shadows outside the 18-file activation set.
    for rel, hrec in sorted(source.get("helpers", {}).items()):
        desired = (lower_path / rel).read_bytes() if trusted else (root / rel).read_bytes()
        want = hrec["desired_sha256"]
        up = upper / rel
        merged = root / rel
        entry = {"rel": rel, "kind": "helper", "action": None,
                 "old_sha256": None, "old_mode": None, "desired_sha256": want}
        if not os.path.lexists(str(up)):
            try:
                require(merged.is_file() and not merged.is_symlink() and
                        sha_file(merged) == want,
                        "lower helper mismatch")
                entry["action"] = "lower-canonical"
            except Exception as exc:
                conflict(rel, "no upper helper; " + str(exc), "helper", entry)
                entry = None
            if entry is not None:
                entries.append(entry)
            continue
        if up.is_symlink() or not up.is_file():
            conflict(rel, "unexpected helper upper type", "helper", entry)
            continue
        old_data = up.read_bytes()
        old_sha = sha_bytes(old_data)
        old_mode = stat.S_IMODE(up.stat().st_mode)
        entry["old_sha256"] = old_sha
        entry["old_mode"] = "%04o" % old_mode
        if old_sha == want:
            try:
                require(merged.is_file() and not merged.is_symlink() and
                        sha_file(merged) == want,
                        "merged helper differs from upper copy")
                entry["action"] = "already-current"
            except Exception as exc:
                conflict(rel, str(exc), "helper", entry)
                entry = None
            if entry is not None:
                entries.append(entry)
            continue
        if old_sha not in hrec.get("known_shadow_sha256", []):
            conflict(rel, "unknown upper helper hash preserved: " + old_sha,
                     "helper", entry)
            continue
        try:
            require(merged.is_file() and not merged.is_symlink() and
                    sha_file(merged) == old_sha,
                    "merged helper differs from its upper copy")
        except Exception as exc:
            conflict(rel, str(exc), "helper", entry)
            continue
        entry["action"] = "replace"
        entries.append(entry)
        updates.append({"entry": entry, "old_data": old_data,
                        "old_mode": old_mode, "desired": desired,
                        "desired_mode": int(hrec["desired_mode"])})

    if bootstrap_manifest_update is not None:
        updates.append(bootstrap_manifest_update)
    # Commit the manifest last so a crash mid-transaction leaves a coherent
    # old manifest in place for interrupted-transaction recovery.
    updates.sort(key=lambda u: 1 if u["entry"]["rel"] == MANIFEST_REL else 0)

    if conflicts:
        result = {"ok": False, "status": "conflict",
                  "manifest_sha256": manifest_sha,
                  "rootfs_version": manifest.get("rootfs_version"),
                  "conflicts": conflicts, "files": entries,
                  "source": {"trusted_lower": trusted,
                             "lower": str(lower_path) if trusted else None}}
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
            backup_dir.parent.mkdir(parents=True, exist_ok=True)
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
              "source": {"trusted_lower": trusted,
                         "lower": str(lower_path) if trusted else None},
              "bootstrap_old_manifest_sha256": (
                  old_bootstrap.get("sha256") if old_bootstrap else None),
              "updated": [u["entry"] for u in updates]}
        write_json(backup_dir / "manifest.json", bm)
    else:
        backup_dir = None
        backup_files = None
    ledger = {"schema": LEDGER_SCHEMA, "status": "in_progress",
              "started_utc": utc_now(), "manifest_sha256": manifest_sha,
              "rootfs_version": manifest.get("rootfs_version"),
              "runtime_version": manifest.get("runtime_version"),
              "source": {"trusted_lower": trusted,
                         "lower": str(lower_path) if trusted else None,
                         "manifest_path": str(manifest_path),
                         "lower_release": source.get("lower_marker", {})},
              "bootstrap_old_manifest_sha256": (
                  old_bootstrap.get("sha256") if old_bootstrap else None),
              "backup_dir": str(backup_dir) if backup_dir else None,
              "files": entries, "changed": len(updates)}
    write_json(ledger_path, ledger)
    try:
        for u in updates:
            rel = u["entry"]["rel"]
            atomic_write(root / rel, u["desired"], u["desired_mode"])
            require(sha_file(root / rel) == u["entry"]["desired_sha256"],
                    "overlay update verification failed: " + rel)
        if trusted:
            final_check = verify(root, None, upper, lower_path, manifest_sha)
        else:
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
            "source": {"trusted_lower": trusted,
                       "lower": str(lower_path) if trusted else None},
            "bootstrap_old_manifest_sha256": (
                old_bootstrap.get("sha256") if old_bootstrap else None),
            "files": [{k: e.get(k) for k in
                       ("rel", "kind", "action", "old_sha256", "desired_sha256")}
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
    ap.add_argument("--lower", default=None,
                    help="trusted immutable lower rootfs (live default /rom)")
    ap.add_argument("--lower-manifest-sha256", default=None,
                    dest="lower_manifest_sha256",
                    help="optional pin for the trusted lower overlay manifest")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--payload-dir", default=None)
    ap.add_argument("--state-dir", default="/mnt/UDISK/sonicpad/state")
    ap.add_argument("--backup-root", default=None)
    ap.add_argument("--backup-dir", default=None)
    args = ap.parse_args(argv)
    try:
        root = Path(args.root)
        manifest = args.manifest
        if args.action == "apply":
            result = apply(str(root), args.upper, manifest, args.payload_dir,
                           args.state_dir, args.backup_root, lower=args.lower,
                           expected_manifest_sha256=args.lower_manifest_sha256)
        elif args.action == "verify":
            result = verify(str(root), manifest, args.upper, lower=args.lower,
                            expected_manifest_sha256=args.lower_manifest_sha256)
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
