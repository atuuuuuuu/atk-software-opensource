"""The shared spec (web/atk.json): device table, DPI tables, extra settings.

The web app and the Mac app read the same file, so all three stay in sync.
"""
import json
from pathlib import Path

SPEC = json.loads((Path(__file__).parent / "web" / "atk.json").read_text())
EXTRAS = {e["key"]: e for e in SPEC["extras"]}


def extra_options(key: str, sensor: str) -> list[int]:
    """Values the extra setting may take on this sensor."""
    e = EXTRAS[key]
    if e["kind"] == "toggle":
        return [0, 1]
    only = e.get("only", {})
    return [v for v, _ in e["options"] if str(v) not in only or sensor in only[str(v)]]
