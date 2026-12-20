#!/usr/bin/env bash
# Build FanWord into a relocatable PyInstaller one-folder bundle.
#
# Requirements:
#   - PyInstaller (6.x) usable as `pyinstaller`, or pointed at by $PYINSTALLER
#   - system GTK4, libadwaita, PyGObject, Pycairo and their typelibs
#   - PyInstaller's Linux prerequisites: binutils (objdump), glib-compile-schemas
#     and the shared libpython matching the interpreter (e.g. libpython3.13).
#
# Usage:
#   ./build_pyinstaller.sh
#   PYINSTALLER=/path/to/venv/bin/pyinstaller ./build_pyinstaller.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
cd "$ROOT"

if [ -n "${PYINSTALLER:-}" ]; then
    PYI="$PYINSTALLER"
elif command -v pyinstaller >/dev/null 2>&1; then
    PYI="pyinstaller"
else
    echo "pyinstaller not found. Install it with 'pip install pyinstaller' or set PYINSTALLER=/path/to/pyinstaller." >&2
    exit 1
fi

VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' fanword/__init__.py | head -1)"
VERSION="${VERSION:-0.0.0}"

"$PYI" --noconfirm --clean --log-level WARN FanWord.spec

# Ship desktop integration assets alongside the executable.
cp -f packaging/io.github.fanword.FanWord.svg dist/FanWord/
cp -f packaging/io.github.fanword.FanWord.desktop dist/FanWord/
cp -f packaging/install-desktop.sh dist/FanWord/
chmod +x dist/FanWord/install-desktop.sh

cat > dist/FanWord/README.txt <<EOF
FanWord ${VERSION} — Linux x86_64 bundle
=========================================

Run:
    ./FanWord [FILE ...]

Optional desktop launcher (app grid entry + 'fanword' command):
    ./install-desktop.sh

Supported files: .fanword, .txt, .md, .html, .docx, .odt, .rtf, .epub
Built-in exports: PDF, HTML, Markdown, plain text (.fanword save format).
Office exports (DOCX/ODT/RTF) use pandoc or LibreOffice when available.
EOF

ARCHIVE="dist/FanWord-${VERSION}-linux-x64.tar.gz"
tar -C dist -czf "$ARCHIVE" FanWord

echo "Built:   dist/FanWord/FanWord"
echo "Archive: $ARCHIVE"
du -sh dist/FanWord "$ARCHIVE"
