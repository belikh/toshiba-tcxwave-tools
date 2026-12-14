---
title: Lift the 8 W CPU RAPL power limit
summary: Restore full 15 W sustained and 25 W burst performance on the TCxWave 6140-E45 at runtime or in BIOS Setup.
order: 10
audience: users
status: draft
---

Factory TCxWave 6140-E45 firmware enables `"Optimized Performance mode"` (`Setup+0xE2E = 1`), which cuts the 15 W Intel Core i5-6300U down to 8.0 W sustained (`PL1`) and 12.0 W burst (`PL2`). You can restore full 15 W / 25 W performance from Linux without flashing firmware or editing NVRAM.

## Why the CPU is throttled

At every boot, DXE module `267 CrbDxe` (`0x167F..0x16B7`) checks `Setup+0xE2E`. When set to `1`, it writes `MSR 0x610` (`MSR_PKG_POWER_LIMIT`) with `PL1 = 0x40` (8.0 W) and `PL2 = 0x60` (12.0 W).

Because `Setup+0x12A` (Package Power Limit MSR Lock) defaults to `0`, bit 63 of `MSR 0x610` stays unlocked at OS runtime.

## Option 1: Lift the limit at runtime in Linux

1. Inspect the current [[term:RAPL]] limits:

   ```sh title="Read current RAPL limits"
   tcxwave-ctl rapl status
   ```

   On a stock boot, you see `PL1 = 8.0 W` (`8000000 uW`) and `PL2 = 12.0 W` (`12000000 uW`), with lock bit `0`.

2. Preview the change in dry-run mode:

   ```sh title="Dry-run RAPL lift"
   tcxwave-ctl rapl set --pl1-watts 15 --pl2-watts 25
   ```

3. Apply the limits live:

   ```sh title="Apply 15 W / 25 W RAPL limits"
   sudo tcxwave-ctl rapl set --pl1-watts 15 --pl2-watts 25 --write
   ```

4. Persist across reboots by enabling the bundled systemd unit (`tcxwave-rapl-unlock.service`) or the NixOS module option in [[reference/kernel-and-system]].

## Option 2: Disable the throttle permanently in BIOS Setup

Contrary to earlier assumptions, `"Optimized Performance mode"` is editable by an Administrator in the stock BIOS Setup UI (`Q0xA6D` uses `0` for Administrator and `1` for User).

1. Reboot and press `F1` or `Delete` to enter AMI Setup.
2. Open **Advanced** and select **Optimized Performance mode**.
3. Change it from **Enabled** to **Disabled**.
4. Save and exit. On the next boot, `267 CrbDxe` skips the `MSR 0x610` write and leaves stock 15 W TDP limits intact.

## Unlock the hidden BIOS Expert Mode menus

The BIOS hides roughly 349 advanced controls behind a double gate on the `Setup` NVRAM variable (`EC87D643-EBA4-4BB5-A1E5-3F3E36B20DA9`, `BS+NV` attributes only, so it cannot be edited from Linux `efivars`).

From a UEFI Shell or GRUB `setup_var` environment:

- Set `Setup+0x294 = 0x01` to unlock all expert-gated pages (CPU Configuration, OverClocking, NCT6793D SIO, Hardware Monitor, AMT Configuration).
- Set `Setup+0x295 = 0x01` (`Q0xAF0`) to unhide the `"BIOS Menu Expert Mode"` toggle on the Main page.

:::see-also
- [[concepts/bios-and-firmware]]
- [[guides/front-panel-and-cooling]]
:::
