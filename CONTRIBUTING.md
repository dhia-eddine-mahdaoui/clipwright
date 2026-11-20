# Contributing to Clipwright

Bug reports, ideas and pull requests are welcome.

## Report a bug

Open an issue with your system, the output of `clipwright doctor`, the link or kind of video (stream, podcast, gameplay…), and what you expected versus what happened. A screenshot of the Moments or Layout step helps.

## Send a pull request

1. Create a branch from `main`.
2. Set up and run the tests:
   ```bash
   python -m venv .venv
   .venv/bin/pip install -e ".[dev]"     # Windows: .venv\Scripts\pip
   python -m pytest
   ```
3. Keep each pull request to one fix or feature. CI runs on Windows, macOS and Linux.

## Project layout

| Path | |
| --- | --- |
| `src/clipwright/source.py` | download (yt-dlp) and file import |
| `src/clipwright/transcribe.py` | local speech-to-text with word timings (faster-whisper) |
| `src/clipwright/moments.py` | moment detection and scoring |
| `src/clipwright/facecam.py` | webcam detection and default layouts |
| `src/clipwright/captions.py` | animated ASS captions and SRT |
| `src/clipwright/render.py` | ffmpeg composition to 1080×1920 |
| `src/clipwright/project.py` | project storage and the analyse / render jobs |
| `src/clipwright/server.py` | local web API and studio |
| `src/clipwright/mcp_server.py` | MCP tools |
| `src/clipwright/web/` | the studio UI (plain HTML/CSS/JS, no build step) |

## License of contributions

By submitting a contribution you confirm you wrote it (or have the right to submit it) and license it under the AGPL v3.0.
