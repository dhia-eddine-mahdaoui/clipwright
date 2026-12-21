"""Get the source video: download a link with yt-dlp, or copy a local file."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Callable

from . import ffmpeg

Progress = Callable[[float, str], None]

_URL = re.compile(r"^https?://", re.I)


def is_url(value: str) -> bool:
    return bool(_URL.match(value.strip()))


def parse_time(value: str | float | int | None) -> float | None:
    """Accept 90, "90", "1:30", "01:02:03"."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    parts = [float(p) for p in str(value).strip().split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def check_link(url: str) -> dict:
    """Metadata about a link without downloading it."""
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "duration": info.get("duration"),
        "is_live": bool(info.get("is_live")),
        "thumbnail": info.get("thumbnail"),
        "extractor": info.get("extractor_key"),
    }


def download(url: str, dest_dir: Path, start: float | None = None, end: float | None = None,
             progress: Progress | None = None, max_height: int = 1080) -> tuple[Path, dict]:
    """Download (optionally only a time range of) a public video. Returns (file, metadata)."""
    import yt_dlp

    dest_dir.mkdir(parents=True, exist_ok=True)
    # Some yt-dlp code paths look for ffmpeg on PATH only, so put ours there too.
    import os

    ff_dir = str(Path(ffmpeg.ffmpeg_location()).parent)
    if ff_dir not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = ff_dir + os.pathsep + os.environ.get("PATH", "")

    def hook(d):
        if progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            frac = (done / total) if total else 0.0
            progress(min(frac, 1.0), f"Downloading… {done / 1e6:.0f} MB")

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/bv*[height<={max_height}]+ba/b[height<={max_height}]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(dest_dir / "source.%(ext)s"),
        "ffmpeg_location": ffmpeg.ffmpeg_location(),
        "progress_hooks": [hook],
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
    }
    if start is not None or end is not None:
        from yt_dlp.utils import download_range_func

        opts["download_ranges"] = download_range_func(None, [(start or 0, end or float("inf"))])
        opts["force_keyframes_at_cuts"] = True

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if info.get("is_live"):
            raise RuntimeError("This channel is live right now. Use the VOD once the stream ends, or record it and import the file.")

    files = sorted(dest_dir.glob("source.*"), key=lambda p: p.stat().st_size, reverse=True)
    files = [f for f in files if f.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if not files:
        raise RuntimeError("The download finished but no video file was produced.")
    meta = {
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "webpage_url": info.get("webpage_url") or url,
        "offset": start or 0.0,
    }
    return files[0], meta


def import_file(path: Path, dest_dir: Path, start: float | None = None, end: float | None = None) -> tuple[Path, dict]:
    """Copy (or cut a range out of) a local file into the project."""
    if not path.exists():
        raise FileNotFoundError(path)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"source{path.suffix.lower() or '.mp4'}"
    if start is None and end is None:
        if path.resolve() != out.resolve():
            shutil.copy2(path, out)
    else:
        # Stream copy keeps the original codecs, so keep a container that can hold them: MP4 cannot
        # hold WebM's VP8/VP9 and Vorbis/Opus, or many MKV codecs. Matroska holds anything else.
        suffix = path.suffix.lower()
        out = dest_dir / ("source.mp4" if suffix in {".mp4", ".m4v", ".mov"} else "source.webm" if suffix == ".webm" else "source.mkv")
        args = ["-ss", f"{start or 0:.3f}", "-i", str(path)]
        if end is not None:
            args += ["-t", f"{end - (start or 0):.3f}"]
        args += ["-c", "copy", "-avoid_negative_ts", "make_zero", str(out)]
        ffmpeg.run(args)
    return out, {"title": path.stem, "uploader": None, "webpage_url": None, "offset": start or 0.0}
