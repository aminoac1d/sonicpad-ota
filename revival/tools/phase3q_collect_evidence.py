#!/usr/bin/env python3
"""Collect and sanitize RC10 offline evidence into the repository.

Reads final build manifests, audit, rehearsals, lab results and test logs from
disposable private paths, replaces private absolute paths with stable
placeholders, and writes the committed evidence set plus build/source/slot
metadata.  It never accesses a device or network.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

BASELINE = "ce7e359b622f93f94ea40e9054b8299858b25237"
COMMITS = [
    "7cf6265c2c23db647b7335888aa6b57ca66a3555",
    "5100d2c2b4306f7a6094342521a90b82be7e32f6",
]

REPLACEMENTS = [
    ("/root/phase3q-rc10-build", "<RC10_BUILD>"),
    ("/root/phase3q-rc10-final-rootfs", "<RC10_FINAL_ROOTFS>"),
    ("/root/phase3q-rc10-verify-rootfs", "<RC10_INITIAL_ROOTFS>"),
    ("/root/phase3q-rc10-rehearsal", "<RC10_REHEARSAL>"),
    ("/root/phase3q-inputs", "<RC10_INPUTS>"),
    ("/root/phase3n-rc8-inputs", "<RC10_INPUTS_BASE>"),
    ("/root/phase3o-rc9-verify-rootfs", "<RC9_VERIFY_ROOTFS>"),
    ("/root/phase3h-rc7-build", "<RC7_BUILD>"),
    ("/root/phase3h-rc6-build", "<RC6_BUILD>"),
    ("/root/rc10-release-scan.json", "<SCAN_OUT>"),
    ("/root/rc10-release-scan.log", "<SCAN_LOG>"),
    ("/mnt/h/Ai projects/SonicPad/sources/github/sonicpad-ota", "<REPO>"),
    ("/mnt/h/Ai projects/SonicPad", "<WORKSPACE>"),
    ("H:\\Ai projects\\SonicPad\\sources\\github\\sonicpad-ota", "<REPO>"),
    ("H:\\Ai projects\\SonicPad", "<WORKSPACE>"),
]


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sanitize(text):
    for old, new in REPLACEMENTS:
        text = text.replace(old, new)
    # Catch any remaining private host roots rather than publishing them.
    text = re.sub(r"/root/[A-Za-z0-9_.-]+", "<PRIVATE_ROOT>/<redacted>", text)
    text = text.replace("/root/", "<PRIVATE_ROOT>/")
    return text


def copy_sanitized(src, dest):
    data = Path(src).read_bytes()
    text = sanitize(data.decode("utf-8", "replace"))
    dest.write_text(text, encoding="utf-8", newline="\n")
    return {"source": str(src), "bytes": dest.stat().st_size,
            "sha256": sha_bytes(text.encode("utf-8"))}


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", required=True)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--rehearsal", required=True)
    ap.add_argument("--evidence", default=str(ROOT / "revival/artifacts/phase3q"))
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--official-rootfs", required=True)
    ap.add_argument("--runtime-bundle", required=True)
    ap.add_argument("--official-swu", required=True)
    ap.add_argument("--logs", default="/root")
    args = ap.parse_args()
    build = Path(args.build)
    rootfs = Path(args.rootfs)
    rehearsal = Path(args.rehearsal)
    ev = Path(args.evidence)
    ev.mkdir(parents=True, exist_ok=True)
    logs = Path(args.logs)
    copies = {
        "rc10-rootfs-manifest.json": build / "rootfs-rc10-manifest.json",
        "rc10-swu-manifest.json": build / "swu-rc10-manifest.json",
        "rc10-swu-minimal-manifest.json": build / "swu-rc10-minimal-manifest.json",
        "rc10-img-manifest.json": build / "img-rc10-manifest.json",
        "rc10-final-audit.json": logs / "phase3q-rc10-final-audit.json",
        "rc10-final-audit.log": logs / "phase3q-rc10-audit.log",
        "rc10-release-scan.json": logs / "rc10-release-scan.json",
        "rc10-release-scan.log": logs / "rc10-release-scan.log",
        "rc10-build.log": logs / "phase3q-rc10-build3.log",
        "rc10-overlay-manifest.json":
            rootfs / "usr/lib/sonicpad/overlay-managed/current/manifest.json",
        "rc10-overlay-rehearsals.json": rehearsal / "overlay-rehearsals.json",
        "rc10-runtime-rehearsals.json": rehearsal / "runtime-rehearsals.json",
        "rc10-overlay-rehearsal.log": logs / "phase3q-rehearsal-overlay-final.log",
        "rc10-runtime-rehearsal.log": logs / "phase3q-rehearsal-runtime-final.log",
        "rc10-m25-lab-result.json": logs / "phase3q-m25-lab-result3.json",
        "rc10-m25-lab.log": logs / "phase3q-m25-lab3.log",
        "rc10-extruder-lab-result.json": logs / "phase3q-extruder-lab-result3.json",
        "rc10-extruder-lab.log": logs / "phase3q-extruder-lab3.log",
        "rc10-upload-lab-result.json": logs / "phase3q-upload-lab-result2.json",
        "rc10-upload-lab.log": logs / "phase3q-upload-lab2.log",
        "rc10-nginx-lab-result.json": logs / "phase3q-nginx-lab-result.json",
        "rc10-nginx-lab.log": logs / "phase3q-nginx-lab.log",
        "full-suite-tools.log": logs / "phase3q-tools-final.log",
        "routing-proxy.log": logs / "phase3q-proxy-final.log",
        "real-klipper-catalog.log": logs / "phase3q-klipper-catalog.log",
        "phase3q-new-tests.log": logs / "phase3q-newtests2.log",
    }
    copied = {}
    for dest_name, src in copies.items():
        if not Path(src).is_file():
            raise SystemExit("missing evidence source: " + str(src))
        copied[dest_name] = copy_sanitized(src, ev / dest_name)

    rootfs_m = load_json(build / "rootfs-rc10-manifest.json")
    swu_m = load_json(build / "swu-rc10-manifest.json")
    swu_min_m = load_json(build / "swu-rc10-minimal-manifest.json")
    img_m = load_json(build / "img-rc10-manifest.json")
    audit = load_json(logs / "phase3q-rc10-final-audit.json")
    official_swu = Path(args.official_swu)

    # Slot effects for both SWUs, IMG and the audit policy view.
    (ev / "rc10-slot-effects.json").write_text(json.dumps({
        "schema": "sonicpad-phase3q-rc10-slot-effects/1",
        "full_swu": swu_m.get("slot_effects"),
        "minimal_swu": swu_min_m.get("slot_effects"),
        "phoenix_img": img_m.get("slot_effects"),
        "audit_slot_policy": audit.get("slot_policy"),
        "audit_verdict": audit.get("verdict"),
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Build inputs and versions (private paths represented as placeholders).
    build_inputs = {
        "schema": "sonicpad-phase3q-rc10-build-inputs/1",
        "candidate_version": "1.0.6.54.30",
        "release": "rc10",
        "rootfs_version": "1.0.6.54.30-rc10",
        "source_baseline_commit": BASELINE,
        "remediation_commits": COMMITS,
        "host": ("WSL Ubuntu Linux x86_64; Python 3.14 orchestration; target "
                 "ARM64 rootfs/chroot with vendor Python 3.7 and staged Python "
                 "3.12 runtime"),
        "official_rootfs": ("Creality SonicPad 1.0.6.54.20 official extraction "
                            "(tmp empty)"),
        "official_swu": {
            "kernel_sha256": sha_file(official_swu / "kernel"),
            "uboot_sha256": sha_file(official_swu / "uboot"),
            "sw_description_sha256": sha_file(official_swu / "sw-description"),
        },
        "runtime_bundle": {
            "path": "<private-input>/runtime-bundle-c3.tar.gz",
            "sha256": sha_file(args.runtime_bundle),
        },
        "recovery_template_sha256": sha_file(
            Path(args.inputs) / "recovery-template.img"),
        "bootguide_assets": rootfs_m.get("bootguide_assets"),
        "owner_acceptance_context": (
            "No RC10 physical acceptance, install, flash, reboot or live contact "
            "occurred in Phase 3Q. RC9 live state/evidence remains historical; "
            "RC10 candidate is private and not approved for physical use."),
        "tools": [
            "revival/tools/phase3_build_rc10.py",
            "revival/tools/phase3_build_rc4.py",
            "revival/tools/phase3_rootfs.py",
            "revival/tools/phase3_release.py",
            "revival/tools/phase3_swu.py",
            "revival/tools/phase3h_phoenix_img.py",
            "revival/tools/phase3h_rc7_boot.py",
            "revival/tools/phase3h_overlay_migration.py",
            "revival/tools/phase3q_boot.py",
            "revival/tools/phase3q_rc10_patches.py",
            "revival/tools/phase3q_runtime_patch.py",
            "revival/tools/phase3q_rc10_audit.py",
            "revival/tools/phase3q_rc10_rehearsals.py",
            "revival/tools/phase3q_m25_lab.py",
            "revival/tools/phase3q_extruder_lab.py",
            "revival/tools/phase3q_upload_lab.py",
            "revival/tools/phase3q_nginx_lab.py",
            "revival/tools/test_phase3q_rc10.py",
        ],
    }
    (ev / "build-inputs.json").write_text(
        json.dumps(build_inputs, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")

    source_files = [
        "revival/tools/phase3_assets/usr/lib/sonicpad/health_supervisor.py",
        "revival/tools/phase3_build_rc10.py",
        "revival/tools/phase3_build_rc4.py",
        "revival/tools/phase3_release.py",
        "revival/tools/phase3_rootfs.py",
        "revival/tools/phase3_runtime_manager.py",
        "revival/tools/phase3_swu.py",
        "revival/tools/phase3h_overlay_migration.py",
        "revival/tools/phase3h_phoenix_img.py",
        "revival/tools/phase3h_rc7_boot.py",
        "revival/tools/phase3j_bootguide_hotfix.py",
        "revival/tools/phase3k_multiprinter.py",
        "revival/tools/phase3m_compat_hotfix.py",
        "revival/tools/phase3m_klipper_compat.py",
        "revival/tools/phase3q_boot.py",
        "revival/tools/phase3q_rc10_patches.py",
        "revival/tools/phase3q_runtime_patch.py",
        "revival/tools/phase3q_rc10_audit.py",
        "revival/tools/phase3q_rc10_rehearsals.py",
        "revival/tools/phase3q_m25_lab.py",
        "revival/tools/phase3q_extruder_lab.py",
        "revival/tools/phase3q_upload_lab.py",
        "revival/tools/phase3q_nginx_lab.py",
        "revival/tools/phase3q_matrix.py",
        "revival/tools/phase3q_ledger.py",
        "revival/tools/phase3q_collect_evidence.py",
        "revival/tools/test_phase3q_rc10.py",
        "revival/tools/test_phase3m1_safety.py",
        "revival/tools/test_phase3n_rc8.py",
    ]
    (ev / "source-hashes.json").write_text(json.dumps({
        "schema": "sonicpad-phase3q-rc10-source-hashes/1",
        "baseline_commit": BASELINE,
        "remediation_commits": COMMITS,
        "files": {rel: sha_file(ROOT / rel) for rel in source_files},
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Artifact checksum list (labels only; bytes stay in the private bundle).
    artifacts = audit.get("artifacts", {})
    def _digest(value):
        return value.get("sha256") if isinstance(value, dict) else value
    checks = [
        ("rootfs-rc10.sqsh", _digest(artifacts.get("squashfs"))),
        ("release-rc10.tar.gz", _digest(artifacts.get("release_archive"))),
        ("swu-full/t800-sonic_lcd-ab_1.0.6.54.30.swu",
         _digest(artifacts.get("full_swu"))),
        ("swu-minimal/t800-sonic_lcd-ab_1.0.6.54.30.swu",
         _digest(artifacts.get("minimal_swu"))),
        ("img/t800-sonic_lcd_uart0-1.0.6.54.30.img",
         _digest(artifacts.get("phoenix_img"))),
    ]
    if any(not digest or len(str(digest)) != 64 for _, digest in checks):
        raise SystemExit("final audit artifacts missing expected SHA-256 digests")
    (ev / "rc10-artifact-checksums.sha256").write_text(
        "".join("%s  %s\n" % (digest, label) for label, digest in checks),
        encoding="utf-8")

    # Sanity-check JSON copies after string sanitization.
    for name in ("rc10-rootfs-manifest.json", "rc10-swu-manifest.json",
                 "rc10-swu-minimal-manifest.json", "rc10-img-manifest.json",
                 "rc10-final-audit.json", "rc10-overlay-manifest.json",
                 "rc10-overlay-rehearsals.json", "rc10-runtime-rehearsals.json",
                 "rc10-m25-lab-result.json", "rc10-extruder-lab-result.json",
                 "rc10-upload-lab-result.json", "rc10-release-scan.json",
                 "rc10-nginx-lab-result.json",
                 "rc10-slot-effects.json", "build-inputs.json",
                 "source-hashes.json"):
        text = (ev / name).read_text(encoding="utf-8")
        if "RC10_BUILD" in text and name == "build-inputs.json":
            pass
        json.loads(text)
    print(json.dumps({"evidence_dir": str(ev), "copied": len(copied),
                      "artifacts": artifacts}, sort_keys=True))


if __name__ == "__main__":
    main()
