<h1 align="center">
  <img src="src/clipwright/web/logo.svg" width="72" alt=""><br>
  Clipwright
</h1>

<p align="center">
  Turn long videos and streams into vertical Shorts, TikToks and Reels. It finds the best moments, puts the facecam above the game, adds word-by-word captions and gives you 1080×1920 MP4s.<br>
  <b>Free, runs on your own computer, no account, no watermark, no monthly limit.</b>
</p>

<p align="center">
  <img alt="Windows | macOS | Linux" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-ff5c4d?style=flat-square">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square">
  <img alt="MCP server" src="https://img.shields.io/badge/MCP-built%20in-8957e5?style=flat-square">
</p>

<p align="center"><img src="docs/studio.png" alt="Clipwright Studio: moments list next to the source video" width="860"></p>

## What it does

| Step | |
| --- | --- |
| **1. Source** | Paste a link (YouTube, Twitch VOD or clip, Kick and [1,800+ sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)) or drop a file. On a 4-hour stream you can analyse just a time range. |
| **2. Moments** | Clipwright transcribes the speech locally (Whisper) and listens to the audio: laughs, shouting, sudden energy, reaction words (“no way”, “let's go”, “oh my god”… in several languages), fast talking and silence. It proposes clips that start and end on full sentences, scores each one from 0 to 99 and says *why* it picked it. Trim them, add your own, or search again with other lengths. |
| **3. Layout** | It finds the webcam: a face that stays in the same place for the whole stream, while game characters move around. Then it proposes **Facecam + game** (camera on top, gameplay below), **Fill** (talking-head streams, cropped around the face) or **Whole frame** (on a blurred background). You drag the frames and see the 9:16 result live — nothing is applied silently. |
| **4. Export** | Word-by-word animated captions in 4 styles (Bold, Clean, Neon, Karaoke), an optional hook line for the first 3 seconds, loudness normalised for phones, H.264 1080×1920. You also get an `.srt` and a ready-to-paste post caption that credits the creator. |

**Works best on** commentated streams, reactions and facecam sessions: detection relies on the voice and audio. For gameplay without talking, pick start and end yourself in the Moments step.

> [!IMPORTANT]
> Only clip creators who allow it. Many streamers run clipping programmes with their own rules. Clipwright only downloads public videos and never bypasses DRM or logins.

## Install

You need Python 3.10 or newer (the Windows installer gets it for you with winget). ffmpeg is bundled.

**Windows**

```powershell
gh repo clone dhia-eddine-mahdaoui/clipwright
cd clipwright
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

This installs into `%LOCALAPPDATA%\Clipwright`, adds **Clipwright** to the Start Menu and `clipwright` to your PATH.

**macOS / Linux**

```bash
gh repo clone dhia-eddine-mahdaoui/clipwright
cd clipwright && ./install.sh
```

**With pipx** (any system, if you have access to the repository):

```bash
pipx install git+https://github.com/dhia-eddine-mahdaoui/clipwright.git
```

Check everything is in place with `clipwright doctor`.

## Use it

```bash
clipwright                 # opens the studio in your browser (http://127.0.0.1:8765)
```

Or without the UI, straight to MP4s:

```bash
clipwright clip "https://www.youtube.com/watch?v=…" -n 5 --style bold -o ./clips
clipwright clip stream.mp4 --from 1:00:00 --to 2:30:00 --min 20 --max 45 --layout split
```

<details>
<summary>All <code>clip</code> options</summary>

| Option | Default | |
| --- | --- | --- |
| `-n, --count` | 5 | number of clips |
| `--min` / `--max` | 15 / 60 | clip length range in seconds |
| `--from` / `--to` | whole video | only analyse this part, e.g. `1:20:00` |
| `--layout` | auto | `auto`, `split`, `fill`, `fit` |
| `--style` | bold | `bold`, `clean`, `neon`, `karaoke`, `none` |
| `--model` | base | speech model: `tiny`, `base`, `small`, `medium`, `large-v3` |
| `--lang` | detect | spoken language, e.g. `en`, `fr` |
| `-o, --out` | project folder | copy finished clips here |
| `--json` | | print the result as JSON |

</details>

## Use it with AI assistants (MCP)

Clipwright is also an [MCP](https://modelcontextprotocol.io) server, so Claude Code, Codex, Gemini CLI, Cursor or OpenCode can make clips for you. No API key.

```bash
claude mcp add clipwright -- clipwright mcp
```

Then ask: *“Make 5 clips from this stream's funniest moments, between 1:00:00 and 2:00:00, with neon captions.”*

<details>
<summary>Available tools</summary>

| Tool | What it does |
| --- | --- |
| `check_link` | Title, channel and length of a link, without downloading. |
| `start_project` | Download or import, transcribe, find moments and detect the facecam (runs in the background). |
| `wait_for_project` / `get_project` / `list_projects` | Progress, moments with scores and reasons, layout, rendered files. |
| `edit_moment` / `add_moment` | Change start, end, title, hook text, or add a moment by hand. |
| `set_layout` | `split`, `fill` or `fit`, with camera / game rectangles. |
| `render_clips` | Render the MP4s with captions and return their paths. |

</details>

## How fast is it?

Everything runs locally. Measured on a 12-thread laptop CPU with the default `base` speech model: English speech transcribes at about 10× real time, mixed-language speech at about 4×, so one hour of stream takes roughly 6–15 minutes. A recent NVIDIA GPU (float16 capable) is used automatically and is much faster. Each 30-second clip renders in about 25 seconds. The first run downloads the speech model once (about 150 MB for `base`).

Captions work in any language Whisper understands, including right-to-left scripts (Arabic, Urdu, Hebrew) and Indic scripts.

## Where are my files?

Projects (source video, transcript, clips) live in one folder each:

- Windows: `%LOCALAPPDATA%\Clipwright\projects`
- macOS: `~/Library/Application Support/Clipwright/projects`
- Linux: `~/.local/share/clipwright/projects`

Set `CLIPWRIGHT_HOME` to use another place, and `CLIPWRIGHT_FFMPEG` to use your own ffmpeg.

## Build from source

```bash
git clone https://github.com/dhia-eddine-mahdaoui/clipwright.git
cd clipwright
python -m venv .venv && .venv/bin/pip install -e ".[dev]"   # Windows: .venv\Scripts\pip
python -m pytest
```

## Security and privacy

The studio listens only on `127.0.0.1` and refuses requests from other sites and DNS-rebinding attempts. No telemetry, no account, no API keys; your videos never leave your computer (except the download from the site you pasted).

## License

© 2026 Dhia Mahdaoui. Clipwright is released under the [GNU Affero General Public License v3.0](LICENSE).
