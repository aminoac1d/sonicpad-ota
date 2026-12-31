# Phase 3P — RC9 live acceptance and stock feature gap audit

Baseline: `648f0567547a72cbc149b86e8efbd0867c5df82c` or reviewed successor on `phase2d/native-builder-corrections`.

## Owner report and objective

The owner reports that RC9 was installed successfully via USB, a real print ran and completed successfully, and requests a complete review of defects and missing original Creality functions. This is owner-observed evidence, not an instrumented RC9 acceptance pass. Do not assume the runtime is RC9 solely because the rootfs marker changed. RC9 cold reboot, factory reset and PhoenixSuit are not yet physically confirmed. The purpose is to establish an honest stable-release gap list and a practical remediation order, not to build RC10 or implement new features.

## Priority owner-reported regression — Wi-Fi upload does not auto-start printing

The owner reports that sending a print job over Wi-Fi transfers the file successfully and makes it visible in the printer file list, but it no longer starts automatically as it did before. Track under PRINT-002 and any related file/upload/routing rows. Treat as a P1 suspected regression; the owner confirms OrcaSlicer is the client. Exact OrcaSlicer version, print-host type/address/port, selected action (upload only versus upload and print), and wire contract remain to be established. Do not equate upload success with print-start success.

Prioritize root-cause analysis: identify actual slicer and selected action (upload only versus upload and print); inspect existing client/host logs or captured request fields if available, Moonraker logs and job history for the owner's failed attempt; trace stock vs RC9 upload/start handling, including multipart print=true where applicable, filename/root/path encoding, separate print-start requests, response fields/errors, nginx/proxy/vendor API routing, four-instance selection, selected printer readiness and queue/guard decisions. Distinguish dropped print intent from client configuration, wrong slot, failed start, or expected offline/busy rejection. Reproduce in a disposable mock/simulated environment only, preserving the original contract. Never make upload-only requests implicitly start printing, disable guards, or launch real prints. Record precise evidence, minimal proposed correction and targeted regression tests; an owner-approved real upload-and-print test after remediation is separate. If the slicer/action is unknown, ask the owner rather than assuming it.

## Step 1 — live read-only audit

Use the existing host workspace and authorized Sonic Pad at 192.168.178.70. Confirm idle state and identity, do not change anything on the device. If a print is running again, restrict checks to lightweight observation. Compare with exact RC9 private artifacts and manifests, not historical RC8:

- Verify active boot slot, version, rootfs/kernel identity as feasible without heavy reads during printing, current and previous targets, runtime-ready, trial/rejection/restart markers, trusted /rom manifest and managed upper/helper hashes, migration ledger and actual running executable/module paths; distinguish intact raw fallback slot from shared overlay.
- Verify native procd startup evidence, all four Moonraker ports, configured/unconfigured/offline printer identities, Klipper/MCU serial binding and compatibility status, builder/proxy health, original UI/backend/nginx and discovery/status/history GETs. Record observed version and freshness and compare release hashes. Check automatic Creality OTA guard, TLS configuration and local-only reporting without POST probes or contacting Creality/cloud.
- Read current boot and completed-print logs/history, correlate job start/end, communication errors, service PID/start changes, watchdogs, USB disconnects and thermal errors; check resource/storage headroom. Investigate prior unexplained slot-2 restart for recurrence, not fabricated root cause. Run modest read-only stability monitoring for 15 minutes (30-second intervals), distinguishing offline expected printers from failures. Record unavailable evidence explicitly.
- Check configurations/calibration/G-code/history preservation against prior available backups; do not treat normal print history growth as corruption. Do not publish personal data, credentials, raw proprietary files or private G-code.
- Review known implementation risks and exact skipped test/scan scope from Phase 3O. Distinguish source, packaged bytes and deployed state. Do not run physical actions merely to fill the matrix.

## Step 2 — full parity reconciliation

Read PHASE3L_AUDIT_REPORT.md, PHASE3O_RC9_CONSOLIDATION_REPORT.md, PHASE3O_RC9_ACCEPTANCE_AND_RECOVERY_GUIDE.md, PROJECT_STATE.md, RC8_ACCEPTANCE_CHECKLIST.md and the 113-row `artifacts/phase3l/feature-parity-matrix.csv` plus stock crosswalk. Keep every existing row ID and compare against official 1.0.6.54.20. Previous totals: 11 PASS, 82 PARTIAL, 3 FAIL, 14 UNTESTED, 1 UNSUPPORTED, 1 INTENTIONALLY_DISABLED, 1 N/A. These are historical matrix statuses, not current live scores. Produce a new RC9 matrix with evidence type (live read-only, owner report, offline, static, untested), reproducible test and priority. Do not upgrade rows based on UI presence alone or infer the completed print's launch method/pause/resume behavior.

Review across all categories: UI menus, touch keyboard, language, sleep/brightness/audio, network Wi-Fi/Ethernet/USB/storage, registration/delete/switching, printer presets and MCU generation/export/pass-to-board, four-instance routing and batch printing, calibration/probe/mesh/input shaper/PID, temperatures and safety, local and web printing, pause/resume/cancel, material runout/swap, file transfer/history, camera/timelapse, cloud/local diagnostics, OTA, recovery, factory reset, resources and hardware. Reconcile all 130 stock routes and associated API/native mapping with earlier audit (mapping is not behavioral coverage). Review security posture as well (legacy OS/Python/Qt exposure, network listeners, credentials, remote dependencies, TLS, firmware integrity, user data boundaries), without exploit attempts or configuration changes.

Explicit known boundaries:
- CAM-006/007/008 (AI/cloud dependency, SLR/gphoto hooks, LIDA hooks) remain failures until positive evidence; external cloud reporting intentionally disabled and not to be re-enabled.
- Power-loss recovery code is shipped disabled; M600/SWAP_RESUME implemented but physical material-break acceptance pending. Default safe state must remain.
- V3 SE/KE unsupported pending vendor-specific calibration/MCU support; laser disabled; exact small-flash capacity and board eligibility must be reconciled with Phase 3M.1, not treated as all printers compatible.
- Original UI/backend and builder were not exercised in RC9 isolated lab. Earlier physical successes are historical, not current RC9 passes.
- Full SWU installation and real print are owner-confirmed; independent live evidence is sought. Factory reset and clean stock-to-RC9/PhoenixSuit installation remain unproven, not required in this read-only audit.

## Step 3 — prioritized acceptance/remediation plan (documentation only)

Classify each item: confirmed defect, missing/disabled feature, unverified, or demonstrated working. Rank P0 safety/data loss, P1 core operation/recovery, P2 original secondary functionality, P3 cosmetic/optional. Include actual owner impact, evidence, minimal correction or acceptance test, dependencies and expected risk. Separate stable release blockers from expressly documented optional/unsupported scope; do not silently omit stock features. Prepare owner-assisted test sequence (non-destructive UI, reboot, Generate/Export, print workflows, peripheral tests; separately approved reset and PC recovery after verified backups). No induced thermal faults or unsupervised motion; use controlled safe tests and offline simulation for risky failure paths. Explain what hardware is unavailable. Use existing candidate as stable baseline unless evidence justifies a new build.

## Deliverables and stop boundary

Publish `revival/docs/PHASE3P_RC9_FINAL_FEATURE_AUDIT_REPORT.md`, `revival/artifacts/phase3p/feature-parity-matrix.csv`, sanitized live audit/stability evidence and prioritized gap list, revised stable acceptance checklist and PROJECT_STATE.md. Preserve historical reports and update owner confirmation. Commit and push on this branch; report exact head. No fixes, hotfixes, installs, firmware build, restart, reboot, reset, MCU flash, G-code, API POST, cloud access, print launch, user-data modifications or public release. Stop after audit and proposed remediation/testing plan for owner review.
