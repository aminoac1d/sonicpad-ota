# Legacy MCU firmware quarantine

The official 1.0.6.54.20 rootfs contained prebuilt MCU firmware under
`printer_config/firmware`. Those images were built from older Klipper
versions (mostly v0.10.x, one Prusa lineage and newer vendor relabels)
and were not regenerated or compatibility-validated against the
Revival Klipper v0.14.0 host.

RC2 moves the directory here with its SHA-256 manifest so the stock
BootGuide model list cannot accidentally distribute or line-flash an
incompatible binary. The originals are retained unchanged. Printer
model selection and config installation still use the stock config
files at their original paths; firmware generation uses the local
v0.14.0 MCU builder (Generate/Export in the original UI).

This is reversible: moving `firmware` back to
`printer_config/firmware` restores the stock behaviour, but those
binaries must not be presented as v0.14.0 output.
