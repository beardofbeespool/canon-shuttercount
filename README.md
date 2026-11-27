# canon-shuttercount

Read the shutter count of **Canon EOS cameras** on Linux. It's free, it reads only, and it never uploads anything.

> **Verified on two cameras only: the EOS R100 and the EOS 2000D.** Other Canon bodies may work (see
> [Supported cameras](#supported-cameras)), but they haven't been tested. If you try one, please report what happened.

```
$ canon-shuttercount
╭─┤ count · eos r100 ├─────────────────────────────────────────╮
│ canon eos r100 · firmware 3-1.1.0                            │
│                                                              │
│ shutter count                                         21,384 │
│ source                                  exact · IMG_0731.JPG │
│ - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -  │
│ camera says                                  21,001–22,000 ✓ │
╰──────────────────────────────────────────────────────────────╯
 read-only · nothing leaves this machine
```

There's also a window (`canon-shuttercount gui`) with the same information. It finds cameras as you plug them in, and it can read photos you drop onto it.

![The shuttercount window in the kvm theme, waiting for a camera](docs/screenshots/main.png)

The look follows a shared house design language; see [docs/DESIGN.md](docs/DESIGN.md).

Many Canon bodies have no menu that shows the count. The R100's isn't decoded by ExifTool either, so until now reading it meant a Mac/iOS app or a Windows tool.

## Supported cameras

| Camera | Status | How the count is read |
|---|---|---|
| **EOS R100** | ✅ Verified (one camera, firmware 1.1.0) | Exact count from the newest photo, checked against the camera's rounded counter |
| **EOS 2000D** | ✅ Verified (one camera, firmware 1.1.0) | Exact count straight from the camera, no photo needed |
| EOS 1500D, EOS Rebel T7, EOS Kiss X90 | ⚠️ Supported, untested | Same camera as the 2000D, sold under a different name in other regions, so it should work the same way |
| EOS R10, EOS R7 | ⚠️ Untested | Photo layout taken from published research |
| Other EOS DSLRs of the 2000D's generation | ⚠️ Untested | Probably send the same exact counter as the 2000D |
| Other mirrorless bodies | ❌ Not supported yet | Their photo layout needs to be added first |

"Verified" means tested by the author on one camera of that model. Readings from untested models may be wrong, so compare them with another tool before relying on them.

## How it works

The tool reads two counters and checks them against each other:

1. **Exact count, from photo metadata.** The R100 writes a private *CameraInfo* block into every
   JPEG and CR3 (Canon maker note, tag `0x000d`). That block holds an exposure counter as a little-endian `u32` at offset `0x0ACF`.
   Over USB, the tool reads only the first 256 KB of the newest few JPEGs. Nothing is saved to disk.
   If you shoot RAW only, one CR3 is read into memory.
2. **Count from the camera.** The tool reads Canon's properties through the same EOS event channel libgphoto2 uses.
   - On the R100, property `0xD167` holds four `u32` words, `16, 1, A, B`, where A and B are whole thousands. B is shown as a range.
   - Older DSLRs such as the 2000D send property `0xD1AC` instead, one exact `u32`. Then that's the shutter count, and no photo is read.

If the exact count doesn't fall inside the camera's range, the tool warns you.

On a test R100 (firmware 1.1.0), the exact counter went up by one per shot, including shots triggered over USB, and stayed inside the `0xD167` range.

## Safety

Over USB the tool uses only standard PTP *read* operations (`GetDeviceInfo`, `GetObjectHandles`, `GetObjectInfo`, `GetPartialObject`, `GetObject`).
It also uses Canon's remote/event-mode handshake to poll properties, which it switches off again when it's done. The tool:

- doesn't take pictures or change settings,
- doesn't write to the card,
- doesn't send Canon's undocumented service commands.

## Install

### AppImage (easiest)

Download `canon-shuttercount-<version>-x86_64.AppImage` from the [releases page](https://github.com/beardofbeespool/canon-shuttercount/releases/latest), make it executable (`chmod +x`, or *Properties → Permissions*), and:

- **double-click it** to open the window, or
- **run it in a terminal** for the command-line tool. All the options below work, and `gui` opens the window from a terminal.

It bundles its own Python, Qt and pyusb. It needs glibc 2.34 or newer (Ubuntu 22.04, Fedora 35, Debian 12 and later).
It uses your system's libusb and X11 helper libraries, and only falls back to its own copies when one is missing.
If your system has no FUSE, add `--appimage-extract-and-run`. You still need the USB permissions below; the window can add the rule for you (`u`).

To build it yourself, see `packaging/build-appimage.sh`.

### From source

```
sudo apt install python3-usb        # or: pip install pyusb
pip install .                        # or run in place: python3 -m canon_shuttercount
pip install '.[gui]'                 # adds the window (PySide6); then: canon-shuttercount-gui
```

### Look

The window and the terminal output share one theme: `kvm` (default), `navy`, `phosphor` or `amber`.
Press `h` in the window to switch; the choice is saved and the terminal follows it. `SHUTTERCOUNT_THEME=amber` overrides it.
Piped output stays plain text for scripts, and `NO_COLOR` turns colors off.

### USB permissions

If you get *permission denied*, your user can't open the camera's USB device.
libgphoto2's packages usually install a udev rule for this. Without one, add `/etc/udev/rules.d/70-canon-camera.rules`
(the same rule the window adds with `u`):

```
SUBSYSTEM=="usb", ATTR{idVendor}=="04a9", MODE="0660", TAG+="uaccess"
```

then run `sudo udevadm control --reload` and replug the camera.

### "Camera is busy"

Only one program can talk to the camera at a time. Close gphoto2, Shotwell, darktable or digiKam tethering, or a file manager that has the camera open.
Some desktops auto-mount cameras via `gvfs-gphoto2-volume-monitor`. Unmount it in the file manager first.

## Usage

```
canon-shuttercount                 # camera on USB, switched on
canon-shuttercount --json          # machine-readable
canon-shuttercount --no-photos     # only the camera's rounded counter
canon-shuttercount -v              # show which files were read
canon-shuttercount --list          # list connected Canon cameras
canon-shuttercount --device 2:5    # pick one when several are connected (BUS:ADDR, or gphoto2's usb:002,005)
canon-shuttercount file IMG_1234.JPG IMG_1235.CR3   # photos already copied off the card
canon-shuttercount gui             # the window
```

Turn the camera's auto power-off off while using it, or it may drop off USB in the middle of a read.

The exact count needs at least one photo taken by the camera still on the card. On a freshly formatted card, take one shot first.

If several Canon cameras are connected, the tool reads the R100. Use `--device` to choose a different one.

## Limitations

- Verified on one R100 and one 2000D, both firmware 1.1.0. Reports from other models and firmware versions are welcome.
  Run with `-v --json` and include the output, after removing anything you don't want to share.
- The photo counter counts exposures, so electronic and mechanical shutter shots aren't separated.
  It isn't yet known whether it survives a factory reset.
- On the 2000D, the count is Canon property `0xD1AC`, the value gphoto2 shows as `/main/status/shuttercounter`.
  Its photos don't hold a shutter count: the only counter there is the file number.

## Credits

- Photo counter location for the R100/R10/R7:
  [4eloveek/canon-r-shutter-checker](https://github.com/4eloveek/canon-r-shutter-checker) (MIT).
- `0xD167` layout:
  [DigitalN/Open-Shutter-Count](https://github.com/DigitalN/Open-Shutter-Count) R8 notes, building on
  [mvisonneau/openshuttercounter](https://github.com/mvisonneau/openshuttercounter).
- PTP/EOS event protocol: [libgphoto2](https://github.com/gphoto/libgphoto2).

No code is copied from these projects; only the published file and protocol layouts are used.

Not affiliated with Canon.

## License

MIT. See [LICENSE](LICENSE).
