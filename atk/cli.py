"""Command line: `python -m atk` shows settings, `python -m atk ui` starts the app."""
import argparse
import json
import sys
from pathlib import Path

from . import protocol as p
from .mouse import Mouse, MouseError


def _stage(text: str) -> tuple[int, int]:
    x, _, y = text.lower().partition("x")
    return int(x), int(y or x)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="atk", description="Configure ATK mice on the 8K dongle.")
    sub = ap.add_subparsers(dest="command")
    ui = sub.add_parser("ui", help="start the web app")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--no-browser", action="store_true")
    s = sub.add_parser("set", help="change settings")
    s.add_argument("--rate", type=int, choices=sorted(p.POLLING_RATES), help="polling rate in Hz")
    s.add_argument("--dpi", type=_stage, nargs="+", metavar="DPI", help="1-8 stages, e.g. 800 1600 or 800x400")
    s.add_argument("--stage", type=int, help="active stage, 1-based")
    s.add_argument("--extra", action="append", default=[], metavar="KEY=VALUE",
                   help="extra setting, e.g. motion_sync=0 or debounce=8 (repeatable)")
    s.add_argument("--allow-untested", action="store_true")
    b = sub.add_parser("backup", help="save settings to a file")
    b.add_argument("file", type=Path)
    r = sub.add_parser("restore", help="load settings from a backup file")
    r.add_argument("file", type=Path)
    a = ap.parse_args(argv)

    if a.command == "ui":
        from .server import serve

        serve(a.port, open_browser=not a.no_browser)
        return
    try:
        with Mouse.open(allow_untested=getattr(a, "allow_untested", False)) as m:
            if a.command == "set":
                extras = {k: int(v) for k, _, v in (e.partition("=") for e in a.extra)}
                m.apply(polling_rate=a.rate, stages=a.dpi,
                        active_stage=None if a.stage is None else a.stage - 1, extras=extras)
            elif a.command == "backup":
                a.file.write_text(json.dumps(m.backup(), indent=2))
                print(f"Saved {a.file}")
                return
            elif a.command == "restore":
                m.restore(json.loads(a.file.read_text()))
            _print(m)
    except MouseError as e:
        sys.exit(str(e))


def _print(m: Mouse) -> None:
    i, s = m.info(), m.settings()
    print(f"{i.model} ({i.sensor}), firmware {i.firmware}, battery {m.battery()}%")
    print(f"polling rate: {s.polling_rate} Hz")
    for n, (x, y) in enumerate(s.stages):
        print(f"{'*' if n == s.active_stage else ' '} stage {n + 1}: {x}" + ("" if x == y else f" x {y}"))
    for key, value in m.extras().items():
        print(f"{key}: {value}")
