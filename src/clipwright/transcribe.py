"""Speech to text with word timings, using faster-whisper (runs locally, no API key)."""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Callable

from .config import data_dir

Progress = Callable[[float, str], None]

MODELS = ["tiny", "base", "small", "medium", "large-v3"]


def _device() -> tuple[str, str]:
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0 and "float16" in ctranslate2.get_supported_compute_types("cuda"):
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


_gpu_broken = False


@functools.lru_cache(maxsize=2)
def _model(name: str, device: str, compute: str):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device=device, compute_type=compute, download_root=str(data_dir() / "models"))


def transcribe(wav, model: str = "base", language: str | None = None,
               progress: Progress | None = None) -> dict:
    """Returns {"language", "segments": [{"start","end","text","words":[{"w","s","e","p"}]}]}."""
    global _gpu_broken
    # Hand Whisper the decoded samples so it never has to decode files itself (avoids PyAV version issues).
    from .ffmpeg import read_wav

    audio = read_wav(wav) if not hasattr(wav, "dtype") else wav
    device, compute = ("cpu", "int8") if _gpu_broken else _device()
    try:
        return _run(_model(model, device, compute), audio, language, progress)
    except Exception:
        if device == "cpu":
            raise
        # CUDA libraries missing, or the GPU is too small: use the CPU from now on.
        _gpu_broken = True
        return _run(_model(model, "cpu", "int8"), audio, language, progress)


def _run(whisper, audio, language, progress) -> dict:
    segments, info = whisper.transcribe(
        audio,
        language=language or None,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        beam_size=1,
        condition_on_previous_text=False,
        # Few fallback passes: mixed-language streams otherwise re-decode the same audio many times.
        temperature=[0.0, 0.4],
        repetition_penalty=1.15,
    )
    total = info.duration or 1.0
    out = []
    for seg in segments:
        words = _drop_loops([
            {"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 3)}
            for w in (seg.words or []) if w.word.strip()
        ])
        text = " ".join(w["w"] for w in words) if words else seg.text.strip()
        out.append({"start": round(seg.start, 3), "end": round(seg.end, 3), "text": text, "words": words})
        if progress:
            progress(min(seg.end / total, 1.0), f"Transcribing… {int(seg.end // 60)}:{int(seg.end % 60):02d}")
    return {"language": info.language, "segments": out}


def _drop_loops(words: list[dict], keep: int = 2) -> list[dict]:
    """Whisper sometimes repeats a word or short phrase over and over; keep at most `keep` repeats."""
    out: list[dict] = []
    for w in words:
        out.append(w)
        for n in (1, 2, 3):  # repeated phrases of 1 to 3 words
            if len(out) >= n * (keep + 1):
                tail = [x["w"].lower().strip(".,!?") for x in out[-n * (keep + 1):]]
                chunks = [tuple(tail[i:i + n]) for i in range(0, len(tail), n)]
                if len(set(chunks)) == 1:
                    del out[-n:]
                    break
    return out


def all_words(transcript: dict) -> list[dict]:
    return [w for seg in transcript.get("segments", []) for w in seg.get("words", [])]
