---
title: Upgrade BIOS from XEKT230 to XEKT270
summary: Safe BIOS-region-only upgrade methodology, why CSME must not be transplanted between units and SPI recovery steps.
order: 40
audience: developers
status: draft
---

Upgrading a TCxWave 6140-E45 from `XEKT230` (2018-10-16) to `XEKT270` (2020-09-29) updates CPU microcode from `0x406E3 rev 0xC6` to `rev 0xDC` and applies 27 DXE and PEI module updates. Flash the 16 MiB BIOS region (`0x1000000..0x1FFFFFF`) only, and leave the target unit's IFD, GbE and CSME regions untouched.

:::danger Back up the full 32 MiB SPI flash first
Never write to SPI flash without a double-read, hash-verified 32 MiB backup stored off-device and a 3.3 V external SPI programmer (such as a CH341A with SOIC-8 clip) ready for recovery.
:::

## Why BIOS-region-only is safe and CSME transplant is not

Full binary comparison of `XEKT230` and `XEKT270` establishes four facts:

1. **Zero silicon or HECI changes:** `SiInitPreMem`, `SiInit`, `HeciInit`, `MeFwDowngrade`, `AmtWrapperDxe`, `MePlatformReset` and `MeSmbios` have zero functional changes between `XEKT230` and `XEKT270`. `MEBx 11.0.0.0011` has no hardcoded CSME build floor and works cleanly with CSME `11.8.55.3510`.
2. **Identical Setup schema:** `StdDefaults/Setup` (`0xEB8` B) and all 19,257 IFR opcodes are identical, so preserving the target unit's live NVRAM (`BIOS+0x000000..0x03FFFF`) keeps existing UEFI boot entries intact.
3. **External VPD identity:** Model, serial number, UUID and SKU reside in SMBus EEPROM `0x54` (`114 WriteSMBios`), outside SPI flash. The Ethernet MAC resides in the 8 KiB GbE region (`0x001000..0x002FFF`).
4. **Why CSME must stay untouched:** Both units have closed End-of-Manufacturing (EOM) with PCH-hardware-keyed `MFS` and `IVBP` partitions, plus differing `$FPT` / `PSVN` state (`FIT 11.0` vs `FIT 11.8`). Copying another machine's ME region leaks its AMT identity and risks CSME hangs or 30-minute watchdog resets.

## Upgrade checklist

1. Boot Linux with `iomem=relaxed` (avoid double-kexec). Confirm `flashrom -p internal` detects the chip and shows BIOS Lock (`BIOS_CNTL.BLE`) disabled (`Setup+0x5D4 = 0`).
2. Capture two independent full backups and verify their SHA-256 hashes match:

   ```sh title="Capture verified 32 MiB pre-flash backup"
   sudo flashrom -p internal -r preflash_1.bin
   sudo flashrom -p internal -r preflash_2.bin
   sha256sum preflash_1.bin preflash_2.bin
   ```

3. Stitch the 16 MiB BIOS region (`0x1000000..0x1FFFFFF`) using the target unit's fresh live NVRAM (`BIOS+0x000000..0x03FFFF`) and the donor `XEKT270` code volumes (`BIOS+0x040000..0xFFFFFF`). Verify zero donor serial, MAC or NVRAM strings exist in raw and `uefiextract`-decompressed outputs, and verify FIT `0xFF600100` plus reset vector `0x1FFFFF0`.
4. Flash and verify the BIOS region only:

   ```sh title="Flash and verify BIOS region only"
   sudo flashrom -p internal --ifd -i bios:xe270_bios_only.bin -N -w
   sudo flashrom -p internal --ifd -i bios:xe270_bios_only.bin -N -v
   ```

5. If verification fails, do not reboot. Reflash the BIOS region from `preflash_1.bin` while the system is still running.

## External programmer recovery

If a bad flash prevents POST, disconnect AC power and attach a 3.3 V SPI programmer (such as a CH341A verified at 3.3 V logic) to the 32 MiB SOIC-8 flash chip. Restore your verified 32 MiB `preflash_1.bin` backup.

:::see-also
- [[concepts/bios-and-firmware]]
- [[reference/acpi-wmi-smi]]
:::
