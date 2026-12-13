# atk-software-opensource

An open source app for ATK mice on the ATK 8K wireless dongle (USB `373b:1031`). It runs locally in your browser, talks to the dongle over HID and needs no account or cloud service.

Not affiliated with or endorsed by ATK. Use at your own risk.

## What it does

- Edit DPI stages: 1 to 8 stages, separate X and Y values, active stage, indicator LED color per stage
- Set the polling rate from 125 to 8000 Hz
- Show the model, sensor, firmware and battery level
- Mouse viewer: a live diagram that lights up each button, spins the wheel and traces movement
- Test bench: measured polling rate, clicks per second with a switch chatter check, true DPI measurement with raw pointer lock, a sketch pad for jitter and angle snapping
- Backup and restore of every setting the app can change

## Install and run

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/atk ui          # opens http://127.0.0.1:8765
```

Command line:

```sh
atk                                  # show settings
atk set --rate 4000 --dpi 400 800 1600x1200 --stage 2
atk backup settings.json
atk restore settings.json
```

## Safety

The app is built so it cannot brick the mouse:

- It only sends seven commands: status, battery, read EEPROM, write EEPROM, model ID, firmware version and dongle version. Pairing, factory reset and firmware update commands are never sent.
- It only writes three EEPROM ranges: polling rate and stage count (`0x00`-`0x05`), DPI stages (`0x0C`-`0x2B`) and DPI colors (`0x2C`-`0x4B`). `atk/protocol.py` enforces this for every packet.
- Every value is validated before anything is written, and every written packet is read back and compared.
- Only bytes that change are written.
- Before its first change in each session it saves a backup to `~/.atk-mouse/backups/`.
- Models whose DPI encoding has not been tested on real hardware are read-only. Pass `--allow-untested` to change that.

## Supported mice

The dongle reports the paired mouse's CID and MID. `atk/devices.py` maps 165 CID/MID pairs to a model and sensor. The table comes from ATK's web driver. Each sensor family stores DPI differently (`atk/dpi.py`):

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

HTTP (the web app uses this; it only listens on 127.0.0.1):

| Method | Path | Body or query | Returns |
|---|---|---|---|
| GET | `/api/status` | | device info, awake, battery, settings |
| PUT | `/api/settings` | `{polling_rate?, stages?, active_stage?, colors?}` | new settings |
| GET | `/api/snap` | `?dpi=12345` | `{"dpi": 12350}` |
| GET | `/api/backup` | | backup JSON |
| POST | `/api/restore` | a backup | new settings |
| GET | `/api/log` | | recent HID packets |

Requests that change settings need the header `X-ATK: 1` and a JSON body. Errors come back as `{"error": "..."}` with status 400 (bad input), 409 (mouse asleep) or 503 (no dongle).

## Protocol

HID report `0x08`, 16 bytes: `cmd, 0, addr_hi, addr_lo, length, data[10], checksum`, where `checksum = (0x55 - (0x08 + sum of the first 15 bytes)) & 0xFF`. Settings are stored as value and check byte pairs, `check = (0x55 - value) & 0xFF`. Details are in `atk/protocol.py` and `atk/dpi.py`.

## Development

```sh
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

The tests run against a fake dongle (`tests/fake.py`) seeded with an EEPROM dump from a real ATK F1 Ultimate.

There are a couple of hidden extras in the web app. Read `app.js` if you want spoilers.
