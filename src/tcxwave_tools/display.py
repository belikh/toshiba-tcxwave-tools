"""Toshiba TCxWave 6140-E45 2x20 USB HID Customer Display driver & CLI.

Implements the empirically verified ``0f66:4500`` (STM32F103 ``AIP4500``)
Interface 2 (``/dev/hidraw2``, Usage Page ``0xFF45``, Usage ``0x2600``)
23-byte Output Report (``0x2001``) / 8-byte Input Report (``0x2002``) protocol,
including 5x8 custom CGRAM glyphs, 27 advertised / 26 selectable code pages,
software marquee scroll, anti-PA15-reset CGRAM keepalive, and NCT6793D
Bank 8 Reg ``0x09`` (``PWM4``) backlight control.
"""

from __future__ import annotations

import argparse
import json
import os
import select
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .hwm import (
    NCT6793D_BANK_REG,
    NCT6793D_HWM_DATA,
    NCT6793D_HWM_INDEX,
    STD_CMOS_DATA,
    STD_CMOS_INDEX,
    CMOS_2X20_LEVEL,
    Nct6793dHwm,
    calc_lcd2x20_backlight_pwm,
)

TCXWAVE_VID = 0x0F66
TCXWAVE_PID = 0x4500
LCD_INTERFACE_NUM = 2
FW_UPGRADE_INTERFACE_NUM = 3

OUTPUT_REPORT_LEN = 23
INPUT_REPORT_LEN = 8
LCD_COLS = 20
LCD_ROWS = 2
CURSOR_OFF = 0x28

OP_SYSTEM = 0x00            # 0x20=Status, 0x10=Test, 0x00+0x01=DevInfo; 0x40=RESET (BLOCKED)
OP_CLEAR_LINE1 = 0x01
OP_CLEAR_LINE2 = 0x02
OP_CURSOR_STYLE = 0x10      # 0x00=underline, 0x01=box
OP_CURSOR_MOVE = 0x20       # 0x00..0x27 visible, 0x28=hide
OP_DEFINE_GLYPH = 0x40      # slot 0..7, 8x 5-bit rows (MSB=left, top-to-bottom)
OP_SELECT_CODEPAGE = 0x41
OP_GET_CODEPAGES = 0x42
OP_WRITE_LINE1 = 0x81
OP_WRITE_LINE2 = 0x82

RESP_ACK = 0x01
RESP_STREAM = 0x02
RESP_DEVINFO = 0x10
RESP_NAK = 0x80

CODEPAGES: Dict[int, Tuple[str, str, Optional[str], bool]] = {
    0x00: ("0000", "Default IBM ANPOS (CP998 — blanks ^/~; use cp1252 0x22 for full ASCII)", "ascii", True),
    0x01: ("0897", "CP897 (JIS Katakana — advertised, NAK'd on v1.32/v1.37)", None, False),
    0x02: ("0858", "CP858 (Western European + Euro)", "cp858", True),
    0x03: ("0852", "CP852 (Central European)", "cp852", True),
    0x04: ("0855", "CP855 (Cyrillic)", "cp855", True),
    0x05: ("0857", "CP857 (Turkish)", "cp857", True),
    0x06: ("0862", "CP862 (Hebrew)", "cp862", True),
    0x07: ("0863", "CP863 (Canadian French)", "cp863", True),
    0x08: ("0864", "CP864 (Arabic)", "cp864", True),
    0x09: ("0865", "CP865 (Nordic)", "cp865", True),
    0x0A: ("0808", "CP808 (Cyrillic + Euro)", "cp866", True),
    0x0B: ("0869", "CP869 (Greek)", "cp869", True),
    0x0C: ("0848", "CP848 (Ukrainian + Euro)", "cp1125", True),
    0x0D: ("0860", "CP860 (Portuguese)", "cp860", True),
    0x0E: ("0861", "CP861 (Icelandic)", "cp861", True),
    0x0F: ("0867", "IBM CP867 (Hebrew + Euro + Shekel)", "cp862", True),
    0x10: ("0872", "CP872 (Cyrillic + Euro)", "cp855", True),
    0x11: ("0775", "CP775 (Baltic)", "cp775", True),
    0x1F: ("0437", "CP437 (US PC-8)", "cp437", True),
    0x20: ("1250", "CP1250 (Windows Central European)", "cp1250", True),
    0x21: ("1251", "CP1251 (Windows Cyrillic)", "cp1251", True),
    0x22: ("1252", "CP1252 (Windows Western European)", "cp1252", True),
    0x23: ("1253", "CP1253 (Windows Greek)", "cp1253", True),
    0x24: ("1254", "CP1254 (Windows Turkish)", "cp1254", True),
    0x25: ("1255", "CP1255 (Windows Hebrew)", "cp1255", True),
    0x26: ("1256", "CP1256 (Windows Arabic)", "cp1256", True),
    0x27: ("1257", "CP1257 (Windows Baltic)", "cp1257", True),
}

CODEPAGE_ALIASES: Dict[str, int] = {
    "default": 0x00,
    "ascii": 0x00,
    "0000": 0x00,
    **{f"cp{info[0].lstrip('0') or '0'}": cid for cid, info in CODEPAGES.items()},
    **{info[0]: cid for cid, info in CODEPAGES.items()},
}

GLYPH_PRESETS: Dict[str, Tuple[int, ...]] = {
    "heart": (0x00, 0x0A, 0x1F, 0x1F, 0x0E, 0x04, 0x00, 0x00),
    "degree": (0x06, 0x09, 0x09, 0x06, 0x00, 0x00, 0x00, 0x00),
    "bell": (0x04, 0x0E, 0x0E, 0x0E, 0x1F, 0x00, 0x04, 0x00),
    "check": (0x00, 0x01, 0x03, 0x16, 0x1C, 0x08, 0x00, 0x00),
    "cross": (0x00, 0x1B, 0x0E, 0x04, 0x0E, 0x1B, 0x00, 0x00),
    "arrow-up": (0x04, 0x0E, 0x15, 0x04, 0x04, 0x04, 0x04, 0x00),
    "arrow-down": (0x04, 0x04, 0x04, 0x04, 0x15, 0x0E, 0x04, 0x00),
    "thermometer": (0x04, 0x0A, 0x0A, 0x0E, 0x0E, 0x1F, 0x1F, 0x0E),
    "lock": (0x0E, 0x11, 0x11, 0x1F, 0x1B, 0x1B, 0x1F, 0x00),
    "wifi": (0x00, 0x0E, 0x11, 0x04, 0x0A, 0x00, 0x04, 0x00),
    "battery-full": (0x0E, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x00),
    "battery-low": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x1F, 0x1F, 0x00),
    "smiley": (0x00, 0x0A, 0x0A, 0x00, 0x11, 0x0E, 0x00, 0x00),
    "block-1": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10),
    "block-2": (0x18, 0x18, 0x18, 0x18, 0x18, 0x18, 0x18, 0x18),
    "block-3": (0x1C, 0x1C, 0x1C, 0x1C, 0x1C, 0x1C, 0x1C, 0x1C),
    "block-4": (0x1E, 0x1E, 0x1E, 0x1E, 0x1E, 0x1E, 0x1E, 0x1E),
    "block-5": (0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F),
}


def compute_line_xor(text20: bytes) -> int:
    if len(text20) != LCD_COLS:
        raise ValueError(f"Line payload must be exactly {LCD_COLS} bytes")
    acc = 0
    for b in text20:
        acc ^= b
    return acc & 0xFF


def _pad_report(prefix: bytes) -> bytes:
    if len(prefix) > OUTPUT_REPORT_LEN:
        raise ValueError(f"Report exceeds {OUTPUT_REPORT_LEN} bytes")
    return prefix.ljust(OUTPUT_REPORT_LEN, b"\x00")


def validate_safe_report(report23: bytes) -> None:
    """Enforce hard safety guards on every 23-byte Output Report."""
    if len(report23) != OUTPUT_REPORT_LEN:
        raise ValueError(f"Output report must be {OUTPUT_REPORT_LEN} bytes, got {len(report23)}")
    op, sub = report23[0], report23[1]
    if op == OP_SYSTEM and sub == 0x40:
        raise PermissionError(
            "Blocked dangerous opcode 0x00 0x40 (STM32 NVIC_SystemReset hard reset)"
        )
    if op == 0xA8:
        raise PermissionError("Blocked reserved/factory opcode 0xA8")
    if op == OP_DEFINE_GLYPH and sub > 7:
        raise ValueError(
            f"CGRAM slot {sub} out of safe HD44780 bounds 0..7 "
            "(AIP4500 v1.32/v1.37 firmware lacks a slot >= 8 bounds check)"
        )


def build_status_report() -> bytes:
    return _pad_report(bytes([OP_SYSTEM, 0x20]))


def build_test_report() -> bytes:
    return _pad_report(bytes([OP_SYSTEM, 0x10]))


def build_devinfo_report() -> bytes:
    return _pad_report(bytes([OP_SYSTEM, 0x00, 0x01]))


def build_get_codepages_report() -> bytes:
    return _pad_report(bytes([OP_GET_CODEPAGES, 0x00]))


def build_clear_report(line: int, cursor: int = CURSOR_OFF) -> bytes:
    if line not in (1, 2):
        raise ValueError("line must be 1 or 2")
    if not 0x00 <= cursor <= CURSOR_OFF:
        raise ValueError(f"cursor must be 0x00..0x28, got 0x{cursor:02X}")
    return _pad_report(bytes([OP_CLEAR_LINE1 if line == 1 else OP_CLEAR_LINE2, cursor]))


def build_cursor_move_report(cursor: int) -> bytes:
    if not 0x00 <= cursor <= CURSOR_OFF:
        raise ValueError(f"cursor must be 0x00..0x28, got 0x{cursor:02X}")
    return _pad_report(bytes([OP_CURSOR_MOVE, cursor]))


def build_cursor_style_report(style: str) -> bytes:
    style_map = {"underline": 0x00, "box": 0x01}
    if style not in style_map:
        raise ValueError("Cursor style must be 'underline' or 'box'")
    return _pad_report(bytes([OP_CURSOR_STYLE, style_map[style]]))


def build_select_codepage_report(cp_id: int, force: bool = False) -> bytes:
    if not 0 <= cp_id <= 0xFF:
        raise ValueError("Code page ID must be 0x00..0xFF")
    if not force:
        info = CODEPAGES.get(cp_id)
        if info is None or not info[3]:
            raise ValueError(
                f"Code page 0x{cp_id:02X} is rejected (NAK 0x80) by AIP4500 v1.32/v1.37; "
                "pass --force-id to override"
            )
    return _pad_report(bytes([OP_SELECT_CODEPAGE, cp_id]))


def resolve_codepage(spec: str) -> int:
    key = spec.strip().lower()
    if key in CODEPAGE_ALIASES:
        return CODEPAGE_ALIASES[key]
    try:
        val = int(key, 0)
    except ValueError as exc:
        raise ValueError(f"Unknown code page '{spec}'") from exc
    if not 0 <= val <= 0xFF:
        raise ValueError("Code page ID must be 0x00..0xFF")
    return val


def encode_display_text(
    text: str, encoding: str = "ascii", allow_slot_escapes: bool = True
) -> bytes:
    buf = bytearray()
    i = 0
    n = len(text)
    while i < n and len(buf) < LCD_COLS:
        if (
            allow_slot_escapes
            and i + 2 < n
            and text[i] == "{"
            and text[i + 1] in "01234567"
            and text[i + 2] == "}"
        ):
            buf.append(int(text[i + 1]))
            i += 3
            continue
        try:
            enc = text[i].encode(encoding)
        except UnicodeEncodeError:
            enc = b"?"
        buf.extend(enc[: LCD_COLS - len(buf)])
        i += 1
    if len(buf) < LCD_COLS:
        buf.extend(b" " * (LCD_COLS - len(buf)))
    return bytes(buf[:LCD_COLS])


def build_write_line_report(
    line: int, payload20: bytes, cursor: int = CURSOR_OFF
) -> bytes:
    if line not in (1, 2):
        raise ValueError("line must be 1 or 2")
    if len(payload20) != LCD_COLS:
        raise ValueError(f"Line payload must be {LCD_COLS} bytes, got {len(payload20)}")
    if not 0x00 <= cursor <= CURSOR_OFF:
        raise ValueError(f"cursor must be 0x00..0x28, got 0x{cursor:02X}")
    op = OP_WRITE_LINE1 if line == 1 else OP_WRITE_LINE2
    return bytes([op, cursor]) + payload20 + bytes([compute_line_xor(payload20)])


def build_scroll_frames(
    line: int,
    text: str,
    encoding: str = "ascii",
    pad_spaces: int = 4,
    cursor: int = CURSOR_OFF,
) -> List[bytes]:
    if line not in (1, 2):
        raise ValueError("line must be 1 or 2")
    raw = bytearray()
    for ch in text:
        try:
            raw.extend(ch.encode(encoding))
        except UnicodeEncodeError:
            raw.extend(b"?")
    if len(raw) <= LCD_COLS:
        return [build_write_line_report(line, bytes(raw).ljust(LCD_COLS, b" "), cursor)]
    ring = bytes(raw) + (b" " * max(1, pad_spaces))
    ext = ring + ring[:LCD_COLS]
    return [
        build_write_line_report(line, ext[i : i + LCD_COLS], cursor)
        for i in range(len(ring))
    ]


def parse_glyph_art(art: str) -> bytes:
    sep = "\n" if "\n" in art else ","
    raw_rows = [r for r in art.split(sep) if r != ""]
    if not 1 <= len(raw_rows) <= 8:
        raise ValueError(f"ASCII-art glyph must have 1..8 rows, got {len(raw_rows)}")
    rows: List[int] = []
    for r_idx, row_str in enumerate(raw_rows):
        if len(row_str) != 5:
            raise ValueError(f"Row {r_idx} must be exactly 5 characters wide: {row_str!r}")
        val = 0
        for ch in row_str:
            val <<= 1
            if ch in "#*1Xx@":
                val |= 1
            elif ch in "._0 ":
                pass
            else:
                raise ValueError(f"Invalid pixel character {ch!r} in row {r_idx}")
        rows.append(val)
    while len(rows) < 8:
        rows.append(0x00)
    return bytes(rows)


def parse_glyph_hex(hex_spec: str) -> bytes:
    cleaned = hex_spec.strip()
    if "," in cleaned or " " in cleaned:
        parts = [p for p in cleaned.replace(",", " ").split() if p]
        vals = [int(p, 16) for p in parts]
    else:
        if cleaned.lower().startswith("0x"):
            cleaned = cleaned[2:]
        if len(cleaned) != 16:
            raise ValueError("Contiguous glyph hex must be 16 hex digits (8 bytes)")
        vals = [int(cleaned[i : i + 2], 16) for i in range(0, 16, 2)]
    if len(vals) != 8:
        raise ValueError(f"Glyph must specify exactly 8 row bytes, got {len(vals)}")
    for idx, v in enumerate(vals):
        if not 0x00 <= v <= 0x1F:
            raise ValueError(f"Row {idx} value 0x{v:02X} exceeds 5-bit width (0x00..0x1F)")
    return bytes(vals)


def render_glyph_preview(rows: bytes) -> List[str]:
    return ["".join("#" if (b & (1 << bit)) else "." for bit in range(4, -1, -1)) for b in rows]


def build_define_glyph_report(slot: int, rows: bytes) -> bytes:
    if not 0 <= slot <= 7:
        raise ValueError("CGRAM slot must be between 0 and 7")
    if len(rows) != 8:
        raise ValueError("CGRAM glyph must be exactly 8 row bytes")
    for idx, b in enumerate(rows):
        if b > 0x1F:
            raise ValueError(f"Row {idx} byte 0x{b:02X} exceeds 5-bit mask 0x1F")
    return _pad_report(bytes([OP_DEFINE_GLYPH, slot]) + rows)


def decode_devinfo_response(resp: bytes) -> Dict[str, Any]:
    if len(resp) != INPUT_REPORT_LEN:
        raise ValueError(f"Expected {INPUT_REPORT_LEN}-byte response, got {len(resp)}")
    model_names = {0x01: "2x20 LCD"}
    disp_types = {0x00: "LCD", 0x01: "VFD"}
    return {
        "raw_hex": resp.hex(" "),
        "status_byte": f"0x{resp[0]:02X}",
        "ack": bool(resp[0] & RESP_ACK),
        "devinfo_flag": bool(resp[0] & RESP_DEVINFO),
        "device_class": f"0x{resp[1]:02X}",
        "model_id": f"0x{resp[2]:02X}",
        "model": model_names.get(resp[2], f"Unknown (0x{resp[2]:02X})"),
        "command_set_version": resp[4],
        "display_type": disp_types.get(resp[5], f"Unknown (0x{resp[5]:02X})"),
    }


def decode_codepages_stream(packets: Sequence[bytes]) -> Dict[str, Any]:
    payload = bytearray()
    for pkt in packets:
        if len(pkt) != INPUT_REPORT_LEN:
            raise ValueError(f"Expected {INPUT_REPORT_LEN}-byte packet, got {len(pkt)}")
        payload.extend(pkt[1:8])
    if not payload:
        raise ValueError("Empty code page stream")
    declared_len = payload[0]
    body = bytes(payload[1 : 1 + declared_len])
    entries: List[Dict[str, Any]] = []
    for i in range(0, len(body) - 2, 3):
        cp_id = body[i]
        bcd_str = f"{body[i + 1]:02x}{body[i + 2]:02x}"
        meta = CODEPAGES.get(cp_id)
        entries.append({
            "id": f"0x{cp_id:02X}",
            "bcd": bcd_str,
            "name": meta[1] if meta else f"CP{bcd_str}",
            "selectable_v137": meta[3] if meta else None,
        })
    return {
        "packet_count": len(packets),
        "declared_bytes": declared_len,
        "entry_count": len(entries),
        "entries": entries,
    }


def _read_sysfs_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return None


def is_forbidden_hidraw(dev_path: str) -> Optional[str]:
    """Return a refusal reason if ``dev_path`` maps to Interface 3 (Usage 0xA000)."""
    name = Path(dev_path).name
    sys_hr = Path("/sys/class/hidraw") / name / "device"
    if not sys_hr.exists():
        return None
    try:
        rdesc = (sys_hr / "report_descriptor").read_bytes()
        if b"\x0a\x00\xa0" in rdesc:
            return "HID report descriptor advertises Usage 0xA000 (Firmware Upgrade Interface)"
    except OSError:
        pass
    try:
        resolved = sys_hr.resolve()
        for parent in [resolved, *resolved.parents]:
            inum_p = parent / "bInterfaceNumber"
            if inum_p.exists():
                if _read_sysfs_text(inum_p) == f"{FW_UPGRADE_INTERFACE_NUM:02x}":
                    return "USB Interface 03 is the Firmware Upgrade Interface (hard-blocked)"
                break
    except OSError:
        pass
    return None


def discover_displays() -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    usb_root = Path("/sys/bus/usb/devices")
    if not usb_root.exists():
        return found
    for dev_dir in sorted(usb_root.iterdir()):
        vid_s = _read_sysfs_text(dev_dir / "idVendor")
        pid_s = _read_sysfs_text(dev_dir / "idProduct")
        if vid_s is None or pid_s is None:
            continue
        try:
            vid, pid = int(vid_s, 16), int(pid_s, 16)
        except ValueError:
            continue
        if (vid, pid) != (TCXWAVE_VID, TCXWAVE_PID):
            continue
        interfaces: List[Dict[str, Any]] = []
        lcd_node: Optional[str] = None
        for hr in sorted(dev_dir.glob(f"{dev_dir.name}:*/**/hidraw/hidraw*")):
            iface_dir = hr.parents[2]
            inum = _read_sysfs_text(iface_dir / "bInterfaceNumber")
            istr = _read_sysfs_text(iface_dir / "interface")
            node = f"/dev/{hr.name}"
            blocked = is_forbidden_hidraw(node)
            interfaces.append({
                "node": node,
                "interface_number": inum,
                "interface_string": istr,
                "blocked": blocked,
            })
            if inum == f"{LCD_INTERFACE_NUM:02x}" and blocked is None:
                lcd_node = node
        found.append({
            "usb_path": dev_dir.name,
            "vid_pid": f"{vid:04x}:{pid:04x}",
            "manufacturer": _read_sysfs_text(dev_dir / "manufacturer"),
            "product": _read_sysfs_text(dev_dir / "product"),
            "bcd_device": _read_sysfs_text(dev_dir / "bcdDevice"),
            "lcd_hidraw": lcd_node,
            "interfaces": interfaces,
        })
    return found


def resolve_lcd_hidraw(override: Optional[str]) -> str:
    if override:
        reason = is_forbidden_hidraw(override)
        if reason:
            raise PermissionError(f"Refusing to open {override}: {reason}")
        return override
    for d in discover_displays():
        if d.get("lcd_hidraw"):
            return str(d["lcd_hidraw"])
    raise RuntimeError(
        "Could not auto-detect TCxWave 0f66:4500 Interface 2 (/dev/hidraw*); "
        "specify --device /dev/hidrawN"
    )


class HidrawDisplay:
    """Safe Linux ``/dev/hidrawN`` client for TCxWave 0f66:4500 If 2 (2x20 LCD)."""

    def __init__(self, device: str, timeout: float = 0.5) -> None:
        reason = is_forbidden_hidraw(device)
        if reason:
            raise PermissionError(f"Refusing to open {device}: {reason}")
        self.device = device
        self.timeout = timeout
        self.fd: Optional[int] = None

    def __enter__(self) -> "HidrawDisplay":
        self.fd = os.open(self.device, os.O_RDWR | os.O_NONBLOCK)
        self.drain_stale()
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def drain_stale(self, window_sec: float = 0.015) -> List[bytes]:
        assert self.fd is not None
        drained: List[bytes] = []
        deadline = time.monotonic() + window_sec
        while time.monotonic() < deadline:
            r, _, _ = select.select([self.fd], [], [], 0.005)
            if not r:
                break
            try:
                pkt = os.read(self.fd, 64)
                if pkt:
                    drained.append(pkt)
            except BlockingIOError:
                break
        return drained

    def _read_packet(self, timeout: Optional[float] = None) -> bytes:
        assert self.fd is not None
        wait = self.timeout if timeout is None else timeout
        r, _, _ = select.select([self.fd], [], [], wait)
        if not r:
            raise TimeoutError(f"Timed out waiting for 8-byte IN report on {self.device}")
        return os.read(self.fd, 64)

    def transact(self, report23: bytes) -> Tuple[bytes, float]:
        assert self.fd is not None
        validate_safe_report(report23)
        t0 = time.monotonic()
        written = os.write(self.fd, b"\x00" + report23)
        if written != OUTPUT_REPORT_LEN + 1:
            raise IOError(f"Short hidraw write: {written}/{OUTPUT_REPORT_LEN + 1} bytes")
        resp = self._read_packet()
        return resp, (time.monotonic() - t0) * 1000.0

    def transact_stream(self, report23: bytes, max_packets: int = 32) -> Tuple[List[bytes], float]:
        assert self.fd is not None
        validate_safe_report(report23)
        t0 = time.monotonic()
        written = os.write(self.fd, b"\x00" + report23)
        if written != OUTPUT_REPORT_LEN + 1:
            raise IOError(f"Short hidraw write: {written}/{OUTPUT_REPORT_LEN + 1} bytes")
        packets: List[bytes] = []
        for _ in range(max_packets):
            pkt = self._read_packet()
            packets.append(pkt)
            if pkt and ((pkt[0] & RESP_ACK) or (pkt[0] & RESP_NAK)):
                break
        return packets, (time.monotonic() - t0) * 1000.0


def read_backlight_status() -> Dict[str, Any]:
    fd = os.open("/dev/port", os.O_RDWR)
    try:
        os.pwrite(fd, bytes([NCT6793D_BANK_REG]), NCT6793D_HWM_INDEX)
        orig_bank = os.pread(fd, 1, NCT6793D_HWM_DATA)[0]
        try:
            os.pwrite(fd, bytes([NCT6793D_BANK_REG]), NCT6793D_HWM_INDEX)
            os.pwrite(fd, bytes([8]), NCT6793D_HWM_DATA)
            os.pwrite(fd, bytes([0x02]), NCT6793D_HWM_INDEX)
            mode = os.pread(fd, 1, NCT6793D_HWM_DATA)[0]
            os.pwrite(fd, bytes([0x09]), NCT6793D_HWM_INDEX)
            pwm = os.pread(fd, 1, NCT6793D_HWM_DATA)[0]
        finally:
            os.pwrite(fd, bytes([NCT6793D_BANK_REG]), NCT6793D_HWM_INDEX)
            os.pwrite(fd, bytes([orig_bank]), NCT6793D_HWM_DATA)
        os.pwrite(fd, bytes([CMOS_2X20_LEVEL]), STD_CMOS_INDEX)
        cmos_6e = os.pread(fd, 1, STD_CMOS_DATA)[0]
    finally:
        os.close(fd)
    return {
        "register": "NCT6793D Bank 8 Reg 0x09 (PWM4)",
        "bank8_mode_reg_0x02": f"0x{mode:02X}",
        "pwm_raw": pwm,
        "pwm_hex": f"0x{pwm:02X}",
        "duty_pct": round(pwm * 100.0 / 255.0, 1),
        "std_cmos_0x6e_level": cmos_6e,
    }


def load_glyph_table(path: str) -> Dict[int, bytes]:
    """Load a JSON mapping of CGRAM slots ``0..7`` to preset names, ASCII art, or hex."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Glyph config file must be a JSON object mapping slot '0'..'7' to glyph")
    table: Dict[int, bytes] = {}
    for k, v in data.items():
        slot = int(k)
        if not 0 <= slot <= 7:
            raise ValueError(f"Invalid CGRAM slot {slot} in {path}")
        if isinstance(v, str) and v in GLYPH_PRESETS:
            table[slot] = bytes(GLYPH_PRESETS[v])
        elif isinstance(v, str) and ("," in v or "\n" in v):
            table[slot] = parse_glyph_art(v)
        elif isinstance(v, str):
            table[slot] = parse_glyph_hex(v)
        else:
            raise ValueError(f"Unsupported glyph value for slot {slot}: {v!r}")
    return table


def _parse_cursor_arg(val: Optional[str]) -> int:
    if val is None or val.strip().lower() in ("off", "hide", "none"):
        return CURSOR_OFF
    c = int(val, 0)
    if not 0x00 <= c <= CURSOR_OFF:
        raise ValueError("Cursor position must be 0..39 (0x00..0x27) or 'off' (0x28)")
    return c


def register_subcommands(sub: argparse._SubParsersAction) -> None:
    """Attach display subcommands to an argparse subparser group."""
    sub.add_parser("devices", help="List detected 0f66:4500 USB interfaces and hidraw nodes")

    p_info = sub.add_parser("info", help="Query status (0x00 0x20) and device info (0x00 0x00 0x01)")
    p_info.add_argument("--test", action="store_true", help="Also run self-test query (0x00 0x10)")

    p_cps = sub.add_parser("codepages", help="Query supported code page list (0x42 0x00)")
    p_cps.add_argument("--offline", action="store_true", help="Show verified static 27-entry table")

    p_cp = sub.add_parser("codepage", help="Select active code page (0x41, dry-run by default)")
    p_cp.add_argument("page", help="Code page name (e.g. default, cp437, cp1252) or hex ID")
    p_cp.add_argument("--force-id", action="store_true", help="Allow IDs known to NAK on v1.32/v1.37")
    p_cp.add_argument("--write", action="store_true", help="Transmit command to live hardware")
    p_cp.add_argument("--dry-run", action="store_true", help="Preview report without writing (default)")

    p_wr = sub.add_parser("write", help="Write Line 1/2 text (0x81/0x82, supports {0}..{7} CGRAM)")
    p_wr.add_argument("--line1", type=str, default=None)
    p_wr.add_argument("--line2", type=str, default=None)
    p_wr.add_argument("--raw-line1-hex", type=str, default=None)
    p_wr.add_argument("--raw-line2-hex", type=str, default=None)
    p_wr.add_argument("--encoding", type=str, default="ascii")
    p_wr.add_argument("--no-escapes", action="store_true")
    p_wr.add_argument("--cursor", type=str, default="off")
    p_wr.add_argument("--write", action="store_true")
    p_wr.add_argument("--dry-run", action="store_true")

    p_clr = sub.add_parser("clear", help="Clear Line 1, Line 2, or both (0x01/0x02)")
    p_clr.add_argument("--line", choices=["1", "2", "both"], default="both")
    p_clr.add_argument("--cursor", type=str, default="off")
    p_clr.add_argument("--write", action="store_true")
    p_clr.add_argument("--dry-run", action="store_true")

    p_cur = sub.add_parser("cursor", help="Move cursor (0x20) and/or set style (0x10)")
    p_cur.add_argument("--off", action="store_true")
    p_cur.add_argument("--pos", type=int, default=None)
    p_cur.add_argument("--row", type=int, default=None)
    p_cur.add_argument("--col", type=int, default=None)
    p_cur.add_argument("--style", choices=["underline", "box"], default=None)
    p_cur.add_argument("--write", action="store_true")
    p_cur.add_argument("--dry-run", action="store_true")

    p_scr = sub.add_parser("scroll", help="Software horizontal marquee on Line 1 or 2")
    p_scr.add_argument("text")
    p_scr.add_argument("--line", type=int, choices=[1, 2], default=1)
    p_scr.add_argument("--encoding", type=str, default="ascii")
    p_scr.add_argument("--pad", type=int, default=4)
    p_scr.add_argument("--delay-ms", type=float, default=150.0)
    p_scr.add_argument("--cycles", type=int, default=1)
    p_scr.add_argument("--no-clear", action="store_true")
    p_scr.add_argument("--write", action="store_true")
    p_scr.add_argument("--dry-run", action="store_true")

    p_gl = sub.add_parser("glyph", help="Define a 5x8 custom CGRAM character in slot 0..7 (0x40)")
    p_gl.add_argument("--slot", type=int, default=None)
    p_gl.add_argument("--preset", type=str, default=None)
    p_gl.add_argument("--art", type=str, default=None)
    p_gl.add_argument("--hex", type=str, default=None)
    p_gl.add_argument("--list-presets", action="store_true")
    p_gl.add_argument("--write", action="store_true")
    p_gl.add_argument("--dry-run", action="store_true")

    p_ka = sub.add_parser(
        "keepalive",
        help="Anti-PA15-reset keepalive daemon: periodically refreshes CGRAM glyphs",
    )
    p_ka.add_argument("--glyph-config", type=str, default=None, help="JSON map of slots 0..7 to preset/art/hex")
    p_ka.add_argument("--interval", type=float, default=15.0, help="Refresh interval in seconds (default 15, <25 s PA15 reset)")
    p_ka.add_argument("--iterations", type=int, default=0, help="Stop after N refreshes (0 = run until SIGINT/SIGTERM)")
    p_ka.add_argument("--codepage", type=str, default=None, help="Optional code page to re-assert on each cycle")
    p_ka.add_argument("--write", action="store_true")
    p_ka.add_argument("--dry-run", action="store_true")

    p_demo = sub.add_parser("demo", help="Reversible custom-font + text smoke test")
    p_demo.add_argument("--hold", type=float, default=0.0)
    p_demo.add_argument("--no-restore", action="store_true")
    p_demo.add_argument("--write", action="store_true")
    p_demo.add_argument("--dry-run", action="store_true")

    sub.add_parser("backlight", help="Read NCT6793D Bank 8 Reg 0x09 (PWM4) and Standard CMOS 0x6E")

    p_bl = sub.add_parser("backlight-set", help="Set 2x20 backlight PWM via NCT6793D Bank 8 Reg 0x09")
    p_bl.add_argument("--level", type=int, default=None)
    p_bl.add_argument("--raw", type=lambda x: int(x, 0), default=None)
    p_bl.add_argument("--write", action="store_true")
    p_bl.add_argument("--dry-run", action="store_true")


def dispatch_command(args: argparse.Namespace) -> Dict[str, Any]:
    cmd = getattr(args, "display_command", None) or args.command
    device = getattr(args, "device", None)
    timeout = getattr(args, "timeout", 0.5)

    if cmd == "devices":
        return {"devices": discover_displays()}

    if cmd == "info":
        dev = resolve_lcd_hidraw(device)
        with HidrawDisplay(dev, timeout=timeout) as disp:
            st_resp, st_ms = disp.transact(build_status_report())
            di_resp, di_ms = disp.transact(build_devinfo_report())
            out: Dict[str, Any] = {
                "device": dev,
                "status": {"raw_hex": st_resp.hex(" "), "ack": bool(st_resp[0] & RESP_ACK), "latency_ms": round(st_ms, 2)},
                "device_info": {**decode_devinfo_response(di_resp), "latency_ms": round(di_ms, 2)},
            }
            if args.test:
                t_resp, t_ms = disp.transact(build_test_report())
                out["self_test"] = {"raw_hex": t_resp.hex(" "), "ack": bool(t_resp[0] & RESP_ACK), "latency_ms": round(t_ms, 2)}
        return out

    if cmd == "codepages":
        if args.offline:
            return {
                "source": "offline-static-table",
                "entries": [
                    {"id": f"0x{cid:02X}", "bcd": info[0], "name": info[1], "selectable_v137": info[3]}
                    for cid, info in sorted(CODEPAGES.items())
                ],
            }
        dev = resolve_lcd_hidraw(device)
        with HidrawDisplay(dev, timeout=timeout) as disp:
            pkts, ms = disp.transact_stream(build_get_codepages_report())
        decoded = decode_codepages_stream(pkts)
        decoded["device"] = dev
        decoded["latency_ms"] = round(ms, 2)
        return decoded

    if cmd == "codepage":
        cp_id = resolve_codepage(args.page)
        report = build_select_codepage_report(cp_id, force=args.force_id)
        meta = CODEPAGES.get(cp_id)
        plan: Dict[str, Any] = {
            "action": "codepage",
            "codepage_id": f"0x{cp_id:02X}",
            "name": meta[1] if meta else f"Custom (0x{cp_id:02X})",
            "report_hex": report.hex(" "),
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        dev = resolve_lcd_hidraw(device)
        with HidrawDisplay(dev, timeout=timeout) as disp:
            resp, ms = disp.transact(report)
        plan.update({
            "device": dev,
            "applied": True,
            "response_hex": resp.hex(" "),
            "ack": bool(resp[0] & RESP_ACK),
            "nak": bool(resp[0] & RESP_NAK),
            "latency_ms": round(ms, 2),
        })
        return plan

    if cmd == "clear":
        cur = _parse_cursor_arg(args.cursor)
        lines = [1, 2] if args.line == "both" else [int(args.line)]
        reports = [build_clear_report(ln, cur) for ln in lines]
        plan = {
            "action": "clear",
            "lines": lines,
            "cursor": f"0x{cur:02X}",
            "reports_hex": [r.hex(" ") for r in reports],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        dev = resolve_lcd_hidraw(device)
        responses = []
        with HidrawDisplay(dev, timeout=timeout) as disp:
            for r in reports:
                resp, ms = disp.transact(r)
                responses.append({"hex": resp.hex(" "), "ack": bool(resp[0] & RESP_ACK), "latency_ms": round(ms, 2)})
        plan.update({"device": dev, "applied": True, "responses": responses})
        return plan

    if cmd == "cursor":
        reports = []
        if args.style is not None:
            reports.append(build_cursor_style_report(args.style))
        if args.off:
            reports.append(build_cursor_move_report(CURSOR_OFF))
        elif args.row is not None or args.col is not None:
            row = 0 if args.row is None else args.row
            col = 0 if args.col is None else args.col
            if row not in (0, 1) or not 0 <= col < LCD_COLS:
                raise ValueError("Row must be 0..1 and col must be 0..19")
            reports.append(build_cursor_move_report(row * LCD_COLS + col))
        elif args.pos is not None:
            reports.append(build_cursor_move_report(_parse_cursor_arg(str(args.pos))))
        if not reports:
            raise ValueError("Specify --off, --pos, --row/--col, and/or --style")
        plan = {"action": "cursor", "reports_hex": [r.hex(" ") for r in reports], "applied": False}
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        dev = resolve_lcd_hidraw(device)
        responses = []
        with HidrawDisplay(dev, timeout=timeout) as disp:
            for r in reports:
                resp, ms = disp.transact(r)
                responses.append({"hex": resp.hex(" "), "ack": bool(resp[0] & RESP_ACK), "latency_ms": round(ms, 2)})
        plan.update({"device": dev, "applied": True, "responses": responses})
        return plan

    if cmd == "write":
        if args.line1 is None and args.line2 is None and args.raw_line1_hex is None and args.raw_line2_hex is None:
            raise ValueError("Specify --line1, --line2, --raw-line1-hex, or --raw-line2-hex")
        cur = _parse_cursor_arg(args.cursor)
        wreports: List[Tuple[int, bytes]] = []
        if args.raw_line1_hex is not None:
            b1 = bytes.fromhex(args.raw_line1_hex.replace(" ", ""))
            wreports.append((1, build_write_line_report(1, b1.ljust(LCD_COLS, b" ")[:LCD_COLS], cur)))
        elif args.line1 is not None:
            b1 = encode_display_text(args.line1, encoding=args.encoding, allow_slot_escapes=not args.no_escapes)
            wreports.append((1, build_write_line_report(1, b1, cur)))
        if args.raw_line2_hex is not None:
            b2 = bytes.fromhex(args.raw_line2_hex.replace(" ", ""))
            wreports.append((2, build_write_line_report(2, b2.ljust(LCD_COLS, b" ")[:LCD_COLS], cur)))
        elif args.line2 is not None:
            b2 = encode_display_text(args.line2, encoding=args.encoding, allow_slot_escapes=not args.no_escapes)
            wreports.append((2, build_write_line_report(2, b2, cur)))
        plan = {
            "action": "write",
            "encoding": args.encoding,
            "cursor": f"0x{cur:02X}",
            "frames": [{"line": ln, "report_hex": r.hex(" ")} for ln, r in wreports],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        dev = resolve_lcd_hidraw(device)
        responses = []
        with HidrawDisplay(dev, timeout=timeout) as disp:
            for ln, r in wreports:
                resp, ms = disp.transact(r)
                responses.append({"line": ln, "hex": resp.hex(" "), "ack": bool(resp[0] & RESP_ACK), "latency_ms": round(ms, 2)})
        plan.update({"device": dev, "applied": True, "responses": responses})
        return plan

    if cmd == "scroll":
        frames = build_scroll_frames(args.line, args.text, encoding=args.encoding, pad_spaces=args.pad)
        plan = {
            "action": "scroll",
            "method": "software-marquee (AIP4500 has no hardware scroll opcode)",
            "line": args.line,
            "frame_count": len(frames),
            "cycles": args.cycles,
            "delay_ms": args.delay_ms,
            "sample_frames_hex": [f.hex(" ") for f in frames[:3]],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to animate on live hardware"
            return plan
        dev = resolve_lcd_hidraw(device)
        sent = 0
        with HidrawDisplay(dev, timeout=timeout) as disp:
            for _ in range(args.cycles):
                for frame in frames:
                    disp.transact(frame)
                    sent += 1
                    if args.delay_ms > 0:
                        time.sleep(args.delay_ms / 1000.0)
            if not args.no_clear:
                disp.transact(build_clear_report(args.line, CURSOR_OFF))
        plan.update({"device": dev, "applied": True, "frames_sent": sent, "cleared": not args.no_clear})
        return plan

    if cmd == "glyph":
        if args.list_presets:
            return {
                "presets": {
                    name: {"hex": bytes(rows).hex(" "), "preview": render_glyph_preview(bytes(rows))}
                    for name, rows in sorted(GLYPH_PRESETS.items())
                }
            }
        if args.slot is None:
            raise ValueError("Specify --slot 0..7 (or --list-presets)")
        if args.preset:
            if args.preset not in GLYPH_PRESETS:
                raise ValueError(f"Unknown preset '{args.preset}'; use --list-presets")
            rows = bytes(GLYPH_PRESETS[args.preset])
        elif args.art:
            rows = parse_glyph_art(args.art)
        elif args.hex:
            rows = parse_glyph_hex(args.hex)
        else:
            raise ValueError("Specify one of --preset, --art, or --hex")
        report = build_define_glyph_report(args.slot, rows)
        plan = {
            "action": "glyph",
            "slot": args.slot,
            "rows_hex": rows.hex(" "),
            "preview_5x8": render_glyph_preview(rows),
            "report_hex": report.hex(" "),
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to upload glyph to CGRAM"
            return plan
        dev = resolve_lcd_hidraw(device)
        with HidrawDisplay(dev, timeout=timeout) as disp:
            resp, ms = disp.transact(report)
        plan.update({"device": dev, "applied": True, "response_hex": resp.hex(" "), "ack": bool(resp[0] & RESP_ACK), "latency_ms": round(ms, 2)})
        return plan

    if cmd == "keepalive":
        if args.interval <= 0:
            raise ValueError("--interval must be positive")
        glyphs = (
            load_glyph_table(args.glyph_config)
            if args.glyph_config
            else {
                0: bytes(GLYPH_PRESETS["heart"]),
                1: bytes(GLYPH_PRESETS["degree"]),
                2: bytes(GLYPH_PRESETS["check"]),
                3: bytes(GLYPH_PRESETS["thermometer"]),
            }
        )
        cycle_reports: List[Tuple[str, bytes]] = []
        if args.codepage is not None:
            cp_id = resolve_codepage(args.codepage)
            cycle_reports.append((f"codepage[0x{cp_id:02X}]", build_select_codepage_report(cp_id)))
        for slot, rows in sorted(glyphs.items()):
            cycle_reports.append((f"glyph[{slot}]", build_define_glyph_report(slot, rows)))
        plan = {
            "action": "keepalive",
            "interval_seconds": args.interval,
            "iterations": args.iterations,
            "cycle_reports": [{"name": nm, "report_hex": r.hex(" ")} for nm, r in cycle_reports],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = (
                "Dry-run (read-only): pass --write to run anti-PA15-reset CGRAM keepalive "
                "(re-uploads CGRAM slots periodically because AIP4500 resets the LCD via PA15 every ~25-35 s)"
            )
            return plan

        stop = False

        def _handle_sig(_signum: int, _frame: Any) -> None:
            nonlocal stop
            stop = True

        old_int = signal.signal(signal.SIGINT, _handle_sig)
        old_term = signal.signal(signal.SIGTERM, _handle_sig)
        cycles_done = 0
        dev = resolve_lcd_hidraw(device)
        try:
            with HidrawDisplay(dev, timeout=timeout) as disp:
                while not stop:
                    for _, rep in cycle_reports:
                        disp.transact(rep)
                    cycles_done += 1
                    if args.iterations > 0 and cycles_done >= args.iterations:
                        break
                    slept = 0.0
                    while not stop and slept < args.interval:
                        step = min(0.25, args.interval - slept)
                        time.sleep(step)
                        slept += step
        finally:
            signal.signal(signal.SIGINT, old_int)
            signal.signal(signal.SIGTERM, old_term)
        plan.update({"device": dev, "applied": True, "cycles_completed": cycles_done})
        return plan

    if cmd == "demo":
        glyphs_list = [
            (0, "heart", bytes(GLYPH_PRESETS["heart"])),
            (1, "degree", bytes(GLYPH_PRESETS["degree"])),
            (2, "check", bytes(GLYPH_PRESETS["check"])),
            (3, "thermometer", bytes(GLYPH_PRESETS["thermometer"])),
        ]
        steps: List[Tuple[str, bytes]] = [
            (f"glyph[{slot}]={name}", build_define_glyph_report(slot, rows))
            for slot, name, rows in glyphs_list
        ]
        steps.append(("write_line1", build_write_line_report(1, encode_display_text("TCxWave 6140 {0}{2}"), CURSOR_OFF)))
        steps.append(("write_line2", build_write_line_report(2, encode_display_text("CGRAM Test {3} 40{1}C"), CURSOR_OFF)))
        restore_steps = [
            ("restore_cp00", build_select_codepage_report(0x00)),
            ("clear_line1", build_clear_report(1, CURSOR_OFF)),
            ("clear_line2", build_clear_report(2, CURSOR_OFF)),
        ]
        plan = {
            "action": "demo",
            "hold_seconds": args.hold,
            "restore": not args.no_restore,
            "steps": [{"name": nm, "report_hex": r.hex(" ")} for nm, r in steps],
            "restore_steps": [{"name": nm, "report_hex": r.hex(" ")} for nm, r in restore_steps] if not args.no_restore else [],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to execute reversible demo on live hardware"
            return plan
        dev = resolve_lcd_hidraw(device)
        results = []
        with HidrawDisplay(dev, timeout=timeout) as disp:
            for nm, r in steps:
                resp, ms = disp.transact(r)
                results.append({"step": nm, "ack": bool(resp[0] & RESP_ACK), "hex": resp.hex(" "), "latency_ms": round(ms, 2)})
            if args.hold > 0:
                time.sleep(args.hold)
            if not args.no_restore:
                for nm, r in restore_steps:
                    resp, ms = disp.transact(r)
                    results.append({"step": nm, "ack": bool(resp[0] & RESP_ACK), "hex": resp.hex(" "), "latency_ms": round(ms, 2)})
        plan.update({"device": dev, "applied": True, "results": results})
        return plan

    if cmd == "backlight":
        return read_backlight_status()

    if cmd == "backlight-set":
        if args.raw is not None:
            if not 0 <= args.raw <= 255:
                raise ValueError("--raw must be 0..255")
            pwm = args.raw
        elif args.level is not None:
            pwm = calc_lcd2x20_backlight_pwm(args.level)
        else:
            raise ValueError("Specify --level 0..10 or --raw 0..255")
        plan = {
            "action": "backlight-set",
            "register": "NCT6793D Bank 8 Reg 0x09 (PWM4)",
            "level": args.level,
            "pwm_raw": pwm,
            "pwm_hex": f"0x{pwm:02X}",
            "duty_pct": round(pwm * 100.0 / 255.0, 1),
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to NCT6793D Bank 8 Reg 0x09"
            return plan
        Nct6793dHwm.write_pwm(8, 0x09, pwm)
        plan["applied"] = True
        return plan

    raise ValueError(f"Unknown display command: {cmd}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tcxwave-display",
        description="Toshiba TCxWave 6140-E45 2x20 USB HID customer display CLI.",
    )
    parser.add_argument("--device", type=str, default=None)
    parser.add_argument("--timeout", type=float, default=0.5)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    register_subcommands(sub)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = dispatch_command(args)
        print(json.dumps(res, indent=2))
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
