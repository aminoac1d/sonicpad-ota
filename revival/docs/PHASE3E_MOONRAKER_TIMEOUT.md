# Phase 3E — isolated slot-2 Moonraker timeout investigation

**Scope:** offline analysis of the preserved RC2 two-hour lab run and host
evidence. No device or printer was accessed. The single timeout is retained,
not hidden or reclassified as a clean sample.

## 1. Event under investigation

The RC2 2-hour run (`2026-12-22T04:51:14Z`–`06:51:15Z`, 240 samples at 30 s)
reported **239/240 clean samples**. At sample **239**, `2026-12-22T06:50:15Z`,
slot 2 (port 7126) returned `ok:false`, error `timed out`, incrementing
`api_errors` to 1. The next sample at `06:50:45Z` was healthy and every child
process was alive throughout. No process exited or restarted during the run.

The lab client's `http_json()` timeout is **3.0 seconds**
(`revival/tools/phase3d_lab.py`), and it makes four slot requests sequentially
per sample. The slot-2 request therefore missed its own 3.0 s deadline; it was
not an HTTP error, a crash, a version mismatch, or a failed Klipper state.

Raw evidence: [moonraker-timeout-analysis.json](../artifacts/phase3e/moonraker-timeout-analysis.json)
and [moonraker-timeout-host-events.json](../artifacts/phase3e/moonraker-timeout-host-events.json).

## 2. What the preserved evidence shows

- **Only one API error in the run:** exactly one slot result failed, at
  sample 239. At that same sample, slots 1, 3 and 4 succeeded, and all four
  WebSocket probes (`/websocket` handshakes) succeeded.
- **All processes stayed alive:** `klippy_slot2` and `moon_slot2` were alive
  before, during and after the event; all four Moonraker instances kept the
  expected version and ready state on the surrounding samples. There was no
  restart, no CPU/RSS discontinuity that suggests a leak/OOM in slot 2, and
  the next sample was clean.
- **Host/guest memory pressure brackets the event:** the WSL2 guest journal
  records memory-pressure notifications in 05:10–05:13Z, 06:45–06:46Z,
  06:48Z, 06:50Z and 06:51Z. Order-7 page-allocation failures occurred at
  `06:46:22Z` and again at `06:51:18Z`; there was **no OOM kill in the run
  window**. A global OOM kill did occur later the same day at 12:04:15Z,
  outside the run, showing the same 8 GB guest was memory-constrained.
- **Concurrent host storage activity:** Windows recorded Volsnap id 36
  (shadow-copy abort due to storage limit) and NTFS surprise removal of the
  EVO500 shadow-copy volume at `06:46:51Z`, inside the broader stall window.
  This follows the first page-allocation failure and is not established as
  the trigger; the same Volsnap event recurs on other days.
- **The failure mode is a brief scheduling starvation window:** with one
  sequential 3 s client timeout, a pause that delays the slot-2 request just
  past 3 s while adjacent requests succeed after recovery is the simplest fit
  to the available evidence. A simultaneous Moonraker-internal stall cannot
  be completely excluded because preserved per-process logs for that exact
  two-hour run were not available in the current copy.

## 3. Conclusion

**Best-supported classification:** a host/guest scheduling stall under WSL2
memory pressure caused one client-side 3-second timeout; it is **not proven to
be a Moonraker defect**. The service stayed alive, the next sample recovered,
and all four WebSockets worked at the event sample. Confidence is **medium**
for the host-pressure attribution (strong temporal correlation, no complete
per-request timing trace), **high** for "no persistent Moonraker failure or
crash".

## 4. RC3 action

- **No production Moonraker change is justified by this event.** Do not
  disable, restart, or auto-rollback a healthy release because of one 3 s
  client timeout.
- **Keep the raw timeout visible** in the stability result; do not rewrite it
  as success. A future harness may record a separately labelled read-only
  retry (`timeout_then_immediate_retry`) for classification, but the original
  timeout must remain in the raw sample and summary.
- **Run the RC3 validation on a quiet host** with memory-pressure checks,
  per-request elapsed times, and (if practical) a lower default load on the
  same WSL2 guest. Add host journal/page-allocation and OOM checks to the
  acceptance evidence so a future timeout can be attributed rather than
  guessed.
- **Physical acceptance is unaffected:** on-device Moonraker/Klipper health
  checks in `health_supervisor.py` are independent of this lab client; this
  investigation does not prove anything about hardware power/thermal or long
  duration on the actual printer.
