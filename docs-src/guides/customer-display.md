---
title: Use the 2x20 customer display
summary: Write text, select clean ASCII code pages, define 5x8 custom CGRAM fonts and control the 2x20 LCD backlight on the TCxWave 6140-E45.
order: 20
audience: users
status: draft
---

The integrated 2x20 customer display uses USB HID `0f66:4500` Interface 2 (`/dev/tcxwave-lcd` or `/dev/hidraw2`) for text and custom 5x8 [[term:CGRAM]] glyphs, and NCT6793D `Bank 8 Reg 0x09` for backlight luminance.

## Query display status and code pages

1. Confirm device discovery and firmware status:

   ```sh title="Query 2x20 display info"
   tcxwave-ctl display devices
   tcxwave-ctl display info --test
   ```

   `info` prints `11 20 01 00 03 00 00 00` (2x20 LCD, command set v3).

2. List the 27 advertised code pages (26 selectable; `0x01` `CP897` returns NAK `0x80`):

   ```sh title="Query supported code pages"
   tcxwave-ctl display codepages
   ```

## Select CP1252 and write text

Default code page `0x00` (IBM ANPOS `CP998`) blanks `^` (`0x5E`) and `~` (`0x7E`). Switch to `cp1252` (`0x22`) for clean ASCII before writing text:

```sh title="Select CP1252 and write two lines"
tcxwave-ctl display codepage cp1252 --write
tcxwave-ctl display write --line1 "TCxWave 6140-E45" --line2 "Ready: $12.50" --write
```

Clear both lines and hide the cursor when finished:

```sh title="Clear both lines"
tcxwave-ctl display clear --write
```

## Upload 5x8 custom CGRAM glyphs

The LCD controller provides eight 5x8 user-defined slots (`0` to `7`). Upload a built-in preset, 5x8 ASCII art (`#` = on, `.` = off) or 8 hex row bytes, then reference slots with `{0}` through `{7}` in `display write`:

```sh title="Upload preset and custom ASCII-art glyphs"
tcxwave-ctl display glyph --list-presets
tcxwave-ctl display glyph --slot 0 --preset heart --write
tcxwave-ctl display glyph --slot 1 --art ".#.#.,#####,#####,#####,.###.,..#..,.....,....." --write
tcxwave-ctl display write --line1 "{0} Hello {1}" --line2 "Custom 5x8 glyphs" --write
```

Run the reversible built-in demo (`--write` uploads four presets, displays two lines and immediately clears and restores `0x00`):

```sh title="Run reversible custom-font demo"
tcxwave-ctl display demo --write
```

:::warning Firmware v1.32/v1.37 CGRAM caveats
Firmware `v1.32` introduced a check replacing `0x00..0x0F` with ASCII space `0x20` (confirm visually on your `v1.37` display whether `{0}..{7}` render). Firmware `v1.28` to `v1.32` also pulses `PA15` (`/RESET`) every 25 to 35 seconds, wiping CGRAM without restoring it. Run `tcxwave-ctl display keepalive --interval 15 --write` (or enable `tcxwave-display-keepalive.service`) to keep custom glyphs populated.
:::

## Adjust the 2x20 backlight PWM

`0f66:4500` has zero USB HID brightness opcodes. Control 2x20 backlight luminance through NCT6793D `Bank 8 Reg 0x09` (requires root for `/dev/port`):

```sh title="Read and set 2x20 backlight level (0..10)"
sudo tcxwave-ctl display backlight
sudo tcxwave-ctl display backlight-set --level 7 --write
```

:::see-also
- [[reference/customer-display-protocol]]
- [[reference/nct6793d-registers]]
:::
