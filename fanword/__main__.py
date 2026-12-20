"""Entry point for `python3 -m fanword` and the `fanword` launcher."""

from __future__ import annotations

import os
import sys

# Make `python3 fanword/__main__.py` work from a checkout as well as `-m fanword`.
if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "fanword"

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")

from . import __app_name__, __tagline__, __version__


def _early_exit(args: list[str]) -> bool:
    if "--version" in args or "-v" in args:
        print(f"{__app_name__} {__version__} — {__tagline__}")
        return True
    if "--help" in args or "-h" in args:
        print(
            f"{__app_name__} {__version__} — {__tagline__}\n\n"
            "Usage: fanword [FILE …]\n\n"
            "A modern, AI vibe-coded word processor for the GNOME / GTK desktop.\n\n"
            "Options:\n"
            "  -h, --help       Show this help\n"
            "  -v, --version    Show the version\n\n"
            "Files: .fanword, .txt, .md, .html, .docx, .odt, .rtf, .epub\n"
        )
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if _early_exit(argv[1:]):
        return 0
    # Strip options Gtk.Application would not recognise, keeping file paths.
    files = [arg for arg in argv[1:] if not arg.startswith("-")]
    from .app import FanWordApplication

    app = FanWordApplication()
    return int(app.run([argv[0], *files]) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
