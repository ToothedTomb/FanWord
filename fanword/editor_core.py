"""Core editor widget: text buffer, rich-text tags, state, stats and outline."""

from __future__ import annotations

import base64
import math
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, GLib, GObject, Gtk, Pango

from .image_widget import MIN_IMAGE_WIDTH, ResizableImage
from .themes import LIGHT

# Default cap for image height (in page pixels at 100% zoom).
MAX_DEFAULT_IMAGE_HEIGHT = 680.0

BASE_FONT_SIZE = 11.0
BASE_LINE_HEIGHT = 15.0

STYLE_SIZES = {
    "style-title": 30.0,
    "style-subtitle": 15.0,
    "style-h1": 24.0,
    "style-h2": 20.0,
    "style-h3": 17.0,
    "style-h4": 14.5,
    "style-h5": 12.5,
    "style-h6": 11.0,
    "style-caption": 9.5,
}

STYLE_TAGS = [
    "style-normal",
    "style-title",
    "style-subtitle",
    "style-h1",
    "style-h2",
    "style-h3",
    "style-h4",
    "style-h5",
    "style-h6",
    "style-quote",
    "style-codeblock",
    "style-caption",
]

STYLE_LABELS = {
    "style-normal": "Normal text",
    "style-title": "Title",
    "style-subtitle": "Subtitle",
    "style-h1": "Heading 1",
    "style-h2": "Heading 2",
    "style-h3": "Heading 3",
    "style-h4": "Heading 4",
    "style-h5": "Heading 5",
    "style-h6": "Heading 6",
    "style-quote": "Quote",
    "style-codeblock": "Code block",
    "style-caption": "Caption",
}

ALIGN_TAGS = ["align-left", "align-center", "align-right", "align-justify"]

TOGGLE_TAGS = [
    "bold",
    "italic",
    "underline",
    "strikethrough",
    "superscript",
    "subscript",
    "smallcaps",
    "code",
]

LIST_BULLETS = ["•", "◦", "▪"]
LIST_PREFIX_RE = re.compile(r"^([•◦▪]|\d+\.)\s+")
NUMBER_PREFIX_RE = re.compile(r"^(\d+)\.\s+")

INTERNAL_PREFIXES = ("search-", "spell-", "internal-")

SPECIAL_TAGS = {"hr", "pagebreak", "table-header"}


def rgba(value: str) -> Gdk.RGBA:
    color = Gdk.RGBA()
    try:
        color.parse(value)
    except Exception:
        color.parse("#000000")
    return color


def iter_at_line(buffer, line: int):
    """PyGObject returns (ok, iter) for get_iter_at_line; clamp and unwrap it."""
    line = max(0, min(int(line), max(0, buffer.get_line_count() - 1)))
    result = buffer.get_iter_at_line(line)
    if isinstance(result, tuple):
        return result[1]
    return result


def iter_at_line_offset(buffer, line: int, offset: int):
    it = iter_at_line(buffer, line)
    offset = max(0, int(offset))
    if offset:
        it.forward_chars(offset)
    return it


def set_tag_rgba(tag: Gtk.TextTag, prop: str, value: str | None) -> None:
    if tag is None:
        return
    try:
        if value is None:
            tag.set_property(f"{prop}-set", False)
        else:
            tag.set_property(f"{prop}-rgba", rgba(value))
            tag.set_property(f"{prop}-set", True)
    except Exception:
        # Older GTK releases lack the -set companions; the rgba property is
        # enough there.
        try:
            if value is not None:
                tag.set_property(f"{prop}-rgba", rgba(value))
        except Exception:
            pass


class EditorBase(Gtk.TextView):
    __gsignals__ = {
        "state-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "stats-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "outline-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "content-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "zoom-changed": (GObject.SignalFlags.RUN_FIRST, None, (float,)),
        "escape-pressed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "search-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self) -> None:
        super().__init__()
        self.set_buffer(Gtk.TextBuffer())
        self.buffer = self.get_buffer()
        self.document = None
        self._palette = dict(LIGHT)
        self._zoom = 1.0
        self._page_width = 794.0
        self._page_height = 1123.0
        self._page_margins = {"top": 72, "bottom": 72, "left": 72, "right": 72}
        self._size_tags: dict[str, float] = {}
        self._image_widgets: dict[object, ResizableImage] = {}
        self._selected_image = None
        self._image_popover = None
        self._stats_source = 0
        self._outline_source = 0
        self._state_source = 0
        self._search_source = 0
        self._spell_source = 0
        self._loading = False
        self._syncing = False
        self._in_list_action = False
        self._replacing = False
        self._renumbering = False
        self._context_popover = None
        self.smart_quotes = False
        self._spell_enabled = False
        self._dictionary = None
        self._ignored_words: set[str] = set()
        self._pending_toggles: dict[str, bool] = {}
        self._pending_direct: dict[str, str | None] = {}
        self._pending_paragraph: set[str] = set()
        self._search = {
            "query": "",
            "matches": [],
            "index": 0,
            "case": False,
            "regex": False,
            "word": False,
        }
        self.state: dict = {}

        self.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.set_accepts_tab(True)
        self.set_monospace(False)
        self.set_pixels_below_lines(0)
        self.set_pixels_above_lines(0)
        self.set_left_margin(72)
        self.set_right_margin(72)
        self.set_top_margin(72)
        self.set_bottom_margin(72)
        self.set_cursor_visible(True)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_css_class("fw-editor")
        self.set_editor_font("serif")

        self._create_tags()
        self._setup_css()
        self._setup_controllers()
        self._connect_buffer()
        self.apply_palette(self._palette)
        self._update_css()

    # ------------------------------------------------------------------ tags
    def _new_tag(self, name: str, **props) -> Gtk.TextTag:
        table = self.buffer.get_tag_table()
        tag = table.lookup(name)
        if tag is not None:
            return tag
        tag = self.buffer.create_tag(name)
        for key, value in props.items():
            try:
                tag.set_property(key.replace("_", "-"), value)
            except Exception:
                pass
        return tag

    def _create_tags(self) -> None:
        self._new_tag("bold", weight=Pango.Weight.BOLD)
        self._new_tag("italic", style=Pango.Style.ITALIC)
        self._new_tag("underline", underline=Pango.Underline.SINGLE)
        self._new_tag("double-underline", underline=Pango.Underline.DOUBLE)
        self._new_tag("strikethrough", strikethrough=True)
        self._new_tag("superscript", rise=6000, scale=0.72)
        self._new_tag("subscript", rise=-3000, scale=0.72)
        self._new_tag("smallcaps", variant=Pango.Variant.SMALL_CAPS)
        self._new_tag(
            "code",
            family="monospace",
            pixels_inside_wrap=2,
        )
        self._new_tag("link", foreground_rgba=rgba("#3584e4"), underline=Pango.Underline.SINGLE)

        for name, enum in (
            ("align-left", Gtk.Justification.LEFT),
            ("align-center", Gtk.Justification.CENTER),
            ("align-right", Gtk.Justification.RIGHT),
            ("align-justify", Gtk.Justification.FILL),
        ):
            self._new_tag(name, justification=enum)

        self._new_tag("style-normal")
        self._new_tag(
            "style-title",
            size_points=STYLE_SIZES["style-title"],
            weight=800,
            pixels_above_lines=6,
            pixels_below_lines=10,
        )
        self._new_tag(
            "style-subtitle",
            size_points=STYLE_SIZES["style-subtitle"],
            style=Pango.Style.ITALIC,
            pixels_below_lines=12,
        )
        heading_specs = {
            "style-h1": (STYLE_SIZES["style-h1"], 800, 20, 8),
            "style-h2": (STYLE_SIZES["style-h2"], 750, 16, 6),
            "style-h3": (STYLE_SIZES["style-h3"], 700, 13, 5),
            "style-h4": (STYLE_SIZES["style-h4"], 700, 11, 4),
            "style-h5": (STYLE_SIZES["style-h5"], 700, 9, 3),
            "style-h6": (STYLE_SIZES["style-h6"], 700, 7, 2),
        }
        for name, (size, weight, above, below) in heading_specs.items():
            self._new_tag(
                name,
                size_points=size,
                weight=weight,
                pixels_above_lines=above,
                pixels_below_lines=below,
            )
        self._new_tag(
            "style-quote",
            style=Pango.Style.ITALIC,
            left_margin=26,
            right_margin=16,
            accumulative_margin=True,
            pixels_above_lines=6,
            pixels_below_lines=6,
        )
        self._new_tag(
            "style-codeblock",
            family="monospace",
            size_points=10.0,
            left_margin=14,
            right_margin=14,
            accumulative_margin=True,
            pixels_above_lines=8,
            pixels_below_lines=8,
            pixels_inside_wrap=4,
        )
        self._new_tag(
            "style-caption",
            size_points=STYLE_SIZES["style-caption"],
            style=Pango.Style.ITALIC,
            justification=Gtk.Justification.CENTER,
            pixels_above_lines=4,
            pixels_below_lines=10,
        )

        for level in range(3):
            margin = 34 + level * 24
            self._new_tag(
                f"list-bullet-{level}",
                left_margin=margin,
                indent=-18,
                accumulative_margin=True,
                pixels_below_lines=2,
            )
            self._new_tag(
                f"list-number-{level}",
                left_margin=margin,
                indent=-18,
                accumulative_margin=True,
                pixels_below_lines=2,
            )

        self._new_tag("hr", justification=Gtk.Justification.CENTER, pixels_above_lines=8, pixels_below_lines=8)
        self._new_tag(
            "pagebreak",
            justification=Gtk.Justification.CENTER,
            pixels_above_lines=14,
            pixels_below_lines=14,
        )
        self._new_tag("table", family="monospace", size_points=9.5, pixels_inside_wrap=2)
        self._new_tag("table-header", weight=700)

        self._new_tag("search-match", background_rgba=rgba("#ffe27a"))
        self._new_tag("search-current", background_rgba=rgba("#3584e4"), foreground_rgba=rgba("#ffffff"))
        self._new_tag("spell-error", underline=Pango.Underline.ERROR)
        self._raise_internal_tags()

        for name, size in STYLE_SIZES.items():
            tag = self.buffer.get_tag_table().lookup(name)
            if tag is not None:
                self._size_tags[name] = size
        self._size_tags["style-codeblock"] = 10.0

    def _raise_internal_tags(self) -> None:
        table = self.buffer.get_tag_table()
        size = table.get_size()
        if size < 3:
            return
        for offset, name in enumerate(("spell-error", "search-match", "search-current")):
            tag = table.lookup(name)
            if tag is not None:
                try:
                    tag.set_priority(size - 3 + offset)
                except Exception:
                    pass

    # ------------------------------------------------------------------ css
    def _setup_css(self) -> None:
        self._css_provider = Gtk.CssProvider()
        try:
            self.get_style_context().add_provider(
                self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        except Exception:
            pass

    def _update_css(self) -> None:
        size = BASE_FONT_SIZE * self._zoom
        try:
            self._css_provider.load_from_data(
                f"textview {{ font-size: {size:.2f}pt; }}".encode("utf-8")
            )
        except Exception:
            pass

    def set_editor_font(self, kind: str) -> None:
        for name in ("serif", "sans", "mono", "system"):
            self.remove_css_class(f"fw-font-{name}")
        self.add_css_class(f"fw-font-{kind if kind in ('serif', 'sans', 'mono', 'system') else 'serif'}")

    def set_zoom(self, value: float) -> None:
        self._zoom = max(0.4, min(3.0, float(value)))
        for name, base in self._size_tags.items():
            tag = self.buffer.get_tag_table().lookup(name)
            if tag is None:
                continue
            try:
                tag.set_property("size-points", base * self._zoom)
            except Exception:
                pass
        self._update_css()
        self._layout_images()
        self.emit("zoom-changed", self._zoom)

    def get_zoom(self) -> float:
        return self._zoom

    def set_page_metrics(self, width: float, height: float, margins: dict) -> None:
        self._page_width = width
        self._page_height = height
        self._page_margins = margins
        self.set_left_margin(int(margins.get("left", 72)))
        self.set_right_margin(int(margins.get("right", 72)))
        self.set_top_margin(int(margins.get("top", 72)))
        self.set_bottom_margin(int(margins.get("bottom", 72)))
        self._layout_images()

    def content_width(self) -> float:
        return max(
            120.0,
            self._page_width - self._page_margins.get("left", 72) - self._page_margins.get("right", 72),
        )

    def base_max_image_width(self) -> float:
        """Largest image width in page pixels at 100% zoom."""
        zoom = max(0.05, self._zoom)
        return max(MIN_IMAGE_WIDTH, self.content_width() / zoom - 8.0)

    def apply_palette(self, palette: dict) -> None:
        self._palette = dict(palette)
        table = self.buffer.get_tag_table()
        set_tag_rgba(table.lookup("style-quote"), "foreground", palette.get("ink_dim"))
        set_tag_rgba(table.lookup("style-subtitle"), "foreground", palette.get("ink_dim"))
        set_tag_rgba(table.lookup("style-caption"), "foreground", palette.get("ink_dim"))
        set_tag_rgba(table.lookup("style-codeblock"), "foreground", palette.get("code_ink"))
        set_tag_rgba(table.lookup("style-codeblock"), "background", palette.get("code_bg"))
        set_tag_rgba(table.lookup("code"), "foreground", palette.get("code_ink"))
        set_tag_rgba(table.lookup("code"), "background", palette.get("code_bg"))
        set_tag_rgba(table.lookup("hr"), "foreground", palette.get("ink_dim"))
        set_tag_rgba(table.lookup("pagebreak"), "foreground", palette.get("ink_dim"))
        set_tag_rgba(table.lookup("table"), "background", palette.get("code_bg"))
        set_tag_rgba(table.lookup("table-header"), "background", palette.get("bg_alt"))
        set_tag_rgba(table.lookup("search-match"), "background", palette.get("highlight"))
        set_tag_rgba(table.lookup("search-current"), "background", palette.get("accent"))
        set_tag_rgba(table.lookup("search-current"), "foreground", palette.get("accent_ink"))
        spell = table.lookup("spell-error")
        if spell is not None:
            set_tag_rgba(spell, "underline", palette.get("error"))
        # Dynamic link tags already on the buffer.
        self._tags_with_prefix("link:").append(table.lookup("link"))
        for tag in self._tags_with_prefix("link:"):
            if tag is not None:
                set_tag_rgba(tag, "foreground", palette.get("accent"))
        self.queue_draw()

    def _tags_with_prefix(self, prefix: str) -> list[Gtk.TextTag]:
        found: list[Gtk.TextTag] = []
        table = self.buffer.get_tag_table()

        def visit(tag, _data):
            name = tag.get_property("name") or ""
            if name.startswith(prefix):
                found.append(tag)
            return True

        try:
            table.foreach(visit, None)
        except Exception:
            pass
        return found

    # --------------------------------------------------------------- tag i/o
    def ensure_tag(self, name: str) -> Gtk.TextTag | None:
        if not name:
            return None
        table = self.buffer.get_tag_table()
        tag = table.lookup(name)
        if tag is not None:
            return tag

        if name.startswith("fg:"):
            tag = self._new_tag(name, foreground_rgba=rgba(name[3:]))
        elif name.startswith("bg:"):
            tag = self._new_tag(name, background_rgba=rgba(name[3:]))
        elif name.startswith("size:"):
            try:
                base = float(name[5:])
            except ValueError:
                base = BASE_FONT_SIZE
            tag = self._new_tag(name, size_points=base * self._zoom)
            self._size_tags[name] = base
        elif name.startswith("font:"):
            tag = self._new_tag(name, family=name[5:])
        elif name.startswith("pf:"):
            tag = self._create_pf_tag(name)
        elif name.startswith("link:"):
            tag = self._new_tag(
                name,
                foreground_rgba=rgba(self._palette.get("accent", "#3584e4")),
                underline=Pango.Underline.SINGLE,
            )
        elif name.startswith("table:"):
            tag = self._new_tag(
                name,
                family="monospace",
                size_points=9.5 * self._zoom,
                background_rgba=rgba(self._palette.get("code_bg", "#f1f0ed")),
                pixels_inside_wrap=2,
            )
            self._size_tags[name] = 9.5
        else:
            tag = self._new_tag(name)
        self._raise_internal_tags()
        return tag

    def _create_pf_tag(self, name: str) -> Gtk.TextTag:
        values = parse_pf_name(name)
        spacing_extra = int(BASE_LINE_HEIGHT * max(0.0, values["spacing"] - 1.0))
        return self._new_tag(
            name,
            left_margin=values["left"],
            right_margin=values["right"],
            indent=values["first"],
            accumulative_margin=True,
            pixels_above_lines=values["before"],
            pixels_below_lines=values["after"] + spacing_extra,
        )

    # ------------------------------------------------------------- lifecycle
    def _connect_buffer(self) -> None:
        self.buffer.connect("changed", self._on_changed)
        self.buffer.connect("insert-text", self._on_insert_text)
        self.buffer.connect("modified-changed", self._queue_state)
        self.buffer.connect("apply-tag", self._on_tag_changed)
        self.buffer.connect("remove-tag", self._on_tag_changed)
        self.buffer.connect("notify::cursor-position", self._queue_state)
        self.buffer.connect("notify::has-selection", self._queue_state)
        self.buffer.connect("mark-set", self._on_mark_set)

    def _setup_controllers(self) -> None:
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.add_controller(keys)

        click = Gtk.GestureClick()
        click.set_button(3)
        click.connect("pressed", self._on_right_click)
        self.add_controller(click)

        link_click = Gtk.GestureClick()
        link_click.set_button(1)
        link_click.connect("released", self._on_left_click)
        self.add_controller(link_click)

    def _on_mark_set(self, _buffer, _iter, mark) -> None:
        if mark in (self.buffer.get_insert(), self.buffer.get_selection_bound()):
            self._queue_state()

    # -------------------------------------------------------- pending styles
    def _on_insert_text(self, _buffer, location, text, _length) -> None:
        if not (self._pending_toggles or self._pending_direct or self._pending_paragraph):
            return
        offset = location.get_offset()
        length = len(text)
        GLib.idle_add(self._apply_pending_styles, offset, length)

    def _apply_pending_styles(self, offset: int, length: int) -> bool:
        buffer = self.buffer
        if not (self._pending_toggles or self._pending_direct or self._pending_paragraph):
            return False
        start = buffer.get_iter_at_offset(max(0, offset))
        end = buffer.get_iter_at_offset(min(offset + length, buffer.get_char_count()))
        buffer.begin_user_action()
        try:
            for prefix, tag_name in list(self._pending_direct.items()):
                self._remove_prefix_tags(prefix, start, end)
                if tag_name:
                    tag = self.ensure_tag(tag_name)
                    if tag is not None:
                        buffer.apply_tag(tag, start, end)
            for name, enabled in list(self._pending_toggles.items()):
                tag = buffer.get_tag_table().lookup(name)
                if tag is None:
                    continue
                if enabled:
                    buffer.apply_tag(tag, start, end)
                else:
                    buffer.remove_tag(tag, start, end)
            if self._pending_paragraph:
                first_line = start.get_line()
                last_line = end.get_line()
                if end.get_line_offset() == 0 and last_line > first_line:
                    last_line -= 1
                for line in range(first_line, last_line + 1):
                    lstart, lend = self._line_bounds(line)
                    for name in self._pending_paragraph:
                        tag = self.ensure_tag(name)
                        if tag is not None:
                            buffer.apply_tag(tag, lstart, lend)
        finally:
            buffer.end_user_action()
        self._pending_toggles.clear()
        self._pending_direct.clear()
        self._pending_paragraph.clear()
        self._queue_state()
        return False

    def clear_pending_styles(self) -> None:
        self._pending_toggles.clear()
        self._pending_direct.clear()
        self._pending_paragraph.clear()
        self._queue_state()

    def _on_changed(self, *_args) -> None:
        self._prune_images()
        self.emit("content-changed")
        self._queue_state()
        self._schedule_stats()
        self._schedule_outline()
        self._schedule_search()
        self._schedule_spellcheck()

    def _on_tag_changed(self, _buffer, tag, *_args) -> None:
        """Formatting-only edits (bold, styles, colours…) must dirty the document too."""
        if self._loading:
            return
        name = tag.get_property("name") or "" if tag is not None else ""
        if not name or name.startswith(INTERNAL_PREFIXES):
            return
        if not self.buffer.get_modified():
            self.buffer.set_modified(True)
        if not getattr(self, "_tag_notify_pending", False):
            self._tag_notify_pending = True
            GLib.idle_add(self._flush_tag_change)
        self._queue_state()
        self._schedule_stats()
        self._schedule_outline()
        self._schedule_search()
        self._schedule_spellcheck()

    def _flush_tag_change(self) -> bool:
        self._tag_notify_pending = False
        if not self._loading:
            self.emit("content-changed")
        return False

    # ---------------------------------------------------------------- state
    def _queue_state(self, *_args) -> None:
        if self._state_source:
            return
        self._state_source = GLib.timeout_add(25, self._emit_state)

    def _emit_state(self) -> bool:
        self._state_source = 0
        self.state = self.get_state()
        self.emit("state-changed")
        return False

    def get_state(self) -> dict:
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        bounds = buffer.get_selection_bounds()
        start = bounds[0] if bounds else cursor
        end = bounds[1] if bounds else cursor
        check_end = end.copy()
        if bounds and check_end.get_offset() > start.get_offset():
            check_end.backward_char()

        tags_at_start = {tag.get_property("name") for tag in start.get_tags()}
        tags_at_end = {tag.get_property("name") for tag in check_end.get_tags()}
        cursor_tags = {tag.get_property("name") for tag in cursor.get_tags()}

        toggles: dict[str, bool] = {}
        mixed: dict[str, bool] = {}
        for name in TOGGLE_TAGS:
            if bounds:
                a = name in tags_at_start
                b = name in tags_at_end
                toggles[name] = a and b
                mixed[name] = a != b
            else:
                toggles[name] = name in cursor_tags
                mixed[name] = False

        style = "style-normal"
        for name in cursor_tags:
            if name in STYLE_TAGS:
                style = name
                break

        align = "align-left"
        for name in cursor_tags:
            if name in ALIGN_TAGS:
                align = name
                break

        list_kind = None
        list_level = 0
        for name in cursor_tags:
            if name.startswith("list-bullet-"):
                list_kind, list_level = "bullet", int(name.rsplit("-", 1)[1])
                break
            if name.startswith("list-number-"):
                list_kind, list_level = "number", int(name.rsplit("-", 1)[1])
                break

        family = None
        size = None
        fg = None
        bg = None
        link = None
        for name in cursor_tags:
            if name.startswith("font:") and family is None:
                family = name[5:]
            elif name.startswith("size:") and size is None:
                try:
                    size = float(name[5:])
                except ValueError:
                    pass
            elif name.startswith("fg:") and fg is None:
                fg = name[3:]
            elif name.startswith("bg:") and bg is None:
                bg = name[3:]
            elif name.startswith("link:") and link is None:
                link = name[5:]

        if size is None and style in self._size_tags:
            size = self._size_tags[style]

        if not bounds:
            for name, enabled in self._pending_toggles.items():
                if name in toggles:
                    toggles[name] = bool(enabled)
                    mixed[name] = False
            for prefix, tag_name in self._pending_direct.items():
                if not tag_name:
                    if prefix == "fg:":
                        fg = None
                    elif prefix == "bg:":
                        bg = None
                    elif prefix == "size:":
                        size = None
                    elif prefix == "font:":
                        family = None
                    continue
                if prefix == "fg:":
                    fg = tag_name[3:]
                elif prefix == "bg:":
                    bg = tag_name[3:]
                elif prefix == "font:":
                    family = tag_name[5:]
                elif prefix == "size:":
                    try:
                        size = float(tag_name[5:])
                    except ValueError:
                        pass
            for name in self._pending_paragraph:
                if name in STYLE_TAGS:
                    style = name
                elif name in ALIGN_TAGS:
                    align = name

        try:
            can_undo = bool(buffer.can_undo())
        except Exception:
            can_undo = False
        try:
            can_redo = bool(buffer.can_redo())
        except Exception:
            can_redo = False

        return {
            "toggles": toggles,
            "mixed": mixed,
            "style": style,
            "align": align,
            "list": (list_kind, list_level) if list_kind else None,
            "family": family,
            "size": size,
            "fg": fg,
            "bg": bg,
            "link": link,
            "can_undo": can_undo,
            "can_redo": can_redo,
            "modified": buffer.get_modified(),
            "has_selection": bool(bounds),
            "cursor_line": cursor.get_line() + 1,
            "cursor_col": cursor.get_line_offset() + 1,
            "char_count": buffer.get_char_count(),
        }

    # --------------------------------------------------------------- stats
    def _schedule_stats(self) -> None:
        if self._stats_source:
            return
        self._stats_source = GLib.timeout_add(120, self._emit_stats)

    def _emit_stats(self) -> bool:
        self._stats_source = 0
        self.emit("stats-changed", self.compute_stats())
        return False

    def compute_stats(self) -> dict:
        buffer = self.buffer
        start, end = buffer.get_start_iter(), buffer.get_end_iter()
        text = buffer.get_text(start, end, True)
        words = len(re.findall(r"\S+", text))
        chars = len(text)
        chars_no_spaces = len(re.sub(r"\s", "", text))
        lines = buffer.get_line_count()
        paragraphs = len([line for line in text.split("\n") if line.strip()])
        sentences = len(re.findall(r"[.!?…]+(?=\s|$)", text))
        if text.strip() and sentences == 0:
            sentences = 1
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        bounds = buffer.get_selection_bounds()
        selection_words = 0
        if bounds:
            selected = buffer.get_text(bounds[0], bounds[1], True)
            selection_words = len(re.findall(r"\S+", selected))
        return {
            "words": words,
            "chars": chars,
            "chars_no_spaces": chars_no_spaces,
            "lines": lines,
            "paragraphs": paragraphs,
            "sentences": sentences,
            "reading_minutes": max(0, round(words / 220)) if words else 0,
            "pages": max(1, math.ceil(lines / 46)) if text.strip() else 1,
            "cursor_line": cursor.get_line() + 1,
            "cursor_col": cursor.get_line_offset() + 1,
            "selection_words": selection_words,
        }

    # -------------------------------------------------------------- outline
    def _schedule_outline(self) -> None:
        if self._outline_source:
            return
        self._outline_source = GLib.timeout_add(300, self._emit_outline)

    def _emit_outline(self) -> bool:
        self._outline_source = 0
        self.emit("outline-changed", self.build_outline())
        return False

    def build_outline(self) -> list[dict]:
        buffer = self.buffer
        items: list[dict] = []
        for line in range(buffer.get_line_count()):
            start = iter_at_line(buffer, line)
            tags = {tag.get_property("name") for tag in start.get_tags()}
            level = None
            if "style-title" in tags:
                level = 0
            else:
                for index in range(1, 7):
                    if f"style-h{index}" in tags:
                        level = index
                        break
            if level is None:
                continue
            end = start.copy()
            end.forward_to_line_end()
            text = buffer.get_text(start, end, False).strip()
            text = LIST_PREFIX_RE.sub("", text)
            if text:
                items.append({"line": line, "level": level, "text": text})
        return items

    # --------------------------------------------------------------- zoom/ui
    def set_page_width(self, width: float) -> None:
        self._page_width = width

    def scroll_line_to_top(self, line: int) -> None:
        it = iter_at_line(self.buffer, line)
        self.buffer.place_cursor(it)
        mark = self.buffer.create_mark(None, it, True)
        self.scroll_to_mark(mark, 0.05, True, 0.0, 0.0)
        self.buffer.delete_mark(mark)
        self.grab_focus()

    # ------------------------------------------------------------ loading
    def load_runs(self, runs: list[dict], images: list[dict] | None = None) -> None:
        self._loading = True
        self._deselect_image()
        self._close_image_popover()
        buffer = self.buffer
        try:
            buffer.set_enable_undo(False)
        except Exception:
            pass
        buffer.set_text("")
        self._image_widgets.clear()
        for run in runs:
            if run.get("type") == "image":
                try:
                    data = base64.b64decode(run.get("data", ""))
                    loader = GdkPixbuf.PixbufLoader()
                    loader.write(data)
                    loader.close()
                    pixbuf = loader.get_pixbuf()
                    if pixbuf is not None:
                        self._insert_pixbuf_at(
                            buffer.get_end_iter().get_offset(), pixbuf, run.get("width")
                        )
                except Exception:
                    continue
                continue
            text = run.get("text", "")
            if not text:
                continue
            offset = buffer.get_end_iter().get_offset()
            buffer.insert(buffer.get_end_iter(), text)
            start = buffer.get_iter_at_offset(offset)
            end = buffer.get_iter_at_offset(offset + len(text))
            for tag_name in run.get("tags", []):
                tag = self.ensure_tag(tag_name)
                if tag is not None:
                    buffer.apply_tag(tag, start, end)
        for image in sorted(images or [], key=lambda item: item.get("offset", 0), reverse=True):
            try:
                data = base64.b64decode(image.get("data", ""))
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                pixbuf = loader.get_pixbuf()
                if pixbuf is not None:
                    self._insert_pixbuf_at(
                        int(image.get("offset", 0)), pixbuf, image.get("width")
                    )
            except Exception:
                continue
        try:
            buffer.set_enable_undo(True)
        except Exception:
            pass
        buffer.set_modified(False)
        buffer.place_cursor(buffer.get_start_iter())
        self._loading = False
        self._layout_images()
        self._queue_state()
        self._emit_stats()
        self._emit_outline()

    # ------------------------------------------------------------- images
    @staticmethod
    def _orient_pixbuf(pixbuf: GdkPixbuf.Pixbuf) -> GdkPixbuf.Pixbuf:
        try:
            oriented = pixbuf.apply_embedded_orientation()
            if oriented is not None:
                return oriented
        except Exception:
            pass
        return pixbuf

    def default_image_width(self, pixbuf: GdkPixbuf.Pixbuf) -> float:
        natural_w = max(1.0, float(pixbuf.get_width()))
        natural_h = max(1.0, float(pixbuf.get_height()))
        width = min(natural_w, self.base_max_image_width())
        max_height = max(60.0, MAX_DEFAULT_IMAGE_HEIGHT)
        if width * natural_h / natural_w > max_height:
            width = max_height * natural_w / natural_h
        return max(MIN_IMAGE_WIDTH, width)

    def _insert_pixbuf_at(
        self, offset: int, pixbuf: GdkPixbuf.Pixbuf, width: float | None = None
    ) -> object | None:
        if pixbuf is None:
            return None
        pixbuf = self._orient_pixbuf(pixbuf)
        buffer = self.buffer
        it = buffer.get_iter_at_offset(max(0, min(offset, buffer.get_char_count())))
        anchor = Gtk.TextChildAnchor.new()
        buffer.insert_child_anchor(it, anchor)
        if width is None:
            try:
                width = self.default_image_width(pixbuf)
            except Exception:
                width = None
        widget = ResizableImage(
            self,
            anchor,
            pixbuf,
            width if width is not None else self.default_image_width(pixbuf),
            zoom=self._zoom,
            max_width=self.base_max_image_width(),
        )
        try:
            self.add_child_at_anchor(widget, anchor)
        except Exception:
            pass
        self._image_widgets[anchor] = widget
        return anchor

    def anchor_widget(self, anchor) -> ResizableImage | None:
        widget = self._image_widgets.get(anchor)
        return widget if isinstance(widget, ResizableImage) else None

    def anchor_pixbuf(self, anchor) -> GdkPixbuf.Pixbuf | None:
        widget = self._image_widgets.get(anchor)
        if isinstance(widget, ResizableImage):
            return widget.pixbuf
        return widget if isinstance(widget, GdkPixbuf.Pixbuf) else None

    def anchor_image_size(self, anchor) -> tuple[float, float] | None:
        """Requested image size in page pixels at 100% zoom (for saving/export)."""
        widget = self.anchor_widget(anchor)
        if widget is None:
            return None
        return widget.requested_size()

    def _layout_images(self) -> None:
        max_width = self.base_max_image_width()
        for anchor, widget in list(self._image_widgets.items()):
            if not isinstance(widget, ResizableImage):
                continue
            try:
                if anchor.get_deleted():
                    self._image_widgets.pop(anchor, None)
                    if self._selected_image is anchor:
                        self._selected_image = None
                    continue
                widget.set_layout(self._zoom, max_width)
            except Exception:
                continue

    def _prune_images(self) -> None:
        for anchor in list(self._image_widgets):
            try:
                deleted = bool(anchor.get_deleted())
            except Exception:
                deleted = False
            if deleted:
                self._image_widgets.pop(anchor, None)
                if self._selected_image is anchor:
                    self._selected_image = None

    def _select_image(self, anchor) -> None:
        widget = self.anchor_widget(anchor)
        if widget is None:
            return
        previous = self._selected_image
        if previous is not None and previous is not anchor:
            old = self.anchor_widget(previous)
            if old is not None:
                old.set_selected(False)
        self._selected_image = anchor
        widget.set_selected(True)
        try:
            self.grab_focus()
        except Exception:
            pass

    def _deselect_image(self) -> None:
        anchor = self._selected_image
        if anchor is None:
            return
        widget = self.anchor_widget(anchor)
        if widget is not None:
            widget.set_selected(False)
        self._selected_image = None

    def _close_image_popover(self) -> None:
        popover = self._image_popover
        self._image_popover = None
        if popover is None:
            return
        try:
            popover.popdown()
        except Exception:
            pass
        try:
            popover.unparent()
        except Exception:
            pass

    def _image_changed(self) -> None:
        if self._loading:
            return
        if not self.buffer.get_modified():
            self.buffer.set_modified(True)
        self.emit("content-changed")
        self._queue_state()

    def _on_image_resize(self, anchor, width: float, *, finished: bool = False) -> None:
        widget = self.anchor_widget(anchor)
        if widget is None:
            return
        applied = widget.set_base_width(width)
        self._select_image(anchor)
        if finished:
            self._image_changed()
            self.queue_resize()
            self.queue_draw()

    def resize_image(self, anchor, width: float, *, finished: bool = True) -> float | None:
        """Resize an image to ``width`` page pixels (100% zoom)."""
        widget = self.anchor_widget(anchor)
        if widget is None:
            return None
        applied = widget.set_base_width(width)
        if finished:
            self._image_changed()
            self.queue_resize()
        return applied

    def reset_image_size(self, anchor) -> None:
        widget = self.anchor_widget(anchor)
        if widget is None:
            return
        width = min(float(widget.natural_width), self.base_max_image_width())
        natural_h = float(widget.natural_height)
        natural_w = float(widget.natural_width)
        if width * natural_h / natural_w > MAX_DEFAULT_IMAGE_HEIGHT:
            width = MAX_DEFAULT_IMAGE_HEIGHT * natural_w / natural_h
        widget.set_base_width(width)
        self._image_changed()
        self.queue_resize()

    def fit_image_width(self, anchor) -> None:
        widget = self.anchor_widget(anchor)
        if widget is None:
            return
        widget.set_base_width(self.base_max_image_width())
        self._image_changed()
        self.queue_resize()

    def delete_image(self, anchor) -> bool:
        widget = self.anchor_widget(anchor)
        if widget is None:
            return False
        buffer = self.buffer
        try:
            it = buffer.get_iter_at_child_anchor(anchor)
        except Exception:
            return False
        if it is None:
            return False
        offset = it.get_offset()
        buffer.begin_user_action()
        try:
            start = buffer.get_iter_at_offset(offset)
            end = buffer.get_iter_at_offset(offset + 1)
            buffer.delete(start, end)
        finally:
            buffer.end_user_action()
        if self._selected_image is anchor:
            self._selected_image = None
        self._image_widgets.pop(anchor, None)
        self._close_image_popover()
        self._image_changed()
        return True

    def _open_image_size_dialog(self, anchor) -> None:
        widget = self.anchor_widget(anchor)
        if widget is None:
            return
        from .dialogs import ImageSizeDialog

        width, height = widget.base_size()
        dialog = ImageSizeDialog(
            width,
            height,
            widget.natural_width,
            widget.natural_height,
            self.base_max_image_width(),
            on_apply=lambda value, a=anchor: self.resize_image(a, value, finished=True),
        )
        root = self.get_root()
        try:
            dialog.present(root if root is not None else self)
        except Exception:
            pass

    def _show_image_menu(self, anchor, widget, x: float, y: float) -> None:
        self._close_image_popover()
        self._select_image(anchor)
        popover = Gtk.Popover()
        popover.set_has_arrow(True)
        try:
            popover.set_parent(self)
        except Exception:
            return
        px, py = float(x), float(y)
        try:
            result = widget.compute_bounds(self)
            bounds = result[1] if isinstance(result, tuple) else result
            if bounds is not None:
                px = float(bounds.get_x()) + px
                py = float(bounds.get_y()) + py
        except Exception:
            pass
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        box.set_size_request(228, -1)
        popover.set_child(box)

        def add_button(text: str, callback, icon_name: str | None = None) -> None:
            button = Gtk.Button()
            button.add_css_class("flat")
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            if icon_name:
                image = Gtk.Image.new_from_icon_name(icon_name)
                image.set_pixel_size(14)
                content.append(image)
            label = Gtk.Label(label=text, xalign=0)
            label.set_hexpand(True)
            content.append(label)
            button.set_child(content)
            button.connect("clicked", lambda *_: (popover.popdown(), callback()))
            box.append(button)

        def add_separator() -> None:
            sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            sep.set_margin_top(4)
            sep.set_margin_bottom(4)
            box.append(sep)

        def current() -> float:
            w = self.anchor_widget(anchor)
            return w.base_width if w is not None else 0.0

        def scale_by(factor: float) -> None:
            self.resize_image(anchor, current() * factor, finished=True)

        def set_fraction(fraction: float) -> None:
            w = self.anchor_widget(anchor)
            if w is None:
                return
            self.resize_image(anchor, w.natural_width * fraction, finished=True)

        header = Gtk.Label(label="Image", xalign=0)
        header.add_css_class("fw-tiny")
        header.add_css_class("fw-dim")
        header.set_margin_start(8)
        header.set_margin_top(4)
        header.set_margin_bottom(2)
        box.append(header)
        add_button("Larger (+10%)", lambda: scale_by(1.1), "zoom-in-symbolic")
        add_button("Smaller (−10%)", lambda: scale_by(1 / 1.1), "zoom-out-symbolic")
        add_separator()
        add_button("Fit page width", lambda: self.fit_image_width(anchor), "view-fullscreen-symbolic")
        add_button("Original size", lambda: self.reset_image_size(anchor), "zoom-original-symbolic")
        add_button("75% of original", lambda: set_fraction(0.75))
        add_button("50% of original", lambda: set_fraction(0.5))
        add_button("25% of original", lambda: set_fraction(0.25))
        add_button(
            "Exact size…",
            lambda: self._open_image_size_dialog(anchor),
            "document-edit-symbolic",
        )
        add_separator()
        add_button("Delete image", lambda: self.delete_image(anchor), "edit-delete-symbolic")

        def on_closed(p) -> None:
            try:
                p.unparent()
            except Exception:
                pass
            if self._image_popover is p:
                self._image_popover = None

        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(px), int(py), 1, 1
        popover.set_pointing_to(rect)
        popover.connect("closed", on_closed)
        self._image_popover = popover
        popover.popup()

    def image_pixbufs(self) -> list[dict]:
        """Return images with their buffer offsets (used by the serializer)."""
        found: list[dict] = []
        it = self.buffer.get_start_iter()
        while not it.is_end():
            anchor = it.get_child_anchor()
            if anchor is not None:
                pixbuf = self.anchor_pixbuf(anchor)
                if pixbuf is not None:
                    width, height = self.anchor_image_size(anchor) or (
                        float(pixbuf.get_width()),
                        float(pixbuf.get_height()),
                    )
                    found.append(
                        {
                            "offset": it.get_offset(),
                            "pixbuf": pixbuf,
                            "anchor": anchor,
                            "width": width,
                            "height": height,
                        }
                    )
            it.forward_char()
        return found

    def is_empty(self) -> bool:
        return self.buffer.get_char_count() == 0

    # ----------------------------------------------------------- key events
    def _on_key_pressed(self, _controller, keyval, _keycode, state) -> bool:
        mods = state & (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.ALT_MASK
            | Gdk.ModifierType.SUPER_MASK
        )
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

        if keyval == Gdk.KEY_Escape:
            if self._selected_image is not None:
                self._deselect_image()
                return True
            self.emit("escape-pressed")
            return True

        if self._selected_image is not None and not mods:
            if keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete, Gdk.KEY_BackSpace):
                anchor = self._selected_image
                return self.delete_image(anchor)

        if self._selected_image is not None and keyval not in (
            Gdk.KEY_Shift_L,
            Gdk.KEY_Shift_R,
            Gdk.KEY_Control_L,
            Gdk.KEY_Control_R,
            Gdk.KEY_Alt_L,
            Gdk.KEY_Alt_R,
            Gdk.KEY_Meta_L,
            Gdk.KEY_Meta_R,
            Gdk.KEY_Super_L,
            Gdk.KEY_Super_R,
        ):
            self._deselect_image()

        if not mods and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if not shift and hasattr(self, "_handle_enter") and self._handle_enter():
                return True
            return False

        if not mods and keyval == Gdk.KEY_Tab:
            if hasattr(self, "_handle_tab") and self._handle_tab(shift):
                return True
            return False

        if not mods and keyval == Gdk.KEY_ISO_Left_Tab:
            if hasattr(self, "_handle_tab") and self._handle_tab(True):
                return True
            return False

        if not mods and keyval == Gdk.KEY_BackSpace:
            if hasattr(self, "_handle_backspace") and self._handle_backspace():
                return True
            return False

        if not mods and hasattr(self, "_handle_smart_typing"):
            if self._handle_smart_typing(keyval, shift):
                return True
        return False

    def _on_right_click(self, gesture, _n_press, x, y) -> None:
        self._deselect_image()
        if hasattr(self, "_show_context_menu"):
            self._show_context_menu(x, y)

    def _on_left_click(self, gesture, _n_press, x, y) -> None:
        self._deselect_image()
        try:
            state = gesture.get_current_event_state()
        except Exception:
            state = 0
        if state & Gdk.ModifierType.CONTROL_MASK:
            it = self.get_iter_at_location(int(x), int(y))
            if it is not None and hasattr(self, "_open_link_at_iter"):
                if self._open_link_at_iter(it):
                    return


def parse_pf_name(name: str) -> dict:
    parts = name[3:].split(",")
    values = {"left": 0, "right": 0, "first": 0, "before": 0, "after": 0, "spacing": 1.0}
    keys = ["left", "right", "first", "before", "after"]
    try:
        for index, key in enumerate(keys):
            values[key] = int(float(parts[index])) if index < len(parts) else 0
        if len(parts) > 5:
            values["spacing"] = max(0.6, min(4.0, float(parts[5])))
    except (ValueError, IndexError):
        pass
    return values
