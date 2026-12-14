"""Offline Toshiba TCxWave 6140-E45 SPI/BIOS image inspector (FIT, IFD, Setup offsets)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Dict, List, Optional

IFD_SIGNATURE = b"\x5a\xa5\xf0\x0f"
FIT_HEADER_SIG = b"_FIT_   "

# Verified Setup UEFI variable (VarStoreId 0x1, size 0xEB8) key offsets
SETUP_OFFSETS: Dict[int, Dict[str, Any]] = {
    0x000: {"name": "Bootup NumLock State", "values": {0: "Off", 1: "On"}},
    0x03A: {"name": "Checkpoints Display", "values": {0: "Disabled", 1: "Enabled"}},
    0x03B: {"name": "POST Display Messaging (USB 2x20)", "values": {0: "Disabled", 1: "Enabled"}},
    0x03C: {"name": "Boot Logo", "values": {0: "Disabled", 1: "Landscape", 2: "Portrait"}},
    0x03D: {"name": "Control Panel Overall Control", "values": {0: "Disabled", 1: "Enabled"}},
    0x03E: {"name": "Power LED/Button", "values": {0: "Off", 1: "On", 2: "Auto"}},
    0x03F: {"name": "Brightness LEDs/Buttons", "values": {0: "Off", 1: "On", 2: "Auto"}},
    0x040: {"name": "Activity LED", "values": {0: "Off", 1: "On"}},
    0x041: {"name": "Activity LED Source", "values": {0: "SATA", 1: "LAN", 2: "SATA and LAN"}},
    0x042: {"name": "Power LED Brightness", "range": "1..10 (10%..100%)"},
    0x043: {"name": "Brightness +/- LED Brightness", "range": "1..10 (10%..100%)"},
    0x044: {"name": "Activity LED Brightness", "range": "1..10 (10%..100%)"},
    0x045: {"name": "2x20 Panel Brightness", "range": "0..10 (0%..100%, Bank 8 Reg 0x09)"},
    0x046: {"name": "Main Panel Brightness", "range": "0..10 (0%..100%, Bank 3 Reg 0x09)"},
    0x047: {"name": "PC Beep Over Speaker", "values": {0: "Disabled", 1: "Enabled"}},
    0x048: {"name": "System Beeper", "values": {0: "Disabled", 1: "Normal", 2: "Loud"}},
    0x0D3: {"name": "Power Serial Port 1", "values": {0: "Disabled", 1: "Enabled"}},
    0x0D4: {"name": "Power Serial Port 2", "values": {0: "Disabled", 1: "Enabled"}},
    0x294: {"name": "Setup Access Gate 1 (Q0xA6D unlock)", "values": {0: "Locked", 1: "Unlocked"}},
    0x295: {"name": "Setup Access Gate 2 (Q0xAF0 unlock)", "values": {0: "Locked", 1: "Unlocked"}},
    0xE27: {"name": "USB - 7 Power (S3)", "values": {0: "Present", 1: "Not Present", 2: "Not Present in S3"}},
    0xE28: {"name": "USB - 24V F Power (S3)", "values": {0: "Present", 1: "Not Present", 2: "Not Present in S3"}},
    0xE29: {"name": "USB - 6 Power (S3)", "values": {0: "Present", 1: "Not Present", 2: "Not Present in S3"}},
    0xE2A: {"name": "USB - 5 Power (S3)", "values": {0: "Present", 1: "Not Present", 2: "Not Present in S3"}},
    0xE2B: {"name": "USB - 12V E Power (S3)", "values": {0: "Present", 1: "Not Present", 2: "Not Present in S3"}},
    0xE2C: {"name": "USB - Side Power (S3)", "values": {0: "Present", 1: "Not Present", 2: "Not Present in S3"}},
    0xE2E: {"name": "Optimized Performance mode (8W/12W RAPL)", "values": {0: "Disabled (full TDP)", 1: "Enabled (8W/12W)"}},
}


def parse_ifd(data: bytes) -> Optional[Dict[str, Any]]:
    """Parse Intel Flash Descriptor (IFD) region map if present at offset 0x10."""
    if len(data) < 0x1000 or data[0x10:0x14] != IFD_SIGNATURE:
        return None
    flmap0, flmap1, flmap2 = struct.unpack_from("<III", data, 0x14)
    frba = ((flmap0 >> 16) & 0xFF) << 4
    fcba = (flmap0 & 0xFF) << 4
    nr = ((flmap0 >> 24) & 0x07) + 1
    region_names = ["Descriptor", "BIOS", "ME", "GbE", "PDR", "DevExp1", "BIOS2", "EC"]
    regions: Dict[str, Any] = {}
    for i in range(min(nr, len(region_names))):
        reg = struct.unpack_from("<I", data, frba + i * 4)[0]
        base = (reg & 0x7FFF) << 12
        limit = (((reg >> 16) & 0x7FFF) << 12) | 0xFFF
        if base <= limit:
            regions[region_names[i]] = {
                "base": f"0x{base:08X}",
                "limit": f"0x{limit:08X}",
                "size_bytes": limit - base + 1,
            }
    return {
        "flmap0": f"0x{flmap0:08X}",
        "flmap1": f"0x{flmap1:08X}",
        "flmap2": f"0x{flmap2:08X}",
        "fcba": f"0x{fcba:04X}",
        "frba": f"0x{frba:04X}",
        "regions": regions,
    }


def parse_fit(bios_region: bytes) -> Dict[str, Any]:
    """Parse Intel Firmware Interface Table (FIT) from a BIOS region (16 MiB or 32 MiB)."""
    size = len(bios_region)
    if size < 0x10000:
        raise ValueError("BIOS image too small for FIT pointer at -0x40")
    fit_ptr = struct.unpack_from("<I", bios_region, size - 0x40)[0]
    top_4g_offset = 0x100000000 - fit_ptr
    if top_4g_offset <= 0 or top_4g_offset > size:
        return {"fit_pointer": f"0x{fit_ptr:08X}", "valid": False, "reason": "FIT pointer outside image"}
    file_off = size - top_4g_offset
    if bios_region[file_off : file_off + 8] != FIT_HEADER_SIG:
        return {
            "fit_pointer": f"0x{fit_ptr:08X}",
            "file_offset": f"0x{file_off:08X}",
            "valid": False,
            "reason": "Missing _FIT_ signature",
        }
    count = struct.unpack_from("<I", bios_region, file_off + 8)[0] & 0xFFFFFF
    type_names = {
        0x00: "FIT Header",
        0x01: "Microcode Update",
        0x02: "Startup ACM",
        0x07: "BIOS Startup Module",
        0x0B: "Key Manifest (Boot Guard)",
        0x0C: "Boot Policy Manifest (Boot Guard)",
    }
    entries: List[Dict[str, Any]] = []
    boot_guard_present = False
    for idx in range(count):
        eo = file_off + idx * 16
        if eo + 16 > size:
            break
        addr, sz_rsv, ver, ftype, csum = struct.unpack_from("<QIHBB", bios_region, eo)
        entry_type = ftype & 0x7F
        if entry_type in (0x0B, 0x0C):
            boot_guard_present = True
        entries.append({
            "index": idx,
            "type": f"0x{entry_type:02X}",
            "type_name": type_names.get(entry_type, "Other"),
            "address": f"0x{addr:016X}",
            "size_field": sz_rsv & 0xFFFFFF,
            "version": f"0x{ver:04X}",
            "checksum_valid_bit": bool(ftype & 0x80),
        })
    return {
        "fit_pointer": f"0x{fit_ptr:08X}",
        "file_offset": f"0x{file_off:08X}",
        "valid": True,
        "entry_count": len(entries),
        "boot_guard_present": boot_guard_present,
        "entries": entries,
    }


def inspect_bios_image(path: str) -> Dict[str, Any]:
    """Inspect a local 16 MiB BIOS region or 32 MiB full SPI dump offline (read-only)."""
    data = Path(path).read_bytes()
    out: Dict[str, Any] = {"file": path, "size_bytes": len(data)}
    ifd = parse_ifd(data)
    if ifd is not None:
        out["ifd"] = ifd
        bios_meta = ifd["regions"].get("BIOS")
        if bios_meta:
            b_start = int(bios_meta["base"], 16)
            b_end = int(bios_meta["limit"], 16) + 1
            out["fit"] = parse_fit(data[b_start:b_end])
    else:
        out["ifd"] = None
        out["fit"] = parse_fit(data)
    return out
