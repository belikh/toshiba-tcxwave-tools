"""Unified ``tcxwave-ctl`` CLI for Toshiba TCxWave 6140-E45 Linux hardware control."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from . import __version__, bios, control_panel, display, hwm, msr, rapl, smbus, wmi_vpd


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2))
    else:
        print(json.dumps(data, indent=2))


def _cmd_status(args: argparse.Namespace) -> Dict[str, Any]:
    summary: Dict[str, Any] = {"version": __version__}
    try:
        bus = smbus.resolve_smbus(args.bus)
        summary["control_panel_0x20"] = control_panel.ControlPanelClient(bus).read_status()
    except Exception as exc:
        summary["control_panel_0x20"] = {"unavailable": str(exc)}
    try:
        summary["nct6793d_hwm"] = hwm.Nct6793dHwm.read_status()
    except Exception as exc:
        summary["nct6793d_hwm"] = {"unavailable": str(exc)}
    summary["rapl"] = rapl.read_rapl_status()
    summary["wmi_devices"] = wmi_vpd.enumerate_wmi_devices()
    summary["customer_displays"] = display.discover_displays()
    summary["msr_devices"] = msr.discover_msr_devices()
    return summary


def _cmd_cp(args: argparse.Namespace) -> Dict[str, Any]:
    sub = args.cp_command
    if sub == "status":
        bus = smbus.resolve_smbus(args.bus)
        return control_panel.ControlPanelClient(bus, addr=args.addr).read_status(
            include_eeprom_config=args.eeprom_config
        )
    if sub == "led":
        opcodes = control_panel.build_cp_led_opcodes(args.target, mode=args.mode, level=args.level)
        plan: Dict[str, Any] = {
            "action": "cp-led",
            "target": args.target,
            "mode": args.mode,
            "level": args.level,
            "i2c_addr": f"0x{args.addr:02X}",
            "smbus_writes": [f"write_byte_data(cmd=0x00, data=0x{op:02X})" for op in opcodes],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        bus = smbus.resolve_smbus(args.bus)
        client = control_panel.ControlPanelClient(bus, addr=args.addr)
        for op in opcodes:
            client.send_command(op)
        plan.update({"bus": bus, "applied": True})
        return plan
    if sub == "button":
        op = control_panel.build_cp_button_opcode(args.target, args.state == "enable")
        plan = {
            "action": "cp-button",
            "target": args.target,
            "state": args.state,
            "i2c_addr": f"0x{args.addr:02X}",
            "smbus_write": f"write_byte_data(cmd=0x00, data=0x{op:02X})",
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        bus = smbus.resolve_smbus(args.bus)
        control_panel.ControlPanelClient(bus, addr=args.addr).send_command(op)
        plan.update({"bus": bus, "applied": True})
        return plan
    raise ValueError(f"Unknown cp subcommand: {sub}")


def _cmd_hwm(args: argparse.Namespace) -> Dict[str, Any]:
    sub = args.hwm_command
    if sub == "status":
        return hwm.Nct6793dHwm.read_status()
    if sub == "backlight-set":
        if args.raw is not None:
            if not 0 <= args.raw <= 255:
                raise ValueError("--raw must be 0..255")
            pwm, curve = args.raw, "raw"
        elif args.level is not None:
            pwm = (
                hwm.calc_bios_main_backlight_pwm(args.level)
                if args.curve == "bios"
                else hwm.calc_acpi_main_backlight_pwm(args.level, args.floor, args.ceiling)
            )
            curve = args.curve
        else:
            raise ValueError("Specify --level 0..10 or --raw 0..255")
        plan: Dict[str, Any] = {
            "action": "hwm-backlight-set",
            "register": "NCT6793D Bank 3 Reg 0x09 (Main LCD PWM3)",
            "curve": curve,
            "level": args.level,
            "pwm_raw": pwm,
            "pwm_hex": f"0x{pwm:02X}",
            "duty_pct": round(pwm * 100.0 / 255.0, 1),
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        hwm.Nct6793dHwm.write_pwm(3, 0x09, pwm)
        plan["applied"] = True
        return plan
    if sub == "lcd2x20-backlight-set":
        if args.raw is not None:
            if not 0 <= args.raw <= 255:
                raise ValueError("--raw must be 0..255")
            pwm = args.raw
        elif args.level is not None:
            pwm = hwm.calc_lcd2x20_backlight_pwm(args.level)
        else:
            raise ValueError("Specify --level 0..10 or --raw 0..255")
        plan = {
            "action": "hwm-lcd2x20-backlight-set",
            "register": "NCT6793D Bank 8 Reg 0x09 (2x20 Customer Display PWM4)",
            "level": args.level,
            "pwm_raw": pwm,
            "pwm_hex": f"0x{pwm:02X}",
            "duty_pct": round(pwm * 100.0 / 255.0, 1),
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        hwm.Nct6793dHwm.write_pwm(8, 0x09, pwm)
        plan["applied"] = True
        return plan
    raise ValueError(f"Unknown hwm subcommand: {sub}")


def _cmd_rapl(args: argparse.Namespace) -> Dict[str, Any]:
    if args.rapl_command == "status":
        return rapl.read_rapl_status()
    if args.rapl_command == "set":
        writes = rapl.plan_rapl_writes(args.pl1_watts, args.pl2_watts)
        plan: Dict[str, Any] = {
            "action": "rapl-set",
            "method": "powercap-sysfs",
            "writes": [{"path": str(p), "value_uw": v} for p, v in writes],
            "applied": False,
        }
        if not args.write or args.dry_run:
            plan["note"] = "Dry-run (read-only): pass --write to apply to live hardware"
            return plan
        for path, val in writes:
            path.write_text(f"{val}\n", encoding="ascii")
        plan["applied"] = True
        return plan
    raise ValueError(f"Unknown rapl subcommand: {args.rapl_command}")


def _cmd_msr(args: argparse.Namespace) -> Dict[str, Any]:
    if args.msr_command == "devices":
        return {"msr_devices": msr.discover_msr_devices()}
    if args.msr_command == "info":
        dev = msr.resolve_msr_hidraw(args.device)
        with msr.HidrawMsr(dev, timeout=args.timeout) as client:
            return client.read_info(include_test=args.test)
    raise ValueError(f"Unknown msr subcommand: {args.msr_command}")


def _cmd_wmi(args: argparse.Namespace) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "wmi_devices": wmi_vpd.enumerate_wmi_devices(),
        "authoritative_setting_count": len(wmi_vpd.TGCSSMI_98_SETTINGS),
    }
    if args.bmof_file:
        raw = Path(args.bmof_file).read_bytes()
        fomb_idx = raw.find(b"FOMB")
        if fomb_idx == -1:
            raise ValueError("No FOMB signature found in input file")
        decompressed = wmi_vpd.decompress_ds0001(raw[fomb_idx:])
        strings = wmi_vpd.extract_bmof_strings(decompressed)
        out["bmof_decoded"] = {
            "source_file": args.bmof_file,
            "fomb_offset": f"0x{fomb_idx:X}",
            "decompressed_bytes": len(decompressed),
            "tgcs_symbols": [
                s
                for s in strings
                if any(k in s for k in ("TGCS", "Bios", "Setting", "Password", "Authentication", "Item"))
            ],
        }
    if args.eeprom:
        bus = smbus.resolve_smbus(args.bus)
        out["eeprom_0x54_settings"] = wmi_vpd.read_eeprom_settings(bus)
    elif args.list_settings:
        out["settings_schema"] = [
            {
                "index": idx,
                "eeprom": f"0x{ee:03X}",
                "variable": f"{var}+0x{off:03X}",
                "name": name,
                "vsel": vsel_id,
            }
            for idx, (ee, var, off, name, vsel_id) in enumerate(wmi_vpd.TGCSSMI_98_SETTINGS)
        ]
    return out


def _cmd_vpd(args: argparse.Namespace) -> Dict[str, Any]:
    bus = smbus.resolve_smbus(args.bus)
    return wmi_vpd.read_vpd_summary(bus, show_identifiers=args.show_identifiers)


def _cmd_bios(args: argparse.Namespace) -> Dict[str, Any]:
    if args.bios_command == "setup-offsets":
        return {
            "setup_variable": "Setup (EC87D643-EBA4-4BB5-A1E5-3F3E36B20DA9, size 0xEB8)",
            "offsets": {f"0x{k:03X}": v for k, v in sorted(bios.SETUP_OFFSETS.items())},
        }
    if args.bios_command == "inspect":
        return bios.inspect_bios_image(args.image)
    raise ValueError(f"Unknown bios subcommand: {args.bios_command}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tcxwave-ctl",
        description=(
            "Unified Linux hardware inspection & control CLI for Toshiba TCxWave 6140-E45 "
            "POS systems. All mutating commands default to dry-run; pass --write to apply."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    parser.add_argument("--bus", type=int, default=None, help="Override I2C/SMBus bus number")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Unified read-only probe across all TCxWave subsystems")

    # cp
    p_cp = sub.add_parser("cp", help="ATmega168P Front Control Panel (SMBus 0x20)")
    sub_cp = p_cp.add_subparsers(dest="cp_command", required=True)
    p_cps = sub_cp.add_parser("status", help="Read firmware version, POH, LED PWM, and QTouch deltas")
    p_cps.add_argument("--addr", type=lambda x: int(x, 0), default=control_panel.CP_I2C_ADDR)
    p_cps.add_argument("--eeprom-config", action="store_true")
    p_cpl = sub_cp.add_parser("led", help="Configure Front Control Panel LEDs (dry-run by default)")
    p_cpl.add_argument("target", choices=["power", "bright+", "bright-", "bright", "diag", "activity", "aux", "s5-power"])
    p_cpl.add_argument("--mode", choices=["on", "off", "auto"], default=None)
    p_cpl.add_argument("--level", type=int, default=None)
    p_cpl.add_argument("--addr", type=lambda x: int(x, 0), default=control_panel.CP_I2C_ADDR)
    p_cpl.add_argument("--write", action="store_true")
    p_cpl.add_argument("--dry-run", action="store_true")
    p_cpb = sub_cp.add_parser("button", help="Enable/disable capacitive touch buttons (dry-run by default)")
    p_cpb.add_argument("target", choices=["power", "bright+", "bright-", "pad3", "dump-combo"])
    p_cpb.add_argument("state", choices=["enable", "disable"])
    p_cpb.add_argument("--addr", type=lambda x: int(x, 0), default=control_panel.CP_I2C_ADDR)
    p_cpb.add_argument("--write", action="store_true")
    p_cpb.add_argument("--dry-run", action="store_true")

    # hwm
    p_hwm = sub.add_parser("hwm", help="Nuvoton NCT6793D HWM, SmartFan IV, dual backlights, CMOS")
    sub_hwm = p_hwm.add_subparsers(dest="hwm_command", required=True)
    sub_hwm.add_parser("status", help="Read NCT6793D backlight PWM, SmartFan IV, PECI, and CMOS")
    p_bl = sub_hwm.add_parser("backlight-set", help="Set main LCD backlight (Bank 3 Reg 0x09)")
    p_bl.add_argument("--level", type=int, default=None)
    p_bl.add_argument("--curve", choices=["bios", "acpi"], default="bios")
    p_bl.add_argument("--floor", type=lambda x: int(x, 0), default=0x2D)
    p_bl.add_argument("--ceiling", type=lambda x: int(x, 0), default=0xFF)
    p_bl.add_argument("--raw", type=lambda x: int(x, 0), default=None)
    p_bl.add_argument("--write", action="store_true")
    p_bl.add_argument("--dry-run", action="store_true")
    p_bl2 = sub_hwm.add_parser("lcd2x20-backlight-set", help="Set 2x20 customer display backlight (Bank 8 Reg 0x09)")
    p_bl2.add_argument("--level", type=int, default=None)
    p_bl2.add_argument("--raw", type=lambda x: int(x, 0), default=None)
    p_bl2.add_argument("--write", action="store_true")
    p_bl2.add_argument("--dry-run", action="store_true")

    # rapl
    p_rapl = sub.add_parser("rapl", help="Intel RAPL package power limits (MSR 0x610 & powercap)")
    sub_rapl = p_rapl.add_subparsers(dest="rapl_command", required=True)
    sub_rapl.add_parser("status", help="Read current RAPL PL1/PL2 limits and lock status")
    p_rs = sub_rapl.add_parser("set", help="Set RAPL PL1/PL2 via powercap sysfs (dry-run by default)")
    p_rs.add_argument("--pl1-watts", type=float, default=None)
    p_rs.add_argument("--pl2-watts", type=float, default=None)
    p_rs.add_argument("--write", action="store_true")
    p_rs.add_argument("--dry-run", action="store_true")

    # display
    p_disp = sub.add_parser("display", help="2x20 USB HID customer display (0f66:4500 If 2) & CGRAM")
    p_disp.add_argument("--device", type=str, default=None)
    p_disp.add_argument("--timeout", type=float, default=0.5)
    sub_disp = p_disp.add_subparsers(dest="display_command", required=True)
    display.register_subcommands(sub_disp)

    # msr
    p_msr = sub.add_parser("msr", help="Magnetic Stripe Reader (0f66:4500 If 1, read-only)")
    p_msr.add_argument("--device", type=str, default=None)
    p_msr.add_argument("--timeout", type=float, default=0.5)
    sub_msr = p_msr.add_subparsers(dest="msr_command", required=True)
    sub_msr.add_parser("devices", help="List detected 0f66:4500 Interface 1 MSR hidraw nodes")
    p_msri = sub_msr.add_parser("info", help="Query MSR status (0x00 0x20 0x00) and Device Info feature")
    p_msri.add_argument("--test", action="store_true")

    # wmi
    p_wmi = sub.add_parser("wmi", help="ACPI WMI TGCS_* devices, BMOF decoder, and EEPROM 0x54 settings")
    p_wmi.add_argument("--list-settings", action="store_true")
    p_wmi.add_argument("--eeprom", action="store_true")
    p_wmi.add_argument("--bmof-file", type=str, default=None)

    # vpd
    p_vpd = sub.add_parser("vpd", help="Read-only SMBus EEPROM 0x54 VPD summary (redacted by default)")
    p_vpd.add_argument("--show-identifiers", action="store_true", help="Display raw serial and UUID")

    # bios
    p_bios = sub.add_parser("bios", help="Offline BIOS image inspector (IFD, FIT, Setup offsets)")
    sub_bios = p_bios.add_subparsers(dest="bios_command", required=True)
    sub_bios.add_parser("setup-offsets", help="List verified Setup UEFI variable offsets")
    p_bi = sub_bios.add_parser("inspect", help="Inspect a local 16 MiB BIOS or 32 MiB SPI image offline")
    p_bi.add_argument("image", help="Path to local BIOS/SPI binary file")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    dispatch = {
        "status": _cmd_status,
        "cp": _cmd_cp,
        "hwm": _cmd_hwm,
        "rapl": _cmd_rapl,
        "display": display.dispatch_command,
        "msr": _cmd_msr,
        "wmi": _cmd_wmi,
        "vpd": _cmd_vpd,
        "bios": _cmd_bios,
    }
    try:
        res = dispatch[args.command](args)
        _emit(res, args.json)
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
