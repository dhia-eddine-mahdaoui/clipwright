#!/usr/bin/env sh
# Install the Clipwright AppImage on Linux and Steam Deck (Desktop Mode). No root, no Python needed.
#
#   sh install-appimage.sh                      # download the latest release
#   sh install-appimage.sh ./Clipwright-x86_64.AppImage   # or use a file you already downloaded
#   sh install-appimage.sh --connect            # also add Clipwright to Claude / Codex / Cursor ...
#   sh install-appimage.sh --uninstall
set -eu

REPO="dhia-eddine-mahdaoui/clipwright"
APPS="$HOME/Applications"
TARGET="$APPS/Clipwright.AppImage"
BIN="$HOME/.local/bin"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DESKTOP="$DATA/applications/clipwright.desktop"
ICON="$DATA/icons/hicolor/256x256/apps/clipwright.png"

SRC=""
CONNECT=0
for arg in "$@"; do
  case "$arg" in
    --connect) CONNECT=1 ;;
    --uninstall)
      [ -x "$TARGET" ] && "$TARGET" connect --remove --quiet || true
      rm -f "$TARGET" "$DESKTOP" "$ICON" "$BIN/clipwright"
      command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DATA/applications" || true
      echo "Clipwright removed. Your projects are still in $DATA/clipwright."
      exit 0 ;;
    *) SRC="$arg" ;;
  esac
done

case "$(uname -m)" in
  x86_64|amd64) ;;
  *) echo "The AppImage is built for x86_64 (PC, Steam Deck). On $(uname -m) use: pipx install git+https://github.com/dhia-eddine-mahdaoui/clipwright.git"; exit 1 ;;
esac

mkdir -p "$APPS" "$BIN" "$(dirname "$DESKTOP")" "$(dirname "$ICON")"

if [ -n "$SRC" ]; then
  cp "$SRC" "$TARGET.part"
elif command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  echo "Downloading the latest Clipwright with gh..."
  gh release download --repo "$REPO" --pattern 'Clipwright-*-x86_64.AppImage' --output "$TARGET.part" --clobber
else
  echo "Downloading the latest Clipwright..."
  URL="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
        | grep -o '"browser_download_url": *"[^"]*x86_64\.AppImage"' | head -n1 | cut -d'"' -f4)"
  [ -n "$URL" ] || { echo "Could not find a release. Download the .AppImage from https://github.com/$REPO/releases and run: sh $0 <file>"; exit 1; }
  curl -fL --progress-bar "$URL" -o "$TARGET.part"
fi
chmod +x "$TARGET.part"
mv -f "$TARGET.part" "$TARGET"

# Icon from inside the AppImage
TMP="$(mktemp -d)"
( cd "$TMP" && "$TARGET" --appimage-extract clipwright.png >/dev/null 2>&1 ) || true
[ -f "$TMP/squashfs-root/clipwright.png" ] && cp "$TMP/squashfs-root/clipwright.png" "$ICON"
rm -rf "$TMP"

ln -sf "$TARGET" "$BIN/clipwright"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Clipwright
GenericName=Clip maker
Comment=Turn long videos and streams into vertical Shorts, TikToks and Reels
Exec="$TARGET" ui
Icon=clipwright
Terminal=true
Categories=AudioVideo;Video;AudioVideoEditing;
EOF
chmod +x "$DESKTOP"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DATA/applications" || true

"$TARGET" doctor || true
[ "$CONNECT" = 1 ] && "$TARGET" connect || true

# The studio opens in a web browser. SteamOS ships without one: point to Discover if none is found.
if ! command -v xdg-open >/dev/null 2>&1 || { ! command -v firefox >/dev/null 2>&1 && ! command -v google-chrome >/dev/null 2>&1 \
     && ! command -v chromium >/dev/null 2>&1 && ! flatpak list 2>/dev/null | grep -qiE 'firefox|chrom|brave|edge'; }; then
  echo
  echo "Tip: install a web browser (Firefox or Chrome from Discover) - the Clipwright studio opens in it."
fi

echo
echo "Done. Open Clipwright from your app menu (Multimedia), or run: clipwright"
echo "Steam Deck: in Desktop Mode, right-click Clipwright in the app menu > Add to Steam."
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Add $BIN to your PATH to use the clipwright command." ;; esac
