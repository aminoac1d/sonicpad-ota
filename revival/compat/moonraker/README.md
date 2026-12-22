# Creality Moonraker compatibility overlay

`moonraker/components/timelapse.py` is the timelapse component shipped in the
official SonicPad 1.0.6.54.20 Moonraker tree. The C3 Klipper/Moonraker runtime
archive omits this Creality component even though the stock `moonraker.conf`
still enables `[timelapse]` and the original UI exposes timelapse controls.

The file is staged into the versioned runtime release so the stock config can
load the component. It is third-party GPLv3 code and retains its original
copyright/header. It was verified to load under Moonraker
`v0.11.0+985c1d0` with the stock `[timelapse]` configuration and the preserved
`/mnt/UDISK/.crealityprint/video` and `/snapshot` paths.

Source: official SonicPad 1.0.6.54.20 rootfs,
`/usr/share/moonraker/moonraker/components/timelapse.py`.

SHA-256: `eb1f833c44a7214c6827b99007eecd07186367014f19b1c5f91d0d14f661b34e`
