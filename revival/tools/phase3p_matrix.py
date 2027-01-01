#!/usr/bin/env python3
"""Build the Phase 3P RC9 parity matrix from the preserved Phase 3L rows.

The original 18 columns are retained verbatim as history.  Current Phase 3P
status, evidence type, priority, reproducible test and notes are appended.
No existing row ID is removed; new granular rows start at PRINT-020, UI-012,
FILES-008 and SYSTEM-021.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "revival/artifacts/phase3l/feature-parity-matrix.csv"
OUT = ROOT / "revival/artifacts/phase3p/feature-parity-matrix.csv"
SUMMARY = ROOT / "revival/artifacts/phase3p/parity-summary.json"

UPDATES = {
    "PRINT-001": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only slot-2 history and print-events; start/finish timestamps "
             "and server-side start caller attribution are not in the event.",
        notes="A real slot-2 job (history 000008) started 2026-12-31T15:28:47Z, "
              "ran 7439s, and completed at 17:37:28Z. It ran on the RC8 fallback "
              "runtime; the launch caller (touchscreen or remote) is not proven. "
              "Owner reports a successful real print. This is not an RC9-runtime pass."),
    "PRINT-002": dict(
        status="FAIL", evidence="live_read_only", priority="P1",
        test="Read-only nginx port-80 route/upstream map, OrcaSlicer access log, "
             "slot-1/2 Moonraker logs and history; isolated upload-and-print contract test.",
        notes="Three OrcaSlicer/2.5.4 POSTs to /api/files/local at 14:37:42, 14:39:22 "
              "and 14:44:12Z returned 201 and created files but produced no start. "
              "OrcaSlicer HTTP traffic is in the port-80 log; stock and RC9 nginx route "
              "port-80 /api and /server to upstream apiserver=127.0.0.1:7125 (slot 1), "
              "while the configured printer is slot 2 (7126). Uploads share "
              "/mnt/UDISK/.crealityprint/upload, so the file is visible in slot 2; "
              "start on unconfigured slot 1 fails and is swallowed by the upload handler. "
              "A later 18:12:42Z upload was followed by a slot-2 start at 18:12:46Z; "
              "exact client host/port/action and owner touchscreen involvement remain "
              "unresolved. Port-80 mapping is identical in stock nginx (configuration/"
              "design mismatch, not an RC9-added nginx route)."),
    "PRINT-003": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only print-events/history and service logs; isolated real-module "
             "pause/resume tests for standard PAUSE and inserted M25.",
        notes="Standard manual pause at 12:28:23Z and resume at 12:29:20Z worked on "
              "the RC8 fallback runtime; cancel at 12:32:25Z worked. OrcaSlicer "
              "M25-inserted pause cannot be resumed by touchscreen/Moonraker resume "
              "(PRINT-021). No RC9-runtime print was observed."),
    "PRINT-015": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only dmesg, klippy/moonraker logs, history and 15-min stability monitor.",
        notes="CH341 USB serial device disconnected at kernel uptime 24003.2s "
              "(~2026-12-31T18:54:03Z); Klipper shutdown with Lost communication; "
              "heaters target 0; job 000009 remains paused (history klippy_shutdown) "
              "with MCU absent for >11h. Safe shutdown observed; no recovery/Resume is "
              "possible without reconnecting hardware. This is a real MCU-link error, "
              "not an expected-offline condition."),
    "PRINT-018": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only print-events-slot2.jsonl compared with Moonraker/Klipper logs.",
        notes="Local bridge emitted print_start/print_complete/print_cancel events on "
              "the fallback runtime. The M25 inserted pause did not emit print_pause. "
              "Cloud reporting remains disabled and was not contacted."),
    "PRINT-013": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only Moonraker history API and SQLite row counts.",
        notes="History rows 5/9/0/0 (slots 1-4); slot 2 gained jobs after install and "
              "the count grew from the historical 5. Completed and klippy_shutdown jobs "
              "are visible. Reprint and export were not exercised."),
    "FILES-006": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only nginx/upstream, file paths and slot logs; isolated "
             "upload-and-print test with a configured slot-2 printer.",
        notes="All four instances use the shared upload root; an upload to unconfigured "
              "slot 1 is visible in slot 2's list. Per-slot ownership/attribution is "
              "not enforced (FILES-008). History and config data are preserved separately."),
    "MULTI-001": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only multi-printer status APIs and registry/state inspection.",
        notes="Current original backend reports one registered printer (slot 2, "
              "Ender-3 S1 Plus) and the multi-machine API returns printer_id 2. "
              "Default-printer selection and registration write paths were not re-run."),
    "MULTI-002": dict(
        status="PASS", evidence="live_read_only", priority="P2",
        test="Read-only GET /machine/multi_machine and /settings/multimachine/ "
             "?method=get_multi_printer_info on the live device.",
        notes="Both endpoints returned HTTP 200 and one slot-2 printer entry; "
              "slot-2 print_stats/history are reachable on 7126. Other ports are up "
              "and report unconfigured/disconnected."),
    "MULTI-003": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only status/health GETs for all four instances and live state.",
        notes="Slot 2 reports offline status with reason 'USB serial link is absent'; "
              "all four Moonraker ports return server/info 200. Connected/printing/"
              "paused transitions were not exercised in this audit."),
    "MULTI-005": dict(
        status="UNTESTED", evidence="untested", priority="P2",
        test="Requires owner-approved USB reconnect/persistence test; audit was read-only.",
        notes="Historical Phase 3K pass is not revalidated. Current CH341 USB device "
              "is absent and slot 2 Klipper is shut down; reconnect/switch/reboot "
              "persistence was not exercised."),
    "SETUP-004": dict(
        status="UNTESTED", evidence="untested", priority="P2",
        test="Requires owner-approved registration/delete test; no write was made.",
        notes="Historical Phase 3K live pass retained, not revalidated in Phase 3P."),
    "SYSTEM-005": dict(
        status="PASS", evidence="live_read_only", priority="P1",
        test="Read-only overlay ledger, merged/upper/ROM manifest hashes and each of "
             "18 managed-file desired SHA-256 values.",
        notes="Merged=upper=ROM manifest SHA-256 f70109ed... (RC9), ledger applied, "
              "changed=5, trusted_lower=true, 18/18 managed files match desired hashes. "
              "Overlay is RC9 while active runtime remains RC8; this does not make the "
              "runtime RC9."),
    "SYSTEM-006": dict(
        status="FAIL", evidence="live_read_only", priority="P0",
        test="Read-only markers/pointers/health/rejection record plus boot-relative "
             "process start times; cold-boot rehearsal comparison.",
        notes="RC9 runtime trial rolled back to rc8 at 12:18:30Z with "
              "trial_healthy_samples=0; rejection marker blocks re-activation on "
              "subsequent boots (activation code returns stayed-on-rejected-fallback). "
              "Fallback safety worked; RC9 activation failed. See SYSTEM-021."),
    "SYSTEM-011": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only fw_printenv, boot root, ROM release, partition superblocks "
             "and owner report; no install/flash was performed.",
        notes="Owner reports successful USB installation. Live confirms root=/dev/"
              "mmcblk0p8 (slot B), bootB/rootfsB, swu_version=1.0.6.54.29 and RC9 "
              "ROM/rootfs marker. Independent installation instrumentation (USB media "
              "hash, full SWU log) was not available; runtime was not RC9."),
    "SYSTEM-010": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only /etc/sonicpad-ota-isolation.json, /etc/hosts and proxy health; "
             "no cloud request or upgrade POST.",
        notes="Policy enabled; blocked online upgrade/install methods enumerated; "
              "upgrade host mapped to 0.0.0.0; proxy reports ota_isolation=true. "
              "Enforcement was not bypass-tested and cloud was not contacted."),
    "SYSTEM-013": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only partition superblocks and fwenv/slot markers; no raw slot "
             "mount/read of full contents.",
        notes="mmcblk0p7 (slot A) holds a smaller older rootfs; mmcblk0p8 (slot B) "
              "is the active RC9 rootfs (inode/bytes match RC9 build class). Slot A "
              "is not runtime-verified as an intact fallback and was not independently "
              "hash-verified; shared overlay is not per-slot."),
    "SYSTEM-017": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only hash comparison of printer.cfg with latest backup, file count "
             "and history row counts; no write.",
        notes="Slot-2 printer.cfg hash matches the pre-install backup; 10 G-code files "
              "remain; history is 5/9/0/0 and grew only by new jobs. Calibration and "
              "G-code re-print correctness were not exercised."),
    "SYSTEM-018": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="15-minute read-only monitor at 30s intervals plus boot/resource logs.",
        notes="31 samples/905.95s: ports 200, UI/backend GETs 200, history unchanged, "
              "no new service/process restart, no new Klipper communication-loss log "
              "counts. But health stayed false (existing lost-MCU error) and the job "
              "remained paused; storage free 4.27GB UDISK / 257MB overlay. The prior "
              "RC8 slot-2 restart did not recur in this window; root cause remains open."),
    "SYSTEM-019": dict(
        status="N/A", evidence="live_read_only", priority="P3",
        test="Historical row check; live identity read-only.",
        notes="Historical RC7 baseline row, superseded by the current RC9 rootfs with "
              "RC8 fallback runtime. It is not a current RC9 claim; see SYSTEM-021/022."),
    "SYSTEM-020": dict(
        status="PARTIAL", evidence="offline", priority="P1",
        test="Phase 3O RC9 build/audit/rehearsal evidence; live read-only identity.",
        notes="RC9 1.0.6.54.29-rc9 was built and audited offline (20 rootfs check groups, "
              "263 tests, 24 proxy, 49 catalog, 4 runtime cases, four-instance lab). "
              "Live runtime did not adopt RC9; physical acceptance is failed by "
              "SYSTEM-021/022 and the lab did not exercise vendor UI/Django/builder."),
    "NET-003": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only netstat, nginx config and localhost GETs.",
        notes="HTTP UI/backend/API and all four Moonraker WebSocket ports are listening "
              "on 0.0.0.0; no nginx TLS listener/certificate is configured. CORS and "
              "authenticated network access were not pen-tested or changed."),
    "NET-005": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only nginx config, Moonraker process environment and cert files.",
        notes="Moonraker has CA bundle env (certifi); nginx serves HTTP on port 80 and "
              "has commented-out TLS examples only. No TLS-terminated UI/API path was "
              "observed; packet/exploit tests were not performed."),
    "NET-008": dict(
        status="PARTIAL", evidence="live_read_only", priority="P1",
        test="Read-only OTA policy/host sink and offline LAN GETs; no cloud contact.",
        notes="Local-only behavior held for audited GETs; OTA isolation is enabled and "
              "points upgrade host to 0.0.0.0. Broker components may still exist; "
              "outbound network isolation was not proven."),
    "PRINT-019": dict(
        status="PARTIAL", evidence="live_read_only", priority="P2",
        test="Read-only history/API counts; no reprint or cross-API total comparison.",
        notes="History rows are present per slot (5/9/0/0); total print-time parity "
              "and reprint behavior were not re-exercised."),
}

NEW_ROWS = [
    dict(
        id="SYSTEM-021", domain="SYSTEM",
        feature="RC9 cold-boot runtime activation and health-trial commit",
        stock_status="CONFIRMED", stock_evidence="STOCK-REF", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="LIVE",
        historical_leads="", dependencies="SYSTEM-003,SYSTEM-006,SYSTEM-018",
        test_method="Cold-boot RC9 rootfs and inspect boot-relative starts, pointers, "
                    "runtime-ready, health trial samples and rejection marker.",
        observed_result="RC9 rootfs booted slot B; runtime trial rolled back to rc8 at "
                        "2026-12-31T12:18:30Z; trial_healthy_samples=0; marker says "
                        "runtime trial rolled back; fallback rc8; current=rc8 previous=rc7.",
        severity="P0",
        remediation="Fix boot-service ordering/stale runtime-ready gate so services "
                    "start only for the selected release before trial starts; revalidate "
                    "cold A/B install; never force health or disable safety.",
        approval_gate="Owner-approved new candidate build and cold-boot test; audit only.",
        owner_reported="Owner reports successful USB install; live confirms rootfs.",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="FAIL", rc9_evidence_type="live_read_only", priority="P0",
        reproducible_test="Read /proc/stat btime, /proc/<pid>/stat starttime, current/"
                          "previous, runtime-ready, health.json, rejection marker and "
                          "state/service logs; compare headless boot rehearsal.",
        rc9_notes="Boot epoch 2026-12-31T12:14:18Z. nginx/qt/klipper_mcu/health/vendor "
                  "backend processes started at 6-13s after boot; runtime-ready was "
                  "published at 12:17:30Z (~192s). Trial activation occurred ~12:15:30Z "
                  "(rollback at ~252s minus 180s timeout). By health_supervisor.py "
                  "process_uses_release(not_before_uptime=trial start), early processes "
                  "cannot count as fresh active-release samples. Health trial never "
                  "reached eligibility (0 healthy samples) and rolled back. Services "
                  "passed their runtime-ready gates before the boot script published "
                  "the marker, indicating a stale marker/ordering race. The isolated "
                  "Phase 3O rehearsal started runtime init without real procd service "
                  "ordering and missed this.",
    ),
    dict(
        id="SYSTEM-022", domain="SYSTEM",
        feature="Rootfs/UI reported version versus effective runtime identity",
        stock_status="CONFIRMED", stock_evidence="STOCK-REF", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="LIVE",
        historical_leads="", dependencies="SYSTEM-021,SYSTEM-006",
        test_method="Read rootfs/backend version strings, runtime pointers, "
                    "process /proc/<pid>/exe and overlay manifest; compare to RC9 bundle.",
        observed_result="Rootfs/ROM marker and backend machine_version report RC9 "
                        "1.0.6.54.29; effective runtime pointers/processes and health "
                        "are rc8; rejected marker prevents retry on boot.",
        severity="P1",
        remediation="Expose effective runtime version/rejection in UI/health and verify "
                    "version identity before stable-release claims; add an identity "
                    "contract test that fails on rootfs/runtime mismatch.",
        approval_gate="Owner-approved candidate/reporting fix; no live action in audit.",
        owner_reported="Owner reports RC9 installed; live shows rootfs only.",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="FAIL", rc9_evidence_type="live_read_only", priority="P1",
        reproducible_test="readlink current/previous; sha256 manifests; read "
                          "/etc/sonicpad-release, /rom/etc/sonicpad-release and "
                          "/settings/machine_info/?method=get_machine_info; inspect "
                          "/proc/*/exe for Python/Klipper/Moonraker processes.",
        rc9_notes="Live mounted rc9 manifest hash f70109ed...; managed 18/18 desired; "
                  "health current=rc8, trial_result=rolled_back; runtime-ready "
                  "release=releases/rc8 seed_version=rc9; process exe resolves "
                  "releases/rc8. Backend machine_version=V1.0.6.54.29 is therefore "
                  "misleading for effective runtime. This is not proof of an RC9 "
                  "runtime regression beyond SYSTEM-021.",
    ),
    dict(
        id="PRINT-020", domain="PRINT",
        feature="OrcaSlicer Wi-Fi upload-and-print auto-start and slot selection",
        stock_status="CONFIRMED", stock_evidence="STOCK-REF;STOCK-UI", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="LIVE",
        historical_leads="", dependencies="FILES-003,FILES-005,FILES-006,FILES-008,PRINT-002",
        test_method="Read-only nginx/upstream mapping, port-80 access log, slot-1/2 "
                    "Moonraker logs and history; isolated upload-and-print contract test.",
        observed_result="Three OrcaSlicer uploads to port 80 succeeded with 201 and no "
                        "start while configured printer is slot 2; port-80 /api upstream "
                        "is slot 1 (unconfigured); shared gcodes root hides the mismatch.",
        severity="P1",
        remediation="Route OrcaSlicer/default port-80 API to the selected printer slot "
                    "(or require/verify the slot port), surface print_started=false/start "
                    "errors to the client, and add a wrong-slot contract test. Do not "
                    "make upload-only implicit start.",
        approval_gate="Owner approval for client-host setting or server routing change; "
                      "owner-assisted upload-and-print test after backup.",
        owner_reported="Owner: file transfers and appears in list but no auto-start; "
                       "owner identifies OrcaSlicer.",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="FAIL", rc9_evidence_type="live_read_only", priority="P1",
        reproducible_test="Inspect /etc/nginx/nginx.conf port-80 server location regex "
                          "and upstream apiserver (7125); inspect fluidd-access.log for "
                          "OrcaSlicer POST /api/files/local; inspect slot-1/2 logs and "
                          "history; reproduce with an isolated Moonraker upload with "
                          "print=true/false and slot identity assertions.",
        rc9_notes="3 uploads 14:37:42/14:39:22/14:44:12Z returned 201; slot-2 metadata "
                  "parsed shared files but no job started until a local UI/touchscreen-"
                  "originated start at 15:28:47Z (caller not conclusively proven). A later "
                  "18:12:42Z upload was followed by a slot-2 "
                  "start 18:12:46Z; whether that was OrcaSlicer direct-to-7126, a "
                  "client setting, or touchscreen action is unresolved. Exact OrcaSlicer "
                  "version 2.5.4 is confirmed by UA/history for these rows, but the "
                  "failing attempt's host/port/action still needs owner confirmation. "
                  "Stock nginx has identical port-80->slot-1 upstream mapping, so this is "
                  "not an RC9-added nginx route; RC9 multi-instance/shared-root makes it "
                  "an effective wrong-slot failure.",
    ),
    dict(
        id="UI-012", domain="UI",
        feature="Original UI extruder model selector persistence (DIY/Sprite Extruder/MK8)",
        stock_status="CONFIRMED", stock_evidence="STOCK-UI;STOCK-REF", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="STATIC",
        historical_leads="", dependencies="CAL-006,CAL-007,PRINT-006",
        test_method="Static UI/Klipper trace through the original extrusion-config page "
                    "and a disposable backend/websocket fixture (no live write).",
        observed_result="Original UI save posts set_press_advance with stale "
                        "rotationDistanceValue, then emits stock Klipper websocket "
                        "methods printer.set_extruder_rotation_distance and "
                        "printer.set_extruder_gear_ratio; RC9 Klipper lacks those "
                        "endpoints and SET_ROTATION_DISTANCE/SET_GEAR_RATIO handlers.",
        severity="P1",
        remediation="Restore compatible stock Klipper endpoints or map the original UI "
                    "methods to supported Klipper operations; fix the UI to send the "
                    "selected rotation_distance; persist and read back per-slot "
                    "rotation_distance/gear_ratio; add DIY/Sprite/MK8 tests.",
        approval_gate="Owner approval; never select/save/change extruder live.",
        owner_reported="Owner: choosing Sprite extruder type in original UI does not "
                       "register/save.",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="FAIL", rc9_evidence_type="static", priority="P1",
        reproducible_test="Inspect fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js selectChange/"
                          "saveExtrusionConfig and app.45351586.js printerPrint*; inspect "
                          "stock Klipper pause_resume.py custom webhooks and RC9 Klipper "
                          "pause_resume.py; run a disposable save/readback fixture with "
                          "all three options and per-slot isolation.",
        rc9_notes="Exact stock page: extrusion-config-page; options values diy/sprite/mk8; "
                  "Sprite sets local rotation_distance=7.5 and gear_ratio 1:1. Save POST "
                  "uses rotationDistanceValue (not the selected rotation_distance), then "
                  "calls setReductionRatio/setRotationDistance and SAVE_CONFIG. Stock "
                  "Klipper registers extruder_rotation_distance, extruder_gear_ratio, "
                  "set_extruder_rotation_distance and set_extruder_gear_ratio; RC9 "
                  "v0.14 pause_resume registers only pause_resume/pause|resume|cancel "
                  "and no SET_ROTATION_DISTANCE/SET_GEAR_RATIO strings were found. "
                  "Owner's exact touchscreen slot/screen was not observed; no live UI "
                  "interaction or write was performed. This is a static contract finding "
                  "supported by the stock/RC9 byte comparison, not a live save attempt.",
    ),
    dict(
        id="PRINT-021", domain="PRINT",
        feature="OrcaSlicer-inserted pause (M25) followed by physical touchscreen Resume",
        stock_status="CONFIRMED", stock_evidence="STOCK-REF", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="LIVE+OFFLINE",
        historical_leads="", dependencies="PRINT-003,PRINT-006,PRINT-010,PRINT-017",
        test_method="Read-only private G-code offset/log inspection plus isolated "
                    "real-Klipper/Moonraker lab of M25, standard resume and M24.",
        observed_result="Job 000009 paused at file offset 444804 (M25); "
                        "print_stats paused, pause_resume.is_paused=false; "
                        "Moonraker/touchscreen resume returned 200 but Klipper aborted "
                        "'Print is not paused, resume aborted'; M24 resumed in the lab.",
        severity="P1",
        remediation="Make virtual_sdcard M25 participate in pause_resume state/position "
                    "restore (or have the touchscreen resume path issue M24 only for "
                    "v_sd-paused jobs with a verified idle-safe path); ensure Moonraker "
                    "does not report false success; add M25/M600/PAUSE/cancel tests. "
                    "Do not bypass thermal/safety checks or forced recovery.",
        approval_gate="Owner-approved candidate change and supervised real print test; "
                      "audit made no live Resume/G-code/heating/motion.",
        owner_reported="Owner: inserted pause works; pressing Continue/Resume on the "
                       "physical Sonic Pad touchscreen did not resume.",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="FAIL", rc9_evidence_type="live_read_only", priority="P1",
        reproducible_test="Run phase3p_pause_resume_lab.py in loopback-only unshare -n "
                          "with the pinned RC9 release; assert M25 pause, HTTP-200 RESUME "
                          "abort, and M24 continuation. On live read-only: inspect G-code "
                          "offset, history job 000009, print_stats/pause_resume objects.",
        rc9_notes="Private G-code context only: line 15692 ';PAUSE_PRINT', line 15693 "
                  "'M25' at offset ~444804; no PAUSE/M600/M0 command was present. Live "
                  "job started 18:12:46Z, print_duration frozen at 444.24s, total "
                  "2501.47s; MCU CH341 USB disconnected ~18:54:03Z and Klipper shut "
                  "down 18:54:27Z, so any Resume after that time is impossible by design. "
                  "The touchscreen calls printer.print.resume (UI chunk), equivalent to "
                  "Moonraker resume; exact click time is not in logs. Offline lab result "
                  "confirms M25->RESUME abort and M24 continuation with real pinned "
                  "modules. Standard PAUSE/RESUME worked historically/lab; this is a "
                  "missing M25 pause_resume integration, not a blanket Resume outage.",
    ),
    dict(
        id="FILES-008", domain="FILES",
        feature="Four-instance upload routing and per-slot file attribution",
        stock_status="PARTIAL", stock_evidence="STOCK-REF;STOCK-UI", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="LIVE",
        historical_leads="", dependencies="FILES-003,FILES-005,FILES-006,MULTI-004,PRINT-002",
        test_method="Read-only nginx upstream map, shared directory paths and slot logs; "
                    "isolated per-slot upload/start fixture (no live upload).",
        observed_result="All four Moonraker file managers map gcodes to the same "
                        "/mnt/UDISK/.crealityprint/upload directory; default port-80 /api "
                        "upstream is slot 1. Upload via one slot is visible in another; "
                        "start errors do not identify the wrong slot.",
        severity="P1",
        remediation="Route upload/start to the selected slot explicitly, expose slot "
                    "attribution + print_started/print_queued/errors to clients, and "
                    "add per-slot isolation/contract tests; do not silently start on "
                    "upload-only or disable busy guards.",
        approval_gate="Owner-approved routing/client configuration change and supervised test.",
        owner_reported="Owner: file appears in list but no auto-start (client identified as OrcaSlicer).",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="FAIL", rc9_evidence_type="live_read_only", priority="P1",
        reproducible_test="Read each slot's file_manager gcodes path and nginx upstream "
                          "mapping; run a mock with two Moonraker instances sharing one "
                          "gcodes dir and assert the upload's slot and start result.",
        rc9_notes="Confirmed four-instance shared root and port-80->slot-1 mapping. "
                  "The owner's failing uploads are consistent with this path but the "
                  "exact OrcaSlicer host/port/action is unresolved; the later 18:12Z "
                  "job start on slot 2 is separate evidence that another path/clients "
                  "can start a job. File retention itself is not broken.",
    ),
    dict(
        id="PRINT-022", domain="PRINT",
        feature="Paused-job disposition and recovery after MCU USB disconnect",
        stock_status="PARTIAL", stock_evidence="STOCK-REF", stock_evidence_level="STATIC",
        candidate_status="UNTESTED", candidate_evidence="PHASE3P", evidence_level="LIVE",
        historical_leads="", dependencies="PRINT-015,SAFETY-003,SYSTEM-018",
        test_method="Read-only dmesg/Klipper/Moonraker/print_stats and hardware presence; "
                    "no reconnect, resume, cancel or heater/motion command.",
        observed_result="CH341 USB MCU disconnected at ~18:54:03Z; Klipper shutdown; "
                        "job 000009 remains paused/klippy_shutdown with MCU absent and "
                        "heaters at target 0 for >11h; health reports real error.",
        severity="P1",
        remediation="Owner must reconnect/verify the USB MCU link and decide explicit "
                    "cancel/restart; never auto-resume after power/MCU loss. Software "
                    "should surface the paused/shutdown job and required action; add a "
                    "supervised recovery acceptance test.",
        approval_gate="Owner hardware intervention and separate supervised recovery test; "
                      "no live reconnect/resume/cancel in audit.",
        owner_reported="Owner reports successful completed print; no owner statement "
                       "available for the later paused job's recovery.",
        audit_timestamp_utc="2027-01-01T07:30:00Z",
        rc9_status="PARTIAL", rc9_evidence_type="live_read_only", priority="P1",
        reproducible_test="Read dmesg CH341 disconnect, /dev/serial/by-id absence, "
                          "Moonraker slot-2 print_stats/history, Klipper shutdown text "
                          "and heater targets; compare a disposable MCU-disconnect fixture.",
        rc9_notes="This is the currently active paused job; no live Resume/cancel was "
                  "permitted. Safe state (heaters off, Klipper shutdown) is demonstrated, "
                  "but the paused job is not recoverable until the USB MCU device is "
                  "physically restored; do not classify this hardware loss as expected "
                  "offline or as power-loss auto-recovery.",
    ),
]


def evidence_for(row):
    level = (row.get("evidence_level") or "").upper()
    if row.get("candidate_status") == "UNTESTED":
        return "untested"
    if level.startswith("LIVE"):
        return "untested"
    if level == "OFFLINE":
        return "offline"
    if level == "STATIC":
        return "static"
    return "untested"


def priority_for(row):
    sev = (row.get("severity") or "").upper()
    return sev if sev in ("P0", "P1", "P2", "P3") else "P2"


def main():
    with OLD.open(encoding="utf-8", newline="") as f:
        old = list(csv.DictReader(f))
    cols = list(old[0].keys())
    new_cols = ["rc9_status", "rc9_evidence_type", "priority",
                "reproducible_test", "rc9_notes"]
    out = []
    for r in old:
        row = {k: r.get(k, "") for k in cols}
        upd = UPDATES.get(r["id"])
        status = r["candidate_status"]
        ev = evidence_for(r)
        if r["id"] in UPDATES:
            status = upd["status"]
            ev = upd["evidence"]
        elif r["candidate_status"] == "PASS" and r["evidence_level"] == "LIVE_API":
            # A historical live pass on an older build is not a current RC9 pass.
            status = "UNTESTED"
            ev = "untested"
        row.update({
            "rc9_status": status,
            "rc9_evidence_type": ev,
            "priority": upd.get("priority") if upd and upd.get("priority") else priority_for(r),
            "reproducible_test": (upd.get("test") if upd else
                                  "Historical method: " + (r.get("test_method") or "")),
            "rc9_notes": (upd.get("notes") if upd else
                          "Carried forward from the preserved 3L matrix; not re-tested "
                          "on the live RC9 rootfs/RC8 fallback runtime in Phase 3P."),
        })
        out.append(row)
    for nr in NEW_ROWS:
        row = {k: nr.get(k, "") for k in cols}
        row.update({
            "rc9_status": nr["rc9_status"],
            "rc9_evidence_type": nr["rc9_evidence_type"],
            "priority": nr["priority"],
            "reproducible_test": nr["rc9_notes"] if False else nr["reproducible_test"],
            "rc9_notes": nr["rc9_notes"],
        })
        out.append(row)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols + new_cols)
        w.writeheader()
        w.writerows(out)
    from collections import Counter
    status = Counter(r["rc9_status"] for r in out)
    ev = Counter(r["rc9_evidence_type"] for r in out)
    pri = Counter(r["priority"] for r in out)
    SUMMARY.write_text(json.dumps({
        "schema": "sonicpad-phase3p-rc9-parity-summary/1",
        "historical_rows": len(old), "new_rows": len(NEW_ROWS),
        "total_rows": len(out),
        "historical_status_counts": dict(Counter(r["candidate_status"] for r in old)),
        "rc9_status_counts": dict(status),
        "rc9_evidence_type_counts": dict(ev),
        "priority_counts": dict(pri),
        "note": "Original 18 columns are preserved for history. rc9_* columns are "
                "the current Phase 3P assessment; PASS/PARTIAL on offline/static "
                "rows is not a live RC9-runtime behavioral pass. Rows with historical "
                "LIVE_API evidence that were not revalidated are marked untested."},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("rows", len(old), "+", len(NEW_ROWS), "status", dict(status),
          "evidence", dict(ev))


if __name__ == "__main__":
    main()
