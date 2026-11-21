"""`clipwright connect`: register the Clipwright MCP server with AI apps already on this computer.

Each app keeps its MCP servers in its own config file. We only touch apps whose config folder exists,
keep every other setting as it is, write a `.bak` copy before the first change, and can undo with --remove.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

NAME = "clipwright"
HOME = Path.home()


def server_command() -> list[str]:
    """Absolute command that starts the MCP server, valid whatever the app's PATH is."""
    if getattr(sys, "frozen", False):  # standalone build (installer / AppImage)
        exe = os.environ.get("APPIMAGE") or sys.executable
        return [exe, "mcp"]
    return [sys.executable, "-m", "clipwright", "mcp"]


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))


def _xdg_config() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))


def _claude_desktop_files() -> list[Path]:
    if sys.platform == "win32":
        files = [_appdata() / "Claude" / "claude_desktop_config.json"]
        # Microsoft Store / MSIX installs keep their config in a virtualised folder.
        pkgs = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local")) / "Packages"
        if pkgs.is_dir():
            files += [p / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
                      for p in pkgs.glob("Claude_*")]
        return files
    if sys.platform == "darwin":
        return [HOME / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    return [_xdg_config() / "Claude" / "claude_desktop_config.json"]


def _vscode_file() -> Path:
    if sys.platform == "win32":
        return _appdata() / "Code" / "User" / "mcp.json"
    if sys.platform == "darwin":
        return HOME / "Library" / "Application Support" / "Code" / "User" / "mcp.json"
    return _xdg_config() / "Code" / "User" / "mcp.json"


# ---------- JSON helpers ----------

def _read_json(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    if not text.strip():
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # VS Code style files may hold comments / trailing commas.
        text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
        text = re.sub(r",(\s*[}\]])", r"\1", text)
        return json.loads(text)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_name(path.name + ".bak")
        if not bak.exists():
            shutil.copy2(path, bak)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _json_editor(section: str, entry: Callable[[list[str]], dict]):
    def apply(path: Path, cmd: list[str], remove: bool) -> bool:
        data = _read_json(path)
        servers = data.setdefault(section, {})
        if remove:
            if NAME not in servers:
                return False
            del servers[NAME]
        else:
            new = entry(cmd)
            if servers.get(NAME) == new:
                return False
            servers[NAME] = new
        _write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return True

    return apply


def _std(cmd: list[str]) -> dict:
    return {"command": cmd[0], "args": cmd[1:]}


# ---------- Codex (TOML) ----------

_CODEX_BLOCK = re.compile(r"(?ms)^\[mcp_servers\.clipwright\]\s*\n.*?(?=^\[|\Z)")


def _toml_str(s: str) -> str:
    return json.dumps(s)  # JSON string escaping is valid TOML basic-string escaping


def _codex(path: Path, cmd: list[str], remove: bool) -> bool:
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    stripped = _CODEX_BLOCK.sub("", text)
    if remove:
        if stripped == text:
            return False
        _write(path, stripped.rstrip() + "\n" if stripped.strip() else "")
        return True
    block = (f"[mcp_servers.{NAME}]\ncommand = {_toml_str(cmd[0])}\n"
             f"args = [{', '.join(_toml_str(a) for a in cmd[1:])}]\nstartup_timeout_sec = 30\n")
    new = (stripped.rstrip() + "\n\n" if stripped.strip() else "") + block
    if new == text:
        return False
    _write(path, new)
    return True


# ---------- Claude Code (prefer its own CLI) ----------

def _claude_code(path: Path, cmd: list[str], remove: bool) -> bool:
    exe = shutil.which("claude")
    if exe:
        subprocess.run([exe, "mcp", "remove", "--scope", "user", NAME], capture_output=True, timeout=60)
        if remove:
            return True
        r = subprocess.run([exe, "mcp", "add", "--scope", "user", NAME, "--", *cmd], capture_output=True,
                           text=True, timeout=60)
        if r.returncode == 0:
            return True
    return _json_editor("mcpServers", lambda c: {"type": "stdio", **_std(c), "env": {}})(path, cmd, remove)


@dataclass
class App:
    key: str
    label: str
    files: Callable[[], list[Path]]
    apply: Callable[[Path, list[str], bool], bool]
    detect: Callable[[], bool] | None = None

    def targets(self) -> list[Path]:
        return self.files()

    def installed(self) -> bool:
        if self.detect:
            return self.detect()
        return any(p.parent.is_dir() for p in self.targets())


APPS: list[App] = [
    App("claude-desktop", "Claude Desktop", _claude_desktop_files, _json_editor("mcpServers", _std)),
    App("claude-code", "Claude Code", lambda: [HOME / ".claude.json"], _claude_code,
        detect=lambda: bool(shutil.which("claude")) or (HOME / ".claude.json").exists()),
    App("codex", "Codex", lambda: [Path(os.environ.get("CODEX_HOME", HOME / ".codex")) / "config.toml"], _codex),
    App("cursor", "Cursor", lambda: [HOME / ".cursor" / "mcp.json"], _json_editor("mcpServers", _std)),
    App("vscode", "VS Code (Copilot)", lambda: [_vscode_file()],
        _json_editor("servers", lambda c: {"type": "stdio", **_std(c)})),
    App("gemini", "Gemini CLI", lambda: [HOME / ".gemini" / "settings.json"], _json_editor("mcpServers", _std)),
    App("windsurf", "Windsurf", lambda: [HOME / ".codeium" / "windsurf" / "mcp_config.json"],
        _json_editor("mcpServers", _std)),
    App("opencode", "OpenCode", lambda: [_xdg_config() / "opencode" / "opencode.json"],
        _json_editor("mcp", lambda c: {"type": "local", "command": c, "enabled": True})),
    App("lmstudio", "LM Studio", lambda: [HOME / ".lmstudio" / "mcp.json"], _json_editor("mcpServers", _std)),
]


def run(names: list[str], remove: bool = False, dry_run: bool = False, quiet: bool = False) -> int:
    cmd = server_command()
    wanted = {n.lower() for n in names} or {"all"}
    unknown = wanted - {"all"} - {a.key for a in APPS}
    if unknown:
        print(f"Unknown app: {', '.join(sorted(unknown))}. Choose from: {', '.join(a.key for a in APPS)}, all")
        return 2
    if not quiet:
        print(("Removing" if remove else "Connecting") + f" Clipwright MCP server: {' '.join(cmd)}")
    done = 0
    for app in APPS:
        explicit = app.key in wanted
        if not explicit and "all" not in wanted:
            continue
        if not explicit and not app.installed():
            if not quiet:
                print(f"  -  {app.label:<18} not installed, skipped")
            continue
        for path in app.targets():
            if not explicit and not path.parent.is_dir() and app.key != "claude-code":
                continue
            if dry_run:
                print(f"  ?  {app.label:<18} would {'clean' if remove else 'update'} {path}")
                continue
            try:
                changed = app.apply(path, cmd, remove)
                done += changed
                if not quiet:
                    state = ("removed" if remove else "connected") if changed else "already up to date"
                    print(f"  ✓  {app.label:<18} {state}  ({path})")
            except Exception as exc:  # never break the other apps
                print(f"  !  {app.label:<18} failed: {exc}  ({path})")
    if not quiet and not dry_run and not remove:
        print("Restart the apps you use so they load Clipwright. Then ask: "
              "\"Make 5 clips from <link> with neon captions.\"")
    return 0
