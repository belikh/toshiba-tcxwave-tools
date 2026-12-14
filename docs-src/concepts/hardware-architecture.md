---
title: Platform hardware architecture
summary: Complete hardware map of the Toshiba TCxWave 6140-E45 covering PCI devices, real controllers, audio, touch, GPIOs and CMOS.
order: 10
audience: developers
status: draft
---

The Toshiba TCxWave 6140-E45 is a Skylake-U POS terminal (`Intel Core i5-6300U`, CPUID `0x406E3`, 15 W TDP) on a Sunrise Point-LP Q170-class PCH. Unlike Intel laptop reference boards, it has **no KSC embedded controller**: `221 DSDT` `\_SB_.PCI0.LPCB.H_EC._STA` unconditionally returns `0` and Linux logs zero `ACPI: EC` initialisation.

## Real platform controllers

Four hardware controllers divide system management, telemetry and human-interface duties:

1. **Nuvoton NCT6793D Super-I/O (`0x2E`/`0x2F`, HWM `0x0A25`/`0x0A26`):** Runs the autonomous CPU SmartFan IV curve from [[term:PECI]] Agent 0, monitors supply voltages, drives both LCD backlight PWM channels (`Bank 3 Reg 0x09` main panel, `Bank 8 Reg 0x09` 2x20 display) and provides the `LDN 0x08` hardware watchdog.
2. **Atmel ATmega168P Front Control Panel (`i801_smbus` `0x20`):** Runs `292 ToshibaCP` v3.22, servicing four QTouch capacitive buttons, six software-PWM LEDs, wear-levelled [[term:POH]] counters and PCH GPI `0x2C`.
3. **24C64+ VPD and Config EEPROM (`i801_smbus` `0x54`):** Stores hardware-resident SMBIOS identity (`6140E45`, unit serial, RFC 4122 UUID, SKU), 98 mirrored WMI BIOS settings, password hashes and persistent event logs.
4. **STM32F103 TCxWave IO Control (`0f66:4500`, USB Full Speed):** Composite 4-interface HID hub providing keyboard wedge (`If 0`), 3-track [[term:MSR]] (`If 1`), 2x20 customer LCD (`If 2`) and firmware upgrade (`If 3`).

## PCI topology

All 14 Sunrise Point-LP PCI functions carry Toshiba subsystem ID `1179:0763` except HDA audio (`1179:d729`) and Intel GbE (`8086:0000`):

| BDF | Vendor:Device | Linux Driver | Role |
| --- | --- | --- | --- |
| `00:00.0` | `8086:1904` | `skl_uncore` | Skylake-U Host Bridge |
| `00:02.0` | `8086:1916` | `i915` | Intel HD Graphics 520 (`eDP-1` 1024x768 AUO `0x1248`) |
| `00:08.0` | `8086:1911` | None | Gaussian Mixture Model |
| `00:14.0` | `8086:9d2f` | `xhci_hcd` | USB 3.0 xHCI host controller |
| `00:14.2` | `8086:9d31` | `intel_pch_thermal` | PCH thermal subsystem |
| `00:15.0` | `8086:9d60` | `intel-lpss` | LPSS I2C #0 (`i2c-0`, no attached devices) |
| `00:16.0` | `8086:9d3a` | `mei_me` | Intel CSME HECI #1 |
| `00:16.3` | `8086:9d3d` | `serial` | Intel AMT Serial-over-LAN (`/dev/ttyS0`, `0xF0A0`) |
| `00:17.0` | `8086:9d03` | `ahci` | 2-port SATA AHCI controller (no NVMe) |
| `00:1f.0` | `8086:9d48` | None | LPC bridge (decodes NCT6793D) |
| `00:1f.2` | `8086:9d21` | None | Power Management Controller |
| `00:1f.3` | `8086:9d70` | `snd_hda_intel` | HDA audio controller |
| `00:1f.4` | `8086:9d23` | `i801_smbus` | Intel PCH SMBus (`i2c-1`: `0x20`, `0x54`, `0x52` SPD) |
| `00:1f.6` | `8086:156f` | `e1000e` | Intel I219-LM Gigabit Ethernet |

## Audio, touch, USB hubs and TPM

- **HDA audio (`00:1f.3`):** Codec 0 is a Realtek ALC231 (`0x10ec0221`, subsys `0x1179d729`) with `HDA Digital PCBeep`, internal fixed speaker (`0x14`), front headphone jack (`0x21`) and front microphone jack (`0x19`). Codec 2 is Intel Skylake HDMI (`0x80862809`).
- **Touchscreen (`03eb:212c`):** Atmel maXTouch Digitizer+Mouse (`bcdDevice 10.33`, 3 HID interfaces: Mouse, Control and 639 B `hid-multitouch` Digitizer).
- **USB hubs and PoweredUSB:** Two self-powered SMSC USB 2.0 hubs (`0424:2514` 4-port and `0424:2517` 7-port) feed internal and dock ports. `Setup+0x5DF`, `0x5E0` and `0x5E2` gate xHCI enables for `12V E/5/6`, `24V F` and `Dock` PoweredUSB ports, and `Setup+0xE9D` configures the 12 V hotplug GPIO filter.
- **TPM:** No discrete TPM chip is fitted; Intel PTT is disabled by default (`Setup+0x00E = 0`).

## Sunrise Point-LP GPIOs and CMOS map

| MMIO / Register | Pad / Index | Direction / Function |
| --- | --- | --- |
| `0xFDAF04D8` | `GPP_B3` (pin 27) | Input: Dock / Base hardware strap (`!bit1` written by `267 CrbDxe` to `Setup+0xE2D`; LOW = Dock) |
| `0xFDAE04A8` | `GPP_C21` (pin 69) | Output: Powered Serial Port 1 control (`Setup+0xD3`, active LOW, mirrored in CMOS `0x54` bit 0) |
| `0xFDAE04A0` | `GPP_C20` (pin 68) | Output: Powered Serial Port 2 control (`Setup+0xD4`, active LOW, mirrored in CMOS `0x54` bit 1) |
| `0xFDAE0508..0xFDAE0558` | Community 1 | Outputs: PoweredUSB S3 5 V rail controls (`Setup+0xE27..0xE2C`, `19 SbDxe` and `178 SleepSmi`, CMOS `0x58`/`0x59`) |
| `0xFDAF04A8` | `GPP_B` pad | Output: SMBus EEPROM `0x54` write-protect control (bit 0) |
| `GPP_B14` | pin 38 | Native `SPKR` output (`mode 1`) |
| Standard CMOS `0x66` | `0x70`/`0x71` | Bits `[2:1]` mirror `Setup+0x48` (System Beeper: `0` Disabled, `1` Normal, `2` Loud) |
| Standard CMOS `0x6E` | `0x70`/`0x71` | Mirrors `Setup+0x45` (2x20 Panel Brightness `0..10`) |
| Standard CMOS `0x6F` | `0x70`/`0x71` | Mirrors `Setup+0x41` (Activity LED Source: `0` SATA, `1` LAN, `2` SATA+LAN) |
| Upper CMOS `0xB0..0xB2` | `0x72`/`0x73` | Main LCD level (`0xB0`), ACPI min PWM floor `CM31` (`0xB1 = 0x2D`) and max `CM32` (`0xB2 = 0xFF`) |

:::see-also
- [[concepts/bios-and-firmware]]
- [[reference/nct6793d-registers]]
- [[reference/customer-display-protocol]]
:::
