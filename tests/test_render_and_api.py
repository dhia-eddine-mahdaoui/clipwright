"""End to end: make a test video with ffmpeg, render clips in every layout, and drive the HTTP API."""

import json

import pytest

from clipwright import ffmpeg, render


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    out = d / "test.mp4"
    ffmpeg.run([
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=12",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out),
    ])
    return out


def test_import_range_from_webm(tmp_path):
    """A time range cut from a WebM keeps its VP8/Vorbis streams, which MP4 cannot hold."""
    from clipwright import source

    webm = tmp_path / "talk.webm"
    ffmpeg.run([
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-c:v", "libvpx", "-b:v", "500k", "-c:a", "libvorbis", "-shortest", str(webm),
    ])
    out, meta = source.import_file(webm, tmp_path / "project", start=1.0, end=4.0)
    assert out.suffix == ".webm" and meta["offset"] == 1.0
    info = ffmpeg.probe(out)
    # Stream copy starts at the keyframe before the cut, so the piece can run a little long.
    assert info["has_audio"] and 2.9 < info["duration"] < 5.0


@pytest.mark.parametrize("mode", ["split", "fill", "fit"])
def test_render_layouts(video, tmp_path, mode):
    info = ffmpeg.probe(video)
    assert info["width"] == 1280 and info["has_audio"]
    layout = {"mode": mode, "split": 0.4, "cam": [0.0, 0.0, 0.3, 0.25], "game": [0.3, 0.0, 0.4, 1.0]}
    if mode == "fill":
        layout["game"] = [0.34, 0.0, 0.32, 1.0]
    if mode == "fit":
        layout["game"] = [0, 0, 1, 1]
    words = [{"w": "hello", "s": 2.2, "e": 2.6}, {"w": "world!", "s": 2.7, "e": 3.2}]
    res = render.render_clip(video, info, 2.0, 6.0, layout, tmp_path, f"clip-{mode}", words=words,
                             style="bold", hook="Hook text")
    out = ffmpeg.probe(tmp_path / res["mp4"])
    assert (out["width"], out["height"]) == (1080, 1920)
    assert 3.5 < out["duration"] < 4.5
    assert (tmp_path / res["srt"]).read_text(encoding="utf-8").count("-->") == 1


def test_api_flow(video, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPWRIGHT_HOME", str(tmp_path / "home"))
    from fastapi.testclient import TestClient

    from clipwright import project, server, transcribe

    # Skip the real speech model: pretend the video says a few words.
    monkeypatch.setattr(transcribe, "transcribe", lambda *a, **k: {"language": "en", "segments": [
        {"start": 1.0, "end": 5.0, "text": "Oh my god no way!", "words": [
            {"w": "Oh", "s": 1.0, "e": 1.3, "p": 1}, {"w": "my", "s": 1.3, "e": 1.5, "p": 1},
            {"w": "god", "s": 1.5, "e": 2.0, "p": 1}, {"w": "no", "s": 3.0, "e": 3.3, "p": 1},
            {"w": "way!", "s": 3.3, "e": 4.0, "p": 1}]},
        {"start": 6.0, "end": 10.0, "text": "That was crazy, let's go!", "words": [
            {"w": "That", "s": 6.0, "e": 6.4, "p": 1}, {"w": "was", "s": 6.4, "e": 6.8, "p": 1},
            {"w": "crazy,", "s": 6.8, "e": 7.4, "p": 1}, {"w": "let's", "s": 8.0, "e": 8.5, "p": 1},
            {"w": "go!", "s": 8.5, "e": 9.5, "p": 1}]},
    ]})

    c = TestClient(server.app, base_url="http://127.0.0.1")
    assert c.get("/api/health").json()["ok"]
    assert c.get("/api/system").status_code == 200
    # DNS rebinding guard
    assert TestClient(server.app, base_url="http://evil.example").get("/api/health").status_code == 403

    p = project.Project.create(str(video), {"count": 2, "min_len": 3, "max_len": 10, "target_len": 6})
    data = p.analyze()
    assert data["status"] == "ready", data.get("error")
    assert data["moments"] and data["layout"]

    got = c.get(f"/api/projects/{p.id}").json()
    assert got["id"] == p.id
    assert c.get(f"/api/projects/{p.id}/frame?t=2").headers["content-type"] == "image/jpeg"

    moments = got["moments"]
    moments[0]["hook"] = "Watch"
    r = c.put(f"/api/projects/{p.id}/moments", json={"moments": moments})
    assert r.status_code == 200
    r = c.put(f"/api/projects/{p.id}/layout", json={"layout": {"mode": "fit", "split": 0.4, "game": [0, 0, 1, 1]}})
    assert r.status_code == 200
    assert c.put(f"/api/projects/{p.id}/layout", json={"layout": {"mode": "bogus"}}).status_code == 400

    done = p.render([moments[0]["id"]], "clean")
    assert done["status"] == "ready", done.get("error")
    clip = done["clips"][moments[0]["id"]]
    r = c.get(f"/api/projects/{p.id}/clips/{clip['mp4']}?download=1")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert c.get(f"/api/projects/{p.id}/clips/..%2Fproject.json").status_code in (400, 404)
    assert any(x["id"] == p.id for x in c.get("/api/projects").json())
    assert c.delete(f"/api/projects/{p.id}").json()["ok"]

    # Uploads are saved under a temp name; the project must keep the original file name as its title.
    monkeypatch.setattr(project, "submit", lambda fn: fn())
    with open(video, "rb") as fh:
        up = c.post("/api/projects/upload", files={"file": ("My stream, part 2.mp4", fh, "video/mp4")},
                    data={"options": json.dumps({"count": 1, "min_len": 3, "max_len": 10})}).json()
    got = c.get(f"/api/projects/{up['id']}").json()
    assert got["status"] == "ready", got.get("error")
    assert got["title"] == "My stream, part 2"
