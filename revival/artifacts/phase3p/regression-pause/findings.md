# Phase 3P regression finding — OrcaSlicer M25 pause cannot be resumed from touchscreen

**Owner report:** an OrcaSlicer-inserted pause at an intermediate layer works,
but pressing Continue/Resume on the physical Sonic Pad touchscreen does not
continue. **Priority:** P1. **Status:** confirmed root cause for the inserted
pause path; MCU loss is a separate later event.

## Exact private G-code context (sanitized)

The private active file (SHA-256
`418440fe2094ff85700f9094f2993ddd69304f4a085742fc19bb82ee76809632`,
1,175,742 bytes) has at byte/file offset 444804:

```text
15691 ;_SET_FAN_SPEED_CHANGING_LAYER
15692 ;PAUSE_PRINT
15693 M25
15694
```

No `PAUSE`, `M600` or `M0` command was present in the file. The pause command
is **M25**. The job history and live position confirm the print stopped at
that offset (file_position 444804/1175742, 37.83%; print_duration frozen at
444.24 s). No raw G-code is published.

## Root cause (confirmed)

In upstream/stock and RC9 Klipper `virtual_sdcard.py`, `cmd_M25` calls only
`self.do_pause()`. It stops `virtual_sdcard.work_timer` but does **not** set
`pause_resume.is_paused` or `sd_paused`, and does not save `PAUSE_STATE`.
The original touchscreen Resume handler calls `printerPrintResume()`, whose
websocket action is `printer.print.resume`; the RC9 proxy/Moonraker path
results in the standard Moonraker pause_resume resume endpoint, which asks
Klipper to execute `RESUME`.

`pause_resume.cmd_RESUME` begins:

```python
if not self.is_paused:
    gcmd.respond_info("Print is not paused, resume aborted")
    return
```

Because M25 left `is_paused` false, Klipper aborts the standard Resume, while
Moonraker's HTTP resume request still returns a successful-looking response.
M24 (`virtual_sdcard.do_resume`) resumes the file directly and bypasses this
state mismatch.

The isolated real-module lab (pinned RC9 Klipper + Moonraker, stock ARM64
host-MCU simulator, loopback-only chroot) confirms:

| Step | print_stats | pause_resume.is_paused | virtual_sdcard | result |
|---|---|---|---|---|
| after M25 | `paused` | `false` | inactive, 484/1684 | pause happened |
| standard Moonraker `/printer/print/resume` | stayed `paused` | `false` | unchanged | HTTP 200 `{"result":"ok"}`; Klipper logged **“Print is not paused, resume aborted”** |
| `/printer/gcode/script?script=M24` | `complete` | `false` | advanced to 1684/1684 | print continued |

The earlier live manual pause/resume (job 000007, 12:28:23Z / 12:29:20Z) used
the standard PAUSE/RESUME pair and worked on the RC8 fallback runtime. That is
not the M25 path.

## Timeline of the active job

* `2026-12-31T18:12:46Z` — history job 000009 started on RC8 fallback runtime
  (OrcaSlicer 2.5.4 metadata); the 18:12Z upload preceded it.
* Offset 444804 / print_duration 444.24 s — `M25` reached; job paused.
* `~18:54:03Z` — CH341 USB MCU disconnected at kernel uptime 24003.2 s.
* `18:54:27Z` — Klipper entered shutdown (`Lost communication with MCU
  'mcu'`); job history ended `klippy_shutdown`; print_stats remains `paused`.
* Audit time (`2027-01-01T05:xxZ`) — MCU still absent, heaters target 0,
  job still paused at 37.83%.

No `print_pause` event was emitted for job 000009 in
`print-events-slot2.jsonl`; only print_start and invoke_shutdown. The exact
touchscreen tap time is not recorded by nginx/access logs (the UI uses a
websocket action). If Resume was attempted only after the MCU disconnected,
the shutdown independently explains failure; if it was attempted while the
job was still merely controller-paused, the M25/pause_resume mismatch is the
confirmed software cause. The owner's report is consistent with the latter;
the exact click time remains owner context.

## Minimal proposed correction (not applied)

* Make `M25` enter the same pause_resume state as `PAUSE` (set `is_paused`,
  capture/restore position/gcode state, ensure `sd_paused` is consistent) or
  add a compatibility layer that dispatches the touchscreen Resume to the
  correct `M24`-style continuation only for a verified `virtual_sdcard`-paused
  job. Do not simply bypass thermal, endstop or safety checks.
* Make Moonraker/Klipper report an error to the UI when RESUME aborts; do not
  present HTTP 200 as a successful resume.
* Preserve standard PAUSE/RESUME, M600/SWAP_RESUME, runout, cancel and repeat
  resume semantics. Add lab tests for M25, M24, PAUSE, M600, custom macros,
  file position, once-only continuation, repeat resume and post-shutdown
  refusal.
* The MCU USB physical loss and the 18:54Z shutdown require separate hardware
  reconnection and owner-approved recovery; no live Resume/cancel/reconnect was
  attempted.

## Evidence

* `pause-resume-lab.json` / `pause-resume-lab.log` (this directory)
* `revival/tools/phase3p_pause_resume_lab.py`
* live audit and matrix rows PRINT-003, PRINT-021, PRINT-015, PRINT-022
