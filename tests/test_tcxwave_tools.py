"""Offline unit, protocol, safety-guard, and CLI dry-run tests for tcxwave_tools."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from tcxwave_tools import bios, control_panel, display, hwm, msr, rapl, smbus, wmi_vpd


def test_backlight_curves() -> None:
    expected_bios = [0x17, 0x2E, 0x45, 0x5C, 0x73, 0x8B, 0xA2, 0xB9, 0xD0, 0xE7, 0xFF]
    assert [hwm.calc_bios_main_backlight_pwm(i) for i in range(11)] == expected_bios
    assert hwm.calc_acpi_main_backlight_pwm(0, 0x2D, 0xFF) == 0x2D
    assert hwm.calc_acpi_main_backlight_pwm(10, 0x2D, 0xFF) == 0xFF
    expected_2x20 = [0x00, 0x19, 0x33, 0x4C, 0x66, 0x7F, 0x99, 0xB2, 0xCC, 0xE5, 0xFF]
    assert [hwm.calc_lcd2x20_backlight_pwm(i) for i in range(11)] == expected_2x20
    with pytest.raises(ValueError):
        hwm.calc_bios_main_backlight_pwm(11)
    with pytest.raises(ValueError):
        hwm.calc_lcd2x20_backlight_pwm(-1)


def test_control_panel_opcodes_and_safety() -> None:
    assert control_panel.build_cp_led_opcodes("power", mode="auto", level=10) == [0x1E, 0x1A]
    assert control_panel.build_cp_led_opcodes("bright", mode="on", level=5) == [0x2B, 0x3B, 0x25, 0x35]
    assert control_panel.build_cp_led_opcodes("activity", mode="off") == [0x5C]
    assert control_panel.build_cp_led_opcodes("s5-power", level=1) == [0x81]
    assert control_panel.build_cp_button_opcode("power", False) == 0xA2
    assert control_panel.build_cp_button_opcode("dump-combo", True) == 0xA3

    client = control_panel.ControlPanelClient(bus=99)
    for bad_op in (0x0F, 0xB7, 0xB8):
        with pytest.raises(PermissionError):
            client.send_command(bad_op)
    with pytest.raises(PermissionError):
        client.query_byte(0xEE, 0xFF)


def test_smbus_16bit_eeprom_and_password_block() -> None:
    calls = []
    dev = smbus.SMBusDevice(bus=99, addr=0x54)
    dev.fd = 123
    dev.write_byte_data = lambda cmd, val: calls.append(("w", cmd, val))  # type: ignore[method-assign]
    seq = iter([0x62, 0x71])
    dev.receive_byte = lambda: (calls.append(("r",)), next(seq))[1]  # type: ignore[method-assign]

    assert dev.read_16bit_eeprom(0x400, 2) == b"\x62\x71"
    assert calls == [("w", 0x04, 0x00), ("r",), ("r",)]

    for bad_off, bad_len in [(0x500, 1), (0x4F0, 0x20), (0x530, 40), (0x587, 1)]:
        with pytest.raises(PermissionError):
            dev.read_16bit_eeprom(bad_off, bad_len)


def test_rapl_decoder_and_bounds() -> None:
    # Live 6140-E45 Optimized Performance mode values: 0.125 W unit, 8 W PL1, 12 W PL2, unlocked
    dec = rapl.decode_rapl_msrs(0x00000000000A0E03, 0x0042806000DD8040)
    assert dec["power_unit_watts"] == 0.125
    assert dec["pl1_watts"] == 8.0
    assert dec["pl2_watts"] == 12.0
    assert dec["locked"] is False
    assert dec["matches_bios_optimised_8w_12w"] is True

    writes = rapl.plan_rapl_writes(15.0, 25.0)
    assert len(writes) == 2 and writes[0][1] == 15_000_000 and writes[1][1] == 25_000_000
    with pytest.raises(ValueError):
        rapl.plan_rapl_writes(100.0, None)


def test_display_protocol_cgram_codepages_and_guards() -> None:
    txt = display.encode_display_text("Temp: 40{1}C {0}")
    assert len(txt) == 20 and txt[8] == 0x01 and txt[11] == 0x00
    wr1 = display.build_write_line_report(1, txt, 0x28)
    assert len(wr1) == 23 and wr1[0] == 0x81 and wr1[1] == 0x28 and wr1[22] == display.compute_line_xor(txt)

    heart_art = ".....,.#.#.,#####,#####,.###.,..#..,.....,....."
    heart = display.parse_glyph_art(heart_art)
    assert heart == bytes(display.GLYPH_PRESETS["heart"]) == bytes.fromhex("000a1f1f0e040000")
    assert display.parse_glyph_hex("00 0a 1f 1f 0e 04 00 00") == heart
    assert display.render_glyph_preview(heart)[1] == ".#.#."

    gl = display.build_define_glyph_report(3, heart)
    assert len(gl) == 23 and gl[:2] == b"\x40\x03" and gl[2:10] == heart

    # Device Info & 27-entry code page stream decoders
    di = display.decode_devinfo_response(bytes.fromhex("11 20 01 00 03 00 00 00"))
    assert di["ack"] and di["model"] == "2x20 LCD" and di["command_set_version"] == 3
    assert "Hebrew + Euro + Shekel" in display.CODEPAGES[0x0F][1]
    assert "CP998" in display.CODEPAGES[0x00][1]

    raw_cp = bytearray([81])
    for cid in sorted(display.CODEPAGES.keys()):
        bcd = display.CODEPAGES[cid][0]
        raw_cp.extend([cid, int(bcd[:2], 16), int(bcd[2:], 16)])
    raw_cp.extend(b"\x00" * (12 * 7 - len(raw_cp)))
    pkts = [bytes([0x03 if i == 11 else 0x02]) + bytes(raw_cp[i * 7 : (i + 1) * 7]) for i in range(12)]
    dec_cp = display.decode_codepages_stream(pkts)
    assert dec_cp["entry_count"] == 27 and dec_cp["entries"][18]["bcd"] == "0437"

    # Hard safety blocks
    for bad in (bytes([0x00, 0x40]).ljust(23, b"\x00"), bytes([0xA8, 0x00]).ljust(23, b"\x00")):
        with pytest.raises(PermissionError):
            display.validate_safe_report(bad)
    with pytest.raises(ValueError):
        display.build_define_glyph_report(8, heart)
    with pytest.raises(ValueError):
        display.validate_safe_report(bytes([0x40, 0x08]).ljust(23, b"\x00"))
    with pytest.raises(ValueError):
        display.build_select_codepage_report(0x01)


def test_msr_protocol_and_guards() -> None:
    st = msr.decode_msr_status(bytes([0x1C, 0x00]))
    assert st["track1_present"] and st["track2_present"] and st["track3_present"] and not st["error_nak"]
    di = msr.decode_msr_status(bytes([0x1D, 0x00]))
    assert di["feature_ready"]
    feat = msr.decode_msr_devinfo_feature(bytes.fromhex("1d 00 00 05 40 01 17 05 00") + b"\x00" * 281)
    assert feat["track1_supported"] and feat["track2_supported"] and feat["track3_supported"]
    with pytest.raises(PermissionError):
        msr.validate_safe_msr_report(bytes([0x00, 0x40, 0x00]))


def test_wmi_settings_and_bios_parsers() -> None:
    assert len(wmi_vpd.TGCSSMI_98_SETTINGS) == 98
    assert wmi_vpd.decode_setting_value(10, 22) == "100%"
    assert wmi_vpd.decode_setting_value(2, 35) == "SATAAndLAN"

    # Synthetic minimal 64 KiB BIOS region with valid FIT header
    img = bytearray(b"\xff" * 0x10000)
    fit_off = 0x8000
    struct.pack_into("<I", img, len(img) - 0x40, 0x100000000 - (len(img) - fit_off))
    img[fit_off : fit_off + 8] = b"_FIT_   "
    struct.pack_into("<IHBB", img, fit_off + 8, 1, 0x0100, 0x80, 0x00)
    fit = bios.parse_fit(bytes(img))
    assert fit["valid"] is True and fit["entry_count"] == 1 and fit["boot_guard_present"] is False


def test_cli_help_and_dry_run_invariants(tmp_path: Path) -> None:
    glyph_cfg = tmp_path / "glyphs.json"
    glyph_cfg.write_text(json.dumps({"0": "heart", "1": "degree"}), encoding="utf-8")

    cmds = [
        ["--help"],
        ["--json", "cp", "led", "bright", "--mode", "auto", "--level", "8"],
        ["--json", "cp", "button", "power", "enable"],
        ["--json", "hwm", "backlight-set", "--level", "8", "--curve", "bios"],
        ["--json", "hwm", "lcd2x20-backlight-set", "--level", "10"],
        ["--json", "rapl", "set", "--pl1-watts", "15", "--pl2-watts", "25"],
        ["--json", "display", "codepages", "--offline"],
        ["--json", "display", "write", "--line1", "TCxWave {0}", "--line2", "Ready"],
        ["--json", "display", "glyph", "--slot", "0", "--preset", "heart"],
        ["--json", "display", "keepalive", "--glyph-config", str(glyph_cfg), "--interval", "15"],
        ["--json", "display", "scroll", "Toshiba TCxWave 6140-E45 Linux Tools"],
        ["--json", "display", "demo"],
        ["--json", "wmi", "--list-settings"],
        ["--json", "bios", "setup-offsets"],
    ]
    for args in cmds:
        proc = subprocess.run(
            [sys.executable, "-m", "tcxwave_tools.cli", *args],
            check=True,
            capture_output=True,
            text=True,
        )
        if "--json" in args:
            data = json.loads(proc.stdout)
            if "applied" in data:
                assert data["applied"] is False, f"Expected dry-run applied=False for {args}"
