# Phase 3P regression finding — Sprite Extruder selection does not persist

**Owner report:** choosing the Sprite extruder type in the original UI does not
register/save. **Priority:** P1. **Status:** confirmed static stock/RC9 contract
gap; no live UI interaction or extruder/config write was performed.

## Exact stock UI path

The original Fluidd-Pad bundle contains the `extrusion-config-page` component
in `fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js`. Its model selector has three
values: `diy`, `sprite` (“Sprite Extruder”), and `mk8` (localized MK8).

`selectChange` for `sprite` sets only local component data:

* `rotation_distance = 7.5`
* `gear_ratio = {Molecule: 1, Denominator: 1}`
* `onChange.rotation_distance = true` and `onChange.gear_ratio = true`

The save button calls `saveExtrusionConfig`, which:

1. POSTs `/settings/machine_info/` with `method=set_press_advance` and
   `params.rotation_distance = this.rotationDistanceValue`. That value comes
   from the initial `get_press_advance` response and is **not updated by
   `selectChange`**; the selected 7.5 remains in the separate
   `this.rotation_distance` data property.
2. After the POST resolves, emits the original websocket actions
   `printer.set_extruder_rotation_distance` and
   `printer.set_extruder_gear_ratio` via `setRotationDistance` /
   `setReductionRatio`.
3. Then sends `SAVE_CONFIG`.

The original stock Klipper `pause_resume.py` registers four custom webhook
endpoints used by this UI: `extruder_rotation_distance`,
`extruder_gear_ratio`, `set_extruder_rotation_distance` and
`set_extruder_gear_ratio`; its handlers run `SET_ROTATION_DISTANCE` /
`SET_GEAR_RATIO` and restart Klipper. The stock vendor backend
`settings/models.cpython-37.so` also contains `set_press_advance` /
`get_press_advance` strings.

## RC9 contract gap

The pinned RC9 Klipper `klippy/extras/pause_resume.py` registers only
`pause_resume/cancel`, `pause_resume/pause` and `pause_resume/resume`; it has
no `extruder_*`/`set_extruder_*` endpoints. No
`SET_ROTATION_DISTANCE`/`SET_GEAR_RATIO` strings were found in the RC9 Klipper
tree, and no compatibility shim in the audited RC9 source/overlay references
the stock extruder endpoint identifiers.

Therefore the Sprite save path's effective calls cannot reach a handler on
RC9. The backend `set_press_advance` POST also carries the stale pre-selection
rotation distance. The local selector can change visually, but the intended
rotation-distance/gear-ratio change and `SAVE_CONFIG` persistence/readback do
not occur. This is not a wrong-slot overwrite; it is a missing handler/contract
and a stale-value data-flow bug. The owner's exact touchscreen slot/screen was
not directly observed; the stock component and request contract are
unambiguous.

## Minimal proposed correction (not applied)

* Restore a compatibility implementation of the stock Klipper extruder
  endpoints (or map the original UI's `printer.set_extruder_*` actions to
  supported Klipper configuration operations) with a restart/readback path.
* Fix `saveExtrusionConfig` to submit the selected `this.rotation_distance`
  rather than the stale `this.rotationDistanceValue`; keep pressure advance,
  smooth time and temperature limits as separate validated fields.
* Persist and read back `rotation_distance` and `gear_ratio` per selected
  printer/slot, with the original `diy`/`sprite`/`mk8` options and safeguards
  against accidental calibration changes.
* Add disposable tests: stock request shapes, all three options, selected-slot
  isolation, SAVE_CONFIG/readback, reopen/reboot persistence and clear error
  propagation. Do not modify live `printer.cfg`, calibration, extruder type,
  heating or motion.

## Evidence files

* stock `usr/share/fluidd-pad/js/chunk-f2fa7d7e.5c8b7145.js`
* stock `usr/share/fluidd-pad/js/app.45351586.js` (`printerPrint*`, store actions)
* stock `usr/share/klipper/klippy/extras/pause_resume.py`
* RC9 pinned `klipper/klippy/extras/pause_resume.py`
* stock `CrealityPrint/settings/models.cpython-37.so` strings (opaque Cython;
  only symbol strings inspected)
