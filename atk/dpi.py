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
from .spec import SPEC

HIGH, DOUBLE = 0b10, 0b01


class DpiError(ValueError):
    pass


# Lookup tables for 50..10000 DPI in 50 DPI steps: index i holds the register value for (i + 1) * 50.
TABLE_A = tuple(SPEC["tables"]["table_a"])
TABLE_B = tuple(SPEC["tables"]["table_b"])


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


FAMILIES = {f.name: f for f in (ULTRA, STEP50, CORE, TABLE_A_FAMILY, TABLE_B_FAMILY)}
SENSORS = {name: Sensor(name, FAMILIES.get(v["family"]), v["min"], v["max"], v["tested"])
           for name, v in SPEC["sensors"].items()}
