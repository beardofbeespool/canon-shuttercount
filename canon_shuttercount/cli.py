"""canon-shuttercount: read a Canon EOS camera's shutter count on Linux."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .makernote import NotFound, counter_from_bytes
from .reader import (
    SUPPORTED,
    ReadError,
    model_name,
    needs_a_photo,
    read_camera,
    readings_disagree,
    rounded_range,
)


def _err(msg, fix=None):
    """Errors say what failed and what to do next. On a terminal, as a heads up panel."""
    from .term import Term
    t = Term(sys.stderr)
    if not t.color:
        print(f"error: {msg}" + (f" {fix}" if fix and not fix.startswith("one-time fix") else ""), file=sys.stderr)
        return
    rows = [("text", [("✗ ", "g5")] + [(msg[:t.width - 6], "fg")])] if len(msg) < t.width - 6 \
        else [("wrap", "✗ " + msg, "fg")]
    if fix:
        rows += [("blank",), ("wrap", fix, "dim")]
    t.write(t.panel("win", "heads up", rows))


def _fancy(stream=None):
    from .term import Term
    t = Term(stream)
    return t if t.color else None


def cmd_camera(args):
    try:
        import usb.core  # noqa: F401
    except ImportError:
        _err("pyusb is not installed.", "debian/ubuntu: sudo apt install python3-usb")
        return 2
    from .ptp import choose_camera, describe, find_cameras, model_guess

    log = (lambda m: print(m, file=sys.stderr)) if args.verbose else (lambda m: None)
    devs = find_cameras()
    if not devs:
        _err("no canon camera on usb.", "switch it on, plug it in, then run this again. still nothing? close any other program using it (gphoto2, a file manager).")
        return 1
    if args.list:
        t = _fancy()
        if t:
            rows = [("kv", f"{i}:{model_guess(d).lower()}",
                     [(f"usb {d.bus}:{d.address}", "acc")]) for i, d in enumerate(devs)]
            t.write(t.panel("win", "cameras", rows, info=str(len(devs))))
            return 0
        for d in devs:
            print(describe(d))
        return 0
    try:
        dev = choose_camera(devs, args.device)
    except (LookupError, ValueError) as e:
        if _fancy(sys.stderr):
            _err(str(e), "connected: " + ", ".join(f"{d.bus}:{d.address} {model_guess(d).lower()}"
                                                   for d in devs) + ". pick one with --device.")
            return 1
        _err(str(e))
        print("Connected cameras:", file=sys.stderr)
        for d in devs:
            print(f"  {describe(d)}", file=sys.stderr)
        return 1
    log(f"using camera at {describe(dev)}")
    from .term import Spinner
    try:
        with Spinner(f"reading {model_guess(dev).lower()}…") if not args.verbose \
                else _nullctx():
            result = read_camera(dev, no_photos=args.no_photos, log=log)
    except ReadError as e:
        from .gui import UDEV_COMMAND
        _err(str(e), f"one-time fix: {UDEV_COMMAND}" if e.kind == "permission" else None)
        return 1

    exact = result.get("shutter_count")
    rounded = result.get("camera_counter_rounded")
    if rounded is None and result.get("from_file", 1) is not None and SUPPORTED not in result["model"]:
        print(f"warning: {result['model']} is untested.", file=sys.stderr)

    if args.json:
        print(json.dumps(result, indent=2))
        return 0 if (exact is not None or rounded is not None) else 1

    t = _fancy()
    if t:
        return _print_fancy(t, result)

    print(f"Camera:        {model_name(result)} (firmware {result['firmware']})")
    if exact is not None:
        where = result["from_file"] or "the camera"
        print(f"Shutter count: {exact:,}   (exact, from {where})")
    if rounded is not None:
        low, high = rounded_range(rounded)
        print(f"Camera says:   {low:,}–{high:,}   (Canon reports this in steps of 1,000)")
    if readings_disagree(result):
        print("warning: the two readings disagree; please report this with --verbose output.")
    if exact is None and rounded is None:
        _err("couldn't find a shutter count on this camera.")
        return 1
    if needs_a_photo(result):
        print("Take one JPEG photo and run again for the exact count.")
    return 0


class _nullctx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _print_fancy(t, result):
    exact = result.get("shutter_count")
    rounded = result.get("camera_counter_rounded")
    short = model_name(result).removeprefix("Canon ").lower()
    rows = [("text", [(f"{model_name(result).lower()} · firmware {result['firmware']}", "dim")]), ("blank",)]
    rng = "–".join(f"{x:,}" for x in rounded_range(rounded)) if rounded is not None else ""
    bad = readings_disagree(result)
    if exact is not None:
        rows.append(("kv", "shutter count", [(f"{exact:,}", "acc", True)]))
        rows.append(("kv", "source", [("exact · ", "dim"), (result["from_file"] or "the camera", "acc")]))
    if rng:
        if exact is not None:
            rows.append(("rule",))
        mark = [(" ✗", "g5")] if bad else ([(" ✓", "g1")] if exact is not None else [])
        rows.append(("kv", "camera says", [(rng, "acc")] + mark))
        if exact is None:
            rows.append(("kv", "", [("canon reports this in steps of 1,000", "dim")]))
    if exact is None and not rng:
        _err("couldn't find a shutter count on this camera.")
        return 1
    t.write(t.panel("clean", "count", rows, info=short))
    if bad:
        _err("the two readings disagree.", "please report this, with the output of canon-shuttercount -v.")
    elif needs_a_photo(result):
        t.write(t.hint("⚠ for the exact count, take one jpeg photo and run this again."))
    else:
        t.write(t.hint("read-only · nothing leaves this machine"))
    return 0


def cmd_file(args):
    status = 0
    out = []
    t = None if args.json else _fancy()
    rows = []
    for path in args.paths:
        try:
            with open(path, "rb") as f:
                c = counter_from_bytes(f.read())
            out.append({"file": path, "shutter_count": c.count, "layout": c.layout})
            if t:
                rows.append(("kv", path if len(path) < t.width // 2 else "…" + path[-(t.width // 2):],
                             [(f"{c.count:,}", "acc", True)]))
            elif not args.json:
                print(f"{path}: {c.count:,}   ({c.layout} layout)")
        except (OSError, NotFound) as e:
            status = 1
            out.append({"file": path, "error": str(e)})
            if t:
                rows.append(("kv", path if len(path) < t.width // 2 else "…" + path[-(t.width // 2):],
                             [("✗ no count", "g5")]))
            elif not args.json:
                print(f"{path}: {e}", file=sys.stderr)
    if args.json:
        print(json.dumps(out, indent=2))
    elif t:
        good = sum(1 for o in out if "shutter_count" in o)
        t.write(t.panel("clean", "photos", rows, info=f"{good} of {len(out)}"))
        if status:
            t.write(t.hint("✗ only photos straight from a canon r100 hold the count (not edited or exported)."))
    return status


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="canon-shuttercount",
        description="Read the shutter count of a Canon EOS camera over USB, or from its photos.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd")
    pc = sub.add_parser("camera", help="read from a camera connected by USB (default)")
    pf = sub.add_parser("file", help="read from JPEG/CR3 files already on disk")
    pf.add_argument("paths", nargs="+")
    sub.add_parser("gui", help="open the window (needs PySide6)")

    # Options may go before or after the subcommand. The subcommand's copies use
    # SUPPRESS so they don't overwrite a value given before it with their default.
    def options(sp, camera, top):
        kw = {} if top else {"default": argparse.SUPPRESS}
        sp.add_argument("--json", action="store_true", help="machine-readable output", **kw)
        if not camera:
            return
        sp.add_argument("-v", "--verbose", action="store_true", help="show what is being read", **kw)
        sp.add_argument(
            "--no-photos",
            action="store_true",
            help="only read the camera's rounded counter; don't read photo metadata",
            **kw,
        )
        sp.add_argument(
            "--device",
            metavar="BUS:ADDR",
            help="which camera to read when several are connected (see --list)",
            **kw,
        )
        sp.add_argument(
            "--list", action="store_true", help="list connected Canon cameras and exit", **kw
        )

    options(p, camera=True, top=True)
    options(pc, camera=True, top=False)
    options(pf, camera=False, top=False)
    args = p.parse_args(argv)
    if args.cmd == "gui":
        from .gui import main as gui_main
        return gui_main()
    return cmd_file(args) if args.cmd == "file" else cmd_camera(args)


if __name__ == "__main__":
    sys.exit(main())
