---
title: Toshiba TCxWave Tools
summary: Linux control software, kernel module, NixOS integration and hardware reference for the Toshiba TCxWave 6140-E45 POS terminal.
order: 1
audience: users
status: draft
---

Toshiba TCxWave Tools gives you full Linux control and hardware documentation for the Toshiba Global Commerce Solutions (TGCS) TCxWave 6140-E45 point-of-sale terminal.

The terminal pairs an Intel Core i5-6300U (Skylake-U) and Sunrise Point-LP Q170-class PCH with three dedicated hardware controllers:

- A Nuvoton NCT6793D [[term:SIO]] controller driving the CPU SmartFan IV curve, voltage telemetry, watchdog timer and both LCD backlight PWM channels.
- An Atmel ATmega168P front control panel on the Intel PCH SMBus (`0x20`) controlling capacitive touch buttons, six PWM LEDs and wear-levelled [[term:POH]] counters.
- An STM32F103 USB composite controller (`0f66:4500`) providing a keyboard wedge, a three-track [[term:MSR]] and a 2x20 character customer display with eight custom 5x8 [[term:CGRAM]] glyph slots.

## Where to start

- Install the CLI, udev rules, systemd units or NixOS module in [[start/install]].
- Lift the factory 8 W CPU [[term:RAPL]] throttle without flashing firmware in [[guides/rapl-power-limit]].
- Write text, code pages and custom 5x8 glyphs to the 2x20 customer display in [[guides/customer-display]].
- Control front-panel LEDs, read NCT6793D sensors and tune both backlights in [[guides/front-panel-and-cooling]].

## Architecture and reference

- Read the full platform hardware map in [[concepts/hardware-architecture]].
- Review the AMI Aptio V layout, Dual-BIOS reality and `XEKT230` to `XEKT270` firmware diff in [[concepts/bios-and-firmware]].
- Look up exact register maps, wire protocols, WMI classes and CLI flags in the Reference section.
