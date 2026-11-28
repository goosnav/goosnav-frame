"""Render from the terminal using the same service and settings as the GUI."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import library
from .core import media
from .services import AD_SCRIPTS, App, ServiceError
from .start import _app_data


def parser():
    root = argparse.ArgumentParser(prog="frame", description="Frame Goosnav products, photos and videos. With no arguments, caption every image in the current folder.")
    commands = root.add_subparsers(dest="command", required=True)
    catalog = commands.add_parser("list", help="List built-in products or soundtrack IDs")
    catalog.add_argument("kind", choices=("products", "music"), default="products", nargs="?")
    batch = commands.add_parser("batch", help="Save framed ads in a timestamped folder")
    batch.add_argument(
        "inputs", nargs="*", type=Path, help="Images, videos or folders (defaults to all products)"
    )
    batch.add_argument(
        "--asset",
        action="append",
        default=[],
        metavar="ID",
        help="Product from 'frame list'; repeat to combine",
    )
    batch.add_argument("-n", "--count", type=int, help="Number of unique posts (default: one per source)")
    batch.add_argument("-o", "--output", type=Path, help="Parent directory for the run")
    batch.add_argument(
        "--format", choices=("auto", "photo", "video"), help="Auto exports photos as PNG and motion as MP4"
    )
    batch.add_argument(
        "--duration", type=float, metavar="SECONDS", help="Fixed video length, up to 600 s (default: 6 s)"
    )
    batch.add_argument("--fps", type=int, help="Video frame rate, 1–60")
    batch.add_argument(
        "--audio", metavar="SONG", help="random, off, source, a library ID, song title, or audio file"
    )
    batch.add_argument("--music-start", type=float, help="Start the selected song at this many seconds")
    batch.add_argument("--music-fade", type=float, help="Fade the selected song over the final 0–10 seconds")
    subtitle = batch.add_mutually_exclusive_group()
    subtitle.add_argument("--subtitle", help="Product name or custom Times New Roman subtitle")
    subtitle.add_argument("--auto-subtitle", action="store_true", help="Select a subtitle from the bundled ad scripts")
    subtitle.add_argument("--no-subtitle", action="store_true", help="Hide a preset subtitle")
    for effect in ("bounce", "columns", "shine"):
        batch.add_argument("--" + effect, action=argparse.BooleanOptionalAction, default=None,
                           help="Toggle the subtle headline " + effect + " animation")
    batch.add_argument("--aura", "--particles", dest="particles", action=argparse.BooleanOptionalAction,
                       default=None, help="Float pixels off the headline or use a coloured glow")
    batch.add_argument("--aura-color", choices=("ink", "ega", "phosphor", "amber"), help="Choose floating headline ink (default) or a monitor glow palette")
    batch.add_argument("--aura-spread", choices=("tight", "wide"), help="Use a tight contour or the original wide highlighted glow for a colour palette")
    batch.add_argument("--video-drop", type=float, metavar="PERCENT", help="Lower video placement by 0–10 percent of canvas height")
    group = batch.add_mutually_exclusive_group()
    group.add_argument("--caption", help="Use a fixed title")
    group.add_argument(
        "--captions",
        action="append",
        type=Path,
        metavar="TXT",
        help="Pool lines from these phrasebooks; repeat for multiple files",
    )
    batch.add_argument("--seed", type=int, help="Repeat source, caption, border and song choices")
    base = batch.add_mutually_exclusive_group()
    base.add_argument(
        "--settings", type=Path, help="Frame settings JSON, including layout, fonts and effects"
    )
    base.add_argument("--preset", help="A preset saved in the GUI")
    return root


def run_batch(args, app):
    settings = {}
    if args.settings:
        settings = json.loads(args.settings.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError("Settings must be a JSON object")
    if args.preset:
        if args.preset not in app.presets():
            raise ValueError("Unknown preset: " + args.preset)
        settings = app.presets()[args.preset]
    if args.subtitle is not None:
        settings.setdefault("subtitle", {}).update(mode="custom", text=args.subtitle)
    elif args.auto_subtitle or args.no_subtitle:
        settings.setdefault("subtitle", {})["mode"] = "script" if args.auto_subtitle else "off"
    if args.aura_spread:
        settings.setdefault("motion", {})["aura_spread"] = args.aura_spread
    if args.aura_color:
        settings.setdefault("motion", {})["aura_color"] = args.aura_color
    for effect in ("bounce", "particles", "columns", "shine"):
        if getattr(args, effect) is not None:
            settings.setdefault("motion", {})[effect] = getattr(args, effect)
    if args.video_drop is not None:
        if not 0 <= args.video_drop <= 10:
            raise ValueError("Video drop must be between 0 and 10 percent")
        settings.setdefault("media", {})["video_drop"] = args.video_drop
    export = settings.setdefault("export", {})
    if args.format:
        export["format"] = {"auto": "auto", "photo": "png", "video": "mp4"}[args.format]
    if args.duration is not None:
        if not 0 < args.duration <= 600:
            raise ValueError("Duration must be greater than zero and at most 600 seconds")
        export["duration"] = args.duration
    elif not (args.preset or args.settings):
        export["duration"] = 6
    if args.fps is not None:
        if not 1 <= args.fps <= 60:
            raise ValueError("Choose a frame rate between 1 and 60")
        export["fps"] = args.fps
    audio = args.audio if args.audio is not None else (None if args.preset or args.settings else "random")
    if audio and export.get("format") != "png":
        if audio in ("source", "off", "random"):
            settings.setdefault("music", {})["mode"] = audio
        else:
            track = next(
                (
                    item["id"]
                    for item in app.track_list()
                    if audio == item["id"] or audio.casefold() == item["name"].casefold()
                ),
                None,
            )
            if not track:
                p = Path(audio).expanduser()
                if not p.is_file():
                    raise ValueError("Unknown song or audio file: " + audio)
                with p.open("rb") as f:
                    track = app.save_resource("audio", p.name, f, p.stat().st_size)["id"]
            settings.setdefault("music", {}).update(mode="track", track=track)
    for key, value, limit in (("start", args.music_start, 36000), ("fade", args.music_fade, 10)):
        if value is not None:
            if not 0 <= value <= limit:
                raise ValueError(f"Music {key} must be between 0 and {limit} seconds")
            settings.setdefault("music", {})[key] = value
    ids = []
    for name in args.asset:
        key = name if name.startswith("model-") else "model-" + name
        if key not in library.PRODUCTS:
            raise ValueError("Unknown product: " + name + ". Run 'frame list' for IDs.")
        ids.append(key)
    files, parents = [], []
    for entry in args.inputs:
        entry = entry.expanduser().resolve()
        if entry.is_dir():
            files.extend(
                sorted(
                    p
                    for p in entry.iterdir()
                    if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in media.MEDIA_EXT
                )
            )
            parents.append(entry)
        elif entry.is_file() and entry.suffix.lower() in media.MEDIA_EXT:
            files.append(entry)
            parents.append(entry.parent)
        else:
            raise ValueError("Unsupported or missing source: " + str(entry))
    if not args.inputs and not ids:
        ids = library.product_ids()
    output = args.output or (parents[0] if parents and len(set(parents)) == 1 else app.exports)
    fixed = args.caption is not None
    if fixed:
        settings.setdefault("title", {})["text"] = args.caption
    job = app.start_batch(
        settings,
        "",
        str(output),
        "fixed" if fixed else "random",
        media_ids=ids or None,
        paths=files,
        count=args.count,
        seed=args.seed,
        caption_files=[str(p) for p in args.captions or []],
    )
    print(job.destination, flush=True)
    last = 0
    try:
        while job.state in ("running", "queued"):
            if len(job.results) != last:
                last = len(job.results)
                print(f"{last}/{job.total}", file=sys.stderr, flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        job.cancel.set()
        while job.state in ("running", "queued"):
            time.sleep(0.1)
        return 130
    if job.error:
        print(job.error, file=sys.stderr)
    print(f"{sum(not r['error'] for r in job.results)} / {job.total} exported", file=sys.stderr)
    return 0 if job.state == "done" else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    shorthand = not argv or argv[0] not in ("batch", "list", "-h", "--help")
    args = parser().parse_args(["batch", *argv] if shorthand else argv)
    if shorthand and args.caption is None and not args.captions:
        args.captions = [AD_SCRIPTS]
    if shorthand and not args.inputs and not args.asset:
        args.inputs = sorted(p for p in Path.cwd().iterdir()
                             if not p.name.startswith(".") and p.is_file() and p.suffix.lower() in media.IMAGE_EXT)
        if not args.inputs:
            print("No supported images in the current folder. Pass a file, folder or --asset.", file=sys.stderr)
            return 2
    try:
        if args.command == "list":
            rows = (
                (
                    (k.removeprefix("model-"), library.product_name(library.PRODUCTS[k]))
                    for k in library.product_ids()
                )
                if args.kind == "products"
                else ((k, p.stem) for k, p in library.MUSIC.items())
            )
            for key, name in rows:
                print(f"{key}\t{name}")
            return 0
        base = _app_data()
        app = App(
            Path(os.environ.get("GOOSNAV_DATA_DIR", base / "data")),
            Path(os.environ.get("GOOSNAV_CONFIG_DIR", base / "config")),
        )
        return run_batch(args, app)
    except (OSError, ValueError, ServiceError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
