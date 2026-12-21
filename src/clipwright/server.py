"""Local web app: the studio UI and its JSON API. Listens on 127.0.0.1 only."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, captions, ffmpeg, moments, project, source, transcribe
from .config import DEFAULTS, data_dir

WEB = Path(__file__).parent / "web"
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}

from contextlib import asynccontextmanager


@asynccontextmanager
async def _lifespan(_app):
    project.recover_interrupted()
    yield


app = FastAPI(title="Clipwright", version=__version__, docs_url="/api/docs", redoc_url=None, lifespan=_lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    # Refuse DNS-rebinding and cross-site requests: only our own origin may talk to the API.
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    if host not in ALLOWED_HOSTS:
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)
    origin = request.headers.get("origin")
    if origin and request.method not in ("GET", "HEAD"):
        o_host = origin.split("://", 1)[-1].rsplit(":", 1)[0]
        if o_host not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
    return await call_next(request)


def _project(pid: str) -> project.Project:
    try:
        return project.get(pid)
    except KeyError:
        raise HTTPException(404, "Project not found")


# ---------------------------------------------------------------------- system

@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/system")
def system():
    return {
        "version": __version__,
        "ffmpeg": ffmpeg.version_line(),
        "libass": ffmpeg.has_libass(),
        "data_dir": str(data_dir()),
        "models": transcribe.MODELS,
        "caption_styles": {k: v["label"] for k, v in captions.STYLES.items()},
        "defaults": DEFAULTS,
    }


class LinkIn(BaseModel):
    url: str


@app.post("/api/check-link")
def check_link(body: LinkIn):
    if not source.is_url(body.url):
        raise HTTPException(400, "Paste a full link that starts with https://")
    try:
        return source.check_link(body.url)
    except Exception as exc:
        raise HTTPException(400, f"This link can't be read: {str(exc).splitlines()[0][:300]}")


# ---------------------------------------------------------------------- projects

class NewProject(BaseModel):
    url: str
    count: int | None = None
    min_len: float | None = None
    max_len: float | None = None
    model: str | None = None
    language: str | None = None
    layout: str | None = None
    caption_style: str | None = None
    start: str | None = None
    end: str | None = None


def _opts(body: dict) -> dict:
    opts = {k: body.get(k) for k in ("count", "min_len", "max_len", "model", "language", "layout", "caption_style")}
    opts["from"] = body.get("start") or None
    opts["to"] = body.get("end") or None
    if opts.get("model") and opts["model"] not in transcribe.MODELS:
        raise HTTPException(400, "Unknown speech model")
    return opts


@app.get("/api/projects")
def list_projects():
    return project.list_projects()


@app.post("/api/projects")
def create_project(body: NewProject):
    if not source.is_url(body.url):
        raise HTTPException(400, "Paste a full link that starts with https://")
    p = project.Project.create(body.url.strip(), _opts(body.model_dump()))
    project.submit(p.analyze)
    return p.load()


@app.post("/api/projects/upload")
async def upload_project(file: UploadFile = File(...), options: str = Form("{}")):
    import json

    opts = _opts(json.loads(options or "{}"))
    suffix = Path(file.filename or "video.mp4").suffix.lower() or ".mp4"
    if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv", ".ts"}:
        raise HTTPException(400, "Unsupported file type")
    tmp = Path(tempfile.mkdtemp(prefix="clipwright-")) / f"upload{suffix}"
    with tmp.open("wb") as fh:
        shutil.copyfileobj(file.file, fh, length=1024 * 1024)
    p = project.Project.create(str(tmp), opts)
    p.update(title=Path(file.filename or "Upload").stem)

    def run():
        try:
            p.analyze()
        finally:
            shutil.rmtree(tmp.parent, ignore_errors=True)

    project.submit(run)
    return p.load()


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return _project(pid).load()


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    p = _project(pid)
    if p.load().get("status") in ("running", "rendering"):
        raise HTTPException(409, "Wait for the current job to finish.")
    p.delete()
    return {"ok": True}


@app.post("/api/projects/{pid}/retry")
def retry(pid: str):
    p = _project(pid)
    p.update(status="queued", stage="queued", progress=0.0, message="Waiting to start…", error=None)
    project.submit(p.analyze)
    return p.load()


@app.get("/api/projects/{pid}/media")
def media(pid: str):
    p = _project(pid)
    path = p.source_path
    if not path or not path.exists():
        raise HTTPException(404, "No video yet")
    kinds = {".webm": "video/webm", ".mkv": "video/x-matroska", ".mov": "video/quicktime"}
    return FileResponse(path, media_type=kinds.get(path.suffix.lower(), "video/mp4"))


@app.get("/api/projects/{pid}/frame")
def frame(pid: str, t: float = 0.0):
    p = _project(pid)
    path = p.source_path
    if not path or not path.exists():
        raise HTTPException(404, "No video yet")
    frames = p.dir / "frames"
    frames.mkdir(exist_ok=True)
    out = frames / f"{int(t * 10)}.jpg"
    if not out.exists():
        ffmpeg.grab_frame(path, t, out)
    return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/projects/{pid}/transcript")
def transcript(pid: str):
    return _project(pid).transcript()


class MomentsIn(BaseModel):
    moments: list[dict]


@app.put("/api/projects/{pid}/moments")
def put_moments(pid: str, body: MomentsIn):
    p = _project(pid)
    data = p.load()
    dur = (data.get("info") or {}).get("duration") or 1e9
    clean = []
    for n, m in enumerate(body.moments):
        s, e = float(m["start"]), float(m["end"])
        s, e = max(0.0, min(s, dur)), max(0.0, min(e, dur))
        if e - s < 1.0:
            raise HTTPException(400, f"Moment {n + 1} is shorter than one second.")
        clean.append({
            "id": str(m.get("id") or f"u{n + 1}")[:16], "start": round(s, 2), "end": round(e, 2),
            "duration": round(e - s, 2), "score": m.get("score"), "title": str(m.get("title") or "")[:200],
            "text": m.get("text") or "", "reasons": m.get("reasons") or ["Picked by you"],
            "selected": bool(m.get("selected", True)), "caption": str(m.get("caption") or "")[:2200],
            "hook": str(m.get("hook") or "")[:120], "layout": m.get("layout"), "scene": m.get("scene"),
        })
    return p.update(moments=clean)


class RefindIn(BaseModel):
    count: int = 6
    min_len: float = 15
    max_len: float = 60


@app.post("/api/projects/{pid}/refind")
def refind(pid: str, body: RefindIn):
    p = _project(pid)
    data = p.load()
    wav = p.dir / "audio.wav"
    if not wav.exists():
        raise HTTPException(409, "Analyze the video first.")
    samples = ffmpeg.read_wav(wav)
    target = max(body.min_len, min(body.max_len, (body.min_len + body.max_len) / 2))
    found = moments.find_moments(p.transcript(), samples, count=body.count, min_len=body.min_len,
                                 max_len=body.max_len, target_len=target)
    items = [m.to_dict() | {"caption": moments.social_caption(m.title, data.get("uploader")), "hook": ""}
             for m in found]
    opts = {**data["options"], "count": body.count, "min_len": body.min_len, "max_len": body.max_len}
    return p.update(moments=items, options=opts)


class LayoutIn(BaseModel):
    layout: dict


@app.put("/api/projects/{pid}/layout")
def put_layout(pid: str, body: LayoutIn):
    p = _project(pid)
    lay = body.layout
    if lay.get("mode") not in ("split", "fill", "fit"):
        raise HTTPException(400, "Unknown layout mode")
    for key in ("cam", "game"):
        r = lay.get(key)
        if r is not None and (len(r) != 4 or not all(0 <= float(v) <= 1 for v in r)):
            raise HTTPException(400, f"Bad {key} rectangle")
    if lay["mode"] == "split" and not (lay.get("cam") and lay.get("game")):
        raise HTTPException(400, "Split layout needs a camera and a game area")
    return p.update(layout=lay)


class RenderIn(BaseModel):
    ids: list[str] | None = None
    style: str | None = None


@app.post("/api/projects/{pid}/render")
def render_clips(pid: str, body: RenderIn):
    p = _project(pid)
    data = p.load()
    if data.get("status") in ("running", "rendering"):
        raise HTTPException(409, "A job is already running for this project.")
    if body.style and body.style not in captions.STYLES:
        raise HTTPException(400, "Unknown caption style")
    p.update(status="rendering", stage="render", progress=0.0, message="Queued for rendering…")
    project.submit(p.render, body.ids, body.style)
    return p.load()


@app.get("/api/projects/{pid}/clips/{name}")
def clip_file(pid: str, name: str, download: bool = False):
    p = _project(pid)
    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(400, "Bad name")
    path = p.dir / "clips" / name
    if not path.exists():
        raise HTTPException(404, "Not rendered yet")
    types = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".srt": "text/plain", ".txt": "text/plain"}
    headers = {}
    if download:
        title = "".join(c for c in (p.load().get("title") or "clip") if c.isalnum() or c in " -_")[:50].strip()
        headers["Content-Disposition"] = f'attachment; filename="{title or "clip"} - {name}"'
    return FileResponse(path, media_type=types.get(path.suffix, "application/octet-stream"), headers=headers)


@app.get("/api/projects/{pid}/folder")
def open_folder(pid: str):
    """Open the clips folder in the system file browser."""
    import os
    import subprocess
    import sys

    folder = _project(pid).dir / "clips"
    folder.mkdir(exist_ok=True)
    if sys.platform == "win32":
        os.startfile(folder)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])
    return {"ok": True, "path": str(folder)}


# ---------------------------------------------------------------------- UI

@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=WEB), name="static")


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    import threading
    import webbrowser

    import uvicorn

    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}/"
    try:  # already running (e.g. launched twice from the Start Menu / app launcher): just show it
        import json
        import urllib.request

        with urllib.request.urlopen(url + "api/health", timeout=1) as r:
            if json.load(r).get("ok"):
                print(f"Clipwright is already running at {url}")
                if open_browser:
                    webbrowser.open(url)
                return
    except Exception:
        pass
    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Clipwright {__version__} is running at {url}  (Ctrl+C to stop)")
    uvicorn.run(app, host=host, port=port, log_level="warning")
