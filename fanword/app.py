"""FanWord application object: lifecycle, accelerators and recovery prompts."""

from __future__ import annotations

import os
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, GLib, Gtk

from . import __app_id__, __app_name__, __version__
from .model import read_recovery
from .settings import Settings
from .themes import ThemeManager
from .window import WINDOW_ACCELS, FanWordWindow


class FanWordApplication(Adw.Application):
    """Single-window word processor application."""

    def __init__(self) -> None:
        super().__init__(
            application_id=__app_id__,
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self.settings = Settings()
        self.themes = ThemeManager(self.settings)
        self.window: FanWordWindow | None = None
        self._recovery_checked = False
        self._pending_paths: list[str] = []

    # ------------------------------------------------------------- lifecycle
    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self.themes.attach()
        self._build_app_actions()

    def _build_app_actions(self) -> None:
        for name, callback in (
            ("quit", self._on_app_quit),
            ("about", self._on_app_about),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, cb=callback: cb())
            self.add_action(action)
        try:
            self.set_accels_for_action("app.quit", ["<Control>q"])
        except Exception:
            pass

    def _on_app_quit(self, *_args) -> None:
        if self.window is not None:
            self.window.close()
        else:
            self.quit()

    def _on_app_about(self, *_args) -> None:
        if self.window is not None:
            self.window.action_about()

    # ---------------------------------------------------------------- window
    def _ensure_window(self) -> FanWordWindow:
        if self.window is None:
            self.window = FanWordWindow(self, self.settings, self.themes)
            self._install_accels()
            self.window.connect("close-request", self._on_window_close_request)
        return self.window

    def _install_accels(self) -> None:
        app = self
        for name, accels in WINDOW_ACCELS.items():
            try:
                app.set_accels_for_action(f"win.{name}", accels)
            except Exception:
                pass

    def _on_window_close_request(self, *_args) -> bool:
        # Let FanWordWindow decide; state saving happens there as well.
        return False

    def do_activate(self) -> None:
        window = self._ensure_window()
        window.present()
        self._maybe_offer_recovery(window)

    def do_open(self, files, n_files, hint) -> None:
        window = self._ensure_window()
        window.present()
        paths: list[str] = []
        for gfile in files:
            try:
                path = gfile.get_path()
            except Exception:
                path = None
            if path:
                paths.append(path)
        if paths:
            first = paths[0]

            def proceed():
                window.open_path(first)

            def start_open():
                if window.get_mapped():
                    try:
                        window._confirm_unsaved("Open another document?", proceed)
                    except Exception:
                        window.open_path(first)
                else:
                    def on_map(*_args):
                        def run():
                            try:
                                window._confirm_unsaved("Open another document?", proceed)
                            except Exception:
                                window.open_path(first)
                            return False
                        # Let the first frame allocate before swapping in the editor,
                        # otherwise Adw.OverlaySplitView logs a bogus allocation.
                        GLib.timeout_add(50, run)
                        return False
                    window.connect("map", on_map)
                return False

            GLib.idle_add(start_open)
        else:
            self._maybe_offer_recovery(window)

    # -------------------------------------------------------------- recovery
    def _recovery_files(self) -> list[tuple[float, Path, dict]]:
        directory = self.settings.recovery_dir()
        found: list[tuple[float, Path, dict]] = []
        try:
            entries = list(directory.glob("*.json"))
        except OSError:
            return found
        for path in entries:
            data = read_recovery(path)
            if not data:
                try:
                    path.unlink()
                except OSError:
                    pass
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            info = data.get("recovery") if isinstance(data.get("recovery"), dict) else {}
            stamp = 0.0
            if info.get("saved"):
                try:
                    stamp = time.mktime(time.strptime(str(info["saved"])[:19], "%Y-%m-%dT%H:%M:%S"))
                except Exception:
                    stamp = 0.0
            found.append((max(mtime, stamp), path, data))
        found.sort(key=lambda item: item[0], reverse=True)
        return found

    def _maybe_offer_recovery(self, window: FanWordWindow) -> None:
        if self._recovery_checked:
            return
        self._recovery_checked = True
        if not bool(self.settings.get("autosave", True)):
            return
        if window.document is not None:
            return
        drafts = self._recovery_files()
        if not drafts:
            return

        def offer():
            if window.document is not None:
                return False
            _stamp, path, data = drafts[0]
            # Only offer drafts that are not empty.
            runs = data.get("runs") if isinstance(data.get("runs"), list) else []
            if not runs:
                try:
                    path.unlink()
                except OSError:
                    pass
                return False
            window.offer_recovery(path, data)
            return False

        GLib.timeout_add(450, offer)

    def do_shutdown(self) -> None:
        try:
            self.settings.save()
        except Exception:
            pass
        Adw.Application.do_shutdown(self)
