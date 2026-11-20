"""Word-by-word animated captions, written as an ASS subtitle file and burned in by ffmpeg."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from .config import OUT_H, OUT_W

_HEAVY = "Arial Black" if sys.platform == "win32" else ("Arial Black" if sys.platform == "darwin" else "DejaVu Sans")
_PLAIN = "Arial" if sys.platform in ("win32", "darwin") else "DejaVu Sans"
_IMPACT = "Impact" if sys.platform in ("win32", "darwin") else "DejaVu Sans"
# Fonts that cover Arabic, Hebrew, Devanagari… (the display fonts above only cover Latin).
_WIDE = {"win32": "Segoe UI", "darwin": "Geeza Pro"}.get(sys.platform, "Noto Sans")
_RTL_OR_COMPLEX = re.compile("[֐-ࣿऀ-෿יִ-﻾]")


def _c(hex_rgb: str, alpha: int = 0) -> str:
    """#RRGGBB -> ASS &HAABBGGRR."""
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


STYLES: dict[str, dict] = {
    "bold": {
        "label": "Bold", "font": _HEAVY, "size": 82, "color": "#FFFFFF", "highlight": "#FFD21F",
        "outline": "#000000", "outline_w": 7, "shadow": 2, "upper": True, "pop": 112, "words": 3,
    },
    "clean": {
        "label": "Clean", "font": _PLAIN, "size": 70, "color": "#FFFFFF", "highlight": "#3DF5A7",
        "outline": "#101010", "outline_w": 4, "shadow": 3, "upper": False, "pop": 100, "words": 4, "bold": True,
    },
    "neon": {
        "label": "Neon", "font": _IMPACT, "size": 90, "color": "#FFFFFF", "highlight": "#2EE6FF",
        "outline": "#C2185B", "outline_w": 6, "shadow": 0, "upper": True, "pop": 118, "words": 2,
    },
    "karaoke": {
        "label": "Karaoke", "font": _HEAVY, "size": 76, "color": "#9AA0A6", "highlight": "#FFFFFF",
        "outline": "#000000", "outline_w": 6, "shadow": 2, "upper": True, "pop": 100, "words": 4, "keep": True,
    },
    "none": {"label": "No captions"},
}


def _ts(t: float) -> str:
    t = max(t, 0.0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def chunk_words(words: list[dict], max_words: int = 3, max_chars: int = 20, max_gap: float = 0.6) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        text = w["w"]
        if cur:
            gap = w["s"] - cur[-1]["e"]
            chars = sum(len(x["w"]) + 1 for x in cur) + len(text)
            if len(cur) >= max_words or chars > max_chars or gap > max_gap or re.search(r"[.!?,;:]$", cur[-1]["w"]):
                chunks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def words_in_range(words: list[dict], start: float, end: float) -> list[dict]:
    """Words of the clip, re-timed to start at 0."""
    out = []
    for w in words:
        if w["e"] <= start or w["s"] >= end:
            continue
        out.append({"w": w["w"], "s": max(w["s"], start) - start, "e": min(w["e"], end) - start})
    return out


def build_ass(words: list[dict], style: str = "bold", y: float = 0.62, hook: str | None = None,
              duration: float | None = None) -> str:
    st = STYLES.get(style) or STYLES["bold"]
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {OUT_W}",
        f"PlayResY: {OUT_H}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
    ]
    if "font" in st:
        lines.append(
            f"Style: Cap,{st['font']},{st['size']},{_c(st['color'])},{_c(st['highlight'])},{_c(st['outline'])},"
            f"{_c('#000000', 120)},{-1 if st.get('bold', True) else 0},0,0,0,100,100,1,0,1,{st['outline_w']},"
            f"{st['shadow']},5,60,60,0,1"
        )
    lines.append(
        f"Style: Hook,{_HEAVY},60,{_c('#111111')},{_c('#111111')},{_c('#FFFFFF')},{_c('#FFFFFF')},-1,0,0,0,100,100,0,0,3,"
        f"18,0,8,80,80,150,1"
    )
    lines += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    if hook:
        end = min(3.2, duration or 3.2)
        lines.append(
            f"Dialogue: 1,{_ts(0)},{_ts(end)},Hook,,0,0,0,,{{\\fad(120,200)}}{_esc(hook)}"
        )

    if "font" not in st or not words:
        return "\n".join(lines) + "\n"

    px, py = OUT_W // 2, int(OUT_H * y)
    hi = _c(st["highlight"])
    base = _c(st["color"])
    pop = st.get("pop", 100)
    for chunk in chunk_words(words, max_words=st.get("words", 3)):
        complex_script = any(_RTL_OR_COMPLEX.search(w["w"]) for w in chunk)
        upper = st.get("upper") and not complex_script
        texts = [_esc(w["w"].upper() if upper else w["w"]) for w in chunk]
        # Letter spacing stops libass from joining Arabic letters, so drop it for these scripts.
        font = f"\\fn{_WIDE}\\fsp0" if complex_script else ""
        for i, w in enumerate(chunk):
            start = w["s"]
            end = chunk[i + 1]["s"] if i + 1 < len(chunk) else max(w["e"], w["s"] + 0.25)
            parts = []
            for k, t in enumerate(texts):
                if k == i:
                    grow = f"\\fscx{pop}\\fscy{pop}" if pop != 100 else ""
                    parts.append(f"{{\\c{hi}{grow}}}{t}{{\\c{base}\\fscx100\\fscy100}}")
                elif st.get("keep") and k < i:
                    parts.append(f"{{\\c{hi}}}{t}{{\\c{base}}}")
                else:
                    parts.append(t)
            intro = "\\fad(60,0)" if i == 0 else ""
            lines.append(
                f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{{\\an5\\pos({px},{py}){intro}{font}}}" + " ".join(parts)
            )
    return "\n".join(lines) + "\n"


def write_ass(path: Path, *args, **kwargs) -> Path:
    path.write_text(build_ass(*args, **kwargs), encoding="utf-8")
    return path


def to_srt(words: list[dict]) -> str:
    out = []
    for n, chunk in enumerate(chunk_words(words, max_words=6, max_chars=42), 1):
        def f(t):
            ms = int(round(t * 1000))
            h, ms = divmod(ms, 3600000)
            m, ms = divmod(ms, 60000)
            s, ms = divmod(ms, 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
        out.append(f"{n}\n{f(chunk[0]['s'])} --> {f(chunk[-1]['e'])}\n{' '.join(w['w'] for w in chunk)}\n")
    return "\n".join(out)
