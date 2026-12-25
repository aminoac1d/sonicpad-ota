#!/usr/bin/env python3
"""Embed the validated RC4/RC5 hotfixes in an installable RC6 rootfs tree.

The live hotfix tools were validated on the physical SonicPad through their
overlay installer paths.  This module reuses their exact patch and verify
functions during the offline RC6 rootfs build so the resulting SquashFS,
USB SWUs and PhoenixSuit IMG carry those fixes from first boot.

Only the installable tree is modified.  Original files replaced by the
overlay installers are backed up only in a build-time temporary directory;
the live device and RC4/RC5 work roots are never touched.
"""
import hashlib
from pathlib import Path
import stat
import tempfile

import phase3f_qt_bridge_hotfix as qt_hotfix
import phase3g_virtual_sdcard_fix as vd_fix
import phase3g_virtual_sdcard_hotfix as vd_hotfix


HERE = Path(__file__).resolve().parent
ADAPTER_SOURCE = HERE / "phase3f_qt_bridge_compat.py"
WRAPPER_SOURCE = HERE / "phase3f_mcu_builder_qt_service.py"
RECONCILER_SOURCE = HERE / "phase3g_virtual_sdcard_fix.py"

# These are the exact post-hotfix hashes observed on the physical SonicPad
# (see PHASE3F_QT_BRIDGE_COMPAT_HOTFIX_REPORT.md and
# PHASE3G_MCU_STATUS_AND_VIRTUAL_SDCARD_FIX.md).  A build that does not match
# them is rejected rather than silently shipping a different implementation.
FRONTEND_PATCHED_BYTES = 101872
FRONTEND_PATCHED_SHA256 = (
    "5ccfcdd5af3ce6555236df102ebd519879441319d5a98d018b198880b2208016")
ADAPTER_SHA256 = (
    "1538e6a1a90d4279de93c2b4b818304bb7d05b2cfc5ab22ff961bcc36b34c69d")
WRAPPER_SHA256 = (
    "10acd466ed7cae0aef278f4374730a3b3ef1d1dae68474da775d147871bb704f")
RECONCILER_SHA256 = (
    "b73ca7c0d702f461b7c73cbd56a222c13de45053d4ff5ab80524cf260982e1d8")
BUILDER_INIT_SHA256 = (
    "480068e6e912dd2070e892632003cfe603ca5a6fcb085fdd76164e2082294823")
RUNTIME_BOOT_SHA256 = (
    "bd5bfd6929ddeadec22f4533c302ade5afc51098ccfd5ac95184fb726c48b35e")
DEFAULT_CX_SHA256 = (
    "7814e00eac6cd4e03993a0503cff79d5b3bb5073b0dc149877b6633f84440d1d")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _row(root, rel):
    path = Path(root) / rel
    return {
        "rel": rel,
        "bytes": path.stat().st_size if path.is_file() else None,
        "sha256": sha256_file(path) if path.is_file() else None,
        "mode": ("%04o" % stat.S_IMODE(path.stat().st_mode)) if path.is_file() else None,
    }


def _patch_default_cx_template(tree):
    """Make the stock default template use the canonical shared upload root."""
    tree = Path(tree)
    path = tree / vd_fix.DEFAULT_CX_REL
    require(path.is_file() and not path.is_symlink(),
            "default cx_printer.cfg template missing: " + str(path))
    original = path.read_bytes()
    canonical = vd_fix.canonical_path("/mnt/UDISK")
    new_text, changed = vd_fix._rewrite_cx(original.decode("utf-8"), canonical)
    require(vd_fix._cx_has_canonical(new_text, canonical),
            "default cx_printer.cfg template did not gain the canonical path")
    if changed:
        vd_fix._atomic_write(path, new_text.encode("utf-8"),
                             stat.S_IMODE(path.stat().st_mode))
    return {
        "rel": vd_fix.DEFAULT_CX_REL,
        "changed": changed,
        "original_sha256": hashlib.sha256(original).hexdigest(),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def verify(tree, enforce_release_pins=True):
    """Verify the RC6 tree carries every validated RC4/RC5 hotfix."""
    tree = Path(tree)
    qt = qt_hotfix.verify(tree)
    vd = vd_hotfix.verify(tree)
    files = {
        qt_hotfix.FRONTEND_REL: _row(tree, qt_hotfix.FRONTEND_REL),
        qt_hotfix.INIT_REL: _row(tree, qt_hotfix.INIT_REL),
        qt_hotfix.ADAPTER_REL: _row(tree, qt_hotfix.ADAPTER_REL),
        qt_hotfix.WRAPPER_REL: _row(tree, qt_hotfix.WRAPPER_REL),
        vd_hotfix.FIX_REL: _row(tree, vd_hotfix.FIX_REL),
        vd_hotfix.RUNTIME_BOOT_REL: _row(tree, vd_hotfix.RUNTIME_BOOT_REL),
        vd_fix.DEFAULT_CX_REL: _row(tree, vd_fix.DEFAULT_CX_REL),
    }
    template_path = tree / vd_fix.DEFAULT_CX_REL
    template_ok = (template_path.is_file() and
                   vd_fix._cx_has_canonical(template_path.read_text("utf-8"),
                                            vd_fix.canonical_path("/mnt/UDISK")))
    pins = {
        qt_hotfix.FRONTEND_REL: (FRONTEND_PATCHED_SHA256, FRONTEND_PATCHED_BYTES),
        qt_hotfix.INIT_REL: (BUILDER_INIT_SHA256, None),
        qt_hotfix.ADAPTER_REL: (ADAPTER_SHA256, None),
        qt_hotfix.WRAPPER_REL: (WRAPPER_SHA256, None),
        vd_hotfix.FIX_REL: (RECONCILER_SHA256, None),
        vd_hotfix.RUNTIME_BOOT_REL: (RUNTIME_BOOT_SHA256, None),
        vd_fix.DEFAULT_CX_REL: (DEFAULT_CX_SHA256, None),
    }
    pin_checks = {}
    for rel, (expected_sha, expected_bytes) in pins.items():
        row = files[rel]
        ok = row["sha256"] == expected_sha
        if expected_bytes is not None:
            ok = ok and row["bytes"] == expected_bytes
        pin_checks[rel] = {"ok": ok, "expected_sha256": expected_sha,
                           "actual_sha256": row["sha256"]}
    pin_ok = (not enforce_release_pins) or all(
        row["ok"] for row in pin_checks.values())
    return {
        "ok": bool(qt["ok"] and vd["ok"] and template_ok and pin_ok),
        "qt_bridge_ok": qt["ok"],
        "virtual_sdcard_hook_ok": vd["ok"],
        "default_template_ok": template_ok,
        "release_pins_ok": pin_ok,
        "files": files,
        "pin_checks": pin_checks,
        "qt_bridge": qt,
        "virtual_sdcard": vd,
    }


def install(tree, enforce_release_pins=True):
    """Apply and verify the validated RC4/RC5 hotfixes on a rootfs tree."""
    tree = Path(tree)
    require(tree.is_dir(), "rootfs tree missing: " + str(tree))
    for source in (ADAPTER_SOURCE, WRAPPER_SOURCE, RECONCILER_SOURCE):
        require(source.is_file(), "validated hotfix source missing: " + str(source))
    require(sha256_file(ADAPTER_SOURCE) == ADAPTER_SHA256,
            "Qt bridge adapter source differs from the validated implementation")
    require(sha256_file(WRAPPER_SOURCE) == WRAPPER_SHA256,
            "Qt bridge wrapper source differs from the validated implementation")
    require(sha256_file(RECONCILER_SOURCE) == RECONCILER_SHA256,
            "virtual_sdcard reconciler source differs from the validated implementation")

    js_path = tree / qt_hotfix.FRONTEND_REL
    require(js_path.is_file(), "FirmwareTools frontend chunk missing: " + str(js_path))
    js_before = sha256_file(js_path)
    if enforce_release_pins:
        require(js_before in (qt_hotfix.ORIGINAL_FRONTEND_SHA256,
                              FRONTEND_PATCHED_SHA256),
                "unexpected FirmwareTools frontend input hash: " + js_before)

    with tempfile.TemporaryDirectory(prefix="sonicpad-rc6-hotfixes-") as tmp:
        tmp = Path(tmp)
        qt_result = qt_hotfix.apply(
            tree, ADAPTER_SOURCE, WRAPPER_SOURCE,
            backup_root=tmp / "qt-bridge", allow_unverified_target=True)
        require(qt_result.get("ok") and qt_result.get("verify", {}).get("ok"),
                "Qt bridge hotfix apply verification failed")
        vd_result = vd_hotfix.apply(
            tree, RECONCILER_SOURCE,
            backup_root=tmp / "virtual-sdcard", allow_unverified_target=True)
        require(vd_result.get("ok") and vd_result.get("verify", {}).get("ok"),
                "virtual_sdcard hotfix apply verification failed")

    template = _patch_default_cx_template(tree)
    verification = verify(tree, enforce_release_pins=enforce_release_pins)
    require(verification["ok"],
            "validated RC4/RC5 hotfix verification failed: " +
            str({k: v for k, v in verification.items()
                 if k not in ("files", "pin_checks")}))
    return {
        "schema": "sonicpad-phase3h-validated-hotfixes/1",
        "scope": "validated RC4/RC5 hotfixes embedded in the installable RC6 rootfs",
        "qt_bridge": {
            "adapter": _row(tree, qt_hotfix.ADAPTER_REL),
            "wrapper": _row(tree, qt_hotfix.WRAPPER_REL),
            "frontend": _row(tree, qt_hotfix.FRONTEND_REL),
            "builder_init": _row(tree, qt_hotfix.INIT_REL),
            "changed": qt_result["changed"],
            "verify": qt_result["verify"],
        },
        "virtual_sdcard": {
            "reconciler": _row(tree, vd_hotfix.FIX_REL),
            "runtime_boot": _row(tree, vd_hotfix.RUNTIME_BOOT_REL),
            "default_template": template,
            "changed": vd_result["changed"],
            "verify": vd_result["verify"],
            "reconcile_on_boot": True,
        },
        "verification": verification,
    }
