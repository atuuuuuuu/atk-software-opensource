"""High-level API for an ATK mouse behind the 8K dongle.

    from atk import Mouse

    with Mouse.open() as m:
        print(m.info(), m.settings())
        m.apply(polling_rate=2000, stages=[400, 800, 1600], active_stage=1)

Safety rules, all enforced here:
- Only the commands in protocol.SAFE_COMMANDS are ever sent.
- Only the EEPROM ranges in protocol.WRITABLE are ever written.
- Every value is validated before the first byte is written.
- Every written packet is read back and compared.
- The writable EEPROM is saved to a backup file before the first write.
- Models whose DPI encoding has not been tested on hardware are read-only
  unless allow_untested=True.
"""
import json
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Protocol

from . import protocol as p
from .devices import lookup
from .dpi import DpiError, Sensor
from .spec import EXTRAS, extra_options

VENDOR_ID = 0x373B
USAGE_PAGE = 0xFF02  # HID collection that carries report 0x08
DONGLES = {0x1031: "ATK 8K Dongle"}  # product ID -> name; tested dongles only
DEFAULT_BACKUP_DIR = Path.home() / ".atk-mouse" / "backups"
BACKUP_FORMAT = 1


class MouseError(Exception):
    pass


class NotFound(MouseError):
    pass


class Asleep(MouseError):
    """The dongle answers but the mouse does not: move the mouse to wake it."""


class Transport(Protocol):
    def write(self, packet: bytes) -> None: ...  # 16 bytes, without report ID
    def read(self, timeout_ms: int) -> bytes | None: ...
    def close(self) -> None: ...


class HidTransport:
    def __init__(self, path: bytes):
        import hid  # imported here so the rest of the package works without hidapi

        self._dev = hid.device()
        self._dev.open_path(path)

    @classmethod
    def find(cls) -> tuple["HidTransport", int]:
        import hid

        for d in hid.enumerate(VENDOR_ID):
            if d["product_id"] in DONGLES and d["usage_page"] == USAGE_PAGE:
                return cls(d["path"]), d["product_id"]
        raise NotFound("No ATK 8K dongle found. Plug in the dongle or the cable.")

    def write(self, packet: bytes) -> None:
        self._dev.write(bytes([p.REPORT_ID]) + packet)

    def read(self, timeout_ms: int) -> bytes | None:
        # hidapi treats 0 as "block forever", so never pass it
        r = self._dev.read(p.PACKET_LEN + 1, max(1, timeout_ms))
        return bytes(r) if r else None

    def close(self) -> None:
        self._dev.close()


@dataclass(frozen=True)
class Info:
    model: str
    sensor: str
    cid: int
    mid: int
    firmware: str
    dongle: str
    min_dpi: int
    max_dpi: int
    tested: bool  # DPI encoding checked on real hardware
    writable: bool  # this session may change settings


@dataclass(frozen=True)
class Settings:
    polling_rate: int
    stages: list[tuple[int, int]]  # (x, y) DPI per stage
    active_stage: int  # 0-based index into stages
    colors: list[str] = field(default_factory=list)  # "#rrggbb" per stage

    def to_json(self) -> dict:
        return {**asdict(self), "stages": [list(s) for s in self.stages]}


class Mouse:
    def __init__(self, transport: Transport, product_id: int = 0x1031, *,
                 allow_untested: bool = False, backup_dir: Path | None = DEFAULT_BACKUP_DIR):
        self._t = transport
        self._pid = product_id
        self._allow_untested = allow_untested
        self._backup_dir = backup_dir
        self._backed_up = False
        self._lock = threading.RLock()
        self._info: Info | None = None
        self._sensor: Sensor | None = None
        self.log: deque[dict] = deque(maxlen=400)  # recent packets, for the UI

    @classmethod
    def open(cls, **kwargs) -> "Mouse":
        transport, pid = HidTransport.find()
        return cls(transport, pid, **kwargs)

    def close(self) -> None:
        self._t.close()

    def __enter__(self) -> "Mouse":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # transport

    def _xfer(self, packet: bytes, timeout: float = 0.5) -> p.Reply:
        with self._lock:
            while self._t.read(0):  # drop stale replies
                pass
            self._t.write(packet)
            self._log("out", packet)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                raw = self._t.read(50)
                if not raw:
                    continue
                self._log("in", raw)
                try:
                    r = p.parse(raw)
                except p.ProtocolError:
                    continue  # a different report or a corrupt packet
                if r.cmd == packet[0] and r.addr == (packet[2] << 8 | packet[3]):
                    return r
        if packet[0] != p.Cmd.GET_STATUS and not self.is_awake():
            raise Asleep("The mouse is asleep. Move it to wake it up, then try again.")
        raise MouseError(f"No reply to command {packet[0]:#04x}")

    def _log(self, direction: str, raw: bytes) -> None:
        self.log.append({"t": time.time(), "dir": direction, "hex": raw[-p.PACKET_LEN:].hex(" ")})

    # reads

    def is_awake(self) -> bool:
        return bool(self._xfer(p.build(p.Cmd.GET_STATUS)).data[0])

    def battery(self) -> int:
        """Battery level in percent."""
        return self._xfer(p.build(p.Cmd.GET_BATTERY)).data[0]

    def read(self, addr: int, length: int) -> bytes:
        out = b""
        for i in range(0, length, p.MAX_DATA):
            n = min(p.MAX_DATA, length - i)
            out += self._xfer(p.build(p.Cmd.GET_EEPROM, addr + i, length=n)).data[:n]
        return out

    def _check_model(self) -> Info:
        """Re-read CID/MID so a mouse paired mid-session never gets another model's encoding."""
        d = self._xfer(p.build(p.Cmd.GET_CID_MID)).data
        if self._info and (d[0], d[1]) != (self._info.cid, self._info.mid):
            self._info = None
        info = self.info()
        if not info.writable:
            raise MouseError(f"{info.model} ({info.sensor}) is read-only: its DPI encoding is untested."
                             " Pass allow_untested=True to override.")
        return info

    def info(self) -> Info:
        if self._info is None:
            d = self._xfer(p.build(p.Cmd.GET_CID_MID)).data
            cid, mid = d[0], d[1]
            v = self._xfer(p.build(p.Cmd.GET_VERSION)).data
            found = lookup(cid, mid)
            name, sensor = found if found else (f"Unknown mouse (CID {cid}, MID {mid})", None)
            self._sensor = sensor
            tested = bool(sensor and sensor.tested)
            self._info = Info(
                model=name, sensor=sensor.name if sensor else "unknown", cid=cid, mid=mid,
                firmware=f"{v[0]}.{v[1]}", dongle=DONGLES.get(self._pid, hex(self._pid)),
                min_dpi=sensor.min_dpi if sensor else 0, max_dpi=sensor.max_dpi if sensor else 0,
                tested=tested,
                writable=bool(sensor and sensor.family and (tested or self._allow_untested)))
        return self._info

    def settings(self) -> Settings:
        rate_byte, count, active = self._pairs(self.read(p.Addr.REPORT_RATE, 6))
        rates = {v: k for k, v in p.POLLING_RATES.items()}
        if rate_byte not in rates or not 1 <= count <= p.MAX_STAGES or active >= count:
            raise MouseError(f"Unexpected values in EEPROM: rate {rate_byte}, stages {count}, active {active}")
        self.info()
        size = count * p.STAGE_SIZE
        raw = self.read(p.Addr.DPI_STAGES, size)
        stages = [self._sensor.decode(raw[i:i + 4]) for i in range(0, size, 4)] if self._sensor and self._sensor.family else []
        colors = self.read(p.Addr.DPI_COLORS, size)
        return Settings(rates[rate_byte], stages, active,
                        [f"#{colors[i]:02x}{colors[i + 1]:02x}{colors[i + 2]:02x}" for i in range(0, size, 4)])

    def extras(self) -> dict[str, int | None]:
        """Extra settings (lift-off, debounce, motion sync...). None: unreadable value."""
        return {k: p.checked_pairs(self.read(e["addr"], 2))[0] for k, e in EXTRAS.items()}

    @staticmethod
    def _pairs(data: bytes) -> list[int]:
        values = p.checked_pairs(data)
        if None in values:
            raise MouseError("EEPROM check byte mismatch; refusing to continue")
        return values

    # writes

    def apply(self, *, polling_rate: int | None = None,
              stages: Iterable[int | tuple[int, int]] | None = None,
              active_stage: int | None = None, colors: Iterable[str] | None = None,
              extras: dict[str, int] | None = None) -> Settings:
        """Change any subset of settings. Validates everything, then writes only changed bytes."""
        with self._lock:
            self._check_model()
            cur = self.settings()
            rate = cur.polling_rate if polling_rate is None else polling_rate
            if rate not in p.POLLING_RATES:
                raise MouseError(f"Polling rate must be one of {sorted(p.POLLING_RATES)}")
            try:
                new_stages = cur.stages if stages is None else [(s, s) if isinstance(s, int) else tuple(s) for s in stages]
            except TypeError as e:
                raise MouseError("Stages must be numbers or (x, y) pairs") from e
            if not 1 <= len(new_stages) <= p.MAX_STAGES:
                raise MouseError(f"Give 1 to {p.MAX_STAGES} DPI stages")
            try:
                stage_bytes = b"".join(self._sensor.encode(int(x), int(y)) for x, y in new_stages)
            except (DpiError, TypeError, ValueError) as e:
                raise MouseError(str(e)) from e
            active = cur.active_stage if active_stage is None else active_stage
            if active_stage is None and active >= len(new_stages):
                active = len(new_stages) - 1
            if not isinstance(active, int) or not 0 <= active < len(new_stages):
                raise MouseError(f"Active stage must be 0-{len(new_stages) - 1}")
            color_list = list(cur.colors if colors is None else colors)
            color_list += ["#ffffff"] * (len(new_stages) - len(color_list))
            color_bytes = b"".join(_color(c) for c in color_list[:len(new_stages)])
            extra_writes = []
            for key, value in (extras or {}).items():
                if key not in EXTRAS:
                    raise MouseError(f"Unknown setting {key!r}")
                if value not in extra_options(key, self._info.sensor):
                    raise MouseError(f"{EXTRAS[key]['label']} cannot be {value!r}")
                extra_writes.append((EXTRAS[key]["addr"], bytes([value, p.check(value)])))
            count = len(new_stages)
            rate_block = bytes(b for v in (p.POLLING_RATES[rate], count, active) for b in (v, p.check(v)))

            self._backup_once()
            # Stage data first, so the stage count never points at unwritten stages.
            self._write(p.Addr.DPI_STAGES, stage_bytes)
            self._write(p.Addr.DPI_COLORS, color_bytes)
            self._write(p.Addr.REPORT_RATE, rate_block)
            for addr, data in extra_writes:
                self._write(addr, data)
            return self.settings()

    def set_polling_rate(self, hz: int) -> Settings:
        return self.apply(polling_rate=hz)

    def set_dpi_stages(self, stages: Iterable[int | tuple[int, int]]) -> Settings:
        return self.apply(stages=stages)

    def set_active_stage(self, index: int) -> Settings:
        return self.apply(active_stage=index)

    def snap_dpi(self, dpi: int) -> int:
        """Nearest DPI the sensor can store."""
        self.info()
        if not self._sensor or not self._sensor.family:
            raise MouseError("DPI encoding for this sensor is not supported")
        return self._sensor.snap(dpi)

    def _write(self, addr: int, data: bytes) -> None:
        current = self.read(addr, len(data))
        for i in range(0, len(data), p.MAX_DATA):
            chunk = data[i:i + p.MAX_DATA]
            if current[i:i + len(chunk)] == chunk:
                continue  # unchanged: save EEPROM wear
            self._xfer(p.build(p.Cmd.SET_EEPROM, addr + i, chunk))
            if self.read(addr + i, len(chunk)) != chunk:
                raise MouseError(f"Write to EEPROM {addr + i:#06x} did not verify")

    # backup and restore

    def backup(self) -> dict:
        info = self.info()
        return {"format": BACKUP_FORMAT, "model": info.model, "cid": info.cid, "mid": info.mid,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "eeprom": {f"{a:#06x}": self.read(a, b - a).hex() for a, b in p.WRITABLE}}

    def restore(self, backup: dict) -> Settings:
        """Write a backup made by backup() back to the same model."""
        info = self._check_model()
        if backup.get("format") != BACKUP_FORMAT:
            raise MouseError("Not a backup file from this tool")
        if (backup.get("cid"), backup.get("mid")) != (info.cid, info.mid):
            raise MouseError(f"Backup is for {backup.get('model')}, not {info.model}")
        try:
            blocks = {int(k, 16): bytes.fromhex(v) for k, v in backup["eeprom"].items()}
        except (KeyError, ValueError, AttributeError) as e:
            raise MouseError("Backup file is damaged") from e
        expected = {a: b - a for a, b in p.WRITABLE}
        if {a: len(d) for a, d in blocks.items()} != expected:
            raise MouseError("Backup file does not match the expected EEPROM layout")
        rate, count, active = self._pairs(blocks[p.Addr.REPORT_RATE])
        stages = blocks[p.Addr.DPI_STAGES][:count * p.STAGE_SIZE]
        if rate not in p.POLLING_RATES.values() or not 1 <= count <= p.MAX_STAGES or active >= count:
            raise MouseError("Backup file holds invalid settings")
        if self._sensor and self._sensor.family:
            for i in range(0, len(stages), 4):
                self._sensor.decode(stages[i:i + 4])  # raises on a bad check byte
        with self._lock:
            self._backup_once()
            for a in (p.Addr.DPI_STAGES, p.Addr.DPI_COLORS, p.Addr.REPORT_RATE):
                self._write(a, blocks[a])
        return self.settings()

    def _backup_once(self) -> None:
        if self._backed_up or self._backup_dir is None:
            return
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        path = self._backup_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{self.info().mid}.json"
        path.write_text(json.dumps(self.backup(), indent=2))
        self._backed_up = True


def _color(value: str) -> bytes:
    v = str(value).lstrip("#")
    if len(v) != 6:
        raise MouseError(f"Color {value!r} must look like #rrggbb")
    try:
        rgb = bytes.fromhex(v)
    except ValueError as e:
        raise MouseError(f"Color {value!r} must look like #rrggbb") from e
    return rgb + bytes([p.check(sum(rgb) & 0xFF)])
