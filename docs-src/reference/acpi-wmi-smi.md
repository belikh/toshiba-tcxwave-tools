---
title: ACPI, WMI, EEPROM and SW SMI reference
summary: TGCSVPDT ACPI table, seven Toshiba WMI classes, SMBus EEPROM 0x54 map, 218 TGCSSmi handlers and SMM security advisories.
order: 60
audience: developers
status: stable
---

Toshiba firmware exposes platform configuration and hardware telemetry through three linked surfaces. These are the `OEM1` (`TGCSVPDT`) ACPI table, seven WMI classes in `221 DSDT`, and nine Software SMI handlers in `218 TGCSSmi` backed by an external 16 KiB SMBus EEPROM at 7-bit address `0x54`.

## ACPI OEM1 table and WMI classes

`111 TGCSACPI` installs the 56-byte `OEM1` table (`OEM_ID = "TGCS  "`, `OEM_TABLE_ID = "TGCSVPDT"`, revision 2), advertising an 8-bit System I/O Generic Address Structure at port `0xB2` and Software SMI command `0xAC`.

`221 DSDT` (`\_SB_.WMI1`, `PNP0C14:00`) publishes seven Toshiba WMI classes decoded from the `WQBA` BMOF (`05901221-D566-11D1-B2F0-00A0C9062910`, 1,631 B DMSDOS `DS\x00\x01` decompressing to 10,800 B):

| Obj ID | GUID | Inst | WMI Class and ACPI Method |
| --- | --- | --- | --- |
| `A0` | `924DE19C-6A54-468D-9018-FB59BF95C4DC` | 98 | `TGCS_BiosSetting` (`WQA0`) reads `EE[0x410 + idx]` |
| `A1` | `B8F824F9-93B9-44B2-A3B7-E4CA3FF99E74` | 1 | `TGCS_SetBiosSetting` (`WMA1`) updates `EE[0x410+]` and checksum |
| `A2` | `C985D874-8D30-4AAA-93BA-FF785094FF16` | 1 | `TGCS_Authentication` (`WMA2`) verifies password via `EE[0x560..]` |
| `A3` | `53B993B9-D415-4AB8-AA84-7468FD0E74D4` | 1 | `TGCS_SetBiosPassword` (`WMA3`) updates `"urp"` (op 3) or `"adp"` (op 4) |
| `A4` | `9E67C9E8-AE6A-4214-997B-A8ACDD097C27` | 1 | `TGCS_LoadDefaultSettings` (`WMA4`) sets CMOS `CM2E` reload flag |
| `A5` | `689B63DE-505C-43F1-9B89-C542E1EAD5B2` | 1 | `TGCS_ClearPassword` (`WMA5`) clears `"urp"` (op 8) or `"adp"` (op 9) |
| `A6` | `37024FDA-C6ED-4566-B6C4-9570F745736D` | 1 | `TGCS_GetItemValue` (`WMA6`) looks up setting name in DSDT `ITEM` |

:::warning Stock DSDT ITEM index divergence
`_WDG` declares 98 `TGCS_BiosSetting` instances and `TGCSSmi 0xAD op=2` populates 98 bytes at `EE[0x410..0x471]` (`EE[0x400] = 0x62`). Stock `221 DSDT` `ITEM` contains only 63 entries and diverges starting at index 7 (`ITEM[7]` is `PanelBrightness`, whereas `EE[0x417]` holds `Setup+0xD3` and `PanelBrightness` lives at `EE[0x41A]`, index 10). Always use the 98-entry `TGCSSmi` layout when reading EEPROM `0x54` directly.
:::

## SMBus EEPROM 0x54 memory map

The on-board 24C64+ EEPROM (`i801_smbus` 7-bit `0x54`, 8-bit `0xA8`, write-protect on PCH GPIO `0xFDAF04A8` bit 0) uses 16-bit addressing: write `(offset >> 8)` as command and `(offset & 0xFF)` as data via SMBus Write Byte Data, then read sequentially with bare SMBus Receive Byte.

| Offset Range | Size | Contents |
| --- | --- | --- |
| `0x0000..0x003F` | 64 B | [[term:VPD]]: model (`6140E45`), unit serial, RFC 4122 little-endian UUID and SKU (read at POST by `114 WriteSMBios`) |
| `0x03FF` | 1 B | 8-bit two's-complement VPD checksum over `0x0000..0x03FE` |
| `0x0400..0x0401` | 2 B | WMI BIOS setting count (`0x62` = 98) and 8-bit additive checksum of `0x0410..0x0471` |
| `0x0410..0x0471` | 98 B | Mirrored UEFI BIOS settings (`Setup`, `Timeout`, `PNP0501_*`, `SecureBootSetup`, `AMITSESetup`, `NetworkStackVar`) |
| `0x0500..0x0528` | 41 B | Mirrored User password block (`AMITSESetup+0x00`, `op=3`/`op=8`) |
| `0x0530..0x0558` | 41 B | Mirrored Administrator password block (`AMITSESetup+0x28`, `op=4`/`op=9`) |
| `0x0560..0x0587` | 40 B | WMI authentication scratch buffer (`WMA2`) |
| `0x1010..0x27FF` | ~6 KiB | Persistent HWM and boot event-log ring |
| `0x2800..0x37FF` | 4 KiB | 16 raw 256 B OEM pages accessible via `SMI 0xAC` |

`tcxwave-ctl` hard-blocks all reads and writes to the password region (`0x0500..0x0587`).

## 218 TGCSSmi software SMI handlers

| SW SMI | RVA | Function |
| --- | --- | --- |
| `0xAC` | `0x0F84` | VPD, ELOG and raw EEPROM `0x54` command dispatcher (reads caller `RBX`/`EBX` pointer) |
| `0xAD` | `0x1218` | WMI/EEPROM `0x54` bridge (`op 0..9` via Upper CMOS `0xA9..0xAD`) |
| `0xC2` | `0x1578` | No-op stub (`xor eax, eax; ret`) |
| `0xC3` | `0x157C` | Clears NCT6793D HWM SMI status (`Bank 0 0x41/42`, `Bank 4 0x50`) |
| `0xC4` | `0x15D4` | Checks SMBus `HST_STS` bit 6, clears five HWM SMI status registers, logs alerts |
| `0xC5` | `0x1844` | Clears `LDN 0x08` WDT status (`CRF7` bit 4), programmes timeout (`CRF6`), updates telemetry |
| `0xC6` | `0x1A84` | Updates `0x164`-byte `ELOG` runtime ACPI NVS buffer from Upper CMOS `0x4E`/`0x4F` |
| `0xC7` | `0x1D44` | Persists `ELOG` buffer to UEFI NVRAM variable `ELOG` (`7DF1EF64-4F7E-481B-9A3B-D22AF091FD52`) |
| `0xCA` | `0x1DD0` | Zeroes `ELOG` buffer and clears Upper CMOS `0x4E`/`0x4F` |

## 4690 OS Dump Button mailbox (DPAD)

SMBIOS Type 11 OEM strings (`262 DAF4BF89`) publish `TGCSDUMP:0x40200000` and `TGCS4690:0x40200001`. `267 CrbDxe` reserves and zeroes physical `0x40200000..0x40200004`. Holding Power and Bright- for 3 seconds then tapping Bright+ queues `'t'` (`0x74`): `216 TGCSGPISMI` sets `0x40200000 = 1`, and `221 DSDT` invokes `Notify(\_SB.SLPB, 0x80)` if `0x40200001` contains `"4690"`. On Linux, `0x40200001` stays zero so the GPE handler is inert.

## Defensive SMM security advisories

Static disassembly of `218 TGCSSmi` (identical in `XEKT230` and `XEKT270`) identified three firmware defects:

1. **Missing SMRAM pointer validation in `SMI 0xAC` (`0x0F84..0x1214`):** The handler reads caller `RBX`/`EBX` via `SmmCpu->ReadSaveState(0x2C)` and dereferences `[rbx]` for reads and writes without calling `SmmIsBufferOutsideSmmValid()`. Enforce Linux kernel lockdown (`lockdown=integrity`) and restrict `/dev/port` and `CAP_SYS_RAWIO` access.
2. **Hardcoded low-memory pointer `(VOID*)0x90` in `SMI 0xAD op=2` (`0x38E7..0x399B`):** `GetVariable(L"PNP0501_0_NV")` and `GetVariable(L"PNP0501_1_NV")` pass hardcoded `0x90` (inside the x86 real-mode IVT) as the destination buffer and copy `[0x90..0x92]` into EEPROM `0x412..0x416`. Avoid invoking `SMI 0xAD op=2` from OS runtime.
3. **Un-incremented loop pointer in `SMI 0xAD op=9` (`0x3845..0x3859`):** Clearing the 40-byte Administrator password slot (`0x530..0x557`) writes `0x00` to `0x530` forty times without incrementing `ebp`, leaving `0x531..0x557` intact. Clear Administrator passwords through BIOS Setup.

:::see-also
- [[concepts/bios-and-firmware]]
- [[reference/nct6793d-registers]]
:::
