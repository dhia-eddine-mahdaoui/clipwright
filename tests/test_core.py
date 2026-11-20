import numpy as np
import pytest

from clipwright import captions, facecam, moments, source


def _transcript(n=40, quiet_text="so we keep driving around the city", loud_at=(20, 21, 22)):
    segs = []
    t = 0.0
    for i in range(n):
        text = "Oh my god no way, let's go! hahaha" if i in loud_at else quiet_text
        words = []
        wt = t
        for w in text.split():
            words.append({"w": w, "s": round(wt, 2), "e": round(wt + 0.3, 2), "p": 0.9})
            wt += 0.35
        segs.append({"start": t, "end": wt, "text": text, "words": words})
        t = wt + 0.4
    return {"language": "en", "segments": segs}


def _samples(transcript, loud_at=(20, 21, 22), sr=16000):
    total = transcript["segments"][-1]["end"] + 2
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.02, int(total * sr)).astype(np.float32)
    for i in loud_at:
        s = transcript["segments"][i]
        a, b = int(s["start"] * sr), int(s["end"] * sr)
        x[a:b] = rng.normal(0, 0.3, b - a)
    return x


def test_finds_the_loud_reaction():
    tr = _transcript()
    found = moments.find_moments(tr, _samples(tr), count=3, min_len=8, max_len=30, target_len=15)
    assert found, "expected moments"
    best = found[0]
    loud = tr["segments"][21]
    assert best.start <= loud["start"] and best.end >= loud["end"]
    assert any("Loud" in r or "Laughter" in r or "Says" in r for r in best.reasons)
    # no overlaps
    spans = sorted((m.start, m.end) for m in found)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    assert all(8 <= m.duration <= 31 for m in found)


def test_audio_only_fallback():
    sr = 16000
    x = np.random.default_rng(1).normal(0, 0.01, sr * 120).astype(np.float32)
    x[sr * 70: sr * 75] = 0.5
    found = moments.find_moments({"segments": []}, x, count=2, min_len=10, max_len=30, target_len=20)
    assert found
    assert found[0].start <= 72 <= found[0].end


def test_reaction_lexicon():
    score, found = moments.reaction_hits("OH MY GOD no way!! hahaha")
    assert score > 4
    assert "oh my god" in found and "laughter" in found


def test_captions_ass():
    words = [{"w": "This", "s": 0.0, "e": 0.3}, {"w": "is", "s": 0.3, "e": 0.5}, {"w": "insane!", "s": 0.5, "e": 1.0},
             {"w": "Go", "s": 1.6, "e": 1.9}]
    ass = captions.build_ass(words, style="bold", hook="Watch this")
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert ass.count("Dialogue: 0") == 4
    assert "INSANE!" in ass and "Watch this" in ass
    chunks = captions.chunk_words(words)
    assert [len(c) for c in chunks] == [3, 1]
    srt = captions.to_srt(words)
    assert "00:00:00,000 --> 00:00:01,000" in srt


def test_words_in_range_retimes():
    words = [{"w": "a", "s": 9.0, "e": 9.5}, {"w": "b", "s": 10.2, "e": 10.6}, {"w": "c", "s": 20.0, "e": 21.0}]
    out = captions.words_in_range(words, 10.0, 15.0)
    assert out == [{"w": "b", "s": pytest.approx(0.2), "e": pytest.approx(0.6)}]


def test_parse_time():
    assert source.parse_time("1:30") == 90
    assert source.parse_time("01:00:05") == 3605
    assert source.parse_time(None) is None
    assert source.is_url("https://youtu.be/x") and not source.is_url("C:/video.mp4")


def test_default_layouts():
    det = {"kind": "facecam", "cam": [0.0, 0.0, 0.25, 0.25], "face": [0.08, 0.06, 0.06, 0.1]}
    lay = facecam.default_layout(det, 1920, 1080)
    assert lay["mode"] == "split"
    cam, game = lay["cam"], lay["game"]
    # aspect ratios match the output panels
    assert abs((cam[2] * 1920) / (cam[3] * 1080) - 1080 / (1920 * 0.4)) < 0.02
    assert abs((game[2] * 1920) / (game[3] * 1080) - 1080 / (1920 * 0.6)) < 0.02
    assert facecam.default_layout({"kind": "none"}, 1920, 1080)["mode"] == "fit"
    fill = facecam.default_layout({"kind": "fullcam", "face": [0.6, 0.2, 0.2, 0.3]}, 1920, 1080)
    assert fill["mode"] == "fill" and fill["game"][0] > 0.3


def test_drop_whisper_loops():
    from clipwright.transcribe import _drop_loops

    words = [{"w": t} for t in "wow HIP HIP HIP HIP HIP no way no way no way no way ok".split()]
    assert " ".join(w["w"] for w in _drop_loops(words)) == "wow HIP HIP no way no way ok"
