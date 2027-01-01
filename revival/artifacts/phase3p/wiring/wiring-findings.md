# Phase 3P wiring coverage ledger

Machine-readable graph: `wiring-graph.json`; edge ledger: `coverage-ledger.csv`; summary: `coverage-summary.json`.

## Counts (generated edges, not behavioral proof)

* **nodes:** 722
* **edges:** 2367
* **mapped_static_unverified:** 2333
* **verified_live:** 14
* **verified_offline:** 2
* **broken_confirmed:** 11
* **unresolved:** 3
* **gated_or_broken_or_known_boundary:** 4

### Status counts

* broken_confirmed: 11
* gated_or_broken: 4
* mapped_static: 2333
* unresolved: 3
* verified_live: 14
* verified_offline: 2

### Explicit finding edges

* `E02334` service:procd -> service:klipper_service — **broken_confirmed** (live_read_only) [SYSTEM-021, SYSTEM-003]
* `E02335` service:procd -> release:rc9_trial — **broken_confirmed** (live_read_only) [SYSTEM-021, SYSTEM-006]
* `E02336` release:rc9_trial -> health:health_supervisor — **broken_confirmed** (live_read_only) [SYSTEM-021]
* `E02337` release:rc9_rootfs -> identity:effective_runtime — **broken_confirmed** (live_read_only) [SYSTEM-022]
* `E02338` release:rc8 -> health:health_supervisor — **verified_live** (live_read_only) [SYSTEM-021, SYSTEM-022, MULTI-009]
* `E02339` orca:octoprint -> nginx:port80 — **verified_live** (live_read_only) [PRINT-020, PRINT-002]
* `E02340` nginx:port80 -> moonraker:slot1_7125 — **broken_confirmed** (live_read_only) [PRINT-020, PRINT-002, FILES-008]
* `E02341` moonraker:slot1_7125 -> storage:shared_gcodes — **verified_live** (live_read_only) [FILES-008, PRINT-020, FILES-006]
* `E02342` storage:shared_gcodes -> moonraker:slot2_7126 — **broken_confirmed** (live_read_only) [FILES-008, FILES-006, PRINT-002]
* `E02343` moonraker:slot1_7125 -> klipper:slot1 — **broken_confirmed** (live_read_only) [PRINT-020, PRINT-002]
* `E02344` moonraker:slot2_7126 -> klipper:slot2 — **verified_live** (live_read_only) [PRINT-001, PRINT-003, PRINT-013]
* `E02345` moonraker:slot2_7126 -> klipper:slot2 — **verified_offline** (offline) [PRINT-021]
* `E02346` ui:touchscreen_resume -> proxy:printer_print_resume — **verified_live** (live_read_only) [PRINT-021, UI-010]
* `E02347` proxy:printer_print_resume -> moonraker:slot2_7126 — **unresolved** (live_read_only) [PRINT-021, UI-010]
* `E02348` moonraker:slot2_7126 -> klipper:slot2 — **broken_confirmed** (live_read_only) [PRINT-021, PRINT-003]
* `E02349` klipper:slot2 -> klipper:slot2 — **verified_offline** (offline) [PRINT-021]
* `E02350` hardware:ch341_usb -> klipper:slot2 — **verified_live** (live_read_only) [PRINT-015, PRINT-022]
* `E02351` klipper:slot2 -> print:job_000009 — **verified_live** (live_read_only) [PRINT-022, PRINT-015]
* `E02352` ui:extrusion_config -> local:rotationDistanceData — **broken_confirmed** (static) [UI-012]
* `E02353` ui:extrusion_config -> backend:set_press_advance — **unresolved** (static) [UI-012]
* `E02354` ui:extrusion_config -> stock_klipper:set_extruder_rotation_distance — **broken_confirmed** (static) [UI-012, CAL-006]
* `E02355` ui:extrusion_config -> stock_klipper:set_extruder_gear_ratio — **broken_confirmed** (live_read_only) [UI-012, CAL-007]
* `E02356` rc9:overlay -> rc9:rootfs_manifest — **verified_live** (live_read_only) [SYSTEM-005, SYSTEM-019, SYSTEM-020]
* `E02357` health:health_supervisor -> proxy:8005 — **verified_live** (live_read_only) [SYSTEM-003, SYSTEM-010]
* `E02358` nginx:80 -> ui:fluidd_web — **verified_live** (live_read_only) [UI-001, UI-008, MULTI-002]
* `E02359` backend:8004 -> multiprinter:status — **verified_live** (live_read_only) [MULTI-002, MULTI-003]
* `E02360` health:health_supervisor -> klipper:slot2 — **verified_live** (live_read_only) [PRINT-015, MULTI-009, SAFETY-003]
* `E02361` proxy:ota_isolation -> ota:policy — **verified_live** (live_read_only) [SYSTEM-010, NET-008]
* `E02362` security:nginx -> network:lan — **verified_live** (live_read_only) [NET-003, NET-005, NET-004]
* `E02363` feature:CAM-006 -> known_boundary:cloud_ai — **gated_or_broken** (offline) [CAM-006]
* `E02364` feature:CAM-007 -> known_boundary:slr_gphoto — **gated_or_broken** (offline) [CAM-007]
* `E02365` feature:CAM-008 -> known_boundary:lida — **gated_or_broken** (offline) [CAM-008, SAFETY-005, CAL-009]
* `E02366` feature:PRINT-011 -> known_boundary:power_loss — **gated_or_broken** (offline) [PRINT-011]
* `E02367` feature:PRINT-017 -> known_boundary:material_break — **unresolved** (offline) [PRINT-017, PRINT-006, PRINT-010]

## Interpretation

Counts are over generated edges, not proof of exhaustive behavioral coverage. Inventory mapping covers all 3L crosswalk items but most are static/unverified. Verified edges are only those explicitly traced live/offline in this audit.
