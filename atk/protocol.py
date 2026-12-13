"""Wire format of the ATK 8K dongle vendor protocol.

Every message is HID report 0x08 with 16 bytes:

    cmd, 0x00, addr_hi, addr_lo, length, data[10], checksum

checksum = (0x55 - (0x08 + sum of the first 15 bytes)) & 0xFF. Replies use
the same layout and echo cmd, address and length.

Settings live in the mouse's EEPROM. Each setting byte is followed by a check
byte equal to (0x55 - value) & 0xFF.
"""
from dataclasses import dataclass
from enum import IntEnum

from .spec import EXTRAS

REPORT_ID = 0x08
PACKET_LEN = 16
MAX_DATA = 10


class Cmd(IntEnum):
    GET_STATUS = 0x03  # answered by the dongle
    GET_BATTERY = 0x04
    SET_EEPROM = 0x07
    GET_EEPROM = 0x08
    GET_CID_MID = 0x10
    GET_VERSION = 0x12
    GET_DONGLE_VERSION = 0x1D


# The only commands this library sends. Pairing, factory reset and firmware
# update commands exist in the protocol and are deliberately left out.
SAFE_COMMANDS = frozenset(Cmd)


class Addr(IntEnum):
    REPORT_RATE = 0x00  # rate, check, stage count, check, active stage, check
    DPI_STAGES = 0x0C  # 8 stages x (x, y, ex, check)
    DPI_COLORS = 0x2C  # 8 stages x (r, g, b, check), the DPI indicator LED


MAX_STAGES = 8
STAGE_SIZE = 4

# EEPROM ranges this library may write: [start, end).
WRITABLE = (
    (Addr.REPORT_RATE, Addr.REPORT_RATE + 6),
    (Addr.DPI_STAGES, Addr.DPI_STAGES + MAX_STAGES * STAGE_SIZE),
    (Addr.DPI_COLORS, Addr.DPI_COLORS + MAX_STAGES * STAGE_SIZE),
    *((e["addr"], e["addr"] + 2) for e in EXTRAS.values()),  # value + check byte
)

# Polling rate in Hz -> stored byte.
POLLING_RATES = {125: 0x08, 250: 0x04, 500: 0x02, 1000: 0x01, 2000: 0x10, 4000: 0x20, 8000: 0x40}


class ProtocolError(Exception):
    pass


def check(value: int) -> int:
    return (0x55 - value) & 0xFF


def build(cmd: int, addr: int = 0, data: bytes = b"", length: int | None = None) -> bytes:
    if cmd not in SAFE_COMMANDS:
        raise ProtocolError(f"command {cmd:#04x} is not allowed")
    if len(data) > MAX_DATA:
        raise ProtocolError(f"at most {MAX_DATA} data bytes per packet")
    if not 0 <= addr <= 0xFFFF:
        raise ProtocolError(f"address {addr:#x} out of range")
    if cmd == Cmd.SET_EEPROM and not is_writable(addr, len(data)):
        raise ProtocolError(f"EEPROM {addr:#06x}+{len(data)} is outside the writable ranges")
    p = bytearray(PACKET_LEN)
    p[0], p[2], p[3] = cmd, addr >> 8, addr & 0xFF
    p[4] = len(data) if length is None else length
    p[5:5 + len(data)] = data
    p[15] = check(REPORT_ID + sum(p[:15]))
    return bytes(p)


def is_writable(addr: int, length: int) -> bool:
    return any(start <= addr and addr + length <= end for start, end in WRITABLE)


@dataclass(frozen=True)
class Reply:
    cmd: int
    addr: int
    length: int
    data: bytes  # the 10 payload bytes


def parse(raw: bytes) -> Reply:
    """Parse a reply. Accepts it with or without the leading report ID."""
    if len(raw) == PACKET_LEN + 1 and raw[0] == REPORT_ID:
        raw = raw[1:]
    if len(raw) != PACKET_LEN:
        raise ProtocolError(f"reply has {len(raw)} bytes, expected {PACKET_LEN}")
    if raw[15] != check(REPORT_ID + sum(raw[:15])):
        raise ProtocolError("reply checksum mismatch")
    return Reply(raw[0], raw[2] << 8 | raw[3], raw[4], bytes(raw[5:15]))


def checked_pairs(data: bytes) -> list[int | None]:
    """Decode value/check byte pairs; None marks a pair whose check byte is wrong."""
    return [v if c == check(v) else None for v, c in zip(data[::2], data[1::2])]
