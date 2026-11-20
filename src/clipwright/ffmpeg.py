"""Find ffmpeg / ffprobe and run them."""

from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np


class FFmpegError(RuntimeError):
    pass


@functools.lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    """ffmpeg from CLIPWRIGHT_FFMPEG, then PATH, then the copy bundled with imageio-ffmpeg."""
    env = os.environ.get("CLIPWRIGHT_FFMPEG")
    if env and Path(env).exists():
        return env
    found = shutil.which("ffmpeg")
    if found and _has_libass(found):
        return found
    try:
        import imageio_ffmpeg

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if found and not _has_libass(bundled):
            return found
        return bundled
    except Exception:  # pragma: no cover - only without imageio-ffmpeg
        if found:
            return found
        raise FFmpegError("ffmpeg was not found. Install it or set CLIPWRIGHT_FFMPEG.")


@functools.lru_cache(maxsize=1)
def ffmpeg_location() -> str:
    """A path yt-dlp accepts: it wants a binary literally called ffmpeg(.exe), or its folder."""
    exe = Path(ffmpeg_exe())
    if exe.stem.lower() == "ffmpeg":
        return str(exe)
    from .config import data_dir

    target = data_dir() / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not target.exists() or target.stat().st_size != exe.stat().st_size:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(exe, target)
    return str(target)


@functools.lru_cache(maxsize=4)
def _has_libass(exe: str) -> bool:
    try:
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return False
    return " ass " in out


def has_libass() -> bool:
    return _has_libass(ffmpeg_exe())


def run(args: list[str], cwd: str | Path | None = None) -> str:
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise FFmpegError(proc.stderr.strip()[-2000:] or f"ffmpeg exited with {proc.returncode}")
    return proc.stderr


def probe(path: str | Path) -> dict:
    """Duration, size and frame rate of a media file (parsed from `ffmpeg -i`, so no ffprobe is needed)."""
    proc = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    text = proc.stderr
    info: dict = {"duration": 0.0, "width": 0, "height": 0, "fps": 30.0, "has_audio": False, "has_video": False}
    import re

    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        info["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for line in text.splitlines():
        if "Video:" in line and not info["has_video"]:
            info["has_video"] = True
            sm = re.search(r", (\d{2,5})x(\d{2,5})", line)
            if sm:
                info["width"], info["height"] = int(sm[1]), int(sm[2])
            fm = re.search(r"([\d.]+) fps", line)
            if fm:
                info["fps"] = float(fm[1])
        if "Audio:" in line:
            info["has_audio"] = True
    if not info["has_video"] and not info["has_audio"]:
        raise FFmpegError(f"Not a playable media file: {path}")
    return info


def extract_wav(src: str | Path, dst: str | Path, start: float | None = None, end: float | None = None) -> None:
    """16 kHz mono WAV, what Whisper and the loudness analysis want."""
    args: list[str] = []
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(src)]
    if end:
        args += ["-t", f"{end - (start or 0):.3f}"]
    args += ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
    run(args)


def read_wav(path: str | Path) -> np.ndarray:
    import wave

    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def grab_frame(src: str | Path, t: float, dst: str | Path, width: int = 960) -> None:
    run(["-ss", f"{max(t, 0):.3f}", "-i", str(src), "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(dst)])


def version_line() -> str:
    try:
        out = subprocess.run([ffmpeg_exe(), "-version"], capture_output=True, text=True).stdout
        return out.splitlines()[0]
    except Exception as exc:  # pragma: no cover
        return f"unavailable ({exc})"


def json_dumps(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)
