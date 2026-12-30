# broken-screen-android-rescue

> К сожалению, этого описания пока нет на русском. Его можно перевести самостоятельно, например встроенным переводчиком браузера.

Access and recover data from an Android phone whose **screen is completely dead**
— over a USB cable, **without root** and **without USB debugging being enabled
beforehand**.

The phone in the original case was a Xiaomi Redmi Note 10S (MIUI 14 / Android 13)
that had been dropped: the display and touch were gone, but Android itself was
still running. Everything here treats the phone as a *headless computer* and
climbs a small ladder from "black screen" to full control.

> **This whole toolkit, and the method below, were built by the AI model
> Claude Opus 4.8** during a live troubleshooting session, driving a real broken
> phone step by step.

## Easiest path first — and what this repo is actually for

If you know the owner's account, **try the cloud first**. Data that was synced
— notes, contacts, calendar, sometimes photos — is often already readable from
any browser via the owner's **Xiaomi / Mi Cloud** (or **Google**) account, with
no cable and no access to the device at all. For that data it is the fastest
route by far.

But it is usually not enough. In the original case the **notes** were in fact
recovered through the Mi account — yet the **photos and videos (~16 GB) were not
all in any cloud**, and came off the phone only through the USB → ADB method
below. Pulling the complete on-device media library, and anything that was never
synced, is exactly what this toolkit is for. Use the cloud for synced data; use
this repo when you need the device itself.

## The idea (the ladder)

1. **Is the phone even alive?** A dead screen doesn't mean a dead phone. Plugged
   in over USB, the computer still enumerates it — so Android is running; only
   the display/touch are gone.
2. **Type without a screen — HID over AOA.** Android's *Open Accessory* protocol
   lets a USB host register itself as a **keyboard and an absolute-coordinate
   stylus**, with **no USB debugging required**. That gives blind-but-real key
   presses, taps and swipes — enough to enter the lock-screen password and drive
   menus. (`phone.py`)
3. **Open storage.** After unlocking, pick "File transfer" in the USB popup
   (blindly, via the virtual keyboard) and read files over MTP. (`phone.py`)
4. **Give yourself eyes.** Make the phone **screenshot itself** (its own
   screenshot key), then copy that image to the PC and look at it. Repeat:
   tap blind → screenshot → look → tap more accurately. (`phone.py`, `fetch.ps1`)
5. **Bootstrap a real channel.** Guided by screenshots, enable Developer options
   and USB debugging, and authorize the computer. A tiny from-scratch **ADB
   client over raw USB** (own temporary key) then reads the live view tree
   (`uiautomator`) and runs shell commands — fast and precise. (`adbc.py`,
   `uilib.py`)
6. **Pull the data.** With ADB up, copy every photo/video file-by-file with size
   verification. (`copy_adb.py`)

A graphic **pattern** lock on an app is the hard part: the virtual pen can type
reliably but tracing a precise 9-dot gesture on a blind, screenshot-blocked lock
screen is finicky — see `notes_pattern.py` and `docs/METHOD.md` for both the
HID-pen and `adb input motionevent` approaches.

## Requirements

- Windows 11 + WSL2 (Ubuntu), **or** plain Linux
- `usbipd-win` (to pass the USB device into WSL)
- Python 3 with access to `libusb-1.0`
- The phone's own unlock password (and, for an app lock, the owner's pattern)

## Quick usage

```bash
# pass the phone into WSL (Windows, admin PowerShell):
usbipd bind   --hardware-id 2717:ff40
usbipd attach --wsl Ubuntu --hardware-id 2717:ff40

# in WSL:
python3 phone.py probe            # is it alive? AOA version? MTP?
python3 phone.py unlock           # you type the password into the prompt
python3 phone.py shot out.jpg     # make the phone screenshot itself and pull it
python3 adbc.py   pair -          # authorize ADB (confirm the on-device dialog)
python3 copy_adb.py ./pulled      # copy all photos/videos, verified by size
```

## Files

| File | What it is |
|------|------------|
| `phone.py` | AOA HID keyboard + stylus, MTP reader, unlock/screenshot helpers |
| `adbc.py` | minimal ADB client over libusb (own RSA key) |
| `uilib.py` | read the on-screen view tree via uiautomator |
| `copy_adb.py` | reliable, resumable, size-verified media copy |
| `notes_pattern.py` | replay a known lock pattern with the virtual pen |
| `view.py` | stitch pulled screenshots into one image |
| `cycle.sh`, `nav.sh`, `fetch.ps1` | Windows/WSL/usbipd glue (adjust paths) |
| `docs/METHOD.md` | step-by-step writeup (pattern example is a placeholder) |

## Legitimate use

This is for recovering **your own** device, or one you have the owner's explicit
permission to access (e.g. a broken phone handed to you for repair, with the
password provided — the original case). It performs only what a person physically
holding the unlocked phone could do; it does **not** break encryption, bypass a
lock without the real password/pattern, or extract data from a device you are not
authorized to use. Pattern replay only re-enters a pattern the owner already
knows. Don't use it on anyone else's phone.

## Credits

Method and code by **Claude Opus 4.8**. MIT licensed.
