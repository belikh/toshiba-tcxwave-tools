---
title: CLI reference
summary: Complete command, option, default and safety-guard reference for tcxwave-ctl and tcxwave-display.
order: 10
audience: users
status: draft
---

`tcxwave-ctl` is the unified Linux command-line tool for the Toshiba TCxWave 6140-E45. `tcxwave-display` is a direct alias for `tcxwave-ctl display`.

All mutating commands default to dry-run mode (`--dry-run`) and transmit nothing to hardware until you pass `--write`.

## Global options

| Option | Default | Meaning |
| --- | --- | --- |
| `--json` | `false` | Emit structured JSON output |
| `--bus BUS` | Auto-detect `i801_smbus` | Override Linux `/dev/i2c-<BUS>` adapter number |
| `--version` | None | Print package version and exit |

## Subcommands

| Subcommand | Role | Key Options |
| --- | --- | --- |
| `status` | Unified read-only probe across CP, HWM, RAPL, WMI, LCD and MSR | Global options only |
| `rapl status` | Read `MSR 0x610`, `MSR 0x614`, lock bit and `powercap` limits | Global options only |
| `rapl set` | Set sustained PL1 and burst PL2 via `powercap` sysfs | `--pl1-watts`, `--pl2-watts`, `--write` |
| `hwm status` | Read NCT6793D SmartFan IV, PECI, Bank 3/8 PWM and CMOS | Global options only |
| `hwm backlight-set` | Set main LCD backlight (`Bank 3 Reg 0x09`) | `--level 0..10`, `--curve {bios,acpi}`, `--floor`, `--ceiling`, `--raw`, `--write` |
| `hwm lcd2x20-backlight-set` | Set 2x20 customer display backlight (`Bank 8 Reg 0x09`) | `--level 0..10`, `--raw`, `--write` |
| `cp status` | Query ATmega168P `0x20` version, POH, LEDs and QTouch deltas | Global options only |
| `cp led <target>` | Set LED mode or level (`power`, `bright+`, `bright-`, `bright`, `diag`, `activity`, `aux`, `s5-power`) | `--mode {on,off,auto}`, `--level 1..10`, `--addr`, `--write` |
| `cp button <pad> <action>` | Enable or disable `power`, `bright+`, `bright-`, `pad3`, `dump-combo` | `--addr`, `--write` |
| `display devices` | List detected `0f66:4500` HID interfaces and mark `If 3` blocked | `--device`, `--timeout` |
| `display info` | Query `0x00 0x20` status, `0x00 0x00 0x01` DevInfo and optional `--test` | `--test`, `--device`, `--timeout` |
| `display codepages` | Stream live `0x42 0x00` 27-entry list or print `--offline` table | `--offline` |
| `display codepage <page>` | Select active code page (`default`, `cp437`, `cp1252` or hex ID) | `--force-id`, `--write` |
| `display write` | Write Line 1 / Line 2 text (`{0}..{7}` CGRAM escapes supported) | `--line1`, `--line2`, `--raw-line1-hex`, `--raw-line2-hex`, `--encoding`, `--no-escapes`, `--cursor`, `--write` |
| `display clear` | Clear Line 1, Line 2 or both (`0x01`/`0x02`) | `--write` |
| `display cursor` | Move cursor (`0x20`) or set style (`0x10`) | `--write` |
| `display scroll` | Software horizontal marquee on Line 1 or Line 2 | `--write` |
| `display glyph` | Upload 5x8 CGRAM glyph to slot `0..7` (`0x40`) | `--slot 0..7`, `--preset`, `--art`, `--hex`, `--list-presets`, `--write` |
| `display keepalive` | Periodically refresh CGRAM slots (mitigates ~25 to 35 s `PA15` wipe) | `--glyph-config`, `--interval` (default `15`), `--iterations` (default `0`), `--codepage`, `--write` |
| `display demo` | Reversible 4-glyph custom-font demo followed by clean restore | `--write` |
| `display backlight` | Read NCT6793D `Bank 8 Reg 0x09` and Standard CMOS `0x6E` | Global options only |
| `display backlight-set` | Set 2x20 backlight PWM (`Bank 8 Reg 0x09`) | `--level 0..10`, `--raw`, `--write` |
| `msr devices` / `msr info` | List `If 1` MSR nodes and query status, test and 290 B DevInfo feature | `--test`, `--device`, `--timeout` |
| `vpd` | Read SMBus EEPROM `0x54` VPD (serial and UUID redacted by default) | `--show-identifiers` |
| `wmi` | Inspect ACPI WMI `TGCS_*` classes, decode BMOF and read 98 EEPROM settings | `--list-settings`, `--eeprom`, `--bmof-file` |
| `bios setup-offsets` / `bios inspect` | List verified `Setup` offsets or inspect local 16/32 MiB images offline | Local file path |

## Hard-blocked safety guards

`tcxwave-ctl` refuses dangerous hardware operations unconditionally, even when `--write` is passed:

- Refuses to open `/dev/hidraw3` or any device advertising `Usage 0xA000` (STM32 firmware upgrade interface).
- Blocks HID commands `0x00 0x40` (`NVIC_SystemReset()`) and `0xA8`, plus CGRAM `slot >= 8`.
- Blocks ATmega168P opcodes `0x0F` (AVR bootloader), `0xB7` (factory markers), `0xB8` (erase POH) and `0xEE 0xFF` (toggle EEPROM high page).
- Blocks all reads and writes inside SMBus EEPROM `0x54` password range `0x0500..0x0587`.
- Rejects `CP897` (`0x01`) unless `--force-id` is explicitly supplied.

:::see-also
- [[start/install]]
- [[reference/kernel-and-system]]
:::
