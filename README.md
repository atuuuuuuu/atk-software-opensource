# atk-software-opensource

Open source apps for ATK mice on the ATK 8K wireless dongle (USB `373b:1031`). No account or cloud service.

There are three ways to use it, all built on the same rules and the same device table (`atk/web/atk.json`):

- **Web app**: runs in Chrome or Edge and talks to the dongle directly over WebHID. Nothing to install.
- **Mac app**: native SwiftUI app with a main window and a menu bar icon for quick DPI and polling rate switching.
- **Python library and CLI**: for scripts and the terminal.

Not affiliated with or endorsed by ATK. Use at your own risk.

## What it does

- Edit DPI stages: 1 to 8 stages, separate X and Y values, active stage, indicator LED color per stage (on mice that have the LED)
- Set the polling rate from 125 to 8000 Hz
- Sensor and button settings: lift-off distance, button debounce, motion sync, angle snapping, ripple control and competitive sensor mode. These are decoded from ATK HUB but not yet tested on hardware.
- The real product photo for the ATK F1 Ultimate and F1 Ultra, loaded from ATK's website (not bundled here). Other models get a drawing.
- Light and dark mode
- Show the model, sensor, firmware and battery level
- Mouse viewer: a live diagram that lights up each button, spins the wheel and traces movement
- Test bench: measured polling rate, clicks per second with a switch chatter check, true DPI measurement with raw pointer lock, a sketch pad for jitter and angle snapping
- Backup and restore of every setting the app can change

## Install and run

Web app: open https://atuuuuuuu.github.io/atk-software-opensource/ in Chrome or Edge ([demo](https://atuuuuuuu.github.io/atk-software-opensource/?demo)). To run it locally, serve `atk/web/` with any web server, or run the bundled one:

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/atk ui          # serves the web app on http://127.0.0.1:8765
```

Click Connect and pick the ATK dongle. WebHID needs Chrome or Edge and a secure page (`https://` or `127.0.0.1`). Add `?demo` to the URL to try a simulated F1 Ultimate without a mouse.

Mac app (macOS 14 or later, Apple silicon and Intel): download `ATK.dmg` from the [latest release](https://github.com/atuuuuuuu/atk-software-opensource/releases/latest) and drag ATK to Applications. The app is not notarized, so macOS blocks the first launch: open System Settings > Privacy & Security and click Open Anyway, or run `xattr -dr com.apple.quarantine /Applications/ATK.app`.

To build it yourself (Xcode command line tools):

```sh
mac/build-app.sh          # builds mac/build/ATK.app
mac/package.sh            # builds mac/build/ATK.dmg
open mac/build/ATK.app --args --demo   # --demo for the simulated mouse
```

Command line:

```sh
atk                                  # show settings
atk set --rate 4000 --dpi 400 800 1600x1200 --stage 2
atk set --extra motion_sync=0 --extra debounce=8
atk backup settings.json
atk restore settings.json
```

## Safety

The app is built so it cannot brick the mouse:

- It only sends seven commands: status, battery, read EEPROM, write EEPROM, model ID, firmware version and dongle version. Pairing, factory reset and firmware update commands are never sent.
- It only writes these EEPROM ranges: polling rate and stage count (`0x00`-`0x05`), DPI stages (`0x0C`-`0x2B`), DPI colors (`0x2C`-`0x4B`) and the six sensor and button settings (two bytes each, listed under `extras` in `atk/web/atk.json`). Python, the web app and the Mac app each enforce this for every packet. Key mapping and macros are never written.
- Every value is validated before anything is written, and every written packet is read back and compared.
- Only bytes that change are written.
- Before its first change in each session it saves a backup (the CLI to `~/.atk-mouse/backups/`, the web app to browser storage, the Mac app to its preferences).
- Models whose DPI encoding has not been tested on real hardware are read-only.
- Before every write the model ID is read again, so a newly paired mouse is never written with another model's encoding.

## Supported mice

The dongle reports the paired mouse's CID and MID. `atk/web/atk.json` maps 165 CID/MID pairs to a model and sensor. The table comes from ATK's web driver. Each sensor family stores DPI differently (`atk/dpi.py`, `atk/web/core.js`, `mac/Sources/ATKCore/DPI.swift`):

| Sensor | DPI range | Tested on hardware |
|---|---|---|
| PAW3950 Ultra | 10-42000 | yes (ATK F1 Ultimate) |
| PAW3950, PAW3950 DM, PAW3395 Ultra | 50-30000 | no |
| PAW3395 | 50-26000 | no |
| CORE 26K | 50-26000 | no |
| PAW3311, PAW3315, PAW3395 SE | 50-10000 | no |
| PAW3955 Master | not supported | no |

If you own one of the untested mice, run `atk` (read-only) and compare its DPI stages with ATK HUB. If they match, please open an issue so the sensor can be marked as tested.

## API

Python:

```python
from atk import Mouse

with Mouse.open() as m:
    print(m.info())        # Info(model='ATK F1 Ultimate', sensor='PAW3950Ultra', ...)
    print(m.settings())    # Settings(polling_rate=1000, stages=[(400, 400), ...], active_stage=2, colors=[...])
    m.apply(polling_rate=2000, stages=[400, 800, (1600, 1200)], active_stage=1)
    m.snap_dpi(12345)      # 12350, the nearest value the sensor can store
```

`apply` changes any subset of settings in one validated, verified write. It raises `MouseError` on bad input and `Asleep` when the mouse is asleep.

JavaScript (`atk/web/mouse.js`, used by the web app):

```js
const mouse = new Mouse(spec, await WebHidTransport.request(spec));
await mouse.getInfo();
await mouse.apply({ pollingRate: 2000, stages: [[400, 400], [800, 800]], activeStage: 1, extras: { motion_sync: 0 } });
```

Swift (`ATKCore`):

```swift
let mouse = Mouse(transport: try HIDTransport.find())
var s = try await mouse.settings()
s.pollingRate = 2000
try await mouse.apply(s, extras: ["motion_sync": 0])
```

## Protocol

HID report `0x08`, 16 bytes: `cmd, 0, addr_hi, addr_lo, length, data[10], checksum`, where `checksum = (0x55 - (0x08 + sum of the first 15 bytes)) & 0xFF`. Settings are stored as value and check byte pairs, `check = (0x55 - value) & 0xFF`. Details are in `atk/protocol.py` and `atk/dpi.py`.

## Development

```sh
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest            # Python
node --test tests/js/       # web app
cd mac && swift test        # Mac app
```

All three run against a fake dongle seeded with an EEPROM dump from a real ATK F1 Ultimate, and share the DPI test vectors in `atk/web/atk.json`. After changing `atk/web/atk.json`, run `mac/sync-spec.sh`; a Swift test fails if the copies differ.

The product photos belong to ATK and are loaded from their CDN at runtime.

There are a couple of hidden extras in the web app. Read `app.js` if you want spoilers.
