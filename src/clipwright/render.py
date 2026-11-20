"""Cut a moment out of the source and render it as a 1080x1920 MP4."""

from __future__ import annotations

from pathlib import Path

from . import captions, ffmpeg
from .config import OUT_H, OUT_W


def _px(rect: list[float], src_w: int, src_h: int) -> tuple[int, int, int, int]:
    x, y, w, h = rect
    W = max(2, int(round(w * src_w / 2)) * 2)
    H = max(2, int(round(h * src_h / 2)) * 2)
    X = min(max(0, int(round(x * src_w))), src_w - W)
    Y = min(max(0, int(round(y * src_h))), src_h - H)
    return W, H, X, Y


def filter_graph(layout: dict, src_w: int, src_h: int, ass_name: str | None) -> str:
    mode = layout.get("mode", "fit")
    if mode == "split":
        split = float(layout.get("split", 0.4))
        top_h = int(round(OUT_H * split / 2)) * 2
        bot_h = OUT_H - top_h
        cw, ch, cx, cy = _px(layout["cam"], src_w, src_h)
        gw, gh, gx, gy = _px(layout["game"], src_w, src_h)
        graph = (
            f"[0:v]split=2[a][b];"
            f"[a]crop={cw}:{ch}:{cx}:{cy},scale={OUT_W}:{top_h}:force_original_aspect_ratio=increase,"
            f"crop={OUT_W}:{top_h},setsar=1[top];"
            f"[b]crop={gw}:{gh}:{gx}:{gy},scale={OUT_W}:{bot_h}:force_original_aspect_ratio=increase,"
            f"crop={OUT_W}:{bot_h},setsar=1[bot];"
            f"[top][bot]vstack=inputs=2[v0]"
        )
    elif mode == "fill":
        gw, gh, gx, gy = _px(layout["game"], src_w, src_h)
        graph = (
            f"[0:v]crop={gw}:{gh}:{gx}:{gy},scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,"
            f"crop={OUT_W}:{OUT_H},setsar=1[v0]"
        )
    else:  # fit: whole frame on a blurred, zoomed copy of itself
        rect = layout.get("game") or [0, 0, 1, 1]
        gw, gh, gx, gy = _px(rect, src_w, src_h)
        graph = (
            f"[0:v]crop={gw}:{gh}:{gx}:{gy},split=2[a][b];"
            f"[a]scale={OUT_W // 4}:{OUT_H // 4}:force_original_aspect_ratio=increase,crop={OUT_W // 4}:{OUT_H // 4},"
            f"boxblur=10:2,scale={OUT_W}:{OUT_H},eq=brightness=-0.08,setsar=1[bg];"
            f"[b]scale={OUT_W}:-2,setsar=1[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v0]"
        )
    if ass_name:
        graph += f";[v0]ass={ass_name}:shaping=complex[v]"
    else:
        graph += ";[v0]null[v]"
    return graph


def caption_y(layout: dict) -> float:
    if layout.get("mode") == "split":
        return float(layout.get("split", 0.4)) + 0.02
    return 0.70


def render_clip(source: Path, info: dict, start: float, end: float, layout: dict, out_dir: Path, name: str,
                words: list[dict] | None = None, style: str = "bold", hook: str | None = None,
                loudnorm: bool = True, crf: int = 20, preset: str = "veryfast") -> dict:
    """Render one clip. Returns paths of the MP4, its SRT and a thumbnail."""
    out_dir.mkdir(parents=True, exist_ok=True)
    duration = end - start
    clip_words = captions.words_in_range(words or [], start, end)

    ass_name = None
    use_subs = (style != "none" and clip_words) or hook
    if use_subs and ffmpeg.has_libass():
        ass_name = f"{name}.ass"
        captions.write_ass(out_dir / ass_name, clip_words, style=style, y=caption_y(layout), hook=hook,
                           duration=duration)

    mp4 = out_dir / f"{name}.mp4"
    graph = filter_graph(layout, info["width"], info["height"], ass_name)
    args = ["-ss", f"{start:.3f}", "-i", str(source), "-t", f"{duration:.3f}",
            "-filter_complex", graph, "-map", "[v]"]
    if info.get("has_audio"):
        args += ["-map", "0:a:0?"]
        if loudnorm:
            args += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"]
        args += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    args += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
             "-r", str(min(60, round(info.get("fps") or 30))), "-movflags", "+faststart", mp4.name]
    # Run inside out_dir so the ASS file is referenced without any path escaping.
    ffmpeg.run(args, cwd=out_dir)

    srt = out_dir / f"{name}.srt"
    srt.write_text(captions.to_srt(clip_words), encoding="utf-8")
    thumb = out_dir / f"{name}.jpg"
    try:
        ffmpeg.run(["-ss", f"{min(1.0, duration / 2):.2f}", "-i", mp4.name, "-frames:v", "1", "-vf", "scale=360:-2",
                    "-q:v", "4", thumb.name], cwd=out_dir)
    except ffmpeg.FFmpegError:
        thumb = None
    return {"mp4": mp4.name, "srt": srt.name, "thumb": thumb.name if thumb else None,
            "captions_burned": bool(ass_name), "duration": round(duration, 2)}
