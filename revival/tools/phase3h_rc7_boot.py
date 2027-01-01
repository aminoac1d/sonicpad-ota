#!/usr/bin/env python3
"""Install RC7 transactional boot activation and overlay reconciliation.

RC6 embedded the hotfix payloads in the read-only rootfs but left pre-existing
``/overlay/upper`` copies in charge and never switched ``current`` away from a
valid old release.  RC7 adds a lower-only init entrypoint that runs before any
old overlay shell code, reconciles firmware-managed overlay files from the
versioned manifest, and then uses the existing runtime trial machinery to
activate the seed release atomically.

This installer is build-time only.  It does not touch a device or any existing
RC6 artifact.  The historical phase3h_rc6_hotfixes module and its pins remain
intact so the RC6 release evidence stays independently reproducible.
"""
import hashlib
from pathlib import Path
import stat

import phase3h_overlay_migration as overlay
import phase3j_bootguide_hotfix as bootguide_hotfix
import phase3k_multiprinter_hotfix as multiprinter_hotfix
import phase3m_compat_hotfix as phase3m_hotfix

INIT_REL = "etc/init.d/sonicpad-runtime"
BOOT_REL = "usr/lib/sonicpad/runtime_boot.sh"
MIGRATOR_SOURCE = Path(__file__).resolve().with_name("phase3h_overlay_migration.py")
MIGRATOR_REL = "usr/lib/sonicpad/phase3h_overlay_migration.py"
OLD_RC6_BOOT_SHA256 = (
    "bd5bfd6929ddeadec22f4533c302ade5afc51098ccfd5ac95184fb726c48b35e")
BOOT_START = "# rc7-transactional-activation:start"
BOOT_END = "# rc7-transactional-activation:end"
SUPPORTED_RELEASES = ("rc7", "rc8", "rc9", "rc10")

INIT_TEXT = """#!/bin/sh /etc/rc.common
# Stable release bootstrap. Runs before Klipper/Moonraker (START 54).
START=54
STOP=10
DEPEND=fstab

start() {
    STATE=/mnt/UDISK/sonicpad/state
    mkdir -p "$STATE" 2>/dev/null || true
    MIGRATOR=/usr/lib/sonicpad/phase3h_overlay_migration.py
    if [ -r "$MIGRATOR" ]; then
        i=0
        mig_ok=0
        while [ "$i" -lt 3 ]; do
            /usr/bin/python3.7 -B "$MIGRATOR" apply --root / \\
                --lower /rom --upper /overlay/upper --state-dir "$STATE" \\
                >> "$STATE/overlay-migration.log" 2>&1 && { mig_ok=1; break; }
            i=$((i + 1))
            sleep 2
        done
        [ "$mig_ok" = "1" ] || echo "sonicpad-runtime: WARNING: overlay migration failed; previous managed files remain in effect" >> "$STATE/runtime_boot.log" 2>/dev/null || true
    fi
    i=0
    while [ "$i" -lt 3 ]; do
        /usr/lib/sonicpad/runtime_boot.sh && return 0
        i=$((i + 1))
        sleep 2
    done
    return 1
}

stop() {
    :
}
"""

BOOT_BLOCK = """# rc7-transactional-activation:start
# Activate this rootfs's seed release through the anchored trial journal.
# boot-activate is a no-op when the seed is already active.  A release that
# previously failed its trial is not retried on every boot.  Older fallback
# slots without this manager capability keep their legacy seed behavior.
if "$PY" "$MANAGER" boot-activate --help >/dev/null 2>&1; then
    if ! "$PY" "$MANAGER" boot-activate --root "$ROOT" --version "$SEED_VERSION" >> "$LOG" 2>&1; then
        fail "transactional runtime activation failed for $SEED_VERSION"
    fi
fi
BOOT_ACTIVE=$(readlink "$ROOT/current" 2>/dev/null || true)
BOOT_ACTIVE_VERSION=${BOOT_ACTIVE#releases/}
case "$BOOT_ACTIVE_VERSION" in
    ""|*/*|releases) fail "active runtime pointer is invalid: $BOOT_ACTIVE" ;;
esac
if [ ! -x "$ROOT/current/python/bin/python3.12" ] || [ ! -f "$ROOT/current/.phase3.json" ]; then
    fail "active release is not usable: $BOOT_ACTIVE"
fi
if ! "$PY" "$MANAGER" verify --root "$ROOT" --version "$BOOT_ACTIVE_VERSION" >> "$LOG" 2>&1; then
    fail "active release verification failed: $BOOT_ACTIVE"
fi
# rc7-transactional-activation:end

"""


def boot_markers(release_version):
    if release_version not in SUPPORTED_RELEASES:
        raise ValueError("unsupported transactional boot release: %r" %
                         (release_version,))
    if release_version == "rc7":
        return BOOT_START, BOOT_END
    return ("# %s-transactional-activation:start" % release_version,
            "# %s-transactional-activation:end" % release_version)


def boot_block(release_version):
    if release_version == "rc7":
        return BOOT_BLOCK
    start, end = boot_markers(release_version)
    return BOOT_BLOCK.replace(BOOT_START, start).replace(BOOT_END, end)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def patch_boot(text, release_version="rc7"):
    start, end = boot_markers(release_version)
    block = boot_block(release_version)
    if start in text or end in text:
        require(text.count(start) == 1 and text.count(end) == 1 and
                text.count(block) == 1,
                "partial %s runtime_boot activation block" % release_version)
        return text, False
    # Activate after the seed/extraction and configuration migrations, just
    # before the readiness marker is published.  Early activation let a slow
    # first boot consume the entire 180 s trial window before any service could
    # start.  The generation-aware readiness gate in the RC10 rootfs prevents
    # consumers from using a stale marker from the previous boot.
    anchor = 'CURRENT=$(readlink "$ROOT/current" 2>/dev/null || true)\n'
    require(text.count(anchor) == 1,
            "runtime_boot %s insertion anchor missing" % release_version)
    return text.replace(anchor, block + anchor, 1), True


def verify(tree, strict_old_hash=True, release_version="rc7"):
    tree = Path(tree)
    start, end = boot_markers(release_version)
    rows = {}
    ok = True
    for rel, label in ((INIT_REL, "init"), (BOOT_REL, "boot"), (MIGRATOR_REL, "migrator")):
        p = tree / rel
        row = {"rel": rel, "ok": p.is_file() and not p.is_symlink()}
        if row["ok"]:
            row["bytes"] = p.stat().st_size
            row["sha256"] = sha_file(p)
            row["mode"] = "%04o" % stat.S_IMODE(p.stat().st_mode)
            if label == "init":
                text = p.read_text("utf-8")
                row["ok"] = (text == INIT_TEXT and row["mode"] == "0755" and
                             "MIGRATOR=/usr/lib/sonicpad/phase3h_overlay_migration.py" in text and
                             "apply --root /" in text and
                             text.index("phase3h_overlay_migration.py") <
                             text.index("/usr/lib/sonicpad/runtime_boot.sh"))
            elif label == "boot":
                text = p.read_text("utf-8")
                row["ok"] = (text.count(start) == 1 and text.count(end) == 1 and
                             "boot-activate --root \"$ROOT\" --version \"$SEED_VERSION\"" in text and
                             "BOOT_ACTIVE_VERSION=${BOOT_ACTIVE#releases/}" in text)
            else:
                text = p.read_text("utf-8")
                row["ok"] = ("def apply(" in text and "def rollback(" in text and
                             "def write_manifest(" in text and row["mode"] == "0755")
        ok = ok and row["ok"]
        rows[rel] = row
    manifest_path = tree / overlay.MANIFEST_REL
    manifest_ok = manifest_path.is_file()
    if manifest_ok:
        import json
        doc = json.loads(manifest_path.read_text("utf-8"))
        manifest_ok = (doc.get("schema") == overlay.SCHEMA and
                       set(doc.get("files", {})) == set(overlay.MANAGED))
        for rel, rec in doc.get("files", {}).items():
            lower = tree / rel
            payload = tree / overlay.PAYLOAD_REL / rel
            if not (lower.is_file() and payload.is_file() and
                    sha_file(lower) == rec["canonical_sha256"] and
                    sha_file(payload) == rec["desired_sha256"]):
                manifest_ok = False
                break
            try:
                lower_bytes = lower.read_bytes()
                if rel.startswith("etc/init.d/"):
                    require(lower_bytes.startswith(b"#!/bin/sh"),
                            "lower init lacks shebang: " + rel)
                desired = payload.read_bytes()
                overlay.validate_managed_payload(rel, desired)
                if rel in overlay.GUARDED:
                    built = overlay.guarded_payload(rel, lower_bytes)
                    if built != desired:
                        manifest_ok = False
                        break
            except ValueError:
                manifest_ok = False
                break
    rows["managed_manifest"] = {"rel": overlay.MANIFEST_REL, "ok": manifest_ok}
    ok = ok and manifest_ok
    return {"ok": ok, "files": rows}


def install(tree, release_version, rootfs_version):
    tree = Path(tree)
    require(release_version in SUPPORTED_RELEASES,
            "unsupported boot installer release: %r" % (release_version,))
    require(rootfs_version.endswith("-" + release_version),
            "boot installer requires -%s rootfs marker" % release_version)
    boot = tree / BOOT_REL
    require(boot.is_file() and not boot.is_symlink(), "runtime_boot missing")
    old_sha = sha_file(boot)
    require(old_sha == OLD_RC6_BOOT_SHA256,
            "RC7 boot installer must run after validated RC6 hotfix embedding")
    text, changed = patch_boot(boot.read_text("utf-8"), release_version)
    require(changed, "%s runtime_boot already present before install" %
            release_version)
    # RC7 also installs the universal BootGuide preset reconciliation hook;
    # the hook is part of the managed lower payload and runs before services
    # start on every boot.
    text, _hook_changed = bootguide_hotfix.patch_runtime_boot(text)
    boot.write_text(text, encoding="utf-8")
    boot.chmod(0o755)
    init = tree / INIT_REL
    require(init.parent.is_dir(), "init directory missing")
    init.write_text(INIT_TEXT, encoding="utf-8")
    init.chmod(0o755)
    migrator = tree / MIGRATOR_REL
    migrator.write_bytes(MIGRATOR_SOURCE.read_bytes())
    migrator.chmod(0o755)
    # Native Creality multi-printer compatibility: stable status files, native
    # Moonraker discovery endpoints and the batch safety guard.  This must run
    # BEFORE write_manifest so the patched Moonraker init scripts become the
    # desired overlay payload and the live ledger stays verifiable after reboot.
    multiprinter_info = multiprinter_hotfix.install_rootfs(tree)
    require(multiprinter_info.get("ok"),
            "%s multi-printer compatibility verification failed" % release_version)
    # Phase 3M restored Klipper parity workflows (power-loss resume, M600/
    # SWAP_RESUME) and pins the current Qt adapter in the tree.  Must also run
    # before write_manifest so the patched Klipper inits become desired
    # overlay payload and the old adapter upper is migratable.
    phase3m_info = phase3m_hotfix.install_rootfs(tree, runtime=release_version)
    require(phase3m_info.get("ok"),
            "%s Phase 3M Klipper compatibility verification failed" % release_version)
    phase3q_info = None
    if release_version == "rc10":
        import phase3q_boot
        phase3q_info = phase3q_boot.apply_tree(tree)
        require(phase3q_info.get("ok"), "RC10 boot generation compatibility failed")
        import phase3q_rc10_patches
        phase3q_info["ui_patches"] = phase3q_rc10_patches.apply_tree(tree)
    overlay_info = overlay.write_manifest(tree, release_version, rootfs_version)
    check = verify(tree, release_version=release_version)
    require(check["ok"], "%s boot architecture verification failed" % release_version)
    schema = ("sonicpad-phase3i-rc7-boot/1" if release_version == "rc7"
              else ("sonicpad-phase3n-rc8-boot/1" if release_version == "rc8"
                    else ("sonicpad-phase3o-rc9-boot/1" if release_version == "rc9"
                          else "sonicpad-phase3q-rc10-boot/1")))
    return {
        "schema": schema,
        "release_version": release_version,
        "rootfs_version": rootfs_version,
        "init": {"rel": INIT_REL, "bytes": init.stat().st_size, "sha256": sha_file(init), "mode": "0755"},
        "runtime_boot": {"rel": BOOT_REL, "bytes": boot.stat().st_size, "sha256": sha_file(boot),
                         "replaced_rc6_sha256": old_sha, "mode": "0755"},
        "overlay_migrator": {"rel": MIGRATOR_REL, "bytes": migrator.stat().st_size,
                             "sha256": sha_file(migrator), "mode": "0755"},
        "overlay_manifest": overlay_info,
        "multiprinter_compat": multiprinter_info,
        "phase3m_klipper_compat": phase3m_info,
        "verify": check,
        "phase3q_boot": phase3q_info,
    }
