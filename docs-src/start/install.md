---
title: Install and first run
summary: Install tcxwave-ctl, udev rules, systemd units or the NixOS module on a Toshiba TCxWave 6140-E45 running Linux.
order: 10
audience: users
status: draft
---

Install `toshiba-tcxwave-tools` as a zero-dependency Python package or via the bundled Nix flake. Every mutating command defaults to dry-run mode until you pass `--write`.

## Install with pip (any Linux distribution)

1. Clone the repository and install the package:

   ```sh title="Install Python package"
   git clone https://github.com/belikh/toshiba-tcxwave-tools.git
   cd toshiba-tcxwave-tools
   python3 -m pip install --no-deps .
   ```

2. Install the udev rules so non-root users in `plugdev` (or local `uaccess` sessions) can access the 2x20 customer display (`/dev/tcxwave-lcd`) and MSR (`/dev/tcxwave-msr`) while Interface 3 remains root-only:

   ```sh title="Install udev rules"
   sudo install -m 0644 udev/99-toshiba-tcxwave.rules /etc/udev/rules.d/
   sudo udevadm control --reload-rules
   sudo udevadm trigger
   ```

3. Optional: install the systemd units and modprobe configuration to restore 15 W / 25 W [[term:RAPL]] limits and keep [[term:CGRAM]] custom fonts alive across periodic LCD resets:

   ```sh title="Install systemd units"
   sudo install -m 0644 systemd/tcxwave-rapl-unlock.service /etc/systemd/system/
   sudo install -m 0644 systemd/tcxwave-display-keepalive.service /etc/systemd/system/
   sudo install -m 0644 systemd/modprobe.d/tcxwave-nct6775.conf /etc/modprobe.d/
   sudo systemctl daemon-reload
   sudo systemctl enable --now tcxwave-rapl-unlock.service
   ```

## Install on NixOS

Add the flake input and enable `services.tcxwave`:

```nix title="flake.nix / configuration.nix"
{
  inputs.tcxwave.url = "github:belikh/toshiba-tcxwave-tools";

  # Inside your NixOS configuration:
  imports = [ inputs.tcxwave.nixosModules.default ];
  services.tcxwave = {
    enable = true;
    raplUnlock.enable = true;
    displayKeepalive.enable = false;
  };
  boot.kernelParams = [ "acpi_enforce_resources=lax" ];
}
```

## Enable NCT6793D hwmon sensors

`221 DSDT` reserves I/O ports `0x0A25` and `0x0A26` in `OperationRegion (NV0)`. Add `acpi_enforce_resources=lax` to your kernel command line and load `nct6775` and `i2c-dev` to expose voltage, temperature and fan sensors.

## First read-only check

Run the unified status probe:

```sh title="Probe all TCxWave subsystems"
sudo tcxwave-ctl status
```

It reports ATmega168P firmware version and [[term:POH]], NCT6793D backlight and SmartFan IV state, Intel RAPL limits, WMI devices and detected `0f66:4500` USB HID interfaces without modifying hardware state.

:::see-also
- [[guides/rapl-power-limit]]
- [[guides/customer-display]]
- [[reference/cli]]
:::
