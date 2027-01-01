#!/usr/bin/env python3
"""Build the RC10 120-row feature parity matrix and review summary.

Preserves every Phase 3P row and its historical columns, then appends the
Phase 3Q RC10 assessment.  No row is dropped or silently promoted: rows without
new offline evidence retain their status and carry an explicit review note.
"""
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "revival/artifacts/phase3p/feature-parity-matrix.csv"
OUT = ROOT / "revival/artifacts/phase3q/feature-parity-matrix.csv"
SUMMARY = ROOT / "revival/artifacts/phase3q/parity-summary.json"

CODE_COMMIT = "7cf6265c+5100d2c2"
VALIDATION_COMMIT = "5100d2c2"

UPLOAD_TEST = ("phase3q_upload_lab.py real Moonraker lab: slot1 unconfigured on "
               "7125, slot2 Klipper/Moonraker on 7126, shared gcode root")
EXTRUDER_TEST = ("phase3q_extruder_lab.py on final RC10 rootfs/release with "
                 "pinned Klipper 0.12 + Moonraker 0.11")
M25_TEST = ("phase3q_m25_lab.py on final RC10 rootfs/release with pinned "
            "Klipper + Moonraker and host-MCU simulator")
BOOT_TEST = ("test_phase3q_rc10.py BootGate/RuntimeIdentity; "
             "phase3q_rc10_rehearsals.py chroot runtime cases")

# id -> (status, evidence_type, disposition, reproducible_test, note)
RC10 = {
    # ---- Original UI / setup ----
    "UI-001": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: stock QML shell unchanged apart from the RC10 Sprite "
               "rotation-distance correction; no RC10 display/touch smoke."),
    "UI-002": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: menus/dialogs are stock and were not modified by RC10; "
               "physical touchscreen walkthrough remains an owner gate."),
    "UI-003": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: translations/locale resources are stock; no new "
               "language-switch execution on hardware."),
    "UI-004": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: on-screen keyboard is stock QML; no physical text-entry "
               "test on RC10."),
    "UI-005": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: brightness/sleep behavior is stock; display hardware "
               "validation remains outstanding."),
    "UI-006": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: sound/mute/touch feedback is stock; no audio/touch "
               "hardware test on RC10."),
    "UI-007": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: date/time/timezone/locale resources unchanged; no "
               "hardware clock/UI test."),
    "UI-008": ("PARTIAL", "offline", "retested_offline",
               "phase3q_nginx_lab.py packaged ARM64 nginx lab (six UI server "
               "blocks, packaged HTML and runtime-status alias)",
               "Reviewed: packaged ARM64 nginx served Fluidd/Fluidd-Pad/Mainsail "
               "HTML on all six configured UI/server listeners and the "
               "runtime-status alias returned JSON in a loopback-only chroot. "
               "Physical browser/mobile/WebSocket behavior was not exercised."),
    "UI-009": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: Mainsail availability remains as stock (not provided "
               "as a separate UI in this image); no change."),
    "UI-010": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: Qt native/JS bridge unchanged by RC10; no display/Qt "
               "runtime smoke on hardware."),
    "UI-011": ("PARTIAL", "static", "unchanged_static", "",
               "Reviewed: hidden developer/factory/test routes unchanged; this "
               "row needs a security/interface review, not an offline patch."),
    "UI-012": ("PARTIAL", "offline", "fixed_offline",
               "test_phase3q_rc10 PatchesTests + " + EXTRUDER_TEST,
               "Fixed: rootfs Sprite UI now submits the selected "
               "rotation_distance; stock Moonraker /printer/*extruder* endpoints "
               "and Klipper webhooks restored. Lab set/read 7.5 and 1:1, rejected "
               "invalid values without shutdown, saved/restarted config. Physical "
               "touchscreen model-save/reboot remains an owner gate."),
    "SETUP-001": ("PARTIAL", "static", "unchanged_static", "",
                  "Reviewed: first-boot wizard is stock; physical onboarding not "
                  "re-run on RC10."),
    "SETUP-002": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide + test_phase3j_bootguide_compat; "
                  "RealKlipperCatalogTests 49/49",
                  "Reviewed: 50-model catalog and 62-preset manifest tests pass; "
                  "49 ready/migrated configs load in real pinned Klipper. Physical "
                  "BootGuide/UI catalog selection still requires owner test."),
    "SETUP-003": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3d_config + test_phase3j_bootguide_compat",
                  "Reviewed: config migration/import and BootGuide reconcile "
                  "tests pass in RC10 full suite; no physical add/custom-import "
                  "workflow test."),
    "SETUP-004": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: delete/re-register clean slot needs live procd/data "
                  "verification and remains hardware-gated."),
    "SETUP-005": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3d_config + test_phase3j_bootguide_compat",
                  "Reviewed: include-closure and schema-migration tests pass; "
                  "real-Klipper catalog configs load; no physical slot migration."),
    "SETUP-006": ("PARTIAL", "untested", "hardware_gate", "",
                  "Reviewed: USB port/serial mapping requires the physical CH341 "
                  "MCU/USB path; RC10 made no hardware mapping change."),
    "SETUP-007": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide + test_phase3j_bootguide_compat",
                  "Reviewed: BootGuide card-mode generation/copy/export tests "
                  "pass; RC10 compatibility patch accepts rc10 target. No SD-card "
                  "or vendor boot test."),
    "SETUP-008": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide DirectFlashTests; "
                  "test_phase3j_bootguide_compat",
                  "Reviewed: direct line-write safety guard tests pass (disabled "
                  "without vendor upstream; tampered asset refused); no physical "
                  "write test."),
    "SETUP-009": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide + test_phase3j_bootguide_compat",
                  "Reviewed: STM32 Firmware Tools generation/export tests pass; "
                  "pass-to-board/flash remains SETUP-013 hardware gate."),
    "SETUP-010": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide + test_phase3j_bootguide_compat",
                  "Reviewed: AVR/non-STM32 local generation/export tests pass; no "
                  "physical board flashing."),
    "SETUP-011": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide + test_phase3j_bootguide_compat",
                  "Reviewed: unsupported/error/cancel/repeated-build/stale-output "
                  "cases in the offline suites pass; no physical workflow test."),
    "SETUP-012": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3f_bootguide + test_phase3j_bootguide_compat",
                  "Reviewed: board-specific eligibility/version-matching tests "
                  "pass; no new board eligibility added."),
    "SETUP-013": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: firmware pass-to-board and flash verification remain "
                  "hardware/safety gated; no device flashing authorized."),
    "SETUP-014": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3j_bootguide_compat F103UpstreamCompatibilityTests "
                  "+ RealKlipperCatalogTests",
                  "Reviewed: F103 64 KiB bootloader geometry and presets pass "
                  "offline tests and real Klipper loads; physical F103 board not "
                  "tested."),

    # ---- Multi-printer ----
    "MULTI-001": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3k_multiprinter RegistryStatusTests",
                  "Reviewed: registry/default-slot selection and native USB1-4 "
                  "mapping tests pass; live one-slot RC9 data was not revalidated "
                  "on RC10."),
    "MULTI-002": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3k_multiprinter MoonrakerPatchTests + endpoint "
                  "inventory; two-slot upload lab",
                  "Reviewed: RC10 ships machine/multi_machine and "
                  "machine/get_machine_info compat handlers (plus history/list_objs "
                  "alias); full suite passes and two Moonraker instances served "
                  "HTTP. Live Fluidd discovery not re-run on RC10."),
    "MULTI-003": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3k_multiprinter RegistryStatusTests",
                  "Reviewed: disconnected/offline/idle/printing/paused state "
                  "transition tests pass; physical live status not revalidated."),
    "MULTI-004": ("PARTIAL", "untested", "hardware_gate", "",
                  "Reviewed: four independent routed printers/WebSockets were not "
                  "exercised on hardware; only two Moonraker HTTP instances were "
                  "used in the upload lab."),
    "MULTI-005": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: USB disconnect/reconnect/switch/reboot persistence is "
                  "blocked by the absent CH341 path and requires owner hardware "
                  "testing."),
    "MULTI-006": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3k_multiprinter BatchGuardTests",
                  "Reviewed: batch target identity/selection tests pass offline; "
                  "no physical multi-printer batch."),
    "MULTI-007": ("PASS", "offline", "retested_offline",
                  "test_phase3k_multiprinter BatchGuardTests (full RC10 suite)",
                  "Reviewed: offline/duplicate/stale/busy batch rejection tests "
                  "pass in RC10 full suite; physical batch rejection not run."),
    "MULTI-008": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: valid multi-printer batch print/isolation requires "
                  "multiple connected hardware targets; remains untested."),
    "MULTI-009": ("PASS", "offline", "retested_offline",
                  "test_phase3k_multiprinter RegistryStatusTests + "
                  "test_phase3m1_safety health/compat tests",
                  "Reviewed: infrastructure vs expected-offline vs genuine-failure "
                  "health semantics pass offline after RC10 health/boot changes; "
                  "live health not revalidated."),
    "MULTI-010": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3k_multiprinter + test_phase3m1_safety",
                  "Reviewed: touch_status/printer-state compatibility tests pass; "
                  "BLTouch saved z_offset was not read on physical hardware."),

    # ---- Print lifecycle ----
    "PRINT-001": ("PARTIAL", "untested", "hardware_gate", "",
                  "Reviewed: RC9 live local-touchscreen job evidence retained; "
                  "RC10 touchscreen start was not run (labs start via Moonraker "
                  "HTTP, not the physical UI)."),
    "PRINT-002": ("PARTIAL", "offline", "fixed_offline", UPLOAD_TEST,
                  "Fixed: explicit upload+print start failure now returns HTTP 409 "
                  "with effective slot/port/start error; upload-only stays 201. Lab "
                  "proved slot1 wrong-slot 409 (names slot 1/7125, file visible to "
                  "slot2), slot2 start, and busy-slot rejection. Physical "
                  "OrcaSlicer host port 7126 confirmation remains."),
    "PRINT-003": ("PARTIAL", "offline", "fixed_offline", M25_TEST,
                  "Fixed: M25-inserted pause joins pause_resume state; standard "
                  "PAUSE/RESUME/cancel, snapshot resume and invalid-resume error "
                  "verified in real Klipper/Moonraker lab. Supervised physical "
                  "print/pause/resume/material test remains."),
    "PRINT-004": ("PARTIAL", "static", "unchanged_static", "",
                  "Reviewed: emergency stop/shutdown paths are stock; no physical "
                  "or safety test on RC10 (see SAFETY rows)."),
    "PRINT-005": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: homing/axis motion requires physical hardware and "
                  "owner safety approval; no offline substitute closes it."),
    "PRINT-006": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3m1_safety; RC10 full tools suite",
                  "Reviewed: offline extrusion/retraction and load/unload command "
                  "tests pass; RC10 extruder API lab restores get/set contracts, "
                  "but no physical extrusion or filament load/unload was run."),
    "PRINT-007": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: heater controls/presets/cooldown/graphs require "
                  "thermal hardware and safety validation; remains untested."),
    "PRINT-008": ("UNTESTED", "untested", "hardware_gate", "",
                  "Reviewed: fan controls/speed/flow overrides require physical "
                  "hardware; remains untested."),
    "PRINT-009": ("PARTIAL", "offline", "retested_offline", M25_TEST,
                  "Reviewed: print_stats state/filename/progress observed in real "
                  "pinned M25 lab; UI ETA/notifications and physical display are "
                  "not covered."),
    "PRINT-010": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3m1_safety; RC10 full tools suite",
                  "Reviewed: offline filament runout/recovery safety tests pass; "
                  "physical runout/swap sensor test remains an owner gate."),
    "PRINT-011": ("PARTIAL", "offline", "safety_deferred",
                  "test_phase3m1_safety CheckpointSafetyTests",
                  "Reviewed: automatic power-loss resume stays disabled pending "
                  "separate safety qualification; torn/stale checkpoint rejection "
                  "tests pass. RC10 does not add auto-resume; physical power-loss "
                  "test is not authorized."),
    "PRINT-012": ("PARTIAL", "static", "unchanged_static", "",
                  "Reviewed: object exclusion is stock Klipper/Moonraker behavior; "
                  "no code change and no live test."),
    "PRINT-013": ("PARTIAL", "untested", "hardware_gate", "",
                  "Reviewed: history/list_objs alias has offline tests, but live "
                  "history/statistics/reprint were not re-exercised on RC10."),
    "PRINT-014": ("PARTIAL", "static", "unchanged_static", "",
                  "Reviewed: macros/console/custom G-code paths are stock; no new "
                  "macro regression test beyond existing suite; physical console "
                  "not run."),
    "PRINT-015": ("PARTIAL", "untested", "hardware_gate", "",
                  "Reviewed: RC9 live evidence shows CH341 USB loss, Klipper "
                  "shutdown, heaters at 0 and job 000009 paused >11h; RC10 keeps "
                  "state truthful and does not auto-resume. Owner must inspect USB "
                  "MCU and explicitly dispose of the paused job."),
    "PRINT-017": ("PARTIAL", "offline", "retested_offline",
                  "test_phase3m1_safety M600/SWAP_RESUME tests",
                  "Reviewed: M600 guards, swap-resume sequence and macro failure "
                  "tests pass offline; physical material-break/swap test remains."),
    "PRINT-018": ("PARTIAL", "offline", "retested_offline",
                  "phase3q_m25_lab local_events + test_phase3m2_parity "
                  "EventBridgeUnitTests",
                  "Reviewed: local print_start/print_pause/print_resume/"
                  "print_cancel events were emitted by the real lab, including M25 "
                  "pause/resume; Creality cloud/backend reporting was not "
                  "contacted and remains unverified."),
    "PRINT-019": ("PARTIAL", "untested", "hardware_gate", "",
                  "Reviewed: history rows/total_duration were observed in M25 lab, "
                  "but cross-API total-time parity and reprint were not "
                  "re-exercised on RC10."),
    "PRINT-020": ("PARTIAL", "offline", "fixed_offline", UPLOAD_TEST,
                  "Fixed: OrcaSlicer/OctoPrint upload+print failures are now "
                  "visible 409 errors with slot identity and no cross-slot "
                  "redirect; upload-only unchanged. Owner OrcaSlicer test must use "
                  "slot2 host port 7126."),
    "PRINT-021": ("PARTIAL", "offline", "fixed_offline", M25_TEST,
                  "Fixed: active VirtualSD M25 routes through PauseResume.cmd_PAUSE "
                  "(SAVE_GCODE_STATE, is_paused/sd_paused, checkpoint invalidation, "
                  "local event); lab recorded pause/resume events and resumed at "
                  "the correct position. Physical touchscreen Resume remains."),
    "PRINT-022": ("PARTIAL", "offline", "fixed_offline",
                  "test_phase3m1_safety + phase3q_m25_lab invalid-resume case",
                  "Fixed offline contract: invalid RESUME now raises a visible "
                  "400/command error instead of a silent informational success; "
                  "no auto-resume after shutdown/MCU loss; state remains truthful. "
                  "Physical CH341 reconnect and job 000009 disposition remain owner "
                  "gates."),

    # ---- Calibration ----
    "CAL-001": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: manual leveling/Z-offset is stock; no RC10 hardware "
                "motion or safety test."),
    "CAL-002": ("PARTIAL", "offline", "retested_offline",
                "test_phase3m1_safety; RC10 full tools suite",
                "Reviewed: offline bed mesh/probe tests pass; physical probe/bed "
                "motion not run."),
    "CAL-003": ("UNTESTED", "untested", "hardware_gate", "",
                "Reviewed: PID calibration requires heater thermals and safety "
                "supervision; remains untested."),
    "CAL-004": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: input shaping/resonance paths unchanged; accelerometer "
                "hardware absent for physical validation."),
    "CAL-005": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: pressure advance is untouched by RC10's extruder API "
                "restoration; no new pressure-advance calibration test."),
    "CAL-006": ("PARTIAL", "offline", "fixed_offline", EXTRUDER_TEST,
                "Fixed: stock rotation_distance/gear_ratio getters and setters "
                "restored; lab read 7.5 and 1:1, rejected zero/text/gear values "
                "without Klipper shutdown, and enforced idle/busy guard. Physical "
                "extrusion/calibration motion not tested."),
    "CAL-007": ("PARTIAL", "offline", "fixed_offline", EXTRUDER_TEST,
                "Fixed: settings stage Klipper autosave; lab SAVE_CONFIG wrote "
                "backup plus autosave rotation_distance=7.5 and gear_ratio=1:1, "
                "read them after Klipper restart, and rejected setters while "
                "printing. Physical reboot/calibration persistence remains."),
    "CAL-008": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: G-sensor/vendor calibration workflows unchanged; "
                "accelerometer hardware and vendor calibration services absent."),
    "CAL-009": ("UNSUPPORTED", "static", "vendor_blocker", "",
                "Reviewed: V3 SE/KE prtouch_v2/z_compensate/GD32F303 workflow "
                "remains unsupported; no validated vendor firmware/pin map exists. "
                "Small-flash eligibility remains limited to upstream-proven "
                "candidates."),

    # ---- Files ----
    "FILES-001": ("PARTIAL", "static", "unchanged_static", "",
                  "Reviewed: local storage browsing/file list is stock; upload lab "
                  "listed the shared gcode root but did not exercise the UI."),
    "FILES-002": ("PARTIAL", "static", "unchanged_static", "",
                  "Reviewed: USB storage mount/detection/removal requires physical "
                  "media and was not tested."),
    "FILES-003": ("PARTIAL", "offline", "retested_offline", UPLOAD_TEST,
                  "Reviewed: real Moonraker upload/list worked on the shared root; "
                  "download/rename/delete/capacity and physical USB storage were "
                  "not exercised."),
    "FILES-004": ("PARTIAL", "offline", "retested_offline", UPLOAD_TEST,
                  "Reviewed: upload lab parsed G-code metadata through real "
                  "Moonraker; thumbnail/preview/STL/CXBin native parsing unchanged "
                  "and not re-tested."),
    "FILES-005": ("PASS", "offline", "retested_offline",
                  "test_phase3g_virtual_sdcard_fix + RC10 rootfs audit + "
                  "two-slot lab shared-root check",
                  "Reviewed: virtual-SD path rewrite tests pass, audit verifies "
                  "the packaged default config, and the real lab showed the shared "
                  "gcode root; all four physical slots were not re-tested."),
    "FILES-006": ("PARTIAL", "offline", "fixed_offline", UPLOAD_TEST,
                  "Fixed: shared upload root is preserved for stock compatibility; "
                  "wrong-slot upload+print no longer silently succeeds and returns "
                  "explicit slot/port error; no cross-slot auto-start. Physical "
                  "multi-slot workflow remains."),
    "FILES-007": ("PARTIAL", "offline", "unchanged_offline", "",
                  "Reviewed: prior offline data migration/recovery tests remain in "
                  "the RC10 full suite; no live file/history migration test."),
    "FILES-008": ("PARTIAL", "offline", "fixed_offline", UPLOAD_TEST,
                  "Fixed: upload responses now report print_started, print_slot "
                  "and effective_slot; lab used two real Moonraker instances on "
                  "the shared root and proved slot identity/failure visibility. "
                  "Physical four-instance OrcaSlicer workflow remains."),

    # ---- Camera ----
    "CAM-001": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: stock rootfs/runtime contains gphoto2 and ffmpeg but no "
                "mjpg-streamer binary although nginx has mjpgstreamer upstreams; "
                "no camera hardware enumerated."),
    "CAM-002": ("UNTESTED", "untested", "hardware_gate", "",
                "Reviewed: live camera stream cannot be validated without camera "
                "hardware and the missing mjpg-streamer executable; no safe "
                "offline implementation is available from stock assets."),
    "CAM-003": ("UNTESTED", "untested", "hardware_gate", "",
                "Reviewed: multiple-camera/reconnect behavior needs multiple "
                "physical cameras; remains untested."),
    "CAM-004": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: camera resolution/focus/settings require hardware and "
                "the stock streamer; unchanged."),
    "CAM-005": ("PARTIAL", "offline", "retested_offline",
                "test_phase3m2_parity MoonrakerTimelapseCompatTests + RC10 full "
                "suite",
                "Reviewed: saveFramesZip/timelapse compatibility tests pass and "
                "stock ffmpeg exists; no physical camera capture/render/export."),
    "CAM-006": ("FAIL", "offline", "vendor_blocker", "",
                "Reviewed: AI failure detection/cloud features depend on absent "
                "Creality/vendor cloud services and were deliberately not enabled "
                "or contacted. Offline replacement would be unvalidated scope."),
    "CAM-007": ("FAIL", "offline", "vendor_blocker", "",
                "Reviewed: stock gphoto/SLR/timelapse move and capture hooks in "
                "virtual_sdcard are entangled with print motion and require the "
                "proprietary camera integration/hardware. Left unfixed rather than "
                "risk motion; local stock timelapse paths remain."),
    "CAM-008": ("FAIL", "offline", "vendor_blocker", "",
                "Reviewed: LIDA first-layer/flow hooks call an absent local vendor "
                "service and are embedded in virtual_sdcard motion flow. Cannot be "
                "safely recreated offline from stock assets; left disabled."),

    # ---- Network ----
    "NET-001": ("PARTIAL", "untested", "hardware_gate", "",
                "Reviewed: Ethernet/Wi-Fi scan/connect/disconnect was not exercised "
                "on physical RC10; network configuration unchanged."),
    "NET-002": ("PARTIAL", "untested", "hardware_gate", "",
                "Reviewed: reconnect/DHCP/static/hostname behavior not revalidated "
                "on physical RC10; unchanged."),
    "NET-003": ("PARTIAL", "offline", "retested_offline",
                "two-slot real Moonraker HTTP lab + phase3q_nginx_lab.py "
                "(loopback-only)",
                "Reviewed: packaged ARM64 nginx served HTTP/UI on its configured "
                "loopback listeners and two real Moonraker HTTP instances served "
                "API/WebSocket-capable endpoints in the upload lab. CORS, live "
                "WebSocket sessions and LAN exposure were not re-tested on "
                "physical RC10."),
    "NET-004": ("PARTIAL", "static", "unchanged_static", "",
                "Reviewed: SSH/access configuration is stock and unchanged; no "
                "live SSH test."),
    "NET-005": ("PARTIAL", "offline", "retested_offline",
                "RC10 audit TLS/CA config checks; RC10 rootfs review",
                "Reviewed: no nginx TLS listener/certificate is configured; "
                "Moonraker uses a CA bundle. TLS termination/auth policy was not "
                "changed and needs owner network/security approval."),
    "NET-006": ("PARTIAL", "untested", "vendor_blocker", "",
                "Reviewed: Creality cloud login/pairing and cloud features were not "
                "contacted or enabled; cloud dependency remains absent/blocked."),
    "NET-007": ("PARTIAL", "untested", "vendor_blocker", "",
                "Reviewed: remote monitoring/telemetry/feedback depend on cloud "
                "services and were not contacted; no offline replacement added."),
    "NET-008": ("PARTIAL", "offline", "retested_offline",
                "loopback-only network namespace labs; test_phase3h_ota_isolation; "
                "RC10 audit OTA marker/host checks",
                "Reviewed: M25/extruder/upload labs ran with loopback only; OTA "
                "isolation marker/host isolation verified by audit/tests. Live "
                "upstream-outage handling was not re-run on physical RC10."),

    # ---- System ----
    "SYSTEM-001": ("PARTIAL", "untested", "hardware_gate", "",
                   "Reviewed: CPU/RAM/disk/temp/uptime reporting was not "
                   "revalidated on physical RC10."),
    "SYSTEM-002": ("PARTIAL", "static", "unchanged_static", "",
                   "Reviewed: hardware display/touch/USB/serial/GPIO/PWM/SPI/I2C "
                   "paths remain stock; no physical peripheral sweep on RC10."),
    "SYSTEM-003": ("PARTIAL", "offline", "retested_offline",
                   "test_phase3q_rc10 BootGateTests; RC10 runtime rehearsals; "
                   "RC10 audit startup gates",
                   "Reviewed: generation-aware boot gate installed in all RC10 "
                   "service init scripts and exercised by shell/runtime chroot "
                   "cases; physical procd native cold boot remains an owner gate."),
    "SYSTEM-004": ("PARTIAL", "untested", "hardware_gate", "",
                   "Reviewed: process/log/service restart/crash recovery was not "
                   "re-exercised on live RC10; only lab process lifecycles were "
                   "observed."),
    "SYSTEM-005": ("PASS", "offline", "retested_offline",
                   "phase3q_rc10_rehearsals.py overlay cases 7/7 + RC10 audit "
                   "managed overlay/helper closure",
                   "Reviewed: 7/7 overlay rehearsals passed (clean, RC9, RC7, "
                   "phase3k live, RC6, RC4 routing proxy, unknown custom conflict) "
                   "and audit verified 18 managed + 2 helper hashes; physical boot "
                   "migration not re-run."),
    "SYSTEM-006": ("PARTIAL", "offline", "fixed_offline", BOOT_TEST,
                   "Fixed: generation-aware runtime-ready with boot_id, activation "
                   "after extraction/migrations, stale marker invalidation, trial "
                   "start_uptime validation, stale-boot trial rollback and truthful "
                   "commit/rollback identity. Three chroot runtime cases passed; "
                   "physical RC10 cold boot remains."),
    "SYSTEM-007": ("PARTIAL", "offline", "unchanged_offline", "",
                   "Reviewed: prior offline configuration backup/export/import and "
                   "user-data retention tests remain in the full RC10 suite; no "
                   "live backup/restore test."),
    "SYSTEM-008": ("PARTIAL", "offline", "retested_offline",
                   "phase3q_rc10_rehearsals factory_reset_stale_ready case "
                   "(350s boot, 185s reboot)",
                   "Reviewed: factory-reset/offline-reseed chroot case committed "
                   "releases/rc10 with no trial or rejection and valid boot_id; "
                   "possible long first boot is recorded. Physical factory reset "
                   "remains owner-approved only."),
    "SYSTEM-009": ("PARTIAL", "static", "unchanged_static", "",
                   "Reviewed: stock local update prompts/version display are stock; "
                   "RC10 changes release version to 1.0.6.54.30-rc10 but no live UI "
                   "prompt check."),
    "SYSTEM-010": ("PARTIAL", "offline", "retested_offline",
                   "test_phase3h_ota_isolation + RC10 audit OTA marker/upgrade host",
                   "Reviewed: OTA isolation policy/tests pass and RC10 audit "
                   "verifies the marker/host mapping; no online update was "
                   "attempted and no network/cloud contact was made."),
    "SYSTEM-011": ("PARTIAL", "untested", "hardware_gate", "",
                   "Reviewed: RC10 SWU packages were built/audited offline but not "
                   "installed; owner USB/SWU installation is required before any "
                   "RC10 live claim."),
    "SYSTEM-012": ("N/A", "offline", "not_applicable", "",
                   "Reviewed: RC10 minimal-write SWU was built and audited offline; "
                   "installation remains separately approved/not performed, so the "
                   "row stays not applicable/not installed."),
    "SYSTEM-013": ("PARTIAL", "offline", "retested_offline",
                   "RC10 audit slot_effects + rc8/rc9_fallback chroot runtime cases",
                   "Reviewed: slot A/B effects audited for both SWUs and IMG; RC8 "
                   "and RC9 fallback trials rolled back to fallback and stayed "
                   "there after reboot. Real eMMC slot switching/bootloader not "
                   "exercised."),
    "SYSTEM-014": ("PARTIAL", "offline", "retested_offline",
                   "test_phase3h_phoenix_img + RC10 audit IMG/template hashes",
                   "Reviewed: standalone PhoenixSuit IMG built and audited against "
                   "the recovery template with consistent hashes/slot effects; not "
                   "flashed. PhoenixSuit/FEL physical recovery remains owner gate."),
    "SYSTEM-015": ("PARTIAL", "offline", "retested_offline",
                   "RC10 audit recovery template/IMG checks; "
                   "test_phase3n_c_recovery",
                   "Reviewed: recovery-template/IMG audit and prior recovery tests "
                   "pass; no interrupted-flash or verified backup-restore test was "
                   "performed."),
    "SYSTEM-016": ("PASS", "offline", "retested_offline",
                   "phase3q_rc10_audit.py final audit (AUDIT_RC=0)",
                   "Reviewed: final RC10 1.0.6.54.30 build audit passed all checks; "
                   "rootfs/release/full+minimal SWU/IMG hashes and manifests agree; "
                   "slot effects/partition fit audited. Flash not performed."),
    "SYSTEM-017": ("PARTIAL", "offline", "retested_offline",
                   "RC10 overlay rehearsals + extruder SAVE_CONFIG lab",
                   "Reviewed: overlay rehearsals and SAVE_CONFIG backup/readback "
                   "demonstrated data-preserving migration on chroot fixtures; no "
                   "physical update preservation run."),
    "SYSTEM-018": ("PARTIAL", "untested", "hardware_gate", "",
                   "Reviewed: RC9 live 31-sample/905.95s stability evidence is "
                   "retained but RC10 has no live long-run/stability monitor; "
                   "physical install and owner monitoring required."),
    "SYSTEM-019": ("N/A", "untested", "not_applicable", "",
                   "Reviewed: historical RC7 baseline row; superseded by the RC10 "
                   "rootfs/runtime and not a current RC10 claim."),
    "SYSTEM-020": ("PASS", "offline", "retested_offline",
                   "phase3q_rc10_audit.py final audit; final RC10 package hashes",
                   "Reviewed: final RC10 1.0.6.54.30-rc10 candidate rebuilt and "
                   "audited offline, replacing the RC9 candidate. Verdict is "
                   "offline GO for owner review only; no physical or full parity "
                   "claim."),
    "SYSTEM-021": ("PARTIAL", "offline", "fixed_offline", BOOT_TEST,
                   "Fixed: RC10 trial activation occurs after extraction/"
                   "migrations/BootGuide and before readiness; chroot cases showed "
                   "factory-reset commit, RC8/RC9 fallback rollback + rejection, "
                   "and reboot staying on fallback. Physical RC10 cold-boot commit "
                   "remains."),
    "SYSTEM-022": ("PARTIAL", "offline", "fixed_offline",
                   "test_phase3q_rc10 RuntimeIdentity; RC10 audit runtime-status "
                   "route; phase3q_nginx_lab.py; runtime rehearsal ready markers",
                   "Fixed: runtime-identity.json, health.json installed/effective/"
                   "mismatch/rejection fields, boot_id in runtime-ready and "
                   "read-only nginx /sonicpad/runtime-status route; audit checks "
                   "presence and the real packaged nginx lab returned the fixture "
                   "identity JSON with no-store on all six UI blocks. Original "
                   "touchscreen banner presentation remains stock and needs "
                   "physical verification."),

    # ---- Safety ----
    "SAFETY-001": ("UNTESTED", "untested", "hardware_gate", "",
                   "Reviewed: thermal runaway/limits/heater shutdown are physical "
                   "safety tests requiring supervised hardware; not performed on "
                   "RC10."),
    "SAFETY-002": ("UNTESTED", "untested", "hardware_gate", "",
                   "Reviewed: endstop/probe safety and motion bounds require "
                   "physical supervised tests; not performed."),
    "SAFETY-003": ("PARTIAL", "untested", "hardware_gate", "",
                   "Reviewed: emergency stop/MCU shutdown/safe reconnect require "
                   "physical hardware; RC10 preserves state truth and no "
                   "auto-resume but no live E-stop test."),
    "SAFETY-004": ("PASS", "offline", "retested_offline",
                   "test_phase3m1_safety + test_phase3j_bootguide_compat "
                   "unsupported/laser fail-closed tests",
                   "Reviewed: unsafe model/invalid profile/unsupported hardware "
                   "rejection tests pass in RC10 full suite; no physical safety "
                   "trial."),
    "SAFETY-005": ("INTENTIONALLY_DISABLED", "offline", "policy_disabled",
                   "test_phase3m1_safety LaserAndPauseCheckpointTests",
                   "Reviewed: laser modes remain intentionally disabled/rejected; "
                   "dedicated laser safety hardware acceptance is required before "
                   "any enabling change."),
    "SAFETY-006": ("PARTIAL", "offline", "safety_deferred",
                   "test_phase3f_bootguide + test_phase3j_bootguide_compat",
                   "Reviewed: only upstream-proven small-flash candidates are "
                   "enabled; RC10 added no new board eligibility and flash tests "
                   "remain hardware-gated."),
    "SAFETY-007": ("PASS", "offline", "retested_offline",
                   "test_phase3m1_safety; upload busy-slot 409 lab",
                   "Reviewed: busy/unknown-state restart/update gates pass offline, "
                   "and the upload lab rejected upload+print while slot2 was "
                   "printing; physical safety gate not run."),
    "SAFETY-008": ("PASS", "offline", "retested_offline",
                   "test_phase3m1_safety + test_phase3h_ota_isolation; "
                   "loopback-only labs",
                   "Reviewed: tests/labs show no unwanted print, heater, motion or "
                   "remote firmware update; internet/cloud was isolated in labs and "
                   "no live safety test was performed."),
}

FALLBACK_TEST = {
    "untested": "Not executable offline; requires owner-approved physical test "
                "on the RC10 candidate.",
    "static": "Static crosswalk/code review only; no new RC10 execution.",
    "offline": "Prior offline test evidence retained; re-run where applicable "
               "in the RC10 full suite.",
}


def main():
    with SOURCE.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    source_ids = [r["id"] for r in rows]
    missing = [rid for rid in source_ids if rid not in RC10]
    extra = sorted(set(RC10) - set(source_ids))
    if missing or extra:
        raise SystemExit("RC10 matrix coverage mismatch: missing=%r extra=%r" % (
            missing, extra))
    out = []
    for r in rows:
        rid = r["id"]
        status, evidence, disposition, test, note = RC10[rid]
        row = dict(r)
        row["rc10_status"] = status
        row["rc10_evidence_type"] = evidence
        row["rc10_priority"] = r.get("priority", "P2")
        row["rc10_disposition"] = disposition
        row["rc10_reproducible_test"] = test or r.get(
            "reproducible_test") or FALLBACK_TEST.get(evidence, "")
        row["rc10_notes"] = note
        row["rc10_commit"] = (
            CODE_COMMIT if disposition == "fixed_offline"
            else (VALIDATION_COMMIT if disposition == "retested_offline"
                  else "no code change"))
        out.append(row)
    fields = list(rows[0].keys()) + [
        "rc10_status", "rc10_evidence_type", "rc10_priority",
        "rc10_disposition", "rc10_reproducible_test", "rc10_notes",
        "rc10_commit",
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    summary = {
        "schema": "sonicpad-phase3q-rc10-parity-summary/1",
        "total_rows": len(out),
        "rows_reviewed": len(out),
        "historical_rows": 113,
        "new_rows": 7,
        "priority_counts": dict(sorted(Counter(
            r["rc10_priority"] for r in out).items())),
        "rc10_status_counts": dict(sorted(Counter(
            r["rc10_status"] for r in out).items())),
        "rc10_evidence_type_counts": dict(sorted(Counter(
            r["rc10_evidence_type"] for r in out).items())),
        "rc10_disposition_counts": dict(sorted(Counter(
            r["rc10_disposition"] for r in out).items())),
        "fixed_offline_ids": [r["id"] for r in out
                              if r["rc10_disposition"] == "fixed_offline"],
        "retested_offline_ids": [r["id"] for r in out
                                 if r["rc10_disposition"] == "retested_offline"],
        "remaining_fail_ids": [r["id"] for r in out
                               if r["rc10_status"] == "FAIL"],
        "note": (
            "All 120 Phase 3P rows were reviewed for RC10. Original columns are "
            "preserved; rc10_* columns are the current assessment. No RC10 live "
            "device contact, flashing, reboot or physical motion was performed. "
            "PASS/PARTIAL offline is not a physical acceptance claim; FAIL "
            "CAM-006/007/008, UNSUPPORTED CAL-009, INTENTIONALLY_DISABLED "
            "SAFETY-005 and hardware/owner gates remain explicit."),
    }
    SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
    print(json.dumps({"rows": len(out),
                      "status": summary["rc10_status_counts"],
                      "disposition": summary["rc10_disposition_counts"]},
                     sort_keys=True))


if __name__ == "__main__":
    main()
