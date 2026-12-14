---
title: BIOS and firmware architecture
summary: AMI Aptio V flash layout, Dual-BIOS reality, Boot Guard status, Setup IFR gates and XEKT230 to XEKT270 changes on the TCxWave 6140-E45.
order: 20
audience: developers
status: draft
---

The TCxWave 6140-E45 boots AMI Aptio V firmware (`TGCSPOSS1`) from a single 32 MiB SPI NOR flash chip. Both Macronix (`MX25L25635F` / `MX25L25645G`) and Winbond (`W25Q256FV`) parts appear in factory units.

## Flash descriptor and region map

The 4 KiB [[term:IFD]] uses Intel Descriptor v2 layout (`FLMAP0 = 0x00040003`, `FLMAP1 = 0x42100208`, `FLMAP2 = 0x00310330`). Master access permissions are wide open (`FLMSTR0`, `FLMSTR1` and `FLMSTR2` all equal `0xFFFFFF00`).

| Region | Base | Limit | Size | Role |
| --- | --- | --- | --- | --- |
| 0 (IFD) | `0x000000` | `0x000FFF` | 4 KiB | Flash descriptor, soft straps and VSCC table |
| 3 (GbE) | `0x001000` | `0x002FFF` | 8 KiB | Intel I219-LM NIC MAC address and NVM checksums |
| 2 (ME) | `0x003000` | `0xFFFFFF` | 16,372 KiB | Intel [[term:CSME]] 11.8 firmware and AMT |
| 1 (BIOS) | `0x1000000` | `0x1FFFFFF` | 16 MiB | UEFI firmware volumes, NVRAM and microcode |

Regions 4 through 9 are absent (`FLREG = 0x00007FFF`). There is no discrete embedded controller flash region.

The 4-entry VSCC table at `IFD+0xDF0` (`FLUMAP1 = 0x000008DF`) is identical on `XEKT230` and `XEKT270` builds. It lists Adesto/Atmel (`0x00471F`), Winbond 16 MiB (`0x1840EF`), Macronix 32 MiB (`0x1920C2`, `0x20452045`) and Winbond 32 MiB (`0x1940EF`, `0x20252025`).

Only three bytes differ across the 4 KiB descriptor between `XEKT230` (built with Intel FIT `11.0.10.1002`) and `XEKT270` (built with Intel FIT `11.8.79.3722`): `PCHSTRP49` at `0x1C4` (`0x11` vs `0x10`), `PCHSTRP64` at `0x202` (`0x00` vs `0x40`) and `PCHSTRP65` at `0x205` (`0x33` vs `0x32`).

## Dual-BIOS layout reality

The 16 MiB BIOS region is split into a lower 8 MiB half (`0x1000000..0x17FFFFF`) and an upper 8 MiB half (`0x1800000..0x1FFFFFF`). The two halves do not form an active failover mirror.

Disassembly of `115 DualBIOSDxe` (entry `0xB50`) and `219 DualBIOSSmm` (S3/S5 handler `0xD80`, which executes `xor eax, eax; ret`) confirms that both drivers are no-op stubs. The 12-entry AMI `ROML` table (`BIOS+0x6BD81C` and `BIOS+0xEBD81C`) defines the real active map:

| BIOS Offset | SPI Offset | Volume | Role |
| --- | --- | --- | --- |
| `0x000000` | `0x1000000` | `FV0` | Live NVRAM bank A (128 KiB, GC-retired `State = 0xF0` after swap) |
| `0x020000` | `0x1020000` | `FV1` | Live NVRAM bank B (128 KiB, active `State = 0xF8`) |
| `0x050000` | `0x1050000` | `FV3` | Lower DXE mirror (5.69 MiB, inactive `ROML` `Attr = 0x0`) |
| `0x600000` | `0x1600000` | `FV4` | Lower microcode FV (640 KiB; active `_FIT_` on `XEKT270`, erased `0xFF` on `XEKT230`) |
| `0x6A0000` | `0x16A0000` | `FV5` | Lower PEI mirror (1.37 MiB; top `0x17FFFF0` is `nop; nop; jmp $`) |
| `0x800000` | `0x1800000` | `FV6` | Factory-clean NVRAM defaults (`StdDefaults` only, `State = 0xF8`) |
| `0x850000` | `0x1850000` | `FV8` | Active DXE `FV_MAIN` (`ROML` `Attr = 0x620A`, 294 files) |
| `0xE00000` | `0x1E00000` | `FV9` | Upper microcode FV (active `_FIT_` on `XEKT230`; `ROML[1]` mirror on `XEKT270`) |
| `0xEA0000` | `0x1EA0000` | `FV10` | Active PEI `FV_BB` (`ROML` `Attr = 0x660A`, reset vector `0x1FFFFF0`) |

Hardware always starts at `0x1FFFFF0` (physical `0xFFFFFFF0`), jumping into `FV10` (`BFV = 0xFFEA0000`). The lower half top (`0x17FFFF0`) contains an infinite `jmp $` loop (`90 90 E9 FD FF`) and an invalid FIT pointer (`0x17FFFC0 = 0xEEEEEEEE`).

`FV3` and `FV8` are byte-identical across 5.75 MiB except for file `259 414D94AD-998D-47D2-BFCD-4E882241DE32`, the AMI `APTIO_FW_CAPSULE_HEADER` (4,096 B, differing by 1,208 B between populated `FV3` and blank `FV8`). `RomLayoutPei` does not verify capsule signatures on normal cold boot.

## Intel Boot Guard and FIT

Intel Boot Guard is disabled on this platform (`HFSTS6 = 0x00000000`). The active [[term:FIT]] contains six entries: one Type `0x00` header (`_FIT_   `) and five Type `0x01` CPU microcode entries, with zero Key Manifest (`0x0B`) or Boot Policy Manifest (`0x0C`) entries.

| FIT Entry | CPUID | Platform Flags | `XEKT230` Revision | `XEKT270` Revision |
| --- | --- | --- | --- | --- |
| 1 | `0x406E3` (Skylake-U) | `0xC0` | `0xC6` (2018-04-17, `0x18400` B) | `0xDC` (2020-04-27, `0x19800` B) |
| 2 | `0x406E3` | `0xC0` | `0x8A` (2016-04-06) | `0x8A` (unchanged) |
| 3 | `0x406E2` | `0xC0` | `0x28` (2015-04-15) | `0x28` (unchanged) |
| 4 | `0x506E3` | `0x36` | `0x8A` (2016-04-06) | `0x8A` (unchanged) |
| 5 | `0x506E2` | `0x14` | `0x2C` (2015-07-01) | `0x2C` (unchanged) |

On `XEKT230`, `0x1FFFFC0` points to `0xFFE00100` (`FV9`). On `XEKT270`, Toshiba populated both `FV4` and `FV9`, so AMI `GenFit` scanned from offset `0x0` and pointed `0x1FFFFC0` to `0xFF600100` (`FV4`) while keeping identical microcode blobs mirrored at `0x1E00280`.

## XEKT230 to XEKT270 changes

Comparing `XEKT230` (2018-10-16, CSME `11.8.55.3510`) against `XEKT270` (2020-09-29, CSME `11.8.79.3722`) shows 27 changed DXE firmware modules plus the `259` capsule header out of 294 files in `FV3`/`FV8`:

- Major DXE updates: `283 AMITSE` (269,902 B), `281 9CFD802C` (`MEBx-11.0.0.0011`, +512 B), `282 B62EFBBB` (+64 B), `75 Setup` (53,315 B), `112 Bds` (43,337 B), `195 MicrocodeUpdate` (14,818 B), `71 HstiSiliconDxe` (+32 B), `204 KbcEmul` (2,680 B), `169 FlashDriverSmm` (1,480 B) and `147 TcpDxe` (637 B).
- `221 DSDT` changed by 49 bytes: 1 checksum byte plus 24 PCIe IRQ routing renames (`PR00..PR17` to `PD00..PD17`). All WMI, BMOF, `H_EC` and `NV0` blocks are identical.
- Version and timestamp updates: `27 WdtAppDxe`, `76 ACPI`, `89 CsmDxe`, `90 HardwareSignatureEntry`, `116 CapsuleRuntimeDxe`, `163 PostReport`, `164 DcScreen`, `172 PiSmmCpuDxeSmm`, `174 SmmExceptionInfo`, `212 SmiFlash`, `234 StatusCodeDxe`, `238 PcdDxe`, `254 A59A0056` (`$FID`), `255 7B9A0A12`, `258 SecureBootDXE` and `262 DAF4BF89` (static SMBIOS table).
- PEI updates: `1 RomLayoutPei` shrank by 192 bytes (rebasing downstream TE images by `-0xC0`), with substantive updates in `19 $FID`, `23 CapsuleX64`, `24 PcdPeim`, `28 PlatformInitPreMem`, `35 CpuPei`, `36 PlatformInit`, `45 TcgPei`, `52 FsRecovery`, `53 IdeRecovery`, `55 AmiTcgPlatformPeiAfterMem` and `64 Volume Top File`.

All vendor modules (`111 TGCSACPI`, `180 AcpiModeEnable`, `216 TGCSGPISMI`, `218 TGCSSmi`, `267 CrbDxe`, `287 365C62BA`, `292 ToshibaCP`) and all ME/HECI modules (`27 SiInitPreMem`, `41 SiInit`, `68 HeciInit`, `69 MeFwDowngrade`, `32 AmtWrapperDxe`, `122 MePlatformReset`) have zero functional changes between `XEKT230` and `XEKT270`.

Across all 19,257 [[term:IFR]] opcodes in `75 Setup` and all 3,768 bytes (`0xEB8`) of `StdDefaults/Setup`, there are zero semantic differences between `XEKT230` and `XEKT270`.

## Setup variable gates and CrbDxe policy

`75 Setup` stores its main configuration in the `Setup` NVRAM variable (`EC87D643-EBA4-4BB5-A1E5-3F3E36B20DA9`, `0xEB8` bytes, `BS+NV` attributes only).

- **Access Level (`Q0xA6D`):** IFR lines 84 to 91 suppress `"User"` when `Q0xA6D == 0` and suppress `"Administrator"` when `Q0xA6D == 1`. Therefore `0` is Administrator and `1` is User. `GrayOutIf EqIdVal(Q0xA6D, 1)` on `"Optimized Performance mode"` greys it out for User sessions only; an Administrator can toggle it directly in BIOS Setup.
- **Expert Mode double-gate (`Setup+0x294` and `Setup+0x295`):** `"BIOS Menu Expert Mode"` (`Q0x8`, `Setup+0x294`) unlocks roughly 349 hidden [[term:SCU]] options, and is itself hidden by `SuppressIf EqIdVal(Q0xAF0, 0x0)` where `Q0xAF0` maps to `Setup+0x295`. Setting `0x294 = 1` unlocks all hidden menus; setting `0x295 = 1` also unhides the toggle on the Main page.
- **RAPL power throttle (`Setup+0xE2E`):** `267 CrbDxe` constructs `AMI_SETUP_GUID` inline on the stack (`0x1220..0x1264`) and checks `Setup+0xE2E` at `0x167F..0x16B7`. When Enabled (`1`, factory default), it writes `MSR 0x610` with `PL1 = 0x40` (8.0 W) and `PL2 = 0x60` (12.0 W) on a 15.0 W TDP CPU. Because `Setup+0x12A` (Package Power Limit MSR Lock) defaults to `0`, bit 63 stays unlocked for Linux runtime overrides.
- **BIOS Lock (`Setup+0x5D4`):** Defaults to `0x00` (Disabled), leaving `BIOS_CNTL.LE` unset. RTC Lock (`Setup+0x5D3`) defaults to `0x01` (Enabled).

:::see-also
- [[guides/rapl-power-limit]]
- [[guides/bios-upgrade]]
- [[concepts/hardware-architecture]]
:::
