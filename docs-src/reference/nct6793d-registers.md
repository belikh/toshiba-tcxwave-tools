---
title: NCT6793D register map
summary: Complete Super-I/O and Hardware Monitor register map for the Nuvoton NCT6793D controller on the TCxWave 6140-E45.
order: 30
audience: developers
status: stable
---

The Nuvoton NCT6793D (Chip ID `0xD121`, [[term:HWM]] Vendor ID `0x5CA3`, Bank 0 Chip ID `0xC1`) handles CPU fan control, voltage monitoring, watchdog timing and both LCD backlight PWM channels on the TCxWave 6140-E45.

Configuration ports are `0x2E` (index) and `0x2F` (data), unlocked by writing `0x87` twice to `0x2E` and locked by writing `0xAA`. Logical Device `0x0B` maps the Hardware Monitor at base `0x0A20`, using index port `0x0A25` and data port `0x0A26` with bank selection in register `0x4E`.

## PEI LPC decode table

PEI module `25 NCT6793DPeiInit` (TE base `0xFF6C1F9C`) passes four decode entries at `0xFF6C21BC` to `AmiSioLpcDecodeInit` (`0xFF6C26A5`), programming PCH LPC bridge `00:1F.0` (`0x80..0x90`) and mirroring them to `PID_DMI` (`0xFDEF2770` / `0xFDEF2730+`):

| Entry | Base | Length | Type | Purpose |
| --- | --- | --- | --- | --- |
| 0 | `0x002E` | `0x02` | `0xFF` | Super-I/O ports `0x2E` and `0x2F` (`LPC_IOE` bit 12) |
| 1 | `0x0060` | `0x00` | `0x02` | Legacy KBC ports `0x60` and `0x64` (`LPC_IOE` bit 10) |
| 2 | `0x03F8` | `0x02` | `0x06` | UART A (`COM1`, `LPC_IOD` + `LPC_IOE` bit 0) |
| 3 | `0x0A00` | `0x40` | `0xFF` | Generic 64 B I/O decode covering HWM `0x0A25` and `0x0A26` |

## PEI Super-I/O init sequence

`25 NCT6793DPeiInit` executes a 69-entry (`0x45`) table at `0xFF6C21E4` (`{u16 Port, u8 AndMask, u8 OrVal}`). Entries with `AndMask == 0x00` write `OrVal` directly; non-zero masks perform `(inb(Port) & AndMask) | OrVal`.

| Entries | Scope | Register | Operation | Meaning |
| --- | --- | --- | --- | --- |
| `0..1` | Global | `0x2E` | `0x87`, `0x87` | Enter Extended Function Mode |
| `2..5` | Global | `CR1A`, `CR1B` | `(&0x37)\|0xC8`, `(&0x71)\|0x8E` | Pin muxing; clears `CR1B` bit 5 (`fan5` mux off) |
| `6..7` | Global | `CR1C` | `(&0x1B)\|0xE4` | Clears bits 0 and 1 (enables `PWM3` main LCD and `PWM4` 2x20 backlight); disables `pwm5` and `fan3..5` |
| `8..19` | Global | `CR1D`, `CR24`, `CR27`, `CR2A`, `CR2B`, `CR2C` | RMW table | Clock, KBC, PECI, WDTO# and GPIO pin muxing |
| `20..25` | Global | `CR27`, `CR2A` | Clear bits | Clears `CR27` bit 2, `CR2A` bit 6 and `CR2A` bits 1:0 |
| `26..33` | LDN `0x12` / Global | `CREB`, `CR1A`, `CR2C` | `(&0xC3)\|0`, `(&0x3F)\|0xC0`, `(&0xFE)\|0` | Disables alternate `fan5`/`pwm5`/`fan6`/`pwm6` muxes |
| `34..47` | LDN `0x05` | `CR60..63`, `CR70`, `CR30` | `0x0060`, `0x0064`, IRQ 1, `0x01` | Activates KBC |
| `48..55` | LDN `0x02` | `CR60..61`, `CR30` | `0x03F8`, `0x01` | Activates UART A |
| `56..63` | LDN `0x07` | `CREC`, `CRE0`, `CR30` | `\|0x08`, `&0xF7`, `\|0x02` | Configures GPIO7 bit 3 output and activates GPIO7 |
| `64..67` | LDN `0x08` | `CR30` | `(&0xFE)\|0x01` | Activates WDT1 |
| `68` | Global | `0x2E` | `0xAA` | Exit Extended Function Mode |

## PEI Hardware Monitor init sequence

Between `0xFF6C234F` and `0xFF6C25A7`, `NCT6793DPeiInit` emits POST codes `0xD0` to `0xD4` (each followed by 50,000 delay writes to port `0xEB`) and performs 35 HWM register writes:

| POST | Bank | Register | Value | Meaning |
| --- | --- | --- | --- | --- |
| `0xD0` | 0 | `0x5D`, `0x5E` | `0x00`, `0x00` | VBAT sensor type and thermal diode mode |
| `0xD1` | 2 | `0x02` | `0x00` | `CPUFANOUT` (`PWM2`) Manual mode before setup |
| `0xD2` | 2 | `0x66` | `0x1F` | `CPUFANOUT` temp source (later set to `0x11` by `AcpiModeEnable`) |
| `0xD3` | 2 | `0x02` | `0x40` | `CPUFANOUT` SmartFan IV mode |
| `0xD4` | 0 | `0x33`/`0x34`, `0x2D`/`0x2E` | `0x85`/`0x75`, `0x88`/`0x7C` | `in4` (1.0 V) and `in1` hi/lo limits |
| `0xD4` | 5 | `0x5C..0x63` | `0x88/70`, `0xC4/B1`, `0x80/6E`, `0x82/76` | `in11` (+12 V), `in12` (+1.2 V), `in13` and `in14` (+5 V) hi/lo limits |
| `0xD4` | 7 | `0x03`, `0x01`, `0x02`, `0x09` | `0x10`, `0x85`, `0x30`, `0x64` | Enable PECI 3.0 Agent 0 with `TjMax = 100 C` (`0x64`) |
| `0xD4` | 0, 6 | `0:0xAE`, `6:0x22` | `0x01`, `0x10` | Enable PECI and route PECI Agent 0 to `CPUTIN` (`Bank 1 0x50`) |
| `0xD4` | 1 | `0x52..0x56` | `0x02`, `0x62`, `0x00`, `0x62`, `0x00` | `CPUTIN` comparator mode, 98 C hysteresis and 98 C over-temp limit |
| `0xD4` | 0, 5 | `0:0x4C`, `0:0x40`, `0:0x43/44/46`, `5:0x66` | `0x00`, `0x00`, `0x5F/FE/FF`, `0xD3` | Stop HWM, programme SMI# masks for monitored rails |
| `0xD4` | 0 | `0x40` | `0x03` | Start HWM monitoring (`START`) and enable `SMI#` (`SMI_EN`) |

## SmartFan IV curve and backlight PWM channels

Live inspection of `Bank 2` (`0x02 = 0x40`, `0x66 = 0x11` PECI Agent 0) shows a four-point SmartFan IV curve at registers `0x21..0x2E`:

| Point | Temp Register | Temperature | PWM Register | Duty Cycle |
| --- | --- | --- | --- | --- |
| 1 | `Bank 2 0x21` (`0x26`) | 38 C | `Bank 2 0x27` (`0x65`) | 39.6% (`101/255`) |
| 2 | `Bank 2 0x22` (`0x2D`) | 45 C | `Bank 2 0x28` (`0x77`) | 46.7% (`119/255`) |
| 3 | `Bank 2 0x23` (`0x30`) | 48 C | `Bank 2 0x29` (`0xBC`) | 73.7% (`188/255`) |
| 4 | `Bank 2 0x24` (`0x3D`) | 61 C | `Bank 2 0x2A` (`0xFF`) | 100.0% (`255/255`) |

Two manual-mode PWM channels drive the display backlights:

- **Main LCD backlight (`Bank 3 Reg 0x09`, `PWM3`):** `267 CrbDxe` (`0x1482..0x1525`) and `216 TGCSGPISMI` (`0x0EE9..0x0FA8`) compute `((level + 1) * 255) // 11` for `level` in `0..10` (`0x17..0xFF`), synced with `Setup+0x46` and Upper CMOS `0xB0`. At ACPI runtime (`acpi_video0`), `221 DSDT` `_BCM` computes `CM31 + ((CM32 - CM31) // 10) * level`, where `CM31` is Upper CMOS `0xB1` (`0x2D` floor) and `CM32` is Upper CMOS `0xB2` (`0xFF` ceiling).
- **2x20 customer display backlight (`Bank 8 Reg 0x09`, `PWM4`):** `283 AMITSE` (`0x14E3F..0x14E9E`) mirrors `Setup+0x45` (`0..10`) to Standard CMOS `0x6E`. On boot, `78 SioDxeInit` (`0x210A..0x21CE`) writes `(val * 255) // 10` to both `Bank 8 Reg 0x09` and Super-I/O `LDN 0x08 Reg 0xE1`. `75 Setup` (`0x6A60`) writes directly to `Bank 8 Reg 0x09`.

## Runtime telemetry, watchdog and SMI clearing

`218 TGCSSmi` (`0x26D0` and `0x2A74`) reads nine HWM channels for WMI and event logging:

| Channel | Register | Scaling | Sensor / Rail |
| --- | --- | --- | --- |
| 0 | `Bank 1 0x50` | Raw C | CPU die temperature (`CPUTIN` = PECI Agent 0) |
| 1 | `Bank 4 0x84` (`in4`) | `val * 8 mV` | +1.0 V rail |
| 2 | `Bank 4 0x8B` (`in11`) | `val * 96 mV` | +12 V rail |
| 3 | `Bank 4 0x8E` (`in14`) | `val * 40 mV` | +5 V rail |
| 4 | `Bank 4 0x8C` (`in12`) | `val * 8 mV` | +1.2 V rail |
| 5 | `Bank 0 0x29` / `Bank 6 0x58:59` | 16-bit RPM | CPU heatsink fan (`FANIN2`) |
| 6 | `Bank 4 0x80` (`in0`) | `val * 8 mV` | CPU Vcore |
| 7 | `Bank 4 0x8D` (`in13`) | `val * 8 mV` | Auxiliary voltage rail |
| 8 | `Bank 4 0x81` (`in1`) | `val * 8 mV` | Auxiliary voltage rail |

`218 TGCSSmi` `SMI 0xC5` (`0x1844..0x1A82`) controls the `LDN 0x08` watchdog by clearing `CRF7` bit 4 (`WDT_CSR_STATUS`) and writing seconds to `CRF6` (`0x00` stops the timer).

On `ACPI_ENABLE` (`0xA0`), `180 AcpiModeEnable` (`0x1663..0x1758`) locks `Bank 2 Reg 0x66 = 0x11` and read-to-clears `Bank 0 0x41`, `0x42`, `0x45`, `Bank 4 0x50` and `Bank 5 0x67`. `TGCSSmi` `SMI 0xC3` clears `Bank 0 0x41`, `0x42` and `Bank 4 0x50`; `SMI 0xC4` checks PCH SMBus `HST_STS` bit 6 (`0x40`), clears all five HWM status registers and logs alerts.

## Linux driver conflict

`221 DSDT` declares `OperationRegion (NV0, SystemIO, 0x0A25, 0x02)`. Under default `acpi_enforce_resources=strict`, the Linux `nct6775` driver fails to bind with a resource conflict warning. Boot with `acpi_enforce_resources=lax` to load `nct6775`.

:::see-also
- [[guides/front-panel-and-cooling]]
- [[reference/acpi-wmi-smi]]
:::
