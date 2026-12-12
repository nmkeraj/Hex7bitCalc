# 7-Bit Hex Calculator

A calculator for 7-bit hex values, the kind used in MIDI and Roland SysEx work. It also has a SysEx checksum tool. It runs in the browser, installs on a phone like an app, and works offline.

**Open it:** https://nmkeraj.github.io/Hex7bitCalc/

Version **v1.0.0** · Author: **nmkeraj**

## What it does

- Every byte holds `00` to `7F`. Overflow carries left, so the value is the sum of each byte × 128ⁿ.
- Shows Hex, Decimal and Checksum for both what you type and the result.
- Supports `+`, `−`, `×`, `÷` (multiply and divide first).
- Press `=` again to repeat the last operation (like a normal calculator).
- Entry line with a cursor: tap it to place the cursor, touch and hold to paste (the phone's usual menu). Keypad and Paste insert at the cursor. Copy button (and Ctrl+C / Ctrl+V). No spaces = hex number (`7F01` = `01 7E 01`, `12345` = `12345h`). With spaces = 7-bit bytes. No space is allowed after a group of 3+ digits (`636 366` becomes `636366`), and after a space a group has at most 2 digits (`12 345` becomes `12 34 5`). Pasted `0x7F01` or `12345h` show without the `0x`/`h`; inside a spaced entry they are written as their 7-bit bytes (`F0 12345h` → `F0 04 46 45`). Commas and sums like `02+01` work too.
- History tape, 3 presets, and a swap-sides button.
- SysEx checksum tool for Roland-style messages.
- Light and dark theme, following your device setting.

Examples:

```
7F + 01 = 01 00        (decimal 128)
40 × 02 = 01 00
02 + 01 = 03, then = 04, = 05
```

## Checksum

`checksum = (128 − (sum of bytes mod 128)) mod 128`

SysEx tool example (the first 5 bytes `F0 41 10 16 12` are skipped, and the trailing `F7` is left out of the sum):

```
F0 41 10 16 12 40 00 7F 41 F7
→ F0 41 10 16 12 40 00 7F 41 00 F7
```

Put `x` where the checksum should go, or leave it out to add it at the end.

## Install on your phone

**iPhone:** open the link above in **Safari**, tap **Share → Add to Home Screen**.

**Android:** open the link in **Chrome**, tap the menu, then **Install app** (or **Add to Home screen**).

Open it once while online. After that it works offline.

## Windows version

1. Go to [Releases](../../releases) and download `Hex7Calc.exe` (zip it first if your mail or chat app blocks `.exe` files).
2. Windows may show "Windows protected your PC". Click **More info → Run anyway**.

To build it yourself you need Python from python.org (tick **Add python.exe to PATH**). All the Windows files are in the [`Windows App`](Windows%20App) folder. Download the repo (**Code → Download ZIP**), unzip it, open the `Windows App` folder and run `build_exe.bat`. It makes `Hex7Calc.exe` in the same folder. To try it without building, run `run_without_building.bat`.

## Files

| File | Purpose |
|---|---|
| `index.html` | The whole app |
| `sw.js` | Service worker, makes it work offline |
| `manifest.json` | Lets it install as an app |
| `icon-180.png`, `icon-512.png` | App icons |
| `Windows App/hex7calc.py` | Windows version (Python/Tkinter) |
| `Windows App/icon.ico` | Windows app icon |
| `Windows App/build_exe.bat` | Builds `Hex7Calc.exe` |
| `Windows App/run_without_building.bat` | Runs the Windows version straight from `hex7calc.py` |

## Updating

When you change the app, also change the version in the About section of `index.html` and the cache name in `sw.js` (for example `hex7-1.0.0` to `hex7-1.0.1`). That makes phones fetch the new files.

## Notes

Made with help from Claude (Anthropic), directed and tested by the author.
