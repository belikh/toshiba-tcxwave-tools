"""Intel RAPL package power limit reader & powercap writer (MSR 0x606 / 0x610)."""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MSR_RAPL_POWER_UNIT = 0x606
MSR_PKG_POWER_LIMIT = 0x610
POWERCAP_PKG0 = Path("/sys/class/powercap/intel-rapl:0")


def decode_rapl_msrs(unit_raw: int, limit_raw: int) -> Dict[str, Any]:
    """Decode raw MSR 0x606 and MSR 0x610 64-bit values."""
    pwr_unit = 1.0 / (1 << (unit_raw & 0xF))
    pl1_raw = limit_raw & 0x7FFF
    pl1_en = bool((limit_raw >> 15) & 1)
    pl1_clamp = bool((limit_raw >> 16) & 1)
    pl2_raw = (limit_raw >> 32) & 0x7FFF
    pl2_en = bool((limit_raw >> 47) & 1)
    pl2_clamp = bool((limit_raw >> 48) & 1)
    locked = bool((limit_raw >> 63) & 1)
    pl1_w = round(pl1_raw * pwr_unit, 3)
    pl2_w = round(pl2_raw * pwr_unit, 3)
    return {
        "msr_0x606_raw": f"0x{unit_raw:016X}",
        "power_unit_watts": pwr_unit,
        "msr_0x610_raw": f"0x{limit_raw:016X}",
        "pl1_watts": pl1_w,
        "pl1_enabled": pl1_en,
        "pl1_clamped": pl1_clamp,
        "pl2_watts": pl2_w,
        "pl2_enabled": pl2_en,
        "pl2_clamped": pl2_clamp,
        "locked": locked,
        "matches_bios_optimised_8w_12w": abs(pl1_w - 8.0) < 0.01 and abs(pl2_w - 12.0) < 0.01,
    }


def read_rapl_status() -> Dict[str, Any]:
    """Read Intel RAPL limits from powercap sysfs and (if accessible) /dev/cpu/0/msr."""
    result: Dict[str, Any] = {"powercap": None, "msr": None}

    if POWERCAP_PKG0.exists():
        def _read_txt(p: Path) -> Optional[str]:
            try:
                return p.read_text(encoding="ascii").strip()
            except OSError:
                return None

        pl1_uw = _read_txt(POWERCAP_PKG0 / "constraint_0_power_limit_uw")
        pl2_uw = _read_txt(POWERCAP_PKG0 / "constraint_1_power_limit_uw")
        result["powercap"] = {
            "name": _read_txt(POWERCAP_PKG0 / "name"),
            "pl1_watts": round(int(pl1_uw) / 1e6, 3) if pl1_uw and pl1_uw.isdigit() else None,
            "pl2_watts": round(int(pl2_uw) / 1e6, 3) if pl2_uw and pl2_uw.isdigit() else None,
        }

    msr_path = "/dev/cpu/0/msr"
    if os.path.exists(msr_path):
        try:
            fd = os.open(msr_path, os.O_RDONLY)
            try:
                unit_raw = struct.unpack("<Q", os.pread(fd, 8, MSR_RAPL_POWER_UNIT))[0]
                limit_raw = struct.unpack("<Q", os.pread(fd, 8, MSR_PKG_POWER_LIMIT))[0]
            finally:
                os.close(fd)
            result["msr"] = decode_rapl_msrs(unit_raw, limit_raw)
        except OSError as exc:
            result["msr_error"] = str(exc)
    else:
        result["msr_error"] = "/dev/cpu/0/msr not present (load msr kernel module)"

    return result


def plan_rapl_writes(
    pl1_watts: Optional[float], pl2_watts: Optional[float]
) -> List[Tuple[Path, int]]:
    """Validate and build powercap sysfs writes for PL1/PL2."""
    if pl1_watts is None and pl2_watts is None:
        raise ValueError("Specify at least one of --pl1-watts or --pl2-watts")
    for label, w in (("PL1", pl1_watts), ("PL2", pl2_watts)):
        if w is not None and not (1.0 <= w <= 65.0):
            raise ValueError(f"{label} must be within safe bounds 1.0..65.0 W")
    writes: List[Tuple[Path, int]] = []
    if pl1_watts is not None:
        writes.append((POWERCAP_PKG0 / "constraint_0_power_limit_uw", int(round(pl1_watts * 1e6))))
    if pl2_watts is not None:
        writes.append((POWERCAP_PKG0 / "constraint_1_power_limit_uw", int(round(pl2_watts * 1e6))))
    return writes
