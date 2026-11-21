"""Command line: `clipwright` opens the studio; `clipwright clip URL` does everything in one go."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import __version__


def _bar(frac: float, msg: str) -> None:
    width = 28
    done = int(width * frac)
    sys.stderr.write(f"\r  [{'#' * done}{'.' * (width - done)}] {frac * 100:5.1f}%  {msg[:60]:<60}")
    sys.stderr.flush()


def cmd_ui(args) -> int:
    from .server import serve

    serve(args.host, args.port, open_browser=not args.no_browser)
    return 0


def cmd_clip(args) -> int:
    import threading
    import time

    from . import project
    from .config import DEFAULTS

    opts = {
        "count": args.count, "min_len": args.min, "max_len": args.max,
        "target_len": max(args.min, min(args.max, (args.min + args.max) / 2)),
        "model": args.model, "language": args.lang, "layout": args.layout,
        "caption_style": args.style, "from": args.start, "to": args.end,
    }
    src = args.source
    if not src.lower().startswith(("http://", "https://")):
        src = str(Path(src).resolve())
    p = project.Project.create(src, {**DEFAULTS, **{k: v for k, v in opts.items() if v is not None}})
    print(f"Project {p.id}", file=sys.stderr)

    stop = threading.Event()

    def watch():
        while not stop.is_set():
            try:
                d = p.load()
                _bar(d.get("progress") or 0.0, d.get("message") or "")
            except Exception:
                pass
            time.sleep(0.5)

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    data = p.analyze()
    if data["status"] == "error":
        stop.set()
        print(f"\nFailed: {data['message']}", file=sys.stderr)
        return 1
    data = p.render(style=args.style)
    stop.set()
    t.join(1)
    _bar(1.0, "Done")
    print(file=sys.stderr)
    if data["status"] == "error":
        print(f"Failed: {data['message']}", file=sys.stderr)
        return 1

    out = Path(args.out).resolve() if args.out else p.dir / "clips"
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for m in data["moments"]:
        clip = data["clips"].get(m["id"])
        if not clip:
            continue
        mp4 = p.dir / "clips" / clip["mp4"]
        if out != mp4.parent:
            for ext in (".mp4", ".srt", ".txt"):
                f = mp4.with_suffix(ext)
                if f.exists():
                    shutil.copy2(f, out / f.name)
        results.append({"file": str(out / mp4.name), "start": m["start"], "end": m["end"], "score": m["score"],
                        "title": m["title"], "reasons": m["reasons"]})
    if args.json:
        print(json.dumps({"project": p.id, "clips": results}, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"  {r['score']:>5}  {r['title'][:60]:<60}  {r['file']}")
    return 0


def cmd_mcp(args) -> int:
    from .mcp_server import main as mcp_main

    mcp_main()
    return 0


def cmd_connect(args) -> int:
    from . import connect

    if args.list:
        cmd = connect.server_command()
        print(f"MCP command: {' '.join(cmd)}")
        for app in connect.APPS:
            print(f"  {app.key:<15} {app.label:<18} {'installed' if app.installed() else 'not found'}")
        return 0
    return connect.run(args.apps, remove=args.remove, dry_run=args.dry_run, quiet=args.quiet)


def cmd_doctor(args) -> int:
    from . import ffmpeg
    from .config import data_dir

    ok = True
    print(f"Clipwright {__version__}")
    print(f"  Python      {sys.version.split()[0]}")
    try:
        print(f"  ffmpeg      {ffmpeg.ffmpeg_exe()}")
        print(f"              {ffmpeg.version_line()}")
        print(f"  captions    {'yes (libass)' if ffmpeg.has_libass() else 'NO - this ffmpeg has no libass; captions are exported as .srt only'}")
    except Exception as exc:
        ok = False
        print(f"  ffmpeg      MISSING ({exc})")
    for mod, label in (("faster_whisper", "speech"), ("cv2", "vision"), ("yt_dlp", "downloads"), ("mcp", "mcp")):
        try:
            m = __import__(mod)
            print(f"  {label:<11} {mod} {getattr(m, '__version__', '') or ''}".rstrip())
        except Exception as exc:
            ok = False
            print(f"  {label:<11} MISSING ({exc})")
    try:
        import ctranslate2

        gpus = ctranslate2.get_cuda_device_count()
        print(f"  GPU         {'CUDA x' + str(gpus) if gpus else 'none, using CPU (fine, just slower)'}")
    except Exception:
        pass
    print(f"  data        {data_dir()}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(prog="clipwright", description="Turn long videos and streams into vertical clips.")
    parser.add_argument("--version", action="version", version=f"clipwright {__version__}")
    sub = parser.add_subparsers(dest="command")

    ui = sub.add_parser("ui", help="open the studio in your browser (default)")
    ui.add_argument("--host", default="127.0.0.1")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--no-browser", action="store_true")
    ui.set_defaults(func=cmd_ui)

    clip = sub.add_parser("clip", help="find moments and render clips from a link or file, no UI")
    clip.add_argument("source", help="YouTube / Twitch / Kick link, or a local video file")
    clip.add_argument("-n", "--count", type=int, default=5, help="number of clips (default 5)")
    clip.add_argument("--min", type=float, default=15, help="shortest clip in seconds (default 15)")
    clip.add_argument("--max", type=float, default=60, help="longest clip in seconds (default 60)")
    clip.add_argument("--from", dest="start", help="only use the video from this time, e.g. 1:20:00")
    clip.add_argument("--to", dest="end", help="only use the video up to this time")
    clip.add_argument("--layout", choices=["auto", "split", "fill", "fit"], default="auto")
    clip.add_argument("--style", choices=["bold", "clean", "neon", "karaoke", "none"], default="bold")
    clip.add_argument("--model", default="base", help="speech model: tiny, base, small, medium, large-v3")
    clip.add_argument("--lang", default=None, help="spoken language code, e.g. en, fr (default: detect)")
    clip.add_argument("-o", "--out", help="copy finished clips to this folder")
    clip.add_argument("--json", action="store_true", help="print the result as JSON")
    clip.set_defaults(func=cmd_clip)

    mcp = sub.add_parser("mcp", help="run as an MCP server (stdio) for Claude Code, Codex, Cursor…")
    mcp.set_defaults(func=cmd_mcp)

    con = sub.add_parser("connect", help="add Clipwright to Claude Desktop, Claude Code, Codex, Cursor, VS Code…")
    con.add_argument("apps", nargs="*", help="claude-desktop, claude-code, codex, cursor, vscode, gemini, windsurf, "
                                            "opencode, lmstudio (default: all installed)")
    con.add_argument("--remove", action="store_true", help="remove Clipwright from those apps")
    con.add_argument("--list", action="store_true", help="show which apps were found")
    con.add_argument("--dry-run", action="store_true", help="show what would change")
    con.add_argument("--quiet", action="store_true")
    con.set_defaults(func=cmd_connect)

    doctor = sub.add_parser("doctor", help="check that everything Clipwright needs is installed")
    doctor.set_defaults(func=cmd_doctor)

    args = parser.parse_args(argv)
    if not args.command:
        args = parser.parse_args(["ui", *(argv or [])])
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
