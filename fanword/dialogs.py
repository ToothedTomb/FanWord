"""Dialogs and reusable widgets for FanWord."""

from __future__ import annotations

import re
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from . import __version__
from .editor_core import STYLE_LABELS, STYLE_TAGS
from .model import (
    DEFAULT_METADATA,
    DEFAULT_PAGE,
    PAGE_SIZE_LABELS,
    PAGE_SIZES,
    page_dimensions,
)

PAGE_ORDER = ["A4", "A5", "A3", "B5", "Letter", "Legal", "Executive", "Tabloid"]

PRESET_TEXT_COLORS = [
    "#1d1d1f",
    "#5e5c58",
    "#6f6e6b",
    "#c01c28",
    "#e66100",
    "#986a44",
    "#2ec27e",
    "#1c71d8",
    "#3584e4",
    "#7c5cff",
    "#9141ac",
    "#ffffff",
]
PRESET_HIGHLIGHTS = [
    "#ffe27a",
    "#ffbe6f",
    "#f8a5a5",
    "#ffc2dd",
    "#d6c2ff",
    "#a8e0ff",
    "#b8f0c0",
    "#f6d5c0",
    "#e0e0e0",
    "#ffffff",
]


# ----------------------------------------------------------------- helpers
def hex_to_rgba(value: str | None) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if value:
        try:
            rgba.parse(value)
        except Exception:
            rgba.parse("#1d1d1f")
    else:
        rgba.parse("#1d1d1f")
    return rgba


def rgba_to_hex(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, round(rgba.red * 255)))
    g = max(0, min(255, round(rgba.green * 255)))
    b = max(0, min(255, round(rgba.blue * 255)))
    return f"#{r:02x}{g:02x}{b:02x}"


def apply_background(widget: Gtk.Widget, color: str | None) -> None:
    old = getattr(widget, "_fw_bg_provider", None)
    if old is not None:
        try:
            widget.get_style_context().remove_provider(old)
        except Exception:
            pass
    provider = Gtk.CssProvider()
    css = f"* {{ background-color: {color}; }}" if color else "* { background-color: transparent; }"
    try:
        provider.load_from_data(css.encode("utf-8"))
        # Above the theme provider (USER) so palette swatches and previews are
        # not overridden by the global theme/base stylesheet rules.
        widget.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        widget._fw_bg_provider = provider
    except Exception:
        pass



def esc_markup(text) -> str:
    """Escape plain text for libadwaita rows/groups, whose titles parse Pango markup."""
    return GLib.markup_escape_text(str(text if text is not None else ""))

def normalize_url(raw: str) -> str:
    url = (raw or "").strip()
    if not url:
        return ""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url):
        return url
    if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", url):
        return "mailto:" + url
    if url.startswith(("/", "./", "../", "~")):
        try:
            return Path(url).expanduser().resolve().as_uri()
        except Exception:
            return url
    return "https://" + url


def make_dialog(
    title: str,
    subtitle: str,
    body: Gtk.Widget,
    actions: list[tuple[str, object, str]] | None = None,
    width: int = 560,
    height: int = 620,
) -> Adw.Dialog:
    dialog = Adw.Dialog()
    dialog.set_title(title)
    dialog.set_content_width(width)
    dialog.set_content_height(height)
    toolbar = Adw.ToolbarView()
    header = Adw.HeaderBar()
    header.set_title_widget(Adw.WindowTitle(title=title, subtitle=subtitle or ""))
    toolbar.add_top_bar(header)
    toolbar.set_content(body)
    if actions:
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_halign(Gtk.Align.END)
        footer.add_css_class("fw-dialog-actions")
        for label, callback, css in actions:
            button = Gtk.Button(label=label)
            if css:
                button.add_css_class(css)
            button.connect("clicked", lambda _b, cb=callback: cb())
            footer.append(button)
        toolbar.add_bottom_bar(footer)
    dialog.set_child(toolbar)
    return dialog


def adopt_dialog_child(target, inner) -> None:
    """Move the toolbar built by make_dialog() into a subclassed dialog."""
    child = inner.get_child()
    if child is not None:
        try:
            inner.set_child(None)
        except Exception:
            pass
        if child.get_parent() is not None:
            try:
                child.unparent()
            except Exception:
                pass
        target.set_child(child)
    target._inner = inner


def confirm_dialog(parent, heading, body, action_label, on_confirm, appearance=None) -> None:
    alert = Adw.AlertDialog()
    alert.set_heading(heading)
    alert.set_body(body)
    alert.add_response("cancel", "Cancel")
    alert.add_response("confirm", action_label)
    alert.set_close_response("cancel")
    alert.set_default_response("confirm")
    try:
        alert.set_response_appearance(
            "confirm", appearance or Adw.ResponseAppearance.DESTRUCTIVE
        )
    except Exception:
        pass

    def finished(dialog, result):
        try:
            response = dialog.choose_finish(result)
        except Exception:
            return
        if response == "confirm":
            on_confirm()

    alert.choose(parent, None, finished)


def _entry_row(title: str, text: str = "", placeholder: str = "") -> Adw.EntryRow:
    row = Adw.EntryRow()
    row.set_title(esc_markup(title))
    try:
        row.set_show_apply_button(False)
    except Exception:
        pass
    if placeholder:
        try:
            row.set_tooltip_text(placeholder)
        except Exception:
            pass
    row.set_text(text)
    return row


def _spin_row(
    title: str,
    value: float,
    lower: float,
    upper: float,
    step: float,
    digits: int = 2,
) -> Adw.SpinRow:
    adjustment = Gtk.Adjustment(
        lower=lower, upper=upper, step_increment=step, page_increment=step * 4, value=value
    )
    row = Adw.SpinRow(adjustment=adjustment, climb_rate=step, digits=digits)
    row.set_title(esc_markup(title))
    row.set_numeric(True)
    return row


def _combo_row(title: str, options: list[str], selected: int = 0) -> Adw.ComboRow:
    row = Adw.ComboRow()
    row.set_title(esc_markup(title))
    row.set_model(Gtk.StringList.new(options))
    row.set_selected(max(0, min(selected, len(options) - 1)))
    return row


# ============================================================ colour picker
class ColorPickerButton(Gtk.MenuButton):
    def __init__(
        self,
        glyph: str,
        title: str,
        presets: list[str],
        callback,
        reset_label: str = "Default colour",
        glyph_css: str = "",
    ) -> None:
        super().__init__()
        self._callback = callback
        self._updating = False
        self.add_css_class("flat")
        self.set_tooltip_text(title)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        glyph_label = Gtk.Label(label=glyph)
        glyph_label.add_css_class("fw-tb-glyph")
        if glyph_css:
            glyph_label.add_css_class(glyph_css)
        self._bar = Gtk.Box()
        self._bar.set_size_request(15, 3)
        self._bar.set_halign(Gtk.Align.CENTER)
        self._bar.add_css_class("fw-tb-swatch")
        box.append(glyph_label)
        box.append(self._bar)
        self.set_child(box)

        popover = Gtk.Popover()
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(12)
        content.set_margin_end(12)
        heading = Gtk.Label(label=title, xalign=0)
        heading.add_css_class("fw-tiny")
        heading.add_css_class("fw-dim")
        content.append(heading)
        flow = Gtk.FlowBox()
        flow.set_max_children_per_line(6)
        flow.set_min_children_per_line(6)
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_column_spacing(5)
        flow.set_row_spacing(5)
        for color in presets:
            swatch = Gtk.Button()
            swatch.add_css_class("fw-swatch")
            swatch.set_tooltip_text(color)
            swatch.set_child(Gtk.Box())
            apply_background(swatch, color)
            swatch.connect("clicked", lambda _b, c=color: self._choose(c))
            flow.append(swatch)
        content.append(flow)
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        content.append(sep)
        custom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dialog = Gtk.ColorDialog()
        try:
            dialog.set_with_alpha(False)
        except Exception:
            pass
        self._custom = Gtk.ColorDialogButton.new(dialog)
        self._custom.set_rgba(hex_to_rgba("#1d1d1f"))
        self._custom.set_tooltip_text("Pick a custom colour")
        self._custom.connect("notify::rgba", self._on_custom)
        label = Gtk.Label(label="Custom colour…", xalign=0)
        label.set_hexpand(True)
        custom_row.append(self._custom)
        custom_row.append(label)
        content.append(custom_row)
        reset = Gtk.Button(label=reset_label)
        reset.add_css_class("flat")
        reset.connect("clicked", lambda _b: self._choose(None))
        content.append(reset)
        popover.set_child(content)
        self.set_popover(popover)
        self.set_color(None)

    def set_color(self, color: str | None) -> None:
        self._updating = True
        try:
            apply_background(self._bar, color or "#00000000")
            self._custom.set_rgba(hex_to_rgba(color or "#1d1d1f"))
        finally:
            self._updating = False

    def _choose(self, color: str | None) -> None:
        self.set_color(color)
        try:
            self.get_popover().popdown()
        except Exception:
            pass
        if self._callback:
            self._callback(color)

    def _on_custom(self, button, _pspec) -> None:
        if self._updating:
            return
        rgba = button.get_rgba()
        color = rgba_to_hex(rgba)
        self.set_color(color)
        try:
            self.get_popover().popdown()
        except Exception:
            pass
        if self._callback:
            self._callback(color)


# ================================================================== findbar
class FindBar(Gtk.Box):
    def __init__(self, editor, on_close=None, on_notify=None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.editor = editor
        self._on_close = on_close
        self._on_notify = on_notify
        self.add_css_class("fw-findbar")
        self.set_visible(False)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        outer.set_margin_top(7)
        outer.set_margin_bottom(8)
        outer.set_margin_start(12)
        outer.set_margin_end(12)

        first = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text("Find in document")
        self.entry.set_hexpand(True)
        self.entry.set_size_request(240, -1)
        first.append(self.entry)

        self.case_btn = Gtk.ToggleButton(label="Aa")
        self.case_btn.set_tooltip_text("Match case")
        self.case_btn.add_css_class("flat")
        self.word_btn = Gtk.ToggleButton(label="ab")
        self.word_btn.set_tooltip_text("Whole words only")
        self.word_btn.add_css_class("flat")
        self.regex_btn = Gtk.ToggleButton(label=".*")
        self.regex_btn.set_tooltip_text("Regular expression")
        self.regex_btn.add_css_class("flat")
        for button in (self.case_btn, self.word_btn, self.regex_btn):
            first.append(button)

        self.count_label = Gtk.Label(label="")
        self.count_label.add_css_class("fw-find-count")
        self.count_label.set_width_chars(9)
        first.append(self.count_label)

        prev_btn = Gtk.Button.new_from_icon_name("go-up-symbolic")
        prev_btn.set_tooltip_text("Previous match (Shift+Enter)")
        prev_btn.add_css_class("flat")
        next_btn = Gtk.Button.new_from_icon_name("go-down-symbolic")
        next_btn.set_tooltip_text("Next match (Enter)")
        next_btn.add_css_class("flat")
        self.replace_toggle = Gtk.ToggleButton()
        self.replace_toggle.set_child(Gtk.Image.new_from_icon_name("edit-find-replace-symbolic"))
        self.replace_toggle.set_tooltip_text("Show replace")
        self.replace_toggle.add_css_class("flat")
        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic")
        close_btn.set_tooltip_text("Close find bar (Esc)")
        close_btn.add_css_class("flat")
        for button in (prev_btn, next_btn, self.replace_toggle, close_btn):
            first.append(button)
        outer.append(first)

        self.replace_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.replace_row.set_margin_start(2)
        spacer = Gtk.Box()
        spacer.set_size_request(2, -1)
        self.replace_row.append(spacer)
        self.replace_entry = Gtk.Entry()
        self.replace_entry.set_placeholder_text("Replace with…")
        self.replace_entry.set_hexpand(True)
        self.replace_entry.add_css_class("fw-replace-entry")
        self.replace_row.append(self.replace_entry)
        replace_btn = Gtk.Button(label="Replace")
        replace_btn.add_css_class("flat")
        replace_all_btn = Gtk.Button(label="Replace All")
        replace_all_btn.add_css_class("flat")
        self.replace_row.append(replace_btn)
        self.replace_row.append(replace_all_btn)
        self.replace_row.set_visible(False)
        outer.append(self.replace_row)
        self.append(outer)

        # signals
        self.entry.connect("search-changed", lambda _e: self._sync_search(True))
        self.entry.connect("activate", lambda _e: self._find_next())
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_entry_key)
        self.entry.add_controller(keys)
        self.replace_entry.connect("activate", lambda _e: self._replace_current())
        self.case_btn.connect("toggled", lambda _b: self._sync_search(True))
        self.word_btn.connect("toggled", lambda _b: self._sync_search(True))
        self.regex_btn.connect("toggled", lambda _b: self._sync_search(True))
        prev_btn.connect("clicked", lambda _b: self._find_previous())
        next_btn.connect("clicked", lambda _b: self._find_next())
        self.replace_toggle.connect("toggled", lambda b: self._toggle_replace(b))
        close_btn.connect("clicked", lambda _b: self.close())
        replace_btn.connect("clicked", lambda _b: self._replace_current())
        replace_all_btn.connect("clicked", lambda _b: self._replace_all())
        self.editor.connect("search-changed", self._on_search_changed)

    # ------------------------------------------------------------ show/hide
    def open(self, replace: bool = False, seed: str | None = None) -> None:
        self.set_visible(True)
        if seed is not None:
            self.entry.set_text(seed)
        if replace:
            self.replace_toggle.set_active(True)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)
        if self.entry.get_text():
            self._sync_search(True)

    def close(self) -> None:
        self.set_visible(False)
        self.editor.clear_search()
        self.count_label.set_label("")
        if self._on_close:
            self._on_close()

    def _toggle_replace(self, button) -> None:
        self.replace_row.set_visible(button.get_active())
        if button.get_active():
            self.replace_entry.grab_focus()

    def _on_entry_key(self, _controller, keyval, _keycode, state) -> bool:
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if shift:
                self._find_previous()
            else:
                self._find_next()
            return True
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _sync_search(self, jump: bool = True) -> None:
        query = self.entry.get_text()
        if not query:
            self.editor.set_search("")
            self.count_label.set_label("")
            return
        count = self.editor.set_search(
            query,
            case=self.case_btn.get_active(),
            word=self.word_btn.get_active(),
            regex=self.regex_btn.get_active(),
        )
        if count > 0 and jump:
            self.editor.find_next()
        elif count == 0:
            self._on_search_changed(self.editor, self.editor.search_state())

    def _on_search_changed(self, _editor, state: dict) -> None:
        if not self.get_visible():
            return
        if not self.entry.get_text():
            self.count_label.set_label("")
            return
        error = state.get("error")
        if error:
            self.count_label.set_label("Bad pattern")
            self.count_label.set_tooltip_text(error)
            return
        self.count_label.set_tooltip_text(None)
        count = state.get("count", 0)
        if count == 0:
            self.count_label.set_label("No results")
        else:
            self.count_label.set_label(f"{state.get('index', 0) + 1} of {count}")

    def _find_next(self) -> None:
        if self.entry.get_text() and not self.editor.find_next():
            self._on_search_changed(self.editor, self.editor.search_state())

    def _find_previous(self) -> None:
        if self.entry.get_text():
            self.editor.find_previous()

    def _replace_current(self) -> None:
        if not self.entry.get_text():
            return
        replacement = self.replace_entry.get_text()
        if self.editor.replace_current(replacement):
            self.editor.find_next()
            self._on_search_changed(self.editor, self.editor.search_state())

    def _replace_all(self) -> None:
        if not self.entry.get_text():
            return
        replacement = self.replace_entry.get_text()
        count = self.editor.replace_all(replacement)
        if self._on_notify:
            if count:
                self._on_notify(f"Replaced {count} occurrence{'s' if count != 1 else ''}")
            else:
                self._on_notify("Nothing to replace")
        self._on_search_changed(self.editor, self.editor.search_state())


# ===================================================== document properties
class DocumentPropertiesDialog(Adw.Dialog):
    FIELDS = [
        ("title", "Title", "Document title"),
        ("subject", "Subject", "What is this document about?"),
        ("author", "Author", "Your name"),
        ("company", "Company", "Organisation (optional)"),
        ("manager", "Manager", "Manager (optional)"),
        ("category", "Category", "e.g. Report, Essay, Proposal"),
        ("keywords", "Keywords", "Comma-separated keywords"),
        ("comments", "Description", "Short description or comments"),
        ("language", "Language", "en-US"),
    ]

    def __init__(self, document, stats: dict, on_apply) -> None:
        super().__init__()
        self.document = document
        self.on_apply = on_apply
        self.entries: dict[str, Adw.EntryRow] = {}

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title="General",
            description="Stored in the document and used in exports and PDF metadata.",
        )
        for key, title, placeholder in self.FIELDS:
            row = _entry_row(title, document.metadata.get(key, ""), placeholder)
            self.entries[key] = row
            group.add(row)
        page.add(group)

        info_group = Adw.PreferencesGroup(title="At a glance")
        items = [
            ("Created", (document.metadata.get("created") or "—").replace("T", "  ")),
            ("Modified", (document.metadata.get("modified") or "—").replace("T", "  ")),
            (
                "Statistics",
                f"{stats.get('words', 0)} words · {stats.get('chars', 0)} characters · "
                f"{stats.get('paragraphs', 0)} paragraphs · {stats.get('pages', 1)} page(s)",
            ),
            ("File", document.file_label()),
        ]
        for title, value in items:
            row = Adw.ActionRow()
            row.set_title(esc_markup(title))
            row.set_subtitle(esc_markup(value))
            row.add_css_class("property")
            info_group.add(row)
        page.add(info_group)

        dialog = make_dialog(
            "Document Properties",
            "Title, author and export metadata",
            page,
            actions=[
                ("Cancel", self.close, "flat"),
                ("Apply", self._apply, "suggested-action"),
            ],
            width=580,
            height=660,
        )
        self.set_title("Document Properties")
        self.set_content_width(580)
        self.set_content_height(660)
        adopt_dialog_child(self, dialog)

    def _apply(self) -> None:
        for key, row in self.entries.items():
            self.document.metadata[key] = row.get_text().strip()
        self.document.mark_modified()
        self.close()
        if self.on_apply:
            self.on_apply()


# ============================================================== page setup
class PageSetupDialog(Adw.Dialog):
    def __init__(self, document, on_apply) -> None:
        super().__init__()
        self.document = document
        self.on_apply = on_apply
        page = document.page

        prefs = Adw.PreferencesPage()

        # Paper group
        paper_group = Adw.PreferencesGroup(title="Paper")
        size_name = str(page.get("size", "A4"))
        if size_name not in PAGE_ORDER:
            size_name = "A4"
        self.size_row = _combo_row(
            "Paper size", [PAGE_SIZE_LABELS[k] for k in PAGE_ORDER], PAGE_ORDER.index(size_name)
        )
        self.orientation_row = _combo_row(
            "Orientation",
            ["Portrait", "Landscape"],
            1 if str(page.get("orientation", "portrait")) == "landscape" else 0,
        )
        self.summary_row = Adw.ActionRow()
        self.summary_row.set_title("Page preview")
        self.summary_row.set_subtitle("")
        paper_group.add(self.size_row)
        paper_group.add(self.orientation_row)
        paper_group.add(self.summary_row)
        prefs.add(paper_group)

        # Margins
        margins_group = Adw.PreferencesGroup(
            title="Margins", description="Measured in inches (1 in = 2.54 cm = 72 pt)."
        )
        self.margin_rows: dict[str, Adw.SpinRow] = {}
        for key, title in (
            ("margin_top", "Top"),
            ("margin_bottom", "Bottom"),
            ("margin_left", "Left"),
            ("margin_right", "Right"),
        ):
            value = float(page.get(key, 72.0)) / 72.0
            row = _spin_row(f"{title} margin (in)", value, 0.0, 4.0, 0.05, 2)
            self.margin_rows[key] = row
            margins_group.add(row)
        prefs.add(margins_group)

        # Header & footer
        hf_group = Adw.PreferencesGroup(
            title="Header &amp; Footer",
            description="Tokens: {page}, {pages}, {title}, {date}. Leave blank to hide.",
        )
        self.hf_rows: dict[str, Adw.EntryRow] = {}
        for key, title in (
            ("header_left", "Header — left"),
            ("header_center", "Header — centre"),
            ("header_right", "Header — right"),
            ("footer_left", "Footer — left"),
            ("footer_center", "Footer — centre"),
            ("footer_right", "Footer — right"),
        ):
            row = _entry_row(title, str(page.get(key, "") or ""))
            self.hf_rows[key] = row
            hf_group.add(row)
        prefs.add(hf_group)

        self.size_row.connect("notify::selected", lambda *_a: self._update_summary())
        self.orientation_row.connect("notify::selected", lambda *_a: self._update_summary())
        self._update_summary()

        inner = make_dialog(
            "Page Setup",
            "Paper size, orientation, margins & running text",
            prefs,
            actions=[
                ("Cancel", self.close, "flat"),
                ("Apply", self._apply, "suggested-action"),
            ],
            width=580,
            height=700,
        )
        self.set_content_width(580)
        self.set_content_height(700)
        adopt_dialog_child(self, inner)

    def _current_page(self) -> dict:
        candidate = {
            "size": PAGE_ORDER[max(0, self.size_row.get_selected())],
            "orientation": "landscape" if self.orientation_row.get_selected() == 1 else "portrait",
        }
        return candidate

    def _update_summary(self) -> None:
        candidate = self._current_page()
        width, height = page_dimensions(candidate)
        mm_w, mm_h = width * 25.4 / 72.0, height * 25.4 / 72.0
        orient = "Landscape" if candidate["orientation"] == "landscape" else "Portrait"
        self.summary_row.set_subtitle(
            f"{candidate['size']} · {mm_w:.1f} × {mm_h:.1f} mm · {orient} "
            f"({width:.0f} × {height:.0f} pt)"
        )

    def _apply(self) -> None:
        candidate = self._current_page()
        width, height = page_dimensions(candidate)
        margins = {key: float(row.get_value()) * 72.0 for key, row in self.margin_rows.items()}
        min_content = 72.0
        if margins["margin_left"] + margins["margin_right"] > width - min_content:
            scale = max(0.0, (width - min_content) / max(1.0, margins["margin_left"] + margins["margin_right"]))
            margins["margin_left"] *= scale
            margins["margin_right"] *= scale
        if margins["margin_top"] + margins["margin_bottom"] > height - min_content:
            scale = max(0.0, (height - min_content) / max(1.0, margins["margin_top"] + margins["margin_bottom"]))
            margins["margin_top"] *= scale
            margins["margin_bottom"] *= scale
        self.document.page.update(candidate)
        for key, value in margins.items():
            self.document.page[key] = round(value, 2)
        for key, row in self.hf_rows.items():
            self.document.page[key] = row.get_text()
        self.document.mark_modified()
        self.close()
        if self.on_apply:
            self.on_apply()


# ============================================================== paragraph
class ParagraphDialog(Adw.Dialog):
    ALIGN_OPTIONS = ["Left", "Centre", "Right", "Justify"]
    ALIGN_VALUES = ["align-left", "align-center", "align-right", "align-justify"]

    def __init__(self, pf: dict, alignment: str, on_apply) -> None:
        super().__init__()
        self.on_apply = on_apply
        prefs = Adw.PreferencesPage()

        general = Adw.PreferencesGroup(
            title="Spacing &amp; Alignment",
            description="Values apply to every paragraph touched by the selection.",
        )
        self.align_row = _combo_row(
            "Alignment",
            self.ALIGN_OPTIONS,
            self.ALIGN_VALUES.index(alignment) if alignment in self.ALIGN_VALUES else 0,
        )
        self.spacing_row = _spin_row(
            "Line spacing", float(pf.get("spacing", 1.0)), 0.6, 4.0, 0.05, 2
        )
        self.before_row = _spin_row(
            "Space before (in)", float(pf.get("before", 0)) / 96.0, 0.0, 3.0, 0.05, 2
        )
        self.after_row = _spin_row(
            "Space after (in)", float(pf.get("after", 0)) / 96.0, 0.0, 3.0, 0.05, 2
        )
        general.add(self.align_row)
        general.add(self.spacing_row)
        general.add(self.before_row)
        general.add(self.after_row)
        prefs.add(general)

        indent = Adw.PreferencesGroup(title="Indentation", description="Measured in inches.")
        self.left_row = _spin_row(
            "Left indent (in)", float(pf.get("left", 0)) / 96.0, 0.0, 4.0, 0.05, 2
        )
        self.right_row = _spin_row(
            "Right indent (in)", float(pf.get("right", 0)) / 96.0, 0.0, 4.0, 0.05, 2
        )
        self.first_row = _spin_row(
            "First line (in)", float(pf.get("first", 0)) / 96.0, -2.0, 4.0, 0.05, 2
        )
        indent.add(self.left_row)
        indent.add(self.right_row)
        indent.add(self.first_row)
        prefs.add(indent)

        inner = make_dialog(
            "Paragraph",
            "Spacing, alignment and indentation",
            prefs,
            actions=[
                ("Reset", self._reset, "flat"),
                ("Cancel", self.close, "flat"),
                ("Apply", self._apply, "suggested-action"),
            ],
            width=560,
            height=650,
        )
        self.set_content_width(560)
        self.set_content_height(650)
        adopt_dialog_child(self, inner)

    def _reset(self) -> None:
        self.align_row.set_selected(0)
        self.spacing_row.set_value(1.0)
        self.before_row.set_value(0.0)
        self.after_row.set_value(0.0)
        self.left_row.set_value(0.0)
        self.right_row.set_value(0.0)
        self.first_row.set_value(0.0)

    def _apply(self) -> None:
        values = {
            "alignment": self.ALIGN_VALUES[max(0, self.align_row.get_selected())],
            "left": int(round(self.left_row.get_value() * 96)),
            "right": int(round(self.right_row.get_value() * 96)),
            "first": int(round(self.first_row.get_value() * 96)),
            "before": int(round(self.before_row.get_value() * 96)),
            "after": int(round(self.after_row.get_value() * 96)),
            "spacing": round(float(self.spacing_row.get_value()), 2),
        }
        self.close()
        if self.on_apply:
            self.on_apply(values)


# ============================================================ table insert
class TableInsertDialog(Adw.Dialog):
    def __init__(self, on_apply, default_rows: int = 3, default_cols: int = 3) -> None:
        super().__init__()
        self.on_apply = on_apply
        prefs = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title="New table",
            description="You can edit cells, add rows or remove columns at any time from the table dialog.",
        )
        self.rows_row = _spin_row("Rows", default_rows, 1, 30, 1, 0)
        self.cols_row = _spin_row("Columns", default_cols, 1, 12, 1, 0)
        self.header_row = Adw.SwitchRow()
        self.header_row.set_title("Header row")
        self.header_row.set_subtitle("Bold first row with a shaded background")
        self.header_row.set_active(True)
        group.add(self.rows_row)
        group.add(self.cols_row)
        group.add(self.header_row)
        prefs.add(group)
        inner = make_dialog(
            "Insert Table",
            "Choose the size of your table",
            prefs,
            actions=[
                ("Cancel", self.close, "flat"),
                ("Insert Table", self._apply, "suggested-action"),
            ],
            width=520,
            height=440,
        )
        self.set_content_width(520)
        self.set_content_height(440)
        adopt_dialog_child(self, inner)

    def _apply(self) -> None:
        rows = int(self.rows_row.get_value())
        cols = int(self.cols_row.get_value())
        header = bool(self.header_row.get_active())
        self.close()
        if self.on_apply:
            self.on_apply(rows, cols, header)


# ============================================================== table edit
class TableEditDialog(Adw.Dialog):
    def __init__(self, table: dict, on_apply, on_delete) -> None:
        super().__init__()
        self.table = table
        self.on_apply = on_apply
        self.on_delete = on_delete
        data = [list(row) for row in table.get("data") or [[""]]]
        self.cols = max(1, max(len(row) for row in data)) if data else 1
        self.rows = max(1, len(data))
        self.data = [
            [str(cell) for cell in row] + [""] * (self.cols - len(row)) for row in data
        ]
        if not self.data:
            self.data = [[""] * self.cols]
        self.header = bool(table.get("header", True))
        self.entries: dict[tuple[int, int], Gtk.Entry] = {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="Edit Table", subtitle="Click a cell to edit its contents"))
        root.append(header)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.set_margin_top(10)
        toolbar.set_margin_bottom(8)
        toolbar.set_margin_start(16)
        toolbar.set_margin_end(16)

        def tool_button(label: str, callback, tooltip: str) -> Gtk.Button:
            button = Gtk.Button(label=label)
            button.add_css_class("flat")
            button.set_tooltip_text(tooltip)
            button.connect("clicked", lambda _b: callback())
            toolbar.append(button)
            return button

        tool_button("＋ Row", self._add_row, "Add a row at the bottom")
        tool_button("＋ Column", self._add_column, "Add a column on the right")
        tool_button("－ Row", self._remove_row, "Remove the last row")
        tool_button("－ Column", self._remove_column, "Remove the last column")
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)
        header_label = Gtk.Label(label="Header row")
        header_label.add_css_class("fw-dim")
        self.header_switch = Gtk.Switch()
        self.header_switch.set_active(self.header)
        self.header_switch.set_valign(Gtk.Align.CENTER)
        toolbar.append(header_label)
        toolbar.append(self.header_switch)
        root.append(toolbar)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_vexpand(True)
        self.scroller.set_hexpand(True)
        self.scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_min_content_height(160)
        self.scroller.set_max_content_height(340)
        self.grid = Gtk.Grid()
        self.grid.set_row_spacing(5)
        self.grid.set_column_spacing(5)
        self.grid.add_css_class("fw-table-grid")
        self.grid.set_halign(Gtk.Align.CENTER)
        self.scroller.set_child(self.grid)
        root.append(self.scroller)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("fw-dialog-actions")
        delete_btn = Gtk.Button(label="Delete Table")
        delete_btn.add_css_class("flat")
        delete_btn.add_css_class("fw-danger")
        delete_btn.connect("clicked", lambda _b: self._delete())
        footer.append(delete_btn)
        spacer2 = Gtk.Box()
        spacer2.set_hexpand(True)
        footer.append(spacer2)
        cancel = Gtk.Button(label="Cancel")
        cancel.add_css_class("flat")
        cancel.connect("clicked", lambda _b: self.close())
        apply = Gtk.Button(label="Apply")
        apply.add_css_class("suggested-action")
        apply.connect("clicked", lambda _b: self._apply())
        footer.append(cancel)
        footer.append(apply)
        root.append(footer)

        self.set_title("Edit Table")
        self.set_content_width(640)
        self.set_content_height(540)
        self.set_child(root)
        self._rebuild()

    def _rebuild(self) -> None:
        while True:
            child = self.grid.get_first_child()
            if child is None:
                break
            self.grid.remove(child)
        self.entries = {}
        for r in range(self.rows):
            for c in range(self.cols):
                entry = Gtk.Entry()
                entry.set_text(self.data[r][c])
                entry.set_width_chars(9)
                entry.set_max_width_chars(16)
                entry.set_hexpand(True)
                entry.add_css_class("fw-entry-cell")
                entry.connect("changed", self._on_cell_changed, r, c)
                self.grid.attach(entry, c, r, 1, 1)
                self.entries[(r, c)] = entry

    def _on_cell_changed(self, entry, r: int, c: int) -> None:
        if 0 <= r < len(self.data) and 0 <= c < len(self.data[r]):
            self.data[r][c] = entry.get_text()

    def _add_row(self) -> None:
        if self.rows >= 60:
            return
        self.data.append([""] * self.cols)
        self.rows += 1
        self._rebuild()

    def _add_column(self) -> None:
        if self.cols >= 16:
            return
        for row in self.data:
            row.append("")
        self.cols += 1
        self._rebuild()

    def _remove_row(self) -> None:
        if self.rows <= 1:
            return
        self.data.pop()
        self.rows -= 1
        self._rebuild()

    def _remove_column(self) -> None:
        if self.cols <= 1:
            return
        for row in self.data:
            row.pop()
        self.cols -= 1
        self._rebuild()

    def _collect(self) -> list[list[str]]:
        return [
            [str(cell).replace("\t", " ").replace("\n", " ") for cell in row]
            for row in self.data
        ]

    def _apply(self) -> None:
        data = self._collect()
        header = bool(self.header_switch.get_active())
        self.close()
        if self.on_apply:
            self.on_apply(data, header)

    def _delete(self) -> None:
        self.close()
        if self.on_delete:
            self.on_delete()


# =================================================================== link
class LinkDialog(Adw.Dialog):
    def __init__(self, has_selection: bool, selected_text: str, on_apply) -> None:
        super().__init__()
        self.on_apply = on_apply
        prefs = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title="Link",
            description=(
                "The selected text will become a link."
                if has_selection
                else "Enter a URL and optional display text. Press Ctrl+Click in the editor to open it."
            ),
        )
        self.url_row = _entry_row("URL", "", "https://example.com")
        self.text_row = _entry_row("Display text", selected_text, "Text shown in the document")
        self.text_row.set_sensitive(not has_selection)
        group.add(self.url_row)
        group.add(self.text_row)
        prefs.add(group)
        inner = make_dialog(
            "Insert Link",
            "Connect your text to the web",
            prefs,
            actions=[
                ("Cancel", self.close, "flat"),
                ("Insert Link", self._apply, "suggested-action"),
            ],
            width=520,
            height=400,
        )
        self.set_content_width(520)
        self.set_content_height(400)
        adopt_dialog_child(self, inner)
        self.url_row.connect("entry-activated", lambda _r: self._apply())
        self.text_row.connect("entry-activated", lambda _r: self._apply())

    def _apply(self) -> None:
        url = normalize_url(self.url_row.get_text())
        if not url:
            return
        text = self.text_row.get_text().strip()
        self.close()
        if self.on_apply:
            self.on_apply(url, text if self.text_row.get_sensitive() else None)


# ============================================================== image size
class ImageSizeDialog(Adw.Dialog):
    def __init__(
        self,
        width: float,
        height: float,
        natural_width: int,
        natural_height: int,
        max_width: float,
        on_apply,
    ) -> None:
        super().__init__()
        self.on_apply = on_apply
        self.natural_width = max(1.0, float(natural_width))
        self.natural_height = max(1.0, float(natural_height))
        self.max_width = max(24.0, float(max_width))
        self.ratio = self.natural_height / self.natural_width
        self.max_height = max(24.0 * self.ratio, self.max_width * self.ratio)
        self._updating = False

        current_width = max(24.0, min(float(width), self.max_width))
        current_height = current_width * self.ratio
        percent = current_width / self.natural_width * 100.0
        min_percent = max(1.0, 24.0 / self.natural_width * 100.0)
        max_percent = max(min_percent + 1.0, self.max_width / self.natural_width * 100.0)

        prefs = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title="Image size",
            description=(
                "Sizes are in pixels at 100% zoom. The aspect ratio stays locked so the "
                "image never looks squashed."
            ),
        )
        self.width_row = _spin_row(
            "Width (pixels)", current_width, 24.0, self.max_width, 5.0, 0
        )
        self.height_row = _spin_row(
            "Height (pixels)",
            current_height,
            24.0 * self.ratio,
            self.max_height,
            5.0,
            0,
        )
        self.percent_row = _spin_row(
            "Scale (% of original)", percent, min_percent, max_percent, 5.0, 0
        )
        group.add(self.width_row)
        group.add(self.height_row)
        group.add(self.percent_row)
        prefs.add(group)

        info_group = Adw.PreferencesGroup(title="Original")
        info_row = Adw.ActionRow()
        info_row.set_title(
            f"{int(round(self.natural_width))} × {int(round(self.natural_height))} pixels"
        )
        info_row.set_subtitle(
            f"Largest width that fits the page: {int(round(self.max_width))} pixels"
        )
        info_row.add_css_class("property")
        info_group.add(info_row)
        prefs.add(info_group)

        self.width_row.connect("notify::value", self._on_width_changed)
        self.height_row.connect("notify::value", self._on_height_changed)
        self.percent_row.connect("notify::value", self._on_percent_changed)

        inner = make_dialog(
            "Image Size",
            "Resize without losing quality — the original image is kept",
            prefs,
            actions=[
                ("Cancel", self.close, "flat"),
                ("Apply Size", self._apply, "suggested-action"),
            ],
            width=480,
            height=500,
        )
        self.set_title("Image Size")
        self.set_content_width(480)
        self.set_content_height(500)
        adopt_dialog_child(self, inner)

    def _set_values(self, width: float | None, height: float | None, percent: float | None) -> None:
        self._updating = True
        try:
            if width is not None:
                self.width_row.set_value(width)
            if height is not None:
                self.height_row.set_value(height)
            if percent is not None:
                self.percent_row.set_value(percent)
        finally:
            self._updating = False

    def _on_width_changed(self, row, _pspec) -> None:
        if self._updating:
            return
        width = max(24.0, min(float(row.get_value()), self.max_width))
        self._set_values(
            width,
            width * self.ratio,
            width / self.natural_width * 100.0,
        )

    def _on_height_changed(self, row, _pspec) -> None:
        if self._updating:
            return
        height = max(24.0 * self.ratio, min(float(row.get_value()), self.max_height))
        width = max(24.0, min(height / self.ratio, self.max_width))
        self._set_values(
            width,
            width * self.ratio,
            width / self.natural_width * 100.0,
        )

    def _on_percent_changed(self, row, _pspec) -> None:
        if self._updating:
            return
        percent = max(1.0, float(row.get_value()))
        width = max(24.0, min(self.natural_width * percent / 100.0, self.max_width))
        self._set_values(
            width,
            width * self.ratio,
            width / self.natural_width * 100.0,
        )

    def _apply(self) -> None:
        value = float(self.width_row.get_value())
        self.close()
        if self.on_apply:
            self.on_apply(value)


# ============================================================== preferences
class PreferencesDialog(Adw.PreferencesDialog):
    ACCENTS = [
        ("Theme default", None),
        ("Blue", "#3584e4"),
        ("Violet", "#7c5cff"),
        ("Magenta", "#d63384"),
        ("Red", "#e01b24"),
        ("Orange", "#ff7800"),
        ("Amber", "#f5c211"),
        ("Green", "#2ec27e"),
        ("Teal", "#00a6a6"),
    ]
    FONTS = [
        ("Serif — elegant, book-like", "serif"),
        ("Sans serif — modern and clean", "sans"),
        ("Monospace — code and notes", "mono"),
        ("System default", "system"),
    ]

    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.set_title("Preferences")
        self._guards: dict[str, bool] = {}

        from .themes import THEMES, THEME_ORDER

        # ------------------------------------------------------ appearance
        page = Adw.PreferencesPage()
        page.set_title("Appearance")
        page.set_icon_name("preferences-desktop-appearance-symbolic")

        theme_group = Adw.PreferencesGroup(
            title="Theme",
            description="Every theme restyles the editor, sidebar and built-in widgets together.",
        )
        current_theme = window.settings.get("theme", "system")
        self.theme_keys = list(THEME_ORDER)
        self.theme_row = _combo_row(
            "Theme",
            [THEMES[k].name for k in self.theme_keys],
            self.theme_keys.index(current_theme) if current_theme in self.theme_keys else 0,
        )
        self.theme_row.connect("notify::selected", self._on_theme)
        theme_group.add(self.theme_row)

        accent = window.settings.get("accent", "#3584e4")
        accent_values = [value for _label, value in self.ACCENTS]
        accent_index = 0
        if accent in accent_values[1:]:
            accent_index = accent_values.index(accent)
        self.accent_row = _combo_row(
            "Accent colour", [label for label, _v in self.ACCENTS], accent_index
        )
        self.accent_row.connect("notify::selected", self._on_accent)
        theme_group.add(self.accent_row)

        font = window.settings.get("editor_font", "serif")
        font_values = [value for _label, value in self.FONTS]
        self.font_row = _combo_row(
            "Editor typeface",
            [label for label, _v in self.FONTS],
            font_values.index(font) if font in font_values else 0,
        )
        self.font_row.connect("notify::selected", self._on_font)
        theme_group.add(self.font_row)
        page.add(theme_group)

        view_group = Adw.PreferencesGroup(title="Workspace")
        self.sidebar_row = self._switch(
            "Show sidebar", bool(window.settings.get("sidebar", True)), "sidebar", self._on_switch
        )
        self.status_row = self._switch(
            "Show status bar",
            bool(window.settings.get("status_bar", True)),
            "status_bar",
            self._on_switch,
        )
        view_group.add(self.sidebar_row)
        view_group.add(self.status_row)
        page.add(view_group)
        self.add(page)

        # --------------------------------------------------------- writing
        page = Adw.PreferencesPage()
        page.set_title("Writing")
        page.set_icon_name("accessories-text-editor-symbolic")
        writing = Adw.PreferencesGroup(title="Assistance")
        spell = bool(window.settings.get("spellcheck", False))
        self.spell_row = self._switch(
            "Spell checking",
            spell,
            "spellcheck",
            self._on_spell,
            subtitle=(
                "Underline misspelled words as you type (right-click for suggestions)"
                if window.editor.spellcheck_available()
                else "Requires python3-enchant or gir1.2-enchant to be installed"
            ),
        )
        self.spell_row.set_sensitive(window.editor.spellcheck_available())
        writing.add(self.spell_row)
        self.quotes_row = self._switch(
            "Smart typography",
            bool(window.settings.get("smart_quotes", False)),
            "smart_quotes",
            self._on_switch,
            subtitle="Convert straight quotes to curly quotes and -- to em dashes",
        )
        writing.add(self.quotes_row)
        page.add(writing)

        goal_group = Adw.PreferencesGroup(
            title="Goals",
            description="Track daily progress in the status bar and Info sidebar.",
        )
        self.goal_row = _spin_row(
            "Word goal", float(window.settings.get("word_goal", 0) or 0), 0, 100000, 50, 0
        )
        self.goal_row.connect("notify::value", self._on_goal)
        goal_group.add(self.goal_row)
        page.add(goal_group)
        self.add(page)

        # --------------------------------------------------------- storage
        page = Adw.PreferencesPage()
        page.set_title("Saving & Startup")
        page.set_icon_name("document-save-symbolic")
        saving = Adw.PreferencesGroup(
            title="Saving",
            description="FanWord keeps automatic recovery copies while you write.",
        )
        self.autosave_row = self._switch(
            "Autosave recovery copies",
            bool(window.settings.get("autosave", True)),
            "autosave",
            self._on_autosave,
        )
        saving.add(self.autosave_row)
        seconds = float(window.settings.get("autosave_seconds", 30) or 30)
        self.interval_row = _spin_row(
            "Recovery interval (seconds)", seconds, 5, 600, 5, 0
        )
        self.interval_row.set_sensitive(bool(window.settings.get("autosave", True)))
        self.interval_row.connect("notify::value", self._on_interval)
        saving.add(self.interval_row)
        page.add(saving)

        startup = Adw.PreferencesGroup(title="Startup &amp; Closing")
        self.welcome_row = self._switch(
            "Show welcome screen at startup",
            bool(window.settings.get("show_welcome", True)),
            "show_welcome",
            self._on_switch,
        )
        startup.add(self.welcome_row)
        self.confirm_row = self._switch(
            "Ask before closing with unsaved changes",
            bool(window.settings.get("confirm_close", True)),
            "confirm_close",
            self._on_switch,
        )
        startup.add(self.confirm_row)
        page.add(startup)
        self.add(page)

        # ------------------------------------------------------- AI assistant
        from .ai import PROVIDERS, store_config

        page = Adw.PreferencesPage()
        page.set_title("AI Assistant")
        page.set_icon_name("starred-symbolic")
        self._ai_providers = PROVIDERS
        self._ai_keys = dict(window.settings.get("ai_keys", {}) or {})
        self._ai_models = dict(window.settings.get("ai_models", {}) or {})
        self._ai_urls = dict(window.settings.get("ai_base_urls", {}) or {})
        current_key = str(window.settings.get("ai_provider", "openai") or "openai")
        provider_keys = [p.key for p in PROVIDERS]
        if current_key not in provider_keys:
            current_key = provider_keys[0]
        self._ai_provider_key = current_key
        ai_group = Adw.PreferencesGroup(
            title="AI chatbot &amp; writing assistant",
            description=(
                "Used by the AI panel in the sidebar (Ctrl+Shift+A). Your key is "
                "stored locally in FanWord's config file on this machine."
            ),
        )
        index = provider_keys.index(current_key)
        self.ai_provider_row = _combo_row(
            "Provider", [p.name for p in PROVIDERS], index
        )
        self.ai_provider_row.connect("notify::selected", self._on_ai_provider)
        ai_group.add(self.ai_provider_row)
        self.ai_key_row = Adw.PasswordEntryRow()
        self.ai_key_row.set_title("API key")
        if hasattr(self.ai_key_row, "set_show_apply_button"):
            self.ai_key_row.set_show_apply_button(False)
        ai_group.add(self.ai_key_row)
        self.ai_model_row = _entry_row("Model")
        ai_group.add(self.ai_model_row)
        self.ai_url_row = _entry_row("Base URL")
        ai_group.add(self.ai_url_row)
        page.add(ai_group)

        save_group = Adw.PreferencesGroup()
        save_row = Adw.ActionRow()
        save_row.set_title(esc_markup("Save AI settings"))
        save_row.set_subtitle(esc_markup("Applies the provider, key, model and base URL."))
        self.ai_save_btn = Gtk.Button(label="Save")
        self.ai_save_btn.add_css_class("suggested-action")
        self.ai_save_btn.set_valign(Gtk.Align.CENTER)
        self.ai_save_btn.connect("clicked", lambda _b: self._save_ai_fields())
        save_row.add_suffix(self.ai_save_btn)
        save_group.add(save_row)
        page.add(save_group)

        behaviour = Adw.PreferencesGroup(title="Behaviour")
        self.ai_write_row = self._switch(
            "Write AI replies straight into the document",
            bool(window.settings.get("ai_auto_write", True)),
            "ai_auto_write",
            self._on_switch,
            subtitle="Stream answers into the editor, replacing selected text",
        )
        behaviour.add(self.ai_write_row)
        self.ai_context_row = self._switch(
            "Include selection or document as context",
            bool(window.settings.get("ai_include_context", True)),
            "ai_include_context",
            self._on_switch,
            subtitle="Lets the assistant see what you are writing about",
        )
        behaviour.add(self.ai_context_row)
        page.add(behaviour)
        self.add(page)
        self._load_ai_fields(current_key)

    # ------------------------------------------------------------ AI prefs
    def _load_ai_fields(self, key: str) -> None:
        from .ai import normalize_model, provider_by_key

        provider = provider_by_key(key)
        self.ai_key_row.set_text(str(self._ai_keys.get(key, "") or ""))
        self.ai_model_row.set_text(
            normalize_model(provider, self._ai_models.get(key, ""))
        )
        self.ai_url_row.set_text(
            str(self._ai_urls.get(key, "") or "") or provider.base_url
        )
        self.ai_key_row.set_sensitive(provider.needs_key or provider.key == "custom")
        self.ai_key_row.set_title(
            f"{provider.name} API key" if provider.needs_key else "API key (optional)"
        )
        self.ai_url_row.set_visible(provider.allows_base_url)

    def _commit_ai_fields(self) -> None:
        from .ai import normalize_model, provider_by_key

        key = self._ai_provider_key
        provider = provider_by_key(key)
        self._ai_keys[key] = self.ai_key_row.get_text().strip()
        self._ai_models[key] = normalize_model(provider, self.ai_model_row.get_text())
        if provider.allows_base_url:
            self._ai_urls[key] = self.ai_url_row.get_text().strip()

    def _on_ai_provider(self, row, _pspec) -> None:
        from .ai import store_config

        index = int(row.get_selected())
        if not (0 <= index < len(self._ai_providers)):
            return
        new_key = self._ai_providers[index].key
        if new_key == self._ai_provider_key:
            return
        self._commit_ai_fields()
        self._ai_provider_key = new_key
        self._load_ai_fields(new_key)
        store_config(
            self.window.settings, new_key, self._ai_keys, self._ai_models, self._ai_urls
        )
        if hasattr(self.window, "ai_panel"):
            self.window.ai_panel.refresh_config()

    def _save_ai_fields(self) -> None:
        from .ai import normalize_model, provider_by_key, store_config

        self._commit_ai_fields()
        key = self._ai_provider_key
        provider = provider_by_key(key)
        model = normalize_model(provider, self._ai_models.get(key, ""))
        self._ai_models[key] = model
        self.ai_model_row.set_text(model)
        if provider.needs_key and not self._ai_keys.get(key, "").strip():
            self.window._error_alert(
                "API key needed",
                f"Enter your {provider.name} API key, or use the AI panel's setup dialog.",
            )
            return
        if key == "custom":
            url = self._ai_urls.get(key, "")
            if not url or not url.startswith(("http://", "https://")):
                self.window._error_alert(
                    "Base URL needed",
                    "Enter the base URL of your OpenAI-compatible server "
                    "(starting with http:// or https://).",
                )
                return
        store_config(
            self.window.settings, key, self._ai_keys, self._ai_models, self._ai_urls
        )
        if hasattr(self.window, "ai_panel"):
            self.window.ai_panel.refresh_config()
        self.window._toast("AI settings saved", 2)

    def _switch(self, title: str, active: bool, key: str, handler, subtitle: str = "") -> Adw.SwitchRow:
        row = Adw.SwitchRow()
        row.set_title(esc_markup(title))
        if subtitle:
            row.set_subtitle(esc_markup(subtitle))
        row.set_active(bool(active))
        self._guards[key] = False
        row.connect("notify::active", handler, key)
        return row

    # ------------------------------------------------------------- handlers
    def _on_theme(self, row, _pspec) -> None:
        index = row.get_selected()
        if 0 <= index < len(self.theme_keys):
            self.window.set_theme(self.theme_keys[index])

    def _on_accent(self, row, _pspec) -> None:
        index = row.get_selected()
        if 0 <= index < len(self.ACCENTS):
            self.window.set_accent(self.ACCENTS[index][1])

    def _on_font(self, row, _pspec) -> None:
        index = row.get_selected()
        if 0 <= index < len(self.FONTS):
            value = self.FONTS[index][1]
            self.window.settings.set("editor_font", value)
            self.window.editor.set_editor_font(value)
            self.window._sync_theme_popover()

    def _on_switch(self, row, _pspec, key: str) -> None:
        value = bool(row.get_active())
        if key == "sidebar":
            if self.window.sidebar_visible() != value:
                self.window.set_sidebar_visible(value, focus=False)
            return
        self.window.apply_pref(key, value, from_dialog=True)

    def _on_spell(self, row, _pspec, key: str) -> None:
        value = bool(row.get_active())
        ok = self.window.set_spellcheck(value)
        if not ok and value:
            self._guards[key] = True
            row.set_active(False)
            self._guards[key] = False

    def _on_autosave(self, row, _pspec, key: str) -> None:
        value = bool(row.get_active())
        self.interval_row.set_sensitive(value)
        self.window.apply_pref("autosave", value, from_dialog=True)

    def _on_interval(self, row, _pspec) -> None:
        self.window.apply_pref("autosave_seconds", int(row.get_value()), from_dialog=True)

    def _on_goal(self, row, _pspec) -> None:
        self.window.apply_pref("word_goal", int(row.get_value()), from_dialog=True)


# =============================================================== shortcuts
class ShortcutsDialog(Adw.Dialog):
    def __init__(self, sections: list[tuple[str, list[tuple[str, str]]]]) -> None:
        super().__init__()
        page = Adw.PreferencesPage()
        for title, items in sections:
            group = Adw.PreferencesGroup(title=esc_markup(title))
            for label, accel in items:
                row = Adw.ActionRow()
                row.set_title(esc_markup(label))
                keys = Gtk.Label(label=accel)
                keys.add_css_class("fw-shortcut")
                keys.set_valign(Gtk.Align.CENTER)
                row.add_suffix(keys)
                group.add(row)
            page.add(group)
        inner = make_dialog(
            "Keyboard Shortcuts",
            "Work at the speed of thought",
            page,
            width=600,
            height=700,
        )
        self.set_content_width(600)
        self.set_content_height(700)
        adopt_dialog_child(self, inner)


# =========================================================== command palette
class CommandPalette(Adw.Dialog):
    def __init__(self, commands: list[dict]) -> None:
        super().__init__()
        self.commands = commands
        self._rows: list[Gtk.ListBoxRow] = []
        self._selected = 0
        self._visible_commands: list[dict] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(14)
        root.set_margin_bottom(14)
        root.set_margin_start(14)
        root.set_margin_end(14)
        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text("Type a command…")
        self.entry.add_css_class("fw-palette-entry")
        root.append(self.entry)

        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.add_css_class("fw-palette-list")
        self.listbox.connect("row-activated", self._on_row_activated)
        scroller.set_child(self.listbox)
        root.append(scroller)
        self.empty = Gtk.Label(label="No matching commands")
        self.empty.add_css_class("fw-dim")
        self.empty.set_vexpand(True)
        self.empty.set_visible(False)
        root.append(self.empty)

        self.set_title("Command Palette")
        self.set_content_width(620)
        self.set_content_height(520)
        self.set_child(root)

        self.entry.connect("search-changed", lambda _e: self._filter())
        keys = Gtk.EventControllerKey()
        try:
            keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        except Exception:
            pass
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self._filter()

    def open(self, parent) -> None:
        self.present(parent)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def _filter(self) -> None:
        query = self.entry.get_text().strip().lower()
        tokens = query.split()
        scored: list[tuple[int, int, dict]] = []
        for order, command in enumerate(self.commands):
            haystack = f"{command['title']} {command.get('category', '')}".lower()
            if not tokens:
                scored.append((0, order, command))
                continue
            if all(token in haystack for token in tokens):
                title = command["title"].lower()
                position = title.find(tokens[0])
                bonus = 0 if title.startswith(tokens[0]) else 1
                scored.append((bonus * 1000 + (position if position >= 0 else 500), order, command))
        scored.sort(key=lambda item: (item[0], item[1]))
        self._visible_commands = [item[2] for item in scored]

        while True:
            row = self.listbox.get_row_at_index(0)
            if row is None:
                break
            self.listbox.remove(row)
        self._rows = []
        for command in self._visible_commands:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon_name = command.get("icon")
            if icon_name:
                icon = Gtk.Image.new_from_icon_name(icon_name)
                icon.set_pixel_size(16)
                icon.set_valign(Gtk.Align.CENTER)
                icon.set_size_request(22, -1)
                box.append(icon)
            else:
                glyph = Gtk.Label(label=command.get("glyph", "•"))
                glyph.add_css_class("fw-menu-glyph")
                glyph.set_valign(Gtk.Align.CENTER)
                glyph.set_size_request(22, -1)
                box.append(glyph)
            title = Gtk.Label(label=command["title"], xalign=0)
            title.add_css_class("fw-command-title")
            title.set_hexpand(True)
            box.append(title)
            category = Gtk.Label(label=command.get("category", ""))
            category.add_css_class("fw-command-cat")
            box.append(category)
            if command.get("accel"):
                accel = Gtk.Label(label=command["accel"])
                accel.add_css_class("fw-shortcut")
                box.append(accel)
            row.set_child(box)
            row._command = command
            self.listbox.append(row)
            self._rows.append(row)
        self.empty.set_visible(not self._rows)
        self.listbox.set_visible(bool(self._rows))
        if self._rows:
            self._selected = 0
            self.listbox.select_row(self._rows[0])

    def _move(self, delta: int) -> None:
        if not self._rows:
            return
        self._selected = (self._selected + delta) % len(self._rows)
        self.listbox.select_row(self._rows[self._selected])
        self._rows[self._selected].grab_focus()

    def _on_key(self, _controller, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Down:
            self._move(1)
            return True
        if keyval == Gdk.KEY_Up:
            self._move(-1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._activate_index(self._selected)
            return True
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _on_row_activated(self, _listbox, row) -> None:
        self._run(row._command)

    def _activate_index(self, index: int) -> None:
        if 0 <= index < len(self._visible_commands):
            self._run(self._visible_commands[index])

    def _run(self, command: dict) -> None:
        callback = command.get("callback")
        self.close()

        def run():
            if callback:
                callback()
            return False

        GLib.idle_add(run)
