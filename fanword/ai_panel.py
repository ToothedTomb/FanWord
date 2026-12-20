"""AI assistant sidebar panel and provider/API-key setup dialog."""

from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")

from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from .ai import (
    PROVIDERS,
    AIError,
    build_messages,
    build_system_prompt,
    clean_assistant_text,
    generate_image,
    get_config,
    image_generation_support,
    normalize_model,
    provider_by_key,
    provider_supports_images,
    stream_chat,
    store_config,
)
from .dialogs import esc_markup
from .photo_dialog import (
    ImagePromptDialog,
    PhotoSearchDialog,
    decode_image_bytes,
)

QUICK_ACTIONS = [
    ("continue", "Continue writing", "Continue, improve, shorten…"),
    ("improve", "Improve writing", "Polish clarity and flow"),
    ("shorten", "Make it shorter", "Say the same in fewer words"),
    ("grammar", "Fix grammar", "Spelling and punctuation"),
    ("summarize", "Summarize", "Key points, brief"),
    ("image", "Generate image", "Create a picture and paste it into the document"),
    ("photos", "Find photos", "Search free photos and insert one"),
]


def _icon_button(icon: str, tooltip: str, callback) -> Gtk.Button:
    button = Gtk.Button.new_from_icon_name(icon)
    button.add_css_class("flat")
    button.set_tooltip_text(tooltip)
    button.connect("clicked", lambda _b: callback())
    return button


# ============================================================ setup dialog
class AISetupDialog(Adw.Dialog):
    """Ask the user for a provider and API key, then save them locally."""

    def __init__(self, window, on_saved=None, provider_key: str | None = None) -> None:
        super().__init__()
        self.window = window
        self.settings = window.settings
        self.on_saved = on_saved
        self._guard = False

        self._keys = dict(self.settings.get("ai_keys", {}) or {})
        self._models = dict(self.settings.get("ai_models", {}) or {})
        self._urls = dict(self.settings.get("ai_base_urls", {}) or {})
        self._image_models = dict(self.settings.get("ai_image_models", {}) or {})
        current = provider_by_key(provider_key or self.settings.get("ai_provider", "openai"))
        self._index = PROVIDERS.index(current)

        self.set_title("AI Assistant Setup")
        self.set_content_width(540)
        self.set_content_height(690)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(title="AI Assistant", subtitle="Connect a provider")
        )
        toolbar.add_top_bar(header)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        # Hero.
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hero.set_halign(Gtk.Align.CENTER)
        badge = Gtk.Label(label="✦")
        badge.add_css_class("fw-ai-hero-badge")
        badge.set_halign(Gtk.Align.CENTER)
        hero.append(badge)
        title = Gtk.Label(label="Connect an AI provider")
        title.add_css_class("fw-ai-hero-title")
        title.set_halign(Gtk.Align.CENTER)
        hero.append(title)
        subtitle = Gtk.Label(
            label=(
                "Paste an API key and FanWord's assistant can chat, brainstorm "
                "and write straight into your document."
            ),
            wrap=True,
            justify=Gtk.Justification.CENTER,
            max_width_chars=46,
        )
        subtitle.add_css_class("fw-dim")
        subtitle.set_halign(Gtk.Align.CENTER)
        hero.append(subtitle)
        box.append(hero)

        # Provider group.
        group = Adw.PreferencesGroup(title="Provider")
        self.provider_row = Adw.ComboRow()
        self.provider_row.set_title("AI service")
        self.provider_row.set_model(
            Gtk.StringList.new([provider.name for provider in PROVIDERS])
        )
        self.provider_row.set_selected(self._index)
        self.provider_row.connect("notify::selected", self._on_provider_changed)
        group.add(self.provider_row)
        box.append(group)

        self.blurb = Gtk.Label(label="", xalign=0, wrap=True, max_width_chars=52)
        self.blurb.add_css_class("fw-tiny")
        self.blurb.add_css_class("fw-dim")
        self.blurb.set_margin_start(10)
        self.blurb.set_margin_end(10)
        box.append(self.blurb)

        # Credentials group.
        creds = Adw.PreferencesGroup(title="Credentials")
        self.key_row = Adw.PasswordEntryRow()
        self.key_row.set_title("API key")
        if hasattr(self.key_row, "set_show_apply_button"):
            self.key_row.set_show_apply_button(False)
        creds.add(self.key_row)

        self.model_row = Adw.EntryRow()
        self.model_row.set_title("Model")
        if hasattr(self.model_row, "set_show_apply_button"):
            self.model_row.set_show_apply_button(False)
        creds.add(self.model_row)

        self.image_model_row = Adw.EntryRow()
        self.image_model_row.set_title("Image model (optional)")
        self.image_model_row.set_tooltip_text(
            "Model used for AI image generation. Leave blank to use the provider's default "
            "(for example gpt-image-1 or gemini-2.5-flash-image)."
        )
        if hasattr(self.image_model_row, "set_show_apply_button"):
            self.image_model_row.set_show_apply_button(False)
        creds.add(self.image_model_row)

        self.url_row = Adw.EntryRow()
        self.url_row.set_title("Base URL")
        if hasattr(self.url_row, "set_show_apply_button"):
            self.url_row.set_show_apply_button(False)
        creds.add(self.url_row)
        box.append(creds)

        self.get_key_btn = Gtk.Button()
        self.get_key_btn.add_css_class("flat")
        self.get_key_btn.add_css_class("fw-link-btn")
        self.get_key_btn.set_child(Gtk.Label(label="Get an API key ↗"))
        self.get_key_btn.set_halign(Gtk.Align.START)
        self.get_key_btn.set_margin_start(8)
        self.get_key_btn.connect("clicked", self._on_get_key)
        box.append(self.get_key_btn)

        self.models_label = Gtk.Label(label="Suggested models", xalign=0)
        self.models_label.add_css_class("fw-tiny")
        self.models_label.add_css_class("fw-dim")
        self.models_label.set_margin_start(10)
        box.append(self.models_label)
        self.model_chips = Gtk.FlowBox()
        self.model_chips.set_selection_mode(Gtk.SelectionMode.NONE)
        self.model_chips.set_max_children_per_line(3)
        self.model_chips.set_column_spacing(6)
        self.model_chips.set_row_spacing(6)
        self.model_chips.set_margin_start(8)
        self.model_chips.set_margin_end(8)
        self.model_chips.set_halign(Gtk.Align.START)
        box.append(self.model_chips)

        self.url_hint = Gtk.Label(label="", xalign=0, wrap=True, max_width_chars=52)
        self.url_hint.add_css_class("fw-tiny")
        self.url_hint.add_css_class("fw-dim")
        self.url_hint.set_margin_start(10)
        self.url_hint.set_margin_end(10)
        box.append(self.url_hint)

        self.privacy = Gtk.Label(label="", xalign=0, wrap=True, max_width_chars=54)
        self.privacy.add_css_class("fw-tiny")
        self.privacy.add_css_class("fw-dim")
        self.privacy.set_margin_start(10)
        self.privacy.set_margin_end(10)
        box.append(self.privacy)

        self.error_label = Gtk.Label(label="", xalign=0, wrap=True)
        self.error_label.add_css_class("fw-danger")
        self.error_label.set_margin_start(10)
        self.error_label.set_margin_end(10)
        self.error_label.set_visible(False)
        box.append(self.error_label)

        scroller.set_child(box)
        toolbar.set_content(scroller)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_halign(Gtk.Align.END)
        footer.set_margin_top(10)
        footer.set_margin_bottom(10)
        footer.set_margin_start(14)
        footer.set_margin_end(14)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _b: self.close())
        self.save_btn = Gtk.Button(label="Save & Start Writing")
        self.save_btn.add_css_class("suggested-action")
        self.save_btn.connect("clicked", lambda _b: self._save())
        footer.append(cancel)
        footer.append(self.save_btn)
        toolbar.add_bottom_bar(footer)
        self.set_child(toolbar)

        self.key_row.set_text(str(self._keys.get(current.key, "") or ""))
        self.model_row.set_text(
            normalize_model(current, self._models.get(current.key, ""))
        )
        self.image_model_row.set_text(
            str(self._image_models.get(current.key, "") or "")
        )
        self.url_row.set_text(
            str(self._urls.get(current.key, "") or "") or current.base_url
        )
        self._refresh_provider_ui()

    # ------------------------------------------------------------- provider
    @property
    def provider(self):
        return PROVIDERS[self._index]

    def _commit_current(self) -> None:
        provider = self.provider
        self._keys[provider.key] = self.key_row.get_text().strip()
        self._models[provider.key] = normalize_model(
            provider, self.model_row.get_text()
        )
        image_model = self.image_model_row.get_text().strip()
        if image_model:
            self._image_models[provider.key] = image_model
        else:
            self._image_models.pop(provider.key, None)
        if provider.allows_base_url:
            self._urls[provider.key] = self.url_row.get_text().strip()

    def _on_provider_changed(self, row, _pspec) -> None:
        if self._guard:
            return
        index = int(row.get_selected())
        if index == self._index or not (0 <= index < len(PROVIDERS)):
            return
        self._commit_current()
        self._index = index
        provider = self.provider
        self.key_row.set_text(str(self._keys.get(provider.key, "") or ""))
        self.model_row.set_text(
            normalize_model(provider, self._models.get(provider.key, ""))
        )
        self.image_model_row.set_text(
            str(self._image_models.get(provider.key, "") or "")
        )
        self.url_row.set_text(
            str(self._urls.get(provider.key, "") or "") or provider.base_url
        )
        self._refresh_provider_ui()

    def _refresh_provider_ui(self) -> None:
        provider = self.provider
        self.blurb.set_label(provider.blurb)
        self.key_row.set_visible(True)
        self.key_row.set_sensitive(provider.needs_key or provider.key == "custom")
        if provider.needs_key:
            self.key_row.set_title(f"{provider.name} API key")
        else:
            self.key_row.set_title("API key (optional)")
        self.image_model_row.set_visible(provider_supports_images(provider))
        self.url_row.set_visible(provider.allows_base_url)
        if provider.key == "custom":
            self.url_row.set_title("Base URL (OpenAI-compatible)")
            self.url_hint.set_label(
                "Example: https://api.example.com/v1 — FanWord calls <base>/chat/completions."
            )
        elif provider.key == "ollama":
            self.url_row.set_title("Server URL")
            self.url_hint.set_label(
                "Default: http://localhost:11434/v1 — start Ollama locally, no key needed."
            )
        else:
            self.url_hint.set_label("")
        self.url_hint.set_visible(bool(self.url_hint.get_label()))

        has_link = bool(provider.keys_url)
        self.get_key_btn.set_visible(has_link)
        if has_link:
            self.get_key_btn.set_tooltip_text(provider.keys_url)

        while True:
            child = self.model_chips.get_first_child()
            if child is None:
                break
            self.model_chips.remove(child)
        for model in provider.models:
            chip = Gtk.Button(label=model)
            chip.add_css_class("flat")
            chip.add_css_class("fw-ai-chip")
            chip.set_tooltip_text(f"Use {model}")
            chip.connect("clicked", self._on_model_chip, model)
            self.model_chips.append(chip)
        self.models_label.set_visible(bool(provider.models))
        self.model_chips.set_visible(bool(provider.models))

        if provider.needs_key:
            self.privacy.set_label(
                "Your key is stored locally in ~/.config/fanword/config.json and is "
                f"only sent to {provider.name}. Nothing is shared with anyone else."
            )
        elif provider.key == "custom":
            self.privacy.set_label(
                "An API key is optional for custom endpoints. Anything you enter is "
                "stored locally and sent only to the server URL above."
            )
        else:
            self.privacy.set_label(
                "No API key is required for this provider. Requests go directly to "
                "the server URL above."
            )

    def _on_model_chip(self, _button, model: str) -> None:
        self.model_row.set_text(model)
        self._hide_error()

    def _on_get_key(self, _button) -> None:
        url = self.provider.keys_url
        if not url:
            return
        try:
            launcher = Gtk.UriLauncher.new(url)
            launcher.launch(self.get_root() or self, None, None)
        except Exception:
            try:
                launcher = Gtk.UriLauncher.new(url)
                launcher.launch(self.window, None, None)
            except Exception:
                pass

    # ---------------------------------------------------------------- save
    def _hide_error(self) -> None:
        self.error_label.set_visible(False)

    def _show_error(self, message: str) -> None:
        self.error_label.set_label(message)
        self.error_label.set_visible(True)

    def _save(self) -> bool:
        provider = self.provider
        api_key = self.key_row.get_text().strip()
        model = normalize_model(provider, self.model_row.get_text())
        base_url = self.url_row.get_text().strip()
        if provider.needs_key and not api_key:
            self._show_error(f"Enter your {provider.name} API key to continue.")
            self.key_row.grab_focus()
            return False
        if provider.key == "custom":
            if not base_url:
                self._show_error("Enter the base URL of your OpenAI-compatible server.")
                self.url_row.grab_focus()
                return False
            if not base_url.startswith(("http://", "https://")):
                self._show_error("Base URL must start with http:// or https://.")
                self.url_row.grab_focus()
                return False
        if provider.allows_base_url and base_url and not base_url.startswith(
            ("http://", "https://")
        ):
            self._show_error("Server URL must start with http:// or https://.")
            self.url_row.grab_focus()
            return False
        if not model:
            self._show_error("Enter a model name to use.")
            self.model_row.grab_focus()
            return False

        self._keys[provider.key] = api_key
        self._models[provider.key] = model
        image_model = self.image_model_row.get_text().strip()
        if image_model:
            self._image_models[provider.key] = image_model
        else:
            self._image_models.pop(provider.key, None)
        if provider.allows_base_url:
            self._urls[provider.key] = base_url
        store_config(
            self.settings,
            provider.key,
            self._keys,
            self._models,
            self._urls,
            image_models=self._image_models,
        )
        self._hide_error()
        callback = self.on_saved
        self.close()
        if callable(callback):
            try:
                callback()
            except Exception:
                pass
        return True


# =========================================================== chat panel
class AIAssistantPanel(Gtk.Box):
    """Sidebar chatbot that can stream answers straight into the document."""

    def __init__(self, window) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.window = window
        self.settings = window.settings
        self.add_css_class("fw-ai-panel")
        self.set_vexpand(True)
        self.set_hexpand(True)

        self._history: list[dict] = []
        self._bubbles: list[dict] = []
        self._streaming = False
        self._stream_gen = 0
        self._queue: list[str] = []
        self._stream_done = False
        self._stream_error: str | None = None
        self._stream_text = ""
        self._cancel_event: threading.Event | None = None
        self._pump_source = 0
        self._current: dict | None = None
        self._write_target: dict | None = None
        self._pending_send: tuple[str, bool] | None = None
        self._pending_then = None
        self._setup_dialog: AISetupDialog | None = None
        self._quick_buttons: dict[str, Gtk.Button] = {}
        self._photo_dialog: PhotoSearchDialog | None = None
        self._prompt_dialog: ImagePromptDialog | None = None
        self._image_busy = False
        self._image_gen = 0
        self._image_cancel: threading.Event | None = None
        self._image_bubble: dict | None = None

        self._build()
        self.refresh_config()

    # ------------------------------------------------------------------ ui
    def _build(self) -> None:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.add_css_class("fw-ai-header")
        spark = Gtk.Label(label="✦")
        spark.add_css_class("fw-ai-spark")
        spark.set_valign(Gtk.Align.CENTER)
        header.append(spark)
        title = Gtk.Label(label="AI Assistant", xalign=0)
        title.add_css_class("fw-sidebar-title")
        title.set_hexpand(True)
        header.append(title)
        self._settings_btn = _icon_button(
            "dialog-password-symbolic", "AI provider & API key", self.open_setup
        )
        header.append(self._settings_btn)
        self._clear_btn = _icon_button(
            "edit-clear-all-symbolic", "New chat", self.new_chat
        )
        header.append(self._clear_btn)
        self.append(header)

        # Not-configured connect card.
        self._connect_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._connect_card.add_css_class("fw-ai-connect")
        self._connect_card.set_valign(Gtk.Align.CENTER)
        self._connect_card.set_vexpand(True)
        self._connect_card.set_margin_start(14)
        self._connect_card.set_margin_end(14)
        self._connect_card.set_margin_top(12)
        self._connect_card.set_margin_bottom(12)
        card_badge = Gtk.Label(label="✦")
        card_badge.add_css_class("fw-ai-hero-badge")
        card_badge.set_halign(Gtk.Align.CENTER)
        self._connect_card.append(card_badge)
        card_title = Gtk.Label(label="Connect an AI provider")
        card_title.add_css_class("fw-ai-connect-title")
        card_title.set_halign(Gtk.Align.CENTER)
        self._connect_card.append(card_title)
        self._connect_body = Gtk.Label(
            label=(
                "Add an API key once and FanWord's AI assistant can chat, "
                "brainstorm and write directly into your document."
            ),
            wrap=True,
            justify=Gtk.Justification.CENTER,
            max_width_chars=34,
        )
        self._connect_body.add_css_class("fw-dim")
        self._connect_card.append(self._connect_body)
        setup_btn = Gtk.Button(label="Set up API key…")
        setup_btn.add_css_class("fw-ai-setup-btn")
        setup_btn.set_halign(Gtk.Align.CENTER)
        setup_btn.set_margin_top(4)
        setup_btn.connect("clicked", lambda _b: self.open_setup())
        self._connect_card.append(setup_btn)
        self.append(self._connect_card)

        # Configured status strip.
        self._status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._status_bar.add_css_class("fw-ai-status")
        dot = Gtk.Label(label="●")
        dot.add_css_class("fw-ai-dot")
        dot.set_valign(Gtk.Align.CENTER)
        self._status_bar.append(dot)
        self._status_label = Gtk.Label(label="", xalign=0)
        self._status_label.add_css_class("fw-ai-status-text")
        self._status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._status_label.set_hexpand(True)
        self._status_bar.append(self._status_label)
        change_btn = Gtk.Button(label="Change")
        change_btn.add_css_class("flat")
        change_btn.add_css_class("fw-link-btn")
        change_btn.set_tooltip_text("Change AI provider, model or API key")
        change_btn.connect("clicked", lambda _b: self.open_setup())
        self._status_bar.append(change_btn)
        self.append(self._status_bar)

        # Chat transcript.
        self._scroller = Gtk.ScrolledWindow()
        self._scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroller.set_vexpand(True)
        self._scroller.set_hexpand(True)
        self._scroller.add_css_class("fw-ai-scroll")
        self._chat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._chat_box.set_margin_top(6)
        self._chat_box.set_margin_bottom(10)
        self._chat_box.set_margin_start(10)
        self._chat_box.set_margin_end(10)

        self._empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._empty.add_css_class("fw-ai-empty")
        self._empty.set_margin_top(10)
        empty_spark = Gtk.Label(label="✦")
        empty_spark.add_css_class("fw-ai-hero-badge")
        empty_spark.set_halign(Gtk.Align.CENTER)
        self._empty.append(empty_spark)
        empty_title = Gtk.Label(label="How can I help you write?")
        empty_title.add_css_class("fw-ai-empty-title")
        empty_title.set_halign(Gtk.Align.CENTER)
        self._empty.append(empty_title)
        empty_sub = Gtk.Label(
            label="Ask a question, or tap a quick action to write into your document.",
            wrap=True,
            justify=Gtk.Justification.CENTER,
            max_width_chars=34,
        )
        empty_sub.add_css_class("fw-tiny")
        empty_sub.add_css_class("fw-dim")
        self._empty.append(empty_sub)
        chips = Gtk.FlowBox()
        chips.set_selection_mode(Gtk.SelectionMode.NONE)
        chips.set_max_children_per_line(2)
        chips.set_column_spacing(6)
        chips.set_row_spacing(6)
        chips.set_margin_top(4)
        chips.set_halign(Gtk.Align.CENTER)
        for kind, label, tip in QUICK_ACTIONS:
            button = Gtk.Button(label=label)
            button.add_css_class("flat")
            button.add_css_class("fw-ai-chip")
            button.set_tooltip_text(tip)
            button.connect("clicked", self._on_quick_clicked, kind)
            chips.append(button)
            self._quick_buttons[kind] = button
        self._empty.append(chips)
        self._chat_box.append(self._empty)
        self._scroller.set_child(self._chat_box)
        self.append(self._scroller)

        # Composer.
        composer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        composer.add_css_class("fw-ai-composer")
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        frame.add_css_class("fw-ai-input-frame")

        overlay = Gtk.Overlay()
        input_scroller = Gtk.ScrolledWindow()
        input_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        input_scroller.set_min_content_height(50)
        input_scroller.set_max_content_height(118)
        input_scroller.set_propagate_natural_height(True)
        self._input = Gtk.TextView()
        self._input.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._input.set_accepts_tab(False)
        self._input.add_css_class("fw-ai-input")
        self._input.set_top_margin(8)
        self._input.set_bottom_margin(8)
        self._input.set_left_margin(9)
        self._input.set_right_margin(9)
        self._input.set_size_request(-1, 50)
        self._input.get_buffer().connect("changed", self._on_input_changed)
        input_scroller.set_child(self._input)
        overlay.set_child(input_scroller)
        self._placeholder = Gtk.Label(label="Ask AI to write or edit…", xalign=0)
        self._placeholder.add_css_class("fw-ai-placeholder")
        self._placeholder.set_halign(Gtk.Align.START)
        self._placeholder.set_valign(Gtk.Align.START)
        self._placeholder.set_margin_top(9)
        self._placeholder.set_margin_start(11)
        self._placeholder.set_can_target(False)
        overlay.add_overlay(self._placeholder)
        frame.append(overlay)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._write_toggle = self._mode_toggle(
            "insert-text-symbolic",
            "Write",
            "Stream AI replies straight into the document (replaces selected text)",
            "ai_auto_write",
        )
        controls.append(self._write_toggle)
        self._context_toggle = self._mode_toggle(
            "document-properties-symbolic" if self._icon_exists("document-properties-symbolic") else "view-paged-symbolic",
            "Context",
            "Send the selection or current document to the AI as context",
            "ai_include_context",
        )
        controls.append(self._context_toggle)
        image_icon = (
            "insert-image-symbolic"
            if self._icon_exists("insert-image-symbolic")
            else "image-x-generic-symbolic"
        )
        self._image_btn = _icon_button(
            image_icon,
            "Generate an image from the prompt and insert it into the document",
            self._on_generate_clicked,
        )
        controls.append(self._image_btn)
        photos_icon = (
            "system-search-symbolic"
            if self._icon_exists("system-search-symbolic")
            else "edit-find-symbolic"
        )
        self._photos_btn = _icon_button(
            photos_icon,
            "Search free photos and insert one into the document",
            self._on_find_photos,
        )
        controls.append(self._photos_btn)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        controls.append(spacer)
        self._send_btn = Gtk.Button.new_from_icon_name("go-up-symbolic")
        self._send_btn.add_css_class("fw-ai-send")
        self._send_btn.set_tooltip_text("Send (Enter) · Shift+Enter for a new line")
        self._send_btn.connect("clicked", self._on_send_clicked)
        controls.append(self._send_btn)
        frame.append(controls)
        composer.append(frame)
        self.append(composer)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_input_key)
        self._input.add_controller(keys)

        self._update_placeholder()

    @staticmethod
    def _icon_exists(name: str) -> bool:
        try:
            theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            return bool(theme and theme.has_icon(name))
        except Exception:
            return False

    def _mode_toggle(self, icon: str, label: str, tooltip: str, key: str) -> Gtk.ToggleButton:
        button = Gtk.ToggleButton()
        button.add_css_class("flat")
        button.add_css_class("fw-ai-mode")
        button.set_tooltip_text(tooltip)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        image = Gtk.Image.new_from_icon_name(icon)
        image.set_pixel_size(14)
        box.append(image)
        text = Gtk.Label(label=label)
        text.add_css_class("fw-ai-mode-label")
        box.append(text)
        button.set_child(box)
        button.set_active(bool(self.settings.get(key, True)))
        button.connect("toggled", self._on_mode_toggled, key)
        return button

    def _on_mode_toggled(self, button, key: str) -> None:
        self.settings.set(key, bool(button.get_active()))
        self._update_placeholder()

    def _update_placeholder(self) -> None:
        try:
            buf = self._input.get_buffer()
            empty = buf.get_char_count() == 0 or not buf.get_text(
                buf.get_start_iter(), buf.get_end_iter(), False
            ).strip()
        except Exception:
            empty = True
        self._placeholder.set_visible(empty)

    def _on_input_changed(self, *_args) -> None:
        self._update_placeholder()

    def _on_input_key(self, _controller, keyval, _keycode, state) -> bool:
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not (
            state & Gdk.ModifierType.SHIFT_MASK
        ):
            if self._image_busy:
                self.cancel_image()
            else:
                self._on_send_clicked()
            return True
        if keyval == Gdk.KEY_Escape and self._streaming:
            self.stop_stream()
            return True
        if keyval == Gdk.KEY_Escape and self._image_busy:
            self.cancel_image()
            return True
        return False

    # ------------------------------------------------------------- config
    def refresh_config(self) -> None:
        config = get_config(self.settings)
        self._config = config
        configured = config.configured
        for button, key in (
            (self._write_toggle, "ai_auto_write"),
            (self._context_toggle, "ai_include_context"),
        ):
            active = bool(self.settings.get(key, True))
            if button.get_active() != active:
                button.set_active(active)
        self._connect_card.set_visible(not configured)
        self._status_bar.set_visible(configured)
        self._scroller.set_visible(configured)
        if configured:
            self._status_label.set_label(config.status_label())
            self._status_label.set_tooltip_text(
                f"{config.provider.name} · {config.base_url}\nModel: {config.model}"
            )
            self._placeholder.set_label(
                "Ask AI to write, edit or continue…"
                if self._write_toggle.get_active()
                else "Ask AI anything…"
            )
        else:
            self._status_label.set_label("")
            self._placeholder.set_label("Ask AI to write or edit…")
        self._update_placeholder()
        self._update_quick_labels()

    def _update_quick_labels(self) -> None:
        has_sel = False
        try:
            has_sel = bool(self._selection_text().strip())
        except Exception:
            has_sel = False
        tips = {
            "continue": "Continue writing from the cursor — streams into the document",
            "improve": (
                "Polish the selected text"
                if has_sel
                else "Polish the paragraph at the cursor"
            ),
            "shorten": (
                "Tighten the selected text"
                if has_sel
                else "Tighten the paragraph at the cursor"
            ),
            "grammar": (
                "Fix spelling and grammar in the selection"
                if has_sel
                else "Fix spelling and grammar at the cursor"
            ),
            "summarize": (
                "Summarize the selected text"
                if has_sel
                else "Summarize the document"
            ),
        }
        for kind, button in self._quick_buttons.items():
            if kind in tips:
                button.set_tooltip_text(tips[kind])

    def activate(self) -> None:
        self.refresh_config()
        if not get_config(self.settings).configured:
            self.open_setup()
        else:
            self._input.grab_focus()

    def open_setup(self, then=None):
        config = get_config(self.settings)
        dialog = AISetupDialog(
            self.window,
            on_saved=self._on_setup_saved,
            provider_key=config.provider.key,
        )
        self._setup_dialog = dialog
        self._pending_then = then
        dialog.present(self.window)
        return dialog

    def _on_setup_saved(self) -> None:
        self.refresh_config()
        callback = self._pending_then
        self._pending_then = None
        if callable(callback):
            GLib.idle_add(self._run_pending_then, callback)
        else:
            self._input.grab_focus()

    @staticmethod
    def _run_pending_then(callback) -> bool:
        try:
            callback()
        except Exception:
            pass
        return False

    def _resume_pending_send(self) -> None:
        pending = self._pending_send
        self._pending_send = None
        if pending is not None:
            prompt, from_entry = pending
            self._send(prompt=prompt, from_entry=from_entry)

    # ------------------------------------------------------------- prompt
    def _prompt_text(self) -> str:
        buf = self._input.get_buffer()
        start, end = buf.get_bounds()
        return buf.get_text(start, end, False).strip()

    def set_prompt_text(self, text: str) -> None:
        self._input.get_buffer().set_text(text)
        self._update_placeholder()

    def _clear_prompt(self) -> None:
        self._input.get_buffer().set_text("")
        self._update_placeholder()

    def _selection_text(self) -> str:
        if self.window.document is None:
            return ""
        buf = self.window.editor.buffer
        bounds = buf.get_selection_bounds()
        if not bounds:
            return ""
        return buf.get_text(bounds[0], bounds[1], False)

    def _doc_text(self) -> str:
        if self.window.document is None:
            return ""
        buf = self.window.editor.buffer
        start, end = buf.get_bounds()
        return buf.get_text(start, end, False)

    def _quick_prompt(self, kind: str) -> str:
        has_selection = bool(self._selection_text().strip())
        doc_text = self._doc_text().strip()
        target = "the selected text" if has_selection else "the current paragraph"
        if kind == "continue":
            if not doc_text:
                return (
                    "Write a compelling opening paragraph for a new document. "
                    "Reply with only the paragraph text."
                )
            return (
                "Continue writing from where the document ends. Match the existing "
                "tone and style. Reply with only the continuation text."
            )
        if kind == "improve":
            return (
                f"Rewrite {target} to improve clarity, flow and grammar while "
                "preserving the original meaning and tone. Reply with only the rewritten text."
            )
        if kind == "shorten":
            return (
                f"Make {target} more concise while preserving its key meaning. "
                "Reply with only the rewritten text."
            )
        if kind == "grammar":
            return (
                f"Fix spelling, grammar and punctuation in {target}. "
                "Reply with only the corrected text."
            )
        if kind == "summarize":
            summary_target = "the selected text" if has_selection else "the document"
            return (
                f"Summarize {summary_target} in a few clear sentences. "
                "Reply with only the summary."
            )
        return ""

    def _on_quick_clicked(self, _button, kind: str) -> None:
        if kind == "image":
            self._on_generate_clicked()
            return
        if kind == "photos":
            self._on_find_photos()
            return
        if self._streaming or self._image_busy:
            return
        prompt = self._quick_prompt(kind)
        if prompt:
            self._send(prompt=prompt, from_entry=False)

    # ------------------------------------------------------ images & photos
    def _on_generate_clicked(self, _button=None) -> PhotoSearchDialog | None:
        if self._streaming or self._image_busy:
            return None
        prompt = self._prompt_text()
        if prompt:
            self._generate_image(prompt, from_entry=True)
            return None
        dialog = ImagePromptDialog(
            self.window,
            on_generate=lambda text: self._generate_image(text, from_entry=False),
        )
        self._prompt_dialog = dialog
        dialog.present(self.window)
        return None

    def _generate_image(self, prompt: str, from_entry: bool = False) -> None:
        prompt = " ".join(str(prompt or "").split())
        if not prompt or self._streaming or self._image_busy:
            return
        config = get_config(self.settings)
        if not config.configured:
            self.open_setup(
                then=lambda: self._generate_image(prompt, from_entry=from_entry)
            )
            return
        supported, reason = image_generation_support(config)
        if not supported:
            self.window._toast(reason, 5)
            self.open_setup()
            return
        if from_entry:
            self._clear_prompt()
        window = self.window
        if window.document is None:
            window._create_new_document(None)
        doc = window.document
        self._set_empty_visible(False)
        self._add_bubble("user", f"\U0001f3a8 Generate an image: {prompt}")
        bubble = self._add_image_bubble()
        bubble["doc"] = doc
        bubble["prompt"] = prompt
        bubble["state"].set_label(f"Generating image with {config.provider.name}\u2026")
        self._scroll_bottom()

        self._image_busy = True
        self._image_gen += 1
        gen = self._image_gen
        cancel = threading.Event()
        self._image_cancel = cancel
        self._image_bubble = bubble
        self._set_send_busy_ui()

        def worker():
            try:
                result = generate_image(config, prompt, cancel_event=cancel)
                error = None
            except AIError as exc:
                result = None
                error = str(exc)
            except Exception as exc:  # pragma: no cover - defensive
                result = None
                error = f"Image generation failed: {exc}"
            GLib.idle_add(self._on_image_done, gen, bubble, result, error)

        threading.Thread(target=worker, name="fanword-image", daemon=True).start()

    def _set_send_busy_ui(self) -> None:
        self._send_btn.set_icon_name("process-stop-symbolic")
        self._send_btn.add_css_class("fw-ai-streaming")
        self._send_btn.set_tooltip_text("Stop generating (Esc)")

    def _restore_send_button(self) -> None:
        self._send_btn.set_icon_name("go-up-symbolic")
        self._send_btn.remove_css_class("fw-ai-streaming")
        self._send_btn.set_tooltip_text("Send (Enter) \u00b7 Shift+Enter for a new line")

    def cancel_image(self) -> None:
        if not self._image_busy:
            return
        self._image_gen += 1
        self._image_busy = False
        if self._image_cancel is not None:
            self._image_cancel.set()
        self._image_cancel = None
        bubble = self._image_bubble
        self._image_bubble = None
        if bubble is not None:
            try:
                bubble["state"].set_label("Cancelled")
                bubble["wrapper"].queue_resize()
            except Exception:
                pass
        self._restore_send_button()
        self._update_quick_labels()

    def _add_image_bubble(self) -> dict:
        bubble = self._add_bubble("assistant", "")
        bubble["label"].set_visible(False)
        bubble["image"] = True
        bubble["pixbuf"] = None
        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        preview.add_css_class("fw-ai-image-wrap")
        bubble["bubble"].append(preview)
        bubble["preview"] = preview
        again = Gtk.Button(label="Insert again")
        again.add_css_class("flat")
        again.add_css_class("fw-ai-action-btn")
        again.set_tooltip_text("Insert this image into the document again at the cursor")
        again.set_visible(False)
        again.connect("clicked", lambda _b: self._insert_image_again(bubble))
        bubble["actions"].append(again)
        bubble["again_btn"] = again
        return bubble

    def _on_image_done(self, gen: int, bubble: dict, result, error) -> bool:
        if gen != self._image_gen:
            return False
        self._image_busy = False
        self._image_cancel = None
        self._image_bubble = None
        self._restore_send_button()
        if error:
            self._set_bubble_error(bubble, error)
            self._update_quick_labels()
            return False
        try:
            pixbuf = decode_image_bytes(result.data)
        except Exception:
            self._set_bubble_error(
                bubble, "The provider returned image data that could not be decoded."
            )
            self._update_quick_labels()
            return False
        bubble["pixbuf"] = pixbuf
        try:
            picture = Gtk.Picture.new_for_pixbuf(pixbuf)
            picture.add_css_class("fw-ai-preview")
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
            picture.set_can_shrink(True)
            picture.set_overflow(Gtk.Overflow.HIDDEN)
            pw = max(1, int(pixbuf.get_width()))
            ph = max(1, int(pixbuf.get_height()))
            target_w = 250.0
            target_h = target_w * ph / pw
            if target_h > 300.0:
                target_h = 300.0
                target_w = target_h * pw / ph
            if target_w < 96.0 and target_h < 96.0:
                target_w = float(pw)
                target_h = float(ph)
            picture.set_size_request(
                max(1, int(round(target_w))), max(1, int(round(target_h)))
            )
            picture.set_halign(Gtk.Align.START)
            bubble["preview"].append(picture)
            bubble["picture"] = picture
        except Exception:
            pass
        window = self.window
        inserted = False
        if window.document is bubble.get("doc"):
            inserted = self._insert_pixbuf_into_document(pixbuf, toast=False)
        bubble["written"] = inserted
        bubble["again_btn"].set_visible(True)
        if inserted:
            bubble["state"].set_label("Inserted into document")
            window._toast("Inserted generated image into the document", 2)
        else:
            bubble["state"].set_label("Generated \u2014 click Insert again to add it")
        try:
            bubble["wrapper"].queue_resize()
        except Exception:
            pass
        self._scroll_bottom()
        self._update_quick_labels()
        return False

    def _insert_image_again(self, bubble: dict) -> None:
        pixbuf = bubble.get("pixbuf")
        if pixbuf is None:
            return
        if self._insert_pixbuf_into_document(pixbuf, toast=True):
            try:
                bubble["state"].set_label("Inserted into document")
            except Exception:
                pass

    def _insert_pixbuf_into_document(
        self, pixbuf, caption: str | None = None, toast: bool = True
    ) -> bool:
        window = self.window
        try:
            if window.document is None:
                window._create_new_document(None)
            if window.document is None:
                return False
            ok = bool(window.editor.insert_pixbuf(pixbuf, caption=caption))
        except Exception as exc:
            window._toast(f"Could not insert image: {exc}", 5)
            return False
        if ok:
            window._focus_editor()
            if toast:
                window._toast("Inserted image into the document", 2)
        return ok

    def _on_find_photos(self, _button=None) -> PhotoSearchDialog:
        query = " ".join(self._prompt_text().split())[:80]
        dialog = PhotoSearchDialog(
            self.window,
            initial_query=query,
            on_pick=self._on_photo_picked,
        )
        self._photo_dialog = dialog
        dialog.present(self.window)
        return dialog

    def _on_photo_picked(self, photo, pixbuf, include_credit: bool) -> bool:
        caption = photo.credit_line() if include_credit else None
        ok = self._insert_pixbuf_into_document(pixbuf, caption=caption, toast=False)
        if ok:
            creator = (photo.creator or "").strip()
            if creator:
                message = f"Inserted photo by {creator}"
            else:
                message = f"Inserted photo from {photo.source or 'search'}"
            self.window._toast(message, 3)
        return ok

    # ------------------------------------------------------------- sending
    def _on_send_clicked(self, _button=None) -> None:
        if self._streaming:
            self.stop_stream()
        elif self._image_busy:
            self.cancel_image()
        else:
            self._send(from_entry=True)

    def _send(self, prompt: str | None = None, from_entry: bool = False) -> None:
        if self._streaming or self._image_busy:
            return
        if from_entry and prompt is None:
            prompt = self._prompt_text()
            if not prompt:
                return
        elif prompt is None:
            prompt = self._prompt_text()
            if not prompt:
                return
        prompt = prompt.strip()
        if not prompt:
            return

        config = get_config(self.settings)
        if not config.configured:
            self._pending_send = (prompt, from_entry)
            self.open_setup(then=self._resume_pending_send)
            return

        if from_entry:
            self._clear_prompt()

        window = self.window
        if window.document is None:
            window._create_new_document(None)
        selection = self._selection_text()
        doc_text = self._doc_text()
        write_mode = bool(self._write_toggle.get_active()) and window.document is not None

        self._history.append({"role": "user", "content": prompt})
        self._set_empty_visible(False)
        self._add_bubble("user", prompt)
        bubble = self._add_bubble("assistant", "")
        bubble["state"].set_label("Thinking…")
        self._scroll_bottom()

        self._write_target = None
        if write_mode:
            buf = window.editor.buffer
            bounds = buf.get_selection_bounds()
            if bounds:
                start_off = bounds[0].get_offset()
                end_off = bounds[1].get_offset()
                replace = end_off > start_off
            else:
                start_off = buf.get_iter_at_mark(buf.get_insert()).get_offset()
                end_off = start_off
                replace = False
            self._write_target = {
                "buffer": buf,
                "doc": window.document,
                "start": start_off,
                "end": end_off,
                "replace": replace,
                "started": False,
                "written": False,
                "mark": None,
            }

        system = build_system_prompt(
            write_mode,
            bool(self._context_toggle.get_active()),
            doc_text,
            selection,
        )
        messages = build_messages(self._history, "")
        self._start_stream(config, messages, system, bubble)

    def _start_stream(self, config, messages, system, bubble: dict) -> None:
        self._streaming = True
        self._stream_gen += 1
        gen = self._stream_gen
        self._queue = []
        self._stream_done = False
        self._stream_error = None
        self._stream_text = ""
        self._current = bubble
        self._cancel_event = threading.Event()
        self._send_btn.set_icon_name("process-stop-symbolic")
        self._send_btn.add_css_class("fw-ai-streaming")
        self._send_btn.set_tooltip_text("Stop generating (Esc)")
        cancel = self._cancel_event

        def worker():
            try:
                stream_chat(
                    config,
                    messages,
                    system,
                    lambda chunk: self._on_worker_chunk(gen, chunk),
                    cancel,
                )
            except AIError as exc:
                if gen == self._stream_gen:
                    self._stream_error = str(exc)
            except Exception as exc:  # pragma: no cover - defensive
                if gen == self._stream_gen:
                    self._stream_error = f"AI request failed: {exc}"
            finally:
                if gen == self._stream_gen:
                    self._stream_done = True

        threading.Thread(target=worker, name="fanword-ai", daemon=True).start()
        if self._pump_source:
            try:
                GLib.source_remove(self._pump_source)
            except Exception:
                pass
        self._pump_source = GLib.timeout_add(40, self._pump_stream, gen)

    def _on_worker_chunk(self, gen: int, chunk: str) -> None:
        if gen == self._stream_gen and chunk:
            self._queue.append(chunk)

    def _pump_stream(self, gen: int) -> bool:
        if gen != self._stream_gen:
            self._pump_source = 0
            return False
        bubble = self._current
        if self._queue:
            chunk = "".join(self._queue)
            self._queue.clear()
            self._stream_text += chunk
            if bubble is not None:
                bubble["label"].set_label(self._stream_text)
                bubble["state"].set_label(
                    "Writing into document…" if self._write_target else "Responding…"
                )
            self._write_chunk(chunk)
            self._scroll_bottom()
        if self._stream_done:
            self._pump_source = 0
            self._finalize_stream()
            return False
        return True

    def _finalize_stream(self) -> None:
        bubble = self._current
        text = self._stream_text
        error = self._stream_error
        written = False
        if self._write_target is not None:
            written = bool(self._write_target.get("written"))
            self._finish_write()
        if bubble is not None:
            if text:
                bubble["text"] = text
                self._history.append({"role": "assistant", "content": text})
                if error:
                    self._set_bubble_error(bubble, error)
                elif written:
                    bubble["written"] = True
                    bubble["state"].set_label("Inserted into document")
                    bubble["insert_btn"].set_visible(False)
                    bubble["replace_btn"].set_visible(False)
                    bubble["copy_btn"].set_visible(True)
                else:
                    bubble["state"].set_label("")
                    bubble["insert_btn"].set_visible(True)
                    bubble["replace_btn"].set_visible(True)
                    bubble["copy_btn"].set_visible(True)
                if error:
                    bubble["settings_btn"].set_visible(True)
            else:
                if error:
                    self._set_bubble_error(bubble, error)
                    bubble["settings_btn"].set_visible(True)
                else:
                    bubble["label"].set_label("No response — please try again.")
                    bubble["state"].set_label("")
            bubble["wrapper"].queue_resize()
        if written:
            try:
                insert_mark = self.window.editor.buffer.get_insert()
                self.window.editor.scroll_mark_onscreen(insert_mark)
            except Exception:
                pass
        self._streaming = False
        self._write_target = None
        self._current = None
        self._cancel_event = None
        self._send_btn.set_icon_name("go-up-symbolic")
        self._send_btn.remove_css_class("fw-ai-streaming")
        self._send_btn.set_tooltip_text("Send (Enter) · Shift+Enter for a new line")
        self._update_quick_labels()
        self._scroll_bottom()

    def stop_stream(self) -> None:
        if not self._streaming:
            return
        self._stream_gen += 1
        if self._pump_source:
            try:
                GLib.source_remove(self._pump_source)
            except Exception:
                pass
            self._pump_source = 0
        if self._cancel_event is not None:
            self._cancel_event.set()
        bubble = self._current
        if self._queue:
            chunk = "".join(self._queue)
            self._queue.clear()
            self._stream_text += chunk
            if bubble is not None:
                bubble["label"].set_label(self._stream_text)
            self._write_chunk(chunk)
        written = bool(self._write_target and self._write_target.get("written"))
        if self._write_target is not None:
            self._finish_write()
        if bubble is not None:
            if self._stream_text:
                bubble["text"] = self._stream_text
                self._history.append({"role": "assistant", "content": self._stream_text})
                bubble["state"].set_label(
                    "Stopped — inserted into document" if written else "Stopped"
                )
                bubble["insert_btn"].set_visible(not written)
                bubble["replace_btn"].set_visible(not written)
                bubble["copy_btn"].set_visible(True)
            else:
                bubble["state"].set_label("Stopped")
            bubble["wrapper"].queue_resize()
        self._streaming = False
        self._stream_done = True
        self._write_target = None
        self._current = None
        self._cancel_event = None
        self._send_btn.set_icon_name("go-up-symbolic")
        self._send_btn.remove_css_class("fw-ai-streaming")
        self._send_btn.set_tooltip_text("Send (Enter) · Shift+Enter for a new line")
        self._update_quick_labels()

    def cancel_stream(self) -> None:
        """Stop any active generation (e.g. when the document is replaced)."""
        if self._image_busy:
            self.cancel_image()
        if self._streaming:
            self.stop_stream()
        elif self._write_target is not None:
            self._finish_write()
            self._write_target = None

    # ---------------------------------------------------------- document io
    def _write_chunk(self, chunk: str) -> None:
        target = self._write_target
        if not target or not chunk:
            return
        window = self.window
        if window.document is not target["doc"] or window.editor.buffer is not target["buffer"]:
            self._finish_write()
            self._write_target = None
            return
        buf = target["buffer"]
        try:
            if not target["started"]:
                target["started"] = True
                buf.begin_user_action()
                if target["replace"]:
                    start = max(0, min(target["start"], buf.get_char_count()))
                    end = max(0, min(target["end"], buf.get_char_count()))
                    if end > start:
                        start_it = buf.get_iter_at_offset(start)
                        end_it = buf.get_iter_at_offset(end)
                        buf.delete(start_it, end_it)
                offset = max(0, min(target["start"], buf.get_char_count()))
                it = buf.get_iter_at_offset(offset)
                target["mark"] = buf.create_mark(None, it, False)
            mark = target.get("mark")
            if mark is None:
                return
            buf.insert(buf.get_iter_at_mark(mark), chunk)
            target["written"] = True
        except Exception:
            pass

    def _finish_write(self) -> None:
        target = self._write_target
        if not target or not target.get("started"):
            return
        buf = target["buffer"]
        mark = target.get("mark")
        try:
            if mark is not None:
                it = buf.get_iter_at_mark(mark)
                buf.place_cursor(it)
                buf.delete_mark(mark)
            buf.end_user_action()
        except Exception:
            pass
        target["started"] = False
        target["mark"] = None

    def _insert_into_document(self, text: str, replace: bool = False) -> None:
        text = clean_assistant_text(text)
        if not text:
            return
        window = self.window
        if window.document is None:
            window._create_new_document(None)
        if window.document is None:
            return
        buf = window.editor.buffer
        buf.begin_user_action()
        try:
            if replace:
                bounds = buf.get_selection_bounds()
                if bounds:
                    buf.delete(bounds[0], bounds[1])
            buf.insert_at_cursor(text)
        finally:
            buf.end_user_action()
        window._focus_editor()
        self.window._toast("Inserted AI text into the document", 2)

    # -------------------------------------------------------------- bubbles
    def _set_empty_visible(self, visible: bool) -> None:
        self._empty.set_visible(bool(visible))
        if visible:
            self._update_quick_labels()

    def _add_bubble(self, role: str, text: str) -> dict:
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        wrapper.add_css_class("fw-ai-msg")
        wrapper.add_css_class("fw-ai-user" if role == "user" else "fw-ai-assistant")
        wrapper.set_hexpand(True)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        if role == "assistant":
            spark = Gtk.Label(label="✦")
            spark.add_css_class("fw-ai-spark")
            head.append(spark)
            role_label = Gtk.Label(label="FanWord AI", xalign=0)
        else:
            role_label = Gtk.Label(label="You", xalign=0)
        role_label.add_css_class("fw-ai-role")
        head.append(role_label)
        wrapper.append(head)

        bubble_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        bubble_box.add_css_class("fw-ai-bubble")
        body = Gtk.Label(label=text, xalign=0, yalign=0)
        body.set_wrap(True)
        body.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        body.set_selectable(True)
        body.set_hexpand(True)
        body.add_css_class("fw-ai-text")
        bubble_box.append(body)
        wrapper.append(bubble_box)

        bubble: dict = {
            "role": role,
            "text": text,
            "wrapper": wrapper,
            "label": body,
            "bubble": bubble_box,
            "written": False,
        }

        if role == "assistant":
            error_label = Gtk.Label(label="", xalign=0, wrap=True)
            error_label.add_css_class("fw-ai-error-text")
            error_label.set_visible(False)
            wrapper.append(error_label)
            bubble["error_label"] = error_label

            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            actions.add_css_class("fw-ai-actions")
            state = Gtk.Label(label="", xalign=0)
            state.add_css_class("fw-ai-state")
            state.set_hexpand(True)
            state.set_ellipsize(Pango.EllipsizeMode.END)
            actions.append(state)

            def action_button(label: str, tooltip: str, callback) -> Gtk.Button:
                button = Gtk.Button(label=label)
                button.add_css_class("flat")
                button.add_css_class("fw-ai-action-btn")
                button.set_tooltip_text(tooltip)
                button.set_visible(False)
                button.connect("clicked", lambda _b: callback())
                actions.append(button)
                return button

            settings_btn = action_button(
                "Settings", "Open AI provider & API key settings", self.open_setup
            )
            insert_btn = action_button(
                "Insert",
                "Insert this reply at the cursor",
                lambda: self._insert_into_document(bubble["text"], replace=False),
            )
            replace_btn = action_button(
                "Replace",
                "Replace the selected text with this reply (or insert at cursor)",
                lambda: self._insert_into_document(bubble["text"], replace=True),
            )
            copy_btn = action_button(
                "Copy",
                "Copy this reply to the clipboard",
                lambda: self._copy_text(bubble["text"]),
            )
            wrapper.append(actions)
            bubble.update(
                {
                    "actions": actions,
                    "state": state,
                    "insert_btn": insert_btn,
                    "replace_btn": replace_btn,
                    "copy_btn": copy_btn,
                    "settings_btn": settings_btn,
                }
            )
        else:
            wrapper.set_halign(Gtk.Align.END)
            bubble_box.add_css_class("fw-ai-user-bubble")

        self._bubbles.append(bubble)
        self._chat_box.append(wrapper)
        self._set_empty_visible(False)
        return bubble

    def _set_bubble_error(self, bubble: dict, error: str) -> None:
        bubble["state"].set_label("")
        bubble["error_label"].set_label(f"⚠ {error}")
        bubble["error_label"].set_visible(True)
        if not bubble["text"]:
            bubble["label"].set_visible(False)
        bubble["insert_btn"].set_visible(False)
        bubble["replace_btn"].set_visible(False)
        bubble["copy_btn"].set_visible(bool(bubble["text"]))
        bubble["settings_btn"].set_visible(True)
        self.window._toast(error, 5)

    def _copy_text(self, text: str) -> None:
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                display.get_clipboard().set(text)
                self.window._toast("Copied to clipboard", 2)
        except Exception:
            pass

    def new_chat(self) -> None:
        self.cancel_stream()
        for bubble in self._bubbles:
            parent = bubble["wrapper"].get_parent()
            if parent is not None:
                self._chat_box.remove(bubble["wrapper"])
        self._bubbles.clear()
        self._history.clear()
        self._pending_send = None
        self._set_empty_visible(True)
        self.refresh_config()
        self._input.grab_focus()

    def _scroll_bottom(self) -> None:
        def do_scroll():
            try:
                adj = self._scroller.get_vadjustment()
                if adj is not None:
                    adj.set_value(max(0.0, adj.get_upper() - adj.get_page_size()))
            except Exception:
                pass
            return False

        GLib.idle_add(do_scroll)

    # --------------------------------------------------------------- tests
    def _drain_now(self) -> None:
        """Testing helper: flush queued stream output immediately."""
        if self._streaming:
            self._pump_stream(self._stream_gen)
