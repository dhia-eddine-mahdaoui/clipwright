"""Where Clipwright keeps its data, and the default settings."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    """Folder that holds projects and downloaded models.

    Override with the CLIPWRIGHT_HOME environment variable.
    """
    override = os.environ.get("CLIPWRIGHT_HOME")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Clipwright"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Clipwright"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "clipwright"
    base.mkdir(parents=True, exist_ok=True)
    return base


def projects_dir() -> Path:
    path = data_dir() / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


# Output frame of every clip.
OUT_W = 1080
OUT_H = 1920

DEFAULTS = {
    "count": 6,            # how many moments to propose
    "min_len": 15.0,       # seconds
    "max_len": 60.0,       # seconds
    "target_len": 32.0,    # seconds, the sweet spot for Shorts
    "model": "base",       # faster-whisper model: tiny, base, small, medium, large-v3
    "language": None,      # None = detect
    "caption_style": "bold",
    "layout": "auto",      # auto, split, fill, fit
}
