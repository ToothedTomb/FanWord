# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for FanWord (GTK4 + libadwaita).

Build with:
    pyinstaller --noconfirm --clean FanWord.spec

The result is a self-contained one-folder application in ``dist/FanWord``.
GTK, GDK, GSK, Pango, GdkPixbuf, Cairo and libadwaita typelibs/libraries are
pulled in by PyInstaller's PyGObject hooks.  The Gtk hook defaults to GTK 3,
so the version override in ``hooksconfig`` is essential for this app.
"""

# The application stylesheet is loaded relative to fanword/themes.py at runtime.
datas = [
    ("fanword/data/style.css", "fanword/data"),
]

# Make sure every typelib the app touches is analysed, even when a repository
# is only imported lazily by a helper module.
hiddenimports = [
    "gi.repository.Adw",
    "gi.repository.Gdk",
    "gi.repository.GdkPixbuf",
    "gi.repository.Gio",
    "gi.repository.GLib",
    "gi.repository.GObject",
    "gi.repository.Graphene",
    "gi.repository.Gsk",
    "gi.repository.Gtk",
    "gi.repository.HarfBuzz",
    "gi.repository.Pango",
    "gi.repository.PangoCairo",
    "gi.repository.cairo",
    "gi._gi_cairo",
    "cairo",
]

a = Analysis(
    ["packaging/fanword_entry.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={
        "gi": {
            "module-versions": {"Gtk": "4.0", "Gdk": "4.0"},
            "icons": ["Adwaita"],
            "themes": [],
            "languages": ["en"],
        }
    },
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "unittest",
        "doctest",
        "pdb",
        "xmlrpc",
        "http.server",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FanWord",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="FanWord",
)
