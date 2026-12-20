"""FanWord theme engine.

Themes are plain colour palettes rendered into a GTK CSS provider.  Palettes
also override libadwaita's named colours so built-in widgets (buttons, sliders,
switches, popovers) adopt the same personality as the editor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from gi.repository import Adw, Gdk, Gtk


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    blurb: str
    mode: Literal["light", "dark", "system"]
    colors: dict[str, str] = field(default_factory=dict)
    dark_colors: dict[str, str] = field(default_factory=dict)

    def palette(self, dark: bool) -> dict[str, str]:
        if self.mode == "dark":
            return self.colors
        if self.mode == "light":
            return self.colors
        return self.dark_colors if dark else self.colors

    @property
    def scheme(self) -> Adw.ColorScheme:
        if self.mode == "dark":
            return Adw.ColorScheme.FORCE_DARK
        if self.mode == "light":
            return Adw.ColorScheme.FORCE_LIGHT
        return Adw.ColorScheme.DEFAULT


def _palette(
    *,
    bg: str,
    bg_alt: str,
    sidebar: str,
    header: str,
    paper: str,
    ink: str,
    ink_dim: str,
    border: str,
    accent: str,
    accent_ink: str,
    selection: str,
    code_bg: str,
    code_ink: str,
    highlight: str,
    error: str,
    shadow: str,
    toolbar: str,
    hover: str,
) -> dict[str, str]:
    return {
        "bg": bg,
        "bg_alt": bg_alt,
        "sidebar": sidebar,
        "header": header,
        "paper": paper,
        "ink": ink,
        "ink_dim": ink_dim,
        "border": border,
        "accent": accent,
        "accent_ink": accent_ink,
        "selection": selection,
        "code_bg": code_bg,
        "code_ink": code_ink,
        "highlight": highlight,
        "error": error,
        "shadow": shadow,
        "toolbar": toolbar,
        "hover": hover,
    }


LIGHT = _palette(
    bg="#f4f3f1",
    bg_alt="#ebeae7",
    sidebar="#efeeeb",
    header="#faf9f7",
    paper="#ffffff",
    ink="#1d1d1f",
    ink_dim="#6f6e6b",
    border="#dedcd7",
    accent="#3584e4",
    accent_ink="#ffffff",
    selection="#cfe2fb",
    code_bg="#f1f0ed",
    code_ink="#34322e",
    highlight="#ffe27a",
    error="#d4192c",
    shadow="rgba(0, 0, 0, 0.12)",
    toolbar="#fbfaf8",
    hover="rgba(0, 0, 0, 0.055)",
)

DARK = _palette(
    bg="#1b1b1e",
    bg_alt="#252528",
    sidebar="#202023",
    header="#242427",
    paper="#2b2b2f",
    ink="#eeede9",
    ink_dim="#a4a29c",
    border="#3b3b40",
    accent="#78aeed",
    accent_ink="#0b1c2e",
    selection="#3d5a7a",
    code_bg="#35353a",
    code_ink="#e9e6df",
    highlight="#80651c",
    error="#ff7b72",
    shadow="rgba(0, 0, 0, 0.5)",
    toolbar="#232326",
    hover="rgba(255, 255, 255, 0.075)",
)

SEPIA = _palette(
    bg="#e9dfc9",
    bg_alt="#e0d4ba",
    sidebar="#e4d8bf",
    header="#f0e7d3",
    paper="#fdf6e6",
    ink="#3d2f20",
    ink_dim="#7c6a52",
    border="#d3c3a4",
    accent="#a5601f",
    accent_ink="#fff8ee",
    selection="#e8cfa5",
    code_bg="#efe3cb",
    code_ink="#463521",
    highlight="#f2cf6b",
    error="#a52a1e",
    shadow="rgba(83, 60, 25, 0.18)",
    toolbar="#f3ead7",
    hover="rgba(93, 68, 30, 0.07)",
)

MIDNIGHT = _palette(
    bg="#0e1720",
    bg_alt="#16222d",
    sidebar="#111d27",
    header="#14212c",
    paper="#182631",
    ink="#dbe8f2",
    ink_dim="#8ba3b5",
    border="#263947",
    accent="#4cc2ff",
    accent_ink="#04121c",
    selection="#1f4a66",
    code_bg="#20313f",
    code_ink="#d7e7f2",
    highlight="#6b5410",
    error="#ff8a80",
    shadow="rgba(0, 0, 0, 0.55)",
    toolbar="#14212c",
    hover="rgba(255, 255, 255, 0.07)",
)

FOREST = _palette(
    bg="#131f19",
    bg_alt="#1b2b22",
    sidebar="#16251d",
    header="#192a21",
    paper="#1d3026",
    ink="#dfeae1",
    ink_dim="#94ab9b",
    border="#2d4637",
    accent="#6fcf97",
    accent_ink="#0a1c12",
    selection="#2f5a43",
    code_bg="#263d30",
    code_ink="#dfeae1",
    highlight="#6d5c17",
    error="#ff8a80",
    shadow="rgba(0, 0, 0, 0.5)",
    toolbar="#192a21",
    hover="rgba(255, 255, 255, 0.07)",
)

OCEAN = _palette(
    bg="#0d1b24",
    bg_alt="#152833",
    sidebar="#10212b",
    header="#12242f",
    paper="#162a37",
    ink="#d9edf7",
    ink_dim="#8ba9b8",
    border="#284553",
    accent="#56c8e8",
    accent_ink="#04151c",
    selection="#245569",
    code_bg="#1e3542",
    code_ink="#d9edf7",
    highlight="#6b5a12",
    error="#ff8a80",
    shadow="rgba(0, 0, 0, 0.52)",
    toolbar="#12242f",
    hover="rgba(255, 255, 255, 0.07)",
)

ROSE = _palette(
    bg="#f7eef1",
    bg_alt="#f0e2e7",
    sidebar="#f2e6ea",
    header="#fbf4f6",
    paper="#fffafb",
    ink="#3c2730",
    ink_dim="#81646f",
    border="#e3ccd4",
    accent="#d6336c",
    accent_ink="#fff7fa",
    selection="#f6ccda",
    code_bg="#f6e8ed",
    code_ink="#472b36",
    highlight="#f7d06b",
    error="#c92a2a",
    shadow="rgba(93, 32, 55, 0.16)",
    toolbar="#fbf4f6",
    hover="rgba(120, 40, 70, 0.06)",
)

SOLARIZED = _palette(
    bg="#eee8d5",
    bg_alt="#e5dec8",
    sidebar="#e9e2ce",
    header="#f5efdd",
    paper="#fdf6e3",
    ink="#073642",
    ink_dim="#657b83",
    border="#d8cfb6",
    accent="#268bd2",
    accent_ink="#fdf6e3",
    selection="#c9dcea",
    code_bg="#eee8d5",
    code_ink="#073642",
    highlight="#e6c34a",
    error="#dc322f",
    shadow="rgba(50, 45, 25, 0.16)",
    toolbar="#f5efdd",
    hover="rgba(7, 54, 66, 0.06)",
)

GRAPHITE = _palette(
    bg="#18181a",
    bg_alt="#212124",
    sidebar="#1d1d20",
    header="#202023",
    paper="#27272a",
    ink="#e9e8e4",
    ink_dim="#9c9a95",
    border="#37373b",
    accent="#c0c0c8",
    accent_ink="#141416",
    selection="#44444c",
    code_bg="#303034",
    code_ink="#e9e8e4",
    highlight="#6f641c",
    error="#ff7b72",
    shadow="rgba(0, 0, 0, 0.5)",
    toolbar="#202023",
    hover="rgba(255, 255, 255, 0.07)",
)

CONTRAST = _palette(
    bg="#000000",
    bg_alt="#0c0c0c",
    sidebar="#000000",
    header="#000000",
    paper="#000000",
    ink="#ffffff",
    ink_dim="#d6d6d6",
    border="#ffffff",
    accent="#ffd400",
    accent_ink="#000000",
    selection="#3d3d00",
    code_bg="#141400",
    code_ink="#ffffff",
    highlight="#ffd400",
    error="#ff5c5c",
    shadow="rgba(255, 255, 255, 0.18)",
    toolbar="#000000",
    hover="rgba(255, 255, 255, 0.14)",
)

THEMES: dict[str, Theme] = {
    "system": Theme(
        "system",
        "System",
        "Follows your desktop's light or dark preference",
        "system",
        colors=LIGHT,
        dark_colors=DARK,
    ),
    "light": Theme("light", "Paper", "Crisp, warm daylight", "light", colors=LIGHT),
    "dark": Theme("dark", "Graphite", "Soft charcoal, easy on the eyes", "dark", colors=DARK),
    "sepia": Theme("sepia", "Sepia", "Old-book warmth for long sessions", "light", colors=SEPIA),
    "midnight": Theme("midnight", "Midnight", "Deep blue and electric cyan", "dark", colors=MIDNIGHT),
    "forest": Theme("forest", "Forest", "Quiet green for focused writing", "dark", colors=FOREST),
    "ocean": Theme("ocean", "Ocean", "Cool teal depths", "dark", colors=OCEAN),
    "rose": Theme("rose", "Rose", "A soft blush of colour", "light", colors=ROSE),
    "solarized": Theme("solarized", "Solarized", "The classic low-contrast palette", "light", colors=SOLARIZED),
    "contrast": Theme("contrast", "High Contrast", "Maximum legibility, pure black", "dark", colors=CONTRAST),
    "graphite": Theme("graphite", "Mono", "Monochrome minimalism", "dark", colors=GRAPHITE),
}

THEME_ORDER = [
    "system",
    "light",
    "sepia",
    "rose",
    "solarized",
    "dark",
    "midnight",
    "forest",
    "ocean",
    "graphite",
    "contrast",
]


def theme_by_key(key: str) -> Theme:
    return THEMES.get(key, THEMES["system"])


def _css_colors(p: dict[str, str]) -> str:
    return "\n".join(f"@define-color fw_{name} {value};" for name, value in p.items())


def _adwaita_overrides(p: dict[str, str]) -> str:
    return f"""
@define-color accent_bg_color {p['accent']};
@define-color accent_fg_color {p['accent_ink']};
@define-color accent_color {p['accent']};
@define-color window_bg_color {p['bg']};
@define-color window_fg_color {p['ink']};
@define-color view_bg_color {p['paper']};
@define-color view_fg_color {p['ink']};
@define-color headerbar_bg_color {p['header']};
@define-color headerbar_fg_color {p['ink']};
@define-color headerbar_backdrop_color {p['header']};
@define-color headerbar_shade_color {p['border']};
@define-color card_bg_color {p['bg_alt']};
@define-color card_fg_color {p['ink']};
@define-color popover_bg_color {p['bg_alt']};
@define-color popover_fg_color {p['ink']};
@define-color dialog_bg_color {p['bg_alt']};
@define-color dialog_fg_color {p['ink']};
@define-color sidebar_bg_color {p['sidebar']};
@define-color sidebar_fg_color {p['ink']};
@define-color secondary_sidebar_bg_color {p['bg_alt']};
@define-color secondary_sidebar_fg_color {p['ink']};
@define-color destructive_bg_color {p['error']};
@define-color destructive_fg_color #ffffff;
@define-color destructive_color {p['error']};
@define-color error_color {p['error']};
@define-color success_color #2ec27e;
@define-color warning_color #f5c211;
@define-color shade_color {p['shadow']};
@define-color scrollbar_outline_color {p['border']};
"""


def build_css(theme: Theme, dark: bool, accent: str | None = None) -> str:
    p = dict(theme.palette(dark))
    if accent:
        p["accent"] = accent
        p["accent_ink"] = "#ffffff" if _luminance(accent) < 0.55 else "#111111"

    return f"""
{_css_colors(p)}
{_adwaita_overrides(p)}

/* ---------------------------------------------------------------- shells */
window.fanword {{
  background-color: @fw_bg;
  color: @fw_ink;
}}
.fw-header {{
  background-color: @fw_header;
  border-bottom: 1px solid alpha(@fw_border, 0.55);
}}
.fw-formatbar {{
  background-color: @fw_toolbar;
  border-bottom: 1px solid alpha(@fw_border, 0.7);
  padding: 5px 10px;
}}
.fw-formatbar button,
.fw-formatbar menubutton > button {{
  min-height: 26px;
  min-width: 22px;
  padding: 2px 4px;
  border-radius: 8px;
  background: transparent;
  box-shadow: none;
  transition: background-color 110ms ease;
}}
.fw-formatbar button:hover,
.fw-formatbar menubutton > button:hover {{
  background-color: @fw_hover;
}}
.fw-formatbar button:checked,
.fw-formatbar togglebutton:checked {{
  background-color: alpha(@fw_accent, 0.18);
  color: @fw_accent;
}}
.fw-formatbar .fw-toolbar-sep {{
  min-width: 1px;
  margin: 4px 3px;
  background-color: alpha(@fw_border, 0.8);
}}
.fw-toolbar-label {{
  font-size: 0.78em;
  color: @fw_ink_dim;
  margin-left: 4px;
}}
.fw-toolbar-entry {{
  min-height: 26px;
  border-radius: 8px;
}}
.fw-toolbar-dropdown {{
  min-height: 26px;
}}
.fw-toolbar-dropdown > button {{
  min-height: 26px;
  min-width: 0;
  border-radius: 8px;
  padding: 1px 6px;
  background: transparent;
  box-shadow: none;
}}
.fw-toolbar-dropdown > button:hover {{
  background-color: @fw_hover;
}}

/* ----------------------------------------------------------------- paper */
.fw-editor-area {{
  background-color: @fw_bg;
}}
.fw-paper {{
  background-color: @fw_paper;
  color: @fw_ink;
  border-radius: 10px;
  border: 1px solid alpha(@fw_border, 0.6);
  box-shadow: 0 10px 34px {p['shadow']}, 0 2px 8px alpha(@fw_shadow, 0.45);
}}
.fw-paper.fw-flat {{
  border-radius: 0;
  border: none;
  box-shadow: none;
}}
textview.fw-editor {{
  background: transparent;
  color: @fw_ink;
  caret-color: @fw_accent;
}}
textview.fw-editor selection {{
  background-color: @fw_selection;
  color: @fw_ink;
}}
textview.fw-editor > text {{
  background: transparent;
}}
.fw-font-serif {{
  font-family: "Source Serif 4", "Noto Serif", "P052", "C059", "Georgia", "Liberation Serif", "DejaVu Serif", serif;
}}
.fw-font-sans {{
  font-family: "Inter", "Cantarell", "Noto Sans", "DejaVu Sans", sans-serif;
}}
.fw-font-mono {{
  font-family: "JetBrains Mono", "Iosevka", "Source Code Pro", "DejaVu Sans Mono", monospace;
}}
.fw-font-system {{
  font-family: inherit;
}}

/* --------------------------------------------------------------- sidebar */
.fw-sidebar {{
  background-color: @fw_sidebar;
  border-right: 1px solid alpha(@fw_border, 0.6);
}}
.fw-sidebar-header {{
  padding: 8px 10px 4px 10px;
}}
.fw-sidebar-tabs button {{
  border-radius: 8px;
  min-height: 28px;
  min-width: 28px;
  padding: 2px 6px;
  background: transparent;
}}
.fw-sidebar-tabs button:checked {{
  background-color: alpha(@fw_accent, 0.16);
  color: @fw_accent;
}}
.fw-sidebar list {{
  background: transparent;
}}
.fw-sidebar row {{
  border-radius: 8px;
  padding: 5px 8px;
  margin: 1px 6px;
}}
.fw-sidebar row:hover {{
  background-color: @fw_hover;
}}
.fw-sidebar row:selected {{
  background-color: alpha(@fw_accent, 0.16);
  color: @fw_ink;
}}
.fw-outline-h1 {{ font-weight: 700; }}
.fw-outline-h2 {{ padding-left: 8px; }}
.fw-outline-h3 {{ padding-left: 16px; }}
.fw-outline-h4 {{ padding-left: 24px; }}
.fw-outline-h5 {{ padding-left: 32px; }}
.fw-outline-h6 {{ padding-left: 40px; }}
.fw-outline-text {{
  font-size: 0.92em;
}}
.fw-sidebar-empty {{
  color: @fw_ink_dim;
  font-size: 0.9em;
  padding: 28px 18px;
}}
.fw-style-row {{
  padding: 7px 10px;
}}
.fw-style-name {{
  font-size: 0.82em;
  color: @fw_ink_dim;
}}
.fw-style-preview {{
  color: @fw_ink;
}}
.fw-style-preview-title {{
  font-size: 1.35em;
  font-weight: 800;
}}
.fw-style-preview-subtitle {{
  font-size: 1.05em;
  font-style: italic;
  color: @fw_ink_dim;
}}
.fw-style-preview-h1 {{
  font-size: 1.18em;
  font-weight: 800;
}}
.fw-style-preview-h2 {{
  font-size: 1.08em;
  font-weight: 700;
}}
.fw-style-preview-h3 {{
  font-size: 1.0em;
  font-weight: 700;
}}
.fw-style-preview-quote {{
  font-style: italic;
  color: @fw_ink_dim;
}}
.fw-style-preview-code {{
  font-family: monospace;
  font-size: 0.9em;
  background-color: @fw_code_bg;
  padding: 2px 6px;
  border-radius: 4px;
}}

/* -------------------------------------------------------------- statusbar */
.fw-statusbar {{
  background-color: @fw_toolbar;
  border-top: 1px solid alpha(@fw_border, 0.7);
  padding: 3px 10px;
  font-size: 0.82em;
  color: @fw_ink_dim;
}}
.fw-statusbar button {{
  min-height: 22px;
  min-width: 22px;
  padding: 0 4px;
  border-radius: 6px;
  background: transparent;
}}
.fw-statusbar button:hover {{
  background-color: @fw_hover;
}}
.fw-status-pill {{
  padding: 1px 8px;
  border-radius: 999px;
  background-color: alpha(@fw_accent, 0.12);
  color: @fw_accent;
}}
.fw-status-good {{
  color: @fw_ink_dim;
}}
.fw-status-modified {{
  color: @fw_accent;
  font-weight: 600;
}}

/* ---------------------------------------------------------------- findbar */
.fw-findbar {{
  background-color: @fw_bg_alt;
  border-top: 1px solid @fw_border;
  padding: 7px 10px;
}}
.fw-findbar entry {{
  border-radius: 8px;
}}
.fw-findbar button {{
  border-radius: 7px;
  min-height: 26px;
  min-width: 26px;
}}
.fw-findbar button:checked {{
  background-color: alpha(@fw_accent, 0.2);
  color: @fw_accent;
}}
.fw-find-count {{
  font-size: 0.82em;
  color: @fw_ink_dim;
  min-width: 74px;
}}

/* ------------------------------------------------------------------ misc */
.fw-badge-ai {{
  background-image: linear-gradient(135deg, #7b61ff 0%, #3fb6ff 55%, #34d399 100%);
  color: #ffffff;
  border-radius: 999px;
  padding: 3px 11px;
  font-size: 0.76em;
  font-weight: 700;
  letter-spacing: 0.4px;
}}
.fw-badge-soft {{
  background-color: alpha(@fw_accent, 0.13);
  color: @fw_accent;
  border-radius: 999px;
  padding: 2px 9px;
  font-size: 0.78em;
  font-weight: 600;
}}
.fw-welcome {{
  padding: 24px;
}}
.fw-welcome-card {{
  background-color: alpha(@fw_paper, 0.96);
  border: 1px solid alpha(@fw_border, 0.7);
  border-radius: 18px;
  padding: 34px 42px;
  box-shadow: 0 18px 50px {p['shadow']};
}}
.fw-welcome-title {{
  font-size: 2.15em;
  font-weight: 800;
  letter-spacing: -0.5px;
}}
.fw-welcome-sub {{
  font-size: 1.02em;
  color: @fw_ink_dim;
}}
.fw-welcome-chip {{
  background-color: @fw_bg_alt;
  border: 1px solid alpha(@fw_border, 0.8);
  border-radius: 999px;
  padding: 5px 11px;
  font-size: 0.84em;
  color: @fw_ink_dim;
}}
.fw-card {{
  background-color: @fw_bg_alt;
  border: 1px solid alpha(@fw_border, 0.7);
  border-radius: 12px;
  padding: 12px 14px;
}}
.fw-card-title {{
  font-size: 0.78em;
  font-weight: 700;
  letter-spacing: 0.7px;
  color: @fw_ink_dim;
}}
.fw-stat-value {{
  font-size: 1.55em;
  font-weight: 800;
}}
.fw-stat-label {{
  font-size: 0.78em;
  color: @fw_ink_dim;
}}
.fw-dim {{
  color: @fw_ink_dim;
}}
.fw-tiny {{
  font-size: 0.78em;
}}
.fw-heading {{
  font-size: 1.05em;
  font-weight: 700;
}}
.fw-progress trough {{
  min-height: 8px;
  border-radius: 999px;
  background-color: alpha(@fw_border, 0.7);
}}
.fw-progress progress {{
  min-height: 8px;
  border-radius: 999px;
  background-color: @fw_accent;
}}
.fw-theme-card {{
  border-radius: 10px;
  padding: 8px;
  border: 1px solid transparent;
}}
.fw-theme-card:hover {{
  background-color: @fw_hover;
}}
.fw-theme-card.fw-current {{
  border-color: @fw_accent;
  background-color: alpha(@fw_accent, 0.1);
}}
.fw-theme-name {{
  font-size: 0.84em;
  font-weight: 600;
}}
.fw-theme-blurb {{
  font-size: 0.72em;
  color: @fw_ink_dim;
}}
.fw-command-row {{
  padding: 8px 12px;
  border-radius: 8px;
}}
.fw-command-row:hover {{
  background-color: @fw_hover;
}}
.fw-command-title {{
  font-weight: 600;
}}
.fw-command-cat {{
  font-size: 0.76em;
  color: @fw_ink_dim;
}}
.fw-shortcut {{
  font-size: 0.74em;
  color: @fw_ink_dim;
  background-color: alpha(@fw_border, 0.5);
  border-radius: 5px;
  padding: 1px 6px;
}}
.fw-link-btn {{
  background: transparent;
  border: none;
  box-shadow: none;
  color: @fw_accent;
  padding: 0;
  min-height: 0;
}}
.fw-link-btn:hover {{
  text-decoration-line: underline;
}}
.fw-ruler {{
  background-color: @fw_bg_alt;
  border-bottom: 1px solid alpha(@fw_border, 0.6);
  min-height: 18px;
}}
.fw-pagebreak-label {{
  color: @fw_ink_dim;
}}
.fw-toast {{
  font-size: 0.9em;
}}
.fw-about-icon {{
  border-radius: 22px;
}}
.fw-shortcuts-section {{
  font-weight: 700;
  margin-top: 8px;
}}
.fw-shortcut-row {{
  padding: 5px 0;
}}
.fw-sep {{
  background-color: alpha(@fw_border, 0.8);
}}
.fw-splash {{
  background-color: @fw_bg;
}}
.fw-big-entry {{
  font-size: 1.05em;
}}
.fw-danger {{
  color: @fw_error;
}}
.fw-success {{
  color: #2ec27e;
}}
.fw-toolbar-spacer {{
  min-width: 4px;
}}
scrollbar slider {{
  background-color: alpha(@fw_ink_dim, 0.35);
  border-radius: 999px;
  min-width: 6px;
  min-height: 6px;
}}
scrollbar slider:hover {{
  background-color: alpha(@fw_accent, 0.7);
}}
.fw-formatbar scrollbar {{
  min-height: 0;
}}
"""


def _luminance(color: str) -> float:
    try:
        rgba = Gdk.RGBA()
        if not rgba.parse(color):
            return 0.5
        return 0.2126 * rgba.red + 0.7152 * rgba.green + 0.0722 * rgba.blue
    except Exception:
        return 0.5


class ThemeManager:
    """Owns the global CSS providers for all FanWord windows."""

    def __init__(self, settings) -> None:
        self.settings = settings
        self.theme = theme_by_key(settings.get("theme", "system"))
        self._provider = Gtk.CssProvider()
        self._base_provider = Gtk.CssProvider()
        self._base_loaded = False
        self._dark = False
        self._accent = settings.get("accent", "auto")
        self.style_manager = Adw.StyleManager.get_default()
        self.style_manager.connect("notify::dark", self._on_dark_changed)

    # ------------------------------------------------------------------
    def attach(self) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        if not self._base_loaded:
            css = _base_css()
            self._base_provider.load_from_data(css.encode("utf-8"))
            Gtk.StyleContext.add_provider_for_display(
                display, self._base_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            self._base_loaded = True
        Gtk.StyleContext.add_provider_for_display(
            display, self._provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
        )
        try:
            self.style_manager.set_color_scheme(self.theme.scheme)
        except Exception:
            pass
        self._dark = bool(self.style_manager.get_dark())
        self.reapply()

    def set_theme(self, key: str) -> Theme:
        self.theme = theme_by_key(key)
        self.settings.set("theme", key)
        self.style_manager.set_color_scheme(self.theme.scheme)
        self._dark = bool(self.style_manager.get_dark())
        self.reapply()
        return self.theme

    def set_accent(self, accent: str | None) -> None:
        self._accent = accent or "auto"
        self.settings.set("accent", self._accent)
        self.reapply()

    def reapply(self) -> None:
        dark = self.theme.mode == "dark" or (
            self.theme.mode == "system" and bool(self.style_manager.get_dark())
        )
        self._dark = dark
        accent = None if self._accent in (None, "", "auto") else self._accent
        css = build_css(self.theme, dark, accent)
        self._provider.load_from_data(css.encode("utf-8"))

    def _on_dark_changed(self, *_args) -> None:
        if self.theme.mode == "system":
            self.reapply()

    def palette(self) -> dict[str, str]:
        return self.theme.palette(self._dark)


def _base_css() -> str:
    path = __file__.rsplit("/", 1)[0]
    try:
        with open(f"{path}/data/style.css", "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def load_base_css() -> str:
    return _base_css()
