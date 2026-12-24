# Phase 3F - BootGuide 50-model acceptance matrix

Offline matrix generated from the sanitized 50-row catalog, the generated asset manifest and the runtime copy guard. No physical device, printer, USB or bootloader was touched. Original-UI click-through and physical verification remain `not_run`.

| # | Group | Model | Chip / board evidence | Overall | Card / USB-SD | Direct flash | Build / artifact |
|---:|---|---|---|---|---|---|---|
| 1 | Ender | Ender-2 Pro | HC32F460KETA | restored_offline_conditional | generated (49f15ea558bc) | n/a | hc32f460_168m_pa7pa8 |
| 2 | Ender | Ender-3 S1 | STM32F401(V24S1_301) | restored_offline | generated (cbbecb95e55b) | n/a | f401_64k_usart1 |
| 3 | Ender | Ender-3 S1 | STM32F103(V24S1_301) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 4 | Ender | Ender-3 S1 Pro | STM32F401(V24S1_301) | restored_offline | generated (cbbecb95e55b) | n/a | f401_64k_usart1 |
| 5 | Ender | Ender-3 S1 Pro | STM32F103(V24S1_301) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 6 | Ender | Ender-3 V2 ABL | STM32F103 | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 7 | Ender | Ender-3 V2 | STM32F103 | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 8 | Ender | Ender-3 V2 ABL | STM32F103 | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 9 | Ender | Ender-3 V2 | STM32F103 | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 10 | Ender | Ender-3 V2 Neo | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 11 | Ender | Ender-3 Max | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 12 | Ender | Ender-3 Max Neo | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 13 | Ender | Ender-3 Neo | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 14 | Ender | Ender-3 Pro | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 15 | Ender | Ender-3 Pro ABL | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 16 | Ender | Ender-3 Pro | STM32F103(V4.2.7) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 17 | Ender | Ender-3 Pro ABL | STM32F103(V4.2.7) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 18 | Ender | Ender-3 Pro | atmega1284p | restored_offline_direct_flash | n/a | generated (31d8e1d15d02) | avr_atmega1284p_uart0 |
| 19 | Ender | Ender-3 S1 Plus | STM32F401(V2.4) | restored_offline | generated (cbbecb95e55b) | n/a | f401_64k_usart1 |
| 20 | Ender | Ender-3 V3 SE | GD32F303RET6 | blocked_unsupported | blocked_missing_generated_asset | n/a | GD32F303RET6 has no pinned Klipper v0.14 target/profile and no proven v0.14 build; legacy vendor binary remains quaranti |
| 21 | Ender | Ender-5 S1 | STM32F401(CR4NS200141C13) | restored_offline_conditional | generated (cbbecb95e55b) | n/a | f401_64k_usart1 |
| 22 | Ender | Ender-5 S1 | STM32F401(CR4NS200141C13) | restored_offline_conditional | generated (cbbecb95e55b) | n/a | f401_64k_usart1 |
| 23 | Ender | Ender-5 Plus | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 24 | Ender | Ender-5 Pro | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 25 | Ender | Ender-5 Pro ABL | STM32F103(V4.2.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 26 | Ender | Ender-6 | STM32F103(V4.3.1) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 27 | Ender | Ender-7 | STM32F103(V24S1_101_A) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 28 | CR | CR-6 SE | STM32F103(V4.5.3/V1.1.0.3) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 29 | CR | CR-6 SE | STM32F103(V4.5.2) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 30 | CR | CR-6 Max | STM32F103(V4.5.3) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 31 | CR | CR-10 Smart | STM32F103(V1.2) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 32 | CR | CR-10 Smart | STM32F103(V2.5.S1_100) | blocked_unsupported | blocked_missing_generated_asset | n/a | Blocked: pinned Klipper v0.14.0 MACH_STM32F103 declares FLASH_SIZE=0x10000, so the stock-requested 64KiB bootloader leav |
| 33 | CR | CR-10 Smart | STM32F401(V2.5.S1_100) | restored_offline_usb_only | generated (c5fc2fbe0056) | n/a | f401_64k_usart1_pa0 |
| 34 | CR | CR-10 Smart Pro | STM32F401(V2.5.S1_100) | restored_offline_usb_only | generated (c5fc2fbe0056) | n/a | f401_64k_usart1_pa0 |
| 35 | CR | CR-10 Smart Pro | STM32F103(V2.5.S1_100) | blocked_unsupported | blocked_missing_generated_asset | n/a | Blocked: pinned Klipper v0.14.0 MACH_STM32F103 declares FLASH_SIZE=0x10000, so the stock-requested 64KiB bootloader leav |
| 36 | CR | CR-10S Pro V2 | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 37 | CR | CR-10 V2 | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 38 | CR | CR-10 V3 | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 39 | CR | CR-10 | atmega1284p | restored_offline_direct_flash | n/a | generated (31d8e1d15d02) | avr_atmega1284p_uart0 |
| 40 | CR | CR-10 S4 | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 41 | CR | CR-10 S5 | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 42 | CR | CR-30 PrintMill | STM32F103(V4.2.10) | restored_offline_usb_only | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 43 | CR | CR-200B | STM32F103(V2.4.S4.101) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 44 | CR | CR-200B | STM32F103(V4.2.5/V4.2.10) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |
| 45 | CR | CR-M4 | STM32F401 | restored_offline | generated (cbbecb95e55b) | n/a | f401_64k_usart1 |
| 46 | Flsun | Flsun Q5 | stm32F103/STM32F407 | restored_offline_conditional | generated (dir Q5-klipper) | n/a | Flsun Q5 directory contains both generated variants: Robin_nano.bin (STM32F103 28KiB USART3, MKS XOR) and Robin_nano35.b |
| 47 | Flsun | Flsun SR | STM32F407 | restored_offline_conditional_mks_only | generated (dir SR-klipper) | n/a | Flsun SR directory contains Robin_nano_v3.bin (MKS Robin Nano V3: STM32F407 48KiB 8MHz USB) only. The legacy firmware.bi |
| 48 | Prusa | Prusa mini | STM32F407 | restored_offline_direct_flash | n/a | generated (d5a4f081b04c) | f407_128k512_usb_prusa |
| 49 | Prusa | Prusa MK3S | atmega2560 | restored_offline_direct_flash | n/a | generated (6a1a6d4810dc) | avr_atmega2560_uart0 |
| 50 | Sermoon | Sermoon D1 | STM32F103(V4.3.1) | restored_offline | generated (2ff9c13ef672) | n/a | f103_28k_usart1_gd32safe |

## Evidence

- Manifest-based hash/size validation: `artifacts/phase3f/bootguide-manifest.json`.
- Simulated copy guard: the same routing-proxy decision and actual-byte verifier used at runtime.
- Blocked rows (20, 32, 35) fail closed before vendor copy/direct flash; no stale legacy fallback.
- Physical device, printer MCU, USB write and original-UI click-through are not claimed.
