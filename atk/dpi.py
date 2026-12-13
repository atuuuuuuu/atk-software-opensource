"""DPI encoding for every sensor family the ATK HUB knows.

A DPI stage is 4 bytes: x, y, ex, check. Each axis stores a 10-bit index:
the low 8 bits in x or y, the high 2 bits in ex. ex also holds 2 flag bits
per axis:

    ex bit 7-6  y index bits 9-8      ex bit 3-2  x index bits 9-8
    ex bit 5-4  y flags               ex bit 1-0  x flags

Flag bit 1 means "high range" and flag bit 0 means "doubled". What the index
and flags mean depends on the sensor, so each family below has its own rule.
The rules come from the ATK HUB web driver (v3.2.35). Only PAW3950 Ultra is
tested on hardware (ATK F1 Ultimate).
"""
from dataclasses import dataclass
from typing import Callable

from .protocol import check

HIGH, DOUBLE = 0b10, 0b01


class DpiError(ValueError):
    pass


def _table(hex_bytes: bytes) -> tuple[int, ...]:
    # Index i holds the register value for (i + 1) * 50 DPI.
    return tuple(hex_bytes)


# Lookup tables for 50..10000 DPI in 50 DPI steps.
TABLE_A = _table(bytes.fromhex(
    "01020304050608090a0b0c0e0f10111314151617191a1b1c1d1e2021222324262728292a2c2d2e2f3032"
    "3334353637393a3b3c3d3f4041424345464748494b4c4d4e4f50525354555658595a5b5c5e5f60616264"
    "65666768696b6c6d6e6f71727374757778797a7b7d7e7f80818384858687888a8b8c8d8e909192939496"
    "9798999a9c9d9e9fa0a1a3a4a5a6a7a9aaabacadafb0b1b2b3b5b6b7b8b9babcbdbebfc0c2c3c4c5c6c8"
    "c9cacbcccecfd0d1d2d3d5d6d7d8d9dbdcdddedfe1e2e3e4e5e7e8e9eaebedee"))
TABLE_B = _table(bytes([
    1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25, 27, 28, 29,
    30, 31, 32, 34, 35, 36, 37, 38, 39, 41, 42, 43, 44, 45, 47, 48, 49, 50, 51, 52, 54, 55, 56,
    57, 58, 59, 61, 62, 63, 64, 65, 67, 68, 69, 70, 71, 72, 74, 75, 76, 77, 78, 79, 81, 82, 83,
    84, 85, 87, 88, 89, 90, 91, 92, 94, 95, 96, 97, 98, 99, 101, 102, 103, 104, 105, 107, 108,
    109, 110, 111, 112, 114, 115, 116, 117, 118, 119, 121, 122, 123, 124, 125, 127, 128, 129,
    130, 131, 132, 134, 135, 136, 137, 138, 139, 141, 142, 143, 144, 145, 147, 148, 149, 150,
    151, 152, 154, 155, 156, 157, 158, 159, 161, 162, 163, 164, 165, 167, 168, 169, 170, 171,
    172, 174, 175, 176, 177, 178, 179, 181, 182, 183, 184, 185, 187, 188, 189, 190, 191, 192,
    194, 195, 196, 197, 198, 199, 201, 202, 203, 204, 205, 207, 208, 209, 210, 211, 212, 214,
    215, 216, 217, 218, 219, 221, 222, 223, 224, 225, 227, 228, 229, 230, 231, 232, 234, 235]))
assert len(TABLE_A) == len(TABLE_B) == 200


def _round(dpi: int, step: int) -> int:
    return int(dpi / step + 0.5) * step


@dataclass(frozen=True)
class Family:
    """One DPI encoding rule. encode/decode work on one axis."""
    name: str
    snap: Callable[[int], int]  # nearest storable DPI
    encode: Callable[[int], tuple[int, int]]  # dpi -> (index, flags)
    decode: Callable[[int, int], int]  # (index, flags) -> dpi


# PAW3950 Ultra: 10 DPI steps to 10000, 50 to 30000, 100 above.
ULTRA = Family(
    "ultra",
    snap=lambda d: _round(d, 10) if d <= 10000 else max(10050, _round(d, 50)) if d <= 30000 else _round(d, 100),
    encode=lambda d: (d // 10 - 1, 0) if d <= 10000 else
    ((d - 10050) // 50, HIGH) if d <= 30000 else ((d // 2 - 10050) // 50, HIGH | DOUBLE),
    decode=lambda i, f: (i + 1) * 10 if not f & HIGH else (i * 50 + 10050) * (2 if f & DOUBLE else 1),
)

# PAW3950, PAW3950 DM, PAW3395, PAW3395 Ultra: 50 DPI steps, 100 above 30000.
STEP50 = Family(
    "step50",
    snap=lambda d: _round(d, 50) if d <= 30000 else _round(d, 100),
    encode=lambda d: (d // 50 - 1, 0) if d <= 30000 else (d // 100 - 1, DOUBLE),
    decode=lambda i, f: (i + 1) * 50 * (2 if f & DOUBLE else 1),
)

# CORE 26K: 50 DPI steps.
CORE = Family(
    "core",
    snap=lambda d: _round(d, 50),
    encode=lambda d: (d // 50 - 1, 0),
    decode=lambda i, f: (i + 1) * (100 if f & HIGH else 50) * (2 if f & DOUBLE else 1),
)


def _table_family(name: str, table: tuple[int, ...]) -> Family:
    reverse = {v: (i + 1) * 50 for i, v in enumerate(table)}

    def decode(i: int, f: int) -> int:
        if i not in reverse:
            raise DpiError(f"register value {i:#x} is not in the {name} table")
        return reverse[i] * (2 if f & HIGH else 1)

    return Family(name, snap=lambda d: _round(d, 50), encode=lambda d: (table[d // 50 - 1], 0), decode=decode)


TABLE_A_FAMILY = _table_family("table_a", TABLE_A)
TABLE_B_FAMILY = _table_family("table_b", TABLE_B)


@dataclass(frozen=True)
class Sensor:
    name: str
    family: Family | None  # None: DPI writes not supported
    min_dpi: int
    max_dpi: int
    tested: bool = False

    def snap(self, dpi: int) -> int:
        """Nearest DPI this sensor can store, clamped to its range."""
        self._require_family()
        return self.family.snap(min(max(int(dpi), self.min_dpi), self.max_dpi))

    def encode(self, x: int, y: int | None = None) -> bytes:
        """Encode one stage. Raises DpiError unless x and y are storable values."""
        self._require_family()
        y = x if y is None else y
        out = []
        for d in (x, y):
            if not self.min_dpi <= d <= self.max_dpi:
                raise DpiError(f"{d} DPI is outside {self.min_dpi}-{self.max_dpi} for {self.name}")
            if self.family.snap(d) != d:
                raise DpiError(f"{self.name} cannot store {d} DPI; nearest is {self.family.snap(d)}")
            out.append(self.family.encode(d))
        (xi, xf), (yi, yf) = out
        ex = (yi >> 8 & 3) << 6 | yf << 4 | (xi >> 8 & 3) << 2 | xf
        stage = bytes([xi & 0xFF, yi & 0xFF, ex])
        if self.decode(stage + bytes([check(sum(stage) & 0xFF)])) != (x, y):
            raise DpiError(f"{self.name} encoding of {x}x{y} does not round-trip")
        return stage + bytes([check(sum(stage) & 0xFF)])

    def decode(self, stage: bytes) -> tuple[int, int]:
        self._require_family()
        x, y, ex, chk = stage[:4]
        if chk != check((x + y + ex) & 0xFF):
            raise DpiError("DPI stage check byte mismatch")
        return (self.family.decode((ex >> 2 & 3) << 8 | x, ex & 3),
                self.family.decode((ex >> 6 & 3) << 8 | y, ex >> 4 & 3))

    def _require_family(self) -> None:
        if self.family is None:
            raise DpiError(f"DPI encoding for {self.name} is not supported")


SENSORS = {s.name: s for s in (
    Sensor("PAW3311", TABLE_B_FAMILY, 50, 10000),
    Sensor("PAW3315", TABLE_A_FAMILY, 50, 10000),
    Sensor("PAW3395SE", TABLE_B_FAMILY, 50, 10000),
    Sensor("PAW3395", STEP50, 50, 26000),
    Sensor("PAW3395Ultra", STEP50, 50, 30000),
    Sensor("PAW3950", STEP50, 50, 30000),
    Sensor("PAW3950DM", STEP50, 50, 30000),
    Sensor("PAW3950Ultra", ULTRA, 10, 42000, tested=True),
    Sensor("CORE26K", CORE, 50, 26000),
    Sensor("PAW3955MASTER", None, 0, 0),
)}
