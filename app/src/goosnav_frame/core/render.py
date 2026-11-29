"""Layout, text layer and frame compositing.

One function, `compose`, produces every pixel the user sees: the GUI preview,
the PNG export and each frame of the MP4 export all come from it.
"""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import fonts
from .settings import hex_rgb

BAYER4 = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) + 0.5) / 16.0


# ------------------------------------------------------------------ layout
def _line_width(font, text: str, spacing: int) -> float:
    if not text:
        return 0.0
    if spacing == 0:
        return font.getlength(text)
    return sum(font.getlength(ch) for ch in text) + spacing * (len(text) - 1)


def title_lines(s: dict) -> list[str]:
    t = s["title"]["text"]
    if s["title"]["uppercase"]:
        t = t.upper()
    return t.split("\n")


def layout(s: dict) -> dict:
    W, H = s["canvas"]["width"], s["canvas"]["height"]
    side = min(s["canvas"]["side_margin"], W // 3)
    out = {"W": W, "H": H, "side": side, "title": None, "link": None}

    top_edge = 0
    if s["title"]["visible"] and s["title"]["text"].strip():
        ts = s["title"]
        size = ts["size"]
        avail = W - 2 * side - 2 * ts["outline"]
        def wrapped(size):
            font = fonts.get(ts["font"], size)
            rows = []
            for paragraph in title_lines(s):
                line = ""
                for word in paragraph.split():
                    candidate = (line + " " + word).strip()
                    if line and _line_width(font, candidate, ts["letter_spacing"]) > avail:
                        rows.append(line)
                        line = word
                    else:
                        line = candidate
                rows.append(line)
            return rows
        if ts["autofit"] and "\n" in ts["text"]:
            # Honor deliberate line breaks before introducing additional wrapped rows.
            while size > 8 and max(_line_width(fonts.get(ts["font"], size), ln, ts["letter_spacing"])
                                   for ln in title_lines(s)) > avail:
                size -= 1
        lines = wrapped(size)
        if ts["autofit"]:
            while size > 8:
                font = fonts.get(ts["font"], size)
                if (max(_line_width(font, ln, ts["letter_spacing"]) for ln in lines) <= avail
                        and len(lines) * size * ts["line_height"] <= H * 0.25):
                    break
                size -= 1
                lines = wrapped(size)
        font = fonts.get(ts["font"], size)
        cap = -font.getbbox("H", anchor="ls")[1]
        lh = size * ts["line_height"]
        rows = []
        for i, ln in enumerate(lines):
            w = _line_width(font, ln, ts["letter_spacing"])
            rows.append({"text": ln, "x": (W - w) / 2, "baseline": ts["top"] + cap + i * lh, "width": w})
        bottom = ts["top"] + cap + (len(lines) - 1) * lh + size * 0.08
        out["title"] = {"size": size, "rows": rows, "cap": cap, "bottom": bottom}
        top_edge = bottom

    bottom_edge = H
    if s["link"]["visible"] and s["link"]["text"].strip():
        ls = s["link"]
        font = fonts.get(ls["font"], ls["size"])
        text = ls["text"]
        w = font.getlength(text)
        bbox = font.getbbox(text, anchor="ls")
        ul_off = ls["size"] * 0.13
        thick = ls["underline_thickness"]
        low = max(bbox[3], ul_off + thick if ls["underline"] else 0)
        baseline = H - ls["bottom"] - low
        out["link"] = {"text": text, "x": (W - w) / 2, "baseline": baseline, "width": w,
                       "ul_off": ul_off, "thick": thick, "top": baseline + bbox[1]}
        bottom_edge = baseline + bbox[1]

    subtitle = s["subtitle"]
    value = " ".join(subtitle["text"].split())
    if subtitle["mode"] != "off" and value:
        face = "sys-times" if "sys-times" in fonts.available() else "termes-regular"
        width = W - 2 * side
        size = subtitle["size"]
        # Fit the words above the link, growing upward for a long script line.
        while True:
            font = fonts.get(face, size)
            rows = [""]
            for word in value.split():
                line = (rows[-1] + " " + word).strip()
                if rows[-1] and font.getlength(line) > width:
                    rows.append(word)
                else:
                    rows[-1] = line
            if size <= 8 or (len(rows) <= 3 and all(font.getlength(line) <= width for line in rows)):
                break
            size -= 1
        ascent, descent = font.getmetrics()
        baseline = (bottom_edge - 18 if out["link"] else H - s["link"]["bottom"]) - descent
        first = baseline - (len(rows) - 1) * (ascent + descent)
        out["subtitle"] = [
            dict(text=line, x=(W - font.getlength(line)) / 2, base=first + i * (ascent + descent),
                 font=face, size=size, color=s["title"]["color"], spacing=0, underline=False,
                 cursor_h=ascent, outline=0, outline_color=s["title"]["color"])
            for i, line in enumerate(rows)
        ]
        bottom_edge = first - ascent
    if s["canvas"]["layout"] == "overlay":  # media is the whole frame; text sits on top
        out["box"] = (0, 0, W, H)
        return out
    gap = s["media"]["gap"]
    y0 = top_edge + gap if out["title"] else gap
    y1 = bottom_edge - gap if out["link"] else H - gap
    if y1 - y0 < 32:
        y0, y1 = H * 0.25, H * 0.75
    out["box"] = (side, int(round(y0)), W - side, int(round(y1)))
    return out


def media_rect(s: dict, lay: dict, mw: int, mh: int, video: bool = False) -> tuple[int, int, int, int]:
    """Where the media lands on the canvas: (x, y, w, h); may extend past the box."""
    bx0, by0, bx1, by1 = lay["box"]
    border = min(s["media"]["border"], (bx1-bx0)//4, (by1-by0)//4) if s["media"]["border_enabled"] else 0
    bx0, by0, bx1, by1 = bx0+border, by0+border, bx1-border, by1-border
    bw, bh = bx1 - bx0, by1 - by0
    fit = s["media"]["fit"]
    if fit == "stretch":
        w, h = bw, bh
    else:
        k = min(bw / mw, bh / mh) if fit == "contain" else max(bw / mw, bh / mh)
        w, h = mw * k, mh * k
    k = s["media"]["scale"] / 100.0
    w, h = max(1, int(round(w * k))), max(1, int(round(h * k)))
    x = int(round(bx0 + (bw - w) / 2 + s["media"]["offset_x"]))
    y = int(round(by0 + (bh - h) / 2 + s["media"]["offset_y"]))
    if video:
        drop = round(lay["H"] * s["media"]["video_drop"] / 100)
        if s["canvas"]["layout"] == "stacked":
            drop = min(drop, max(0, by1 - (y + h) + s["media"]["gap"] - 10))
        y += drop
    return x, y, w, h


# ------------------------------------------------------------------ text layer
def _elements(s: dict, lay: dict) -> list[dict]:
    """Text runs in reading order (title rows, then the link)."""
    els = []
    if lay["title"]:
        ts = s["title"]
        for row in lay["title"]["rows"]:
            els.append(dict(text=row["text"], x=row["x"], base=row["baseline"], font=ts["font"],
                            size=lay["title"]["size"], color=ts["color"], spacing=ts["letter_spacing"],
                            underline=False, cursor_h=lay["title"]["cap"],
                            outline=ts["outline"], outline_color=ts["outline_color"]))
    els.extend(lay.get("subtitle", ()))
    if lay["link"]:
        ls = s["link"]
        font = fonts.get(ls["font"], ls["size"])
        els.append(dict(text=lay["link"]["text"], x=lay["link"]["x"], base=lay["link"]["baseline"],
                        font=ls["font"], size=ls["size"], color=ls["color"], spacing=0,
                        underline=ls["underline"], cursor_h=-font.getbbox("x", anchor="ls")[1] * 1.35,
                        outline=ls["outline"], outline_color=ls["outline_color"]))
    return els


def _draw_text(d: ImageDraw.ImageDraw, xy, text, font, fill, spacing, stroke=0, stroke_fill=None):
    x, y = xy
    kw = {"stroke_width": stroke, "stroke_fill": stroke_fill} if stroke else {}
    if spacing == 0:
        d.text((x, y), text, font=font, fill=fill, anchor="ls", **kw)
        return
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill, anchor="ls", **kw)
        x += font.getlength(ch) + spacing


def _step_columns(ink, scale, time, size):
    """Translate narrow vertical strips on the native pixel grid."""
    width = max(1, round(16 / scale))
    step = max(1, round(min(4, size / 24) / scale))
    phase = math.tau * (math.floor(time * 6) % 24) / 24
    shifted = ink.copy()
    for i, x in enumerate(range(0, ink.width, width)):
        # Most strips hold still. A crest lifts or lowers one by a single step.
        wave = .64 * math.sin(phase + i * .72) + .36 * math.sin(2 * phase - i * 1.61)
        if abs(wave) < .77:
            continue
        box = (x, 0, min(x + width, ink.width), ink.height)
        shifted.paste((0, 0, 0, 0), box)
        shifted.paste(ink.crop(box), (x, step if wave > 0 else -step))
    return shifted


def _shed_ink(ink, scale, time, size, face=None):
    """Shed ink from exposed stroke edges in a balanced ring of directions."""
    bounds = ink.getbbox()
    if not bounds:
        return ink
    cell = max(1, round(min(8, size / 10) / scale))
    left, top, right, bottom = bounds
    cols, rows = math.ceil((right - left) / cell), math.ceil((bottom - top) / cell)
    mask = ink.getchannel("A").crop((left, top, left + cols * cell, top + rows * cell))
    coverage = np.asarray(mask.resize((cols, rows), Image.Resampling.BOX))
    padded = np.pad(coverage, 2)
    solid = coverage >= 248
    # Cycle through opposing compass points; launch only from an edge facing
    # that direction. Prefer a clear path through the next two cells of space.
    directions = ((1, 0), (1, 1), (0, 1), (-1, 1),
                  (-1, 0), (-1, -1), (0, -1), (1, -1))
    origins = []
    for dx, dy in directions:
        near = padded[2+dy:2+dy+rows, 2+dx:2+dx+cols]
        far = padded[2+2*dy:2+2*dy+rows, 2+2*dx:2+2*dx+cols]
        edge = solid & (near < 24)
        if dx and dy:
            side = padded[2:2+rows, 2+dx:2+dx+cols]
            end = padded[2+dy:2+dy+rows, 2:2+cols]
            corners = edge & (side < 24) & (end < 24)
            if corners.any():
                edge = corners
        ys, xs = np.nonzero(edge)
        origins.append((ys, xs, far[ys, xs] < 24))
    face = ink if face is None else face
    result = face.copy()
    # Give even a short word every direction within a four-second pass.
    # Pair opposing releases in time, but originate them on different strokes.
    pairs = max(4, math.ceil((right - left) * scale / 132))
    lanes = 2 * pairs
    tick = math.floor(time * 12)
    for lane in range(lanes):
        axis = lane % pairs
        opposite = lane // pairs
        phase = (axis * 13 + opposite * 3 + 11) % 48
        cycle, age = divmod(tick + phase, 48)
        if age >= 31:
            continue
        direction = (axis * 3 + opposite * 4 + (cycle % 2) * 4) % 8
        ys, xs, clear = origins[direction]
        if not xs.size:
            continue
        center = (lane + .5) * cols / lanes
        distance = np.abs(xs + .5 - center)
        # For long solid strokes the nearest exposed side may be outside the lane.
        local = distance <= max(cols / lanes / 2, distance.min())
        sites = np.flatnonzero(local & clear)
        if not sites.size:
            sites = np.flatnonzero(local)
        site = sites[(lane * 37 + (cycle % 2) * 17) % sites.size]
        x, y = left + int(xs[site]) * cell, top + int(ys[site]) * cell
        dx, dy = directions[direction]
        travel = 3.75 * cell * (age / 30) ** 1.12 / math.hypot(dx, dy)
        offset_x, offset_y = round(dx * travel), round(dy * travel)
        if not (offset_x or offset_y):
            continue
        box = (x, y, x + cell, y + cell)
        restore = min(1, max(0, (age - 10) / 10))
        if restore < 1:
            patch = face.crop(box)
            patch.putalpha(patch.getchannel("A").point(lambda a: round(a * restore)))
            result.paste(patch, box)
        colour = ink.getpixel((x + cell // 2, y + cell // 2))[:3]
        opacity = 255 if age < 17 else (208, 160, 112, 64, 24)[min(4, (age - 17) // 3)]
        chip = Image.new("RGBA", (cell, cell), (*colour, opacity))
        result.alpha_composite(chip, dest=(x + offset_x, y + offset_y))
    return result


_AURA_PALETTES = {
    "phosphor": [(0, 0, 0, 0), (0, 85, 0, 220), (0, 170, 0, 245),
                 (0, 220, 48, 255), (85, 255, 85, 255)],
    "amber": [(0, 0, 0, 0), (144, 61, 0, 220), (217, 112, 0, 245),
              (255, 170, 0, 255), (255, 221, 0, 255)],
    "ega": [(0, 0, 0, 0), (0, 0, 170, 240), (0, 0, 255, 255),
            (0, 170, 170, 255), (0, 255, 255, 255)],
}


# The wide highlight uses the original soft-edged phosphor and amber ramps.
_WIDE_PALETTES = {
    "phosphor": [(0, 0, 0, 0), (153, 206, 78, 37), (172, 235, 73, 98),
                 (169, 242, 64, 162), (204, 251, 104, 218)],
    "amber": [(0, 0, 0, 0), (245, 137, 42, 37), (255, 153, 48, 98),
              (255, 174, 56, 162), (255, 209, 94, 218)],
    "ega": [(0, 0, 0, 0), (0, 0, 170, 37), (0, 0, 255, 98),
            (0, 170, 170, 162), (0, 255, 255, 218)],
}


def _radiating_glow(ink, scale, time, palette, spread="tight"):
    """Spread light from the actual strokes on a coarser grid than the text."""
    cell = max(1, round(12 / scale))
    cols, rows = math.ceil(ink.width / cell), math.ceil(ink.height / cell)
    mask = ink.getchannel("A").resize((cols, rows), Image.Resampling.BOX)
    field = np.asarray(mask.filter(ImageFilter.GaussianBlur(1.05)), dtype=float)
    y, x = np.ogrid[:rows, :cols]
    phase = math.tau * time / 4
    # A travelling pulse changes the contour's radius. Each cell stays tied to the ink.
    field *= 1.15 + .30 * np.sin(phase + x * .23 - y * .34) + .12 * np.sin(2 * phase - x * .37)
    # The outer fringe expands by one glow cell as the pulse crests.
    fringe = np.asarray(mask.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1)), dtype=float)
    breath = (.5 + .5 * np.sin(phase - x * .18)) ** 2
    field = np.maximum(field, fringe * breath * .26)
    if spread == "wide":
        levels = np.digitize(field, (10, 27, 55, 91))
        colours = _WIDE_PALETTES[palette]
    else:
        gate = .5 + .5 * np.sin(phase + x * .42 + y * .21)
        levels = np.digitize(field * gate, (20, 41, 65, 90))
        colours = _AURA_PALETTES[palette]
    glow = Image.fromarray(np.asarray(colours, dtype=np.uint8)[levels])
    glow = glow.resize((cols * cell, rows * cell), Image.Resampling.NEAREST).crop((0, 0, *ink.size))
    if spread == "tight":
        radius = max(1, round(4 / scale))
        reach = ink.getchannel("A").filter(ImageFilter.MaxFilter(2 * radius + 1))
        glow.putalpha(Image.fromarray(np.minimum(np.asarray(glow.getchannel("A")), np.asarray(reach))))
    return Image.alpha_composite(glow, ink)


def _shine(ink, scale, time, size):
    """Sweep a narrow, stepped reflection across the face of the letters."""
    phase = (time % 4) / 2.4
    bounds = ink.getbbox()
    if phase >= 1 or not bounds:
        return ink
    face = np.array(ink.crop(bounds))
    h, w = face.shape[:2]
    y, x = np.ogrid[:h, :w]
    width = max(2, .23 * size / scale)
    center = -width + phase * (w + .33 * h + 2 * width)
    distance = np.abs(x + .33 * y - center) / width
    # Three flat steps keep the highlight crisp on the XP pixel grid.
    strength = np.select([distance < .17, distance < .49, distance < 1],
                         [.34, .19, .08], default=0)[..., None]
    rgb = face[..., :3].astype(np.float32)
    # Pale letters catch a silver reflection, dark letters catch light.
    target = np.where(rgb.mean(axis=2, keepdims=True) > 192, 145, 255)
    face[..., :3] = np.rint(rgb + strength * (target - rgb)).astype(np.uint8)
    result = ink.copy()
    result.paste(Image.fromarray(face), bounds)
    return result


def text_layer(s: dict, lay: dict, t: float = 0.0, frame: int = 0) -> np.ndarray:
    """RGBA uint8 (H, W, 4) holding the title, link and retro text effects."""
    W, H = lay["W"], lay["H"]
    r = s["retro"]
    retro = r["enabled"]
    p = r["pixel"] if retro else 1
    lw, lh = math.ceil(W / p), math.ceil(H / p)
    img = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.fontmode = "1" if (retro and r["aliased"]) else "L"
    motion = s["motion"]
    title_fx = lay["title"] and (motion["particles"] or motion["columns"] or motion["shine"])
    if title_fx:
        headline = Image.new("RGBA", img.size)
        headline_draw = ImageDraw.Draw(headline)
        headline_draw.fontmode = d.fontmode
    footer_draw = d
    rng = random.Random(frame * 7919 + 13)
    els = _elements(s, lay)

    typing = retro and r["typewriter"]
    budget = int(max(0.0, t - r["type_delay"]) * r["type_speed"]) if typing else None
    cursor = None
    for i, e in enumerate(els):
        text = e["text"]
        if typing:
            take = min(budget, len(text))
            budget -= take
            text = text[:take]
            if cursor is None and (take < len(e["text"]) or i == len(els) - 1):
                cursor = (e, _line_width(fonts.get(e["font"], e["size"]), text, e["spacing"]))
        if not text:
            continue
        font = fonts.get(e["font"], max(4, round(e["size"] / p)))
        jx, jy = (rng.choice((-1, 0, 0, 1)), rng.choice((-1, 0, 0, 1))) if retro and r["jitter"] else (0, 0)
        lx, ly = e["x"] / p + jx, e["base"] / p + jy
        is_title = lay["title"] and i < len(lay["title"]["rows"])
        d = headline_draw if title_fx and is_title else footer_draw
        if is_title:
            if s["motion"]["bounce"]:
                lift = (1 - math.cos(t * math.tau / 3.2)) * min(2, e["size"] / 48)
                ly -= lift / p
        width = _line_width(fonts.get(e["font"], e["size"]), text, e["spacing"])
        layers = [(0, hex_rgb(e["color"]))]
        if retro and r["shadow"]:
            sh = max(1, round(e["size"] / p / 24))
            layers.insert(0, (sh, hex_rgb(r["shadow_color"])))
        ow = round(e["outline"] / p) if e["outline"] else 0
        oc = hex_rgb(e["outline_color"]) + (255,)
        for off, col in layers:
            ul, th = (lay["link"]["ul_off"], lay["link"]["thick"]) if e["underline"] else (0, 0)
            if ow and off == 0 and e["underline"]:
                d.rectangle([lx - ow, ly + ul / p - ow, lx + width / p + ow, ly + (ul + th) / p - 1 + ow], fill=oc)
            _draw_text(d, (lx + off, ly + off), text, font, col + (255,), e["spacing"] / p,
                       ow if off == 0 else 0, oc)
            if e["underline"]:
                d.rectangle([lx + off, ly + off + ul / p, lx + off + width / p,
                             ly + off + (ul + th) / p - 1], fill=col + (255,))
    if title_fx:
        source = headline
        if motion["shine"]:
            headline = _shine(source, p, t, lay["title"]["size"])
        colour = motion["aura_color"]
        if motion["particles"] and colour == "ink":
            headline = _shed_ink(source, p, t, lay["title"]["size"], face=headline)
        if motion["columns"]:
            headline = _step_columns(headline, p, t, lay["title"]["size"])
        if motion["particles"] and colour != "ink":
            headline = _radiating_glow(headline, p, t, colour, motion["aura_spread"])
        img = Image.alpha_composite(headline, img)
        d = ImageDraw.Draw(img)
    if typing and r["cursor"] and cursor and int(t * 2.5) % 2 == 0:
        e, w = cursor
        cx = e["x"] + w + (e["size"] * 0.06 if w else 0)
        d.rectangle([cx / p, (e["base"] - e["cursor_h"]) / p, (cx + e["size"] * 0.5) / p, e["base"] / p - 1],
                    fill=hex_rgb(e["color"]) + (255,))

    if p > 1:
        img = img.resize((lw * p, lh * p), Image.NEAREST)
    arr = np.asarray(img, dtype=np.uint8)[:H, :W].copy()
    if retro and r["scanlines"] == "text":
        rows = (np.arange(H) // max(p, 1)) % 2 == 1
        a = arr[..., 3].astype(np.float32)
        a[rows] *= 1 - r["scanline_strength"] / 100.0
        arr[..., 3] = a.astype(np.uint8)
    return arr


# ------------------------------------------------------------------ media
def _resize(img: Image.Image, w: int, h: int, mode: str) -> Image.Image:
    if mode == "crisp" or (mode == "auto" and w >= img.width and h >= img.height):
        return img.resize((w, h), Image.NEAREST)
    return img.resize((w, h), Image.LANCZOS)


def media_fx(arr: np.ndarray, s: dict) -> np.ndarray:
    fx = s["media_fx"]
    mode = fx["mode"]
    if mode == "none":
        return arr
    h, w = arr.shape[:2]
    if mode in ("ps1", "pixelate", "web216", "crt", "handheld", "zine") and fx["pixel"] > 1:
        p = fx["pixel"]
        small = Image.fromarray(arr).resize((max(1, w // p), max(1, h // p)), Image.BOX)
        a = np.asarray(small, dtype=np.float32) / 255.0
    else:
        p = 1
        a = arr.astype(np.float32) / 255.0
    hh, ww = a.shape[:2]
    thr = np.tile(BAYER4, (hh // 4 + 1, ww // 4 + 1))[:hh, :ww][..., None]
    if mode in ("ps1", "web216"):
        levels = fx["levels"] - 1 if mode == "ps1" else 5
        a = np.clip(np.floor(a * levels + thr) / levels, 0, 1)
    elif mode in ("handheld", "zine"):
        luminance = a @ np.array([.299, .587, .114], dtype=np.float32)
        index = np.clip(np.floor(luminance * 3 + thr[..., 0]), 0, 3).astype(int)
        palette = (np.array([[15, 56, 15], [48, 98, 48], [139, 172, 15], [155, 188, 15]])
                   if mode == "handheld" else np.array([[22, 20, 28], [99, 94, 109], [190, 182, 185], [255, 246, 224]]))
        a = palette[index] / 255.0
    elif mode == "crt":
        # Fixed phosphor stripes and scanlines: deterministic, with no video flicker.
        a = np.clip((a - .5) * 1.08 + .5, 0, 1)
        a[1::2] *= .78
        a[:, 1:, 0] = a[:, :-1, 0]
        a[:, :-1, 2] = a[:, 1:, 2]
    elif mode == "posterize":
        lv = fx["levels"] - 1
        a = np.round(a * lv) / lv
    out = (a * 255 + 0.5).astype(np.uint8)
    if p > 1:
        out = np.asarray(Image.fromarray(out).resize((w, h), Image.NEAREST))
    strength = fx["strength"] / 100
    if strength < 1:
        out = np.clip(out.astype(np.float32) * strength + arr * (1-strength) + .5, 0, 255).astype(np.uint8)
    return out


def place_media(canvas: np.ndarray, frame: np.ndarray, rect, s: dict) -> None:
    x, y, w, h = rect
    H, W = canvas.shape[:2]
    if x >= W or y >= H or x + w <= 0 or y + h <= 0:
        return
    img = Image.fromarray(frame)
    if img.mode != "RGB":
        img = img.convert("RGB")
    arr = np.asarray(_resize(img, w, h, s["media"]["scaling"]))
    arr = media_fx(arr, s)
    sx0, sy0 = max(0, -x), max(0, -y)
    dx0, dy0 = max(0, x), max(0, y)
    cw, ch = min(w - sx0, W - dx0), min(h - sy0, H - dy0)
    canvas[dy0:dy0 + ch, dx0:dx0 + cw] = arr[sy0:sy0 + ch, sx0:sx0 + cw, :3]


# ------------------------------------------------------------------ compose
def _shift(a: np.ndarray, dx: int) -> np.ndarray:
    if dx == 0:
        return a
    out = np.zeros_like(a)
    if dx > 0:
        out[:, dx:] = a[:, :-dx]
    else:
        out[:, :dx] = a[:, -dx:]
    return out


def composite_text(canvas: np.ndarray, layer: np.ndarray, s: dict) -> np.ndarray:
    r = s["retro"]
    split = r["rgb_split"] if r["enabled"] else 0
    out = canvas.astype(np.float32)
    rgb = layer[..., :3].astype(np.float32)
    alpha = layer[..., 3].astype(np.float32) / 255.0
    for c, dx in enumerate((-split, 0, split)):
        a = _shift(alpha, dx)
        col = _shift(rgb[..., c], dx)
        out[..., c] = out[..., c] * (1 - a) + col * a
    return out


def compose(s: dict, lay: dict, frame: np.ndarray | None, t: float = 0.0, index: int = 0,
            layer: np.ndarray | None = None, *, video: bool = False) -> np.ndarray:
    """Final RGB uint8 frame (H, W, 3)."""
    W, H = lay["W"], lay["H"]
    canvas = np.empty((H, W, 3), np.uint8)
    canvas[:] = hex_rgb(s["canvas"]["background"])
    if frame is not None:
        rect = media_rect(s, lay, frame.shape[1], frame.shape[0], video)
        x, y, w, h = rect
        border = s["media"]["border"] if s["media"]["border_enabled"] else 0
        if border:
            canvas[max(0, y-border):max(0, min(H, y+h+border)),
                   max(0, x-border):max(0, min(W, x+w+border))] = hex_rgb(s["media"]["border_color"])
        place_media(canvas, frame, rect, s)
    if layer is None:
        layer = text_layer(s, lay, t, index)
    out = composite_text(canvas, layer, s)
    r = s["retro"]
    if r["enabled"] and r["scanlines"] == "frame":
        p = max(1, r["pixel"])
        rows = (np.arange(H) // p) % 2 == 1
        out[rows] *= 1 - r["scanline_strength"] / 200.0
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)
