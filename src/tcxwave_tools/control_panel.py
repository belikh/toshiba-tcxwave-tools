"""ATmega168P Front Control Panel (SMBus 0x20, firmware v3.22) client."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from .smbus import SMBusDevice

CP_I2C_ADDR = 0x20
CP_STALL_SEC = 0.04  # BIOS stalls 30 ms (0x7530 us); use 40 ms margin

# Hard-blocked dangerous opcodes (0x0F bootloader jump, 0xB7 factory flag, 0xB8 POH wipe)
CP_BLOCKED_OPCODES = frozenset({0x0F, 0xB7, 0xB8})


def build_cp_led_opcodes(
    target: str,
    mode: Optional[str] = None,
    level: Optional[int] = None,
) -> List[int]:
    """Compute ATmega168P 0x20 opcodes for LED mode and/or brightness."""
    channels = {
        "power": [0x10],
        "bright+": [0x20],
        "bright-": [0x30],
        "bright": [0x20, 0x30],
        "diag": [0x40],
        "activity": [0x50],
        "aux": [0x60],
        "s5-power": [0x80],
    }
    if target not in channels:
        raise ValueError(f"Unknown LED target: {target}")
    if mode is None and level is None:
        raise ValueError("Specify at least one of --mode or --level")

    opcodes: List[int] = []
    if mode is not None:
        if target == "s5-power":
            raise ValueError("s5-power only supports --level (1..10), not --mode")
        mode_nibble = {"on": 0x0B, "off": 0x0C, "auto": 0x0E}.get(mode)
        if mode_nibble is None:
            raise ValueError(f"Invalid LED mode: {mode}")
        for hi in channels[target]:
            opcodes.append(hi | mode_nibble)

    if level is not None:
        if not 1 <= level <= 10:
            raise ValueError("LED brightness level must be between 1 and 10 (10%..100%)")
        for hi in channels[target]:
            opcodes.append(hi | level)

    return opcodes


def build_cp_button_opcode(target: str, enable: bool) -> int:
    """Compute ATmega168P 0x20 opcode to enable or disable a capacitive touch pad."""
    mapping = {
        "power": (0xA1, 0xA2),
        "bright+": (0xB1, 0xB2),
        "bright-": (0xC1, 0xC2),
        "pad3": (0xD1, 0xD2),
        "dump-combo": (0xA3, 0xA4),
    }
    if target not in mapping:
        raise ValueError(f"Unknown button target: {target}")
    return mapping[target][0] if enable else mapping[target][1]


class ControlPanelClient:
    """Protocol client for the ATmega168P Front Control Panel at SMBus 0x20."""

    def __init__(self, bus: int, addr: int = CP_I2C_ADDR, stall: float = CP_STALL_SEC) -> None:
        self.bus = bus
        self.addr = addr
        self.stall = stall

    def query_byte(self, opcode: int, arg: Optional[int] = None) -> int:
        if opcode in CP_BLOCKED_OPCODES:
            raise PermissionError(f"Opcode 0x{opcode:02X} is blocked for hardware safety")
        if opcode == 0xEE and arg == 0xFF:
            raise PermissionError(
                "Reading AVR EEPROM 0xFF via opcode 0xEE toggles EEARH page state; blocked"
            )
        with SMBusDevice(self.bus, self.addr) as dev:
            if arg is None:
                dev.write_byte_data(0x00, opcode)
            else:
                dev.write_word_data(0x00, ((arg & 0xFF) << 8) | (opcode & 0xFF))
            time.sleep(self.stall)
            return dev.receive_byte()

    def send_command(self, opcode: int, arg: Optional[int] = None) -> None:
        if opcode in CP_BLOCKED_OPCODES:
            raise PermissionError(f"Opcode 0x{opcode:02X} is blocked for hardware safety")
        with SMBusDevice(self.bus, self.addr) as dev:
            if arg is None:
                dev.write_byte_data(0x00, opcode)
            else:
                dev.write_word_data(0x00, ((arg & 0xFF) << 8) | (opcode & 0xFF))
            time.sleep(self.stall)

    def read_status(self, include_eeprom_config: bool = False) -> Dict[str, Any]:
        ping = self.query_byte(0x00)
        ver_maj = self.query_byte(0x08)
        ver_min_bcd = self.query_byte(0x05)
        fw_ver = f"{ver_maj}.{ver_min_bcd:02x}"

        led_pwm = [self.query_byte(0xF0 + i) for i in range(1, 6)]

        poh_p_hrs = (self.query_byte(0xB3) << 16) | (self.query_byte(0xB4) << 8) | self.query_byte(0xB5)
        poh_p_min = self.query_byte(0xB9)
        poh_m_hrs = (self.query_byte(0xBA) << 16) | (self.query_byte(0xBB) << 8) | self.query_byte(0xBC)
        poh_m_min = self.query_byte(0xBD)

        active_bank_code = self.query_byte(0xBF)
        active_bank = (
            "primary"
            if active_bank_code == 0x33
            else ("mirror" if active_bank_code == 0x3C else f"0x{active_bank_code:02X}")
        )

        def _delta(hi_op: int, lo_op: int) -> int:
            raw = (self.query_byte(hi_op) << 8) | self.query_byte(lo_op)
            return raw - 0x10000 if raw >= 0x8000 else raw

        result: Dict[str, Any] = {
            "bus": self.bus,
            "address": f"0x{self.addr:02X}",
            "ping": ping,
            "firmware_version": fw_ver,
            "led_saved_pwm": {
                "power_ch1": led_pwm[0],
                "bright_plus_ch2": led_pwm[1],
                "bright_minus_ch3": led_pwm[2],
                "diag_ch4": led_pwm[3],
                "activity_ch5": led_pwm[4],
            },
            "poh_primary": {"hours": poh_p_hrs, "minutes": poh_p_min},
            "poh_mirror": {"hours": poh_m_hrs, "minutes": poh_m_min},
            "poh_active_bank": active_bank,
            "touch_counters": {
                "bright_plus_presses": self.query_byte(0x9E),
                "bright_minus_presses": self.query_byte(0x9F),
                "combined_presses": self.query_byte(0x77),
            },
            "qtouch": {
                "sensor_state": self.query_byte(0xB6),
                "delta_ch0_bright_minus": _delta(0xE7, 0xE8),
                "delta_ch1_bright_plus": _delta(0xE5, 0xE6),
                "delta_ch2_proximity": _delta(0xEB, 0xEC),
                "delta_ch3_power": _delta(0xE9, 0xEA),
            },
        }

        if include_eeprom_config:
            result["eeprom_config"] = {
                "ee_0x16_auto_mask": f"0x{self.query_byte(0xEE, 0x16):02X}",
                "ee_0x17_button_enable_mask": f"0x{self.query_byte(0xEE, 0x17):02X}",
                "ee_0x18_override_mask": f"0x{self.query_byte(0xEE, 0x18):02X}",
                "ee_0x1a_dump_combo_enabled": self.query_byte(0xEE, 0x1A) == 0xFF,
                "ee_0x20_s5_power_led_pwm": self.query_byte(0xEE, 0x20),
            }
        return result
