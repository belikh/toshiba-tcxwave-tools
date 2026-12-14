---
title: Front control panel protocol
summary: SMBus wire protocol, opcode reference, EEPROM layout and QTouch pinout for the ATmega168P front control panel (0x20).
order: 40
audience: developers
status: stable
---

The TCxWave 6140-E45 front control panel runs Atmel ATmega168P firmware v3.22 (`292 ToshibaCP`, 14,340 B) on the Intel PCH SMBus (`i801_smbus`) at 7-bit I2C address `0x20` (8-bit write `0x40`, read `0x41`).

## Hardware pinout and firmware layout

The binary in `292 ToshibaCP` contains a 2-byte version header (`03 22`), 14,336 bytes of application flash (`0x0000..0x37FF`) and a 2-byte trailer (`91 62`). The resident bootloader occupies the upper 2 KiB (`0x3800..0x3FFF`).

| Port / Pin | Direction | Function |
| --- | --- | --- |
| `PB[3:0]`, `PC[3:0]` | Capacitive | 4-channel QTouch burst: Ch 0 Bright-, Ch 1 Bright+, Ch 2 proximity/pad 3, Ch 3 Power |
| `PB7`, `PB5`, `PB4` | Output PWM | Power LED (Ch 1), Bright+ LED (Ch 2), Bright- LED (Ch 3) |
| `PD6`, `PD7`, `PB6` | Output PWM | Status LED (Ch 4, active-LOW), Activity LED (Ch 5), Auxiliary (Ch 6) |
| `PD0` | Output | Active-LOW PCH `PWRBTN#` pulse on Power touch |
| `PD1`, `PD2` | Input | `SLP_S3#` and `SLP_S4#` / S5 state sense |
| `PD3`, `PD5` | Input | Active-LOW PCH SATA/LAN activity and secondary status inputs |
| `PD4` | Output | Active-LOW PCH GPI `0x2C` interrupt line (`216 TGCSGPISMI`) |

## SMBus wire protocol

The TWI slave ISR (`0x2A5E`) discards `rx_buf[0]` (the SMBus register byte) and queues `cmd = rx_buf[1]` and `arg = rx_buf[2]` on STOP. Every host transaction requires a 30 to 50 ms delay after writing.

1. For 1-byte commands, send SMBus Write Byte Data (`reg = 0x00`, `data = <opcode>`): `[START, 0x40, 0x00, <opcode>, STOP]`.
2. For 2-byte commands (`0x09`, `0x90..0x99`, `0xE1..0xE3`, `0xEE`), send SMBus Write Word Data (`reg = 0x00`, little-endian word `(arg << 8) | opcode`).
3. To read a query response, wait 30 to 50 ms and issue a bare SMBus Receive Byte (`[START, 0x41, <data>, NACK, STOP]`). Do not use SMBus Read Byte Data (`i2cget <bus> 0x20 <reg>`).

Always pair a bare Receive Byte after every query opcode so the firmware clears its `tx_ready` latch (`SRAM[0x01A8]`). While `tx_ready == 1`, incoming writes are ignored.

## Read-only query opcodes

| Opcode | Args | Response | Meaning |
| --- | --- | --- | --- |
| `0x00` | None | `0x00` | Presence ping |
| `0x08` / `0x05` | None | Major / BCD minor | Firmware version (`0x03`, `0x22` for v3.22) |
| `0x06` / `0x07` | None | `EE[0x06..0x07]` | Diagnostic EEPROM bytes |
| `0x77`, `0x9E`, `0x9F` | None | Counter byte | Combined, Bright+ and Bright- touch counters |
| `0xB3`, `0xB4`, `0xB5`, `0xB9` | None | `EE[0x33/30/31/32]` | Primary [[term:POH]] bank: Hours `[23:16]`, `[15:8]`, `[7:0]` and Minutes `0..59` |
| `0xBA`, `0xBB`, `0xBC`, `0xBD` | None | `EE[0x3C/3F/3E/3D]` | Mirror POH bank: Hours `[23:16]`, `[15:8]`, `[7:0]` and Minutes `0..59` |
| `0xBF` | None | `0x33` or `0x3C` | Active POH bank selector (`0x33` primary, `0x3C` mirror) |
| `0xB6` | None | State byte | Live QTouch sensor state |
| `0xE5..0xEC` | None | Hi / Lo bytes | 16-bit QTouch deltas for Ch 1, Ch 0, Ch 3 and Ch 2 |
| `0xEE` | `<addr>` | `EE[page:addr]` | Read AVR EEPROM (`<addr> = 0xFF` toggles high-page bit `EEARH`) |
| `0xF1..0xF5` | None | `EE[0x10..0x14]` | Saved PWM duties for LEDs Ch 1 to Ch 5 (`0x19..0xFA`) |

## Control and maintenance opcodes

| Opcode | Args | Behaviour |
| --- | --- | --- |
| `0x04` | None | Acknowledge GPI `0x2C` interrupt and release `PD4` HIGH |
| `0x1x..0x6x` | None | LED Ch `1..6`: low nibble `1..A` sets PWM `lo * 25` (`10%..100%`), `B` Always ON, `C` OFF, `E` AUTO |
| `0x81..0x8A` | None | S5 standby Power LED brightness (`lo * 25` to `EE[0x20]`) |
| `0xA1`/`0xA2`, `0xB1`/`0xB2`, `0xC1`/`0xC2`, `0xD1`/`0xD2` | None | Enable or disable Power, Bright+, Bright- and Pad 3 touch buttons (`EE[0x17]`) |
| `0xA3` / `0xA4` | None | Enable or disable hidden 4690 Dump touch combo (`'t'`, `0x74`) |
| `0x70` (x2) / `0x72` | None | Force or clear simulated S3 breathing LED state |
| `0x75` | None | Lock out privileged opcodes (`0x0F`, `0x70`, `0xB7`, `0xB8`) for 50 ticks |
| `0x76` | None | Reset touch press counters |
| `0x09` | `<0\|1>` | Select unlock pad for locked-Power-button override |
| `0x90..0x99` | `<val>` | Live QTouch tuning parameters |

:::danger Do not send opcode 0x0F, 0xB7 or 0xB8
Opcode `0x0F` writes `0x0F` to `EE[0x0F]` and jumps straight into the AVR bootloader at `0x3800`, halting the front panel until flashed (`163 PostReport` uses `0x82`, `0x80` + 448x32 B blocks, `0x81`). Opcode `0xB8` permanently zeroes both POH EEPROM banks. `tcxwave-ctl` hard-blocks `0x0F`, `0xB7`, `0xB8` and `0xEE 0xFF`.
:::

## Front-panel GPI events

When a user taps a touch button, the ATmega168P pulls `PD4` LOW (PCH GPI `0x2C`). `216 TGCSGPISMI` reads one byte from `0x41` (`0x42` `'B'` is Brightness+, `0x43` `'C'` is Brightness-, `0x74` `'t'` is the 4690 Dump combo writing `1` to `0x40200000`) and replies with `[0x40, 0x00, 0x04]`.

:::see-also
- [[guides/front-panel-and-cooling]]
- [[reference/nct6793d-registers]]
:::
