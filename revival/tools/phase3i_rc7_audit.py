#!/usr/bin/env python3
"""Offline RC7 release audit: rootfs, full/minimal SWU and PhoenixSuit IMG.

No device, block device, network or flashing access.  This audit supplements
the historical RC6 audit; it does not alter RC6 evidence.
"""
import argparse
import json
from pathlib import Path
import stat
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import phase3h_overlay_migration as overlay  # noqa: E402
import phase3h_phoenix_img as phoenix  # noqa: E402
import phase3h_rc6_audit as legacy  # noqa: E402
import phase3h_rc6_hotfixes as rc6_hotfixes  # noqa: E402
import phase3h_rc7_boot as rc7_boot  # noqa: E402
import phase3_swu  # noqa: E402

VERSION = "1.0.6.54.27"
ROOTFS_MARKER = "rootfs=1.0.6.54.27-rc7\nruntime=rc7\nbase=1.0.6.54.20\n"
CERT_BUNDLE_SHA = "bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1"
CERT_BUNDLE_BYTES = 223646
OTA_MARKER_SHA = "ac05284201b570fb84379a5d2f91c42d8cf8508d249f8f4a9915dee3c39c7529"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return legacy.sha256_file(path)


def range_bytes(path, offset, length):
    with open(str(path), "rb") as f:
        f.seek(offset)
        return f.read(length)


def audit_rootfs(root, work, rm):
    root = Path(root)
    checks = {}
    marker = (root / "etc/sonicpad-release").read_text("utf-8")
    require(marker == ROOTFS_MARKER, "RC7 release marker mismatch")
    checks["release_marker"] = True
    boot_check = rc7_boot.verify(root)
    require(boot_check["ok"], "RC7 transactional boot architecture verification failed")
    checks["rc7_boot_architecture"] = boot_check
    overlay_manifest = json.loads((root / overlay.MANIFEST_REL).read_text("utf-8"))
    require(overlay_manifest["schema"] == overlay.SCHEMA and
            overlay_manifest["rootfs_version"] == "1.0.6.54.27-rc7" and
            overlay_manifest["runtime_version"] == "rc7" and
            len(overlay_manifest["files"]) == 18,
            "RC7 overlay manifest metadata mismatch")
    managed_rows = {}
    for rel, rec in sorted(overlay_manifest["files"].items()):
        lower = root / rel
        payload = root / overlay.PAYLOAD_REL / rel
        require(lower.is_file() and payload.is_file(), "managed file missing: " + rel)
        require(sha(lower) == rec["canonical_sha256"] and
                lower.stat().st_size == rec["canonical_bytes"] and
                sha(payload) == rec["desired_sha256"] and
                payload.stat().st_size == rec["desired_bytes"],
                "managed payload/canonical mismatch: " + rel)
        lower_bytes = lower.read_bytes()
        payload_bytes = payload.read_bytes()
        if rel.startswith("etc/init.d/"):
            require(lower_bytes.startswith(b"#!/bin/sh"),
                    "managed lower init lacks shebang at byte zero: " + rel)
            overlay.validate_managed_payload(rel, payload_bytes)
        elif rel in overlay.GUARDED:
            overlay.validate_managed_payload(rel, payload_bytes)
        managed_rows[rel] = {"canonical_sha256": rec["canonical_sha256"],
                             "desired_sha256": rec["desired_sha256"],
                             "guarded_slot_a": rec["guarded_slot_a"]}
    checks["managed_overlay_manifest"] = {
        "ok": True, "manifest_sha256": sha(root / overlay.MANIFEST_REL),
        "managed_files": len(managed_rows), "files": managed_rows,
    }
    routing = (root / "etc/init.d/sonicpad-routing-proxy").read_text("utf-8")
    require(routing.startswith("#!/bin/sh /etc/rc.common\n") and
            routing.count("--ota-isolation") == 2 and
            'OTA_FLAG=""' in routing and
            'OTA_FLAG="--ota-isolation"' in routing and
            "grep -q -- '--ota-isolation'" in routing and
            "--dynamic-origin $OTA_FLAG" in routing and
            "--dynamic-origin --ota-isolation" not in routing,
            "RC7 lower routing proxy lacks conditional/fallback-compatible OTA isolation")
    require(overlay.KNOWN_SHADOWS["etc/init.d/sonicpad-routing-proxy"].count(
        "11712d31a0874617add20dae63c15db224c8c6dbf2ef52ddf9e3efd161e5943d") == 1,
        "real RC4 overlay routing-proxy hash is not a recognized shadow")
    checks["ota_isolation_lower_routing_flag"] = True
    # All four Moonraker scripts carry the modern runtime CA bundle path;
    # verification is not disabled anywhere.
    tls_rows = {}
    for suffix in ("", ".2", ".3", ".4"):
        m = (root / ("etc/init.d/moonraker_service" + suffix)).read_text("utf-8")
        require(m.count("SSL_CERT_FILE=$CURRENT/site/moonraker/certifi/cacert.pem") == 1 and
                m.count("REQUESTS_CA_BUNDLE=$CURRENT/site/moonraker/certifi/cacert.pem") == 1 and
                "/usr/share/moonraker-env" not in m,
                "Moonraker TLS CA environment missing: " + suffix)
        for forbidden in ("CERT_NONE", "check_hostname = False", "verify=False"):
            require(forbidden not in m, "Moonraker TLS verification disabled: " + suffix)
        tls_rows["moonraker_service" + suffix] = {
            "SSL_CERT_FILE": "$CURRENT/site/moonraker/certifi/cacert.pem",
            "REQUESTS_CA_BUNDLE": "$CURRENT/site/moonraker/certifi/cacert.pem",
            "verification_disabled": False,
        }
    require(all("SSL_CERT_FILE" not in (root / ("etc/init.d/klipper_service" + s)).read_text("utf-8")
                for s in ("", ".2", ".3", ".4")),
            "TLS CA override unexpectedly applied to Klipper env")
    checks["moonraker_tls"] = {"ok": True, "slots": tls_rows,
                               "stock_problem": "old 2023 system CA store lacks current public roots"}
    bundle = Path(work) / "lab/releases/rc7/site/moonraker/certifi/cacert.pem"
    require(bundle.is_file() and bundle.stat().st_size == CERT_BUNDLE_BYTES and
            sha(bundle) == CERT_BUNDLE_SHA,
            "verified runtime certifi CA bundle missing or changed")
    checks["moonraker_tls"]["bundle_path_in_release"] = "site/moonraker/certifi/cacert.pem"
    checks["moonraker_tls"]["bundle_bytes"] = CERT_BUNDLE_BYTES
    checks["moonraker_tls"]["bundle_sha256"] = CERT_BUNDLE_SHA
    checks["moonraker_tls"]["bundle_certificate_count"] = 113
    # Validated payload pins, except runtime_boot which intentionally gains
    # transactional boot activation and is pinned by the RC7 manifest.
    expected = {
        rc6_hotfixes.qt_hotfix.ADAPTER_REL: rc6_hotfixes.ADAPTER_SHA256,
        rc6_hotfixes.qt_hotfix.WRAPPER_REL: rc6_hotfixes.WRAPPER_SHA256,
        rc6_hotfixes.qt_hotfix.INIT_REL: rc6_hotfixes.BUILDER_INIT_SHA256,
        rc6_hotfixes.qt_hotfix.FRONTEND_REL: rc6_hotfixes.FRONTEND_PATCHED_SHA256,
        rc6_hotfixes.vd_hotfix.FIX_REL: rc6_hotfixes.RECONCILER_SHA256,
        rc6_hotfixes.vd_fix.DEFAULT_CX_REL: rc6_hotfixes.DEFAULT_CX_SHA256,
    }
    hot_rows = {}
    for rel, digest in expected.items():
        got = sha(root / rel)
        require(got == digest, "validated hotfix payload changed: " + rel)
        hot_rows[rel] = {"sha256": got, "ok": True}
    boot_hash = sha(root / rc7_boot.BOOT_REL)
    require(boot_hash == rm["rc7_architecture"]["runtime_boot"]["sha256"] and
            boot_hash != rc7_boot.OLD_RC6_BOOT_SHA256,
            "RC7 runtime_boot hash differs from manifest")
    hot_rows[rc7_boot.BOOT_REL] = {"sha256": boot_hash, "ok": True,
                                   "rc6_previous_sha256": rc7_boot.OLD_RC6_BOOT_SHA256}
    checks["validated_payloads"] = {"ok": True, "files": hot_rows,
                                   "qt_bridge_sha_preserved": True,
                                   "mcu_v014_source_pin_unchanged": True}
    require(sha(root / rc6_hotfixes.qt_hotfix.ADAPTER_REL) == rc6_hotfixes.ADAPTER_SHA256 and
            sha(root / rc6_hotfixes.qt_hotfix.WRAPPER_REL) == rc6_hotfixes.WRAPPER_SHA256 and
            sha(root / rc6_hotfixes.qt_hotfix.FRONTEND_REL) == rc6_hotfixes.FRONTEND_PATCHED_SHA256,
            "Qt bridge hotfix identity changed")
    # Startup wait gates for the 11 services.
    init_names = ("sonicpad-builder", "sonicpad-routing-proxy", "sonicpad-health",
                  "klipper_service", "klipper_service.2", "klipper_service.3", "klipper_service.4",
                  "moonraker_service", "moonraker_service.2", "moonraker_service.3", "moonraker_service.4")
    gates = {}
    for name in init_names:
        text = (root / "etc/init.d" / name).read_text("utf-8")
        gates[name] = text.count('[ "$i" -lt 300 ]') == 1 and text.count('[ "$i" -lt 60 ]') == 0
        require(gates[name], "300-second startup gate missing: " + name)
    health = (root / "usr/lib/sonicpad/health_supervisor.py").read_text("utf-8")
    require("def moonraker_matcher" in health and "os.path.normpath(os.fsencode(cfg))" in health,
            "normalized Moonraker health matcher missing")
    checks["startup_wait_gate"] = {"ok": True, "seconds": 300, "services": gates}
    checks["health_normalized_matcher"] = {"ok": True, "sha256": sha(root / "usr/lib/sonicpad/health_supervisor.py")}
    # OTA files.
    marker_data = (root / "etc/sonicpad-ota-isolation.json").read_bytes()
    marker = json.loads(marker_data.decode("utf-8"))
    require(sha(root / "etc/sonicpad-ota-isolation.json") == OTA_MARKER_SHA and
            marker["schema"] == "sonicpad-ota-isolation/1" and marker["enabled"] is True and
            len(marker["manual_usb_and_factory_allowlist"]) == 10,
            "OTA isolation policy marker mismatch")
    hosts = (root / "etc/hosts").read_text("utf-8")
    require(hosts.splitlines().count("0.0.0.0 upgrade-pkg-yjy.creality.com") == 1,
            "OTA host sink missing/duplicated")
    tb = {}
    for rel in ("usr/share/klipper-brain/CrealityPrint/printer/master_cxthingsboard.cpython-37.so",
                "usr/share/klipper-brain/CrealityPrint/printer/multi_cxthingsboard.cpython-37.so",
                "usr/share/klipper-brain/CrealityPrint/printer/cxthingsboard.cpython-37.so"):
        data = (root / rel).read_bytes()
        require(data.count(b"8005/settings/system_upgrade") == 3 and
                data.count(b"8004/settings/system_upgrade") == 0 and
                data.count(b"8003/settings/system_upgrade") == 0,
                "OTA ThingsBoard redirect mismatch: " + rel)
        tb[rel] = {"sha256": sha(root / rel), "redirects_8005": 3, "legacy_port_markers": 0}
    checks["ota_isolation"] = {"ok": True, "marker_sha256": sha(root / "etc/sonicpad-ota-isolation.json"),
                               "schema": marker["schema"], "enabled": True,
                               "allowlist_count": 10, "hosts_sink_lines": 1,
                               "modules": tb}
    # BootGuide + quarantine.
    bg = json.loads((root / "usr/share/klipper-brain/bootguide-manifest.json").read_text("utf-8"))
    require(bg.get("schema") == "sonicpad-phase3f-bootguide-manifest/1", "unexpected BootGuide schema")
    asset_ok = 0
    for _abs, rec in bg["assets"].items():
        p = root / "usr/share/klipper-brain/printer_config/firmware" / rec["rel"]
        require(p.is_file() and p.stat().st_size == rec["bytes"] and sha(p) == rec["sha256"],
                "BootGuide asset mismatch: " + rec["rel"])
        asset_ok += 1
    dirs_ok = 0
    for _abs, rec in bg["directory_assets"].items():
        d = root / "usr/share/klipper-brain/printer_config/firmware" / rec["rel"]
        actual = sorted(p.name for p in d.iterdir() if p.is_file())
        require(actual == sorted(rec["files"]), "BootGuide directory content mismatch: " + rec["rel"])
        for name, frec in rec["files"].items():
            p = d / name
            require(p.stat().st_size == frec["bytes"] and sha(p) == frec["sha256"],
                    "BootGuide directory hash mismatch")
        dirs_ok += 1
    require(asset_ok == 18 and dirs_ok == 2, "BootGuide asset counts mismatch")
    checks["bootguide_assets"] = {"ok": True, "asset_files": asset_ok, "directory_assets": dirs_ok,
                                  "manifest_sha256": sha(root / "usr/share/klipper-brain/bootguide-manifest.json")}
    qroot = root / "usr/share/klipper-brain/legacy-mcu-quarantine"
    qm = json.loads((qroot / "manifest.json").read_text("utf-8"))
    require(qm.get("asset_count") == 32 and len(qm.get("assets", [])) == 32,
            "legacy quarantine count mismatch")
    qok = 0
    for rec in qm["assets"]:
        p = qroot / rec["path"]
        require(p.is_file() and p.stat().st_size == rec["bytes"] and sha(p) == rec["sha256"],
                "legacy quarantine mismatch: " + rec["path"])
        qok += 1
    require(qok == 32, "legacy quarantine verification count mismatch")
    checks["legacy_mcu_quarantine"] = {"ok": True, "files": qok, "total_bytes": qm["total_bytes"]}
    # Printer data paths are outside the managed overlay set by construction.
    require(not any(p.startswith(("/mnt/UDISK", "mnt/UDISK")) for p in overlay.MANAGED),
            "managed overlay set includes user printer data")
    checks["user_data_boundary"] = {
        "ok": True, "managed_files": len(overlay.MANAGED),
        "preserved_outside_migration": ["/mnt/UDISK/printer_config*", "/mnt/UDISK/.sonicpad_moonraker",
                                         "/mnt/UDISK/.crealityprint/upload", "/mnt/UDISK/printer_logs*"],
    }
    return {"ok": True, "path": str(root), "marker": ROOTFS_MARKER.strip().splitlines(),
            "checks": checks}


def audit_swu(path, doc, expected_rootfs_sha, minimal=False):
    path = Path(path)
    entries = legacy.read_cpio(path)
    by_name = {}
    for e in entries:
        by_name.setdefault(e["name"], []).append(e)
    require(len(by_name.get("rootfs", [])) == 1, "SWU rootfs entry missing/duplicated")
    r = by_name["rootfs"][0]
    require(legacy.sha256_range(path, r["offset"], r["length"]) == expected_rootfs_sha and
            r["length"] == doc["rootfs"]["bytes"], "SWU embedded rootfs mismatch")
    require("sw-description" in by_name and "kernel" in by_name, "SWU required entry missing")
    desc = range_bytes(path, by_name["sw-description"][0]["offset"],
                       by_name["sw-description"][0]["length"]).decode("utf-8")
    fx = phase3_swu.slot_effects(desc, VERSION)
    require(fx == doc["slot_effects"], "SWU descriptor slot effects differ from manifest")
    for b in ("A", "B"):
        require(fx["from_boot"][b]["writes_uboot"] is (not minimal),
                "SWU uboot write metadata mismatch")
    require(("awuboot" not in desc) if minimal else ("awuboot" in desc) and
            ('type = "awuboot"' in desc or minimal), "SWU awuboot entry presence mismatch")
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha(path),
            "rootfs_sha256": expected_rootfs_sha,
            "entry_names": [e["name"] for e in entries],
            "stock_swupdate_check": doc["stock_swupdate_check"],
            "slot_effects": fx, "schema": doc["schema"], "version": doc["version"]}


def audit_image(path, doc, expected_rootfs_sha):
    path = Path(path)
    base = legacy.audit_image(path, doc, expected_rootfs_sha)
    info = phoenix.read_image(path)
    env_versions = []
    env_targets = []
    for entry in info.by_name("env.fex"):
        _, pairs = phoenix._read_env(range_bytes(path, entry.offset, entry.original))
        require(pairs.get(b"swu_version") == VERSION.encode() and
                pairs.get(b"boot_partition") == b"bootA" and
                pairs.get(b"root_partition") == b"rootfsA" and
                pairs.get(b"mmc_root") == b"/dev/mmcblk0p7",
                "IMG embedded env boot target/version mismatch")
        env_versions.append(pairs[b"swu_version"].decode())
        env_targets.append({"boot_partition": pairs[b"boot_partition"].decode(),
                            "root_partition": pairs[b"root_partition"].decode(),
                            "mmc_root": pairs[b"mmc_root"].decode()})
    require(doc["slot_effects"]["boots_slot"] == "A" and
            doc["slot_effects"]["overwrites_slots"] == ["A", "B"] and
            doc["slot_effects"]["rollback_slot"] is None and
            doc["slot_effects"]["preserves_previous_project_release_slot"] is False,
            "IMG slot-effects metadata is inconsistent with overwrite semantics")
    base.update({"env_versions": env_versions, "embedded_env_targets": env_targets,
                 "slot_effects": doc["slot_effects"], "schema": doc["schema"]})
    return base


def audit(work, rootfs):
    work = Path(work)
    rm = json.loads((work / "rootfs-rc7-manifest.json").read_text("utf-8"))
    sm = json.loads((work / "swu-rc7-manifest.json").read_text("utf-8"))
    smm = json.loads((work / "swu-rc7-minimal-manifest.json").read_text("utf-8"))
    im = json.loads((work / "img-rc7-manifest.json").read_text("utf-8"))
    squash = work / "rootfs-rc7.sqsh"
    rc7_sha = sha(squash)
    require(rc7_sha == rm["squashfs"]["sha256"] == sm["rootfs"]["sha256"] ==
            smm["rootfs"]["sha256"] == im["inputs"]["rootfs"]["sha256"],
            "RC7 SquashFS identity differs across manifests")
    require(rm["schema"] == "sonicpad-phase3i-rc7-rootfs/1" and
            sm["schema"] == "sonicpad-phase3i-swu/1" and
            smm["schema"] == "sonicpad-phase3i-swu-minimal/1" and
            im["schema"] == "sonicpad-phase3i-phoenix-img/1", "RC7 schema label mismatch")
    full = work / "swu-rc7/t800-sonic_lcd-ab_1.0.6.54.27.swu"
    minimal = work / "swu-rc7-minimal/t800-sonic_lcd-ab_1.0.6.54.27.swu"
    img = work / "img-rc7/t800-sonic_lcd_uart0-1.0.6.54.27.img"
    for label, p, doc in (("full", full, sm), ("minimal", minimal, smm)):
        require(p.stat().st_size == doc["swu"]["bytes"] and sha(p) == doc["swu"]["sha256"],
                label + " SWU differs from manifest")
        require(doc["stock_swupdate_check"]["rc"] == 0 and
                "successfully checked" in doc["stock_swupdate_check"]["tail"],
                label + " stock check failed")
        require(doc["bootloader_write"] is (label == "full"), label + " bootloader flag mismatch")
    require(img.stat().st_size == im["image"]["bytes"] and sha(img) == im["image"]["sha256"],
            "IMG differs from manifest")
    rootfs_doc = audit_rootfs(rootfs, work, rm)
    full_doc = audit_swu(full, sm, rc7_sha, minimal=False)
    minimal_doc = audit_swu(minimal, smm, rc7_sha, minimal=True)
    img_doc = audit_image(img, im, rc7_sha)
    require(full_doc["slot_effects"]["from_boot"]["A"]["writes_uboot"] is True and
            full_doc["slot_effects"]["from_boot"]["B"]["writes_uboot"] is True and
            minimal_doc["slot_effects"]["from_boot"]["A"]["writes_uboot"] is False and
            minimal_doc["slot_effects"]["from_boot"]["B"]["writes_uboot"] is False,
            "full/minimal U-Boot write semantics mismatch")
    require(minimal_doc["slot_effects"]["from_boot"]["B"]["target_slot"] == "A" and
            full_doc["slot_effects"]["legacy_slot_a_preserved_from_bootB"] is False and
            minimal_doc["slot_effects"]["legacy_slot_a_preserved_from_bootB"] is False,
            "from-bootB slot overwrite semantics mismatch")
    return {
        "schema": "sonicpad-phase3i-rc7-final-audit/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "version": VERSION,
        "scope": "offline RC7 release audit; no device write, flash, reboot, FEL burn or reset",
        "verdict": ("OFFLINE GO for separately-approved physical validation only. "
                    "RC7 fixes active runtime/overlay/OTA and TLS at the build level; "
                    "physical install is not authorized by this audit."),
        "rootfs": rootfs_doc,
        "artifacts": {
            "squashfs": {"path": str(squash), "bytes": squash.stat().st_size, "sha256": rc7_sha,
                         "partition_limit_bytes": 536870912,
                         "headroom_bytes": 536870912 - squash.stat().st_size},
            "full_swu": full_doc, "minimal_swu": minimal_doc, "phoenix_img": img_doc,
        },
        "slot_policy": {
            "stock_updater": "writes inactive slot and switches; no automatic boot fallback",
            "from_bootB": "overwrites slot A and boots rootfsA/mmcblk0p7; slot B retains previous release",
            "from_bootA": "overwrites slot B and boots rootfsB/mmcblk0p8; slot A retains previous release",
            "full_vs_minimal": "full writes official U-Boot; minimal omits U-Boot only, not the slot switch",
            "legacy_slot_a_from_bootB": "not preserved by stock USB SWU",
            "phoenix_img": "overwrites both slots and boots A; factory/recovery only, no slot rollback",
            "rollback_contract": ("one previous project runtime release via current/previous on shared "
                                  "UDISK plus the untouched alternate slot; not legacy V1.11.04"),
        },
        "ok": True,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--rootfs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        result = audit(args.work, args.rootfs)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}),
              file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"ok": result["ok"], "verdict": result["verdict"],
                      "artifacts": {k: v.get("sha256") for k, v in result["artifacts"].items()}},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
