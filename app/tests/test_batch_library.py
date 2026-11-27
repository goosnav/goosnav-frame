"""Coverage for the shared GUI/CLI batch planner, catalog and soundtrack encoder."""

import hashlib
import io
import random
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from goosnav_frame import batch, library
from goosnav_frame.core import media
from goosnav_frame.services import App, ServiceError


def finished(job):
    deadline = time.monotonic() + 30
    while job.state in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.05)
    assert job.state == "done", job.public()
    return job.results


def test_planner_balances_and_rejects_duplicates(tmp_path):
    paths = []
    for i in range(5):
        path = tmp_path / str(i)
        path.write_bytes(bytes([i]))
        paths.append(path)
    duplicate = tmp_path / "copy"
    duplicate.write_bytes(paths[0].read_bytes())
    paths.append(duplicate)
    captions = [f"Title {i}" for i in range(20)]
    plan = lambda n: batch.plan_posts(paths, captions, n, random.Random(12))
    assert len(set(plan(100))) == 100
    assert plan(100) == plan(100)
    assert len(set(p for p, _ in plan(3))) == 3
    with pytest.raises(ValueError, match="allow 100"):
        plan(101)
    with pytest.raises(ValueError, match="allow 5"):
        batch.plan_posts(paths, captions, 6, random.Random(1), visible=False)


def test_product_photos_pool_multiple_phrasebooks(tmp_path):
    app = App(tmp_path / "data", tmp_path / "config")
    a = tmp_path / "a.txt"
    a.write_text("First headline\nSecond headline\n", encoding="utf-8-sig")
    extra = b"first   headline\nThird headline"
    b = app.save_resource("text", "b.txt", io.BytesIO(extra), len(extra))
    ids = ["model-book-two", "model-zine-10"]
    args = dict(caption_mode="random", caption_files=[str(a)], caption_ids=[b["id"]], media_ids=ids)
    settings = {"export": {"format": "png"}, "music": {"mode": "track", "track": "missing"}}
    with pytest.raises(ServiceError, match="allow 6"):
        app.start_batch(settings, "", count=7, **args)
    rows = finished(app.start_batch(settings, "", count=6, **args))
    assert len({(r["source"], r["caption"]) for r in rows}) == 6
    assert len({hashlib.sha256(Path(r["output"]).read_bytes()).digest() for r in rows}) == 6
    assert all(r["music"] is None and Path(r["output"]).suffix == ".png" for r in rows)


def test_replace_soundtrack_skips_leading_silence_and_pads(tmp_path):
    app = App(tmp_path / "data", tmp_path / "config")
    rate = 24000
    samples = np.zeros(rate, dtype="<i2")
    samples[rate // 2 :] = 12000 * np.sin(2 * np.pi * 440 * np.arange(rate // 2) / rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(samples.tobytes())
    buf.seek(0)
    song = app.save_resource("audio", "silence-then-tone.wav", buf, len(buf.getvalue()))
    image = tmp_path / "photo.png"
    Image.new("RGB", (190, 90), "red").save(image)
    settings = {
        "canvas": {"preset": "custom", "width": 320, "height": 400},
        "export": {"format": "mp4", "duration": 1.75, "fps": 12},
        "music": {"mode": "track", "track": song["id"]},
    }
    rows = finished(app.start_batch(settings, "", paths=[image], media_ids=["model-zine-09"]))
    for row in rows:
        info = media.probe(row["output"])
        assert info.has_audio and info.duration == pytest.approx(1.75, abs=0.03)
        cmd = [
            media.ffmpeg(),
            "-loglevel",
            "error",
            "-i",
            row["output"],
            "-map",
            "0:a",
            "-ar",
            str(rate),
            "-ac",
            "1",
            "-f",
            "s16le",
            "-",
        ]
        audio = np.frombuffer(subprocess.check_output(cmd), "<i2")
        assert np.abs(audio[: rate // 10]).max() > 5000
        assert np.abs(audio[rate:]).max() < 20


def test_fixed_duration_loops_motion_and_can_be_silent(tmp_path):
    app = App(tmp_path / "data", tmp_path / "config")
    settings = {
        "canvas": {"preset": "custom", "width": 320, "height": 400},
        "title": {"visible": False},
        "link": {"visible": False},
        "music": {"mode": "off"},
        "export": {"duration": 5, "fps": 12},
    }
    (row,) = finished(app.start_batch(settings, "", media_ids=["model-zine-10"]))
    info = media.probe(row["output"])
    assert not info.has_audio and info.duration == 5
    assert (
        np.mean(np.abs(media.frame_at(row["output"], 4.0).astype(float) - media.frame_at(row["output"], 4.5)))
        > 0.5
    )


def test_catalog_is_available_offline():
    assert len(library.PRODUCTS) >= 17
    assert len(library.MUSIC) == 32
    for path in library.PRODUCTS.values():
        info = media.probe(path)
        assert info.kind == "video" and info.width == info.height and info.width >= 800
