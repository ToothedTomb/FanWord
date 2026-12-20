"""Dialogs for AI image generation and free photo search."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk, Pango

from .ai import get_config, image_generation_support
from .photos import (
    DEFAULT_PAGE_SIZE,
    MAX_IMAGE_BYTES,
    PhotoResult,
    PhotoSearchError,
    download_image,
    search_photos,
)

PHOTO_SUGGESTIONS = (
    "mountains",
    "ocean",
    "forest",
    "sunset",
    "city skyline",
    "flowers",
    "space",
    "coffee",
    "dogs",
    "abstract",
)

IMAGE_STYLE_CHIPS = (
    ("Photo", "photorealistic photograph, natural lighting"),
    ("Watercolor", "watercolor painting"),
    ("Digital art", "digital art illustration"),
    ("Oil painting", "oil painting"),
    ("Sketch", "pencil sketch"),
    ("3D render", "3D render"),
    ("Minimal", "minimalist style, clean background"),
)


def decode_image_bytes(data: bytes) -> GdkPixbuf.Pixbuf:
    """Decode raw image bytes into a GdkPixbuf, raising ValueError on bad data."""
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(data)
        loader.close()
        pixbuf = loader.get_pixbuf()
    except Exception:
        try:
            loader.close()
        except Exception:
            pass
        raise ValueError("Unsupported or corrupt image data") from None
    if pixbuf is None:
        raise ValueError("Could not decode image data")
    return pixbuf


def make_thumbnail_pixbuf(
    pixbuf: GdkPixbuf.Pixbuf, width: int = 196, height: int = 124
) -> GdkPixbuf.Pixbuf:
    """Centre-crop and scale *pixbuf* to a small fixed-size thumbnail.

    Scaling down before handing the texture to Gtk.Picture keeps the photo
    card's natural width compact (large source images would otherwise force
    the FlowBox into a single column).
    """
    try:
        sw = int(pixbuf.get_width())
        sh = int(pixbuf.get_height())
        if sw <= 0 or sh <= 0:
            return pixbuf
        scale = max(width / sw, height / sh)
        nw = max(width, int(round(sw * scale)))
        nh = max(height, int(round(sh * scale)))
        scaled = pixbuf.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
        if scaled is None:
            return pixbuf
        x = max(0, (nw - width) // 2)
        y = max(0, (nh - height) // 2)
        return scaled.new_subpixbuf(x, y, width, height)
    except Exception:
        return pixbuf


# ============================================================ photo search
class PhotoCard(Gtk.Button):
    """A clickable photo result with a lazily loaded thumbnail."""

    def __init__(self, photo: PhotoResult, on_click) -> None:
        super().__init__()
        self.photo = photo
        self.add_css_class("fw-photo-card")
        self.set_tooltip_text(photo.credit_line() + "\nClick to insert into the document")
        self.set_valign(Gtk.Align.START)
        self.set_halign(Gtk.Align.FILL)
        self.set_hexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)

        self.thumb = Gtk.Overlay()
        self.thumb.add_css_class("fw-photo-thumb")
        self.thumb.set_size_request(196, 124)
        self.thumb.set_overflow(Gtk.Overflow.HIDDEN)
        self.picture = Gtk.Picture()
        self.picture.set_content_fit(Gtk.ContentFit.COVER)
        self.picture.set_hexpand(True)
        self.picture.set_vexpand(True)
        self.picture.set_can_shrink(True)
        self.thumb.set_child(self.picture)
        self.fallback = Gtk.Image.new_from_icon_name("image-x-generic-symbolic")
        self.fallback.set_pixel_size(34)
        self.fallback.add_css_class("fw-dim")
        self.fallback.set_halign(Gtk.Align.CENTER)
        self.fallback.set_valign(Gtk.Align.CENTER)
        self.fallback.set_visible(False)
        self.thumb.add_overlay(self.fallback)
        self.spinner = Gtk.Spinner()
        self.spinner.set_halign(Gtk.Align.CENTER)
        self.spinner.set_valign(Gtk.Align.CENTER)
        self.spinner.set_size_request(26, 26)
        self.thumb.add_overlay(self.spinner)
        self.spinner.start()
        box.append(self.thumb)

        self.title_label = Gtk.Label(label=photo.title or "Untitled", xalign=0)
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.title_label.set_max_width_chars(26)
        self.title_label.add_css_class("fw-photo-title")
        box.append(self.title_label)
        meta_bits = [bit for bit in (photo.creator, photo.license) if bit]
        self.meta_label = Gtk.Label(
            label=" \u00b7 ".join(meta_bits) or photo.source, xalign=0
        )
        self.meta_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.meta_label.set_max_width_chars(26)
        self.meta_label.add_css_class("fw-photo-meta")
        box.append(self.meta_label)
        self.set_child(box)
        self.connect("clicked", lambda _b: on_click(photo, self))

    def set_thumbnail(self, texture) -> None:
        self.spinner.stop()
        self.spinner.set_visible(False)
        self.fallback.set_visible(False)
        self.picture.set_paintable(texture)

    def set_thumbnail_failed(self) -> None:
        self.spinner.stop()
        self.spinner.set_visible(False)
        self.fallback.set_visible(True)


class PhotoSearchDialog(Adw.Dialog):
    """Search Openverse / Wikimedia Commons and insert the chosen photo."""

    def __init__(self, window, initial_query: str = "", on_pick=None) -> None:
        super().__init__()
        self.window = window
        self._on_pick = on_pick
        self._closed = False
        self._search_gen = 0
        self._thumb_gen = 0
        self._cancel: threading.Event | None = None
        self._executor: ThreadPoolExecutor | None = None
        self._busy = False
        self._cards: list[PhotoCard] = []
        self._results: list[PhotoResult] = []
        self._query = ""
        self._executor_slots: list = []

        self.set_title("Find photos")
        self.set_content_width(820)
        self.set_content_height(700)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(
                title="Find photos",
                subtitle="Free images from Openverse & Wikimedia Commons",
            )
        )
        toolbar.add_top_bar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)

        search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text("Search free photos \u2014 e.g. mountain sunrise")
        self.entry.set_hexpand(True)
        self.entry.connect("activate", self._on_search_activate)
        search_row.append(self.entry)
        self.search_btn = Gtk.Button(label="Search")
        self.search_btn.add_css_class("suggested-action")
        self.search_btn.connect("clicked", lambda _b: self.start_search())
        search_row.append(self.search_btn)
        self.spinner = Gtk.Spinner()
        self.spinner.set_valign(Gtk.Align.CENTER)
        self.spinner.set_visible(False)
        search_row.append(self.spinner)
        root.append(search_row)

        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.credit_check = Gtk.CheckButton(label="Add photo credit caption")
        self.credit_check.set_active(True)
        self.credit_check.set_tooltip_text(
            "Insert an italic caption with the title, creator, licence and source"
        )
        opts.append(self.credit_check)
        hint = Gtk.Label(label="Click a photo to insert it at the cursor.", xalign=1)
        hint.set_hexpand(True)
        hint.add_css_class("fw-tiny")
        hint.add_css_class("fw-dim")
        opts.append(hint)
        root.append(opts)

        chips = Gtk.FlowBox()
        chips.set_selection_mode(Gtk.SelectionMode.NONE)
        chips.set_max_children_per_line(6)
        chips.set_column_spacing(6)
        chips.set_row_spacing(6)
        for word in PHOTO_SUGGESTIONS:
            chip = Gtk.Button(label=word)
            chip.add_css_class("flat")
            chip.add_css_class("fw-ai-chip")
            chip.set_tooltip_text(f"Search for {word}")
            chip.connect("clicked", self._on_suggestion, word)
            chips.append(chip)
        root.append(chips)

        self.status = Gtk.Label(
            label="Search for free photos to insert into your document.",
            xalign=0,
            wrap=True,
        )
        self.status.add_css_class("fw-tiny")
        self.status.add_css_class("fw-dim")
        root.append(self.status)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        scroller.add_css_class("fw-photo-scroll")
        self.flow = Gtk.FlowBox()
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_homogeneous(True)
        self.flow.set_max_children_per_line(3)
        self.flow.set_min_children_per_line(1)
        self.flow.set_column_spacing(12)
        self.flow.set_row_spacing(12)
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_margin_top(2)
        self.flow.set_margin_bottom(8)
        self.flow.set_margin_start(2)
        self.flow.set_margin_end(8)
        scroller.set_child(self.flow)
        root.append(scroller)

        toolbar.set_content(root)
        self.set_child(toolbar)
        self.connect("closed", self._on_closed)

        query = " ".join((initial_query or "").split())
        if query:
            self.entry.set_text(query)
            self.start_search(query)

    # ----------------------------------------------------------- lifecycle
    def _on_closed(self, *_args) -> None:
        self._closed = True
        self._cancel_work()

    def _cancel_work(self) -> None:
        self._search_gen += 1
        self._thumb_gen += 1
        if self._cancel is not None:
            self._cancel.set()
        self._cancel = None
        if self._executor is not None:
            try:
                self._executor.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            self._executor = None
        self._busy = False

    def _set_loading(self, loading: bool) -> None:
        self.spinner.set_visible(bool(loading))
        if loading:
            self.spinner.start()
        else:
            self.spinner.stop()
        self.search_btn.set_sensitive(not loading)

    def _clear_cards(self) -> None:
        self._cards.clear()
        self._results = []
        while True:
            child = self.flow.get_first_child()
            if child is None:
                break
            self.flow.remove(child)

    def _on_suggestion(self, _button, word: str) -> None:
        self.entry.set_text(word)
        self.start_search(word)

    def _on_search_activate(self, _entry) -> None:
        self.start_search(self.entry.get_text())

    # -------------------------------------------------------------- search
    def start_search(self, query: str | None = None) -> None:
        if self._closed:
            return
        if query is None:
            query = self.entry.get_text()
        else:
            self.entry.set_text(query)
        query = " ".join(str(query or "").split())
        if not query:
            self.status.set_label("Type something to search for, e.g. \u201cmountain sunrise\u201d.")
            self.entry.grab_focus()
            return
        self._cancel_work()
        self._search_gen += 1
        gen = self._search_gen
        cancel = threading.Event()
        self._cancel = cancel
        self._query = query
        self._clear_cards()
        self._set_loading(True)
        self.status.set_label(f"Searching for \u201c{query}\u201d\u2026")

        def worker():
            try:
                results = search_photos(
                    query, page_size=DEFAULT_PAGE_SIZE, cancel_event=cancel
                )
                error = None
            except PhotoSearchError as exc:
                results = None
                error = str(exc)
            except Exception as exc:  # pragma: no cover - defensive
                results = None
                error = f"Photo search failed: {exc}"
            GLib.idle_add(self._on_search_done, gen, query, results, error)

        threading.Thread(
            target=worker, name="fanword-photo-search", daemon=True
        ).start()

    def _on_search_done(self, gen, query, results, error) -> bool:
        if self._closed or gen != self._search_gen:
            return False
        self._set_loading(False)
        if error:
            self.status.set_label(f"\u26a0 {error}")
            return False
        results = list(results or [])
        if not results:
            self.status.set_label(
                f"No photos found for \u201c{query}\u201d. Try a different search."
            )
            return False
        self._results = results
        self.status.set_label(
            f"{len(results)} photo{'s' if len(results) != 1 else ''} for "
            f"\u201c{query}\u201d \u2014 click one to insert it."
        )
        cancel = self._cancel
        self._thumb_gen += 1
        tgen = self._thumb_gen
        try:
            self._executor = ThreadPoolExecutor(
                max_workers=4, thread_name_prefix="fanword-thumb"
            )
        except Exception:
            self._executor = None
        for photo in results:
            card = PhotoCard(photo, self._choose)
            self._cards.append(card)
            self.flow.append(card)
            if self._executor is not None:
                self._executor.submit(self._load_thumb, tgen, card, photo, cancel)
        return False

    # ---------------------------------------------------------- thumbnails
    def _load_thumb(self, tgen, card: PhotoCard, photo: PhotoResult, cancel) -> None:
        if cancel is not None and cancel.is_set():
            return
        url = photo.thumbnail_url or photo.image_url
        try:
            data = download_image(
                url, timeout=20, max_bytes=4 * 1024 * 1024, cancel_event=cancel
            )
            pixbuf = decode_image_bytes(data)
            error = None
        except Exception as exc:
            pixbuf = None
            error = str(exc)
        GLib.idle_add(self._apply_thumb, tgen, card, pixbuf, error)

    def _apply_thumb(self, tgen, card: PhotoCard, pixbuf, error) -> bool:
        if self._closed or tgen != self._thumb_gen:
            return False
        if card.get_parent() is None:
            return False
        if pixbuf is not None:
            try:
                thumb = make_thumbnail_pixbuf(pixbuf)
                texture = Gdk.Texture.new_for_pixbuf(thumb)
                card.set_thumbnail(texture)
                return False
            except Exception:
                pass
        card.set_thumbnail_failed()
        return False

    # -------------------------------------------------------------- choose
    def _choose(self, photo: PhotoResult, _card) -> None:
        if self._busy or self._closed:
            return
        self._busy = True
        self._set_loading(True)
        self.status.set_label(f"Downloading \u201c{photo.title or 'photo'}\u201d\u2026")
        cancel = self._cancel

        def worker():
            try:
                data = download_image(
                    photo.image_url,
                    max_bytes=MAX_IMAGE_BYTES,
                    cancel_event=cancel,
                )
                error = None
            except Exception as exc:
                data = None
                error = str(exc)
            GLib.idle_add(self._on_choose_done, photo, data, error)

        threading.Thread(
            target=worker, name="fanword-photo-download", daemon=True
        ).start()

    def _on_choose_done(self, photo, data, error) -> bool:
        self._busy = False
        if self._closed:
            return False
        self._set_loading(False)
        if error:
            self.status.set_label(f"\u26a0 {error}")
            return False
        try:
            pixbuf = decode_image_bytes(data or b"")
        except Exception:
            self.status.set_label(
                "\u26a0 That photo could not be decoded as an image. Try another result."
            )
            return False
        if not callable(self._on_pick):
            self.close()
            return False
        try:
            inserted = self._on_pick(
                photo, pixbuf, bool(self.credit_check.get_active())
            )
        except Exception as exc:  # pragma: no cover - defensive
            self.status.set_label(f"\u26a0 Could not insert the photo: {exc}")
            return False
        if inserted is False:
            self.status.set_label("\u26a0 Could not insert the photo into the document.")
            return False
        self.close()
        return False


# ======================================================== image prompt dialog
class ImagePromptDialog(Adw.Dialog):
    """Ask for an image description, then hand it to the AI image generator."""

    def __init__(self, window, on_generate=None, initial_text: str = "") -> None:
        super().__init__()
        self.window = window
        self.on_generate = on_generate
        config = get_config(window.settings)
        supported, reason = image_generation_support(config)
        self._supported = supported

        self.set_title("Generate an image")
        self.set_content_width(520)
        self.set_content_height(470)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        subtitle = (
            f"{config.provider.name} \u00b7 {config.model}"
            if config.configured
            else "Set up an AI provider first"
        )
        header.set_title_widget(
            Adw.WindowTitle(title="Generate an image", subtitle=subtitle)
        )
        toolbar.add_top_bar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(16)
        root.set_margin_bottom(12)
        root.set_margin_start(18)
        root.set_margin_end(18)

        intro = Gtk.Label(
            label=(
                "Describe the picture you want. FanWord will generate it with AI "
                "and paste it straight into your document at the cursor."
            ),
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("fw-dim")
        root.append(intro)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("fw-ai-input-frame")
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(104)
        scroller.set_max_content_height(170)
        scroller.set_propagate_natural_height(True)
        self.prompt_view = Gtk.TextView()
        self.prompt_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.prompt_view.set_accepts_tab(False)
        self.prompt_view.set_top_margin(10)
        self.prompt_view.set_bottom_margin(10)
        self.prompt_view.set_left_margin(10)
        self.prompt_view.set_right_margin(10)
        self.prompt_view.add_css_class("fw-ai-input")
        self.prompt_view.get_buffer().set_text(initial_text or "")
        self.prompt_view.get_buffer().connect("changed", self._on_changed)
        self.prompt_view.set_size_request(-1, 100)
        scroller.set_child(self.prompt_view)
        frame.append(scroller)
        root.append(frame)

        style_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        style_title = Gtk.Label(label="Add a style", xalign=0)
        style_title.add_css_class("fw-tiny")
        style_title.add_css_class("fw-dim")
        style_row.append(style_title)
        chips = Gtk.FlowBox()
        chips.set_selection_mode(Gtk.SelectionMode.NONE)
        chips.set_max_children_per_line(4)
        chips.set_column_spacing(6)
        chips.set_row_spacing(6)
        for label, suffix in IMAGE_STYLE_CHIPS:
            chip = Gtk.Button(label=label)
            chip.add_css_class("flat")
            chip.add_css_class("fw-ai-chip")
            chip.set_tooltip_text(f"Add \u201c{suffix}\u201d to your prompt")
            chip.connect("clicked", self._on_style_chip, suffix)
            chips.append(chip)
        style_row.append(chips)
        root.append(style_row)

        self.warning = Gtk.Label(label="", xalign=0, wrap=True)
        self.warning.add_css_class("fw-danger")
        self.warning.set_visible(False)
        root.append(self.warning)
        if not supported:
            self.warning.set_label("\u26a0 " + reason)
            self.warning.set_visible(True)

        tip = Gtk.Label(
            label=(
                "Image generation uses your AI provider (OpenAI, Google Gemini, "
                "xAI, OpenRouter or a compatible custom endpoint)."
            ),
            xalign=0,
            wrap=True,
        )
        tip.add_css_class("fw-tiny")
        tip.add_css_class("fw-dim")
        root.append(tip)

        toolbar.set_content(root)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_halign(Gtk.Align.END)
        footer.set_margin_top(10)
        footer.set_margin_bottom(10)
        footer.set_margin_start(14)
        footer.set_margin_end(14)
        settings_btn = Gtk.Button(label="AI settings\u2026")
        settings_btn.add_css_class("flat")
        settings_btn.set_visible(not supported)
        settings_btn.connect("clicked", self._on_open_settings)
        footer.append(settings_btn)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _b: self.close())
        footer.append(cancel)
        self.generate_btn = Gtk.Button(label="Generate & Insert")
        self.generate_btn.add_css_class("suggested-action")
        self.generate_btn.set_sensitive(supported)
        self.generate_btn.connect("clicked", lambda _b: self._submit())
        footer.append(self.generate_btn)
        toolbar.add_bottom_bar(footer)
        self.set_child(toolbar)

    def _prompt(self) -> str:
        buf = self.prompt_view.get_buffer()
        start, end = buf.get_bounds()
        return buf.get_text(start, end, False).strip()

    def _on_changed(self, *_args) -> None:
        if self.warning.get_visible() and self._supported:
            self.warning.set_visible(False)

    def _on_style_chip(self, _button, suffix: str) -> None:
        buf = self.prompt_view.get_buffer()
        current = self._prompt()
        if not current:
            new_text = suffix
        elif suffix.lower() in current.lower():
            new_text = current
        else:
            new_text = current.rstrip(" ,.") + ", " + suffix
        buf.set_text(new_text)
        buf.place_cursor(buf.get_end_iter())
        self.prompt_view.grab_focus()

    def _on_open_settings(self, _button) -> None:
        self.close()
        try:
            self.window.action_ai_settings()
        except Exception:
            pass

    def _submit(self) -> bool:
        if not self._supported:
            return False
        text = self._prompt()
        if not text:
            self.warning.set_label("\u26a0 Describe the picture you want to generate.")
            self.warning.set_visible(True)
            self.prompt_view.grab_focus()
            return False
        self.warning.set_visible(False)
        callback = self.on_generate
        self.close()
        if callable(callback):
            callback(text)
        return True
