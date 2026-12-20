#!/usr/bin/env bash
# Register the FanWord PyInstaller bundle with the desktop environment.
#
# Usage: ./install-desktop.sh
#
# Installs the application icon and a .desktop launcher into the user's XDG
# data directory, and symlinks `fanword` into ~/.local/bin so the launcher's
# Exec=fanword works from anywhere.
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BIN="$HERE/FanWord"
ICON="$HERE/io.github.fanword.FanWord.svg"
DESKTOP="$HERE/io.github.fanword.FanWord.desktop"

if [ ! -x "$BIN" ]; then
    echo "FanWord executable not found at $BIN" >&2
    exit 1
fi
if [ ! -f "$DESKTOP" ]; then
    echo "Desktop entry not found at $DESKTOP" >&2
    exit 1
fi

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor/scalable/apps"
BINDIR="$HOME/.local/bin"

mkdir -p "$APPS" "$ICONS" "$BINDIR"
if [ -f "$ICON" ]; then
    cp -f "$ICON" "$ICONS/io.github.fanword.FanWord.svg"
fi
cp -f "$DESKTOP" "$APPS/io.github.fanword.FanWord.desktop"
ln -sfn "$BIN" "$BINDIR/fanword"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$DATA/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Installed FanWord:"
echo "  launcher: $APPS/io.github.fanword.FanWord.desktop"
echo "  icon:     $ICONS/io.github.fanword.FanWord.svg"
echo "  command:  $BINDIR/fanword -> $BIN"
case ":$PATH:" in
    *":$BINDIR:"*) ;;
    *) echo "Note: $BINDIR is not in your PATH; you can still launch FanWord from your app grid." ;;
esac
