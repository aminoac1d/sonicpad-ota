#!/usr/bin/env python3
"""Build the Phase 3P end-to-end wiring graph and coverage ledger.

The 3L crosswalk (130 routes, 142 method literals, 119 endpoint literals,
42 init scripts, 123 Cython names, 7 QML methods) is retained as the static
inventory.  Explicit Phase 3P findings add traced/broken/verified edges.
Static inventory mapping is not behavioral verification.
"""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "revival/artifacts/phase3p"
OUT = ART / "wiring"

def E(source, target, kind, status, evidence, severity="P2", priority="P2",
      matrix_ids=None, note="", evidence_type=None, repro="", remediation=""):
    return {
        "source": source, "target": target, "kind": kind, "status": status,
        "evidence_type": evidence_type or ("offline" if status == "verified_offline"
                                           else "live_read_only"),
        "evidence": evidence, "severity": severity, "priority": priority,
        "matrix_ids": matrix_ids or [], "note": note, "reproducible_test": repro,
        "remediation": remediation,
    }

EXPLICIT = [
    E("service:procd", "service:klipper_service", "service_start_gate",
      "broken_confirmed", "Klipper/Moonraker/health started 6-13s after boot; runtime-ready published ~192s; trial activation ~72s. Stale runtime-ready/permissive ordering let early services run before RC9 activation.",
      "P0", "P0", ["SYSTEM-021", "SYSTEM-003"],
      "Health trial_healthy_samples=0; early processes predate not_before_uptime.",
      repro="Read /proc/stat btime, /proc/<pid>/stat starttime, runtime-ready, health.json and service logs."),
    E("service:procd", "release:rc9_trial", "boot_activation",
      "broken_confirmed", "boot-activate rc9 trial rolled back to rc8 at 12:18:30Z after 180s; rejected marker fallback rc8; current/previous rc8/rc7.",
      "P0", "P0", ["SYSTEM-021", "SYSTEM-006"],
      note="Fallback safety worked; RC9 was never the active runtime."),
    E("release:rc9_trial", "health:health_supervisor", "trial_sample_check",
      "broken_confirmed", "health process_uses_release uses not_before_uptime=trial start; early RC8 processes cannot count; trial_healthy_samples stayed 0.",
      "P0", "P0", ["SYSTEM-021"],
      note="Code reference: health_supervisor.py process_uses_release, service_fresh_count, main trial branch; default trial timeout 180s."),
    E("release:rc9_rootfs", "identity:effective_runtime", "version_identity",
      "broken_confirmed", "ROM/rootfs/release marker and backend machine_version say 1.0.6.54.29-rc9; process exe/pointers/health say rc8; rejected marker blocks retry.",
      "P1", "P1", ["SYSTEM-022"],
      note="Owner/UI can mistake rootfs marker for effective runtime."),
    E("release:rc8", "health:health_supervisor", "runtime_health",
      "verified_live", "Health current=rc8, trial_result=rolled_back, failure_streak increasing, real slot-2 Klipper Lost communication; compatibility is exempt for fallback.",
      "P1", "P1", ["SYSTEM-021", "SYSTEM-022", "MULTI-009"]),
    E("orca:octoprint", "nginx:port80", "upload_api",
      "verified_live", "OrcaSlicer POST /api/files/local at 14:37:42, 14:39:22, 14:44:12 and 18:12:42Z returned 201; appears in port-80 fluidd-access.log.",
      "P1", "P1", ["PRINT-020", "PRINT-002"]),
    E("nginx:port80", "moonraker:slot1_7125", "proxy_route",
      "broken_confirmed", "location ~ ^/(printer|api|access|machine|server)/ -> upstream apiserver=127.0.0.1:7125 (slot 1); slot 2 configured is 7126; mapping is identical in stock nginx.",
      "P1", "P1", ["PRINT-020", "PRINT-002", "FILES-008"],
      note="This is a default-port/slot configuration mismatch, not an RC9-added nginx route."),
    E("moonraker:slot1_7125", "storage:shared_gcodes", "upload_success",
      "verified_live", "Three uploads created files in shared /mnt/UDISK/.crealityprint/upload; all four Moonraker instances map gcodes to this root.",
      "P1", "P1", ["FILES-008", "PRINT-020", "FILES-006"]),
    E("storage:shared_gcodes", "moonraker:slot2_7126", "file_visibility",
      "broken_confirmed", "Files uploaded through slot 1 are visible in slot 2 file list; slot-2 metadata worker parsed them while no slot-2 job was started by those uploads.",
      "P1", "P1", ["FILES-008", "FILES-006", "PRINT-002"]),
    E("moonraker:slot1_7125", "klipper:slot1", "print_start",
      "broken_confirmed", "Slot-1 Klipper is disconnected/unconfigured; upload handler calls start_print, catches server.error, returns success with print_started=false.",
      "P1", "P1", ["PRINT-020", "PRINT-002"]),
    E("moonraker:slot2_7126", "klipper:slot2", "print_start",
      "verified_live", "Slot-2 Moonraker history and print events show completed job 000008 and started job 000009; launch caller is not proven by event logs.",
      "P1", "P1", ["PRINT-001", "PRINT-003", "PRINT-013"]),
    E("moonraker:slot2_7126", "klipper:slot2", "m25_pause",
      "verified_offline", "Real pinned RC9 lab: G-code M25 -> print_stats paused, pause_resume.is_paused=false, virtual_sdcard inactive at 484/1684; live job 000009 paused at offset 444804/1175742.",
      "P1", "P1", ["PRINT-021"],
      evidence_type="offline",
      repro="phase3p_pause_resume_lab.py in loopback-only unshare -n; inspect pause-resume-lab.json."),
    E("ui:touchscreen_resume", "proxy:printer_print_resume", "resume_action",
      "verified_live", "Original UI toPauseRestore calls printerPrintResume(); websocket action printer.print.resume; console display adds SWAP_RESUME text; not a direct M24 command.",
      "P1", "P1", ["PRINT-021", "UI-010"],
      note="Original stock UI asset. No live click was made during this audit."),
    E("proxy:printer_print_resume", "moonraker:slot2_7126", "resume_route",
      "unresolved", "Touchscreen websocket method is forwarded through the RC9 compatibility proxy to Moonraker resume; exact proxy transform was not instrumented live.",
      "P1", "P1", ["PRINT-021", "UI-010"]),
    E("moonraker:slot2_7126", "klipper:slot2", "resume_after_m25",
      "broken_confirmed", "Standard /printer/print/resume returned HTTP 200 {'result':'ok'} while Klipper logged 'Print is not paused, resume aborted' and print stayed paused.",
      "P1", "P1", ["PRINT-021", "PRINT-003"],
      repro="Lab result after_standard_resume and klipper_resume_abort_seen; see regression-pause/pause-resume-lab.json."),
    E("klipper:slot2", "klipper:slot2", "m24_resume",
      "verified_offline", "Lab: M24 after M25 advanced the file from 484 to 1684 and completed; M24 bypasses pause_resume.is_paused check.",
      "P1", "P1", ["PRINT-021"], evidence_type="offline"),
    E("hardware:ch341_usb", "klipper:slot2", "mcu_link_loss",
      "verified_live", "dmesg CH341 disconnect at uptime 24003.2s; /dev/serial/by-id absent; Moonraker/Klipper shutdown at 18:54:27Z; MCU still absent.",
      "P1", "P1", ["PRINT-015", "PRINT-022"],
      note="Physical hardware event; safe shutdown occurred. No reconnect/resume was performed."),
    E("klipper:slot2", "print:job_000009", "paused_shutdown",
      "verified_live", "Job 000009 history klippy_shutdown; current print_stats paused at 37.83%; heaters target 0; duration 444.24/2501.47s; >11h elapsed.",
      "P1", "P1", ["PRINT-022", "PRINT-015"]),
    E("ui:extrusion_config", "local:rotationDistanceData", "ui_select_sprite",
      "broken_confirmed", "Stock UI selectChange sets local rotation_distance=7.5/gear_ratio 1:1 but save POST sends this.rotationDistanceValue from initial get_press_advance response; not updated by selection.",
      "P1", "P1", ["UI-012"],
      evidence_type="static",
      note="Original UI asset; static UI/JS trace only. No live save."),
    E("ui:extrusion_config", "backend:set_press_advance", "save_post",
      "unresolved", "POST /settings/machine_info/ method=set_press_advance; payload carries stale rotationDistanceValue and pressure/temperature fields; backend handler internals are opaque Cython and not instrumented.",
      "P1", "P1", ["UI-012"],
      evidence_type="static",
      note="Opaque Cython: settings/models.cpython-37.so strings include set_press_advance/get_press_advance; source unavailable."),
    E("ui:extrusion_config", "stock_klipper:set_extruder_rotation_distance", "websocket_action",
      "broken_confirmed", "Stock Klipper pause_resume registered set_extruder_rotation_distance (SET_ROTATION_DISTANCE + restart); RC9 pinned pause_resume registers only pause_resume/pause|resume|cancel and has no SET_ROTATION_DISTANCE/SET_GEAR_RATIO strings.",
      "P1", "P1", ["UI-012", "CAL-006"],
      evidence_type="static",
      note="Stock Klipper custom endpoint absent in RC9; no compatibility shim found in audited RC9 source/overlay."),
    E("ui:extrusion_config", "stock_klipper:set_extruder_gear_ratio", "websocket_action",
      "broken_confirmed", "Stock Klipper pause_resume registered set_extruder_gear_ratio (SET_GEAR_RATIO + restart); RC9 pinned Klipper lacks the endpoint and no SET_GEAR_RATIO command was found.",
      "P1", "P1", ["UI-012", "CAL-007"]),
    E("rc9:overlay", "rc9:rootfs_manifest", "overlay_integrity",
      "verified_live", "Merged=upper=ROM manifest f70109ed... matches RC9; ledger applied, changed 5, trusted lower true; 18/18 managed files match desired hashes; helpers match.",
      "P1", "P1", ["SYSTEM-005", "SYSTEM-019", "SYSTEM-020"]),
    E("health:health_supervisor", "proxy:8005", "service_health",
      "verified_live", "Proxy __sonicpad_health 200: ok, bootguide_guard true, ota_isolation true; builder /health 200 ok; service_control verify ok for service presence.",
      "P1", "P1", ["SYSTEM-003", "SYSTEM-010"]),
    E("nginx:80", "ui:fluidd_web", "ui_static",
      "verified_live", "GET / 200; GET /machine/multi_machine 200; vendor backend machine_info/multimachine 200 with code 0000; all four Moonraker server/info 200.",
      "P1", "P1", ["UI-001", "UI-008", "MULTI-002"]),
    E("backend:8004", "multiprinter:status", "multi_status",
      "verified_live", "One slot-2 printer entry returned; status_reason says USB serial link absent; slots 1/3/4 unconfigured/disconnected.",
      "P1", "P1", ["MULTI-002", "MULTI-003"]),
    E("health:health_supervisor", "klipper:slot2", "klipper_state",
      "verified_live", "Configured slot-2 Klipper state shutdown; slot 2 unexpected_klipper_errors=[2]; not expected offline; health false/infrastructure false; restart_pending false.",
      "P1", "P1", ["PRINT-015", "MULTI-009", "SAFETY-003"]),
    E("proxy:ota_isolation", "ota:policy", "ota_guard",
      "verified_live", "Policy file enabled; online upgrade/install methods blocked; upgrade host sink 0.0.0.0; proxy health ota_isolation=true; no cloud request made.",
      "P1", "P1", ["SYSTEM-010", "NET-008"]),
    E("security:nginx", "network:lan", "tls_gap",
      "verified_live", "Nginx listens on port 80/HTTP and many LAN ports; no active TLS certificate/listener; Moonraker CA env is not server TLS; public SSH/adbd and APIs present.",
      "P2", "P2", ["NET-003", "NET-005", "NET-004"],
      note="Exposure review only; no exploit or configuration change."),
    E("feature:CAM-006", "known_boundary:cloud_ai", "known_boundary",
      "gated_or_broken", "AI failure detection/cloud dependency remains FAIL; no positive evidence and cloud reporting intentionally disabled.",
      "P2", "P2", ["CAM-006"], evidence_type="offline"),
    E("feature:CAM-007", "known_boundary:slr_gphoto", "known_boundary",
      "gated_or_broken", "SLR/gphoto camera/timelapse motion hooks remain absent/blocked.",
      "P2", "P2", ["CAM-007"], evidence_type="offline"),
    E("feature:CAM-008", "known_boundary:lida", "known_boundary",
      "gated_or_broken", "LIDA first-layer/flow hooks remain absent/blocked; laser/V3 SE/KE scope preserved.",
      "P2", "P2", ["CAM-008", "SAFETY-005", "CAL-009"], evidence_type="offline"),
    E("feature:PRINT-011", "known_boundary:power_loss", "known_boundary",
      "gated_or_broken", "Power-loss recovery code remains shipped disabled; not enabled or tested.",
      "P2", "P2", ["PRINT-011"], evidence_type="offline"),
    E("feature:PRINT-017", "known_boundary:material_break", "known_boundary",
      "unresolved", "M600/SWAP_RESUME code path exists; physical material-break/swap acceptance pending.",
      "P1", "P1", ["PRINT-017", "PRINT-006", "PRINT-010"], evidence_type="offline"),
]

INVENTORY = [
    ("routes", "ui_route", "route", "stock Vue route declaration; runtime reachability/model gating not exhaustively traced"),
    ("api_method_literals", "api_method", "method", "stock API method literal mapping; handler execution not proven"),
    ("endpoint_paths", "endpoint", "path", "stock endpoint-path literal mapping; dynamic construction not covered"),
    ("init_scripts", "init_script", "service", "stock init script inventory; actual current boot execution requires service check"),
    ("cython_modules", "cython_module", "module", "stock Cython module-name inventory; opaque binary, no per-method behavioral proof"),
    ("qml_methods", "qml_method", "method", "stock QML method literal mapping; native bridge behavior not exhaustively verified"),
]


def main():
    cw = json.loads((ROOT / "revival/artifacts/phase3l/ui-api-native-crosswalk.json").read_text(encoding="utf-8"))
    with (ART / "feature-parity-matrix.csv").open(encoding="utf-8", newline="") as f:
        matrix = list(csv.DictReader(f))
    nodes = {}
    edges = []

    def node(nid, ntype, **attrs):
        if nid not in nodes:
            nodes[nid] = {"id": nid, "type": ntype, **attrs}
        else:
            nodes[nid].update(attrs)

    for r in matrix:
        node("feature:" + r["id"], "feature", matrix_id=r["id"], domain=r["domain"],
             feature=r["feature"], rc9_status=r["rc9_status"],
             evidence_type=r["rc9_evidence_type"], priority=r["priority"],
             owner_reported=r.get("owner_reported", ""))
    for cw_key, ntype, kind, limitation in INVENTORY:
        for item in cw.get(cw_key, []):
            val = item.get(cw_key[:-1] if cw_key.endswith("s") and cw_key != "init_scripts" else cw_key)
            # crosswalk keys use singular field names for most lists
            if val is None:
                for fld in ("route", "method", "path", "service", "module"):
                    if fld in item:
                        val = item[fld]
                        break
            nid = "%s:%s" % (ntype, val)
            node(nid, ntype, name=val, stock_present=True,
                 rc9_present="packaged/available (static); not individually behavior-verified",
                 crosswalk_classification=item.get("classification", "mapped"),
                 opaque=ntype == "cython_module")
            mids = item.get("matrix_ids") or []
            if not mids:
                mids = ["UNMAPPED"]
                node("feature:UNMAPPED", "feature", matrix_id="UNMAPPED",
                     feature="Crosswalk item with no matrix mapping",
                     rc9_status="UNTESTED", evidence_type="untested", priority="P2")
            for mid in mids:
                node("feature:" + mid, "feature", matrix_id=mid)
                edges.append({
                    "source": nid, "target": "feature:" + mid,
                    "kind": "inventory_%s_mapping" % ntype,
                    "status": "mapped_static", "evidence_type": "static",
                    "severity": "UNTRIAGED", "priority": "P2",
                    "matrix_ids": [mid], "evidence": limitation,
                    "note": "Static crosswalk mapping only; not proof of a live/broken edge.",
                    "reproducible_test": "Inspect crosswalk entry and source/package presence; run a safe offline behavioral probe.",
                    "remediation": "",
                })

    edges.extend(EXPLICIT)
    for e in EXPLICIT:
        for nid, ntype in ((e["source"], "component"), (e["target"], "component")):
            if nid not in nodes:
                node(nid, ntype, name=nid, stock_present="n/a",
                     rc9_present="see finding", opaque="opaque_binary" in e.get("note", "") or "Opaque Cython" in e.get("note", ""))

    for i, e in enumerate(edges):
        e["edge_id"] = "E%05d" % (i + 1)

    status_counts = Counter(e["status"] for e in edges)
    ev_counts = Counter(e["evidence_type"] for e in edges)
    kind_counts = Counter(e["kind"] for e in edges)
    explicit = [e for e in edges if e["edge_id"] and e["kind"] in
                {x["kind"] for x in EXPLICIT}]
    summary = {
        "schema": "sonicpad-phase3p-wiring-summary/1",
        "inventory": {
            "routes": len(cw.get("routes", [])),
            "api_method_literals": len(cw.get("api_method_literals", [])),
            "endpoint_paths": len(cw.get("endpoint_paths", [])),
            "init_scripts": len(cw.get("init_scripts", [])),
            "cython_modules": len(cw.get("cython_modules", [])),
            "qml_methods": len(cw.get("qml_methods", [])),
            "static_inventory_edges": sum(1 for e in edges if e["status"] == "mapped_static"),
        },
        "nodes": len(nodes), "edges": len(edges),
        "status_counts": dict(status_counts), "evidence_type_counts": dict(ev_counts),
        "edge_kind_counts": dict(kind_counts),
        "explicit_finding_edges": len(explicit),
        "mapped_static_unverified": status_counts.get("mapped_static", 0),
        "verified_live": status_counts.get("verified_live", 0),
        "verified_offline": status_counts.get("verified_offline", 0),
        "broken_confirmed": status_counts.get("broken_confirmed", 0),
        "unresolved": status_counts.get("unresolved", 0),
        "gated_or_broken_or_known_boundary": status_counts.get("gated_or_broken", 0),
        "note": "Counts are over generated edges, not proof of exhaustive behavioral coverage. "
                "Inventory mapping covers all 3L crosswalk items but most are static/unverified. "
                "Verified edges are only those explicitly traced live/offline in this audit.",
        "limitations": [
            "Original UI/browser and builder Generate/Export were not behaviorally exercised on the live device.",
            "Cython modules are opaque; only names/strings and observed request paths were inspected.",
            "The live device is RC9 rootfs + RC8 fallback runtime; live edges are not RC9-runtime acceptance.",
            "No live POST, print, MCU/heater/motion, hardware reconnection or destructive tests.",
            "Static crosswalk containing 100% item mapping is not 100% wiring or behavior coverage.",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "wiring-graph.json").write_text(json.dumps({
        "schema": "sonicpad-phase3p-wiring-graph/1",
        "generated_from": ["revival/artifacts/phase3l/ui-api-native-crosswalk.json",
                           "revival/artifacts/phase3p/feature-parity-matrix.csv"],
        "nodes": sorted(nodes.values(), key=lambda n: n["id"]),
        "edges": edges,
    }, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    (OUT / "coverage-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    with (OUT / "coverage-ledger.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "edge_id", "source", "target", "kind", "status", "evidence_type",
            "severity", "priority", "matrix_ids", "evidence", "note",
            "reproducible_test", "remediation"])
        w.writeheader()
        for e in edges:
            row = dict(e)
            row["matrix_ids"] = ";".join(e.get("matrix_ids") or [])
            w.writerow(row)
    lines = [
        "# Phase 3P wiring coverage ledger",
        "",
        "Machine-readable graph: `wiring-graph.json`; edge ledger: `coverage-ledger.csv`; "
        "summary: `coverage-summary.json`.",
        "",
        "## Counts (generated edges, not behavioral proof)",
        "",
    ]
    for k in ("nodes", "edges", "mapped_static_unverified", "verified_live",
              "verified_offline", "broken_confirmed", "unresolved",
              "gated_or_broken_or_known_boundary"):
        lines.append("* **%s:** %s" % (k, summary.get(k) if k == "nodes" else summary.get(k)))
    lines += ["", "### Status counts", ""]
    for k, v in sorted(status_counts.items()):
        lines.append("* %s: %d" % (k, v))
    lines += ["", "### Explicit finding edges", ""]
    for e in explicit:
        lines.append("* `%s` %s -> %s — **%s** (%s) [%s]" % (
            e["edge_id"], e["source"], e["target"], e["status"],
            e["evidence_type"], ", ".join(e["matrix_ids"])))
    lines += ["", "## Interpretation", "",
              summary["note"], ""]
    (OUT / "wiring-findings.md").write_text("\n".join(lines) + "\n",
                                            encoding="utf-8", newline="\n")
    print("nodes", len(nodes), "edges", len(edges), "status", dict(status_counts))


if __name__ == "__main__":
    main()
