# Phase 3P regression finding — OrcaSlicer Wi-Fi upload does not auto-start

**Owner report:** sending a job over Wi-Fi transfers the file and it appears in
the printer file list, but printing no longer starts automatically. The owner
identifies OrcaSlicer. **Priority:** P1. **Status:** confirmed wrong-slot/default
port path causing upload success without start; exact owner action and client
host/port remain to be confirmed.

## Evidence (live read-only, sanitized)

* The configured printer is **slot 2** (`moonraker_port=7126`, `Ender-3 S1 Plus`).
  Slot 1 (`7125`) is unconfigured and its Klipper is disconnected.
* OrcaSlicer/2.5.4 HTTP traffic appears in the **port-80 nginx** access log
  (`fluidd-access.log`): `GET /api/version` (200), `POST /api/files/local`
  (201), and repeated `GET /server/files/directory?path=gcodes` (200).
* Stock and RC9 nginx port 80 both map
  `location ~ ^/(printer|api|access|machine|server)/` to
  `http://apiserver$request_uri`, where `upstream apiserver` is
  `127.0.0.1:7125` — **slot 1**, not the configured slot 2.
* Three OrcaSlicer uploads at `2026-12-31T14:37:42Z`, `14:39:22Z` and
  `14:44:12Z` returned HTTP 201 and created files, but Moonraker logged no
  `Requesting Job Start` for them. The slot-2 metadata worker later parsed the
  new shared files. A local UI/touchscreen-originated start followed at
  `15:28:47Z` (caller not conclusively proven); it completed at `17:37:28Z`
  (history job 000008), on the RC8 fallback runtime. This is **not** evidence
  of OrcaSlicer auto-start.
* A later `18:12:42Z` upload was followed by a slot-2 job start at
  `18:12:46Z` (history job 000009; its launch caller is not proven). Exact
  client configuration/action for this later attempt differs or another path
  was used; it does not erase the three earlier no-start uploads.
* All four Moonraker instances map `gcodes` to the same
  `/mnt/UDISK/.crealityprint/upload`. A file uploaded through slot 1 is visible
  in slot 2's list, which masks the wrong-slot start failure.

## Contract trace

| Step | Stock | RC9 rootfs / RC8 runtime | Result |
|---|---|---|---|
| Slicer upload | OrcaSlicer `/api/files/local` / `/server/files/upload` | nginx port 80 -> `apiserver` 7125 (slot 1) | upload succeeds |
| File visibility | shared gcodes root | shared `/mnt/UDISK/.crealityprint/upload` | appears in slot-2 list |
| Start-print intent | multipart `print=true` or separate start | if delivered to slot 1: `_handle_operation_check` returns `can_start=true` because slot-1 Klipper is disconnected; `kapis.start_print` raises; Moonraker `_finish_gcode_upload` catches the error and returns 201 with `print_started=false` | no job on slot 2; no client-visible failure |
| Busy case | if slot is printing/paused, `can_start=false`; upload still returns 201 and no start unless `queue_gcode_uploads` is true (it is false) | same upstream Moonraker behavior | expected guard can look identical to the owner |

Relevant code (pinned RC9 release):

* `moonraker/components/file_manager/file_manager.py` `_parse_upload_args`
  (`start_print = upload_args.get('print', "false") == "true"`),
  `_handle_operation_check`, `_finish_gcode_upload` (catches `server.error`
  from `start_print` and still returns a successful upload).
* `moonraker/components/application.py` FileUploadHandler parses `root`,
  `print`, `path` and `checksum` from multipart form fields; it does not map a
  query-string `print` flag.
* Live `/etc/nginx/nginx.conf`: `upstream apiserver = 127.0.0.1:7125`, port-80
  `/api|/server` location; stock nginx has the same upstream mapping.

## Minimal proposed correction (not applied)

1. Route OrcaSlicer/OctoPrint and Moonraker API traffic to the selected
   printer slot, or require the client to use the slot's port (7126 for slot 2)
   and show the target slot in the UI/client profile. Never make upload-only
   implicitly start.
2. Make `print_started=false`/start errors explicit to the client instead of
   returning an indistinguishable HTTP 201; include the effective slot in the
   response/UI and log.
3. Add per-slot attribution for shared uploads (FILES-008) and regression tests
   for: upload-only (must not start), upload+print on the selected slot,
   wrong-slot guard, busy/paused refusal, and start failure error propagation.
4. Preserve the busy guard; the paused/shutdown slot 2 must not be forced to
   start. Owner-assisted test requires an idle printer and backup.

## Reproduction

Read-only checks:

```text
grep -n "upstream apiserver" /etc/nginx/nginx.conf
grep -n "location ~" /etc/nginx/nginx.conf
grep "OrcaSlicer" /var/log/nginx/fluidd-access.log
grep "Requesting Job Start" /mnt/UDISK/printer_logs2/moonraker.log
```

For the isolated contract test, a disposable Moonraker instance with one
configured slot and a mock Klipper backend should assert upload-only returns
`print_started=false` and no start, upload+print starts exactly once, a
wrong-slot request reports the effective slot, and a failed start is not
reported as success. Do not POST to the live device.

## Owner clarification still needed

Exact OrcaSlicer host type/address/port, whether the failing attempts used
**Upload** or **Upload and Print** (or the OctoPrint "Print after upload"
option), and whether the `18:12Z` job was started from OrcaSlicer or the
touchscreen. The plan requires asking rather than assuming; these details are
not recorded in server logs.
