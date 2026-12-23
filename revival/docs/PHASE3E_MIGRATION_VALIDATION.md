# Phase 3E — real legacy configuration and database migration validation

**Scope:** offline validation on **disposable copies** of the preserved real
device data. The original encrypted vault and the decrypted working copies
under `/root/phase3e-migration` were never modified. No physical device or
printer was touched. The committed evidence contains only aggregate section
names, counts, booleans and hashes — no raw configuration values, serials or
credentials.

Evidence: [legacy-migration-real.json](../artifacts/phase3e/legacy-migration-real.json)
and reproducer: [phase3e_real_migration_test.py](../tools/phase3e_real_migration_test.py).

## 1. Real preserved inputs

- Decrypted `UDISK-live.tar` SHA-256 `a24d0806…2c271` and `overlay-live.tar`
  SHA-256 `f9468bf2…1d4` match the private Phase 1 backup manifest.
- Four real printer configuration directories are present:
  - slot 1: `moonraker.conf`, `printer.cfg`, `printer.cfg.bak`,
    `timelapse.cfg`, `cx_printer.cfg`, `cx_gmcro.cfg`, `.moonraker.conf.bkp`;
  - slots 2–4: `moonraker.conf`, `.moonraker.conf.bkp`, `moonraker_bak.conf`.
- **No real LMDB database exists** in the preserved UDISK tar, overlay tar or
  full p12 image: there is no `.moonraker_database*` directory and no
  `data.mdb`. The LMDB→SQLite helper has **NOT_APPLICABLE** real input; the
  earlier synthetic vendor-Python/lmdb regression remains valid coverage for
  that code path and is not presented as real-data proof.
- The preserved real Moonraker database is already SQLite:
  `/root/printer_data/database/moonraker-sql.db` (69,632 bytes, overlay),
  `PRAGMA integrity_check = ok`, `user_version = 0`, tables
  `[authorized_users, job_history, job_totals, namespace_store, table_registry]`.
  Counts: `namespace_store=18`, `table_registry=4`, `authorized_users=1`,
  `job_history=0`, `job_totals=6`.
- Slot 1's real `moonraker.conf` is a user-customised configuration. Its
  `.crealityprint/moonraker_conf_record1.txt` is absent and its hash differs
  from the stock default, so the RC2-patched stock init's
  `if md5 == stock-default` guard keeps it and does not replace it with the
  template. This is the intended preservation behaviour.

## 2. Migration defects found and fixed

### 2.1 `moonraker_config.py` removed too much

The RC2 helper disabled every section starting with `update_manager `, which
also commented out the real user's valid built-in subsections
`[update_manager moonraker]` and `[update_manager klipper]`. Its docstring
promised only to remove `[update_manager client ...]` web-client sections.

**RC3 fix:** only `[update_manager client ...]` sections are disabled. Built-in
updater settings and every other section/key remain. A regression test was
added in `test_phase3d_config.py`.

### 2.2 The real stock SQLite database was not carried into the RC3 slot

RC2 only converted `/mnt/UDISK/.moonraker_database*` LMDB folders. The real
device snapshot had no LMDB; its history/auth database is the existing SQLite
file under `/root/printer_data/database`. With RC3 running each slot with
`-d /mnt/UDISK/.sonicpad_moonraker/slotN`, that real data would otherwise be
left behind.

**RC3 fix:** `legacy_moonraker_migration.py` now, only when no LMDB source
exists for a slot, checks known legacy SQLite locations for that slot
(`<udisk>/printer_dataN/database/moonraker-sql.db` first, then
`/root/printer_dataN/database/moonraker-sql.db`). It copies the database and
any WAL sidecars into a private temp directory, checks `PRAGMA integrity_check`,
uses SQLite's `backup()` API into an atomic target, verifies integrity/counts
and the unchanged source hash, installs into
`slotN/database/moonraker-sql.db` only when the target is absent, writes a
marker, and is idempotent. The original stock database is never modified.
`find_legacy_sqlite` does not look at the RC3 target directory itself.

## 3. Disposable validation result — PASS

The production helpers were run with **vendor Python 3.7 inside the disposable
RC2 chroot** against copies under `/tmp/phase3e-migration-test/` (host path
`/root/phase3d-build/test-boot/tmp/phase3e-migration-test/`).

| Check | Result |
|---|---|
| decrypted archive plaintext hashes vs private manifest | **match** |
| config migration helper | rc 0, `ok:true` |
| slot 1 config | **migrated**; only `update_manager client fluidd` and `update_manager client mainsail` disabled; no other section/key changes |
| `[update_manager moonraker]` / `[update_manager klipper]` | **preserved** with their settings |
| slot 1 `.pre-rc2.bak` | exists; byte-identical to copied original |
| slots 2–4 | **unchanged**, no backup needed |
| second config migration run | all `unchanged`; file hashes unchanged (idempotent) |
| real SQLite migration | slot 1 **migrated** from `printer_data/database/moonraker-sql.db` |
| target SQLite integrity | **ok** |
| target counts | match source: `authorized_users=1`, `namespace_store=18`, `table_registry=4`, `job_history=0`, `job_totals=6` |
| source SQLite hash after migration | **unchanged** |
| second SQLite migration run | slot 1 `already-migrated`; target hash unchanged (idempotent) |
| real LMDB migration | **NOT_APPLICABLE** — no real LMDB exists; synthetic Phase 3D regression remains supporting coverage |
| slot 2–4 databases | absent, as in the real input; no empty SQLite files invented |

All 11 aggregate checks in the evidence JSON are true; `result: PASS`.

## 4. Reproduce

```sh
# Inputs are already-decrypted copies made for this validation (never commit them):
#   /root/phase3e-migration/udisk
#   /root/phase3e-migration/overlay
#   /root/phase3e-migration/tar/{UDISK-live.tar,overlay-live.tar}
wsl.exe python3 revival/tools/phase3e_real_migration_test.py
# writes revival/artifacts/phase3e/legacy-migration-real.json and prints only
# aggregate checks; disposable work tree is under the RC2 chroot tmp only.
```

The script verifies decrypted archive hashes against the private backup
manifest values, copies the real configs and overlay SQLite to a fresh
disposable chroot work tree, runs both production helpers twice under vendor
Python 3.7, and compares parse/backup/count/integrity results without printing
any configuration values.
