"""Toshiba TCxWave 6140-E45 Magnetic Stripe Reader (0f66:4500 If 1) client.

Implements safe read-only queries for ``0f66:4500`` Interface 1
(``/dev/hidraw1``, Usage Page ``0xFF45``, Usage ``0x1600``):
  * 3-byte Output Report (``0x1601``, written with leading ``0x00`` report ID)
  * 2-byte Input Report (``0x1602``, EP ``0x82``, ``bInterval = 32 ms``)
  * 290-byte Feature Report (``0x1603``, via ``HIDIOCGFEATURE``)

Hard-blocks ``0x00 0x40 0x00`` (STM32 ``NVIC_SystemReset()``) and Interface 3
(``Usage 0xA000``, Firmware Upgrade Interface / ``/dev/hidraw3``).
"""

from __future__ import annotations

import ctypes
import fcntl
import os
import select
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .display import TCXWAVE_PID, TCXWAVE_VID, is_forbidden_hidraw

MSR_INTERFACE_NUM = 1
MSR_OUT_LEN = 3
MSR_IN_LEN = 2
MSR_FEATURE_LEN = 290

# Linux <linux/hidraw.h> HIDIOCGFEATURE(len) = _IOC(_IOC_WRITE|_IOC_READ, 'H', 0x07, len)
def _hidiocgfeature(length: int) -> int:
    return (3 << 30) | (ord("H") << 8) | 0x07 | (length << 16)


def validate_safe_msr_report(report3: bytes) -> None:
    if len(report3) != MSR_OUT_LEN:
        raise ValueError(f"MSR Output Report must be {MSR_OUT_LEN} bytes, got {len(report3)}")
    if report3[0] == 0x00 and report3[1] == 0x40:
        raise PermissionError(
            "Blocked dangerous MSR opcode 0x00 0x40 0x00 (STM32 NVIC_SystemReset)"
        )


def build_msr_status_report() -> bytes:
    return bytes([0x00, 0x20, 0x00])


def build_msr_test_report() -> bytes:
    return bytes([0x00, 0x10, 0x00])


def build_msr_devinfo_report() -> bytes:
    return bytes([0x00, 0x00, 0x01])


def decode_msr_status(resp2: bytes) -> Dict[str, Any]:
    if len(resp2) < MSR_IN_LEN:
        raise ValueError(f"Expected {MSR_IN_LEN}-byte MSR IN report, got {len(resp2)}")
    s0, s1 = resp2[0], resp2[1]
    return {
        "raw_hex": resp2[:2].hex(" "),
        "status0": f"0x{s0:02X}",
        "status1": f"0x{s1:02X}",
        "feature_ready": bool(s0 & 0x01),
        "track1_present": bool(s0 & 0x04),
        "track2_present": bool(s0 & 0x08),
        "track3_present": bool(s0 & 0x10),
        "error_nak": bool(s0 & 0x80),
    }


def decode_msr_devinfo_feature(feat: bytes) -> Dict[str, Any]:
    """Decode the 290-byte Feature Report returned after 0x00 0x00 0x01."""
    # First byte may be report ID 0x00 stripped or kept depending on caller
    data = feat[:16]
    return {
        "length": len(feat),
        "head_hex": data.hex(" "),
        "tracks_byte": f"0x{data[6]:02X}" if len(data) > 6 else None,
        "track1_supported": bool(data[6] & 0x01) if len(data) > 6 else None,
        "track2_supported": bool(data[6] & 0x02) if len(data) > 6 else None,
        "track3_supported": bool(data[6] & 0x04) if len(data) > 6 else None,
    }


def _read_sysfs_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return None


def discover_msr_devices() -> List[Dict[str, Any]]:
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
        for hr in sorted(dev_dir.glob(f"{dev_dir.name}:*/**/hidraw/hidraw*")):
            iface_dir = hr.parents[2]
            inum = _read_sysfs_text(iface_dir / "bInterfaceNumber")
            if inum == f"{MSR_INTERFACE_NUM:02x}":
                node = f"/dev/{hr.name}"
                found.append({
                    "usb_path": dev_dir.name,
                    "vid_pid": f"{vid:04x}:{pid:04x}",
                    "bcd_device": _read_sysfs_text(dev_dir / "bcdDevice"),
                    "interface": inum,
                    "interface_string": _read_sysfs_text(iface_dir / "interface"),
                    "node": node,
                })
    return found


def resolve_msr_hidraw(override: Optional[str]) -> str:
    if override:
        reason = is_forbidden_hidraw(override)
        if reason:
            raise PermissionError(f"Refusing to open {override}: {reason}")
        return override
    devs = discover_msr_devices()
    if devs:
        return str(devs[0]["node"])
    raise RuntimeError(
        "Could not auto-detect TCxWave 0f66:4500 Interface 1 MSR (/dev/hidraw*); "
        "specify --device /dev/hidrawN"
    )


class HidrawMsr:
    """Read-only status/info/swipe client for TCxWave 0f66:4500 If 1 (MSR)."""

    def __init__(self, device: str, timeout: float = 0.5) -> None:
        reason = is_forbidden_hidraw(device)
        if reason:
            raise PermissionError(f"Refusing to open {device}: {reason}")
        self.device = device
        self.timeout = timeout
        self.fd: Optional[int] = None

    def __enter__(self) -> "HidrawMsr":
        self.fd = os.open(self.device, os.O_RDWR | os.O_NONBLOCK)
        self.drain_stale()
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def drain_stale(self, window_sec: float = 0.04) -> List[bytes]:
        assert self.fd is not None
        drained: List[bytes] = []
        deadline = time.monotonic() + window_sec
        while time.monotonic() < deadline:
            r, _, _ = select.select([self.fd], [], [], 0.01)
            if not r:
                break
            try:
                pkt = os.read(self.fd, 64)
                if pkt:
                    drained.append(pkt)
            except BlockingIOError:
                break
        return drained

    def transact(self, report3: bytes) -> Tuple[bytes, float]:
        assert self.fd is not None
        validate_safe_msr_report(report3)
        t0 = time.monotonic()
        written = os.write(self.fd, b"\x00" + report3)
        if written != MSR_OUT_LEN + 1:
            raise IOError(f"Short MSR write: {written}/{MSR_OUT_LEN + 1} bytes")
        r, _, _ = select.select([self.fd], [], [], self.timeout)
        if not r:
            raise TimeoutError(f"Timed out waiting for 2-byte IN report on {self.device}")
        resp = os.read(self.fd, 64)
        return resp, (time.monotonic() - t0) * 1000.0

    def get_feature(self, report_id: int = 0x00) -> bytes:
        assert self.fd is not None
        buf = (ctypes.c_ubyte * (MSR_FEATURE_LEN + 1))()
        buf[0] = report_id & 0xFF
        ret = fcntl.ioctl(self.fd, _hidiocgfeature(MSR_FEATURE_LEN + 1), buf)
        if ret < 0:
            raise OSError(f"HIDIOCGFEATURE failed: {ret}")
        return bytes(buf[:ret])

    def read_info(self, include_test: bool = False) -> Dict[str, Any]:
        st_raw, st_ms = self.transact(build_msr_status_report())
        di_raw, di_ms = self.transact(build_msr_devinfo_report())
        di_status = decode_msr_status(di_raw)
        feature_info: Optional[Dict[str, Any]] = None
        if di_status["feature_ready"]:
            feat = self.get_feature(0x00)
            # Strip leading report ID byte if length == 291
            payload = feat[1:] if len(feat) == MSR_FEATURE_LEN + 1 else feat
            feature_info = decode_msr_devinfo_feature(payload)
        out: Dict[str, Any] = {
            "device": self.device,
            "status": {**decode_msr_status(st_raw), "latency_ms": round(st_ms, 2)},
            "device_info_status": {**di_status, "latency_ms": round(di_ms, 2)},
            "device_info_feature": feature_info,
        }
        if include_test:
            t_raw, t_ms = self.transact(build_msr_test_report())
            out["self_test"] = {**decode_msr_status(t_raw), "latency_ms": round(t_ms, 2)}
        return out
