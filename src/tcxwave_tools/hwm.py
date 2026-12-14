"""Nuvoton NCT6793D Hardware Monitor, dual backlights, SmartFan IV, and CMOS helper."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

SIO_INDEX_PORT = 0x2E
SIO_DATA_PORT = 0x2F
NCT6793D_HWM_INDEX = 0x0A25
NCT6793D_HWM_DATA = 0x0A26
NCT6793D_BANK_REG = 0x4E
NCT6793D_CHIP_ID_EXPECTED = 0xD121

STD_CMOS_INDEX = 0x70
STD_CMOS_DATA = 0x71
CMOS_BEEPER = 0x66              # bits [2:1] = Setup+0x48 System Beeper
CMOS_2X20_LEVEL = 0x6E          # Setup+0x45 (0..10)
CMOS_ACTIVITY_SOURCE = 0x6F     # Setup+0x41 (0=SATA, 1=LAN, 2=SATA+LAN)

UPPER_CMOS_INDEX = 0x72
UPPER_CMOS_DATA = 0x73
CMOS_BRIGHTNESS_LEVEL = 0xB0    # CM30: 0..10
CMOS_BRIGHTNESS_MIN = 0xB1      # CM31: ACPI floor PWM (0x2D)
CMOS_BRIGHTNESS_MAX = 0xB2      # CM32: ACPI ceiling PWM (0xFF)


def calc_bios_main_backlight_pwm(level: int) -> int:
    """BIOS/SMM formula (75 Setup Q0x2726, 216 TGCSGPISMI, 267 CrbDxe)."""
    if not 0 <= level <= 10:
        raise ValueError("Main panel brightness level must be between 0 and 10")
    return ((level + 1) * 255) // 11


def calc_acpi_main_backlight_pwm(
    level: int, floor_pwm: int = 0x2D, max_pwm: int = 0xFF
) -> int:
    """ACPI DSDT runtime interpolation formula (221 DSDT 0x165A0)."""
    if not 0 <= level <= 10:
        raise ValueError("Main panel brightness level must be between 0 and 10")
    if level == 10:
        return max_pwm & 0xFF
    return (floor_pwm + ((max_pwm - floor_pwm) // 10) * level) & 0xFF


def calc_lcd2x20_backlight_pwm(level: int) -> int:
    """2x20 customer display backlight formula (75 Setup Q0x2725, Bank 8 Reg 0x09)."""
    if not 0 <= level <= 10:
        raise ValueError("2x20 panel brightness level must be between 0 and 10")
    return (level * 255) // 10


class PortIO:
    """Minimal Linux ``/dev/port`` accessor for Super I/O, HWM, and CMOS."""

    def __init__(self, writable: bool = False) -> None:
        self.writable = writable
        self.fd: Optional[int] = None

    def __enter__(self) -> "PortIO":
        flags = os.O_RDWR if self.writable else os.O_RDONLY
        self.fd = os.open("/dev/port", flags)
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def inb(self, port: int) -> int:
        assert self.fd is not None
        return os.pread(self.fd, 1, port)[0]

    def outb(self, port: int, val: int) -> None:
        assert self.fd is not None
        if not self.writable:
            raise PermissionError("PortIO opened read-only")
        os.pwrite(self.fd, bytes([val & 0xFF]), port)


class Nct6793dHwm:
    """Inspector and guarded writer for NCT6793D HWM and CMOS registers."""

    @staticmethod
    def _read_banked(io: PortIO, bank: int, reg: int) -> int:
        io.outb(NCT6793D_HWM_INDEX, NCT6793D_BANK_REG)
        io.outb(NCT6793D_HWM_DATA, bank & 0xFF)
        io.outb(NCT6793D_HWM_INDEX, reg & 0xFF)
        return io.inb(NCT6793D_HWM_DATA)

    @staticmethod
    def _write_banked(io: PortIO, bank: int, reg: int, val: int) -> None:
        io.outb(NCT6793D_HWM_INDEX, NCT6793D_BANK_REG)
        io.outb(NCT6793D_HWM_DATA, bank & 0xFF)
        io.outb(NCT6793D_HWM_INDEX, reg & 0xFF)
        io.outb(NCT6793D_HWM_DATA, val & 0xFF)

    @staticmethod
    def _read_cmos(io: PortIO, index_port: int, data_port: int, reg: int) -> int:
        io.outb(index_port, reg & 0xFF)
        return io.inb(data_port)

    @classmethod
    def read_status(cls) -> Dict[str, Any]:
        with PortIO(writable=True) as io:
            io.outb(SIO_INDEX_PORT, 0x87)
            io.outb(SIO_INDEX_PORT, 0x87)
            io.outb(SIO_INDEX_PORT, 0x20)
            id_hi = io.inb(SIO_DATA_PORT)
            io.outb(SIO_INDEX_PORT, 0x21)
            id_lo = io.inb(SIO_DATA_PORT)
            io.outb(SIO_INDEX_PORT, 0xAA)
            chip_id = (id_hi << 8) | id_lo

            # Save current HWM bank and restore orig_bank when done
            io.outb(NCT6793D_HWM_INDEX, NCT6793D_BANK_REG)
            orig_bank = io.inb(NCT6793D_HWM_DATA)
            try:
                main_pwm = cls._read_banked(io, 3, 0x09)
                lcd2x20_mode = cls._read_banked(io, 8, 0x02)
                lcd2x20_pwm = cls._read_banked(io, 8, 0x09)
                fan_mode = cls._read_banked(io, 2, 0x02)
                fan_pwm = cls._read_banked(io, 2, 0x09)
                sf4_temps = [cls._read_banked(io, 2, r) for r in range(0x21, 0x27)]
                sf4_pwms = [cls._read_banked(io, 2, r) for r in range(0x27, 0x2D)]
                peci_tjmax = cls._read_banked(io, 7, 0x09)
                peci_temp = cls._read_banked(io, 7, 0x20)
            finally:
                io.outb(NCT6793D_HWM_INDEX, NCT6793D_BANK_REG)
                io.outb(NCT6793D_HWM_DATA, orig_bank)

            cmos_lvl = cls._read_cmos(io, UPPER_CMOS_INDEX, UPPER_CMOS_DATA, CMOS_BRIGHTNESS_LEVEL)
            cmos_min = cls._read_cmos(io, UPPER_CMOS_INDEX, UPPER_CMOS_DATA, CMOS_BRIGHTNESS_MIN)
            cmos_max = cls._read_cmos(io, UPPER_CMOS_INDEX, UPPER_CMOS_DATA, CMOS_BRIGHTNESS_MAX)
            cmos_66 = cls._read_cmos(io, STD_CMOS_INDEX, STD_CMOS_DATA, CMOS_BEEPER)
            cmos_6e = cls._read_cmos(io, STD_CMOS_INDEX, STD_CMOS_DATA, CMOS_2X20_LEVEL)
            cmos_6f = cls._read_cmos(io, STD_CMOS_INDEX, STD_CMOS_DATA, CMOS_ACTIVITY_SOURCE)

        beeper_modes = {0: "Disabled", 1: "Normal", 2: "Loud"}
        act_sources = {0: "SATA", 1: "LAN", 2: "SATAAndLAN"}
        beeper_val = (cmos_66 >> 1) & 0x03

        return {
            "chip_id": f"0x{chip_id:04X}",
            "chip_match_nct6793d": chip_id == NCT6793D_CHIP_ID_EXPECTED,
            "hwm_ports": f"0x{NCT6793D_HWM_INDEX:04X}/0x{NCT6793D_HWM_DATA:04X}",
            "main_lcd_backlight": {
                "bank": 3,
                "reg": "0x09",
                "pwm_raw": main_pwm,
                "pwm_hex": f"0x{main_pwm:02X}",
                "duty_pct": round(main_pwm * 100.0 / 255.0, 1),
                "cmos_0xb0_level": cmos_lvl,
                "cmos_0xb1_acpi_floor": f"0x{cmos_min:02X}",
                "cmos_0xb2_acpi_max": f"0x{cmos_max:02X}",
            },
            "customer_2x20_backlight": {
                "bank": 8,
                "reg": "0x09",
                "mode_reg_0x02": f"0x{lcd2x20_mode:02X}",
                "pwm_raw": lcd2x20_pwm,
                "pwm_hex": f"0x{lcd2x20_pwm:02X}",
                "duty_pct": round(lcd2x20_pwm * 100.0 / 255.0, 1),
                "std_cmos_0x6e_level": cmos_6e,
            },
            "smartfan_iv": {
                "bank": 2,
                "reg_0x02_mode": f"0x{fan_mode:02X}",
                "reg_0x09_pwm": fan_pwm,
                "temp_points_c": sf4_temps,
                "pwm_points_raw": sf4_pwms,
            },
            "peci": {
                "bank": 7,
                "tjmax_c": peci_tjmax,
                "temp_c": peci_temp,
            },
            "platform_cmos": {
                "std_cmos_0x66_raw": f"0x{cmos_66:02X}",
                "beeper_mode": beeper_modes.get(beeper_val, f"0x{beeper_val:X}"),
                "std_cmos_0x6f_raw": f"0x{cmos_6f:02X}",
                "activity_led_source": act_sources.get(cmos_6f, f"0x{cmos_6f:02X}"),
            },
        }

    @classmethod
    def write_pwm(cls, bank: int, reg: int, pwm_val: int) -> None:
        if not 0 <= pwm_val <= 255:
            raise ValueError("PWM value must be 0..255")
        with PortIO(writable=True) as io:
            io.outb(NCT6793D_HWM_INDEX, NCT6793D_BANK_REG)
            orig_bank = io.inb(NCT6793D_HWM_DATA)
            try:
                cls._write_banked(io, bank, reg, pwm_val)
            finally:
                io.outb(NCT6793D_HWM_INDEX, NCT6793D_BANK_REG)
                io.outb(NCT6793D_HWM_DATA, orig_bank)
