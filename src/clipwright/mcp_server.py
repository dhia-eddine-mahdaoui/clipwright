"""MCP server (stdio): lets Claude Code, Codex, Gemini CLI, Cursor… make clips. No account, no API key.

    claude mcp add clipwright -- clipwright mcp
"""

from __future__ import annotations

import time

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from mcp.types import ToolAnnotations

from . import captions, moments as moments_mod, project, source

mcp = _Server("clipwright")


def _hints(read_only: bool, destructive: bool, idempotent: bool, open_world: bool) -> ToolAnnotations:
    return ToolAnnotations(readOnlyHint=read_only, destructiveHint=destructive,
                           idempotentHint=idempotent, openWorldHint=open_world)


LOCAL_READ = _hints(True, False, True, False)


def _summary(d: dict) -> dict:
    return {
        "project_id": d["id"], "status": d["status"], "stage": d["stage"], "progress": d["progress"],
        "message": d["message"], "title": d.get("title"), "uploader": d.get("uploader"),
        "duration": (d.get("info") or {}).get("duration"),
        "layout": d.get("layout"), "facecam": (d.get("detection") or {}).get("kind"),
        "moments": [{k: m.get(k) for k in ("id", "start", "end", "duration", "score", "title", "reasons", "selected",
                                           "hook")} for m in d.get("moments", [])],
        "clips": {k: {"file": str(project.projects_dir() / d["id"] / "clips" / v["mp4"]), "duration": v["duration"]}
                  for k, v in (d.get("clips") or {}).items()},
    }


@mcp.tool(annotations=_hints(True, False, True, True))
def check_link(url: str) -> dict:
    """Read a video link's title, channel and length without downloading it."""
    return source.check_link(url)


@mcp.tool(annotations=_hints(False, False, False, True))
def start_project(source_url_or_path: str, count: int = 5, min_len: float = 15, max_len: float = 60,
                  start: str | None = None, end: str | None = None, model: str = "base",
                  language: str | None = None, layout: str = "auto") -> dict:
    """Start analysing a video: download (YouTube, Twitch VOD/clip, Kick…) or import a local file, transcribe it,
    find the best moments and detect the facecam. Runs in the background; poll with get_project or wait_for_project.
    `start`/`end` limit the analysis to part of a long stream (e.g. "1:00:00"). Only clip creators who allow it."""
    opts = {"count": count, "min_len": min_len, "max_len": max_len,
            "target_len": max(min_len, min(max_len, (min_len + max_len) / 2)), "model": model,
            "language": language, "layout": layout, "from": start, "to": end}
    src = source_url_or_path if source.is_url(source_url_or_path) else str(__import__("pathlib").Path(source_url_or_path).resolve())
    p = project.Project.create(src, opts)
    project.submit(p.analyze)
    return _summary(p.load())


@mcp.tool(annotations=LOCAL_READ)
def get_project(project_id: str) -> dict:
    """Status, moments (with scores and reasons), layout and rendered clips of a project."""
    return _summary(project.get(project_id).load())


@mcp.tool(annotations=LOCAL_READ)
def wait_for_project(project_id: str, timeout_seconds: int = 600) -> dict:
    """Block until the project's current job finishes (or the timeout passes), then return it."""
    p = project.get(project_id)
    deadline = time.time() + max(1, min(timeout_seconds, 3600))
    while time.time() < deadline:
        d = p.load()
        if d["status"] in ("ready", "error"):
            return _summary(d)
        time.sleep(2)
    return _summary(p.load())


@mcp.tool(annotations=LOCAL_READ)
def list_projects() -> list[dict]:
    """All projects, newest first."""
    return project.list_projects()


@mcp.tool(annotations=_hints(False, False, True, False))
def edit_moment(project_id: str, moment_id: str, start: float | None = None, end: float | None = None,
                title: str | None = None, hook: str | None = None, selected: bool | None = None) -> dict:
    """Change a moment's start/end (seconds), title, on-screen hook text (shown for the first 3 s) or whether it is
    exported."""
    p = project.get(project_id)
    d = p.load()
    for m in d["moments"]:
        if m["id"] == moment_id:
            if start is not None:
                m["start"] = round(float(start), 2)
            if end is not None:
                m["end"] = round(float(end), 2)
            if m["end"] - m["start"] < 1:
                raise ValueError("A moment must be at least one second long.")
            m["duration"] = round(m["end"] - m["start"], 2)
            if title is not None:
                m["title"] = title
                m["caption"] = moments_mod.social_caption(title, d.get("uploader"))
            if hook is not None:
                m["hook"] = hook
            if selected is not None:
                m["selected"] = selected
            return _summary(p.update(moments=d["moments"]))
    raise ValueError(f"No moment {moment_id}")


@mcp.tool(annotations=_hints(False, False, False, False))
def add_moment(project_id: str, start: float, end: float, title: str = "My moment") -> dict:
    """Add a moment by hand, for example for gameplay without talking."""
    p = project.get(project_id)
    d = p.load()
    mid = f"u{len(d['moments']) + 1}"
    d["moments"].append({"id": mid, "start": start, "end": end, "duration": round(end - start, 2), "score": None,
                         "title": title, "text": "", "reasons": ["Picked by you"], "selected": True,
                         "caption": moments_mod.social_caption(title, d.get("uploader")), "hook": ""})
    return _summary(p.update(moments=d["moments"]))


@mcp.tool(annotations=_hints(False, False, True, False))
def set_layout(project_id: str, mode: str, cam: list[float] | None = None, game: list[float] | None = None,
               split: float = 0.4) -> dict:
    """Set the vertical layout. mode: "split" (facecam on top, game below), "fill" (crop to fill), "fit" (whole
    frame on a blurred background). cam/game are [x, y, width, height] as fractions (0–1) of the source frame."""
    p = project.get(project_id)
    d = p.load()
    lay = dict(d.get("layout") or {})
    lay["mode"] = mode
    lay["split"] = split
    if cam is not None:
        lay["cam"] = cam
    if game is not None:
        lay["game"] = game
    if mode == "split" and not (lay.get("cam") and lay.get("game")):
        raise ValueError("Split needs both cam and game rectangles.")
    return _summary(p.update(layout=lay))


@mcp.tool(annotations=_hints(False, False, True, False))
def render_clips(project_id: str, moment_ids: list[str] | None = None, caption_style: str = "bold",
                 wait: bool = True) -> dict:
    """Render 1080x1920 MP4s with word-by-word captions. caption_style: bold, clean, neon, karaoke or none.
    Without moment_ids, renders every selected moment. Returns the file paths when wait is true."""
    if caption_style not in captions.STYLES:
        raise ValueError(f"caption_style must be one of {list(captions.STYLES)}")
    p = project.get(project_id)
    if wait:
        return _summary(p.render(moment_ids, caption_style))
    p.update(status="rendering", stage="render", progress=0.0, message="Queued for rendering…")
    project.submit(p.render, moment_ids, caption_style)
    return _summary(p.load())


def main() -> None:
    mcp.run()
