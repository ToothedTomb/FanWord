"""Small JSON-backed settings store.

FanWord deliberately avoids a GSettings schema so it can be run straight from a
checkout without installing anything system-wide.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

APP_DIR = "fanword"

DEFAULTS: dict[str, Any] = {
    "theme": "system",
    "editor_font": "serif",
    "accent": "auto",
    "autosave": True,
    "autosave_seconds": 30,
    "spellcheck": False,
    "smart_quotes": False,
    "typewriter": False,
    "focus_mode": False,
    "sidebar": True,
    "status_bar": True,
    "word_goal": 0,
    "window_width": 1280,
    "window_height": 860,
    "window_maximized": False,
    "recent": [],
    "recent_templates": [],
    "last_folder": str(Path.home()),
    "show_welcome": True,
    "confirm_close": True,
    # AI assistant (API keys are stored locally in config.json on this machine).
    "ai_provider": "openai",
    "ai_keys": {},
    "ai_models": {},
    "ai_base_urls": {},
    "ai_auto_write": True,
    "ai_include_context": True,
}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_DIR


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / APP_DIR


class Settings:
    def __init__(self) -> None:
        self.path = config_dir() / "config.json"
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    # ------------------------------------------------------------------ io
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, value in raw.items():
                    if key in DEFAULTS:
                        self.data[key] = value
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # Corrupt settings should never stop the editor from opening.
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(
                prefix="config-", suffix=".json", dir=str(self.path.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # --------------------------------------------------------------- access
    def get(self, key: str, default: Any = None) -> Any:
        if key in self.data:
            return self.data[key]
        return DEFAULTS.get(key, default)

    def set(self, key: str, value: Any, *, save: bool = True) -> None:
        self.data[key] = value
        if save:
            self.save()

    def toggle(self, key: str) -> bool:
        value = not bool(self.get(key))
        self.set(key, value)
        return value

    # -------------------------------------------------------------- recents
    def add_recent(self, path: str | Path) -> None:
        path = str(Path(path).expanduser().resolve())
        recent = [p for p in self.get("recent", []) if p != path]
        recent.insert(0, path)
        self.set("recent", recent[:12])

    def remove_recent(self, path: str) -> None:
        recent = [p for p in self.get("recent", []) if p != path]
        self.set("recent", recent)

    def clear_recent(self) -> None:
        self.set("recent", [])

    # -------------------------------------------------------------- helpers
    def recovery_dir(self) -> Path:
        path = data_dir() / "recovery"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def templates_dir(self) -> Path:
        path = data_dir() / "templates"
        path.mkdir(parents=True, exist_ok=True)
        return path
