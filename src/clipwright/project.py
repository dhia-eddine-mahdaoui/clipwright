"""A project = one source video, its analysis, the chosen moments and the rendered clips.

Everything lives in one folder per project, as plain JSON next to the media,
so projects survive restarts and can be inspected or deleted by hand.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import facecam, ffmpeg, moments, render, source, transcribe
from .config import DEFAULTS, projects_dir

_lock = threading.RLock()
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clipwright-job")


def _now() -> float:
    return time.time()


class Project:
    def __init__(self, pid: str):
        self.id = pid
        self.dir = projects_dir() / pid
        self.file = self.dir / "project.json"

    # ------------------------------------------------------------------ storage
    @classmethod
    def create(cls, src: str, options: dict | None = None) -> "Project":
        pid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        p = cls(pid)
        p.dir.mkdir(parents=True, exist_ok=True)
        opts = {**DEFAULTS, **{k: v for k, v in (options or {}).items() if v is not None}}
        p.save({
            "id": pid, "source": src, "options": opts, "created": _now(), "updated": _now(),
            "status": "queued", "stage": "queued", "progress": 0.0, "message": "Waiting to start…",
            "error": None, "title": None, "uploader": None, "info": None, "moments": [], "layout": None,
            "detection": None, "clips": {}, "language": None,
        })
        return p

    def load(self) -> dict:
        with _lock:
            return json.loads(self.file.read_text(encoding="utf-8"))

    def save(self, data: dict) -> None:
        with _lock:
            data["updated"] = _now()
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.file)

    def update(self, **fields) -> dict:
        with _lock:
            data = self.load()
            data.update(fields)
            self.save(data)
            return data

    def exists(self) -> bool:
        return self.file.exists()

    def delete(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def source_path(self) -> Path | None:
        data = self.load()
        name = data.get("source_file")
        return self.dir / name if name else None

    def transcript(self) -> dict:
        f = self.dir / "transcript.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"segments": []}

    # ------------------------------------------------------------------ pipeline
    def _progress(self, stage: str, lo: float, hi: float) -> Callable[[float, str], None]:
        last = [0.0]

        def cb(frac: float, msg: str) -> None:
            if _now() - last[0] < 0.5 and frac < 1:
                return
            last[0] = _now()
            self.update(stage=stage, progress=round(lo + (hi - lo) * frac, 3), message=msg)

        return cb

    def analyze(self) -> dict:
        data = self.load()
        opts = data["options"]
        start = source.parse_time(opts.get("from"))
        end = source.parse_time(opts.get("to"))
        try:
            self.update(status="running", stage="source", progress=0.0, message="Getting the video…", error=None, clips={})
            shutil.rmtree(self.dir / "clips", ignore_errors=True)
            src = data["source"]
            if source.is_url(src):
                path, meta = source.download(src, self.dir, start, end, progress=self._progress("source", 0.0, 0.3))
            else:
                path, meta = source.import_file(Path(src), self.dir, start, end)
            info = ffmpeg.probe(path)
            # Uploads arrive as a temp file: keep the title set from the original file name.
            title = data.get("title") or meta.get("title")
            self.update(source_file=path.name, info=info, title=title, uploader=meta.get("uploader"),
                        offset=meta.get("offset", 0.0), stage="audio", progress=0.32, message="Reading the audio…")

            wav = self.dir / "audio.wav"
            if info["has_audio"]:
                ffmpeg.extract_wav(path, wav)
                samples = ffmpeg.read_wav(wav)
            else:
                import numpy as np

                samples = np.zeros(int(info["duration"] * 16000), dtype="float32")

            self.update(stage="transcribe", progress=0.35, message=f"Loading speech model ({opts['model']})…")
            if info["has_audio"]:
                tr = transcribe.transcribe(wav, opts["model"], opts.get("language"),
                                           progress=self._progress("transcribe", 0.35, 0.82))
            else:
                tr = {"language": None, "segments": []}
            (self.dir / "transcript.json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")

            self.update(stage="moments", progress=0.84, message="Finding the best moments…", language=tr.get("language"))
            found = moments.find_moments(tr, samples, count=int(opts["count"]), min_len=float(opts["min_len"]),
                                         max_len=float(opts["max_len"]), target_len=float(opts["target_len"]))
            items = [m.to_dict() for m in found]
            for m in items:
                m["caption"] = moments.social_caption(m["title"], meta.get("uploader"))
                m["hook"] = ""

            self.update(stage="layout", progress=0.9, message="Looking for the facecam…", moments=items)
            if info["has_video"]:
                det = facecam.detect(path, ranges=[(m["start"], m["end"]) for m in items] or None)
                layout = facecam.default_layout(det, info["width"], info["height"], opts.get("layout", "auto"))
                if opts.get("layout", "auto") == "auto":
                    # Streams switch scenes (just chatting, gameplay, screen share): pick a layout per moment
                    # when a moment clearly differs from the overall one.
                    for m in items:
                        dm = facecam.detect(path, ranges=[(m["start"], m["end"])], count=12)
                        m["scene"] = dm["kind"]
                        if dm["kind"] != det["kind"] and (dm["confidence"] >= 0.35 or dm["kind"] == "none"):
                            m["layout"] = facecam.default_layout(dm, info["width"], info["height"], "auto")
            else:
                det, layout = {"kind": "none"}, None
            return self.update(status="ready", stage="ready", progress=1.0, detection=det, layout=layout, moments=items,
                               message=f"{len(items)} moments found. Review them, then export.")
        except Exception as exc:
            traceback.print_exc()
            return self.update(status="error", stage="error", message=str(exc), error=traceback.format_exc()[-3000:])

    def render(self, ids: list[str] | None = None, style: str | None = None) -> dict:
        data = self.load()
        info, layout = data["info"], data["layout"]
        if not info or not layout:
            raise RuntimeError("Analyze the video first.")
        style = style or data["options"].get("caption_style", "bold")
        chosen = [m for m in data["moments"] if (ids and m["id"] in ids) or (not ids and m.get("selected", True))]
        if not chosen:
            raise RuntimeError("No moments selected.")
        words = transcribe.all_words(self.transcript())
        clips = dict(data.get("clips") or {})
        self.update(status="rendering", stage="render", progress=0.0, message="Rendering clips…", error=None)
        try:
            for n, m in enumerate(chosen):
                self.update(progress=n / len(chosen), message=f"Rendering clip {n + 1} of {len(chosen)}…")
                name = f"clip-{m['id']}"
                res = render.render_clip(self.source_path, info, m["start"], m["end"], m.get("layout") or layout,
                                         self.dir / "clips", name, words=words, style=style,
                                         hook=(m.get("hook") or "").strip() or None)
                (self.dir / "clips" / f"{name}.txt").write_text(m.get("caption", ""), encoding="utf-8")
                clips[m["id"]] = {**res, "style": style, "rendered": _now(), "start": m["start"], "end": m["end"]}
                self.update(clips=clips)
            return self.update(status="ready", stage="done", progress=1.0,
                               message=f"{len(chosen)} clip(s) ready to download.")
        except Exception as exc:
            traceback.print_exc()
            return self.update(status="error", stage="error", message=str(exc), error=traceback.format_exc()[-3000:])


# ---------------------------------------------------------------------- helpers

def list_projects() -> list[dict]:
    out = []
    for f in sorted(projects_dir().glob("*/project.json"), reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({k: d.get(k) for k in ("id", "title", "source", "status", "stage", "progress", "message",
                                           "created", "updated", "uploader")} | {"moments": len(d.get("moments", [])),
                                                                                 "clips": len(d.get("clips", {}))})
    return out


def get(pid: str) -> Project:
    if not pid or "/" in pid or "\\" in pid or ".." in pid:
        raise KeyError(pid)
    p = Project(pid)
    if not p.exists():
        raise KeyError(pid)
    return p


def submit(fn, *args):
    return _pool.submit(fn, *args)


def recover_interrupted() -> None:
    """Projects that were mid-job when the app closed are marked as interrupted."""
    for f in projects_dir().glob("*/project.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("status") in ("running", "rendering", "queued"):
            p = Project(d["id"])
            if d.get("moments"):
                p.update(status="ready", stage="ready", message="Rendering was interrupted. Export again.")
            else:
                p.update(status="error", stage="error", message="Analysis was interrupted. Start it again.")
