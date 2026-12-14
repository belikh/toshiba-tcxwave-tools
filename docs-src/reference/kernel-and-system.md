---
title: Kernel module, udev, systemd and NixOS reference
summary: Reference for tcxwave_platform.ko, udev rules, systemd services, modprobe config and the NixOS module.
order: 20
audience: developers
status: draft
---

Beyond the Python CLI, `toshiba-tcxwave-tools` ships an out-of-tree Linux platform driver, udev rules, systemd units, a modprobe rule and a NixOS module.

## Kernel module (tcxwave_platform)

`kernel/tcxwave_platform.c` (DKMS config in `kernel/dkms.conf`) exposes standard Linux interfaces for the Nuvoton NCT6793D channels managed by TCxWave firmware:

- **Backlight devices (`/sys/class/backlight/`):**
  - `tcxwave_lcd_backlight`: Main 15-inch LCD PWM on NCT6793D `Bank 3 Reg 0x09`.
  - `tcxwave_2x20_backlight`: 2x20 customer display PWM on NCT6793D `Bank 8 Reg 0x09`.
- **Read-only platform sysfs attributes:** NCT6793D Chip ID (`0xD121`) and platform CMOS state registers (`0x66` System Beeper, `0x6E` 2x20 Brightness, `0x6F` Activity LED Source, `0xB0` Main LCD Level).
- **Concurrency safety:** Every access to `0x0A25`/`0x0A26` acquires a driver mutex plus `request_muxed_region()` and restores the original `0x4E` bank select byte so `tcxwave_platform` coexists with `nct6775`.
- **Module parameter:** `force=1` bypasses the DMI `6140` platform match check (default `0`).

## udev rules (udev/99-toshiba-tcxwave.rules)

| USB Interface | Device Symlink | Mode and Owner | Purpose |
| --- | --- | --- | --- |
| `0f66:4500` `If 01` | `/dev/tcxwave-msr` | `0660`, group `plugdev`, `TAG+="uaccess"` | Non-root Magnetic Stripe Reader access |
| `0f66:4500` `If 02` | `/dev/tcxwave-lcd` | `0660`, group `plugdev`, `TAG+="uaccess"` | Non-root 2x20 LCD display access |
| `0f66:4500` `If 03` | None | `0600`, `root:root` | Firmware Upgrade interface kept strictly root-only |

## systemd units and modprobe configuration

- **`systemd/tcxwave-rapl-unlock.service`:** Oneshot boot service running `tcxwave-ctl rapl set --pl1-watts 15 --pl2-watts 25 --write` when `/sys/class/powercap/intel-rapl:0/constraint_0_power_limit_uw` exists.
- **`systemd/tcxwave-display-keepalive.service`:** Sandboxed daemon running `tcxwave-ctl display keepalive --interval 15 --write` after `/dev/tcxwave-lcd` appears.
- **`systemd/modprobe.d/tcxwave-nct6775.conf`:** Declares `softdep nct6775 pre: i2c_i801`.

## NixOS module options (nixosModules.default)

Import `inputs.tcxwave.nixosModules.default` and configure `services.tcxwave`:

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| `services.tcxwave.enable` | `bool` | `false` | Install `tcxwave-ctl`, udev rules and kernel module list |
| `services.tcxwave.loadKernelModules` | `bool` | `true` | Load `nct6775`, `i2c-i801`, `i2c-dev` and `msr` at boot |
| `services.tcxwave.raplUnlock.enable` | `bool` | `false` | Enable `tcxwave-rapl-unlock.service` |
| `services.tcxwave.raplUnlock.pl1Watts` | `number` | `15` | Sustained PL1 power limit in watts (`1..65`) |
| `services.tcxwave.raplUnlock.pl2Watts` | `number` | `25` | Short-term PL2 power limit in watts (`1..65`) |
| `services.tcxwave.displayKeepalive.enable` | `bool` | `false` | Enable `tcxwave-display-keepalive.service` |
| `services.tcxwave.displayKeepalive.intervalSeconds` | `number` | `15` | Seconds between CGRAM refreshes (must be under 25 s) |
| `services.tcxwave.displayKeepalive.glyphConfig` | `nullOr path` | `null` | Optional JSON file mapping CGRAM slots `0..7` |

:::see-also
- [[start/install]]
- [[reference/cli]]
:::
