#!/usr/bin/env python3
"""Phase 3Q RC10 generation-aware boot/readiness compatibility.

RC9's cold boot exposed a race: services could consume a stale
``runtime-ready`` marker before ``runtime_boot.sh`` removed it, start from the
previous release, and then be rejected by the health trial's freshness check
(``not_before_uptime``).  RC10 publishes a boot identity in the readiness
marker and every managed consumer verifies both the selected release and the
current kernel boot_id.  A marker left by a previous boot can therefore never
authorize a service start.

This installer runs only for RC10, after the RC7/RC8/RC9 compatibility layers
have created the managed init scripts and before the overlay manifest is
written.  It intentionally leaves historical RC7/RC8/RC9 tree generation
untouched.
"""
import hashlib
import re
from pathlib import Path

BOOT_GATE_REL = "usr/lib/sonicpad/boot_gate.sh"
BOOT_REL = "usr/lib/sonicpad/runtime_boot.sh"
CONSUMER_INITS = (
    "etc/init.d/sonicpad-health",
    "etc/init.d/sonicpad-builder",
    "etc/init.d/sonicpad-routing-proxy",
    "etc/init.d/sonicpad-multiprinter",
    "etc/init.d/klipper_service",
    "etc/init.d/klipper_service.2",
    "etc/init.d/klipper_service.3",
    "etc/init.d/klipper_service.4",
    "etc/init.d/moonraker_service",
    "etc/init.d/moonraker_service.2",
    "etc/init.d/moonraker_service.3",
    "etc/init.d/moonraker_service.4",
)

BOOT_GATE = r'''#!/bin/sh
# Phase 3Q boot-generation readiness gate.
#
# A stale runtime-ready marker from a previous boot must never let a service
# start from the wrong release.  The marker is valid only when it names the
# currently selected release AND carries the current kernel boot_id.
sp_boot_id() {
    if [ -n "${SONICPAD_BOOT_ID:-}" ]; then
        printf '%s\n' "$SONICPAD_BOOT_ID"
        return 0
    fi
    if [ -r /proc/sys/kernel/random/boot_id ]; then
        cat /proc/sys/kernel/random/boot_id
        return 0
    fi
    if [ -r /proc/stat ]; then
        awk '/^btime / { print "btime-" $2; exit }' /proc/stat
        return 0
    fi
    return 1
}

sp_invalidate_runtime_ready() {
    rm -f /mnt/UDISK/sonicpad/state/runtime-ready 2>/dev/null || true
}

sp_runtime_ready_valid() {
    _sp_root=${SONICPAD_RUNTIME_ROOT:-/mnt/UDISK/sonicpad}
    _sp_ready="$_sp_root/state/runtime-ready"
    [ -f "$_sp_ready" ] || return 1
    _sp_current=$(readlink "$_sp_root/current" 2>/dev/null) || return 1
    _sp_boot=$(sp_boot_id) || return 1
    [ -n "$_sp_current" ] || return 1
    [ -n "$_sp_boot" ] || return 1
    grep -qx "release=$_sp_current" "$_sp_ready" 2>/dev/null || return 1
    grep -qx "boot_id=$_sp_boot" "$_sp_ready" 2>/dev/null || return 1
    return 0
}

sp_wait_runtime_ready() {
    _sp_limit=${1:-300}
    _sp_i=0
    while [ "$_sp_i" -lt "$_sp_limit" ]; do
        sp_runtime_ready_valid && return 0
        sleep 1
        _sp_i=$((_sp_i + 1))
    done
    return 1
}
'''

GATE_RE = re.compile(
    r'    i=0\n'
    r'    while \[ ! -f /mnt/UDISK/sonicpad/state/runtime-ready \] && '
    r'\[ "\$i" -lt 300 \]; do\n'
    r'        sleep 1\n'
    r'        i=\$\(\(i \+ 1\)\)\n'
    r'    done\n'
    r'    \[ -f /mnt/UDISK/sonicpad/state/runtime-ready \] \|\| return 1\n'
)

BOOT_MARKER = "READY=\"$ROOT/state/runtime-ready\"\nLOG=\"\"\n"
BOOT_MARKER_NEW = (
    'READY="$ROOT/state/runtime-ready"\n'
    '. /usr/lib/sonicpad/boot_gate.sh\n'
    'BOOT_ID=$(sp_boot_id)\n'
    '# Invalidate any stale marker before slow seed/migration work.  Consumers\n'
    '# also verify boot_id, so even a concurrently starting service cannot use\n'
    '# the previous boot marker.\n'
    'rm -f "$READY" 2>/dev/null || true\n'
    'LOG=""\n'
)

READY_BLOCK = '''{
    echo "release=$CURRENT"
    echo "seed_version=$SEED_VERSION"
    echo "time=$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || true)"
} > "$TMP" 2>/dev/null || fail "cannot write runtime-ready marker"
'''
READY_BLOCK_NEW = '''{
    echo "release=$CURRENT"
    echo "seed_version=$SEED_VERSION"
    echo "boot_id=$BOOT_ID"
    echo "time=$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || true)"
} > "$TMP" 2>/dev/null || fail "cannot write runtime-ready marker"
'''


def _sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read(path):
    return Path(path).read_text(encoding="utf-8")


def patch_runtime_boot(text):
    if ". /usr/lib/sonicpad/boot_gate.sh" not in text:
        if text.count(BOOT_MARKER) != 1:
            raise ValueError("RC10 boot gate anchor missing or ambiguous")
        text = text.replace(BOOT_MARKER, BOOT_MARKER_NEW, 1)
    if 'echo "boot_id=$BOOT_ID"' not in text:
        if text.count(READY_BLOCK) != 1:
            raise ValueError("RC10 ready block anchor missing or ambiguous")
        text = text.replace(READY_BLOCK, READY_BLOCK_NEW, 1)
    # Make activation the last preparation step (after BootGuide reconciliation
    # and migrations), immediately before readiness is published.  This keeps
    # the full 180 s trial window available for actual service startup.
    start = "# rc10-transactional-activation:start"
    end = "# rc10-transactional-activation:end"
    if text.count(start) == 1 and text.count(end) == 1:
        a = text.index(start)
        b = text.index(end, a) + len(end)
        block = text[a:b]
        tail = text[b:]
        if tail.lstrip().startswith("# phase3j-bootguide-compat:start") or \
                "CURRENT=$(readlink" in tail:
            # Only move when a later preparation hook exists between activation
            # and readiness publication; preserve the line break.
            remainder = (text[:a] + text[b:]).replace("\n\n\n", "\n\n")
            anchor = 'CURRENT=$(readlink "$ROOT/current" 2>/dev/null || true)\n'
            if remainder.count(anchor) == 1:
                moved = block.rstrip("\n") + "\n\n"
                text = remainder.replace(anchor, moved + anchor, 1)
    return text


def patch_consumer(text):
    source = ". /usr/lib/sonicpad/boot_gate.sh\n"
    if source not in text:
        if text.startswith("#!/bin/sh /etc/rc.common\n"):
            text = "#!/bin/sh /etc/rc.common\n" + source + text[len(
                "#!/bin/sh /etc/rc.common\n"):]
        elif text.startswith("#!/bin/sh\n"):
            text = "#!/bin/sh\n" + source + text[len("#!/bin/sh\n"):]
        else:
            raise ValueError("consumer init lacks expected shebang")
    if "sp_wait_runtime_ready 300 || return 1" not in text:
        text, count = GATE_RE.subn(
            "    sp_wait_runtime_ready 300 || return 1\n", text)
        if count != 1:
            raise ValueError(
                "consumer init has %d runtime-ready gates (expected 1)" % count)
    return text


def apply_tree(tree):
    tree = Path(tree)
    gate = tree / BOOT_GATE_REL
    gate.parent.mkdir(parents=True, exist_ok=True)
    gate.write_text(BOOT_GATE, encoding="utf-8")
    gate.chmod(0o644)
    boot = tree / BOOT_REL
    boot_text = patch_runtime_boot(_read(boot))
    boot.write_text(boot_text, encoding="utf-8")
    boot.chmod(0o755)
    rows = {}
    for rel in CONSUMER_INITS:
        p = tree / rel
        if not p.is_file():
            raise ValueError("RC10 consumer init missing: " + rel)
        text = patch_consumer(_read(p))
        p.write_text(text, encoding="utf-8")
        p.chmod(0o755)
        rows[rel] = {"sha256": _sha(p), "boot_gate": True}
    return {
        "schema": "sonicpad-phase3q-rc10-boot-gate/1",
        "ok": True,
        "boot_gate": {"rel": BOOT_GATE_REL, "sha256": _sha(gate)},
        "runtime_boot": {"rel": BOOT_REL, "sha256": _sha(boot)},
        "consumers": rows,
    }


def verify_tree(tree, release_version="rc10", rootfs_version=None):
    tree = Path(tree)
    result = {"ok": True, "checks": {}}
    gate = tree / BOOT_GATE_REL
    result["checks"]["boot_gate"] = gate.is_file() and not gate.is_symlink()
    boot_text = _read(tree / BOOT_REL)
    result["checks"]["runtime_boot_generation"] = all(
        s in boot_text for s in (
            ". /usr/lib/sonicpad/boot_gate.sh",
            'BOOT_ID=$(sp_boot_id)',
            'echo "boot_id=$BOOT_ID"',
            "# %s-transactional-activation:start" % release_version,
        ))
    # Activation must not occur before the seed/migration work that can take
    # minutes on a first boot.
    act = boot_text.find("# %s-transactional-activation:start" % release_version)
    seed = boot_text.find("seed --root")
    migration = boot_text.find("legacy_moonraker_migration.py")
    result["checks"]["activation_after_seed_and_migration"] = (
        act > 0 and seed >= 0 and migration >= 0 and act > seed and act > migration)
    consumers = {}
    for rel in CONSUMER_INITS:
        p = tree / rel
        ok = p.is_file() and not p.is_symlink()
        if ok:
            text = _read(p)
            ok = (". /usr/lib/sonicpad/boot_gate.sh" in text and
                  "sp_wait_runtime_ready 300 || return 1" in text)
        consumers[rel] = ok
        result["ok"] = result["ok"] and ok
    result["checks"]["consumers"] = consumers
    result["checks"]["release_marker"] = (
        rootfs_version is None or
        ("rootfs=%s\nruntime=%s\n" % (rootfs_version, release_version))
        in _read(tree / "etc/sonicpad-release"))
    result["ok"] = result["ok"] and all(
        v for k, v in result["checks"].items() if k != "consumers") and \
        all(consumers.values())
    return result
