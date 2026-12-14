---
title: Build, test and contribute
summary: How to run unit tests, compile the kernel module, validate documentation and preserve repository hygiene.
order: 10
audience: developers
status: draft
---

All pull requests run three CI checks: Python unit tests and repository hygiene, kernel module compilation against Ubuntu Linux headers, and `jupiter-docs` validation.

## Run Python tests

Install the package in editable mode and run `pytest`:

```sh title="Install and run unit tests"
python3 -m pip install --no-deps -e .
pytest -v
tcxwave-ctl --help
```

All unit tests run offline without hardware access and verify packet framing, 5x8 CGRAM bitmap encoding, BMOF decompression, dry-run defaults and hard-blocked safety checks.

## Compile the kernel module

Install kernel headers for your running kernel and build inside `kernel/`:

```sh title="Build kernel module"
make -C kernel
```

Do not load an untested kernel module onto a production terminal.

## Validate and build documentation

Documentation source lives in `docs-src/` and `docs.config.json`. Never edit generated files in `docs/` by hand.

```sh title="Check and rebuild docs"
jupiter-docs check --strict
jupiter-docs build --md
jupiter-docs build --check
jupiter-docs voice --strict README.rst
```

Commit changes in `docs-src/` and regenerated `docs/` files together.

## Safety and repository hygiene rules

- Every hardware mutating CLI command defaults to dry-run mode and requires `--write`.
- Hard-block `/dev/hidraw3` (`Usage 0xA000`), HID `0x00 0x40` (`NVIC_SystemReset`), `0xA8`, CGRAM `slot >= 8`, ATmega168P `0x0F`/`0xB7`/`0xB8`/`0xEE 0xFF` and EEPROM `0x500..0x587`.
- Never commit firmware binaries (`*.bin`, `*.dat`, `*.rom`, `*.uf2`), SPI dumps, private LAN IPs, MAC addresses, serial numbers, UUIDs or personal home paths.
- Use Australian English spelling in all prose, documentation and commit messages.

:::see-also
- [[reference/cli]]
- [[reference/kernel-and-system]]
:::
