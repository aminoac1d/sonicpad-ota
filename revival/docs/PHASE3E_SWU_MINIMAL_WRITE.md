# Phase 3E — bootloader-preserving minimal-write SWU evaluation

**Scope:** offline static analysis and stock-tool descriptor validation only.
No SonicPad, USB drive, bootloader, or printer was written to. This is an
evaluation and a candidate variant, not a claim of physical boot validation.

## 1. What the stock SWU actually writes

The official 1.0.6.54.20 `sw-description` defines two mutually selected
branches, `now_A_next_B` and `now_B_next_A`. Each branch:

- writes `kernel` directly to `/dev/by-name/bootA|bootB`;
- writes `rootfs` directly to `/dev/by-name/rootfsA|rootfsB`;
- writes `uboot` through the vendor `awuboot` handler (`type = "awuboot"`);
- sets `boot_partition`, `root_partition`, `systemAB_next`, `swu_version`,
  `build_type = release`, and `swu_next = reboot` through the descriptor's
  `bootenv` section.

The vendor scripts `/sbin/swupdate_cmd_ab.sh` and `/sbin/swupdate_cmd.sh`
choose the branch from the current `boot_partition` (`bootA` →
`-e stable,now_A_next_B`; `bootB` → `-e stable,now_B_next_A`) and reboot only
when `swu_next = reboot`. The `bootenv` image write is not part of the
`awuboot` entry: it is a separate descriptor property processed by the
swupdate core. The upstream `uboot` payload is exactly the official 54.20
U-Boot image (SHA-256 `75cafea0…4b8e`); RC2 never changed it.

## 2. Minimal-write candidate

`phase3_swu.py --no-uboot` derives a descriptor from the official one by
removing **only** the two `filename = "uboot"; type = "awuboot";` image
entries. It does not remove or change:

- `kernel` or `rootfs` files, devices, or `installed-directly`;
- either branch's six `bootenv` entries;
- the top-level `swu_*` cleanup entries;
- the official kernel payload or the rootfs payload.

The resulting SWU contains `sw-description`, `kernel`, `rootfs`, and
`cpio_item_md5`; it has no `uboot` member and `cpio_item_md5` covers only the
included files. `config.ini` is generated and round-tripped with the stock
Creality `plugins.secret.Encrypt` implementation, bound to the new SWU's MD5
and version.

## 3. Offline stock-tool validation

Evaluation artifact: [swu-minimal-eval.json](../artifacts/phase3e/swu-minimal-eval.json)
(reproducer: `revival/tools/phase3e_swu_eval.py`). The evaluation used the
preserved RC2 rootfs as a disposable stand-in; the final RC3 build produces
the delivery candidate.

| Check | Result |
|---|---|
| `awuboot` entries removed | **2 / 2** |
| `awuboot` still present in descriptor | **no** |
| kernel/rootfs devices + both bootenv branches retained | **yes** (structural assertions) |
| kernel SHA-256 | `f2c44754…54f9` (official, unchanged) |
| stock `swupdate v2019.11.0 --check` | **rc=0, successfully checked** |
| files seen by stock check | `sw-description`, `kernel`, `rootfs`, `cpio_item_md5` — **no `uboot`** |
| version parsed by stock check | `1.0.6.54.23` |
| `config.ini` round-trip via stock plugin | **match** |

The check proves CPIO integrity and descriptor acceptance by the installed
vendor `swupdate`; it does not exercise writes, env commit, or boot.

## 4. Safety analysis

- **Reduced write surface:** removing the 1,015,808-byte U-Boot image eliminates
  the `awuboot` write and its interruption window. The remaining write targets
  are the inactive slot's `boot` and `rootfs` partitions, exactly as in the
  vendor descriptor.
- **When it is appropriate:** install only from the known-good official 54.20
  stock slot (B), which already carries official U-Boot 54.20 and its working
  environment. The RC3 kernel is the unchanged official 54.20 kernel, so
  preserving U-Boot 54.20 does not create a kernel/U-Boot version mismatch.
- **What still must be true (and is only physically provable):** vendor
  `swupdate` must apply the branch `bootenv` entries without an `awuboot`
  image present, and the device must boot the inactive slot with the committed
  `boot_partition`/`root_partition`. The stock descriptor leaves those entries
  in place, and the vendor check parses the descriptor; physical acceptance
  must verify the env after installation before relying on the slot switch.
- **Rollback remains unchanged:** this does not add automatic fallback. It
  still relies on the preserved official stock slot and FEL/UART recovery.
- **Do not use from an unknown bootloader state:** if the existing U-Boot is
  not the verified working one, use the full vendor-descriptor SWU instead so
  the official `awuboot` image is written.

## 5. Verdict and RC3 build policy

**CONDITIONAL-GO for a separately labelled minimal-write candidate, but the
full vendor-descriptor SWU remains the default first physical acceptance
artifact.** RC3 builds **both**:

1. `swu-rc3/t800-sonic_lcd-ab_1.0.6.54.23.swu` — full vendor descriptor,
   including official U-Boot. Size 501,998,080 B; SHA-256
   `a9ee8d75607894d5196153f157a2927f95b28561e89f8934bc57f2d2b35bcf9a`;
   MD5 `23e5c2f0668c9831eaa0aedff39bf347`. **Default first acceptance
   artifact**, because its U-Boot write path is identical to the official
   54.20 / RC2 vendor path.
2. `swu-rc3-minimal/t800-sonic_lcd-ab_1.0.6.54.23.swu` — same rootfs/kernel,
   `uboot` image omitted, all `bootenv` entries retained. Size 500,981,760 B;
   SHA-256 `39af26b8443ed158b16a0b35001053e39172dfa841d77f4a6970423a99ebe673`;
   MD5 `c72c80344add56fd1837bf6d9732e2fe`. Stock `swupdate --check` passes;
   this is the **conditional** minimal-write candidate for separate owner
   approval and physical validation.

The physical acceptance procedure may select the minimal-write variant only
after every pre-write gate passes, only when installing from the verified
official 54.20 stock slot, and only with explicit owner approval for the
unvalidated env-only slot switch. The full SWU remains the fallback and is the
required variant if bootloader state is not verified official 54.20. No
physical execution is claimed here.
