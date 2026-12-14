---
title: Customer display and composite USB protocol
summary: Wire protocol, 10 opcodes, 5x8 CGRAM quirks, 27 code pages, 512-glyph CGROM and MSR interface for 0f66:4500 (AIP4500).
order: 50
audience: developers
status: stable
---

The integrated 2x20 customer display shares a 72 MHz STM32F103 composite USB Full-Speed controller (`0f66:4500`, `TCxWave IO Control`, `AIP4500`) with a keyboard wedge, three-track [[term:MSR]] and firmware-upgrade interface. Character data and [[term:CGRAM]] glyphs travel over USB HID `If 2`, while backlight PWM luminance is driven independently by NCT6793D `Bank 8 Reg 0x09`.

## Composite USB 4-interface topology

All four interfaces expose only Interrupt IN endpoints (`EP 0x81` to `EP 0x84`) and zero Interrupt OUT endpoints. Every Output Report travels over EP0 Control `SET_REPORT` (`0x21 0x09`, `wValue = 0x0200`) into a shared STM32 RAM receive buffer (`0x20000D09`).

| If | Linux Node | Endpoint (`bInterval`) | Usage Page / Usage | Report Sizes (No Report IDs) |
| --- | --- | --- | --- | --- |
| 0 | `/dev/hidraw0` | `EP 0x81 IN` 8 B (`3 ms`) | `0x01` / `0x06` (Boot Keyboard) | In 8 B, Out 1 B |
| 1 | `/dev/hidraw1` | `EP 0x82 IN` 8 B (`32 ms`) | `0xFF45` / `0x1600` (MSR) | Out 3 B (`0x1601`), In 2 B (`0x1602`), Feature 290 B (`0x1603`) |
| 2 | `/dev/hidraw2` | `EP 0x83 IN` 8 B (`4 ms`) | `0xFF45` / `0x2600` (2x20 LCD) | Out 23 B (`0x2001`), In 8 B (`0x2002`), no Feature report |
| 3 | `/dev/hidraw3` | `EP 0x84 IN` 64 B (`4 ms`) | `0xFF45` / `0xA000` (FW Upgrade) | Out 263 B (`0xA001`), In 8 B (`0xA002`), Feature 261 B (`0xA003`) |

:::danger Never write to /dev/hidraw3 or send 0x00 0x40
Interface 3 (`Usage 0xA000`) accesses the STM32F103 flash updater (`0x08002800..0x0800E7FF`). Command `0x00 0x40` on `If 1` or `If 2` invokes `NVIC_SystemReset()` across the entire composite MCU. `tcxwave-ctl` hard-blocks both.
:::

## 2x20 LCD 23-byte HID protocol (If 2)

On Linux `/dev/hidraw2`, write 24 bytes: a leading Report ID `0x00` (stripped by the kernel) followed by the 23-byte payload `p[0..22]`. Read 8-byte status responses from Interrupt IN (`in[0]` bit 0 = `0x01` ACK, bit 1 = `0x02` streaming data, bit 4 = `0x10` device info, bit 7 = `0x80` invalid/NAK).

| Payload Bytes | Function | Live Response and Latency (`v1.37`) |
| --- | --- | --- |
| `0x00 0x20` | Status request | `01 00 00 00 00 00 00 00` (`2.7 ms`) |
| `0x00 0x10` | Self-test request | `01 00 00 00 00 00 00 00` (`2.8 ms`) |
| `0x00 0x00 0x01` | Device info request | `11 20 01 00 03 00 00 00` (2x20 LCD, cmdSet v3, `2.8 ms`) |
| `0x01 <cur>` | Clear Line 1 and set cursor (`0x00..0x27`, `0x28` hide) | `01 00...` (`6.8 ms`) |
| `0x02 <cur>` | Clear Line 2 and set cursor (`0x00..0x27`, `0x28` hide) | `01 00...` (`6.8 ms`) |
| `0x10 <style>` | Cursor style (`0x00` underline, `0x01` box; `>= 0x02` returns `00..00`) | `01 00...` (`2.8 ms`) |
| `0x20 <cur>` | Move cursor (`0x00..0x27` visible, `0x28` off) | `01 00...` (`2.8 ms`) |
| `0x40 <slot> <r0..r7>` | Define 5x8 CGRAM glyph (`slot = 0x00..0x07`, bits `4..0` MSB-left) | `01 00...` (`2.8 ms`) |
| `0x41 <cp_id>` | Select code page (`0x00`, `0x02..0x11`, `0x1F..0x27`) | `01 00...` ACK or `80 00...` NAK (`2.8 ms`) |
| `0x42 0x00` | Stream supported code page list (12 packets, 81 B payload) | 11x `02 ...` + final `03 ...` (`46.8 ms`) |
| `0x81 <cur> <20B> <xor>` | Write 20 bytes to Line 1 (`p[22] = XOR(p[2..21])`, ignored by MCU) | `01 00...` (`6.77 ms` median) |
| `0x82 <cur> <20B> <xor>` | Write 20 bytes to Line 2 (`p[22] = XOR(p[2..21])`, ignored by MCU) | `01 00...` (`6.77 ms` median) |

There are zero HID brightness, contrast or hardware-scroll commands on `0f66:4500`. All other top-level opcodes return `80 00 00 00 00 00 00 00`.

## Custom 5x8 fonts (CGRAM) and three firmware quirks

Command `0x40` programmes one of eight 5x8 pixel slots (`slot = 0x00..0x07`), writing 8 row bytes `r0..r7` (top to bottom, bits `4..0`, bit 4 leftmost) into HD44780 CGRAM address `0x40 | (slot << 3)`. Three firmware quirks affect `0f66:4500`:

1. **Unchecked `slot >= 8`:** Both `v1.32` and live `v1.37` accept `slot >= 8` without NAK. Values `8..15` set bit 7 (`0xC0..0xFF`) and write raw bytes into LCD DDRAM instead of CGRAM. `tcxwave-ctl` hard-blocks `slot >= 8`.
2. **`0x00..0x0F` blanking regression in `v1.32`:** Firmware `v1.28` and `v1.31` pass character codes `0x00..0x07` directly to DDRAM (rendering CGRAM slots `0..7`), whereas `v1.32` replaces `0x00..0x0F` with ASCII space `0x20`. Because HD44780 DDRAM cannot be read back over USB HID, confirm `v1.37` rendering visually on the physical LCD glass.
3. **Periodic `PA15` ESD reset wipe:** Firmware `v1.28` through `v1.32` toggles `PA15` (`/RESET`) every 25 to 35 seconds to recover from ESD, repainting text shadow RAM without restoring CGRAM. Run the bundled keepalive service (`tcxwave-display-keepalive.service`) if you keep custom glyphs on screen for longer than 30 seconds.

## Code pages and 512-glyph dual-page CGROM

The STM32 drives an 8-bit parallel HD44780-derived controller (`PB5..PB12` data, `PB13` `E`, `PB14` `R/W`, `PB15` `RS`, `PA15` `/RESET`) with 512 fixed glyphs split across Page 0 (`0x0C`) and Page 1 (`0x0D`).

Command `0x42 0x00` advertises 27 code pages, of which 26 are selectable via `0x41`:

| ID | Code Page | Selectable (`v1.37`) | Notes |
| --- | --- | --- | --- |
| `0x00` | Default IBM ANPOS (`CP998`) | Yes | Blanks `0x10..0x1F`, `^` (`0x5E`) and `~` (`0x7E`) |
| `0x01` | `CP897` (Katakana) | No (NAK `0x80`) | Advertised in `0x42 0x00` yet rejected by `0x41` |
| `0x02..0x11` | `858`, `852`, `855`, `857`, `862`, `863`, `864`, `865`, `808`, `869`, `848`, `860`, `861`, `867`, `872`, `775` | Yes (16 pages) | `0x0F` is IBM CP867 (Hebrew + Euro + Shekel) |
| `0x1F` | `CP437` (US DOS) | Yes | Box-drawing and OEM characters |
| `0x20..0x27` | `CP1250` to `CP1257` (Windows) | Yes (8 pages) | Use **`0x22` (`CP1252`)** for clean ASCII including `^` and `~` |

Byte `0x7F` maps universally to uppercase Delta across active code pages.

## Magnetic Stripe Reader protocol (If 1)

Interface 1 (`/dev/hidraw1`) uses 4-byte writes (`0x00` Report ID + 3-byte payload) and 2-byte Interrupt IN responses (`EP 0x82`, `32 ms`), with card swipe and device-info payloads returned through the 290-byte Feature Report (`0x1603`).

| Command (`p[0..2]`) | 2-Byte IN (`v1.37` Live) | Meaning |
| --- | --- | --- |
| `0x00 0x20 0x00` | `1C 00` (`7.0 ms`) | Status: bits `2..4` (`0x1C`) indicate Tracks 1, 2 and 3 enabled |
| `0x00 0x10 0x00` | `1C 00` (`21.8 ms`) | Self-test |
| `0x00 0x00 0x01` | `1D 00` (`21.8 ms`) | Device Info ready (`bit 0 = 1`); immediate `HIDIOCGFEATURE(291)` returns `1D 00 00 05 40 01 17 05 00` (3-track MSR `0x17`) |
| `0x01 <mask> 00` | `1C 00` / ACK | Configure track enable bits `0..2` (T1..T3) and bit 4 (HID-POS vs keyboard-wedge mode) |
| `0x04` / `0x09` | ACK | Firmware no-ops |
| `0xFF 0x00 0x00` | `80 00` (`21.0 ms`) | Invalid command NAK (`bit 7 = 1`; cleared by `0x00 0x20 0x00`) |

Persistent MSR configuration (`default.cfg`, 1,055 B framed) maps to STM32 flash page `0x08001000` (1,024 B). Interface 0 (`0x0800934C`) handles standard HID keyboard LED output reports.

:::see-also
- [[guides/customer-display]]
- [[reference/nct6793d-registers]]
:::
