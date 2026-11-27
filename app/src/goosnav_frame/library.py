"""Portable product and soundtrack catalogs, shared by the UI and CLI."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "library"
PRODUCT_INFO = json.loads((ROOT / "products.json").read_text(encoding="utf-8"))
PRODUCTS = {"model-" + stem: ROOT / "products" / (stem + ".mp4") for stem in PRODUCT_INFO}
MUSIC = {
    "song-" + hashlib.sha256(p.name.encode()).hexdigest()[:16]: p
    for p in sorted((ROOT / "music").glob("*.mp3"), key=lambda p: p.name.casefold())
}
PRODUCT_NAMES = {
    "book-two": "The Goosnav Dilemma",
    "book-two-alternate": "Book Two · alternate cover",
    "booster-pack": "Goosklerf booster pack",
    "goosklerf-rulebook": "Goosklerf rulebook",
    "zine-09": "Goosnav Zine IX",
    "zine-10": "Goosnav Zine X",
}


def product_name(path):
    return PRODUCT_NAMES.get(path.stem, path.stem.replace("-", " ").title())


def product_ids():
    return sorted(
        PRODUCTS,
        key=lambda k: (
            PRODUCTS[k].stem not in PRODUCT_NAMES,
            PRODUCTS[k].stem != "book-two",
            product_name(PRODUCTS[k]),
        ),
    )
