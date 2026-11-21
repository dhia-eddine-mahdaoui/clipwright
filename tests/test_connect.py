import json

from clipwright import connect


def _apps(tmp_path, monkeypatch):
    monkeypatch.setattr(connect, "server_command", lambda: ["/opt/cw/clipwright", "mcp"])
    files = {
        "claude-desktop": tmp_path / "Claude" / "claude_desktop_config.json",
        "codex": tmp_path / ".codex" / "config.toml",
        "vscode": tmp_path / "Code" / "User" / "mcp.json",
        "opencode": tmp_path / "opencode" / "opencode.json",
    }
    for app in connect.APPS:
        p = files.get(app.key)
        app.files = (lambda p=p: [p]) if p else (lambda: [tmp_path / "missing" / "x.json"])
        app.detect = None
    return files


def test_connect_keeps_other_settings_and_is_reversible(tmp_path, monkeypatch):
    f = _apps(tmp_path, monkeypatch)
    for p in f.values():
        p.parent.mkdir(parents=True)
    # BOM + existing servers, as Windows editors write them
    f["claude-desktop"].write_text('﻿{"theme":"dark","mcpServers":{"other":{"command":"y"}}}', encoding="utf-8")
    f["codex"].write_text('model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "x"\n', encoding="utf-8")
    f["vscode"].write_text('{\n  // comment\n  "servers": {},\n}\n', encoding="utf-8")

    assert connect.run([], quiet=True) == 0
    cd = json.loads(f["claude-desktop"].read_text(encoding="utf-8"))
    assert cd["theme"] == "dark" and "other" in cd["mcpServers"]
    assert cd["mcpServers"]["clipwright"] == {"command": "/opt/cw/clipwright", "args": ["mcp"]}
    assert json.loads(f["vscode"].read_text())["servers"]["clipwright"]["type"] == "stdio"
    assert json.loads(f["opencode"].read_text())["mcp"]["clipwright"]["command"] == ["/opt/cw/clipwright", "mcp"]
    toml = f["codex"].read_text()
    assert '[mcp_servers.other]' in toml and toml.count("[mcp_servers.clipwright]") == 1
    assert (f["claude-desktop"].parent / "claude_desktop_config.json.bak").exists()

    connect.run([], quiet=True)  # idempotent
    assert f["codex"].read_text().count("[mcp_servers.clipwright]") == 1

    connect.run([], remove=True, quiet=True)
    assert "clipwright" not in json.loads(f["claude-desktop"].read_text())["mcpServers"]
    assert "clipwright" not in f["codex"].read_text() and "[mcp_servers.other]" in f["codex"].read_text()


def test_connect_skips_apps_that_are_not_installed(tmp_path, monkeypatch):
    f = _apps(tmp_path, monkeypatch)
    connect.run([], quiet=True)
    assert not any(p.exists() for p in f.values())
