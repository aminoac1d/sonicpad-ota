# Phase 3O — RC9 consolidation plan

Date: 2026-12-31. Status: proposed offline build; no physical operation or public release authorized.
Baseline: branch `phase2d/native-builder-corrections`, commit `40e5db0e8b084c0c25b4d265b483502372e38adc` or reviewed successor.

## Owner acceptance and evidence

The owner reports "الطباعة جيدة" (printing is good) on the repaired live RC8. Record this as owner-confirmed successful printing, not a fully instrumented print acceptance test. Duration, model, G-code, peripheral coverage and cold reboot after the repair have not been independently established.

RC8 rootfs is active in slot A (p7, 1.0.6.54.28); slot B retains RC7. The original RC8 artifact failed initial physical acceptance and remains a defective historical artifact: do not reinstall it. The live repair at 3ae1bf1 and RC8 activation at 40e5db0 restored all four Moonraker ports, Klipper/MCU connectivity on USB2, native UI/API, builder, OTA isolation, history and compatibility hooks. The first 15-minute window included one unexplained approximately 12-second slot-2 service restart; the second 15-minute window passed all 18 strict checks. Do not hide or claim a root cause for that transient. Baseline tests: 259 tools (one skipped), 24 proxy, 49/49 catalog.

Read:
- PHASE3N_RC8_CANDIDATE_REPORT.md
- PHASE3N_B_RC8_POST_FLASH_ACCEPTANCE.md
- PHASE3N_C_RC8_RECOVERY_REPORT.md
- PHASE3N_C_RC8_ACTIVATION_AND_STABILITY_REPORT.md
- RC8_ACCEPTANCE_CHECKLIST.md and the Phase 3L parity matrix.

## Goal

Produce a reproducible private RC9 (proposed version 1.0.6.54.29, verify unused and consistent) containing every proven source/live correction, so a normal USB update or clean PC recovery does not require SSH hotfixes. No unrelated features or upstream version changes in this phase.

## Implementation and regression gates

1. Reconcile all RC4–RC8 fixes, especially Phase 3I/J/K/M/M.1/M.2/N-C, against the final build input tree. Check every managed file, executable and actual deployed hash; do not assume a source commit automatically enters the image. Include all compatibility helpers, Qt adapter, BootGuide, multi-printer/status/discovery, file paths/history, lifecycle hooks and TLS/OTA protections. Check every release marker, service path and manifest for stale hardcoded RC7/RC8 assumptions; preserve intentional fallback references.
2. Prove trusted immutable /rom bootstrap, including when the old bootstrap itself and its manifest/payload/helper closure are shadowed in upper. Verify read-only mount and active rootfs identity, canonical payload hashes, atomic copy-up, backup/rollback, interrupted transaction recovery, idempotence and unknown-content refusal. Include phase3k_multiprinter.py and moonraker_compat/sitecustomize.py. Test direct executable invocation (shebang first, valid mode and legacy delegation). Rehearse actual captured repaired RC8 overlay, failed RC8 overlay, RC7 live and packaged overlays, supported earlier baselines, clean stock/empty overlay and unknown user edits. Test both A/B directions and shared-overlay behavior when falling back to RC7/RC8; never discard user files or force unknown hashes.
3. Embed the corrected service controller (actual process/listener identity, only proven-stale owned UDS cleanup, bounded stopped recovery, visible pending failure, verified restarts). Reproduce stop timeout/partial stop and failed trial recovery without stranded services. Verify actual native procd launch paths with a 180-second trial policy, runtime-ready refreshed on commit AND rollback, rejection handling and valid previous runtime. Retain safe busy/unknown gates and distinguish expected-offline printers from infrastructure failure without masking genuine errors. Do not bypass restart or readiness checks.
4. Run all tools and proxy tests and 49/49 catalog loader tests; restore missing fixtures or disclose skipped tests and impact. Add regression tests for the exact RC7 and RC8 physical failures, release-specific compatibility gates, and final image integration. Run isolated ARM64 lab with all four service instances, actual vendor backend, nginx, original UI where feasible, builder Generate/Export, local history, status/discovery, simulated pause/resume and batch refusal. Test factory-empty seed, upgrade, activation/rollback, restart and cold boot. Exercise native execution rather than only syntax checks. Investigate the observed transient using existing evidence; add read-only bounded diagnostic logging if justified, but do not claim resolution without evidence.
5. Keep original vendor UI, kernel/OS, configs, calibration, G-code and history intact. Preserve OTA isolation, verified TLS, external cloud reporting disabled, automatic power-loss recovery disabled pending qualified policy, laser disabled, and unqualified SLR/LIDA/AI motion blocked. Keep V3 SE/KE unsupported and two true small-flash capacity failures explicit; board-specific flash eligibility remains separate. Update the parity matrix without converting offline or owner observations into unsupported physical PASS claims.

## Deliverables and package verification

Build fresh private full USB SWU + matching config.ini, optional minimal-write SWU + matching config.ini, and standalone PhoenixSuit/FEL recovery IMG from the same audited RC9 rootfs and runtime seed. Use official packaging paths; verify stock swupdate --check, metadata/MD5, SHA256SUMS, actual embedded payload identity in each SWU and both IMG rootfs slots, partition fit/headroom, IMG checksums/CRC/alignment, immutable payloads, and release leakage scan. Explain any unscanned files. Keep vendor-containing binaries, credentials, device data and existing backups private. Preserve all prior bundles as historical artifacts and label defective ones clearly.

Document slot effects: starting on current slot A, stock SWU targets B (overwrites RC7 and retains RC8 raw slot A); minimal-write omits only U-Boot write. Shared overlay is not independently preserved by A/B. No automatic boot-slot fallback is assumed. The IMG overwrites both slots and is for factory/recovery, not the normal update path.

Publish source, sanitized manifests, test logs, final audit, acceptance and recovery guide, status and updated matrix to this branch. Record exact source SHA and artifact hashes. No branch merge, public firmware release or physical device actions during offline work.

## Physical acceptance after offline build

Separately schedule a clean reboot check on the current repaired RC8 when no print is running, if not yet performed; verify automatic startup, active runtime, health, MCU and UI without manual intervention. Before owner-approved RC9 USB update, verify exact artifact pair, idle state, current slot, overlay compatibility and recovery readiness. After update, require RC9 runtime committed and healthy, native services automatically started, original UI and existing printer functions, multi-printer/offline handling, TLS/OTA, existing data and a supervised real print. Check reboot persistence and stable monitoring with no unexplained restart. Factory reset and PC recovery IMG validation are distinct, destructive maintenance operations requiring separate approval. Physical power-loss/filament, multiple MCU, camera and other previously open feature acceptance remain explicitly pending until tested.

Stop at offline audited private artifacts and report remaining defects or gates. No live deployment, reset, reboot, printer action or flash is authorized by this plan.
