"""Plan a run before rendering. A unique post uses a distinct visual and visible caption."""

import hashlib
from pathlib import Path


def read_captions(paths, uppercase):
    captions = {}
    for path in paths:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
        for line in lines:
            caption = line.strip()
            if not caption:
                continue
            if len(caption) > 400:
                raise ValueError("Use captions of at most 400 characters per line")
            visible = " ".join(caption.split())
            captions.setdefault(visible.upper() if uppercase else visible, caption)
    if not captions:
        raise ValueError("The selected caption files contain no captions")
    return list(captions.values())


def distinct_sources(files, still_at=None):
    # Only hash files of matching size. This catches the same upload under two names.
    groups = {}
    stills = {}
    for path in files:
        if still_at:
            pixels = still_at(path)
            if pixels is not None:
                key = (pixels.shape, hashlib.sha256(pixels).digest())
                stills.setdefault(key, path)
                continue
        groups.setdefault(path.stat().st_size, []).append(path)
    distinct = list(stills.values())
    for paths in groups.values():
        seen = set()
        for path in paths:
            if len(paths) > 1:
                with path.open("rb") as f:
                    digest = hashlib.file_digest(f, "sha256").digest()
                if digest in seen:
                    continue
                seen.add(digest)
            distinct.append(path)
    return distinct


def plan_posts(files, captions, count, rng, visible=True, still_at=None):
    if count is None:
        return [(p, captions[0] if len(captions) == 1 else rng.choice(captions)) for p in files]
    if type(count) is not int or not 1 <= count <= 10000:
        raise ValueError("Choose between 1 and 10,000 unique posts")
    sources = distinct_sources(files, still_at)
    pool = captions if visible else captions[:1]
    capacity = len(sources) * len(pool)
    if count > capacity:
        raise ValueError(
            f"These settings allow {capacity} unique posts. Select more products, "
            "add visible random captions, or reduce the count."
        )
    # Shuffled passes spread posts across the assets. Sample only the captions needed per asset.
    full, extra = divmod(count, len(sources))
    rng.shuffle(sources)
    queues = {p: rng.sample(pool, full + (i < extra)) for i, p in enumerate(sources)}
    posts = []
    for turn in range(full + bool(extra)):
        active = sources[:] if turn < full else sources[:extra]
        rng.shuffle(active)
        posts.extend((p, queues[p].pop()) for p in active)
    return posts


class DuplicateVisual(ValueError):
    pass


def render_unique(settings, path, output, music, seen, cancel, progress):
    """Fingerprint the encoded visual before attaching any soundtrack."""
    from .core import export

    digest = None

    def check_visual(clip):
        nonlocal digest
        with clip.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").digest()
        if digest in seen:
            raise DuplicateVisual("This ad matches another export. Add captions or change the source.")

    try:
        if output.suffix == ".png":
            export.export_png(settings, str(path), output)
            check_visual(output)
        else:
            export.export_mp4(
                settings,
                str(path),
                output,
                cancel=cancel,
                music=music,
                progress=progress,
                check_visual=check_visual,
            )
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    seen.add(digest)


def looks(caption, captions, settings, colors, rng):
    """Try the chosen look first. Alternatives are needed only for duplicate inputs."""
    media = settings["media"]
    random_border = media["border_enabled"] and media["border_random"]
    color = rng.choice(colors) if random_border else media["border_color"]
    yield caption, color
    other_captions = [c for c in captions if c != caption] if settings["title"]["visible"] else []
    rng.shuffle(other_captions)
    for other in other_captions:
        yield other, color
    if random_border:
        palette = [c for c in colors if c != color]
        rng.shuffle(palette)
        for other_color in palette:
            yield caption, other_color
            for other in other_captions:
                yield other, other_color
