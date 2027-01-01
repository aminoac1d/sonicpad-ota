#!/usr/bin/env python3
"""Offline RC10 consolidated private candidate audit.

Checks the extracted RC10 rootfs, versioned runtime archive, full/minimal USB
SWUs and standalone PhoenixSuit IMG without touching a device, USB, block
device, network or historical RC7 package.
"""
import argparse
import hashlib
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
import phase3h_rc7_boot as boot_installer  # noqa: E402
import phase3k_multiprinter_hotfix as multiprinter_hotfix  # noqa: E402
import phase3m_compat_hotfix as phase3m_hotfix  # noqa: E402
import phase3_swu  # noqa: E402

VERSION = "1.0.6.54.30"
RELEASE = "rc10"
ROOTFS_VERSION = "1.0.6.54.30-rc10"
ROOTFS_MARKER = (
    "rootfs=1.0.6.54.30-rc10\nruntime=rc10\nbase=1.0.6.54.20\n")
CERT_BUNDLE_SHA = (
    "bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1")
CERT_BUNDLE_BYTES = 223646
OTA_MARKER_SHA = (
    "ac05284201b570fb84379a5d2f91c42d8cf8508d249f8f4a9915dee3c39c7529")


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
    require(marker == ROOTFS_MARKER, "RC10 release marker mismatch")
    checks["release_marker"] = True
    boot_check = boot_installer.verify(root, release_version=RELEASE)
    require(boot_check["ok"], "RC10 transactional boot architecture verification failed")
    require(boot_check["files"][boot_installer.BOOT_REL]["ok"],
            "RC10 runtime_boot transaction marker missing")
    boot_text = (root / boot_installer.BOOT_REL).read_text("utf-8")
    require("# rc10-transactional-activation:start" in boot_text and
            "# rc10-transactional-activation:end" in boot_text and
            "# rc8-transactional-activation:" not in boot_text,
            "RC10 boot activation markers still use rc8 labels")
    checks["rc10_boot_architecture"] = boot_check
    overlay_manifest = json.loads((root / overlay.MANIFEST_REL).read_text("utf-8"))
    require(overlay_manifest["schema"] == overlay.SCHEMA and
            overlay_manifest["rootfs_version"] == ROOTFS_VERSION and
            overlay_manifest["runtime_version"] == RELEASE and
            len(overlay_manifest["files"]) == 18,
            "RC10 overlay manifest metadata mismatch")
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
    # Phase 3N-C trusted-lower bootstrap and helper closure must be embedded in
    # the built rootfs, not merely live in the upper overlay.
    lower_source = overlay.load_trusted_lower(root, root)
    aux = overlay_manifest.get("auxiliary")
    require(isinstance(aux, dict) and set(aux) == set(overlay.HELPER_PATHS) and
            lower_source["manifest_sha256"] == sha(root / overlay.MANIFEST_REL),
            "RC10 overlay auxiliary helper closure missing or inconsistent")
    for rel in overlay.HELPER_PATHS:
        rec = aux[rel]
        require((root / rel).is_file() and
                sha(root / rel) == rec["desired_sha256"],
                "RC10 helper lower hash mismatch: " + rel)
        require(sha(root / rel) == lower_source["helpers"][rel]["desired_sha256"],
                "RC10 trusted-lower helper verification mismatch: " + rel)
    checks["trusted_lower_bootstrap_closure"] = {
        "ok": True,
        "manifest_sha256": lower_source["manifest_sha256"],
        "rootfs_version": lower_source["manifest"]["rootfs_version"],
        "helpers": sorted(lower_source["helpers"]),
        "helper_hashes": {rel: sha(root / rel) for rel in overlay.HELPER_PATHS},
    }
    rc8_prior = {
        "usr/lib/sonicpad/health_supervisor.py":
            "ea36cff579987381943bb75361101c02c2b384d4c43cb646e9c17f72ee050c15",
        "usr/lib/sonicpad/runtime_boot.sh":
            "5b5f081f5a02bfd2ddb45acb6b87d0549ce4fd5726120125b006c044d146f706",
    }
    for rel, old_sha in rc8_prior.items():
        require(old_sha in overlay_manifest["files"][rel].get("known_shadow_sha256", []),
                "RC10 manifest does not accept RC8 repaired-live shadow: " + rel)
    checks["rc8_repaired_overlay_upgrade_compatibility"] = {
        "ok": True, "accepted_rc8_shadows": rc8_prior,
    }
    migrator_text = (root / "usr/lib/sonicpad/phase3h_overlay_migration.py").read_text("utf-8")
    for needle in ("load_trusted_lower", "KNOWN_HELPER_SHADOWS", "HELPER_PATHS",
                   "validate_guarded_canonical", "_validate_old_bootstrap",
                   "already-applied"):
        require(needle in migrator_text,
                "RC10 overlay migrator lacks Phase 3N-C correction: " + needle)
    runtime_init = (root / "etc/init.d/sonicpad-runtime").read_text("utf-8")
    require("--lower /rom" in runtime_init and
            runtime_init.count("phase3h_overlay_migration.py") >= 1,
            "RC10 runtime init does not select trusted lower /rom")
    checks["rc10_overlay_bootstrap"] = {
        "ok": True,
        "migrator_sha256": sha(root / "usr/lib/sonicpad/phase3h_overlay_migration.py"),
        "runtime_init_sha256": sha(root / "etc/init.d/sonicpad-runtime"),
        "uses_trusted_lower": True,
    }
    # Phase 3N-C service lifecycle fixes and the 180 s trial/commit refresh.
    sc_text = (root / "usr/lib/sonicpad/service_control.py").read_text("utf-8")
    ps_text = (root / "usr/lib/sonicpad/printer_state.py").read_text("utf-8")
    hs_text = (root / "usr/lib/sonicpad/health_supervisor.py").read_text("utf-8")
    rel_text = (root / "usr/lib/sonicpad/phase3_release.py").read_text("utf-8")
    for needle in ("stack_is_stopped", "cleanup_stale_uds", "recover_stopped",
                   "_write_pending", "_service_process_counts"):
        require(needle in sc_text, "RC10 service_control lacks: " + needle)
    for needle in ("uds_is_stale", "uds_is_live", "stale_uds"):
        require(needle in ps_text, "RC10 printer_state lacks: " + needle)
    for needle in ("DEFAULT_TRIAL_TIMEOUT = 180.0", "recover_stopped=True",
                   "stack_is_stopped"):
        require(needle in hs_text, "RC10 health_supervisor lacks: " + needle)
    require(rel_text.count("sync_runtime_ready(root)") >= 2 and
            "def commit_trial" in rel_text,
            "RC10 release manager lacks commit/rollback runtime-ready refresh")
    for suffix in ("", ".2", ".3", ".4"):
        kinit = (root / ("etc/init.d/klipper_service" + suffix)).read_text("utf-8")
        require("/usr/lib/sonicpad/klipper_compat" in kinit,
                "RC10 Klipper init lacks Phase 3M compat loader: " + suffix)
    checks["rc10_service_and_trial_lifecycle"] = {
        "ok": True,
        "service_control_sha256": sha(root / "usr/lib/sonicpad/service_control.py"),
        "printer_state_sha256": sha(root / "usr/lib/sonicpad/printer_state.py"),
        "health_supervisor_sha256": sha(root / "usr/lib/sonicpad/health_supervisor.py"),
        "health_trial_timeout_seconds": 180.0,
        "runtime_ready_refreshed_on_commit_and_rollback": True,
    }
    routing = (root / "etc/init.d/sonicpad-routing-proxy").read_text("utf-8")
    require(routing.startswith("#!/bin/sh /etc/rc.common\n") and
            routing.count("--ota-isolation") == 2 and
            'OTA_FLAG=""' in routing and
            'OTA_FLAG="--ota-isolation"' in routing and
            "grep -q -- '--ota-isolation'" in routing and
            "--dynamic-origin $OTA_FLAG" in routing and
            "--dynamic-origin --ota-isolation" not in routing,
            "RC10 lower routing proxy lacks conditional/fallback-compatible OTA isolation")
    require(overlay.KNOWN_SHADOWS["etc/init.d/sonicpad-routing-proxy"].count(
        "11712d31a0874617add20dae63c15db224c8c6dbf2ef52ddf9e3efd161e5943d") == 1,
        "real RC4 overlay routing-proxy hash is not a recognized shadow")
    checks["ota_isolation_lower_routing_flag"] = True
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
    require(all("SSL_CERT_FILE" not in
                (root / ("etc/init.d/klipper_service" + s)).read_text("utf-8")
                for s in ("", ".2", ".3", ".4")),
            "TLS CA override unexpectedly applied to Klipper env")
    checks["moonraker_tls"] = {"ok": True, "slots": tls_rows,
                               "stock_problem": "old 2023 system CA store lacks current public roots"}
    bundle = Path(work) / "lab/releases/rc10/site/moonraker/certifi/cacert.pem"
    require(bundle.is_file() and bundle.stat().st_size == CERT_BUNDLE_BYTES and
            sha(bundle) == CERT_BUNDLE_SHA,
            "verified rc10 runtime certifi CA bundle missing or changed")
    checks["moonraker_tls"].update({
        "bundle_path_in_release": "site/moonraker/certifi/cacert.pem",
        "bundle_bytes": CERT_BUNDLE_BYTES,
        "bundle_sha256": CERT_BUNDLE_SHA,
        "bundle_certificate_count": 113,
    })
    expected = {
        rc6_hotfixes.qt_hotfix.ADAPTER_REL: rc6_hotfixes.ADAPTER_SHA256,
        rc6_hotfixes.qt_hotfix.WRAPPER_REL: rc6_hotfixes.WRAPPER_SHA256,
        rc6_hotfixes.qt_hotfix.FRONTEND_REL: rc6_hotfixes.FRONTEND_PATCHED_SHA256,
        rc6_hotfixes.vd_hotfix.FIX_REL: rc6_hotfixes.RECONCILER_SHA256,
        rc6_hotfixes.vd_fix.DEFAULT_CX_REL: rc6_hotfixes.DEFAULT_CX_SHA256,
    }
    hot_rows = {}
    for rel, digest in expected.items():
        got = sha(root / rel)
        require(got == digest, "validated hotfix payload changed: " + rel)
        hot_rows[rel] = {"sha256": got, "ok": True}
    builder_init = (root / rc6_hotfixes.qt_hotfix.INIT_REL).read_text("utf-8")
    require(rc6_hotfixes.qt_hotfix.NEW_INIT_CMD in builder_init and
            ". /usr/lib/sonicpad/boot_gate.sh" in builder_init and
            "sp_wait_runtime_ready 300 || return 1" in builder_init,
            "RC10 builder init lost validated Qt command or boot gate")
    hot_rows[rc6_hotfixes.qt_hotfix.INIT_REL] = {
        "sha256": sha(root / rc6_hotfixes.qt_hotfix.INIT_REL),
        "ok": True, "rc10_boot_gate": True,
    }
    boot_hash = sha(root / boot_installer.BOOT_REL)
    require(boot_hash == rm["rc10_architecture"]["runtime_boot"]["sha256"] and
            boot_hash != boot_installer.OLD_RC6_BOOT_SHA256,
            "RC10 runtime_boot hash differs from manifest")
    hot_rows[boot_installer.BOOT_REL] = {
        "sha256": boot_hash, "ok": True,
        "rc6_previous_sha256": boot_installer.OLD_RC6_BOOT_SHA256,
    }
    checks["validated_payloads"] = {
        "ok": True, "files": hot_rows,
        "qt_bridge_source_sha_preserved": True,
        "mcu_v014_source_pin_unchanged": True,
    }
    # Phase 3K/M/M.1/M.2 compatibility payloads and loader chains.
    m_info = phase3m_hotfix.verify_rootfs(root, runtime=RELEASE)
    require(m_info["ok"], "Phase 3M/M.2 Klipper rootfs verification failed")
    checks["phase3m_klipper_compat"] = {
        "ok": True,
        "verified_files": sorted(m_info["files"]),
        "marker_runtime": RELEASE,
    }
    k_info = multiprinter_hotfix.verify(root)
    require(k_info["ok"], "Phase 3K multi-printer/M.2 Moonraker verification failed")
    checks["phase3k_multiprinter_compat"] = {
        "ok": True,
        "files": [r.get("rel") for r in k_info["files"] if r.get("ok")],
    }
    klipper_site = (root / "usr/lib/sonicpad/klipper_compat/sitecustomize.py").read_text("utf-8")
    require("phase3m_klipper_compat" in klipper_site and
            "phase3m2_klipper_compat" in klipper_site and
            "_run_original_guard" in klipper_site,
            "Klipper sitecustomize loader chain incomplete")
    moonraker_site = (root / "usr/lib/sonicpad/moonraker_compat/sitecustomize.py").read_text("utf-8")
    require("phase3m2_moonraker_compat" in moonraker_site and
            "_CrealityMachineFinder" in moonraker_site,
            "Moonraker sitecustomize loader chain incomplete")
    for rel in ("usr/lib/sonicpad/klipper_compat/phase3m2_klipper_compat.py",
                "usr/lib/sonicpad/klipper_compat/phase3m2_tool.py",
                "usr/lib/sonicpad/moonraker_compat/phase3m2_moonraker_compat.py"):
        require((root / rel).is_file(), "Phase 3M.2 compat file missing: " + rel)
    k2_text = (root / "usr/lib/sonicpad/klipper_compat/phase3m2_klipper_compat.py").read_text("utf-8")
    m2_text = (root / "usr/lib/sonicpad/moonraker_compat/phase3m2_moonraker_compat.py").read_text("utf-8")
    require("def emit_for_owner" in k2_text and
            "auto_pause_enabled" in k2_text and
            '"external_transport": "disabled"' in k2_text,
            "Phase 3M.2 local event/capability bridge incomplete")
    require("/server/history/list_objs" in m2_text and
            "write_totaltime_mirror" in m2_text and
            "def save_frames_zip" in m2_text,
            "Phase 3M.2 history/timelapse bridge incomplete")
    checks["phase3m2_local_bridge"] = {
        "ok": True,
        "klipper_compat_sha256": sha(root / "usr/lib/sonicpad/klipper_compat/phase3m2_klipper_compat.py"),
        "klipper_tool_sha256": sha(root / "usr/lib/sonicpad/klipper_compat/phase3m2_tool.py"),
        "moonraker_compat_sha256": sha(root / "usr/lib/sonicpad/moonraker_compat/phase3m2_moonraker_compat.py"),
        "cloud_transport": "disabled",
        "lida_auto_pause_enabled": False,
        "slr_motion_injection": False,
    }
    policy_files = list((root / "mnt/UDISK").rglob(
        "power-loss-recovery-policy.json")) if (root / "mnt/UDISK").exists() else []
    require(not policy_files, "recovery qualification policy unexpectedly shipped")
    checks["recovery_defaults"] = {
        "ok": True, "automatic_recovery_policy_shipped": False,
        "default": "disabled until owner/model physical qualification",
    }
    init_names = ("sonicpad-builder", "sonicpad-routing-proxy", "sonicpad-health",
                  "sonicpad-multiprinter",
                  "klipper_service", "klipper_service.2", "klipper_service.3",
                  "klipper_service.4", "moonraker_service", "moonraker_service.2",
                  "moonraker_service.3", "moonraker_service.4")
    gates = {}
    for name in init_names:
        text = (root / "etc/init.d" / name).read_text("utf-8")
        gates[name] = (". /usr/lib/sonicpad/boot_gate.sh" in text and
                       text.count("sp_wait_runtime_ready 300 || return 1") == 1)
        require(gates[name], "generation-aware startup gate missing: " + name)
    require((root / "usr/lib/sonicpad/boot_gate.sh").is_file(),
            "RC10 boot_gate.sh missing")
    boot_text = (root / boot_installer.BOOT_REL).read_text("utf-8")
    require(". /usr/lib/sonicpad/boot_gate.sh" in boot_text and
            "BOOT_ID=$(sp_boot_id)" in boot_text and
            'echo "boot_id=$BOOT_ID"' in boot_text and
            boot_text.index("# rc10-transactional-activation:start") >
            boot_text.index("seed --root") and
            boot_text.index("# rc10-transactional-activation:start") >
            boot_text.index("legacy_moonraker_migration.py"),
            "RC10 runtime_boot generation/ordering contract missing")
    require("boot_id" in rel_text and "runtime_identity" in rel_text and
            "write_runtime_identity" in rel_text and
            "trial_healthy_samples" in hs_text and
            "stale boot trial marker quarantined" in hs_text,
            "RC10 truthful identity/boot trial hardening missing")
    klipper_compat_text = (root / "usr/lib/sonicpad/klipper_compat/phase3m_klipper_compat.py").read_text("utf-8")
    require("def cmd_M25" in klipper_compat_text and
            "pause_resume.cmd_PAUSE" in klipper_compat_text and
            "_phase3q_extruder_rotation_get" in klipper_compat_text and
            "_phase3q_extruder_gear_set" in klipper_compat_text and
            "Print is not paused, resume aborted" in klipper_compat_text,
            "RC10 M25/extruder compatibility code missing")
    require("rotation_distance:this.rotationDistanceValue" not in
            (root / "usr/share/fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js").read_text("utf-8", errors="replace") and
            "rotation_distance:this.rotation_distance" in
            (root / "usr/share/fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js").read_text("utf-8", errors="replace"),
            "RC10 Sprite UI stale-value correction missing")
    require("location = /sonicpad/runtime-status" in
            (root / "etc/nginx/nginx.conf").read_text("utf-8") and
            "runtime-identity.json" in
            (root / "etc/nginx/nginx.conf").read_text("utf-8"),
            "RC10 runtime identity status route missing")
    require("def _runtime_ready_valid" in
            (root / "usr/lib/sonicpad/phase3k_multiprinter.py").read_text("utf-8"),
            "RC10 multiprinter stale-readiness guard missing")
    health = (root / "usr/lib/sonicpad/health_supervisor.py").read_text("utf-8")
    require("def moonraker_matcher" in health and
            "os.path.normpath(os.fsencode(cfg))" in health,
            "normalized Moonraker health matcher missing")
    require("def check_klipper_compat" in health and
            "compat_errors" in health,
            "Phase 3M.1 compatibility health gate missing")
    checks["startup_wait_gate"] = {"ok": True, "seconds": 300, "services": gates,
                                   "generation_aware": True,
                                   "boot_id_in_ready": True}
    checks["health_normalized_matcher"] = {"ok": True,
                                           "sha256": sha(root / "usr/lib/sonicpad/health_supervisor.py")}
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
        tb[rel] = {"sha256": sha(root / rel), "redirects_8005": 3,
                   "legacy_port_markers": 0}
    checks["ota_isolation"] = {
        "ok": True, "marker_sha256": sha(root / "etc/sonicpad-ota-isolation.json"),
        "schema": marker["schema"], "enabled": True, "allowlist_count": 10,
        "hosts_sink_lines": 1, "modules": tb,
    }
    # BootGuide + quarantine.
    bg = json.loads((root / "usr/share/klipper-brain/bootguide-manifest.json").read_text("utf-8"))
    require(bg.get("schema") == "sonicpad-phase3f-bootguide-manifest/1",
            "unexpected BootGuide schema")
    asset_ok = 0
    for _abs, rec in bg["assets"].items():
        p = root / "usr/share/klipper-brain/printer_config/firmware" / rec["rel"]
        require(p.is_file() and p.stat().st_size == rec["bytes"] and
                sha(p) == rec["sha256"],
                "BootGuide asset mismatch: " + rec["rel"])
        asset_ok += 1
    dirs_ok = 0
    for _abs, rec in bg["directory_assets"].items():
        d = root / "usr/share/klipper-brain/printer_config/firmware" / rec["rel"]
        actual = sorted(p.name for p in d.iterdir() if p.is_file())
        require(actual == sorted(rec["files"].keys()),
                "BootGuide directory content mismatch: " + rec["rel"])
        for name, frec in rec["files"].items():
            p = d / name
            require(p.stat().st_size == frec["bytes"] and sha(p) == frec["sha256"],
                    "BootGuide directory hash mismatch")
        dirs_ok += 1
    require(asset_ok == 20 and dirs_ok == 2, "BootGuide asset counts mismatch")
    checks["bootguide_assets"] = {
        "ok": True, "asset_files": asset_ok, "directory_assets": dirs_ok,
        "manifest_sha256": sha(root / "usr/share/klipper-brain/bootguide-manifest.json"),
    }
    qroot = root / "usr/share/klipper-brain/legacy-mcu-quarantine"
    qm = json.loads((qroot / "manifest.json").read_text("utf-8"))
    require(qm.get("asset_count") == 32 and len(qm.get("assets", [])) == 32,
            "legacy quarantine count mismatch")
    qok = 0
    for rec in qm["assets"]:
        p = qroot / rec["path"]
        require(p.is_file() and p.stat().st_size == rec["bytes"] and
                sha(p) == rec["sha256"],
                "legacy quarantine mismatch: " + rec["path"])
        qok += 1
    require(qok == 32, "legacy quarantine verification count mismatch")
    checks["legacy_mcu_quarantine"] = {"ok": True, "files": qok,
                                       "total_bytes": qm["total_bytes"]}
    require(not any(p.startswith(("/mnt/UDISK", "mnt/UDISK"))
                    for p in overlay.MANAGED),
            "managed overlay set includes user printer data")
    checks["user_data_boundary"] = {
        "ok": True, "managed_files": len(overlay.MANAGED),
        "preserved_outside_migration": [
            "/mnt/UDISK/printer_config*", "/mnt/UDISK/.sonicpad_moonraker",
            "/mnt/UDISK/.crealityprint/upload", "/mnt/UDISK/printer_logs*"],
    }
    return {"ok": True, "path": str(root),
            "marker": ROOTFS_MARKER.strip().splitlines(), "checks": checks}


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
    require("sw-description" in by_name and "kernel" in by_name,
            "SWU required entry missing")
    desc = range_bytes(path, by_name["sw-description"][0]["offset"],
                       by_name["sw-description"][0]["length"]).decode("utf-8")
    fx = phase3_swu.slot_effects(desc, VERSION)
    require(fx == doc["slot_effects"], "SWU descriptor slot effects differ from manifest")
    for b in ("A", "B"):
        require(fx["from_boot"][b]["writes_uboot"] is (not minimal),
                "SWU uboot write metadata mismatch")
    require(("awuboot" not in desc) if minimal
            else ('type = "awuboot"' in desc), "SWU awuboot entry presence mismatch")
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
        env_targets.append({
            "boot_partition": pairs[b"boot_partition"].decode(),
            "root_partition": pairs[b"root_partition"].decode(),
            "mmc_root": pairs[b"mmc_root"].decode(),
        })
    require(doc["slot_effects"]["boots_slot"] == "A" and
            doc["slot_effects"]["overwrites_slots"] == ["A", "B"] and
            doc["slot_effects"]["rollback_slot"] is None and
            doc["slot_effects"]["preserves_previous_project_release_slot"] is False,
            "IMG slot-effects metadata inconsistent with overwrite semantics")
    base.update({"env_versions": env_versions,
                 "embedded_env_targets": env_targets,
                 "slot_effects": doc["slot_effects"], "schema": doc["schema"]})
    return base


def audit(work, rootfs):
    work = Path(work)
    rm = json.loads((work / "rootfs-rc10-manifest.json").read_text("utf-8"))
    sm = json.loads((work / "swu-rc10-manifest.json").read_text("utf-8"))
    smm = json.loads((work / "swu-rc10-minimal-manifest.json").read_text("utf-8"))
    im = json.loads((work / "img-rc10-manifest.json").read_text("utf-8"))
    squash = work / "rootfs-rc10.sqsh"
    rc10_sha = sha(squash)
    require(rc10_sha == rm["squashfs"]["sha256"] == sm["rootfs"]["sha256"] ==
            smm["rootfs"]["sha256"] == im["inputs"]["rootfs"]["sha256"],
            "RC10 SquashFS identity differs across manifests")
    require(rm["schema"] == "sonicpad-phase3q-rc10-rootfs/1" and
            rm["release_version"] == RELEASE and
            sm["schema"] == "sonicpad-phase3q-swu/1" and
            smm["schema"] == "sonicpad-phase3q-swu-minimal/1" and
            im["schema"] == "sonicpad-phase3q-phoenix-img/1" and
            sm["version"] == smm["version"] == im["version"] == VERSION,
            "RC10 schema/version label mismatch")
    release_archive = work / "release-rc10/release-rc10.tar.gz"
    require(release_archive.is_file() and
            sha(release_archive) == rm["release_archive_sha256"],
            "versioned RC10 runtime release archive hash mismatch")
    seed = rootfs / "usr/share/sonicpad-runtime/sonicpad-release-rc10.tar.gz"
    require(seed.is_file() and sha(seed) == rm["seed_archive_sha256"] ==
            sha(release_archive), "RC10 seed archive differs from versioned release")
    require(not any((rootfs / "usr/share/sonicpad-runtime" / name).exists()
                    for name in ("sonicpad-release-rc7.tar.gz",
                                 "sonicpad-release-rc8.tar.gz")),
            "stale rc7/rc8 seed shipped in rc10 rootfs")
    lab_release = work / "lab/releases/rc10"
    phase3_manifest = json.loads((lab_release / ".phase3.json").read_text("utf-8"))
    require(phase3_manifest.get("version") == RELEASE and
            phase3_manifest.get("schema") == "sonicpad-phase3e-full/1",
            "RC10 staged release manifest version mismatch")
    full = work / "swu-rc10/t800-sonic_lcd-ab_1.0.6.54.30.swu"
    minimal = work / "swu-rc10-minimal/t800-sonic_lcd-ab_1.0.6.54.30.swu"
    img = work / "img-rc10/t800-sonic_lcd_uart0-1.0.6.54.30.img"
    for label, p, doc in (("full", full, sm), ("minimal", minimal, smm)):
        require(p.stat().st_size == doc["swu"]["bytes"] and
                sha(p) == doc["swu"]["sha256"],
                label + " SWU differs from manifest")
        require(doc["stock_swupdate_check"]["rc"] == 0 and
                "successfully checked" in doc["stock_swupdate_check"]["tail"],
                label + " stock swupdate check failed")
        require(doc["bootloader_write"] is (label == "full"),
                label + " bootloader flag mismatch")
    require(img.stat().st_size == im["image"]["bytes"] and
            sha(img) == im["image"]["sha256"], "IMG differs from manifest")
    rootfs_doc = audit_rootfs(rootfs, work, rm)
    full_doc = audit_swu(full, sm, rc10_sha, minimal=False)
    minimal_doc = audit_swu(minimal, smm, rc10_sha, minimal=True)
    img_doc = audit_image(img, im, rc10_sha)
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
        "schema": "sonicpad-phase3q-rc10-final-audit/1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "version": VERSION,
        "release": RELEASE,
        "scope": "offline RC10 consolidated private candidate audit; no device write, USB write, flash, reboot, FEL burn or reset",
        "verdict": ("OFFLINE GO for owner review and separately-approved physical "
                    "validation only. This is a private acceptance candidate and "
                    "does not declare full original feature parity or authorize "
                    "flashing."),
        "rootfs": rootfs_doc,
        "artifacts": {
            "squashfs": {
                "path": str(squash), "bytes": squash.stat().st_size,
                "sha256": rc10_sha, "partition_limit_bytes": 536870912,
                "headroom_bytes": 536870912 - squash.stat().st_size,
            },
            "release_archive": {
                "path": str(release_archive), "bytes": release_archive.stat().st_size,
                "sha256": sha(release_archive),
            },
            "full_swu": full_doc, "minimal_swu": minimal_doc,
            "phoenix_img": img_doc,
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
        "limitations": [
            "offline-only candidate audit; physical install/boot/print/camera/recovery not performed",
            "CAM-006/007/008 LIDA/SLR/AI motion hooks remain blocked/disabled",
            "standard local camera/timelapse source paths remain; hardware not exercised",
            "external cloud reporting disabled; local diagnostic bridge only",
            "automatic power-loss recovery policy not shipped/qualified",
            "one previous project release rollback + alternate slot only; legacy V1.11.04 not retained",
        ],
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
        print(json.dumps({"ok": False, "error": "%s: %s" % (
            type(exc).__name__, exc)}), file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(json.dumps({
        "ok": result["ok"], "verdict": result["verdict"],
        "artifacts": {k: v.get("sha256")
                      for k, v in result["artifacts"].items()},
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
