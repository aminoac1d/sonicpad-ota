# RC8 acceptance checklist — draft gates (not approval)

All unchecked until linked to exact evidence. Phase 3L does not build RC8 or perform physical operations.

## A. Audit and engineering
- [ ] Stock feature inventory complete with UI/API/native reverse crosswalk, coverage counts, every unsupported/disabled behavior explicitly documented.
- [ ] Review each P0/P1 blocker with owner; no unresolved safety, recovery, core boot or printing regressions.
- [ ] Investigate and disposition every P2/P3 and stock feature gap; record any scope exceptions explicitly with owner.
- [ ] Confirm latest repaired RC7 source and live signatures, incorporate all fixes including 9020557, 7f9d22f, 448ff928 or verified successors into a reproducible candidate.
- [ ] Approved remediation and full offline regression suite with real component tests, negative paths, direct init execution and realistic overlay/rollback rehearsal. Recreate missing test fixtures; document exclusions.
- [ ] Original UI preserved; complete stock feature matrix revalidated, including onboarding, firmware tools, multi-printer, printing, calibration, cameras, data, system and recovery.

## B. Package and offline acceptance (future approval)
- [ ] Versioned release manifest, pinned runtime/source/MCU toolchains, all audited hotfixes, clean seed and full managed overlay hashes; no private data.
- [ ] Produce full USB SWU + matching config.ini, conditional minimal SWU, PC/FEL PhoenixSuit IMAGEWTY IMG (both rootfs slots); verify SHA-256, stock validation, config manifest roundtrip, immutable payloads, env CRC, V checksums, partition capacity, payload identity.
- [ ] Rehearse installations on disposable copies for stock clean state, prior RC6/RC7, stale/shared overlay, failed activation, interrupted migration, actual native init invocation and runtime fallback. Prove no other user files altered.
- [ ] State exact slot effects, no automatic A/B fallback, IMG overwrites both slots; preserve stock recovery and encrypted backups. Do not reinstall defective historical RC7 package.

## C. Physical gates (separate owner approval per destructive operation)
- [ ] Verify device idle/all slots known, current data backup needed and verified, recovery resources and FEL entry, exact approved artifact/USB identity/hash. No blind flashing.
- [ ] One USB install, cold boot all services, correct runtime trial commit, no manual starts, accurate offline/online state, no overlay conflicts, positive/negative API and original UI workflows.
- [ ] Owner-operated supervised printer tests as needed: actual MCU firmware identity, safety checks, temperature/motion/calibration and test print, no automatic printer reflashing; test fresh registration and disconnect/reconnect.
- [ ] Physical multi-MCU routing and actual batch operations only with appropriate hardware and separate permission; otherwise explicit limitation.
- [ ] Camera, sensor, cloud and other hardware-dependent features tested on supported equipment, or clearly documented as untested with owner disposition.
- [ ] Separately approved factory reset/reseed/OTA persistence and data expectations; separately approved PC/FEL burn and recovery test. Preserve backups before destructive operations. Stop on unexpected hardware/flash failure.
- [ ] Stable soak and owner acceptance with evidence; independent stock-to-RC8 USB path remains unverified until demonstrated from actual stock rather than a legacy/revival device.

## D. Release
- [ ] Reconcile final proofs with exact artifact hashes, publish compatibility and restrictions honestly. No public release or merge without owner approval; keep raw vendor-containing artifacts private pending distribution/licensing review.
