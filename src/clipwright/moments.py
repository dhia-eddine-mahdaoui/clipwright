"""Find the moments worth clipping.

Clipwright reads what is said (Whisper transcript) and listens to the audio
(loudness, sudden spikes, laughter, fast talking). It proposes passages that
start and end on sentence boundaries, so each clip stands on its own, and it
explains why each moment was picked.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field

import numpy as np

HOP = 0.1  # seconds per loudness frame

# Reaction words and phrases across a few languages. Weight = how strongly it signals a moment.
LEXICON: dict[str, float] = {
    # English
    "oh my god": 2.0, "omg": 1.5, "no way": 2.0, "let's go": 2.0, "lets go": 2.0, "what the": 1.6,
    "wtf": 1.6, "holy": 1.4, "insane": 1.5, "crazy": 1.3, "unbelievable": 1.5, "wow": 1.2, "bro": 0.6,
    "dude": 0.6, "wait": 0.8, "run": 0.7, "help": 0.8, "dead": 0.9, "died": 0.9, "kill": 0.6,
    "clutch": 1.5, "yes": 0.5, "no no": 1.5, "what": 0.4, "why": 0.5, "how": 0.4, "funny": 1.0,
    "hilarious": 1.3, "scared": 1.0, "oh no": 1.6, "chat": 0.5, "look at": 0.6, "did you see": 1.3,
    "haha": 1.8, "hahaha": 2.0, "lol": 1.4, "lmao": 1.6, "laugh": 1.6, "screams": 1.6, "police": 0.7,
    "cops": 0.7, "chase": 0.9, "crash": 1.0, "boom": 1.0, "fire": 0.5, "money": 0.5,
    # French
    "putain": 1.6, "c'est quoi": 1.2, "trop": 0.6, "incroyable": 1.5, "mdr": 1.6, "ptdr": 1.8,
    "oh là là": 1.4, "non non": 1.4, "attends": 0.8, "vas-y": 1.0, "allez": 0.8, "dingue": 1.4,
    # Spanish / Portuguese
    "dios mío": 1.6, "no puede ser": 1.8, "vamos": 1.2, "qué": 0.4, "increíble": 1.5, "jajaja": 1.8,
    "kkkk": 1.6, "nossa": 1.2, "caramba": 1.2,
    # German / Turkish / Arabic (latin)
    "alter": 0.8, "krass": 1.4, "was zum": 1.4, "hadi": 1.0, "yok artık": 1.8, "vay": 1.2,
    "wallah": 1.0, "yalla": 1.0,
}
_LEX = sorted(LEXICON.items(), key=lambda kv: -len(kv[0]))
_LAUGH = re.compile(r"\b(ha){2,}\b|\[?\(?(laugh|laughs|laughter|rires?)\)?\]?|\b(lol|lmao|mdr|ptdr|jaja\w*|kkk+)\b", re.I)


@dataclass
class Moment:
    id: str
    start: float
    end: float
    score: float
    title: str
    text: str
    reasons: list[str] = field(default_factory=list)
    selected: bool = True

    @property
    def duration(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict:
        d = asdict(self)
        d["duration"] = round(self.duration, 2)
        return d


# --------------------------------------------------------------------------- audio

def loudness_curve(samples: np.ndarray, sr: int = 16000) -> np.ndarray:
    """Loudness in dB every HOP seconds."""
    hop = int(sr * HOP)
    n = len(samples) // hop
    if n == 0:
        return np.zeros(1, dtype=np.float32)
    frames = samples[: n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-10)
    return (20 * np.log10(rms)).astype(np.float32)


def excitement_curve(db: np.ndarray) -> np.ndarray:
    """How much louder than usual each moment is (robust z-score, smoothed over ~1 s)."""
    active = db[db > -55]
    if active.size < 10:
        active = db
    med = float(np.median(active))
    spread = float(np.percentile(active, 90) - np.percentile(active, 50)) or 3.0
    z = (db - med) / spread
    k = 10
    kernel = np.ones(k) / k
    return np.convolve(z, kernel, mode="same").astype(np.float32)


def _slice(curve: np.ndarray, s: float, e: float) -> np.ndarray:
    a, b = int(s / HOP), max(int(e / HOP), int(s / HOP) + 1)
    return curve[a:b] if a < len(curve) else curve[-1:]


# --------------------------------------------------------------------------- text

def reaction_hits(text: str) -> tuple[float, list[str]]:
    t = " " + text.lower() + " "
    score, found = 0.0, []
    for phrase, weight in _LEX:
        pattern = r"(?<![\w'])" + re.escape(phrase) + r"(?![\w'])"
        n = len(re.findall(pattern, t))
        if n:
            score += weight * min(n, 3)
            found.append(phrase)
            t = re.sub(pattern, " ", t)
    laughs = len(_LAUGH.findall(text))
    if laughs:
        score += 1.5 * min(laughs, 3)
        found.append("laughter")
    score += 0.4 * min(text.count("!"), 5)
    return score, found


def _fmt(t: float) -> str:
    t = max(t, 0)
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def make_title(text: str, limit: int = 70) -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 3]
    if not sentences:
        return "Untitled moment"
    best = max(sentences[:8], key=lambda s: (reaction_hits(s)[0], -abs(len(s) - 45)))
    best = best.strip(" .,")
    if len(best) > limit:
        best = best[: limit - 1].rsplit(" ", 1)[0] + "…"
    return best[0].upper() + best[1:]


# --------------------------------------------------------------------------- scoring

def _score_window(s: float, e: float, segs: list[dict], exc: np.ndarray, target: float) -> tuple[float, list[str], str]:
    window = _slice(exc, s, e)
    text = " ".join(seg["text"] for seg in segs).strip()
    words = sum(len(seg.get("words") or seg["text"].split()) for seg in segs)
    dur = max(e - s, 1e-3)
    reasons: list[str] = []

    top = np.sort(window)[-max(1, len(window) // 5):]
    energy = float(np.mean(top))
    peak = float(np.max(window))
    peak_at = s + float(np.argmax(window)) * HOP

    react, found = 0.0, []
    for seg in segs:
        if "_react" not in seg:
            seg["_react"] = reaction_hits(seg["text"])
        r, f = seg["_react"]
        react += r
        found += [x for x in f if x not in found]
    react_rate = react / (dur / 10.0)

    wps = words / dur
    density = 1.0 - min(abs(wps - 2.8) / 2.8, 1.0)

    gaps = [b["start"] - a["end"] for a, b in zip(segs, segs[1:])]
    dead_air = sum(g for g in gaps if g > 2.0)

    hook_win = _slice(exc, s, min(s + 3.0, e))
    hook = float(np.mean(hook_win))
    first = segs[0]["text"].strip()
    if first.endswith(("?", "!")):
        hook += 0.6
    last = segs[-1]["text"].strip()
    ending = 0.5 if last.endswith(("!", "?", ".")) else 0.0

    length_fit = math.exp(-((dur - target) / (target * 0.6)) ** 2)

    score = (
        1.6 * energy
        + 0.8 * min(peak, 4.0)
        + 1.2 * min(react_rate, 4.0)
        + 1.0 * density
        + 0.8 * min(hook, 3.0)
        + ending
        + 1.2 * length_fit
        - 0.35 * dead_air
    )

    if peak > 1.8:
        reasons.append(f"Loud reaction at {_fmt(peak_at)}")
    elif energy > 0.8:
        reasons.append("High energy throughout")
    if "laughter" in found:
        reasons.append("Laughter")
    named = [f for f in found if f != "laughter"][:3]
    if named:
        reasons.append("Says “" + "”, “".join(named) + "”")
    if hook > 1.0:
        reasons.append("Strong opening")
    if wps > 3.2:
        reasons.append("Fast, excited talking")
    if dead_air > 4:
        reasons.append(f"{dead_air:.0f}s of silence")
    return score, reasons, text


def find_moments(transcript: dict, samples: np.ndarray, count: int = 6, min_len: float = 15.0,
                 max_len: float = 60.0, target_len: float = 32.0, sr: int = 16000) -> list[Moment]:
    db = loudness_curve(samples, sr)
    exc = excitement_curve(db)
    total = len(db) * HOP
    segs = [dict(s) for s in transcript.get("segments", []) if s.get("text", "").strip()]
    spoken = sum(len(s.get("words") or []) for s in segs)

    candidates: list[tuple[float, float, float, list[str], str]] = []
    if spoken >= 20:
        for i in range(len(segs)):
            for j in range(i, len(segs)):
                s, e = segs[i]["start"], segs[j]["end"]
                dur = e - s
                if dur > max_len:
                    break
                if dur < min_len:
                    continue
                s0 = max(0.0, s - 0.15)
                e0 = min(total, e + 0.35)
                score, reasons, text = _score_window(s0, e0, segs[i : j + 1], exc, target_len)
                candidates.append((score, s0, e0, reasons, text))
    else:
        # Little or no speech: work from the audio alone.
        step = 2.0
        t = 0.0
        while t + min_len <= total:
            e = min(t + target_len, total)
            fake = [{"start": t, "end": e, "text": "", "words": []}]
            score, reasons, _ = _score_window(t, e, fake, exc, target_len)
            candidates.append((score, t, e, reasons or ["Loud audio"], ""))
            t += step

    if not candidates and total > 1:
        e = min(total, max_len)
        candidates.append((0.0, 0.0, e, ["Whole video"], " ".join(s["text"] for s in segs)))

    candidates.sort(key=lambda c: -c[0])
    picked: list[tuple[float, float, float, list[str], str]] = []
    for cand in candidates:
        _, s, e, _, _ = cand
        if all(e <= p[1] - 1.0 or s >= p[2] + 1.0 for p in picked):
            picked.append(cand)
        if len(picked) >= count:
            break

    # Turn raw scores into 0–100 relative to everything that was considered.
    raw = np.array([c[0] for c in candidates]) if candidates else np.array([0.0])
    moments = []
    for n, (score, s, e, reasons, text) in enumerate(picked):
        pct = float((raw < score).mean() * 100) if len(raw) > 1 else 100.0
        moments.append(
            Moment(
                id=f"m{n + 1}",
                start=round(s, 2),
                end=round(e, 2),
                score=round(min(99.0, 40 + pct * 0.59), 1),
                title=make_title(text) if text else f"Moment at {_fmt(s)}",
                text=text,
                reasons=reasons or ["Steady talking"],
            )
        )
    moments.sort(key=lambda m: -m.score)
    for n, m in enumerate(moments):
        m.id = f"m{n + 1}"
    return moments


def social_caption(moment_title: str, uploader: str | None, tags: list[str] | None = None) -> str:
    """Ready-to-paste caption for TikTok / Shorts / Reels, crediting the creator."""
    tags = tags or ["shorts", "clips", "gaming", "fyp"]
    lines = [moment_title]
    if uploader:
        lines.append(f"🎥 {uploader}")
    lines.append(" ".join("#" + re.sub(r"\W+", "", t) for t in tags if t))
    return "\n\n".join(lines)
