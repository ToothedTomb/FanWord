"""Reusable FanWord panels: the theme popover and special character picker."""

from __future__ import annotations

import unicodedata

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk

from .dialogs import PreferencesDialog, apply_background
from .themes import THEMES, THEME_ORDER


def _style(widget: Gtk.Widget, css: str) -> None:
    """Attach a tiny inline style provider (used for theme preview chips)."""
    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(css.encode("utf-8"))
        widget.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2
        )
        widget._fw_inline_style = provider
    except Exception:
        pass


# ============================================================ theme popover
class ThemePopover(Gtk.Popover):
    """A two-column theme gallery with live previews and accent colours."""

    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.set_has_arrow(True)
        self._cards: dict[str, Gtk.Button] = {}
        self._accent_buttons: dict[str, Gtk.Button] = {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        root.set_margin_top(13)
        root.set_margin_bottom(13)
        root.set_margin_start(13)
        root.set_margin_end(13)
        root.set_size_request(336, -1)

        # ------------------------------------------------------------ header
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        title = Gtk.Label(label="Appearance", xalign=0)
        title.add_css_class("fw-heading")
        subtitle = Gtk.Label(label="Pick a mood for your workspace", xalign=0)
        subtitle.add_css_class("fw-tiny")
        subtitle.add_css_class("fw-dim")
        title_box.append(title)
        title_box.append(subtitle)
        title_box.set_hexpand(True)
        header.append(title_box)
        prefs_btn = Gtk.Button(label="Preferences")
        prefs_btn.add_css_class("flat")
        prefs_btn.add_css_class("fw-link-btn")
        prefs_btn.set_valign(Gtk.Align.CENTER)
        prefs_btn.set_tooltip_text("Open appearance preferences")
        prefs_btn.connect("clicked", self._on_preferences)
        header.append(prefs_btn)
        root.append(header)

        # ------------------------------------------------------- theme grid
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_propagate_natural_height(True)
        scroller.set_max_content_height(338)
        scroller.set_min_content_height(120)
        scroller.add_css_class("fw-theme-scroll")
        grid = Gtk.Grid()
        grid.set_column_spacing(4)
        grid.set_row_spacing(4)
        grid.set_column_homogeneous(True)
        grid.set_halign(Gtk.Align.FILL)
        grid.set_hexpand(True)
        for index, key in enumerate(THEME_ORDER):
            theme = THEMES.get(key)
            if theme is None:
                continue
            card = self._build_card(theme)
            grid.attach(card, index % 2, index // 2, 1, 1)
            self._cards[key] = card
        scroller.set_child(grid)
        root.append(scroller)

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        root.append(sep)

        # ---------------------------------------------------------- accents
        accent_title = Gtk.Label(label="ACCENT COLOUR", xalign=0)
        accent_title.add_css_class("fw-section-title")
        root.append(accent_title)
        accents = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        accents.set_halign(Gtk.Align.FILL)
        accents.set_homogeneous(True)
        auto = Gtk.Button()
        auto.add_css_class("flat")
        auto.add_css_class("fw-accent-dot")
        auto.add_css_class("fw-accent-auto")
        auto.set_tooltip_text("Theme default accent")
        auto.set_valign(Gtk.Align.CENTER)
        auto.connect("clicked", self._on_accent, "auto")
        accents.append(auto)
        self._accent_buttons["auto"] = auto
        for label, value in PreferencesDialog.ACCENTS[1:]:
            if not value:
                continue
            button = Gtk.Button()
            button.add_css_class("flat")
            button.add_css_class("fw-accent-dot")
            button.set_tooltip_text(label)
            button.set_valign(Gtk.Align.CENTER)
            _style(
                button,
                f"button.fw-accent-dot {{ background-color: {value}; background-image: none;"
                f" box-shadow: none; }}",
            )
            button.connect("clicked", self._on_accent, value)
            accents.append(button)
            self._accent_buttons[value] = button
        root.append(accents)

        footer = Gtk.Label(
            label="Every theme also restyles dialogs, menus and exports.",
            xalign=0,
            wrap=True,
        )
        footer.add_css_class("fw-tiny")
        footer.add_css_class("fw-dim")
        root.append(footer)

        self.set_child(root)
        self.sync()

    # ------------------------------------------------------------- preview
    def _preview(self, theme) -> Gtk.Widget:
        dark = bool(self.window.themes._dark) if theme.mode == "system" else theme.mode == "dark"
        p = theme.palette(dark)
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        outer.set_halign(Gtk.Align.CENTER)
        outer.set_valign(Gtk.Align.CENTER)
        outer.add_css_class("fw-theme-preview")
        outer.set_size_request(68, 42)
        apply_background(outer, p.get("bg_alt", "#eeeeee"))

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        page.add_css_class("fw-theme-preview-page")
        page.set_size_request(21, 28)
        page.set_valign(Gtk.Align.CENTER)
        apply_background(page, p.get("paper", "#ffffff"))
        _style(
            page,
            "box.fw-theme-preview-page { border-radius: 3px; padding: 4px 3px;"
            " border: 1px solid alpha(@fw_border, 0.55); }",
        )
        for width, color in (
            (14, p.get("accent", "#3584e4")),
            (11, p.get("ink", "#1d1d1f")),
            (13, p.get("ink_dim", "#6f6e6b")),
        ):
            bar = Gtk.Box()
            bar.set_size_request(width, 2)
            bar.set_halign(Gtk.Align.START)
            _style(bar, f"box {{ background-color: {color}; border-radius: 1px; }}")
            page.append(bar)
        outer.append(page)

        chips = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        chips.set_valign(Gtk.Align.CENTER)
        swatch = Gtk.Box()
        swatch.set_size_request(13, 10)
        _style(swatch, f"box {{ background-color: {p.get('accent', '#3584e4')}; border-radius: 3px; }}")
        chips.append(swatch)
        swatch2 = Gtk.Box()
        swatch2.set_size_request(13, 8)
        _style(
            swatch2,
            f"box {{ background-color: {p.get('paper', '#ffffff')}; border-radius: 3px;"
            f" border: 1px solid {p.get('border', '#cccccc')}; }}",
        )
        chips.append(swatch2)
        swatch3 = Gtk.Box()
        swatch3.set_size_request(13, 4)
        _style(swatch3, f"box {{ background-color: {p.get('ink_dim', '#666666')}; border-radius: 2px; }}")
        chips.append(swatch3)
        outer.append(chips)
        return outer

    def _build_card(self, theme) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("flat")
        button.add_css_class("fw-theme-card")
        button.set_tooltip_text(theme.blurb)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.set_halign(Gtk.Align.CENTER)
        box.append(self._preview(theme))
        name = Gtk.Label(label=theme.name, xalign=0.5)
        name.add_css_class("fw-theme-name")
        name.set_ellipsize(3)  # Pango.EllipsizeMode.END
        name.set_max_width_chars(15)
        box.append(name)
        button.set_child(box)
        button.connect("clicked", self._on_theme, theme.key)
        return button

    # ------------------------------------------------------------- handlers
    def _on_theme(self, _button, key: str) -> None:
        self.window.set_theme(key)
        self.popdown()

    def _on_accent(self, _button, value: str) -> None:
        self.window.set_accent(None if value == "auto" else value)
        self.popdown()

    def _on_preferences(self, _button) -> None:
        self.popdown()
        self.window.show_preferences()

    # ----------------------------------------------------------------- sync
    def sync(self) -> None:
        current = self.window.themes.theme.key
        for key, card in self._cards.items():
            if key == current:
                card.add_css_class("fw-current")
            else:
                card.remove_css_class("fw-current")
        accent = self.window.settings.get("accent", "auto")
        if accent in (None, "", "auto"):
            accent = "auto"
        if accent not in self._accent_buttons:
            accent = "auto"
        for value, button in self._accent_buttons.items():
            if value == accent:
                button.add_css_class("fw-current")
            else:
                button.remove_css_class("fw-current")


# ====================================================== special characters
SPECIAL_CHAR_CATEGORIES: list[tuple[str, str]] = [
    ("Punctuation & Typography", "‘’“”‚„«»‹›–—―…•·†‡§¶©®™°′″¡¿"),
    ("Currency", "$¢£¤¥€₹₽₩₺₴₦₱฿"),
    ("Math & Science", "±×÷≠≈≤≥∞√∑∏∫∂∆∇πµΩαβγδθλσφω‰½⅓⅔¼¾⅛⅜⅝⅞¹²³"),
    ("Arrows", "←↑→↓↔↕⇐⇒⇔↖↗↘↙↺↻↵⇥⇧⇩➔➜"),
    ("Legal & Marks", "©®™§¶†‡№℗℠℃℉№"),
    ("Stars, Hearts & Shapes", "★☆✦✧✩✪✫✬✭✮✯✰❤♥♦♣♠♤♢♧♡■□▪▫▬▲△▶▷▼▽◀◁◆◇○●◉◎◈"),
    ("Checks & Dingbats", "✓✔✗✘☐☑☒☺☹☀☁☂☃☎✉✎✏✐⚑⚐⚡⚠♩♪♫♬"),
    ("Fractions & Numbers", "½⅓⅔¼¾⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞⅟⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉"),
]


class SpecialCharDialog(Adw.Dialog):
    """A categorised grid of symbols; picking one inserts it and closes."""

    def __init__(self, on_pick) -> None:
        super().__init__()
        self.on_pick = on_pick
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(
                title="Special Characters",
                subtitle="Click a symbol to insert it at the cursor",
            )
        )
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)
        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        header.pack_end(close_btn)
        root.append(header)

        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(8)
        content.set_margin_bottom(18)
        content.set_margin_start(18)
        content.set_margin_end(18)

        for title, chars in SPECIAL_CHAR_CATEGORIES:
            # De-duplicate while preserving order.
            seen: set[str] = set()
            unique = [c for c in chars if not (c in seen or seen.add(c))]
            section = Gtk.Label(label=title.upper(), xalign=0)
            section.add_css_class("fw-section-title")
            content.append(section)
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_homogeneous(True)
            flow.set_min_children_per_line(8)
            flow.set_max_children_per_line(12)
            flow.set_column_spacing(4)
            flow.set_row_spacing(4)
            for char in unique:
                button = Gtk.Button(label=char)
                button.add_css_class("flat")
                button.add_css_class("fw-char-btn")
                try:
                    code = f"U+{ord(char):04X}"
                    name = unicodedata.name(char, "character").title()
                    button.set_tooltip_text(f"{code} · {name}")
                except Exception:
                    pass
                button.connect("clicked", self._pick, char)
                flow.append(button)
            content.append(flow)

        scroller.set_child(content)
        root.append(scroller)
        self.set_title("Special Characters")
        self.set_content_width(610)
        self.set_content_height(590)
        self.set_child(root)

    def _pick(self, _button, char: str) -> None:
        callback = self.on_pick
        self.close()
        if callback:
            callback(char)
