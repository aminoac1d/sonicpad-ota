# Phase 2C native ARM64 builder experiment (prepared, not executed)

This directory holds the device-side and host-side preparation for the first
reversible native ARM64 experiment on the real SonicPad. **No script here has
been run against the device in Phase 2C.** The experiment is intended for a
separate approved physical phase.

Safety properties of the device-side runner:

- creates a fresh owned root only under `/mnt/UDISK/c6-native-builder-<token>`;
- refuses an existing root, symlink `/mnt/UDISK`/root, or uncleaned marker;
- records an ownership marker (`OWNER.json`, magic + token + PID + start);
- uses only the installed builder package/source, vendor ARM/AVR toolchains and
  the private Python 3.12 runtime;
- treats `/mnt/UDISK/c6-native-builder-<token>/export/` as the simulated test
  export directory (no real USB path);
- validates the built ELF and requires manifest/export SHA-256 equality;
- monitors thermal, memory, disk, load, CPU and stock-service continuity;
- performs no MCU connection, flashing, printer command, service restart,
  network request or persistent installation; and
- removes only its own marker-checked root unless `--keep` was explicitly used.

Host-side use (after separate approval) is described in
`revival/docs/NATIVE_BUILDER_TEST_PLAN.md`.
