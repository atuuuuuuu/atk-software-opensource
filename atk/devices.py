"""Mouse models behind the ATK 8K dongle, keyed by (CID, MID).

The dongle answers command 0x10 with the paired mouse's CID and MID. The
table lives in web/atk.json, shared with the web and Mac apps.
"""
from .dpi import SENSORS, Sensor
from .spec import SPEC

MODELS = {(cid, mid): (name, SENSORS[sensor]) for cid, mid, sensor, name, *_ in SPEC["models"]}


def lookup(cid: int, mid: int) -> tuple[str, Sensor] | None:
    return MODELS.get((cid, mid))
