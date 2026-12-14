"""Pure-stdlib Linux SMBus/I2C transport for Intel PCH i2c-i801 adapters."""

from __future__ import annotations

import ctypes
import fcntl
import glob
import os
from pathlib import Path
from typing import Any, Optional

I2C_SLAVE = 0x0703
I2C_SMBUS = 0x0720
I2C_SMBUS_READ = 1
I2C_SMBUS_WRITE = 0
I2C_SMBUS_BYTE = 1
I2C_SMBUS_BYTE_DATA = 2
I2C_SMBUS_WORD_DATA = 3

EEPROM_I2C_ADDR = 0x54
EEPROM_SIZE_BYTES = 0x4000
EEPROM_PASSWORD_START = 0x0500
EEPROM_PASSWORD_END = 0x0588  # exclusive (0x500..0x587)


class _I2cSmbusData(ctypes.Union):
    _fields_ = [
        ("byte", ctypes.c_uint8),
        ("word", ctypes.c_uint16),
        ("block", ctypes.c_uint8 * 34),
    ]


class _I2cSmbusIoctlData(ctypes.Structure):
    _fields_ = [
        ("read_write", ctypes.c_uint8),
        ("command", ctypes.c_uint8),
        ("size", ctypes.c_uint32),
        ("data", ctypes.POINTER(_I2cSmbusData)),
    ]


def find_i801_smbus() -> Optional[int]:
    """Locate the Intel PCH SMBus I801 adapter bus number from sysfs."""
    for name_file in sorted(glob.glob("/sys/bus/i2c/devices/i2c-*/name")):
        try:
            name = Path(name_file).read_text(encoding="ascii", errors="ignore").strip()
        except OSError:
            continue
        if "i801" in name.lower():
            dev = Path(name_file).parent.name
            try:
                return int(dev.split("-")[1])
            except (IndexError, ValueError):
                continue
    return None


def resolve_smbus(bus: Optional[int]) -> int:
    """Resolve an explicit bus number or auto-detect Intel PCH i2c-i801."""
    if bus is not None:
        return bus
    detected = find_i801_smbus()
    if detected is None:
        raise RuntimeError(
            "Could not auto-detect Intel I801 SMBus adapter; specify --bus N "
            "(load i2c-i801 and i2c-dev kernel modules)"
        )
    return detected


class SMBusDevice:
    """Thin stdlib wrapper over Linux ``/dev/i2c-N`` SMBus ioctls."""

    def __init__(self, bus: int, addr: int) -> None:
        self.bus = bus
        self.addr = addr
        self.path = f"/dev/i2c-{bus}"
        self.fd: Optional[int] = None

    def __enter__(self) -> "SMBusDevice":
        self.fd = os.open(self.path, os.O_RDWR)
        fcntl.ioctl(self.fd, I2C_SLAVE, self.addr)
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def receive_byte(self) -> int:
        assert self.fd is not None
        data = _I2cSmbusData()
        args = _I2cSmbusIoctlData(
            read_write=I2C_SMBUS_READ,
            command=0,
            size=I2C_SMBUS_BYTE,
            data=ctypes.pointer(data),
        )
        fcntl.ioctl(self.fd, I2C_SMBUS, args)
        return int(data.byte)

    def write_byte_data(self, command: int, value: int) -> None:
        assert self.fd is not None
        data = _I2cSmbusData()
        data.byte = value & 0xFF
        args = _I2cSmbusIoctlData(
            read_write=I2C_SMBUS_WRITE,
            command=command & 0xFF,
            size=I2C_SMBUS_BYTE_DATA,
            data=ctypes.pointer(data),
        )
        fcntl.ioctl(self.fd, I2C_SMBUS, args)

    def write_word_data(self, command: int, value: int) -> None:
        assert self.fd is not None
        data = _I2cSmbusData()
        data.word = value & 0xFFFF
        args = _I2cSmbusIoctlData(
            read_write=I2C_SMBUS_WRITE,
            command=command & 0xFF,
            size=I2C_SMBUS_WORD_DATA,
            data=ctypes.pointer(data),
        )
        fcntl.ioctl(self.fd, I2C_SMBUS, args)

    def read_16bit_eeprom(self, offset: int, length: int) -> bytes:
        """Read bytes from a 16-bit-addressed SMBus EEPROM (e.g. 0x54).

        Uses pure SMBus transactions compatible with Intel PCH ``i2c-i801``:
        sets the 16-bit pointer via ``write_byte_data(addr_hi, addr_lo)`` and
        reads sequentially with ``receive_byte()``, matching ``TGCSSmi 0x3094``.
        Password/auth slots (``0x0500..0x0587``) are hard-blocked.
        """
        assert self.fd is not None
        if offset < 0 or length < 0 or (offset + length) > EEPROM_SIZE_BYTES:
            raise ValueError("EEPROM offset/length out of 16 KiB range (0x0000..0x3FFF)")
        if offset < EEPROM_PASSWORD_END and (offset + length) > EEPROM_PASSWORD_START:
            raise PermissionError(
                "Refusing to read EEPROM 0x54 password/auth region (0x0500..0x0587)"
            )
        if length == 0:
            return b""
        self.write_byte_data((offset >> 8) & 0xFF, offset & 0xFF)
        return bytes(self.receive_byte() for _ in range(length))
