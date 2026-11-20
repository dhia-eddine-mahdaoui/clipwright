#!/usr/bin/env sh
# Clipwright installer for macOS and Linux.
#   From a clone:  ./install.sh
# Installs into ~/.local/share/clipwright-app and links `clipwright` into ~/.local/bin.
set -eu

SRC="${1:-$(cd "$(dirname "$0")" && pwd)}"
[ -f "$SRC/pyproject.toml" ] || SRC="git+https://github.com/dhia-eddine-mahdaoui/clipwright.git"

PY=""
for c in python3.12 python3.13 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    PY="$c"; break
  fi
done
[ -n "$PY" ] || { echo "Python 3.10+ is needed (brew install python / apt install python3 python3-venv)."; exit 1; }

APP="${XDG_DATA_HOME:-$HOME/.local/share}/clipwright-app"
BIN="$HOME/.local/bin"
mkdir -p "$BIN"
[ -x "$APP/bin/python" ] || "$PY" -m venv "$APP"
"$APP/bin/python" -m pip install --upgrade pip --quiet
echo "Installing Clipwright from $SRC ..."
"$APP/bin/python" -m pip install --upgrade --quiet "$SRC"
ln -sf "$APP/bin/clipwright" "$BIN/clipwright"

"$APP/bin/clipwright" doctor || true
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Add $BIN to your PATH to run 'clipwright' from anywhere." ;; esac
echo "Done. Run: clipwright"
