"""Application services: media library, uploads, presets, exports and jobs.

The HTTP layer calls only this module; it holds no rendering logic itself.
"""
from __future__ import annotations

import copy
import random
from datetime import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import batch as B, library as L
from .core import export as X
from .core import fonts
from .core import media as M
from .core import settings as S

ID_RE = re.compile(r"^(?:(?:up|lib)-[a-f0-9]{8,40}|model-[a-z0-9-]{1,80})$")
EXPORT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,120}\.(mp4|png)$")
PRIMARY_COLORS = ("#ff0000", "#009b24", "#0000ff", "#40e0d0", "#ff8000")

DEFAULT_CAPTIONS = Path(__file__).resolve().parents[2] / "captions" / "Goosnav_Phrasebook_Curated.txt"

AD_SCRIPTS = DEFAULT_CAPTIONS.with_name("Goosnav_Ad_Scripts.txt")


def select_script_subtitle(settings, source):
    subtitle = settings["subtitle"]
    if subtitle["mode"] == "script":
        # A given source and headline keep their choice across preview frames and export.
        seed = str(source) + "\n" + settings["title"]["text"]
        lines = B.read_captions([AD_SCRIPTS], False)
        headline = " ".join(settings["title"]["text"].split()).casefold()
        choices = [line for line in lines if line.casefold() != headline]
        subtitle["text"] = random.Random(seed).choice(choices or lines)


def export_name(caption: str, fmt: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", caption).strip("-")[:80] or "ad"
    return f"{base}_{datetime.now().astimezone():%Y%m%d-%H%M%S-%f}.{fmt}"


MAX_UPLOAD = 4 * 1024**3
MAX_FONT = 30 * 1024**2


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def normalize_workspace(raw: dict, previous: dict | None = None, local: bool = True) -> dict:
    out = copy.deepcopy(previous or {})
    if isinstance(raw.get("settings"), dict):
        out["settings"] = S.normalize(raw["settings"])
        out["imageDefaults"] = True
    if raw.get("xpTextDefaults") is True:
        out["xpTextDefaults"] = True
    if "mediaId" in raw:
        mid = raw["mediaId"]
        out["mediaId"] = mid if isinstance(mid, str) and ID_RE.fullmatch(mid) else None
    if raw.get("mode") in ("single", "batch"):
        out["mode"] = raw["mode"]
    batch = raw.get("batch")
    if isinstance(batch, dict):
        saved = out.setdefault("batch", {})
        for key in ("job", "lastJob", "captionMode", "source"):
            if key in batch:
                value = batch[key]
                if key in ("job", "lastJob"):
                    saved[key] = value if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{16}", value) else None
                elif key == "captionMode" and value in ("fixed", "random"):
                    saved[key] = value
                elif key == "source" and value in ("folder", "uploads") and (local or value == "uploads"):
                    saved[key] = value
        if batch.get("quantityMode") in ("once", "count"):
            saved["quantityMode"] = batch["quantityMode"]
        if "postCount" in batch:
            try:
                saved["postCount"] = str(max(1, min(10000, int(batch["postCount"]))))
            except (TypeError, ValueError):
                pass
        if isinstance(batch.get("captionUploads"), list):
            saved["captionUploads"] = [x for x in batch["captionUploads"][:100] if isinstance(x, dict)
                and re.fullmatch(r"text-[a-f0-9]{16}", str(x.get("id", "")))
                and isinstance(x.get("name"), str)]
        if local:
            for key in ("batchFolder", "batchOutput", "captionFile", "destination"):
                if key in batch and isinstance(batch[key], str):
                    saved[key] = batch[key][:4096]
        if isinstance(batch.get("uploads"), list):
            saved["uploads"] = [
                {"id": item["id"], "name": str(item.get("name", ""))[:200]}
                for item in batch["uploads"][:500] if isinstance(item, dict)
                and isinstance(item.get("id"), str) and ID_RE.fullmatch(item["id"])
                and (item["id"].startswith("up-") or item["id"] in L.PRODUCTS)
            ]
    return out


@dataclass
class Job:
    id: str
    kind: str
    name: str
    state: str = "queued"  # queued | running | done | failed | cancelled
    progress: float = 0.0
    error: str = ""
    output: str = ""
    results: list = field(default_factory=list)
    total: int = 0
    destination: str = ""
    started: float = field(default_factory=time.time)
    cancel: threading.Event = field(default_factory=threading.Event)

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "name": self.name, "state": self.state,
                "results": list(self.results), "total": self.total, "destination": self.destination,
                "progress": round(self.progress, 4), "error": self.error, "output": self.output}


class App:
    def __init__(self, data_dir: Path, config_dir: Path, default_roots: list[str] | None = None):
        self.data = data_dir
        self.config_dir = config_dir
        self.uploads = data_dir / "uploads"
        self.exports = data_dir / "exports"
        self.resources = data_dir / "resources"
        self.thumbs = data_dir / "thumbs"
        self.font_dir = data_dir / "fonts"
        for d in (self.uploads, self.exports, self.thumbs, self.font_dir, self.resources, config_dir):
            d.mkdir(parents=True, exist_ok=True)
        fonts.set_user_dir(self.font_dir)
        self.config_path = config_dir / "config.json"
        self.lock = threading.RLock()
        self.config = self._load_config(default_roots or [])
        self.jobs: dict[str, Job] = {}
        self.border_colors = {}
        self.queue_lock = threading.Lock()  # one render at a time
        self._library: dict[str, Path] = {}
        self._selected: dict[str, Path] = {}
        self._library_at = 0.0

    # ------------------------------------------------------------ config
    def _load_config(self, default_roots: list[str]) -> dict:
        cfg = {"library_roots": default_roots, "presets": {}}
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw.get("library_roots"), list):
                cfg["library_roots"] = [str(r) for r in raw["library_roots"]][:20]
            if isinstance(raw.get("workspace"), dict):
                cfg["workspace"] = normalize_workspace(raw["workspace"])
            if isinstance(raw.get("presets"), dict):
                cfg["presets"] = {str(k)[:60]: S.normalize(v) for k, v in raw["presets"].items()}
        except (OSError, ValueError, AttributeError):
            pass
        cfg["presets"].setdefault("Reference ad", S.normalize({
            "title": {"text": "ALL OF THIS\nCAN BE YOURS"},
            "retro": {"enabled": True, "pixel": 3, "shadow": True},
            "media": {"border_enabled": True},
        }))
        return cfg

    def _save_config(self) -> None:
        tmp = self.config_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.config, indent=1), encoding="utf-8")
        os.replace(tmp, self.config_path)

    def workspace(self, local: bool = True) -> dict | None:
        with self.lock:
            state = copy.deepcopy(self.config.get("workspace"))
        if state and not local:
            batch = state.get("batch", {})
            for key in ("batchFolder", "batchOutput", "captionFile", "destination"):
                batch.pop(key, None)
            if batch.get("source") == "folder":
                batch["source"] = "uploads"
        return state

    def save_workspace(self, raw: dict, local: bool = True) -> None:
        with self.lock:
            self.config["workspace"] = normalize_workspace(raw, self.config.get("workspace"), local)
            self._save_config()

    # ------------------------------------------------------------ media
    def _scan_library(self, force: bool = False) -> dict[str, Path]:
        with self.lock:
            if not force and time.time() - self._library_at < 20:
                return self._library
            found: dict[str, Path] = {}
            for root in self.config["library_roots"]:
                rp = Path(root).expanduser()
                if not rp.is_dir():
                    continue
                for dirpath, dirnames, filenames in os.walk(rp):
                    depth = len(Path(dirpath).relative_to(rp).parts)
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")] if depth < 4 else []
                    for fn in filenames:
                        if Path(fn).suffix.lower() in M.MEDIA_EXT and not fn.startswith("."):
                            p = Path(dirpath) / fn
                            found["lib-" + hashlib.sha1(str(p).encode()).hexdigest()[:16]] = p
                    if len(found) > 2000:
                        break
            self._library, self._library_at = found, time.time()
            return found

    def resolve(self, media_id: str | None) -> Path | None:
        if not media_id:
            return None
        if not ID_RE.match(media_id):
            raise ServiceError(400, "BAD_MEDIA", "Unknown media id")
        if media_id in L.PRODUCTS:
            return L.PRODUCTS[media_id]
        if media_id.startswith("up-"):
            hits = [h for h in self.uploads.glob(media_id + ".*") if h.suffix.lower() in M.MEDIA_EXT]
            if hits:
                return hits[0]
        else:
            p = self._selected.get(media_id) or self._scan_library().get(media_id) or self._scan_library(force=True).get(media_id)
            if p and p.is_file():
                return p
        raise ServiceError(404, "NO_MEDIA", "That media is no longer available")

    def _item(self, mid: str, p: Path, source: str) -> dict | None:
        try:
            info = M.probe(p)
        except (M.MediaError, OSError, Exception):
            return None
        name = p.name
        if source == "upload":
            meta = p.with_suffix(p.suffix + ".name")
            if meta.exists():
                name = meta.read_text(encoding="utf-8")[:200]
        return {"id": mid, "name": name, "source": source, "info": info.to_dict(),
                "folder": p.parent.name if source == "library" else "", "mtime": p.stat().st_mtime}

    def list_media(self, refresh: bool = False) -> list[dict]:
        items = []
        for p in sorted(self.uploads.iterdir(), key=lambda q: q.stat().st_mtime, reverse=True):
            if p.suffix.lower() in M.MEDIA_EXT and ID_RE.match(p.stem):
                it = self._item(p.stem, p, "upload")
                if it:
                    items.append(it)
        lib = sorted(self._scan_library(refresh).items(), key=lambda kv: kv[1].stat().st_mtime, reverse=True)
        for mid, p in lib:
            it = self._item(mid, p, "library")
            if it:
                items.append(it)
        known = {item["id"] for item in items}
        for mid, p in list(self._selected.items()):
            if mid not in known and p.is_file():
                item = self._item(mid, p, "folder")
                if item:
                    items.append(item)
        for mid in L.product_ids():
            path = L.PRODUCTS[mid]
            items.append({"id": mid, "source": "product", "name": L.product_name(path),
                          "folder": "", "mtime": path.stat().st_mtime, "info": L.PRODUCT_INFO[path.stem]})
        return items

    def inspect_folder(self, folder: str) -> dict:
        source = Path(folder).expanduser().resolve() if folder.strip() else None
        if source is None or not source.is_dir():
            raise ServiceError(400, "BAD_FOLDER", "Choose an existing source folder")
        paths = sorted(p for p in source.iterdir() if p.is_file() and not p.name.startswith(".")
                       and p.suffix.lower() in M.MEDIA_EXT)
        sample = None
        for path in paths[:30]:
            mid = "lib-" + hashlib.sha1(str(path).encode()).hexdigest()[:16]
            sample = self._item(mid, path, "folder")
            if sample:
                self._selected[mid] = path
                break
        return {"folder": str(source), "count": len(paths), "sample": sample,
                "images": sum(p.suffix.lower() in M.IMAGE_EXT for p in paths),
                "videos": sum(p.suffix.lower() in M.VIDEO_EXT for p in paths)}

    def save_upload(self, filename: str, stream, length: int) -> dict:
        ext = Path(filename).suffix.lower()
        if ext not in M.MEDIA_EXT:
            raise ServiceError(415, "BAD_TYPE", "Use an image (PNG, JPG, WebP) or a video (MP4, MOV, WebM, GIF)")
        if length <= 0 or length > MAX_UPLOAD:
            raise ServiceError(413, "TOO_BIG", "Files must be under 4 GB")
        mid = "up-" + uuid.uuid4().hex[:16]
        dest = self.uploads / (mid + ext)
        part = dest.with_suffix(ext + ".part")
        remaining = length
        try:
            with open(part, "wb") as f:
                while remaining > 0:
                    chunk = stream.read(min(1 << 20, remaining))
                    if not chunk:
                        raise ServiceError(400, "SHORT_UPLOAD", "The upload was interrupted")
                    f.write(chunk)
                    remaining -= len(chunk)
            os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)
        dest.with_suffix(ext + ".name").write_text(Path(filename).name[:200], encoding="utf-8")
        item = self._item(mid, dest, "upload")
        if item is None:
            self.delete_upload(mid)
            raise ServiceError(415, "UNREADABLE", "That file could not be read as an image or video")
        return item

    def save_resource(self, kind, name, stream, length):
        ext = Path(name).suffix.lower()
        audio = kind == "audio"
        limit = 256 * 1024**2 if audio else 4 * 1024**2
        if not 0 < length <= limit:
            raise ServiceError(413, "BAD_SIZE", f"Choose a file under {limit // 1024**2} MB")
        if ext not in (M.AUDIO_FORMATS if audio else {".txt"}):
            raise ServiceError(415, "BAD_TYPE", "Choose an audio file" if audio else "Choose a .txt file")
        name = Path(name).name[:180]
        part = self.resources / (uuid.uuid4().hex + ".part")
        digest = hashlib.sha256(name.encode("utf-8"))
        try:
            with part.open("wb") as f:
                remaining = length
                while remaining:
                    chunk = stream.read(min(1 << 20, remaining))
                    if not chunk:
                        raise ServiceError(400, "SHORT_UPLOAD", "Upload interrupted")
                    f.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            rid = ("audio-" if audio else "text-") + digest.hexdigest()[:16]
            dest = self.resources / (rid + ext)
            if dest.is_file():
                return {"id": rid, "name": name}
            if audio:
                cmd = [M.ffmpeg(), "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe",
                       "-f", M.AUDIO_FORMATS[ext], "-i", str(part), "-map",
                       "0:a:0", "-t", "0.2", "-f", "null", "-"]
                if subprocess.run(cmd, capture_output=True, timeout=30, **M._hidden()).returncode:
                    raise ServiceError(415, "BAD_AUDIO", "Could not decode that audio file")
            else:
                try:
                    B.read_captions([part], False)
                except ValueError as exc:
                    raise ServiceError(400, "BAD_CAPTIONS", str(exc)) from exc
            meta = part.with_suffix(".label")
            try:
                meta.write_text(name, encoding="utf-8")
                os.replace(meta, dest.with_suffix(".name"))
                os.replace(part, dest)
            finally:
                meta.unlink(missing_ok=True)
        finally:
            part.unlink(missing_ok=True)
        return {"id": rid, "name": name}

    def tracks(self):
        tracks = dict(L.MUSIC)
        for path in self.resources.glob("audio-*"):
            if path.suffix.lower() in M.AUDIO_FORMATS:
                tracks[path.stem] = path
        return tracks

    def track_list(self):
        return [{"id": key, "name": (path.stem if key in L.MUSIC else
                 path.with_suffix(".name").read_text(encoding="utf-8"))} for key, path in self.tracks().items()]

    def soundtrack(self, settings, rng):
        mode = settings["music"]["mode"]
        if mode == "random":
            if not L.MUSIC:
                raise ServiceError(400, "NO_TRACKS", "The soundtrack library is empty")
            return rng.choice(list(L.MUSIC.values()))
        if mode == "track":
            track = self.tracks().get(settings["music"]["track"])
            if track is None:
                raise ServiceError(400, "NO_TRACK", "Choose a soundtrack")
            return track
        return None

    def delete_upload(self, mid: str) -> None:
        if not ID_RE.match(mid) or not mid.startswith("up-"):
            raise ServiceError(400, "BAD_MEDIA", "Only uploads can be deleted")
        for p in self.uploads.glob(mid + ".*"):
            p.unlink(missing_ok=True)
        for p in self.thumbs.glob(mid + ".*"):
            p.unlink(missing_ok=True)

    def thumb(self, mid: str) -> Path:
        p = self.resolve(mid)
        if mid in L.PRODUCTS:
            return p.with_suffix(".jpg")
        out = self.thumbs / f"{mid}.{int(p.stat().st_mtime)}.jpg"
        if not out.exists():
            M.thumbnail(p, out)
        return out

    # ------------------------------------------------------------ fonts
    def save_font(self, filename: str, stream, length: int) -> dict:
        ext = Path(filename).suffix.lower()
        if ext not in (".ttf", ".otf", ".ttc"):
            raise ServiceError(415, "BAD_FONT", "Fonts must be .ttf, .otf or .ttc")
        if length <= 0 or length > MAX_FONT:
            raise ServiceError(413, "TOO_BIG", "Fonts must be under 30 MB")
        stem = fonts.safe_font_name(filename)
        dest = self.font_dir / (stem + ext)
        data = stream.read(length)
        tmp = dest.with_suffix(ext + ".part")
        tmp.write_bytes(data)
        try:
            from PIL import ImageFont
            ImageFont.truetype(str(tmp), 20)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            raise ServiceError(415, "BAD_FONT", "That font file could not be opened") from exc
        os.replace(tmp, dest)
        fonts.refresh()
        return {"id": "user-" + stem, "label": stem + " (uploaded)"}

    # ------------------------------------------------------------ presets / library roots
    def presets(self) -> dict:
        return self.config["presets"]

    def save_preset(self, name: str, settings: dict) -> None:
        name = re.sub(r"\s+", " ", str(name)).strip()[:60]
        if not name:
            raise ServiceError(400, "BAD_NAME", "Give the preset a name")
        with self.lock:
            self.config["presets"][name] = S.normalize(settings)
            self._save_config()

    def delete_preset(self, name: str) -> None:
        with self.lock:
            self.config["presets"].pop(name, None)
            self._save_config()

    def set_roots(self, roots: list[str]) -> list[str]:
        clean = []
        for r in roots[:20]:
            r = str(r).strip()
            if r and Path(r).expanduser().is_dir():
                clean.append(str(Path(r).expanduser().resolve()))
        with self.lock:
            self.config["library_roots"] = clean
            self._save_config()
            self._library_at = 0
        return clean

    # ------------------------------------------------------------ render
    def _border_settings(self, s: dict, media_id: str | None) -> dict:
        # Keep the preview and export identical; never randomize individual video frames.
        if s["media"]["border_enabled"] and s["media"]["border_random"]:
            key = (media_id, s["title"]["text"])
            with self.lock:
                if key not in self.border_colors:
                    if len(self.border_colors) >= 1000:
                        self.border_colors.clear()
                    self.border_colors[key] = random.choice(PRIMARY_COLORS)
                s["media"]["border_color"] = self.border_colors[key]
        return s

    def preview_png(self, settings: dict, media_id: str | None, t: float) -> bytes:
        import io

        from PIL import Image
        s = self._border_settings(S.normalize(settings), media_id)
        path = self.resolve(media_id)
        select_script_subtitle(s, path)
        arr = X.render_still(s, str(path) if path else None, max(0.0, float(t)))
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, "PNG", compress_level=1)
        return buf.getvalue()

    def plan(self, settings: dict, media_id: str | None) -> dict:
        s = self._border_settings(S.normalize(settings), media_id)
        path = self.resolve(media_id)
        return X.plan(s, M.probe(path) if path else None)

    def start_export(self, settings: dict, media_id: str | None, quick: bool = False) -> Job:
        s = self._border_settings(S.normalize(settings), media_id)
        path = self.resolve(media_id)
        select_script_subtitle(s, path)
        fmt = "mp4" if quick else s["export"]["format"]
        if fmt == "auto":
            fmt = "mp4" if path and M.probe(path).kind == "video" else "png"
        music = self.soundtrack(s, random) if fmt == "mp4" else None
        name = export_name(s["title"]["text"], fmt)
        job = Job(id=secrets.token_hex(8), kind="preview" if quick else "export", name=name)
        self.jobs[job.id] = job
        for old in sorted((j for j in self.jobs.values() if j.state in ("done", "failed", "cancelled")), key=lambda j: j.started)[:-40]:
            self.jobs.pop(old.id, None)

        def run():
            with self.queue_lock:
                if job.cancel.is_set():
                    job.state = "cancelled"
                    return
                job.state = "running"
                out = (self.data / "previews" if quick else self.exports) / name
                try:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    if fmt == "png":
                        X.export_png(s, str(path) if path else None, out)
                    else:
                        X.export_mp4(s, str(path) if path else None, out,
                                     progress=lambda f: setattr(job, "progress", f), cancel=job.cancel, half=quick, music=music)
                    job.output = name
                    job.progress = 1.0
                    job.state = "done"
                    if quick:
                        self._prune_previews()
                except X.Cancelled:
                    job.state = "cancelled"
                except Exception as exc:  # surfaced to the GUI, details in the log
                    job.state = "failed"
                    job.error = str(exc)[:300] or exc.__class__.__name__
                    import traceback
                    traceback.print_exc()

        threading.Thread(target=run, daemon=True, name="render-" + job.id).start()
        return job

    def start_batch(self, settings: dict, folder: str, output: str = "",
                    caption_mode: str = "fixed", caption_file: str = "", media_ids: list | None = None,
                    *, count=None, caption_files=None, caption_ids=(), paths=None, seed=None) -> Job:
        jid = secrets.token_hex(8)
        folder_name = f"goosnav_frame_{datetime.now():%Y-%m-%d_%H-%M-%S-%f}"
        files = []
        parent = self.exports
        if folder.strip():
            source = Path(folder).expanduser().resolve()
            if not source.is_dir():
                raise ServiceError(400, "BAD_FOLDER", "Enter an existing source folder")
            parent = source
            files = sorted(p for p in source.iterdir() if p.is_file() and not p.name.startswith(".")
                           and p.suffix.lower() in M.MEDIA_EXT)
        if media_ids is not None:
            if not isinstance(media_ids, list) or len(media_ids) > 500 or (not media_ids and not files and not paths):
                raise ServiceError(400, "BAD_BATCH", "Select 1–500 files or products")
            if any(not isinstance(mid, str) or not (mid.startswith("up-") or mid in L.PRODUCTS) for mid in media_ids):
                raise ServiceError(400, "BAD_BATCH", "Select uploaded files or products")
            files.extend(self.resolve(mid) for mid in media_ids)
        files = list(dict.fromkeys([*files, *(paths or [])]))
        if not files:
            raise ServiceError(400, "EMPTY_FOLDER", "Select products or a folder containing images or videos")
        destination = (Path(output).expanduser().resolve() if output.strip() else parent) / folder_name
        if caption_mode not in ("fixed", "random"):
            raise ServiceError(400, "BAD_CAPTIONS", "Choose fixed or random captions")
        s = S.normalize(settings)
        rng = random if seed is None else random.Random(seed)
        captions = [s["title"]["text"]]
        try:
            if caption_mode == "random":
                if caption_files is not None and (not isinstance(caption_files, list) or
                        any(not isinstance(p, str) for p in caption_files)):
                    raise ValueError("Choose caption text files")
                sources = [Path(p).expanduser() for p in (caption_files or []) if p]
                if caption_file:
                    sources.append(Path(caption_file).expanduser())
                if not isinstance(caption_ids, (list, tuple)) or len(caption_ids) > 100:
                    raise ValueError("Choose up to 100 caption files")
                for cid in caption_ids:
                    if not isinstance(cid, str) or not re.fullmatch(r"text-[a-f0-9]{16}", cid):
                        raise ValueError("Unknown caption file")
                    sources.append(self.resources / (cid + ".txt"))
                captions = B.read_captions(sources or [DEFAULT_CAPTIONS], s["title"]["uppercase"])
            def still_pixels(path):
                if path.suffix.lower() in M.IMAGE_EXT:
                    return M.load_image(path)
                if s["export"]["format"] == "png":
                    info = M.probe(path)
                    t = X.plan(s, info)["start"] + s["export"]["time"]
                    if s["export"]["duration"] and info.duration:
                        t %= info.duration
                    return M.frame_at(path, t)
                return None

            posts = B.plan_posts(files, captions, count, rng, s["title"]["visible"], still_pixels)
        except (ValueError, OSError, M.MediaError) as exc:
            raise ServiceError(400, "BAD_BATCH", str(exc)) from exc
        if s["export"]["format"] != "png" and s["music"]["mode"] == "track" and (
                s["export"]["format"] == "mp4" or any(p.suffix.lower() in M.VIDEO_EXT for p in files)):
            self.soundtrack(s, rng)
        job = Job(id=jid, kind="batch", name="Batch export", total=len(posts), destination=str(destination))
        self.jobs[job.id] = job

        threading.Thread(target=self._run_batch, args=(job, posts, captions, s, rng),
                         daemon=True, name="batch-" + job.id).start()
        return job

    def _export_post(self, job, path, caption, captions, settings, rng, seen, progress):
        item = copy.deepcopy(settings)
        fmt = item["export"]["format"]
        if fmt == "auto":
            fmt = "png" if M.probe(path).kind == "image" else "mp4"
        music = self.soundtrack(item, rng) if fmt == "mp4" else None
        for title, color in B.looks(caption, captions, item, PRIMARY_COLORS, rng):
            if job.cancel.is_set():
                raise X.Cancelled()
            item["title"]["text"], item["media"]["border_color"] = title, color
            select_script_subtitle(item, path)
            out = Path(job.destination) / export_name(title, fmt)
            try:
                B.render_unique(item, path, out, music, seen, job.cancel, progress)
            except B.DuplicateVisual:
                continue
            return {"source": str(path), "caption": title,
                    "subtitle": item["subtitle"]["text"] if item["subtitle"]["mode"] != "off" else "", "music": str(music) if music else None,
                    "border_color": color if item["media"]["border_enabled"] else None,
                    "output": str(out), "download": f"/api/jobs/{job.id}/files/{out.name}", "error": ""}
        raise B.DuplicateVisual("This ad matches another export. Add captions or change the source.")

    def _run_batch(self, job, posts, captions, settings, rng):
        seen = set()
        destination = Path(job.destination)
        with self.queue_lock:
            try:
                if job.cancel.is_set():
                    raise X.Cancelled()
                destination.mkdir(parents=True, exist_ok=False)
                job.state = "running"
                for i, (path, caption) in enumerate(posts):
                    if job.cancel.is_set():
                        raise X.Cancelled()
                    def progress(f):
                        job.progress = (i + f) / job.total
                    try:
                        row = self._export_post(job, path, caption, captions, settings, rng, seen, progress)
                    except X.Cancelled:
                        raise
                    except Exception as exc:
                        row = {"source": str(path), "caption": caption, "output": "", "error": str(exc)}
                    job.results.append(row)
                    job.progress = (i + 1) / job.total
                failures = sum(bool(r["error"]) for r in job.results)
                terminal = "failed" if failures else "done"
                job.error = f"{failures} of {job.total} files failed; see results" if failures else ""
            except X.Cancelled:
                terminal = "cancelled"
            except Exception as exc:
                terminal, job.error = "failed", str(exc)
            try:
                if destination.is_dir():
                    report = destination / ("batch-" + job.id + ".json")
                    report.write_text(json.dumps(dict(job.public(), state=terminal), indent=2), encoding="utf-8")
            except OSError as exc:
                terminal, job.error = "failed", f"Could not save batch report: {exc}"
            job.state = terminal

    def batch_file(self, jid: str, name: str) -> Path:
        job = self.job(jid)
        for result in list(job.results):
            if not result.get("error") and result.get("output"):
                path = Path(result["output"])
                if path.name == name and path.is_file():
                    return path
        raise ServiceError(404, "NO_FILE", "That batch file is no longer available")

    def _prune_previews(self) -> None:
        files = sorted((self.data / "previews").glob("*.mp4"), key=lambda p: p.stat().st_mtime)
        for p in files[:-6]:
            p.unlink(missing_ok=True)

    def job(self, jid: str) -> Job:
        j = self.jobs.get(jid)
        if not j:
            raise ServiceError(404, "NO_JOB", "Unknown job")
        return j

    def list_exports(self) -> list[dict]:
        out = []
        for p in sorted(self.exports.iterdir(), key=lambda q: q.stat().st_mtime, reverse=True):
            if EXPORT_RE.match(p.name):
                out.append({"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime})
        return out

    def export_path(self, name: str, preview: bool = False) -> Path:
        if not EXPORT_RE.match(name):
            raise ServiceError(400, "BAD_NAME", "Bad file name")
        p = (self.data / "previews" if preview else self.exports) / name
        if not p.is_file():
            raise ServiceError(404, "NO_FILE", "That export no longer exists")
        return p

    def delete_export(self, name: str) -> None:
        self.export_path(name).unlink(missing_ok=True)

    def clear_previews(self) -> None:
        shutil.rmtree(self.data / "previews", ignore_errors=True)
