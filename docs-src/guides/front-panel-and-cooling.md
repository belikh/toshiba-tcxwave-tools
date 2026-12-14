---
title: Front control panel, cooling and main backlight
summary: Control ATmega168P front-panel LEDs and touch buttons, monitor NCT6793D SmartFan IV telemetry and set main LCD brightness.
order: 30
audience: users
status: draft
---

The front bezel LEDs and capacitive buttons sit on the ATmega168P (`i801_smbus` `0x20`), while CPU cooling, supply rails and main LCD backlight PWM sit on the Nuvoton NCT6793D (`0x0A25`/`0x0A26`).

## Inspect the front control panel

Load `i2c-dev` if needed and query ATmega168P firmware version, wear-levelled [[term:POH]] banks, LED PWM duties and live QTouch deltas:

```sh title="Read ATmega168P front control panel status"
sudo modprobe i2c-dev
sudo tcxwave-ctl cp status
```

## Configure front-panel LEDs and buttons

Every LED and button command previews the exact SMBus opcode in dry-run mode until you pass `--write`:

```sh title="Set Power LED to 50% and Activity LED to off"
sudo tcxwave-ctl cp led power --level 5 --write
sudo tcxwave-ctl cp led activity --mode off --write
```

Enable or disable individual capacitive touch pads (`power`, `bright+`, `bright-`, `pad3`, `dump-combo`):

```sh title="Disable brightness touch buttons"
sudo tcxwave-ctl cp button bright+ disable --write
sudo tcxwave-ctl cp button bright- disable --write
```

## Monitor NCT6793D cooling and voltages

Read the live SmartFan IV 4-point curve (`38 C -> 39.6%` up to `61 C -> 100%`), PECI Agent 0 temperature, CMOS registers and both backlight PWM channels:

```sh title="Read NCT6793D hardware monitor status"
sudo tcxwave-ctl hwm status
```

To expose voltages, temperatures and `fan2_input` under `/sys/class/hwmon/`, boot with `acpi_enforce_resources=lax` and load `nct6775`.

## Adjust the main LCD backlight

Control the main 15-inch panel backlight (`Bank 3 Reg 0x09`) using either the BIOS/SMM curve (`((level + 1) * 255) // 11`, range `0x17..0xFF`), the ACPI curve (`CM31 + ((CM32 - CM31) // 10) * level`), or a raw byte `0..255`:

```sh title="Set main LCD backlight level 6"
sudo tcxwave-ctl hwm backlight-set --level 6 --curve bios --write
```

:::see-also
- [[reference/front-panel-protocol]]
- [[reference/nct6793d-registers]]
:::
