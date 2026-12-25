# Sonic Pad — Future development roadmap

Recorded 2026-12-25 at the owner's request. This is an ideas backlog, not authorization to implement. Release names below are provisional. Finish and physically validate the consolidated RC6 USB SWU and PC/FEL recovery IMG before starting new features. Preserve original Creality UI and supported functionality, independent updates, and verified recovery. Keep official Creality online OTA isolation while retaining manual USB updates and FEL recovery.

## Proposed milestones

| Milestone | Scope |
|---|---|
| RC6 | Stable consolidated firmware, USB SWU and standalone PC recovery IMG |
| V2.0 | Independent Update Center |
| V2.1 | Plugin Manager |
| V2.2 | Original UI enhancements |
| V2.3 | Additional printers, boards and features |
| V3.0 | Linux platform modernization feasibility |

## Update Center
- Show installed and available system, Klipper, Moonraker, Python and MCU builder versions.
- Independent component updates without full SWU where compatible; version pinning, dependency checks, authenticated manifests, staging, health gates and rollback.
- Update history, backup and recovery management; never automatically flash printer MCUs.
- Preserve original offline USB update and PC recovery paths.

## Original UI
- Improve layout, colors, icons, responsiveness and navigation.
- Arabic localization with RTL support, new dark mode, richer dashboard, customizable shortcuts and additional pages.
- Preserve original UI workflows; investigate optional alternative touchscreen UI (e.g. KlipperScreen) without replacing the stable default.

## Plugins and integrations
- Plugin Manager: install, enable, disable, update and remove compatible extensions with dependency/resource checks.
- KAMP adaptive meshing/purging; Spoolman filament inventory; timelapse; Obico print monitoring; MQTT/Home Assistant; print statistics and consumption; Backup Manager.
- Evaluate actual upstream compatibility, resource requirements, privacy, licensing and network dependencies before integration. No promise of universal compatibility or free hosted services.

## Printers and MCU support
- Extend verified printer/board database, import printer configs, support additional MCU targets and version-matched firmware generation/export from original UI.
- Preserve four-printer operation and fail closed for unknown board revisions or unsupported targets.
- Track unresolved BootGuide targets and small-flash limitations; require board-specific evidence rather than arbitrary feature removal.

## Platform modernization
- Investigate newer Linux kernel, RAM/CPU optimization, Wi-Fi/USB reliability, additional cameras, integrated terminal, additional applications/services.
- Explore optional Debian migration while retaining display/touch, hardware drivers, vendor UI and recovery compatibility. Feasibility study and minimal real-device proof before implementation; do not assume vendor binaries work on a new OS.

## Engineering policy
- Freeze and retain the validated RC6 baseline and recovery assets; develop on separate branches.
- Prioritize practical benefits and measurable physical acceptance; distinguish simulated, offline and hardware evidence.
- Keep owner calibration and personal data out of distributable images.
- No new feature implementation, device writes or public release authorized by this document. Review priorities with owner after RC6 acceptance.
