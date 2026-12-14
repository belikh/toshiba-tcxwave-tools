"""Toshiba TCxWave ACPI WMI, DS0001 BMOF decoder, and EEPROM 0x54 VPD/settings reader."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .smbus import EEPROM_I2C_ADDR, SMBusDevice

WMI_GUIDS: Dict[str, Tuple[str, str, int]] = {
    "924de19c-6a54-468d-9018-fb59bf95c4dc": ("TGCS_BiosSetting", "A0", 98),
    "b8f824f9-93b9-44b2-a3b7-e4ca3ff99e74": ("TGCS_SetBiosSetting", "A1", 1),
    "c985d874-8d30-4aaa-93ba-ff785094ff16": ("TGCS_Authentication", "A2", 1),
    "53b993b9-d415-4ab8-aa84-7468fd0e74d4": ("TGCS_SetBiosPassword", "A3", 1),
    "9e67c9e8-ae6a-4214-997b-a8acdd097c27": ("TGCS_LoadDefaultSettings", "A4", 1),
    "689b63de-505c-43f1-9b89-c542e1ead5b2": ("TGCS_ClearPassword", "A5", 1),
    "37024fda-c6ed-4566-b6c4-9570f745736d": ("TGCS_GetItemValue", "A6", 1),
    "05901221-d566-11d1-b2f0-00a0c9062910": ("WMI_BMOF", "BA", 1),
}

VSEL_TABLES: Dict[int, List[str]] = {
    0: ["Disabled", "Enabled"],
    1: ["Enabled", "Disabled"],
    2: ["Disable", "Dummy", "All but keyboard"],
    3: ["Keep Current", "Force BIOS"],
    4: ["Disabled", "Normal", "Loud"],
    5: ["Off", "On"],
    6: [
        "512M", "DUMMY", "64M", "96M", "128M", "160M", "192M", "224M",
        "256M", "288M", "320M", "352M", "384M", "416M", "448M", "480M",
    ],
    7: ["Disabled", "Fixed Time"],
    8: ["S0 State", "S5 State"],
    9: ["128M", "256M", "MAX"],
    10: ["Disabled", "PCI mode"],
    11: ["Disabled", "Enabled", "Auto", "Smart Auto"],
    12: ["Power Off", "Power On", "Last State"],
    13: ["Legacy", "UEFI"],
    14: ["Hard Disk", "CD/DVD", "Usb HDD", "USB CD/DVD", "USB Key", "Usb Floppy", "Network"],
    15: ["Standard", "Customer"],
    16: ["Present", "Not Present", "Not Present in S3"],
    17: ["Always Execute"],
    18: ["Always Execute", "Always Deny", "Allow Execute", "Defer Execute", "Deny Execute", "Query User"],
    19: ["Auto", "EFI Driver"],
    20: ["dummy0", "dummy1", "dummy2"],
    21: [
        "Auto",
        "IO=3F8h & IRQ=4",
        "IO=3F8h & IRQ=(3,4,5,6,7,9,11,12)",
        "IO=2F8h & IRQ=(3,4,5,6,7,9,11,12)",
        "IO=3E8h & IRQ=(3,4,5,6,7,9,11,12)",
        "IO=2E8h & IRQ=(3,4,5,6,7,9,11,12)",
    ],
    22: ["0%", "10%", "20%", "30%", "40%", "50%", "60%", "70%", "80%", "90%", "100%"],
    23: ["Disabled", "Landscape Mode", "Portrait Mode"],
    24: ["Disabled", "MagicPacket", "<F12> Key", "Both"],
    25: ["Disabled", "4690OS", "NON-4690OS"],
    26: ["Automatic", "BlackBerry", "iPodiPhone", "OtherUSBDevices"],
    27: ["Disable", "Enable", "ACOnly", "ACandBattery"],
    28: ["Disable", "ACOnly", "ACandBattery", "Enable"],
    29: ["Disabled", "4690OS", "NON-4690OS"],
    30: [f"{i:X}" for i in range(0xFF)],
    31: ["DoNotLaunch", "UEFIOnly", "LegacyOnly", "LegacyFirst", "UEFIFirst"],
    32: ["LegacyOnly", "UEFIFirst"],
    33: ["StandardSerialPortMode", "IrDAActivpulse16uS", "IrDAActivepulse316bittime", "ASKIRMode"],
    34: ["Off", "On", "Auto"],
    35: ["SATA", "LAN", "SATAAndLAN"],
}

# Authoritative 98-entry TGCSSmi 0xAD op=2 EEPROM 0x410..0x471 schema
TGCSSMI_98_SETTINGS: List[Tuple[int, str, int, str, int]] = [
    (0x410, "Timeout", 0x000, "Setup Prompt Timeout (low byte)", 30),
    (0x411, "Timeout", 0x001, "Setup Prompt Timeout (high byte)", -1),
    (0x412, "PNP0501_0_NV", 0x000, "Serial Port 1 Enable", 0),
    (0x413, "PNP0501_0_NV", 0x001, "Serial Port 1 Settings", 21),
    (0x414, "PNP0501_1_NV", 0x000, "Serial Port 2 Enable", 0),
    (0x415, "PNP0501_1_NV", 0x001, "Serial Port 2 Settings", 21),
    (0x416, "PNP0501_1_NV", 0x002, "Serial Port 2 Mode", 33),
    (0x417, "Setup", 0x0D3, "Power Serial (Port 1)", 0),
    (0x418, "Setup", 0x0D4, "Power Serial (Port 2)", 0),
    (0x419, "Setup", 0x045, "2x20 Panel Brightness", 22),
    (0x41A, "Setup", 0x046, "Panel Brightness", 22),
    (0x41B, "Setup", 0x03C, "Boot Logo", 23),
    (0x41C, "Setup", 0x0D8, "Log System Boot Event", 0),
    (0x41D, "Setup", 0x000, "Bootup NumLock State", 5),
    (0x41E, "Setup", 0x03A, "Checkpoints Display", 0),
    (0x41F, "Setup", 0x03B, "POST Display Messaging", 0),
    (0x420, "Setup", 0xE43, "Halt on All but Keyboard", 2),
    (0x421, "Setup", 0x0DD, "Wake system with Fixed Time", 7),
    (0x422, "Setup", 0x0DE, "Wake up hour", -1),
    (0x423, "Setup", 0x0DF, "Wake up minute", -1),
    (0x424, "Setup", 0x0E0, "Wake up second", -1),
    (0x425, "Setup", 0x0E1, "Wake up minute increase", -1),
    (0x426, "Setup", 0xE36, "CSM Support", 0),
    (0x427, "Setup", 0xE37, "Option ROM Messages", 3),
    (0x428, "Setup", 0x4C0, "DVMT Pre-Allocated", 6),
    (0x429, "Setup", 0x425, "Aperture Size", 9),
    (0x42A, "Setup", 0x038, "Onboard LAN / PXE Control", 1),
    (0x42B, "Setup", 0x03D, "Overall Control (Front CP)", 0),
    (0x42C, "Setup", 0x03E, "Power LED/Button", 34),
    (0x42D, "Setup", 0x03F, "Brightness LEDs/Buttons", 34),
    (0x42E, "Setup", 0x040, "Activity LED", 5),
    (0x42F, "Setup", 0x041, "Activity LED Source", 35),
    (0x430, "Setup", 0x042, "Power LED Brightness", -2),
    (0x431, "Setup", 0x043, "Brightness +/- LED Brightness", -2),
    (0x432, "Setup", 0x044, "Activity LED Brightness", -2),
    (0x433, "Setup", 0xE3C, "Network OpROM Policy", 31),
    (0x434, "Setup", 0xE3D, "Storage OpROM Policy", 31),
    (0x435, "Setup", 0xE3E, "Video OpROM Policy", 31),
    (0x436, "Setup", 0xE3F, "Other PCI Devices OpROM Policy", 32),
    (0x437, "SecureBootSetup", 0x000, "Secure Boot", 0),
    (0x438, "SecureBootSetup", 0x001, "Secure Boot Mode", 15),
    (0x439, "SecureBootSetup", 0x004, "Secure Boot Image Policy (Option ROM)", 18),
    (0x43A, "SecureBootSetup", 0x005, "Secure Boot Image Policy (Removable Media)", 18),
    (0x43B, "SecureBootSetup", 0x006, "Secure Boot Image Policy (Fixed Media)", 18),
    (0x43C, "AMITSESetup", 0x050, "Quiet Boot", 0),
    (0x43D, "Setup", 0x001, "Fast Boot", 0),
    (0x43E, "Setup", 0x003, "VGA Support", 19),
    (0x43F, "Setup", 0x039, "PXE Boot Filter", 25),
    (0x440, "Setup", 0x036, "Alternate Boot Sequence", 24),
    (0x441, "Setup", 0x037, "Boot Other Device", 0),
    (0x442, "Setup", 0xE49, "Boot mode select", 13),
    (0x443, "Setup", 0xE4A, "Legacy Boot Option #1 (low)", 14),
    (0x444, "Setup", 0xE4B, "Legacy Boot Option #1 (high)", -1),
    (0x445, "Setup", 0xE4C, "Legacy Boot Option #2 (low)", 14),
    (0x446, "Setup", 0xE4D, "Legacy Boot Option #2 (high)", -1),
    (0x447, "Setup", 0xE4E, "Legacy Boot Option #3 (low)", 14),
    (0x448, "Setup", 0xE4F, "Legacy Boot Option #3 (high)", -1),
    (0x449, "Setup", 0xE50, "Legacy Boot Option #4 (low)", 14),
    (0x44A, "Setup", 0xE51, "Legacy Boot Option #4 (high)", -1),
    (0x44B, "Setup", 0xE52, "Legacy Boot Option #5 (low)", 14),
    (0x44C, "Setup", 0xE53, "Legacy Boot Option #5 (high)", -1),
    (0x44D, "Setup", 0xE54, "Legacy Boot Option #6 (low)", 14),
    (0x44E, "Setup", 0xE55, "Legacy Boot Option #6 (high)", -1),
    (0x44F, "Setup", 0xE6A, "UEFI Boot Option #1 (low)", 14),
    (0x450, "Setup", 0xE6B, "UEFI Boot Option #1 (high)", -1),
    (0x451, "Setup", 0xE6C, "UEFI Boot Option #2 (low)", 14),
    (0x452, "Setup", 0xE6D, "UEFI Boot Option #2 (high)", -1),
    (0x453, "Setup", 0xE6E, "UEFI Boot Option #3 (low)", 14),
    (0x454, "Setup", 0xE6F, "UEFI Boot Option #3 (high)", -1),
    (0x455, "Setup", 0xE70, "UEFI Boot Option #4 (low)", 14),
    (0x456, "Setup", 0xE71, "UEFI Boot Option #4 (high)", -1),
    (0x457, "Setup", 0xE72, "UEFI Boot Option #5 (low)", 14),
    (0x458, "Setup", 0xE73, "UEFI Boot Option #5 (high)", -1),
    (0x459, "Setup", 0xE74, "UEFI Boot Option #6 (low)", 14),
    (0x45A, "Setup", 0xE75, "UEFI Boot Option #6 (high)", -1),
    (0x45B, "Setup", 0xE35, "Internal Setup Flag (Q0xA7A)", -1),
    (0x45C, "NetworkStackVar", 0x000, "Network Stack", 0),
    (0x45D, "Setup", 0xE27, "USB - 7 Power (S3)", 16),
    (0x45E, "Setup", 0xE28, "USB - 24V F Power (S3)", 16),
    (0x45F, "Setup", 0xE29, "USB - 6 Power (S3)", 16),
    (0x460, "Setup", 0xE2A, "USB - 5 Power (S3)", 16),
    (0x461, "Setup", 0xE2B, "USB - 12V E Power (S3)", 16),
    (0x462, "Setup", 0xE2C, "USB - Side Power (S3)", 16),
    (0x463, "Setup", 0x048, "System Beeper", 4),
    (0x464, "Setup", 0x047, "PC Beep Over Speaker", 0),
    (0x465, "Setup", 0x5DF, "USB - 12V E, 5, 6 Enable", 0),
    (0x466, "Setup", 0x5E0, "USB - 24V F Enable", 0),
    (0x467, "Setup", 0x5EF, "USB - 7 Enable", 0),
    (0x468, "Setup", 0x5E4, "USB - Side Enable", 0),
    (0x469, "Setup", 0x110, "Turbo Mode", 0),
    (0x46A, "Setup", 0x5CA, "Wake on LAN", 0),
    (0x46B, "Setup", 0x5D6, "After Power Failure", 12),
    (0x46C, "Setup", 0x5C6, "PCH LAN Controller", 0),
    (0x46D, "Setup", 0xE2E, "Optimized Performance mode", 0),
    (0x46E, "Setup", 0x049, "MEBx Mode", 0),
    (0x46F, "Setup", 0x0CD, "Intel ME/AMT Functions", 0),
    (0x470, "Setup", 0x5E2, "Dock USB Port", 0),
    (0x471, "Setup", 0x00E, "Security Device Support (TPM)", 0),
]


def decode_setting_value(raw_val: int, vsel_id: int) -> str:
    if vsel_id == -2:
        return f"{raw_val * 10}%" if 1 <= raw_val <= 10 else f"0x{raw_val:02X}"
    if vsel_id == -1:
        return f"{raw_val} (0x{raw_val:02X})"
    opts = VSEL_TABLES.get(vsel_id)
    if opts and 0 <= raw_val < len(opts):
        return opts[raw_val]
    return f"0x{raw_val:02X}"


def decompress_ds0001(data: bytes) -> bytes:
    """Decompress a DMSDOS ``DS\\x00\\x01`` BMOF payload (ACPI ``WQBA``)."""
    if len(data) < 16 or data[0:4] != b"FOMB":
        raise ValueError("Missing FOMB header")
    comp_size, uncomp_size = struct.unpack_from("<II", data, 8)
    ds_pos = data.find(b"DS\x00\x01")
    if ds_pos == -1:
        raise ValueError("Missing DS\\x00\\x01 signature in FOMB payload")
    src = data[ds_pos + 4 : ds_pos + 4 + comp_size]
    out = bytearray()

    bit_buf = 0
    bit_cnt = 0
    pos = 0

    def get_bits(n: int) -> int:
        nonlocal bit_buf, bit_cnt, pos
        while bit_cnt < n:
            if pos >= len(src):
                raise EOFError("Unexpected end of DS0001 compressed stream")
            bit_buf |= src[pos] << bit_cnt
            bit_cnt += 8
            pos += 1
        val = bit_buf & ((1 << n) - 1)
        bit_buf >>= n
        bit_cnt -= n
        return val

    while len(out) < uncomp_size:
        tag = get_bits(2)
        if tag == 2:
            out.append(get_bits(7))
            continue
        if tag == 1:
            out.append(get_bits(7) | 0x80)
            continue
        if tag == 0:
            off = get_bits(6)
        else:
            if get_bits(1) == 0:
                off = get_bits(8) + 64
            else:
                raw = get_bits(12)
                if raw == 0xFFF:
                    continue
                off = raw + 320
        k = 0
        while get_bits(1) == 0:
            k += 1
            if k > 16:
                raise ValueError("Corrupt DS0001 length prefix")
        length = 2 if k == 0 else ((1 << k) + get_bits(k) + 1)
        if off == 0 or off > len(out):
            raise ValueError(f"Invalid LZ back-reference offset {off} at output {len(out)}")
        for _ in range(length):
            if len(out) >= uncomp_size:
                break
            out.append(out[-off])
    return bytes(out)


def extract_bmof_strings(bmof: bytes) -> List[str]:
    found: List[str] = []
    seen = set()
    i = 0
    n = len(bmof)
    while i + 6 < n:
        if 0x20 <= bmof[i] <= 0x7E and bmof[i + 1] == 0:
            j = i
            chars: List[str] = []
            while j + 1 < n and 0x20 <= bmof[j] <= 0x7E and bmof[j + 1] == 0:
                chars.append(chr(bmof[j]))
                j += 2
            s = "".join(chars)
            if len(s) >= 4 and s not in seen and any(c.isalpha() for c in s):
                seen.add(s)
                found.append(s)
            i = j + 2
        else:
            i += 1
    return found


def enumerate_wmi_devices() -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    wmi_root = Path("/sys/bus/wmi/devices")
    if not wmi_root.exists():
        return found
    for entry in sorted(wmi_root.iterdir()):
        guid = entry.name[:36].lower()
        if guid in WMI_GUIDS:
            cls_name, obj_id, expected_inst = WMI_GUIDS[guid]
            inst_count = None
            inst_p = entry / "instance_count"
            if inst_p.exists():
                try:
                    inst_count = int(inst_p.read_text(encoding="ascii").strip())
                except (OSError, ValueError):
                    pass
            found.append({
                "device": entry.name,
                "guid": guid,
                "class": cls_name,
                "object_id": obj_id,
                "instance_count": inst_count,
                "expected_instances": expected_inst,
                "has_bmof": (entry / "bmof").exists(),
            })
    return found


def read_eeprom_settings(bus: int) -> Dict[str, Any]:
    """Read and decode all 98 mirrored BIOS settings from EEPROM 0x54 (0x400..0x471)."""
    with SMBusDevice(bus, EEPROM_I2C_ADDR) as dev:
        hdr = dev.read_16bit_eeprom(0x400, 2)
        vals = dev.read_16bit_eeprom(0x410, len(TGCSSMI_98_SETTINGS))
    count, stored_csum = hdr[0], hdr[1]
    calc_csum = sum(vals[:count]) & 0xFF
    items = []
    for idx, (ee_addr, var, off, name, vsel_id) in enumerate(TGCSSMI_98_SETTINGS):
        raw_v = vals[idx]
        items.append({
            "index": idx,
            "eeprom": f"0x{ee_addr:03X}",
            "variable": f"{var}+0x{off:03X}",
            "name": name,
            "raw": raw_v,
            "decoded": decode_setting_value(raw_v, vsel_id),
        })
    return {
        "bus": bus,
        "count_byte_0x400": count,
        "checksum_0x401": f"0x{stored_csum:02X}",
        "checksum_calculated": f"0x{calc_csum:02X}",
        "checksum_valid": stored_csum == calc_csum,
        "items": items,
    }


def read_vpd_summary(bus: int, show_identifiers: bool = False) -> Dict[str, Any]:
    """Read-only summary of EEPROM 0x54 VPD (0x00..0x3F) + checksum at 0x3FF.

    Serial numbers and UUIDs are redacted by default unless ``show_identifiers=True``.
    """
    with SMBusDevice(bus, EEPROM_I2C_ADDR) as dev:
        vpd_block = dev.read_16bit_eeprom(0x000, 0x400)
    csum_ok = (sum(vpd_block) & 0xFF) == 0
    model = vpd_block[0x00:0x07].decode("ascii", errors="replace").strip("\x00 ")
    serial = vpd_block[0x07:0x10].decode("ascii", errors="replace").strip("\x00 ")
    uuid_bytes = vpd_block[0x10:0x20]
    out: Dict[str, Any] = {
        "bus": bus,
        "address": f"0x{EEPROM_I2C_ADDR:02X}",
        "vpd_checksum_byte_0x3ff": f"0x{vpd_block[0x3FF]:02X}",
        "vpd_checksum_valid": csum_ok,
        "model": model,
    }
    if show_identifiers:
        out["serial"] = serial
        out["uuid_hex"] = uuid_bytes.hex()
    else:
        out["serial"] = "<redacted; pass --show-identifiers to display>"
        out["uuid_hex"] = "<redacted; pass --show-identifiers to display>"
    return out
