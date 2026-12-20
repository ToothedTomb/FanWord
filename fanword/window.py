"""FanWord main window: header, format bar, editor paper, sidebar and welcome."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from . import __app_id__, __app_name__, __tagline__, __version__
from .ai_panel import AIAssistantPanel
from .dialogs import (
    PAGE_ORDER,
    PRESET_HIGHLIGHTS,
    PRESET_TEXT_COLORS,
    ColorPickerButton,
    CommandPalette,
    DocumentPropertiesDialog,
    FindBar,
    LinkDialog,
    PageSetupDialog,
    ParagraphDialog,
    PreferencesDialog,
    ShortcutsDialog,
    TableEditDialog,
    TableInsertDialog,
    apply_background,
    confirm_dialog,
)
from .editor import Editor
from .editor_core import STYLE_LABELS, STYLE_TAGS, iter_at_line
from .exporters import (
    ConversionError,
    available_converters,
    export_html,
    export_markdown,
    export_office,
    export_plain_text,
)
from .importers import OPEN_FILTERS, import_document, import_html
from .model import (
    Document,
    apply_loaded_metadata,
    build_native,
    new_document,
    now_iso,
    read_recovery,
    safe_filename,
    save_native,
)
from .panels import SpecialCharDialog, ThemePopover
from .pdf import export_pdf
from .settings import cache_dir
from .templates import TEMPLATES, template_by_key
from .themes import THEMES, THEME_ORDER

# ===================================================================== data
FONT_FAMILIES: list[tuple[str, str | None]] = [
    ("Document default", None),
    ("Georgia", "Georgia"),
    ("P052 (Palatino)", "P052"),
    ("C059 (Century)", "C059"),
    ("URW Bookman", "URW Bookman"),
    ("DejaVu Serif", "DejaVu Serif"),
    ("Cantarell", "Cantarell"),
    ("DejaVu Sans", "DejaVu Sans"),
    ("Nimbus Sans", "Nimbus Sans"),
    ("DejaVu Sans Mono", "DejaVu Sans Mono"),
]

STYLE_MENU = list(STYLE_TAGS)

STYLE_PREVIEW_ROWS = [
    ("style-normal", "Normal text", "fw-style-preview-normal"),
    ("style-title", "Title", "fw-style-preview-title"),
    ("style-subtitle", "Subtitle", "fw-style-preview-subtitle"),
    ("style-h1", "Heading 1", "fw-style-preview-h1"),
    ("style-h2", "Heading 2", "fw-style-preview-h2"),
    ("style-h3", "Heading 3", "fw-style-preview-h3"),
    ("style-h4", "Heading 4", "fw-style-preview-h4"),
    ("style-h5", "Heading 5", "fw-style-preview-h4"),
    ("style-h6", "Heading 6", "fw-style-preview-h4"),
    ("style-quote", "“Quote block”", "fw-style-preview-quote"),
    ("style-codeblock", "monospace_code()", "fw-style-preview-code"),
    ("style-caption", "Caption text", "fw-style-preview-caption"),
]

WELCOME_FEATURES = [
    "Rich text, styles & lists",
    "Tables & images",
    "10+ handcrafted themes",
    "PDF, HTML, Markdown & Office export",
    "Templates",
    "Focus & typewriter modes",
    "Command palette",
    "Autosave recovery",
    "Spell checking",
    "AI writing assistant",
]

EXPORT_FORMATS = [
    ("pdf", "PDF document", "PDF", "*.pdf", True),
    ("html", "Web page (HTML)", "HTML", "*.html", True),
    ("markdown", "Markdown", "MD", "*.md", True),
    ("docx", "Word document (DOCX)", "DOCX", "*.docx", False),
    ("odt", "OpenDocument text (ODT)", "ODT", "*.odt", False),
    ("rtf", "Rich Text Format (RTF)", "RTF", "*.rtf", False),
    ("epub", "EPUB e-book", "EPUB", "*.epub", False),
    ("txt", "Plain text", "TXT", "*.txt", True),
]

RECENT_LIMIT = 5


# ================================================================== actions
def _act(
    name: str,
    title: str,
    category: str,
    handler: str | None = None,
    *,
    icon: str | None = None,
    glyph: str | None = None,
    accel: str | list[str] | None = None,
    extra: list[str] | None = None,
    display: str = "",
) -> dict:
    accels: list[str] = []
    if accel:
        accels.extend(accel if isinstance(accel, list) else [accel])
    if extra:
        accels.extend(extra)
    return {
        "name": name,
        "title": title,
        "category": category,
        "section": category,
        "handler": handler or ("action_" + name.replace("-", "_")),
        "icon": icon,
        "glyph": glyph,
        "accels": accels,
        "display": display,
    }


def _build_actions() -> list[dict]:
    actions: list[dict] = []
    add = actions.append

    # ------------------------------------------------------------------ File
    add(_act("new", "New Document", "File", icon="document-new-symbolic",
             accel="<Control>n", display="Ctrl+N"))
    add(_act("open", "Open File…", "File", icon="document-open-symbolic",
             accel="<Control>o", display="Ctrl+O"))
    add(_act("save", "Save", "File", icon="document-save-symbolic",
             accel="<Control>s", display="Ctrl+S"))
    add(_act("save-as", "Save As…", "File", icon="document-save-as-symbolic",
             accel="<Control><Shift>s", display="Ctrl+Shift+S"))
    add(_act("close", "Close Document / Window", "File", icon="window-close-symbolic",
             accel="<Control>w", display="Ctrl+W"))
    add(_act("quit", "Quit FanWord", "File", icon="application-exit-symbolic",
             accel="<Control>q", display="Ctrl+Q"))
    add(_act("export-pdf", "Export as PDF…", "File", icon="document-send-symbolic",
             accel="<Control><Shift>e", display="Ctrl+Shift+E"))
    add(_act("export-html", "Export as Web Page (HTML)…", "File", icon="text-x-generic-symbolic"))
    add(_act("export-markdown", "Export as Markdown…", "File", glyph="MD"))
    add(_act("export-docx", "Export as Word Document (DOCX)…", "File", icon="x-office-document-symbolic"))
    add(_act("export-odt", "Export as OpenDocument (ODT)…", "File", icon="x-office-document-symbolic"))
    add(_act("export-rtf", "Export as Rich Text (RTF)…", "File", icon="x-office-document-symbolic"))
    add(_act("export-epub", "Export as EPUB e-book…", "File", glyph="EPUB"))
    add(_act("export-txt", "Export as Plain Text…", "File", glyph="TXT"))
    add(_act("print", "Print Preview…", "File", icon="document-print-symbolic",
             accel="<Control>p", display="Ctrl+P"))
    add(_act("properties", "Document Properties…", "File", icon="document-properties-symbolic"))
    add(_act("page-setup", "Page Setup…", "File", icon="document-page-setup-symbolic"))

    # ------------------------------------------------------------------ Edit
    add(_act("undo", "Undo", "Edit", icon="edit-undo-symbolic",
             accel="<Control>z", display="Ctrl+Z"))
    add(_act("redo", "Redo", "Edit", icon="edit-redo-symbolic",
             accel=["<Control><Shift>z", "<Control>y"], display="Ctrl+Shift+Z / Ctrl+Y"))
    add(_act("cut", "Cut", "Edit", icon="edit-cut-symbolic",
             accel="<Control>x", display="Ctrl+X"))
    add(_act("copy", "Copy", "Edit", icon="edit-copy-symbolic",
             accel="<Control>c", display="Ctrl+C"))
    add(_act("paste", "Paste", "Edit", icon="edit-paste-symbolic",
             accel="<Control>v", display="Ctrl+V"))
    add(_act("paste-plain", "Paste as Plain Text", "Edit", icon="edit-paste-symbolic",
             accel="<Control><Shift>v", display="Ctrl+Shift+V"))
    add(_act("select-all", "Select All", "Edit", icon="edit-select-all-symbolic",
             accel="<Control>a", display="Ctrl+A"))
    add(_act("find", "Find…", "Edit", icon="edit-find-symbolic",
             accel="<Control>f", display="Ctrl+F"))
    add(_act("find-next", "Find Next", "Edit", icon="go-down-symbolic",
             accel="F3", display="F3"))
    add(_act("find-previous", "Find Previous", "Edit", icon="go-up-symbolic",
             accel="<Shift>F3", display="Shift+F3"))
    add(_act("replace", "Find & Replace…", "Edit", icon="edit-find-replace-symbolic",
             accel="<Control>h", display="Ctrl+H"))
    add(_act("clear-formatting", "Clear Formatting", "Edit", icon="edit-clear-all-symbolic",
             accel="<Control>m", display="Ctrl+M"))

    # ---------------------------------------------------------------- Format
    add(_act("bold", "Bold", "Format", icon="format-text-bold-symbolic",
             accel="<Control>b", display="Ctrl+B"))
    add(_act("italic", "Italic", "Format", icon="format-text-italic-symbolic",
             accel="<Control>i", display="Ctrl+I"))
    add(_act("underline", "Underline", "Format", icon="format-text-underline-symbolic",
             accel="<Control>u", display="Ctrl+U"))
    add(_act("strikethrough", "Strikethrough", "Format",
             icon="format-text-strikethrough-symbolic"))
    add(_act("superscript", "Superscript", "Format", glyph="x²"))
    add(_act("subscript", "Subscript", "Format", glyph="x₂"))
    add(_act("smallcaps", "Small Capitals", "Format", glyph="Sm"))
    add(_act("code", "Inline Code", "Format", glyph="</>"))
    add(_act("font-increase", "Increase Font Size", "Format", glyph="A+"))
    add(_act("font-decrease", "Decrease Font Size", "Format", glyph="A−"))

    # ---------------------------------------------------------------- Styles
    add(_act("style-normal", "Normal Text", "Styles", glyph="¶",
             accel="<Control><Alt>0", display="Ctrl+Alt+0"))
    add(_act("style-title", "Title Style", "Styles", glyph="T"))
    add(_act("style-subtitle", "Subtitle Style", "Styles", glyph="Tt"))
    for level in range(1, 7):
        add(_act(f"heading-{level}", f"Heading {level}", "Styles", glyph=f"H{level}",
                 accel=f"<Control><Alt>{level}", display=f"Ctrl+Alt+{level}"))
    add(_act("quote", "Quote Block", "Styles", glyph="“”",
             accel="<Control><Alt>q", display="Ctrl+Alt+Q"))
    add(_act("codeblock", "Code Block", "Styles", glyph="{ }",
             accel="<Control><Alt>c", display="Ctrl+Alt+C"))
    add(_act("caption", "Caption", "Styles", glyph="Aa"))

    # ------------------------------------------------------------- Paragraph
    add(_act("align-left", "Align Left", "Paragraph", icon="format-justify-left-symbolic"))
    add(_act("align-center", "Align Center", "Paragraph", icon="format-justify-center-symbolic"))
    add(_act("align-right", "Align Right", "Paragraph", icon="format-justify-right-symbolic"))
    add(_act("align-justify", "Justify", "Paragraph", icon="format-justify-fill-symbolic"))
    add(_act("bullet-list", "Bulleted List", "Paragraph", icon="view-list-bullet-symbolic"))
    add(_act("numbered-list", "Numbered List", "Paragraph", icon="view-list-ordered-symbolic"))
    add(_act("indent-more", "Increase Indent", "Paragraph", icon="format-indent-more-symbolic"))
    add(_act("indent-less", "Decrease Indent", "Paragraph", icon="format-indent-less-symbolic"))
    add(_act("list-increase", "Increase List Level", "Paragraph", glyph="⇥"))
    add(_act("list-decrease", "Decrease List Level", "Paragraph", glyph="⇤"))
    add(_act("paragraph", "Paragraph Spacing & Indentation…", "Paragraph", glyph="¶"))

    # ---------------------------------------------------------------- Insert
    add(_act("insert-image", "Insert Image…", "Insert", icon="insert-image-symbolic",
             accel="<Control><Alt>i", display="Ctrl+Alt+I"))
    add(_act("insert-table", "Insert Table…", "Insert", glyph="▦",
             accel="<Control><Alt>t", display="Ctrl+Alt+T"))
    add(_act("edit-table", "Edit Table at Cursor…", "Insert", glyph="▦"))
    add(_act("insert-link", "Insert Link…", "Insert", icon="insert-link-symbolic",
             accel="<Control>k", display="Ctrl+K"))
    add(_act("remove-link", "Remove Link", "Insert", icon="edit-delete-symbolic"))
    add(_act("insert-hr", "Horizontal Rule", "Insert", glyph="―",
             accel="<Control><Alt>h", display="Ctrl+Alt+H"))
    add(_act("insert-pagebreak", "Page Break", "Insert", glyph="⇥",
             accel="<Control>Return", display="Ctrl+Enter"))
    add(_act("insert-date", "Insert Current Date", "Insert", glyph="◷",
             accel="<Control><Alt>d", display="Ctrl+Alt+D"))
    add(_act("insert-time", "Insert Current Time", "Insert", glyph="◴"))
    add(_act("insert-special-char", "Insert Special Character…", "Insert", glyph="Ω"))

    # ------------------------------------------------------------------ View
    add(_act("toggle-sidebar", "Toggle Sidebar", "View", icon="sidebar-show-symbolic",
             accel="F9", display="F9"))
    add(_act("focus-mode", "Focus Mode", "View", glyph="▣",
             accel="<Control><Shift>f", display="Ctrl+Shift+F"))
    add(_act("typewriter", "Typewriter Mode", "View", glyph="✎",
             accel="<Control><Shift>t", display="Ctrl+Shift+T"))
    add(_act("fullscreen", "Full Screen", "View", icon="view-fullscreen-symbolic",
             accel="F11", display="F11"))
    add(_act("zoom-in", "Zoom In", "View", icon="zoom-in-symbolic",
             accel=["<Control>plus", "<Control>equal", "<Control>KP_Add"], display="Ctrl++"))
    add(_act("zoom-out", "Zoom Out", "View", icon="zoom-out-symbolic",
             accel=["<Control>minus", "<Control>KP_Subtract"], display="Ctrl+−"))
    add(_act("zoom-reset", "Reset Zoom (100%)", "View", icon="zoom-original-symbolic",
             accel=["<Control>0", "<Control>KP_0"], display="Ctrl+0"))
    add(_act("toggle-status-bar", "Toggle Status Bar", "View", glyph="▭"))

    # ------------------------------------------------------------------- AI
    add(_act("ai-assistant", "AI Writing Assistant", "AI", glyph="✦",
             accel="<Control><Shift>a", display="Ctrl+Shift+A"))
    add(_act("ai-settings", "AI Provider & API Key…", "AI", icon="dialog-password-symbolic"))

    # ----------------------------------------------------------------- Tools
    add(_act("command-palette", "Command Palette", "Tools", icon="system-search-symbolic",
             accel="<Control><Shift>p", display="Ctrl+Shift+P"))
    add(_act("theme", "Change Theme…", "Tools", icon="preferences-color-symbolic"))
    add(_act("preferences", "Preferences…", "Tools", icon="emblem-system-symbolic",
             accel="<Control>comma", display="Ctrl+,"))
    add(_act("spellcheck", "Toggle Spell Checking", "Tools", icon="tools-check-spelling-symbolic",
             accel="F7", display="F7"))
    add(_act("shortcuts", "Keyboard Shortcuts", "Tools", glyph="⌨",
             accel="<Control>question", display="Ctrl+?"))
    add(_act("about", "About FanWord", "Tools", icon="help-about-symbolic"))
    return actions


ACTIONS: list[dict] = _build_actions()
ACTIONS_BY_NAME: dict[str, dict] = {action["name"]: action for action in ACTIONS}
WINDOW_ACCELS: dict[str, list[str]] = {
    action["name"]: action["accels"] for action in ACTIONS if action["accels"]
}


# ===================================================================== window
class FanWordWindow(Adw.ApplicationWindow):
    """The single main window: it can show the welcome screen or a document."""

    def __init__(self, application, settings, themes) -> None:
        super().__init__(application=application)
        self.settings = settings
        self.themes = themes
        self.document: Document | None = None
        self._stats: dict = self._blank_stats()
        self._outline: list[dict] = []
        self._syncing_format = False
        self._syncing_prefs = False
        self._syncing_sidebar = False
        self._loading = False
        self._allow_close = False
        self._focus_mode = False
        self._sidebar_pref = bool(settings.get("sidebar", True))
        self._zoom = 1.0
        self._shown_fg = ""
        self._shown_bg = ""
        self._autosave_source = 0
        self._typewriter_source = 0
        self._welcome_signature: tuple | None = None
        self._session_id = uuid.uuid4().hex[:12]
        self._recovery_path = settings.recovery_dir() / f"session-{self._session_id}.json"
        self._recovery_prompt_shown = False

        self.set_title(__app_name__)
        self.add_css_class("fanword")
        try:
            self.set_default_size(
                int(settings.get("window_width", 1280) or 1280),
                int(settings.get("window_height", 860) or 860),
            )
        except Exception:
            self.set_default_size(1280, 860)
        if settings.get("window_maximized", False):
            self.maximize()

        self._build_actions()
        self._build_ui()
        self._connect_signals()
        self._apply_prefs_to_ui()
        self._schedule_autosave()
        self.connect("close-request", self._on_close_request)

        # Initial page: welcome screen or a fresh document.
        if bool(self.settings.get("show_welcome", True)):
            self._show_welcome_page()
        else:
            self._create_new_document(None)

    # ------------------------------------------------------------ utilities
    @staticmethod
    def _blank_stats() -> dict:
        return {
            "words": 0,
            "chars": 0,
            "chars_no_spaces": 0,
            "lines": 1,
            "paragraphs": 0,
            "sentences": 0,
            "reading_minutes": 0,
            "pages": 1,
            "cursor_line": 1,
            "cursor_col": 1,
            "selection_words": 0,
        }

    def _act(self, name: str) -> None:
        """Activate one of this window's registered actions."""
        action = self.lookup_action(name)
        if action is not None:
            action.activate(None)

    def _doc_open(self) -> bool:
        return self.document is not None

    def _require_doc(self) -> bool:
        if self.document is None:
            self._toast("Open or create a document first")
            return False
        return True

    def _toast(self, message: str, timeout: int = 3) -> None:
        try:
            toast = Adw.Toast.new(message)
            toast.set_timeout(timeout)
            self.toast_overlay.add_toast(toast)
        except Exception:
            pass

    def _error_alert(self, heading: str, body: str) -> None:
        alert = Adw.AlertDialog()
        alert.set_heading(heading)
        alert.set_body(body)
        alert.add_response("ok", "OK")
        alert.set_close_response("ok")
        alert.set_default_response("ok")
        alert.present(self)

    # --------------------------------------------------------- action setup
    def _build_actions(self) -> None:
        for info in ACTIONS:
            action = Gio.SimpleAction.new(info["name"], None)
            action.connect("activate", self._on_action_activated, info)
            self.add_action(action)

    def _on_action_activated(self, _action, _parameter, info: dict) -> None:
        handler = getattr(self, info["handler"], None)
        if callable(handler):
            try:
                handler()
            except Exception as exc:  # never let a slot crash the UI
                self._error_alert("Something went wrong", f"{info['title']} failed:\n{exc}")

    # ------------------------------------------------------------------ ui
    def _build_ui(self) -> None:
        self.editor = Editor()
        self._build_header()

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.formatbar = self._build_format_bar()

        self.split_view = Adw.OverlaySplitView()
        self.split_view.set_vexpand(True)
        self.split_view.set_hexpand(True)
        try:
            self.split_view.set_collapsed(False)
            self.split_view.set_enable_show_gesture(False)
            self.split_view.set_enable_hide_gesture(True)
            self.split_view.set_sidebar_position(Gtk.PackType.START)
            self.split_view.set_min_sidebar_width(248)
            self.split_view.set_max_sidebar_width(320)
        except Exception:
            pass
        self.split_view.set_show_sidebar(False)
        self.split_view.set_sidebar(self._build_sidebar())
        self.split_view.set_content(self._build_content_stack())
        self.body.append(self.split_view)

        self.find_bar = FindBar(
            self.editor, on_close=self._on_find_closed, on_notify=self._toast
        )
        self.body.append(self.find_bar)

        self.statusbar = self._build_statusbar()
        self.body.append(self.statusbar)

        self.toolbar_view = Adw.ToolbarView()
        self.toolbar_view.add_top_bar(self.header)
        # Keep the formatting toolbar in the fixed chrome, outside the
        # document's scrolling area, so the editor scrollbar cannot overlap it.
        self.toolbar_view.add_top_bar(self.formatbar)
        self.toolbar_view.set_content(self.body)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.toolbar_view)
        self.set_content(self.toast_overlay)

    def _header_button(self, icon_name: str, tooltip: str, callback):
        button = Gtk.Button.new_from_icon_name(icon_name)
        button.add_css_class("flat")
        button.set_tooltip_text(tooltip)
        button.connect("clicked", lambda _b: callback())
        return button

    def _build_header(self) -> None:
        self.header = Adw.HeaderBar()
        self.header.add_css_class("fw-header")

        # Centred brand + document chip.
        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_box.set_valign(Gtk.Align.CENTER)
        brand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        brand_box.add_css_class("fw-brand")
        brand_box.set_valign(Gtk.Align.CENTER)
        mark = Gtk.Label(label="F")
        mark.add_css_class("fw-brand-mark")
        mark.set_valign(Gtk.Align.CENTER)
        brand_box.append(mark)
        name = Gtk.Label(label=__app_name__)
        name.add_css_class("fw-brand-name")
        name.set_valign(Gtk.Align.CENTER)
        brand_box.append(name)
        badge = Gtk.Label(label="AI VIBE-CODED")
        badge.add_css_class("fw-badge-ai")
        badge.set_valign(Gtk.Align.CENTER)
        badge.set_tooltip_text(__tagline__)
        brand_box.append(badge)
        title_box.append(brand_box)

        self.doc_chip = Gtk.Label(label="")
        self.doc_chip.add_css_class("fw-doc-chip")
        self.doc_chip.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.doc_chip.set_max_width_chars(34)
        self.doc_chip.set_valign(Gtk.Align.CENTER)
        title_box.append(self.doc_chip)
        self.header.set_title_widget(title_box)

        # Start: sidebar toggle, new, open, save.
        self.sidebar_btn = Gtk.ToggleButton()
        self.sidebar_btn.set_child(Gtk.Image.new_from_icon_name("sidebar-show-symbolic"))
        self.sidebar_btn.add_css_class("flat")
        self.sidebar_btn.set_tooltip_text("Toggle sidebar (F9)")
        self.sidebar_btn.connect("toggled", self._on_sidebar_toggled)
        self.header.pack_start(self.sidebar_btn)
        self.new_btn = self._header_button(
            "document-new-symbolic", "New document (Ctrl+N)", self.action_new
        )
        self.header.pack_start(self.new_btn)
        self.header.pack_start(
            self._header_button("document-open-symbolic", "Open file (Ctrl+O)", self.action_open)
        )
        self.save_btn = self._header_button(
            "document-save-symbolic", "Save (Ctrl+S)", self.action_save
        )
        self.header.pack_start(self.save_btn)

        # End: AI assistant, theme popover, export popover, main menu.
        self.ai_btn = Gtk.Button.new_from_icon_name("starred-symbolic")
        self.ai_btn.add_css_class("flat")
        self.ai_btn.add_css_class("fw-ai-header-btn")
        self.ai_btn.set_tooltip_text("AI writing assistant (Ctrl+Shift+A)")
        self.ai_btn.connect("clicked", lambda _b: self.action_ai_assistant())
        self.header.pack_end(self.ai_btn)

        self.theme_popover = ThemePopover(self)
        self.theme_btn = Gtk.MenuButton()
        self.theme_btn.set_icon_name("preferences-color-symbolic")
        self.theme_btn.add_css_class("flat")
        self.theme_btn.set_tooltip_text("Themes & appearance")
        self.theme_btn.set_popover(self.theme_popover)
        self.header.pack_end(self.theme_btn)

        self.export_popover = self._build_export_popover()
        self.export_btn = Gtk.MenuButton()
        self.export_btn.set_icon_name("document-send-symbolic")
        self.export_btn.add_css_class("flat")
        self.export_btn.set_tooltip_text("Export & share")
        self.export_btn.set_popover(self.export_popover)
        self.header.pack_end(self.export_btn)

        self.menu_btn = Gtk.MenuButton()
        self.menu_btn.set_icon_name("open-menu-symbolic")
        self.menu_btn.add_css_class("flat")
        self.menu_btn.set_tooltip_text("Main menu")
        self.menu_btn.set_menu_model(self._build_main_menu())
        self.header.pack_end(self.menu_btn)

    def _menu_item(self, label: str, action: str, icon: str | None = None) -> Gio.MenuItem:
        # GtkPopoverMenu renders model labels as Pango markup, so escape them.
        safe_label = GLib.markup_escape_text(label) if ("&" in label or "<" in label) else label
        item = Gio.MenuItem.new(safe_label, action)
        if icon:
            try:
                item.set_icon(Gio.ThemedIcon.new(icon))
            except Exception:
                pass
        return item

    def _build_main_menu(self) -> Gio.Menu:
        menu = Gio.Menu()

        section = Gio.Menu()
        for label, name, icon in (
            ("New Document", "new", "document-new-symbolic"),
            ("Open…", "open", "document-open-symbolic"),
            ("Save", "save", "document-save-symbolic"),
            ("Save As…", "save-as", "document-save-as-symbolic"),
        ):
            section.append_item(self._menu_item(label, f"win.{name}", icon))
        menu.append_section(None, section)

        section = Gio.Menu()
        for label, name, icon in (
            ("Find & Replace…", "replace", "edit-find-replace-symbolic"),
            ("Document Properties…", "properties", "document-properties-symbolic"),
            ("Page Setup…", "page-setup", "document-page-setup-symbolic"),
            ("Print Preview…", "print", "document-print-symbolic"),
        ):
            section.append_item(self._menu_item(label, f"win.{name}", icon))
        menu.append_section(None, section)

        section = Gio.Menu()
        for label, name, icon in (
            ("Focus Mode", "focus-mode", None),
            ("Typewriter Mode", "typewriter", None),
            ("Toggle Sidebar", "toggle-sidebar", "sidebar-show-symbolic"),
            ("Full Screen", "fullscreen", "view-fullscreen-symbolic"),
        ):
            section.append_item(self._menu_item(label, f"win.{name}", icon))
        menu.append_section(None, section)

        section = Gio.Menu()
        for label, name, icon in (
            ("AI Writing Assistant", "ai-assistant", "starred-symbolic"),
            ("AI Provider & API Key…", "ai-settings", "dialog-password-symbolic"),
            ("Command Palette", "command-palette", "system-search-symbolic"),
            ("Preferences…", "preferences", "emblem-system-symbolic"),
            ("Keyboard Shortcuts", "shortcuts", None),
            ("About FanWord", "about", "help-about-symbolic"),
            ("Quit", "quit", "application-exit-symbolic"),
        ):
            section.append_item(self._menu_item(label, f"win.{name}", icon))
        menu.append_section(None, section)
        return menu

    def _menu_button(
        self,
        popover: Gtk.Popover,
        title: str,
        callback,
        *,
        icon: str | None = None,
        glyph: str | None = None,
        accel: str = "",
        subtitle: str | None = None,
        sensitive: bool = True,
        glyph_width: int = 26,
    ) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("flat")
        button.add_css_class("fw-menu-row")
        button.set_sensitive(sensitive)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        if icon:
            image = Gtk.Image.new_from_icon_name(icon)
            image.set_pixel_size(16)
            image.set_valign(Gtk.Align.CENTER)
            image.set_size_request(glyph_width, -1)
            box.append(image)
        elif glyph:
            label = Gtk.Label(label=glyph)
            label.add_css_class("fw-menu-glyph")
            label.set_valign(Gtk.Align.CENTER)
            label.set_size_request(glyph_width, -1)
            box.append(label)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        labels.set_valign(Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0)
        title_label.add_css_class("fw-command-title")
        labels.append(title_label)
        if subtitle:
            sub = Gtk.Label(label=subtitle, xalign=0)
            sub.add_css_class("fw-tiny")
            sub.add_css_class("fw-dim")
            labels.append(sub)
        labels.set_hexpand(True)
        box.append(labels)
        if accel:
            accel_label = Gtk.Label(label=accel)
            accel_label.add_css_class("fw-menu-accel")
            accel_label.set_valign(Gtk.Align.CENTER)
            box.append(accel_label)
        button.set_child(box)

        def clicked(_b):
            try:
                popover.popdown()
            except Exception:
                pass
            callback()

        button.connect("clicked", clicked)
        return button

    def _export_menu_available(self, fmt: str) -> bool:
        converters = available_converters()
        if converters.get("libreoffice"):
            return True
        if converters.get("pandoc") and fmt in ("docx", "odt"):
            return True
        return fmt in ("pdf", "html", "markdown", "txt")

    def _build_export_popover(self) -> Gtk.Popover:
        popover = Gtk.Popover()
        popover.set_has_arrow(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_margin_top(7)
        box.set_margin_bottom(7)
        box.set_margin_start(7)
        box.set_margin_end(7)
        box.set_size_request(286, -1)
        heading = Gtk.Label(label="EXPORT & SHARE", xalign=0)
        heading.add_css_class("fw-section-title")
        heading.set_margin_start(8)
        heading.set_margin_bottom(4)
        box.append(heading)
        for fmt, title, glyph, _pattern, _always in EXPORT_FORMATS:
            available = self._export_menu_available(fmt)
            box.append(
                self._menu_button(
                    popover,
                    title,
                    lambda f=fmt: self._export_with_dialog(f),
                    glyph=glyph,
                    subtitle=None if available else "Needs Pandoc or LibreOffice",
                    sensitive=available,
                    glyph_width=44,
                )
            )
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.set_margin_top(4)
        sep.set_margin_bottom(4)
        box.append(sep)
        box.append(
            self._menu_button(
                popover,
                "Print Preview (PDF)…",
                self.action_print,
                icon="document-print-symbolic",
                accel="Ctrl+P",
            )
        )
        popover.set_child(box)
        return popover

    # ------------------------------------------------------------- format bar
    def _focus_editor(self) -> None:
        try:
            self.editor.grab_focus()
        except Exception:
            pass

    def _tb_icon_button(self, icon: str, tooltip: str, callback) -> Gtk.Button:
        button = Gtk.Button.new_from_icon_name(icon)
        button.add_css_class("flat")
        button.set_tooltip_text(tooltip)
        button.connect("clicked", lambda _b: callback())
        return button

    def _tb_label_button(
        self, glyph: str, tooltip: str, callback, css: str = "", width: int = 30
    ) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("flat")
        button.set_tooltip_text(tooltip)
        label = Gtk.Label(label=glyph)
        label.add_css_class("fw-tb-glyph")
        if css:
            label.add_css_class(css)
        button.set_child(label)
        button.set_size_request(width, -1)
        button.connect("clicked", lambda _b: callback())
        return button

    def _tb_toggle(
        self, glyph: str, tooltip: str, callback, css: str = "", icon: str | None = None
    ) -> Gtk.ToggleButton:
        button = Gtk.ToggleButton()
        button.add_css_class("flat")
        button.set_tooltip_text(tooltip)
        if icon:
            button.set_child(Gtk.Image.new_from_icon_name(icon))
        else:
            label = Gtk.Label(label=glyph)
            label.add_css_class("fw-tb-glyph")
            if css:
                label.add_css_class(css)
            button.set_child(label)

        def toggled(btn):
            if self._syncing_format:
                return
            callback()
            self._focus_editor()

        button.connect("toggled", toggled)
        return button

    @staticmethod
    def _tb_sep() -> Gtk.Separator:
        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep.add_css_class("fw-toolbar-sep")
        return sep

    def _build_insert_popover(self) -> Gtk.Popover:
        popover = Gtk.Popover()
        popover.set_has_arrow(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_margin_top(7)
        box.set_margin_bottom(7)
        box.set_margin_start(7)
        box.set_margin_end(7)
        box.set_size_request(288, -1)
        entries = [
            ("Current date", "insert-date", "◷", "Ctrl+Alt+D"),
            ("Current time", "insert-time", "◴", ""),
            ("Horizontal rule", "insert-hr", "―", "Ctrl+Alt+H"),
            ("Page break", "insert-pagebreak", "⇥", "Ctrl+Enter"),
            ("Quote block", "quote", "“”", "Ctrl+Alt+Q"),
            ("Code block", "codeblock", "{ }", "Ctrl+Alt+C"),
            ("Caption", "caption", "Aa", ""),
            ("divider", None, None, None),
            ("Image…", "insert-image", None, "Ctrl+Alt+I"),
            ("Table…", "insert-table", "▦", "Ctrl+Alt+T"),
            ("Edit table at cursor…", "edit-table", "▦", ""),
            ("Link…", "insert-link", None, "Ctrl+K"),
            ("Special character…", "insert-special-char", "Ω", ""),
            ("divider", None, None, None),
            ("Paragraph spacing & indentation…", "paragraph", "¶", ""),
        ]
        for title, name, glyph, accel in entries:
            if name is None:
                sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                sep.set_margin_top(4)
                sep.set_margin_bottom(4)
                box.append(sep)
                continue
            if glyph is None:
                icon_name = {
                    "insert-image": "insert-image-symbolic",
                    "insert-link": "insert-link-symbolic",
                }.get(name)
                box.append(
                    self._menu_button(
                        popover,
                        title,
                        lambda n=name: self._act(n),
                        icon=icon_name,
                        accel=accel,
                    )
                )
            else:
                box.append(
                    self._menu_button(
                        popover, title, lambda n=name: self._act(n), glyph=glyph, accel=accel
                    )
                )
        popover.set_child(box)
        return popover

    def _build_format_bar(self) -> Gtk.Box:
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        wrapper.add_css_class("fw-formatbar")
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroller.set_propagate_natural_height(True)
        scroller.set_child(self._build_toolbar_content())
        wrapper.append(scroller)
        return wrapper

    def _build_toolbar_content(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        bar.add_css_class("fw-formatbar-content")
        bar.set_valign(Gtk.Align.CENTER)

        # Paragraph style & typeface.
        self.style_dropdown = Gtk.DropDown.new_from_strings(
            [STYLE_LABELS[tag] for tag in STYLE_MENU]
        )
        self.style_dropdown.set_tooltip_text("Paragraph style")
        self.style_dropdown.set_size_request(118, -1)
        self.style_dropdown.add_css_class("fw-toolbar-dropdown")
        self.style_dropdown.connect("notify::selected", self._on_style_dropdown_changed)
        bar.append(self.style_dropdown)

        self.family_dropdown = Gtk.DropDown.new_from_strings(
            [label for label, _value in FONT_FAMILIES]
        )
        self.family_dropdown.set_tooltip_text("Typeface")
        self.family_dropdown.set_size_request(124, -1)
        self.family_dropdown.add_css_class("fw-toolbar-dropdown")
        self.family_dropdown.connect("notify::selected", self._on_family_dropdown_changed)
        bar.append(self.family_dropdown)

        self.size_spin = Gtk.SpinButton.new_with_range(4, 200, 1)
        self.size_spin.set_digits(0)
        self.size_spin.set_numeric(True)
        self.size_spin.set_value(11)
        self.size_spin.set_width_chars(2)
        self.size_spin.set_tooltip_text("Font size (pt)")
        self.size_spin.set_valign(Gtk.Align.CENTER)
        self.size_spin.connect("value-changed", self._on_size_spin_changed)
        bar.append(self.size_spin)

        bar.append(self._tb_sep())
        self.undo_btn = self._tb_icon_button(
            "edit-undo-symbolic", "Undo (Ctrl+Z)", self.action_undo
        )
        self.redo_btn = self._tb_icon_button(
            "edit-redo-symbolic", "Redo (Ctrl+Shift+Z)", self.action_redo
        )
        bar.append(self.undo_btn)
        bar.append(self.redo_btn)

        bar.append(self._tb_sep())
        self._toggle_buttons: dict[str, Gtk.ToggleButton] = {}
        toggles = [
            ("bold", "B", "Bold (Ctrl+B)", self.editor.toggle_bold, "fw-tb-glyph"),
            ("italic", "I", "Italic (Ctrl+I)", self.editor.toggle_italic, "fw-tb-italic"),
            ("underline", "U", "Underline (Ctrl+U)", self.editor.toggle_underline, "fw-tb-underline"),
            (
                "strikethrough",
                "S",
                "Strikethrough",
                self.editor.toggle_strikethrough,
                "fw-tb-strike",
            ),
            ("code", "</>", "Inline code", self.editor.toggle_code, "fw-tb-code"),
        ]
        for name, glyph, tooltip, callback, css in toggles:
            button = self._tb_toggle(glyph, tooltip, callback, css=css)
            self._toggle_buttons[name] = button
            bar.append(button)

        bar.append(self._tb_sep())
        self.text_color_btn = ColorPickerButton(
            "A",
            "Text colour",
            PRESET_TEXT_COLORS,
            self._on_pick_text_color,
            reset_label="Automatic (theme text)",
            glyph_css="fw-tb-glyph",
        )
        self.highlight_color_btn = ColorPickerButton(
            "▮",
            "Highlight colour",
            PRESET_HIGHLIGHTS,
            self._on_pick_highlight_color,
            reset_label="Remove highlight",
        )
        bar.append(self.text_color_btn)
        bar.append(self.highlight_color_btn)

        bar.append(self._tb_sep())
        self._align_buttons: dict[str, Gtk.ToggleButton] = {}
        first_align = None
        for tag, icon, tooltip in (
            ("align-left", "format-justify-left-symbolic", "Align left"),
            ("align-center", "format-justify-center-symbolic", "Align center"),
            ("align-right", "format-justify-right-symbolic", "Align right"),
            ("align-justify", "format-justify-fill-symbolic", "Justify"),
        ):
            button = Gtk.ToggleButton()
            button.add_css_class("flat")
            button.set_child(Gtk.Image.new_from_icon_name(icon))
            button.set_tooltip_text(tooltip)
            if first_align is None:
                first_align = button
            else:
                button.set_group(first_align)
            button.connect("toggled", self._on_align_toggled, tag)
            self._align_buttons[tag] = button
            bar.append(button)

        bar.append(self._tb_sep())
        self._list_buttons: dict[str, Gtk.ToggleButton] = {}
        for kind, icon, tooltip in (
            ("bullet", "view-list-bullet-symbolic", "Bulleted list"),
            ("number", "view-list-ordered-symbolic", "Numbered list"),
        ):
            button = Gtk.ToggleButton()
            button.add_css_class("flat")
            button.set_child(Gtk.Image.new_from_icon_name(icon))
            button.set_tooltip_text(tooltip)
            button.connect("clicked", lambda _b, k=kind: self._on_list_button(k))
            self._list_buttons[kind] = button
            bar.append(button)
        bar.append(
            self._tb_icon_button(
                "format-indent-less-symbolic",
                "Decrease indent",
                lambda: self._format_call(lambda: self.editor.shift_indent(-1)),
            )
        )
        bar.append(
            self._tb_icon_button(
                "format-indent-more-symbolic",
                "Increase indent",
                lambda: self._format_call(lambda: self.editor.shift_indent(1)),
            )
        )

        bar.append(self._tb_sep())
        bar.append(
            self._tb_label_button(
                "¶",
                "Paragraph spacing & indentation…",
                self.action_paragraph,
            )
        )
        bar.append(
            self._tb_icon_button(
                "edit-clear-all-symbolic",
                "Clear formatting (Ctrl+M)",
                self.action_clear_formatting,
            )
        )

        bar.append(self._tb_sep())
        bar.append(
            self._tb_icon_button(
                "insert-image-symbolic", "Insert image (Ctrl+Alt+I)", self.action_insert_image
            )
        )
        bar.append(
            self._tb_label_button(
                "▦", "Insert table (Ctrl+Alt+T)", self.action_insert_table
            )
        )
        bar.append(
            self._tb_icon_button(
                "insert-link-symbolic", "Insert link (Ctrl+K)", self.action_insert_link
            )
        )
        self._insert_popover = self._build_insert_popover()
        self.insert_btn = Gtk.MenuButton()
        self.insert_btn.add_css_class("flat")
        self.insert_btn.set_tooltip_text("More things to insert")
        insert_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        insert_box.append(Gtk.Label(label="Insert"))
        arrow = Gtk.Image.new_from_icon_name("pan-down-symbolic")
        arrow.set_pixel_size(12)
        insert_box.append(arrow)
        self.insert_btn.set_child(insert_box)
        self.insert_btn.set_popover(self._insert_popover)
        bar.append(self.insert_btn)
        return bar

    def _format_call(self, callback) -> None:
        if not self._require_doc():
            return
        callback()
        self._focus_editor()

    # --------------------------------------------------- format bar handlers
    def _on_style_dropdown_changed(self, dropdown, _pspec) -> None:
        if self._syncing_format:
            return
        index = dropdown.get_selected()
        if 0 <= index < len(STYLE_MENU):
            self._format_call(lambda: self.editor.apply_paragraph_style(STYLE_MENU[index]))

    def _on_family_dropdown_changed(self, dropdown, _pspec) -> None:
        if self._syncing_format:
            return
        index = dropdown.get_selected()
        if 0 <= index < len(FONT_FAMILIES):
            family = FONT_FAMILIES[index][1]

            def apply():
                if family is None:
                    self.editor._set_direct("font:", None)
                else:
                    self.editor.set_font_family(family)

            self._format_call(apply)

    def _on_size_spin_changed(self, spin) -> None:
        if self._syncing_format:
            return
        self._format_call(lambda: self.editor.set_font_size(float(spin.get_value())))

    def _apply_color_from_popover(self, setter, color: str | None) -> None:
        if not self._require_doc():
            return
        try:
            scroller_adj = self.editor_scroller.get_vadjustment()
            scroll_pos = scroller_adj.get_value()
        except Exception:
            scroller_adj = None
            scroll_pos = None
        scheduled = tuple(
            it.get_offset() for it in self.editor.buffer.get_selection_bounds()
        )
        setter(color)
        self._focus_editor()
        # Grabbing focus after a popover closes can make GtkScrolledWindow
        # re-scroll to the focused TextView; keep the reader's place instead.
        if scroller_adj is not None and scroll_pos is not None:
            try:
                scroller_adj.set_value(scroll_pos)
            except Exception:
                pass
        if scheduled:
            GLib.timeout_add(140, self._collapse_color_selection, scheduled)

    def _collapse_color_selection(self, range_offsets: tuple[int, int]) -> bool:
        """Reveal the applied highlight by collapsing the still-active selection."""
        try:
            buffer = self.editor.buffer
            bounds = buffer.get_selection_bounds()
            if bounds and tuple(it.get_offset() for it in bounds) == range_offsets:
                buffer.place_cursor(bounds[1])
        except Exception:
            pass
        return False

    def _on_pick_text_color(self, color: str | None) -> None:
        self._apply_color_from_popover(self.editor.set_foreground, color)

    def _on_pick_highlight_color(self, color: str | None) -> None:
        self._apply_color_from_popover(self.editor.set_background, color)

    def _collapse_editor_selection(self) -> None:
        """Move the caret to the end of the applied range so the colour is visible."""
        try:
            buffer = self.editor.buffer
            bounds = buffer.get_selection_bounds()
            if bounds:
                buffer.place_cursor(bounds[1])
        except Exception:
            pass

    def _on_align_toggled(self, button, tag: str) -> None:
        if self._syncing_format:
            return
        if not button.get_active():
            return
        self._format_call(lambda: self.editor.apply_alignment(tag))

    def _on_list_button(self, kind: str) -> None:
        if self._syncing_format:
            return
        self._format_call(lambda: self.editor.toggle_list(kind))

    # ----------------------------------------------------------- editor page
    def _build_content_stack(self) -> Gtk.Stack:
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.add_named(self._build_editor_page(), "editor")
        self.stack.add_named(self._build_welcome_page(), "welcome")
        return self.stack

    def _build_editor_page(self) -> Gtk.Widget:
        self.editor_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.editor_area.add_css_class("fw-editor-area")
        self.editor_area.set_hexpand(True)
        self.editor_area.set_vexpand(True)

        self.editor_scroller = Gtk.ScrolledWindow()
        self.editor_scroller.add_css_class("fw-editor-scroll")
        self.editor_scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.editor_scroller.set_hexpand(True)
        self.editor_scroller.set_vexpand(True)

        self.pad = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pad.add_css_class("fw-editor-pad")
        self.pad.set_halign(Gtk.Align.CENTER)
        self.pad.set_valign(Gtk.Align.START)
        self.pad.set_vexpand(True)
        self.pad.set_hexpand(False)

        self.paper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.paper.add_css_class("fw-paper")
        self.paper.set_valign(Gtk.Align.START)
        self.paper.set_halign(Gtk.Align.FILL)
        self.paper.append(self.editor)
        self.pad.append(self.paper)
        self.editor_scroller.set_child(self.pad)

        overlay = Gtk.Overlay()
        overlay.set_child(self.editor_scroller)
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.exit_focus_btn = Gtk.Button()
        self.exit_focus_btn.add_css_class("fw-exit-focus")
        exit_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        exit_box.append(Gtk.Image.new_from_icon_name("view-restore-symbolic"))
        exit_box.append(Gtk.Label(label="Exit focus"))
        self.exit_focus_btn.set_child(exit_box)
        self.exit_focus_btn.set_halign(Gtk.Align.END)
        self.exit_focus_btn.set_valign(Gtk.Align.START)
        self.exit_focus_btn.set_margin_top(14)
        self.exit_focus_btn.set_margin_end(14)
        self.exit_focus_btn.set_tooltip_text("Exit focus mode (Esc)")
        self.exit_focus_btn.set_visible(False)
        self.exit_focus_btn.connect("clicked", lambda _b: self.action_focus_mode())
        overlay.add_overlay(self.exit_focus_btn)

        self.editor_area.append(overlay)
        self._apply_page_geometry()
        return self.editor_area

    # ---------------------------------------------------------- welcome page
    def _welcome_button(self, label: str, icon: str, callback, primary: bool = False) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("fw-welcome-action")
        if primary:
            button.add_css_class("fw-welcome-primary")
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        image = Gtk.Image.new_from_icon_name(icon)
        image.set_pixel_size(16)
        content.append(image)
        content.append(Gtk.Label(label=label))
        button.set_child(content)
        button.connect("clicked", lambda _b: callback())
        return button

    def _section_heading(self, title: str, trailing: Gtk.Widget | None = None) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.add_css_class("fw-section-row")
        label = Gtk.Label(label=title.upper(), xalign=0)
        label.add_css_class("fw-section-title")
        label.set_hexpand(True)
        row.append(label)
        if trailing is not None:
            row.append(trailing)
        return row

    def _build_welcome_page(self) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow()
        scroller.add_css_class("fw-welcome-scroll")
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_hexpand(True)
        scroller.set_vexpand(True)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.add_css_class("fw-welcome")
        outer.set_halign(Gtk.Align.CENTER)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_hexpand(True)
        outer.set_vexpand(True)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        card.add_css_class("fw-welcome-card")
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)
        card.set_size_request(760, -1)

        # ------------------------------------------------------------- hero
        logo = Gtk.Label(label="F")
        logo.add_css_class("fw-welcome-logo")
        logo.set_halign(Gtk.Align.CENTER)
        logo.set_valign(Gtk.Align.CENTER)
        card.append(logo)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_row.set_halign(Gtk.Align.CENTER)
        title_row.set_valign(Gtk.Align.CENTER)
        title = Gtk.Label(label=__app_name__)
        title.add_css_class("fw-welcome-title")
        title_row.append(title)
        ai_badge = Gtk.Label(label="AI VIBE-CODED")
        ai_badge.add_css_class("fw-badge-ai")
        ai_badge.set_valign(Gtk.Align.CENTER)
        ai_badge.set_tooltip_text("Designed and built in a conversation with AI")
        title_row.append(ai_badge)
        card.append(title_row)

        tagline = Gtk.Label(label=__tagline__)
        tagline.add_css_class("fw-welcome-sub")
        tagline.set_halign(Gtk.Align.CENTER)
        card.append(tagline)

        description = Gtk.Label(
            label=(
                "Your modern desktop word processor — rich formatting, templates, tables, "
                "images, live statistics, ten handcrafted themes and beautiful PDF, HTML, "
                "Markdown and Office exports. All vibe-coded with AI, all yours."
            ),
            wrap=True,
            justify=Gtk.Justification.CENTER,
            max_width_chars=70,
        )
        description.add_css_class("fw-dim")
        description.set_halign(Gtk.Align.CENTER)
        card.append(description)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.set_halign(Gtk.Align.CENTER)
        actions.append(self._welcome_button("New document", "document-new-symbolic", self.action_new, primary=True))
        actions.append(self._welcome_button("Open file…", "folder-open-symbolic", self.action_open))
        actions.append(
            self._welcome_button(
                "Command palette", "system-search-symbolic", self.action_command_palette
            )
        )
        card.append(actions)

        # -------------------------------------------------------- templates
        template_hint = Gtk.Label(label="Fully editable starting points")
        template_hint.add_css_class("fw-tiny")
        template_hint.add_css_class("fw-dim")
        card.append(self._section_heading("Start from a template", template_hint))
        template_grid = Gtk.Grid()
        template_grid.set_column_spacing(8)
        template_grid.set_row_spacing(8)
        template_grid.set_column_homogeneous(True)
        template_grid.set_halign(Gtk.Align.FILL)
        template_grid.set_hexpand(True)
        for index, template in enumerate(TEMPLATES):
            button = Gtk.Button()
            button.add_css_class("flat")
            button.add_css_class("fw-template-card")
            button.set_tooltip_text(template["blurb"])
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            glyph = Gtk.Label(label=template.get("glyph", "□"))
            glyph.add_css_class("fw-template-glyph")
            glyph.set_valign(Gtk.Align.CENTER)
            glyph.set_size_request(24, -1)
            content.append(glyph)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text_box.set_valign(Gtk.Align.CENTER)
            name = Gtk.Label(label=template["name"], xalign=0)
            name.add_css_class("fw-template-name")
            blurb = Gtk.Label(label=template["blurb"], xalign=0, wrap=True, max_width_chars=24)
            blurb.add_css_class("fw-template-blurb")
            text_box.append(name)
            text_box.append(blurb)
            text_box.set_hexpand(True)
            content.append(text_box)
            button.set_child(content)
            button.connect(
                "clicked", lambda _b, key=template["key"]: self.new_document_with_template(key)
            )
            template_grid.attach(button, index % 3, index // 3, 1, 1)
        card.append(template_grid)

        # ---------------------------------------------------------- recents
        self._clear_recents_btn = Gtk.Button(label="Clear")
        self._clear_recents_btn.add_css_class("flat")
        self._clear_recents_btn.add_css_class("fw-link-btn")
        self._clear_recents_btn.set_tooltip_text("Clear the recent documents list")
        self._clear_recents_btn.connect("clicked", lambda _b: self._clear_recents())
        card.append(self._section_heading("Recent documents", self._clear_recents_btn))
        self._recents_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.append(self._recents_container)

        # ------------------------------------------------------------ footer
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        card.append(sep)
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(False)
        flow.set_max_children_per_line(4)
        flow.set_min_children_per_line(2)
        flow.set_column_spacing(6)
        flow.set_row_spacing(6)
        flow.set_halign(Gtk.Align.CENTER)
        flow.set_valign(Gtk.Align.CENTER)
        flow.set_can_focus(False)
        for feature in WELCOME_FEATURES:
            chip = Gtk.Label(label=feature)
            chip.add_css_class("fw-welcome-chip")
            chip.set_valign(Gtk.Align.CENTER)
            flow.append(chip)
        card.append(flow)

        footer = Gtk.Label(label=f"FanWord {__version__}  ·  built with GTK 4, libadwaita & AI")
        footer.add_css_class("fw-tiny")
        footer.add_css_class("fw-dim")
        footer.set_halign(Gtk.Align.CENTER)
        card.append(footer)

        outer.append(card)
        scroller.set_child(outer)
        self._welcome_page = scroller
        self._update_recents()
        return scroller

    def _update_recents(self) -> None:
        container = getattr(self, "_recents_container", None)
        if container is None:
            return
        while True:
            child = container.get_first_child()
            if child is None:
                break
            container.remove(child)
        recent = [p for p in (self.settings.get("recent", []) or []) if isinstance(p, str)]
        recent = recent[:RECENT_LIMIT]
        self._clear_recents_btn.set_sensitive(bool(recent))
        if not recent:
            empty = Gtk.Label(label="No recent documents yet. Files you open or save will appear here.")
            empty.add_css_class("fw-tiny")
            empty.add_css_class("fw-dim")
            empty.set_halign(Gtk.Align.START)
            empty.set_margin_top(2)
            empty.set_margin_bottom(2)
            container.append(empty)
            return
        for path in recent:
            file_path = Path(path)
            exists = file_path.exists()
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.add_css_class("fw-recent-row")
            open_btn = Gtk.Button()
            open_btn.add_css_class("flat")
            open_btn.add_css_class("fw-recent-open")
            open_btn.set_hexpand(True)
            open_btn.set_tooltip_text(path)
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon_name = (
                "x-office-document-symbolic"
                if file_path.suffix.lower() == ".fanword"
                else "text-x-generic-symbolic"
            )
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(18)
            icon.set_valign(Gtk.Align.CENTER)
            content.append(icon)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            text_box.set_valign(Gtk.Align.CENTER)
            name = Gtk.Label(label=file_path.stem or file_path.name, xalign=0)
            name.add_css_class("fw-recent-name")
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_max_width_chars(48)
            text_box.append(name)
            sub_text = str(file_path.parent)
            if not exists:
                sub_text = "File not found  ·  " + sub_text
            sub = Gtk.Label(label=sub_text, xalign=0)
            sub.add_css_class("fw-recent-path")
            sub.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            sub.set_max_width_chars(56)
            text_box.append(sub)
            text_box.set_hexpand(True)
            content.append(text_box)
            open_btn.set_child(content)
            open_btn.connect("clicked", lambda _b, p=path: self._open_recent(p))
            row.append(open_btn)
            remove_btn = Gtk.Button.new_from_icon_name("window-close-symbolic")
            remove_btn.add_css_class("flat")
            remove_btn.add_css_class("fw-pill-close")
            remove_btn.set_valign(Gtk.Align.CENTER)
            remove_btn.set_tooltip_text("Remove from recent documents")
            remove_btn.connect("clicked", lambda _b, p=path: self._remove_recent(p))
            row.append(remove_btn)
            container.append(row)
        container.set_visible(True)

    def _clear_recents(self) -> None:
        self.settings.clear_recent()
        self._update_recents()
        self._toast("Recent documents cleared")

    def _remove_recent(self, path: str) -> None:
        self.settings.remove_recent(path)
        self._update_recents()

    def _open_recent(self, path: str) -> None:
        if not Path(path).exists():
            self._toast("That file no longer exists — removing it from recents")
            self.settings.remove_recent(path)
            self._update_recents()
            return
        self._confirm_unsaved(
            "Open another document?", lambda: self.open_path(path)
        )

    # --------------------------------------------------------------- sidebar
    def _build_sidebar(self) -> Gtk.Widget:
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar.add_css_class("fw-sidebar")
        sidebar.set_size_request(280, -1)
        sidebar.set_vexpand(True)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.add_css_class("fw-sidebar-header")
        title = Gtk.Label(label="Navigator", xalign=0)
        title.add_css_class("fw-sidebar-title")
        title.set_hexpand(True)
        header.append(title)
        sidebar.append(header)

        tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tabs.set_homogeneous(True)
        tabs.add_css_class("fw-sidebar-tabs")
        tabs.set_margin_start(10)
        tabs.set_margin_end(10)
        tabs.set_margin_bottom(8)
        self._sidebar_tabs: dict[str, Gtk.ToggleButton] = {}
        first = None
        for key, label in (
            ("outline", "Outline"),
            ("styles", "Styles"),
            ("info", "Info"),
            ("ai", "AI"),
        ):
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("flat")
            if key == "ai":
                button.add_css_class("fw-ai-tab")
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("clicked", self._on_sidebar_tab_clicked, key)
            self._sidebar_tabs[key] = button
            tabs.append(button)
        sidebar.append(tabs)

        self._sidebar_stack = Gtk.Stack()
        self._sidebar_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._sidebar_stack.set_transition_duration(120)
        self._sidebar_stack.set_vexpand(True)
        self._sidebar_stack.set_hexpand(True)
        self._sidebar_stack.add_named(self._build_outline_page(), "outline")
        self._sidebar_stack.add_named(self._build_styles_page(), "styles")
        self._sidebar_stack.add_named(self._build_info_page(), "info")
        self.ai_panel = AIAssistantPanel(self)
        self._sidebar_stack.add_named(self.ai_panel, "ai")
        sidebar.append(self._sidebar_stack)
        self._sidebar_stack.set_visible_child_name("outline")
        if "outline" in self._sidebar_tabs:
            self._sidebar_tabs["outline"].set_active(True)
        return sidebar

    def _on_sidebar_tab_clicked(self, _button, key: str) -> None:
        button = self._sidebar_tabs.get(key)
        if button is not None and not button.get_active():
            button.set_active(True)
        self._sidebar_stack.set_visible_child_name(key)

    def _select_sidebar_tab(self, key: str) -> None:
        if key not in self._sidebar_tabs:
            return
        self._syncing_sidebar = True
        try:
            self._sidebar_tabs[key].set_active(True)
        finally:
            self._syncing_sidebar = False
        self._sidebar_stack.set_visible_child_name(key)

    def _build_outline_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._outline_empty = Gtk.Label(
            label="No headings yet.\nApply a Title or Heading style and it will appear here for quick navigation.",
            wrap=True,
            justify=Gtk.Justification.CENTER,
        )
        self._outline_empty.add_css_class("fw-sidebar-empty")
        self._outline_empty.set_vexpand(True)
        page.append(self._outline_empty)

        self._outline_scroller = Gtk.ScrolledWindow()
        self._outline_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._outline_scroller.set_vexpand(True)
        self._outline_scroller.set_visible(False)
        self._outline_list = Gtk.ListBox()
        self._outline_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._outline_list.set_activate_on_single_click(True)
        self._outline_list.connect("row-activated", self._on_outline_row)
        self._outline_scroller.set_child(self._outline_list)
        page.append(self._outline_scroller)
        return page

    def _on_outline_row(self, _listbox, row) -> None:
        line = getattr(row, "_line", None)
        if line is None:
            return
        self.editor.scroll_line_to_top(int(line))
        if self.split_view.get_collapsed():
            self.set_sidebar_visible(False, focus=True)

    def _rebuild_outline(self, items: list[dict]) -> None:
        self._outline = list(items or [])
        listbox = self._outline_list
        while True:
            row = listbox.get_row_at_index(0)
            if row is None:
                break
            listbox.remove(row)
        has_items = bool(self._outline)
        self._outline_empty.set_visible(not has_items)
        self._outline_scroller.set_visible(has_items)
        for item in self._outline[:300]:
            level = int(item.get("level", 1))
            row = Gtk.ListBoxRow()
            row._line = int(item.get("line", 0))
            label = Gtk.Label(label=item.get("text", ""), xalign=0)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.add_css_class("fw-outline-text")
            if level <= 0:
                label.add_css_class("fw-outline-h1")
            else:
                label.add_css_class(f"fw-outline-h{max(1, min(6, level))}")
            row.set_child(label)
            row.set_tooltip_text(item.get("text", ""))
            listbox.append(row)

    def _build_styles_page(self) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.set_activate_on_single_click(True)
        for tag, sample, preview_css in STYLE_PREVIEW_ROWS:
            row = Gtk.ListBoxRow()
            row._style = tag
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            label = Gtk.Label(label=sample, xalign=0)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.add_css_class("fw-style-preview")
            label.add_css_class(preview_css)
            box.append(label)
            row.set_child(box)
            row.set_tooltip_text(f"Apply {STYLE_LABELS.get(tag, tag)} to the current paragraph")
            listbox.append(row)
        listbox.connect("row-activated", self._on_style_row)
        scroller.set_child(listbox)
        return scroller

    def _on_style_row(self, _listbox, row) -> None:
        tag = getattr(row, "_style", None)
        if tag:
            self._format_call(lambda: self.editor.apply_paragraph_style(tag))

    def _build_info_page(self) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(4)
        box.set_margin_bottom(16)
        box.set_margin_start(12)
        box.set_margin_end(12)

        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(8)
        grid.set_row_spacing(8)
        self._info_tiles: dict[str, Gtk.Label] = {}
        tiles = [
            ("words", "Words"),
            ("chars", "Characters"),
            ("paragraphs", "Paragraphs"),
            ("sentences", "Sentences"),
            ("pages", "Pages"),
            ("reading", "Reading time"),
        ]
        for index, (key, caption) in enumerate(tiles):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            tile.add_css_class("fw-card")
            tile.add_css_class("fw-stat-tile")
            value = Gtk.Label(label="0", xalign=0)
            value.add_css_class("fw-stat-value")
            label = Gtk.Label(label=caption, xalign=0)
            label.add_css_class("fw-stat-label")
            tile.append(value)
            tile.append(label)
            tile.set_hexpand(True)
            self._info_tiles[key] = value
            grid.attach(tile, index % 2, index // 2, 1, 1)
        box.append(grid)

        # Goal card.
        goal_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        goal_card.add_css_class("fw-card")
        goal_title = Gtk.Label(label="WRITING GOAL", xalign=0)
        goal_title.add_css_class("fw-card-title")
        goal_card.append(goal_title)
        self._goal_label = Gtk.Label(label="No goal set", xalign=0)
        self._goal_label.add_css_class("fw-info-value")
        goal_card.append(self._goal_label)
        self._goal_bar = Gtk.ProgressBar()
        self._goal_bar.add_css_class("fw-progress")
        self._goal_bar.set_fraction(0.0)
        self._goal_bar.set_show_text(False)
        goal_card.append(self._goal_bar)
        self._goal_hint = Gtk.Label(label="", xalign=0, wrap=True)
        self._goal_hint.add_css_class("fw-tiny")
        self._goal_hint.add_css_class("fw-dim")
        goal_card.append(self._goal_hint)
        box.append(goal_card)

        # Properties card.
        props_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        props_card.add_css_class("fw-card")
        props_title = Gtk.Label(label="DOCUMENT", xalign=0)
        props_title.add_css_class("fw-card-title")
        props_title.set_margin_bottom(2)
        props_card.append(props_title)
        self._info_props: dict[str, Gtk.Label] = {}
        for key, title in (
            ("title", "Title"),
            ("author", "Author"),
            ("subject", "Subject"),
            ("category", "Category"),
            ("paper", "Paper"),
            ("created", "Created"),
            ("modified", "Modified"),
            ("file", "File"),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.add_css_class("fw-info-row")
            key_label = Gtk.Label(label=title, xalign=0)
            key_label.add_css_class("fw-info-key")
            key_label.add_css_class("fw-dim")
            key_label.set_valign(Gtk.Align.START)
            row.append(key_label)
            value = Gtk.Label(label="—", xalign=0)
            value.add_css_class("fw-info-value")
            value.set_hexpand(True)
            value.set_ellipsize(Pango.EllipsizeMode.END)
            value.set_max_width_chars(22)
            value.set_valign(Gtk.Align.START)
            row.append(value)
            self._info_props[key] = value
            props_card.append(row)
        box.append(props_card)

        scroller.set_child(box)
        return scroller

    def _update_info(self) -> None:
        if not hasattr(self, "_info_tiles"):
            return
        stats = self._stats
        for key in ("words", "chars", "paragraphs", "sentences", "pages"):
            label = self._info_tiles.get(key)
            if label is not None:
                label.set_label(f"{int(stats.get(key, 0) or 0):,}")
        reading = self._info_tiles.get("reading")
        if reading is not None:
            reading.set_label(f"{int(stats.get('reading_minutes', 0) or 0)} min")

        goal = 0
        try:
            goal = int(self.settings.get("word_goal", 0) or 0)
        except (TypeError, ValueError):
            goal = 0
        words = int(stats.get("words", 0) or 0)
        if goal > 0:
            fraction = min(1.0, words / float(goal))
            self._goal_label.set_label(f"{words:,} / {goal:,} words")
            self._goal_bar.set_fraction(fraction)
            if words >= goal:
                self._goal_hint.set_label("Goal reached — wonderful work!")
            else:
                self._goal_hint.set_label(f"{goal - words:,} words to go ({round(fraction * 100)}%)")
        else:
            self._goal_label.set_label("No goal set")
            self._goal_bar.set_fraction(0.0)
            self._goal_hint.set_label("Set a word goal in Preferences to track progress.")

        doc = self.document
        values: dict[str, str] = {}
        if doc is not None:
            meta = doc.metadata
            values = {
                "title": (meta.get("title") or "").strip() or "Untitled",
                "author": (meta.get("author") or "").strip() or "—",
                "subject": (meta.get("subject") or "").strip() or "—",
                "category": (meta.get("category") or "").strip() or "—",
                "paper": f"{doc.page.get('size', 'A4')} · {str(doc.page.get('orientation', 'portrait')).title()}",
                "created": str(meta.get("created") or "—").replace("T", "  "),
                "modified": str(meta.get("modified") or "—").replace("T", "  "),
                "file": doc.file_label(),
            }
        else:
            values = {key: "—" for key in self._info_props}
        for key, label in self._info_props.items():
            text = values.get(key, "—")
            label.set_label(text)
            label.set_tooltip_text(text)

    # -------------------------------------------------------------- statusbar
    def _build_statusbar(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("fw-statusbar")
        bar.set_valign(Gtk.Align.END)

        self._save_dot = Gtk.Box()
        self._save_dot.add_css_class("fw-ready-dot")
        self._save_dot.set_valign(Gtk.Align.CENTER)
        self._save_dot.set_size_request(8, 8)
        bar.append(self._save_dot)
        self._status_save = Gtk.Label(label="Ready")
        bar.append(self._status_save)
        bar.append(self._status_sep())

        self._status_words = Gtk.Label(label="0 words")
        self._status_chars = Gtk.Label(label="0 characters")
        self._status_pages = Gtk.Label(label="1 page")
        self._status_read = Gtk.Label(label="0 min read")
        self._status_goal = Gtk.Label(label="")
        self._status_goal.add_css_class("fw-status-pill")
        self._status_goal.set_visible(False)
        for widget in (
            self._status_words,
            self._status_chars,
            self._status_pages,
            self._status_read,
        ):
            bar.append(widget)
            bar.append(self._status_sep())
        bar.append(self._status_goal)
        self._status_goal_sep = self._status_sep()
        bar.append(self._status_goal_sep)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self._zoom_out_btn = Gtk.Button.new_from_icon_name("zoom-out-symbolic")
        self._zoom_out_btn.add_css_class("flat")
        self._zoom_out_btn.set_tooltip_text("Zoom out (Ctrl+−)")
        self._zoom_out_btn.connect("clicked", lambda _b: self._act("zoom-out"))
        bar.append(self._zoom_out_btn)

        self._zoom_label = Gtk.Label(label="100%")
        self._zoom_label.set_tooltip_text("Zoom level")
        bar.append(self._zoom_label)

        self._zoom_in_btn = Gtk.Button.new_from_icon_name("zoom-in-symbolic")
        self._zoom_in_btn.add_css_class("flat")
        self._zoom_in_btn.set_tooltip_text("Zoom in (Ctrl++)")
        self._zoom_in_btn.connect("clicked", lambda _b: self._act("zoom-in"))
        bar.append(self._zoom_in_btn)
        bar.append(self._status_sep())

        self.spell_status_btn = Gtk.ToggleButton()
        self.spell_status_btn.add_css_class("flat")
        self.spell_status_btn.set_child(Gtk.Image.new_from_icon_name("tools-check-spelling-symbolic"))
        self.spell_status_btn.set_tooltip_text("Spell checking (F7)")
        self.spell_status_btn.connect("clicked", lambda _b: self._act("spellcheck"))
        bar.append(self.spell_status_btn)

        self.typewriter_status_btn = Gtk.ToggleButton()
        self.typewriter_status_btn.add_css_class("flat")
        self.typewriter_status_btn.set_child(
            Gtk.Image.new_from_icon_name("accessories-text-editor-symbolic")
        )
        self.typewriter_status_btn.set_tooltip_text("Typewriter mode (Ctrl+Shift+T)")
        self.typewriter_status_btn.connect("clicked", lambda _b: self._act("typewriter"))
        bar.append(self.typewriter_status_btn)

        self.focus_status_btn = Gtk.Button.new_from_icon_name("view-dual-symbolic")
        self.focus_status_btn.add_css_class("flat")
        self.focus_status_btn.set_tooltip_text("Focus mode (Ctrl+Shift+F)")
        self.focus_status_btn.connect("clicked", lambda _b: self._act("focus-mode"))
        bar.append(self.focus_status_btn)
        return bar

    @staticmethod
    def _status_sep() -> Gtk.Separator:
        return Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)

    # -------------------------------------------------------------- signals
    def _connect_signals(self) -> None:
        self.editor.connect("state-changed", self._on_state_changed)
        self.editor.connect("stats-changed", self._on_stats_changed)
        self.editor.connect("outline-changed", self._on_outline_changed)
        self.editor.connect("content-changed", self._on_content_changed)
        self.editor.connect("zoom-changed", self._on_zoom_changed)
        self.editor.connect("escape-pressed", self._on_escape_pressed)
        try:
            self.editor.buffer.connect("notify::cursor-position", self._on_cursor_moved)
        except Exception:
            pass
        try:
            Adw.StyleManager.get_default().connect("notify::dark", self._on_system_dark_changed)
        except Exception:
            pass

    def _on_state_changed(self, *_args) -> None:
        state = self.editor.state or self.editor.get_state()
        self._sync_format_bar(state)
        self._sync_status_dirty()

    def _on_stats_changed(self, _editor, stats) -> None:
        self._stats = stats if isinstance(stats, dict) else self._blank_stats()
        self._update_status_stats()
        self._update_info()

    def _on_outline_changed(self, _editor, items) -> None:
        self._rebuild_outline(items or [])

    def _on_content_changed(self, *_args) -> None:
        if self._loading or self.document is None:
            return
        self.document.mark_modified()
        self._sync_doc_chip()
        self._sync_status_dirty()

    def _on_zoom_changed(self, _editor, zoom) -> None:
        self._zoom = float(zoom)
        if hasattr(self, "_zoom_label"):
            self._zoom_label.set_label(f"{round(self._zoom * 100)}%")
        self._apply_page_geometry()

    def _on_escape_pressed(self, *_args) -> None:
        if self.find_bar.get_visible():
            self.find_bar.close()
            return
        if self.split_view.get_collapsed() and self.split_view.get_show_sidebar():
            self.split_view.set_show_sidebar(False)
            return
        if self._focus_mode:
            self.action_focus_mode()

    def _on_cursor_moved(self, *_args) -> None:
        if self._loading or self.document is None:
            return
        if not bool(self.settings.get("typewriter", False)):
            return
        self._schedule_typewriter_scroll()

    def _schedule_typewriter_scroll(self) -> None:
        if self._typewriter_source:
            return
        self._typewriter_source = GLib.timeout_add(35, self._typewriter_scroll)

    def _typewriter_scroll(self) -> bool:
        self._typewriter_source = 0
        if self._loading or self.document is None:
            return False
        if not bool(self.settings.get("typewriter", False)):
            return False
        try:
            mark = self.editor.buffer.get_insert()
            self.editor.scroll_to_mark(mark, 0.0, True, 0.0, 0.42)
        except Exception:
            pass
        return False

    def _on_system_dark_changed(self, *_args) -> None:
        if self.themes.theme.mode == "system":
            self.themes.reapply()
            self._apply_palette()
            self._sync_theme_popover()

    # ------------------------------------------------------- state -> widgets
    def _sync_format_bar(self, state: dict) -> None:
        if not hasattr(self, "style_dropdown"):
            return
        self._syncing_format = True
        try:
            style = state.get("style") or "style-normal"
            style_index = STYLE_MENU.index(style) if style in STYLE_MENU else 0
            if self.style_dropdown.get_selected() != style_index:
                self.style_dropdown.set_selected(style_index)

            family = state.get("family")
            family_index = 0
            for index, (_label, value) in enumerate(FONT_FAMILIES):
                if value == family:
                    family_index = index
                    break
            if self.family_dropdown.get_selected() != family_index:
                self.family_dropdown.set_selected(family_index)

            size = state.get("size")
            try:
                target = float(size) if size else 11.0
            except (TypeError, ValueError):
                target = 11.0
            target = max(4.0, min(200.0, round(target)))
            if abs(self.size_spin.get_value() - target) > 0.01:
                self.size_spin.set_value(target)

            toggles = state.get("toggles") or {}
            mixed = state.get("mixed") or {}
            for name, button in self._toggle_buttons.items():
                active = bool(toggles.get(name))
                if button.get_active() != active:
                    button.set_active(active)
                if mixed.get(name):
                    button.add_css_class("fw-mixed")
                else:
                    button.remove_css_class("fw-mixed")

            align = state.get("align") or "align-left"
            for tag, button in self._align_buttons.items():
                if tag == align:
                    if not button.get_active():
                        button.set_active(True)
                elif button.get_active():
                    # A radio group needs one active member; never leave all off.
                    pass

            current_list = state.get("list")
            list_kind = current_list[0] if current_list else None
            for kind, button in self._list_buttons.items():
                active = kind == list_kind
                if button.get_active() != active:
                    button.set_active(active)

            self.undo_btn.set_sensitive(bool(state.get("can_undo", False)))
            self.redo_btn.set_sensitive(bool(state.get("can_redo", False)))

            palette = self.themes.palette()
            fg_color = state.get("fg") or palette.get("ink", "#1d1d1f")
            if fg_color != self._shown_fg:
                self._shown_fg = fg_color
                self.text_color_btn.set_color(fg_color)
            bg_color = state.get("bg") or ""
            if bg_color != self._shown_bg:
                self._shown_bg = bg_color
                self.highlight_color_btn.set_color(bg_color or None)
        finally:
            self._syncing_format = False

    def _update_status_stats(self) -> None:
        if not hasattr(self, "_status_words"):
            return
        stats = self._stats
        words = int(stats.get("words", 0) or 0)
        chars = int(stats.get("chars", 0) or 0)
        pages = int(stats.get("pages", 1) or 1)
        reading = int(stats.get("reading_minutes", 0) or 0)
        self._status_words.set_label(f"{words:,} word{'s' if words != 1 else ''}")
        self._status_chars.set_label(f"{chars:,} character{'s' if chars != 1 else ''}")
        self._status_pages.set_label(f"{pages} page{'s' if pages != 1 else ''}")
        self._status_read.set_label(f"{reading} min read")
        try:
            goal = int(self.settings.get("word_goal", 0) or 0)
        except (TypeError, ValueError):
            goal = 0
        if goal > 0:
            pct = min(100, round(100 * words / goal))
            self._status_goal.set_label(f"Goal {pct}%")
            self._status_goal.set_visible(True)
        else:
            self._status_goal.set_visible(False)

    def _sync_status_dirty(self) -> None:
        if not hasattr(self, "_status_save") or self.document is None:
            return
        modified = bool(self.editor.buffer.get_modified())
        if modified:
            text = "Unsaved changes"
            self._status_save.set_label(text)
            self._status_save.remove_css_class("fw-status-good")
            self._status_save.add_css_class("fw-status-modified")
            self._save_dot.remove_css_class("fw-ready-dot")
            self._save_dot.add_css_class("fw-dirty-dot")
        else:
            text = "Saved" if self.document.path else "New document"
            self._status_save.set_label(text)
            self._status_save.remove_css_class("fw-status-modified")
            self._status_save.add_css_class("fw-status-good")
            self._save_dot.remove_css_class("fw-dirty-dot")
            self._save_dot.add_css_class("fw-ready-dot")
        self._sync_doc_chip()

    def _sync_doc_chip(self) -> None:
        if not hasattr(self, "doc_chip"):
            return
        if self.document is None:
            self.doc_chip.set_visible(False)
            self.set_title(__app_name__)
            return
        modified = bool(self.editor.buffer.get_modified())
        title = self.document.display_title()
        self.doc_chip.set_label(title)
        self.doc_chip.set_tooltip_text(self.document.file_label())
        self.doc_chip.set_visible(True)
        if modified:
            self.doc_chip.add_css_class("fw-doc-modified")
        else:
            self.doc_chip.remove_css_class("fw-doc-modified")
        self.set_title(f"{title}{' •' if modified else ''} — {__app_name__}")

    # ---------------------------------------------------- theme & appearance
    def _apply_palette(self) -> None:
        palette = self.themes.palette()
        self.editor.apply_palette(palette)
        dark = bool(getattr(self.themes, "_dark", False))
        if hasattr(self, "paper"):
            if dark:
                self.paper.add_css_class("fw-dark-theme")
            else:
                self.paper.remove_css_class("fw-dark-theme")
        self._shown_fg = ""
        self._shown_bg = ""
        if self.document is not None:
            state = self.editor.state or self.editor.get_state()
            self._sync_format_bar(state)
            self._sync_doc_chip()

    def set_theme(self, key: str) -> None:
        self.themes.set_theme(key)
        self._apply_palette()
        self._sync_theme_popover()

    def set_accent(self, accent: str | None) -> None:
        self.themes.set_accent(accent)
        self._apply_palette()
        self._sync_theme_popover()

    def _sync_theme_popover(self) -> None:
        if hasattr(self, "theme_popover"):
            self.theme_popover.sync()

    def show_preferences(self) -> PreferencesDialog:
        dialog = PreferencesDialog(self)
        self._prefs_dialog = dialog
        dialog.present(self)
        return dialog

    # ---------------------------------------------------------- preferences
    def _apply_prefs_to_ui(self) -> None:
        self.editor.smart_quotes = bool(self.settings.get("smart_quotes", False))
        self.editor.set_editor_font(str(self.settings.get("editor_font", "serif")))
        self._apply_palette()
        if bool(self.settings.get("spellcheck", False)):
            if not self.editor.set_spellcheck(True):
                self.settings.set("spellcheck", False)
        self._sync_pref_buttons()
        self._sync_zoom_ui()

    def _sync_pref_buttons(self) -> None:
        if hasattr(self, "spell_status_btn"):
            self.spell_status_btn.set_active(bool(self.settings.get("spellcheck", False)))
        if hasattr(self, "typewriter_status_btn"):
            self.typewriter_status_btn.set_active(bool(self.settings.get("typewriter", False)))

    def _sync_zoom_ui(self) -> None:
        if hasattr(self, "_zoom_label"):
            self._zoom_label.set_label(f"{round(self._zoom * 100)}%")

    def sidebar_visible(self) -> bool:
        return bool(self._sidebar_pref)

    def set_sidebar_visible(self, visible: bool, focus: bool = True) -> None:
        visible = bool(visible)
        self._sidebar_pref = visible
        self.settings.set("sidebar", visible)
        self._apply_chrome()
        if focus and visible and self.document is not None:
            self._focus_editor()

    def _on_sidebar_toggled(self, button) -> None:
        if self._syncing_sidebar:
            return
        self.set_sidebar_visible(bool(button.get_active()), focus=True)

    def set_spellcheck(self, enabled: bool) -> bool:
        enabled = bool(enabled)
        ok = self.editor.set_spellcheck(enabled)
        if ok:
            self.settings.set("spellcheck", enabled)
            self._toast("Spell checking on" if enabled else "Spell checking off", 2)
        else:
            self.settings.set("spellcheck", False)
            if enabled:
                self._toast(
                    "Spell checking needs python3-enchant or gir1.2-enchant installed", 5
                )
        self._sync_pref_buttons()
        return ok

    def apply_pref(self, key: str, value, from_dialog: bool = False) -> None:
        if key == "sidebar":
            self.set_sidebar_visible(bool(value), focus=False)
            return
        self.settings.set(key, value)
        if key == "status_bar":
            self._apply_chrome()
        elif key == "smart_quotes":
            self.editor.smart_quotes = bool(value)
        elif key == "typewriter":
            self._sync_pref_buttons()
            if bool(value) and self.document is not None:
                self._schedule_typewriter_scroll()
            if not from_dialog:
                self._toast("Typewriter mode on" if value else "Typewriter mode off", 2)
        elif key == "word_goal":
            self._update_info()
            self._update_status_stats()
            if not from_dialog:
                self._toast(
                    f"Word goal set to {int(value):,} words" if value else "Word goal cleared", 2
                )
        elif key == "spellcheck":
            self.set_spellcheck(bool(value))
        elif key in ("autosave", "autosave_seconds"):
            self._schedule_autosave()
            if key == "autosave" and not from_dialog:
                self._toast("Autosave recovery on" if value else "Autosave recovery off", 2)
        elif key == "show_welcome":
            if not value and self._settings_side_note is not None:
                pass
        elif key in ("ai_auto_write", "ai_include_context"):
            if hasattr(self, "ai_panel"):
                self.ai_panel.refresh_config()
        self._apply_chrome()

    _settings_side_note = None

    # --------------------------------------------------------------- chrome
    def _apply_chrome(self) -> None:
        if not hasattr(self, "toolbar_view"):
            return
        has_doc = self.document is not None
        focus = bool(self._focus_mode and has_doc)
        self.header.set_visible(not focus)
        self.formatbar.set_visible(has_doc and not focus)
        self.exit_focus_btn.set_visible(focus)

        show_sidebar = has_doc and not focus and bool(self._sidebar_pref)
        # Adw.OverlaySplitView mis-allocates its panes if the sidebar is shown
        # before the widget has been mapped (e.g. when a file is opened from
        # the command line). Defer the change until the first frame.
        if self.split_view.get_mapped() or self.split_view.get_width() > 0:
            try:
                self.split_view.set_show_sidebar(show_sidebar)
            except Exception:
                pass
            self._sidebar_deferred = False
        else:
            self._sidebar_deferred = True
            GLib.idle_add(self._apply_deferred_sidebar)
        self._syncing_sidebar = True
        try:
            self.sidebar_btn.set_active(bool(self._sidebar_pref))
        finally:
            self._syncing_sidebar = False
        self.sidebar_btn.set_visible(has_doc and not focus)
        self.save_btn.set_visible(has_doc)
        self.doc_chip.set_visible(has_doc)

        show_status = has_doc and not focus and bool(self.settings.get("status_bar", True))
        self.statusbar.set_visible(show_status)
        self.export_btn.set_sensitive(has_doc)
        self.save_btn.set_sensitive(has_doc)

        if not has_doc:
            self.stack.set_visible_child_name("welcome")
        else:
            self.stack.set_visible_child_name("editor")
        if focus:
            self.add_css_class("fw-focus-mode")
        else:
            self.remove_css_class("fw-focus-mode")
        if (not has_doc or focus) and self.find_bar.get_visible():
            self.find_bar.close()
        self._sync_pref_buttons()

    def _apply_deferred_sidebar(self) -> bool:
        if not getattr(self, "_sidebar_deferred", False):
            return False
        if not self.split_view.get_mapped() and self.split_view.get_width() <= 0:
            GLib.timeout_add(40, self._apply_deferred_sidebar)
            return False
        self._sidebar_deferred = False
        has_doc = self.document is not None
        focus = bool(self._focus_mode and has_doc)
        show_sidebar = has_doc and not focus and bool(self._sidebar_pref)
        try:
            self.split_view.set_show_sidebar(show_sidebar)
        except Exception:
            pass
        return False

    def _show_welcome_page(self) -> None:
        if hasattr(self, "ai_panel"):
            self.ai_panel.cancel_stream()
        self.document = None
        self.editor.document = None
        self._focus_mode = False
        self._loading = True
        try:
            self.editor.load_runs([])
        finally:
            self._loading = False
        self.editor.buffer.set_modified(False)
        self._stats = self._blank_stats()
        self._outline = []
        self._rebuild_outline([])
        self._update_status_stats()
        self._update_info()
        self._update_recents()
        self._remove_recovery()
        self._schedule_autosave()
        self._apply_chrome()
        self.set_title(__app_name__)

    # ------------------------------------------------------------- geometry
    def _apply_page_geometry(self) -> None:
        if not hasattr(self, "paper"):
            return
        zoom = max(0.4, min(3.0, float(self._zoom)))
        doc = self.document
        if doc is not None:
            page_w, page_h = doc.page_dimensions_px(zoom)
            margins = doc.margins_px(zoom)
        else:
            page_w, page_h = 595.28 * 4.0 / 3.0, 841.89 * 4.0 / 3.0
            margins = {"top": 96.0, "bottom": 96.0, "left": 96.0, "right": 96.0}

        if self._focus_mode and doc is not None:
            win_w = self.get_width() or int(self.settings.get("window_width", 1280) or 1280)
            focus_w = max(680.0, min(1040.0, float(win_w) - 80.0))
            focus_margins = {
                "top": max(24.0 * zoom, 24.0),
                "bottom": max(96.0 * zoom, 96.0),
                "left": 92.0 * zoom,
                "right": 92.0 * zoom,
            }
            self.pad.set_halign(Gtk.Align.CENTER)
            self.pad.set_hexpand(False)
            self.paper.set_hexpand(False)
            self.paper.add_css_class("fw-flat")
            self.paper.set_size_request(round(focus_w), -1)
            self.editor.set_size_request(round(focus_w), -1)
            self.editor.set_page_metrics(focus_w, 0.0, focus_margins)
        else:
            page_w = max(page_w, 320.0)
            self.pad.set_halign(Gtk.Align.CENTER)
            self.pad.set_hexpand(False)
            self.paper.set_hexpand(False)
            self.paper.remove_css_class("fw-flat")
            self.paper.set_size_request(round(page_w), round(page_h))
            self.editor.set_size_request(round(page_w), -1)
            self.editor.set_page_metrics(page_w, page_h, margins)
        self.paper.queue_resize()

    # ============================================================ file helpers
    def _dialog_folder(self) -> Path | None:
        raw = self.settings.get("last_folder") or ""
        try:
            folder = Path(str(raw)).expanduser()
            if folder.is_dir():
                return folder
        except Exception:
            pass
        home = Path.home()
        return home if home.is_dir() else None

    def _set_last_folder(self, path: str | Path) -> None:
        try:
            folder = Path(path).expanduser()
            folder = folder if folder.is_dir() else folder.parent
            if folder.is_dir():
                self.settings.set("last_folder", str(folder))
        except Exception:
            pass

    @staticmethod
    def _make_filters(specs: list[tuple[str, list[str]]]) -> Gio.ListStore:
        store = Gio.ListStore.new(Gtk.FileFilter)
        for name, patterns in specs:
            file_filter = Gtk.FileFilter()
            file_filter.set_name(name)
            for pattern in patterns:
                file_filter.add_pattern(pattern)
            store.append(file_filter)
        return store

    def _take_pending_after_save(self):
        callback = getattr(self, "_pending_after_save", None)
        self._pending_after_save = None
        return callback

    def _run_pending_after_save(self) -> None:
        callback = self._take_pending_after_save()
        if callback is None:
            return

        def invoke():
            try:
                callback()
            except Exception as exc:
                self._error_alert("Something went wrong", str(exc))
            return False

        GLib.idle_add(invoke)

    def _confirm_unsaved(self, heading: str, on_proceed) -> None:
        """Ask about unsaved changes, then run on_proceed (possibly after saving)."""
        doc = self.document
        if doc is None or not self.editor.buffer.get_modified():
            on_proceed()
            return
        if not bool(self.settings.get("confirm_close", True)):
            self._remove_recovery()
            on_proceed()
            return
        alert = Adw.AlertDialog()
        alert.set_heading(heading)
        alert.set_body(
            f"“{doc.display_title()}” has unsaved changes. "
            "Save them before continuing?"
        )
        alert.add_response("cancel", "Cancel")
        alert.add_response("discard", "Discard Changes")
        alert.add_response("save", "Save")
        alert.set_close_response("cancel")
        alert.set_default_response("save")
        try:
            alert.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
            alert.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        except Exception:
            pass

        def finished(dialog, result):
            try:
                response = dialog.choose_finish(result)
            except Exception:
                return
            if response == "discard":
                self._remove_recovery()
                on_proceed()
            elif response == "save":
                self._pending_after_save = on_proceed
                self.action_save()

        alert.choose(self, None, finished)

    # ------------------------------------------------------------ new / load
    def action_new(self) -> None:
        self._confirm_unsaved("Create a new document?", lambda: self._create_new_document(None))

    def new_document_with_template(self, key: str) -> None:
        self._confirm_unsaved(
            "Start from a template?", lambda: self._create_new_document(key)
        )

    def _create_new_document(self, template_key: str | None) -> None:
        document = new_document(None)
        runs: list[dict] = []
        tables: dict = {}
        dirty = False
        if template_key and template_key != "blank":
            template = template_by_key(template_key)
            html = template.get("html") or ""
            if html.strip():
                result = import_html(html)
                runs = result.get("runs") or []
                tables = result.get("tables") or {}
                document.metadata["title"] = template.get("name", "")
                document.metadata["category"] = "Template"
                dirty = True
        self._load_document(document, runs, tables, dirty=dirty)

    def _load_document(
        self,
        document: Document,
        runs: list[dict],
        tables: dict | None,
        *,
        dirty: bool = False,
        add_recent: str | None = None,
    ) -> None:
        if hasattr(self, "ai_panel"):
            self.ai_panel.cancel_stream()
        self._loading = True
        try:
            self._focus_mode = False
            self.editor._image_widgets.clear()
            if tables:
                document.tables.update(tables)
            self.document = document
            self.editor.document = document
            self.editor.load_runs(runs)
            self.editor.buffer.set_modified(bool(dirty))
            if dirty:
                document.mark_modified()
        finally:
            self._loading = False
        if add_recent:
            self.settings.add_recent(add_recent)
        self._zoom = float(self.editor.get_zoom())
        self._apply_page_geometry()
        self._apply_chrome()
        self._sync_zoom_ui()
        self._stats = self.editor.compute_stats()
        self._update_status_stats()
        self._update_info()
        self._rebuild_outline(self.editor.build_outline())
        self._sync_format_bar(self.editor.get_state())
        self._sync_status_dirty()
        self._update_recents()
        self._remove_recovery()
        self._schedule_autosave()
        self._shown_fg = ""
        self._shown_bg = ""

        def finish_focus(attempt: int = 0):
            # If the document is loaded before the window is mapped (startup
            # without the welcome screen, or a file opened from the CLI) the
            # scroller has no allocation yet, so wait for the first layout
            # before pinning the view to the top.
            try:
                adj = self.editor_scroller.get_vadjustment()
                ready = self.editor_scroller.get_mapped() and adj.get_upper() > 0
                if not ready and attempt < 60:
                    GLib.timeout_add(35, finish_focus, attempt + 1)
                    return False
                adj.set_value(0.0)
                self.editor.grab_focus()
                GLib.timeout_add(70, self._confirm_editor_top)
            except Exception:
                pass
            return False

        GLib.idle_add(finish_focus)

    def _confirm_editor_top(self) -> bool:
        try:
            if self.document is None:
                return False
            buf = self.editor.buffer
            at_start = buf.get_iter_at_mark(buf.get_insert()).get_offset() == 0
            if at_start and not buf.get_modified():
                self.editor_scroller.get_vadjustment().set_value(0.0)
        except Exception:
            pass
        return False

    # --------------------------------------------------------------- open
    def action_open(self) -> None:
        self._confirm_unsaved("Open another document?", self._open_file_dialog)

    def _open_file_dialog(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Open a document")
        dialog.set_modal(True)
        filters = self._make_filters(OPEN_FILTERS)
        try:
            dialog.set_filters(filters)
            dialog.set_default_filter(filters.get_item(1))
        except Exception:
            pass
        folder = self._dialog_folder()
        if folder is not None:
            try:
                dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))
            except Exception:
                pass
        dialog.open(self, None, self._on_open_finished)

    def _on_open_finished(self, dialog, result) -> None:
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        except Exception:
            return
        if gfile is None:
            return
        path = gfile.get_path()
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> bool:
        source = Path(path).expanduser()
        try:
            document, runs, tables = import_document(source)
        except (ConversionError, ValueError, OSError, json.JSONDecodeError) as exc:
            self._error_alert("Could not open document", f"{source.name}\n\n{exc}")
            return False
        except Exception as exc:
            self._error_alert("Could not open document", f"{source.name}\n\n{exc}")
            return False
        is_native = source.suffix.lower() == ".fanword"
        if not is_native:
            document.path = None
            document.metadata["title"] = document.metadata.get("title") or source.stem
        self._set_last_folder(source)
        self._load_document(
            document,
            runs,
            tables,
            dirty=not is_native,
            add_recent=str(source.resolve()) if is_native else None,
        )
        resolved = str(source.resolve()) if is_native else source.name
        self._toast(
            f"Opened {resolved}" if is_native else f"Imported {source.name} — save as .fanword"
        )
        return True

    # --------------------------------------------------------------- save
    def action_save(self) -> None:
        if not self._require_doc():
            return
        doc = self.document
        if doc is not None and doc.path:
            self._save_to_path(doc.path)
        else:
            self.action_save_as()

    def action_save_as(self) -> None:
        if not self._require_doc():
            return
        doc = self.document
        dialog = Gtk.FileDialog()
        dialog.set_title("Save document as")
        dialog.set_modal(True)
        filters = self._make_filters([("FanWord documents", ["*.fanword"]), ("All files", ["*"])])
        try:
            dialog.set_filters(filters)
            dialog.set_default_filter(filters.get_item(0))
        except Exception:
            pass
        default_name = safe_filename(doc.display_title(), "Untitled") + ".fanword"
        try:
            dialog.set_initial_name(default_name)
        except Exception:
            pass
        folder = self._dialog_folder()
        if folder is not None:
            try:
                dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))
            except Exception:
                pass

        def finished(dlg, result):
            try:
                gfile = dlg.save_finish(result)
            except GLib.Error:
                self._pending_after_save = None
                return
            except Exception:
                self._pending_after_save = None
                return
            if gfile is None:
                self._pending_after_save = None
                return
            path = gfile.get_path()
            if not path:
                self._pending_after_save = None
                return
            if Path(path).suffix.lower() != ".fanword":
                path = path + ".fanword"
            self._save_to_path(path)

        dialog.save(self, None, finished)

    def _save_to_path(self, path: str | Path) -> bool:
        doc = self.document
        if doc is None:
            return False
        target = Path(path).expanduser()
        try:
            save_native(
                target,
                doc,
                self.editor.buffer,
                self.editor.anchor_pixbuf,
                self.editor.anchor_image_size,
            )
        except Exception as exc:
            self._pending_after_save = None
            self._error_alert("Could not save document", f"{target}\n\n{exc}")
            return False
        doc.path = str(target)
        doc.metadata["modified"] = now_iso()
        self.editor.buffer.set_modified(False)
        self._set_last_folder(target)
        self.settings.add_recent(target)
        self._remove_recovery()
        self._sync_status_dirty()
        self._update_info()
        self._update_recents()
        self._toast(f"Saved {target.name}", 2)
        self._run_pending_after_save()
        return True

    # --------------------------------------------------------- close / quit
    def _save_window_state(self) -> None:
        try:
            maximized = bool(self.is_maximized())
            width = int(self.get_width() or 0)
            height = int(self.get_height() or 0)
            self.settings.set("window_maximized", maximized, save=False)
            if not maximized and width >= 600 and height >= 400:
                self.settings.set("window_width", width, save=False)
                self.settings.set("window_height", height, save=False)
            self.settings.save()
        except Exception:
            pass

    def _force_close(self) -> None:
        self._allow_close = True
        self._remove_recovery()
        self._save_window_state()
        self.close()

    def _close_document(self) -> None:
        self._remove_recovery()
        self._focus_mode = False
        self._show_welcome_page()

    def action_close(self) -> None:
        if self.document is None:
            self.close()
            return
        title = self.document.display_title()
        self._confirm_unsaved(f"Close “{title}”?", self._close_document)

    def action_quit(self) -> None:
        self.close()

    def _on_close_request(self, *_args) -> bool:
        if self._allow_close:
            self._remove_recovery()
            self._save_window_state()
            return False
        doc = self.document
        if (
            doc is None
            or not self.editor.buffer.get_modified()
            or not bool(self.settings.get("confirm_close", True))
        ):
            self._remove_recovery()
            self._save_window_state()
            return False
        alert = Adw.AlertDialog()
        alert.set_heading("Save changes before closing?")
        alert.set_body(
            f"“{doc.display_title()}” has unsaved changes. "
            "If you close now, they will be lost."
        )
        alert.add_response("cancel", "Cancel")
        alert.add_response("discard", "Close Without Saving")
        alert.add_response("save", "Save & Close")
        alert.set_close_response("cancel")
        alert.set_default_response("save")
        try:
            alert.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
            alert.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        except Exception:
            pass

        def finished(dialog, result):
            try:
                response = dialog.choose_finish(result)
            except Exception:
                return
            if response == "discard":
                self._force_close()
            elif response == "save":
                self._pending_after_save = self._force_close
                self.action_save()

        alert.choose(self, None, finished)
        return True

    # ------------------------------------------------------------ autosave
    def _remove_recovery(self) -> None:
        try:
            if self._recovery_path.exists():
                self._recovery_path.unlink()
        except OSError:
            pass

    def _schedule_autosave(self) -> None:
        if self._autosave_source:
            try:
                GLib.source_remove(self._autosave_source)
            except Exception:
                pass
            self._autosave_source = 0
        if not bool(self.settings.get("autosave", True)):
            return
        try:
            seconds = int(self.settings.get("autosave_seconds", 30) or 30)
        except (TypeError, ValueError):
            seconds = 30
        seconds = max(5, min(600, seconds))
        self._autosave_source = GLib.timeout_add_seconds(seconds, self._autosave_tick)

    def _autosave_tick(self) -> bool:
        self._autosave_source = 0
        if bool(self.settings.get("autosave", True)):
            doc = self.document
            if doc is not None and self.editor.buffer.get_modified():
                self._write_recovery()
            elif doc is None:
                self._remove_recovery()
            self._schedule_autosave()
        return False

    def _write_recovery(self) -> bool:
        doc = self.document
        if doc is None:
            return False
        try:
            payload = build_native(
                doc,
                self.editor.buffer,
                self.editor.anchor_pixbuf,
                self.editor.anchor_image_size,
            )
            payload["recovery"] = {
                "session": self._session_id,
                "path": doc.path,
                "title": doc.display_title(),
                "saved": now_iso(),
            }
            self._recovery_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(
                prefix=".recovery-", suffix=".tmp", dir=str(self._recovery_path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle, ensure_ascii=False)
                os.replace(tmp, self._recovery_path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return True
        except Exception:
            return False

    def offer_recovery(self, recovery_path: Path, data: dict) -> None:
        """Prompt the user to restore an autosaved draft from a previous session."""
        if self.document is not None:
            return
        info = data.get("recovery") if isinstance(data.get("recovery"), dict) else {}
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        title = info.get("title") or meta.get("title") or "Untitled"
        original = info.get("path")
        saved = str(info.get("saved") or "").replace("T", " ")
        body = f"FanWord found an unsaved draft of “{title}”"
        if original:
            body += f"\nOriginal file: {original}"
        if saved:
            body += f"\nAutosaved: {saved}"
        body += "\n\nWould you like to restore it?"
        alert = Adw.AlertDialog()
        alert.set_heading("Restore unsaved work?")
        alert.set_body(body)
        alert.add_response("discard", "Discard Draft")
        alert.add_response("restore", "Restore")
        alert.set_close_response("discard")
        alert.set_default_response("restore")
        try:
            alert.set_response_appearance("restore", Adw.ResponseAppearance.SUGGESTED)
            alert.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        except Exception:
            pass

        def finished(dialog, result):
            try:
                response = dialog.choose_finish(result)
            except Exception:
                response = "discard"
            try:
                recovery_path.unlink()
            except OSError:
                pass
            if response == "restore":
                self._restore_recovery(data, info)

        alert.choose(self, None, finished)

    def _restore_recovery(self, data: dict, info: dict) -> None:
        try:
            document = new_document(None)
            apply_loaded_metadata(document, data)
            original = info.get("path")
            if original:
                try:
                    if Path(str(original)).suffix.lower() == ".fanword":
                        document.path = str(original)
                except Exception:
                    pass
            runs = data.get("runs") if isinstance(data.get("runs"), list) else []
            tables = data.get("tables") if isinstance(data.get("tables"), dict) else {}
            self._load_document(
                document,
                runs,
                tables,
                dirty=True,
                add_recent=document.path if document.path else None,
            )
            self._toast("Recovered your unsaved draft")
            GLib.timeout_add(1500, self._recovery_after_restore)
        except Exception as exc:
            self._error_alert("Could not restore draft", str(exc))

    def _recovery_after_restore(self) -> bool:
        doc = self.document
        if doc is not None and self.editor.buffer.get_modified():
            self._write_recovery()
        return False

    # ================================================================ exports
    @staticmethod
    def _format_info(fmt: str) -> tuple[str, str, str, str]:
        for key, title, glyph, pattern, _always in EXPORT_FORMATS:
            if key == fmt:
                return title, glyph, pattern, pattern.lstrip("*")
        return "Document", "DOC", "*.fanword", ".fanword"

    def _export_with_dialog(self, fmt: str) -> None:
        if not self._require_doc():
            return
        doc = self.document
        title, _glyph, pattern, ext = self._format_info(fmt)
        dialog = Gtk.FileDialog()
        dialog.set_title(f"Export as {title}")
        dialog.set_modal(True)
        filters = self._make_filters([(title, [pattern]), ("All files", ["*"])])
        try:
            dialog.set_filters(filters)
            dialog.set_default_filter(filters.get_item(0))
            dialog.set_initial_name(safe_filename(doc.display_title(), "Untitled") + ext)
        except Exception:
            pass
        folder = self._dialog_folder()
        if folder is not None:
            try:
                dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))
            except Exception:
                pass

        def finished(dlg, result):
            try:
                gfile = dlg.save_finish(result)
            except GLib.Error:
                return
            except Exception:
                return
            if gfile is None:
                return
            path = gfile.get_path()
            if not path:
                return
            if Path(path).suffix.lower() != ext:
                path = path + ext
            self._export_to_path(fmt, path)

        dialog.save(self, None, finished)

    def _export_to_path(self, fmt: str, path: str | Path) -> bool:
        doc = self.document
        if doc is None:
            return False
        target = Path(path).expanduser()
        try:
            if fmt == "pdf":
                pages = export_pdf(
                    target,
                    self.editor.buffer,
                    doc,
                    anchor_resolver=self.editor.anchor_pixbuf,
                    palette=self.themes.palette(),
                    size_resolver=self.editor.anchor_image_size,
                )
                self._toast(f"Exported PDF · {pages} page{'s' if pages != 1 else ''}")
            elif fmt == "html":
                export_html(
                    target,
                    self.editor.buffer,
                    doc,
                    anchor_resolver=self.editor.anchor_pixbuf,
                    size_resolver=self.editor.anchor_image_size,
                )
                self._toast(f"Exported {target.name}")
            elif fmt == "markdown":
                export_markdown(
                    target,
                    self.editor.buffer,
                    doc,
                    anchor_resolver=self.editor.anchor_pixbuf,
                    size_resolver=self.editor.anchor_image_size,
                )
                self._toast(f"Exported {target.name}")
            elif fmt == "txt":
                export_plain_text(target, self.editor.buffer, doc)
                self._toast(f"Exported {target.name}")
            elif fmt in ("docx", "odt", "rtf", "epub"):
                export_office(
                    target,
                    self.editor.buffer,
                    doc,
                    self.editor.anchor_pixbuf,
                    fmt,
                    self.editor.anchor_image_size,
                )
                self._toast(f"Exported {target.name}")
            else:
                raise ConversionError(f"Unknown export format: {fmt}")
        except Exception as exc:
            self._error_alert("Export failed", f"{target.name}\n\n{exc}")
            return False
        self._set_last_folder(target)
        return True

    def action_export_pdf(self) -> None:
        self._export_with_dialog("pdf")

    def action_export_html(self) -> None:
        self._export_with_dialog("html")

    def action_export_markdown(self) -> None:
        self._export_with_dialog("markdown")

    def action_export_docx(self) -> None:
        self._export_with_dialog("docx")

    def action_export_odt(self) -> None:
        self._export_with_dialog("odt")

    def action_export_rtf(self) -> None:
        self._export_with_dialog("rtf")

    def action_export_epub(self) -> None:
        self._export_with_dialog("epub")

    def action_export_txt(self) -> None:
        self._export_with_dialog("txt")

    def action_print(self) -> None:
        if not self._require_doc():
            return
        doc = self.document
        target = cache_dir() / "print-preview.pdf"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            export_pdf(
                target,
                self.editor.buffer,
                doc,
                anchor_resolver=self.editor.anchor_pixbuf,
                palette=self.themes.palette(),
                size_resolver=self.editor.anchor_image_size,
            )
        except Exception as exc:
            self._error_alert("Print preview failed", str(exc))
            return
        uri = target.as_uri()
        self._toast("Opening print preview PDF…", 3)
        try:
            launcher = Gtk.UriLauncher.new(uri)
            launcher.launch(self, None, self._on_print_launched)
        except Exception:
            try:
                Gio.AppInfo.launch_default_for_uri(uri, None)
            except Exception as exc:
                self._error_alert(
                    "No PDF viewer found",
                    f"The print preview was created at:\n{target}\n\n{exc}",
                )

    def _on_print_launched(self, launcher, result) -> None:
        try:
            launcher.launch_finish(result)
        except Exception as exc:
            target = cache_dir() / "print-preview.pdf"
            self._error_alert(
                "No PDF viewer found",
                f"The print preview was created at:\n{target}\n\n{exc}",
            )

    # ============================================================ edit actions
    def action_undo(self) -> None:
        if self._require_doc():
            self.editor.undo()

    def action_redo(self) -> None:
        if self._require_doc():
            self.editor.redo()

    def action_cut(self) -> None:
        if self._require_doc():
            self.editor.cut_selection()

    def action_copy(self) -> None:
        if self._require_doc():
            self.editor.copy_selection()

    def action_paste(self) -> None:
        if self._require_doc():
            self.editor.paste_clipboard()

    def action_paste_plain(self) -> None:
        if not self._require_doc():
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        clipboard = display.get_clipboard()

        def done(clip, result):
            try:
                text = clip.read_text_finish(result)
            except Exception:
                return
            if text:
                self.editor.insert_plain_text(text)

        try:
            clipboard.read_text_async(None, done)
        except Exception as exc:
            self._toast(f"Clipboard unavailable: {exc}")

    def action_select_all(self) -> None:
        if self._require_doc():
            self.editor.select_all()

    def action_find(self) -> None:
        if self._require_doc():
            self.find_bar.open(False)

    def action_find_next(self) -> None:
        if not self._require_doc():
            return
        if not self.find_bar.get_visible():
            self.find_bar.open(False)
        else:
            self.editor.find_next()

    def action_find_previous(self) -> None:
        if not self._require_doc():
            return
        if not self.find_bar.get_visible():
            self.find_bar.open(False)
        else:
            self.editor.find_previous()

    def action_replace(self) -> None:
        if self._require_doc():
            self.find_bar.open(True)

    def _on_find_closed(self) -> None:
        self._focus_editor()

    def action_clear_formatting(self) -> None:
        self._format_call(lambda: self.editor.clear_formatting())

    # ========================================================== format actions
    def action_bold(self) -> None:
        self._format_call(self.editor.toggle_bold)

    def action_italic(self) -> None:
        self._format_call(self.editor.toggle_italic)

    def action_underline(self) -> None:
        self._format_call(self.editor.toggle_underline)

    def action_strikethrough(self) -> None:
        self._format_call(self.editor.toggle_strikethrough)

    def action_superscript(self) -> None:
        self._format_call(self.editor.toggle_superscript)

    def action_subscript(self) -> None:
        self._format_call(self.editor.toggle_subscript)

    def action_smallcaps(self) -> None:
        self._format_call(self.editor.toggle_smallcaps)

    def action_code(self) -> None:
        self._format_call(self.editor.toggle_code)

    def action_font_increase(self) -> None:
        self._format_call(lambda: self.editor.change_font_size(1.0))

    def action_font_decrease(self) -> None:
        self._format_call(lambda: self.editor.change_font_size(-1.0))

    def _apply_style(self, tag: str) -> None:
        self._format_call(lambda: self.editor.apply_paragraph_style(tag))

    def action_style_normal(self) -> None:
        self._apply_style("style-normal")

    def action_style_title(self) -> None:
        self._apply_style("style-title")

    def action_style_subtitle(self) -> None:
        self._apply_style("style-subtitle")

    def action_heading_1(self) -> None:
        self._apply_style("style-h1")

    def action_heading_2(self) -> None:
        self._apply_style("style-h2")

    def action_heading_3(self) -> None:
        self._apply_style("style-h3")

    def action_heading_4(self) -> None:
        self._apply_style("style-h4")

    def action_heading_5(self) -> None:
        self._apply_style("style-h5")

    def action_heading_6(self) -> None:
        self._apply_style("style-h6")

    def action_quote(self) -> None:
        self._apply_style("style-quote")

    def action_codeblock(self) -> None:
        self._apply_style("style-codeblock")

    def action_caption(self) -> None:
        self._apply_style("style-caption")

    # --------------------------------------------------------- paragraph
    def action_align_left(self) -> None:
        self._format_call(lambda: self.editor.apply_alignment("align-left"))

    def action_align_center(self) -> None:
        self._format_call(lambda: self.editor.apply_alignment("align-center"))

    def action_align_right(self) -> None:
        self._format_call(lambda: self.editor.apply_alignment("align-right"))

    def action_align_justify(self) -> None:
        self._format_call(lambda: self.editor.apply_alignment("align-justify"))

    def action_bullet_list(self) -> None:
        self._format_call(lambda: self.editor.toggle_list("bullet"))

    def action_numbered_list(self) -> None:
        self._format_call(lambda: self.editor.toggle_list("number"))

    def action_indent_more(self) -> None:
        self._format_call(lambda: self.editor.shift_indent(1))

    def action_indent_less(self) -> None:
        self._format_call(lambda: self.editor.shift_indent(-1))

    def action_list_increase(self) -> None:
        self._format_call(lambda: self.editor.change_list_level(1))

    def action_list_decrease(self) -> None:
        self._format_call(lambda: self.editor.change_list_level(-1))

    def action_paragraph(self) -> None:
        if not self._require_doc():
            return
        state = self.editor.state or self.editor.get_state()
        pf = self.editor.get_pf()
        alignment = state.get("align") or "align-left"
        dialog = ParagraphDialog(pf, alignment, self._apply_paragraph)
        dialog.present(self)

    def _apply_paragraph(self, values: dict) -> None:
        if self.document is None:
            return
        try:
            self.editor.apply_alignment(values.get("alignment", "align-left"))
            self.editor.apply_pf(
                left=int(values.get("left", 0)),
                right=int(values.get("right", 0)),
                first=int(values.get("first", 0)),
                before=int(values.get("before", 0)),
                after=int(values.get("after", 0)),
                spacing=float(values.get("spacing", 1.0)),
            )
        finally:
            self._focus_editor()

    # ========================================================== insert actions
    def action_insert_image(self) -> None:
        if not self._require_doc():
            return
        dialog = Gtk.FileDialog()
        dialog.set_title("Insert image")
        dialog.set_modal(True)
        filters = self._make_filters(
            [
                ("Images", ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.gif", "*.bmp", "*.tif", "*.tiff", "*.svg"]),
                ("All files", ["*"]),
            ]
        )
        try:
            dialog.set_filters(filters)
            dialog.set_default_filter(filters.get_item(0))
        except Exception:
            pass
        folder = self._dialog_folder()
        if folder is not None:
            try:
                dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))
            except Exception:
                pass

        def finished(dlg, result):
            try:
                gfile = dlg.open_finish(result)
            except GLib.Error:
                return
            except Exception:
                return
            if gfile is None:
                return
            path = gfile.get_path()
            if not path:
                return
            self._set_last_folder(path)
            if self.editor.insert_image(path):
                self._focus_editor()
                self._toast(f"Inserted {Path(path).name}")
            else:
                self._error_alert(
                    "Could not insert image",
                    f"{Path(path).name} could not be read as an image.",
                )

        dialog.open(self, None, finished)

    def action_insert_table(self) -> None:
        if not self._require_doc():
            return
        dialog = TableInsertDialog(self._on_table_insert)
        dialog.present(self)

    def _on_table_insert(self, rows: int, cols: int, header: bool) -> None:
        if self.document is None:
            return
        try:
            self.editor.insert_table(rows, cols, header=header)
            self._focus_editor()
            self._toast(f"Inserted a {rows} × {cols} table")
        except Exception as exc:
            self._error_alert("Could not insert table", str(exc))

    def action_edit_table(self) -> None:
        if not self._require_doc():
            return
        table = self.editor.find_table_at_cursor()
        if table is None:
            self._toast("Place the cursor inside a table first")
            return
        table_id = table["id"]

        def apply(data, header):
            try:
                self.editor.update_table(table_id, data, header)
                self._focus_editor()
                self._toast("Table updated")
            except Exception as exc:
                self._error_alert("Could not update table", str(exc))

        def delete():
            self._delete_table(table)

        dialog = TableEditDialog(table, apply, delete)
        dialog.present(self)

    def _delete_table(self, table: dict) -> None:
        if self.document is None:
            return
        buffer = self.editor.buffer
        start, end = table["start"], table["end"]
        buffer.begin_user_action()
        try:
            buffer.delete(start, end)
        finally:
            buffer.end_user_action()
        self.document.tables.pop(table.get("id"), None)
        self._focus_editor()
        self._toast("Table deleted", 2)

    def action_insert_link(self) -> None:
        if not self._require_doc():
            return
        buffer = self.editor.buffer
        bounds = buffer.get_selection_bounds()
        has_selection = bool(bounds)
        selected = ""
        if has_selection:
            selected = buffer.get_text(bounds[0], bounds[1], False)
        dialog = LinkDialog(has_selection, selected, self._on_link_apply)
        dialog.present(self)

    def _on_link_apply(self, url: str, text: str | None) -> None:
        if self.document is None:
            return
        self.editor.insert_link(url, text)
        self._focus_editor()

    def action_remove_link(self) -> None:
        if not self._require_doc():
            return
        before = self.editor.buffer.get_modified()
        self.editor.remove_link()
        self._focus_editor()
        if self.editor.buffer.get_modified() == before:
            self._toast("No link at the cursor", 2)

    def action_insert_hr(self) -> None:
        if self._require_doc():
            self.editor.insert_hr()
            self._focus_editor()

    def action_insert_pagebreak(self) -> None:
        if self._require_doc():
            self.editor.insert_pagebreak()
            self._focus_editor()

    def action_insert_date(self) -> None:
        if self._require_doc():
            self.editor.insert_datetime("%B %d, %Y")
            self._focus_editor()

    def action_insert_time(self) -> None:
        if self._require_doc():
            self.editor.insert_datetime("%H:%M")
            self._focus_editor()

    def action_insert_special_char(self) -> None:
        if not self._require_doc():
            return
        dialog = SpecialCharDialog(self._on_special_char)
        dialog.present(self)

    def _on_special_char(self, char: str) -> None:
        if self.document is None:
            return
        self.editor.insert_special_char(char)
        self._focus_editor()

    # ============================================================ view actions
    def action_toggle_sidebar(self) -> None:
        self.set_sidebar_visible(not self._sidebar_pref, focus=True)

    def action_focus_mode(self) -> None:
        if not self._require_doc():
            return
        self._focus_mode = not self._focus_mode
        if self._focus_mode and self.find_bar.get_visible():
            self.find_bar.close()
        self._apply_page_geometry()
        self._apply_chrome()
        self._focus_editor()
        if self._focus_mode:
            self._toast("Focus mode — press Esc to exit", 2)

    def action_typewriter(self) -> None:
        enabled = not bool(self.settings.get("typewriter", False))
        self.apply_pref("typewriter", enabled, from_dialog=False)

    def action_fullscreen(self) -> None:
        try:
            if self.is_fullscreen():
                self.unfullscreen()
            else:
                self.fullscreen()
        except Exception as exc:
            self._toast(f"Full screen unavailable: {exc}")

    def _set_zoom(self, value: float) -> None:
        value = max(0.5, min(2.5, round(value, 2)))
        self.editor.set_zoom(value)
        self._zoom = float(self.editor.get_zoom())
        self._apply_page_geometry()
        self._sync_zoom_ui()

    def action_zoom_in(self) -> None:
        self._set_zoom(self._zoom + 0.1)

    def action_zoom_out(self) -> None:
        self._set_zoom(self._zoom - 0.1)

    def action_zoom_reset(self) -> None:
        self._set_zoom(1.0)

    def action_toggle_status_bar(self) -> None:
        enabled = not bool(self.settings.get("status_bar", True))
        self.settings.set("status_bar", enabled)
        self._apply_chrome()
        self._toast("Status bar shown" if enabled else "Status bar hidden", 2)

    # ============================================================== AI actions
    def action_ai_assistant(self) -> None:
        if self.document is None:
            self._create_new_document(None)
        if self._focus_mode:
            self._focus_mode = False
            self._apply_page_geometry()
            self._apply_chrome()
        self.set_sidebar_visible(True, focus=False)
        self._select_sidebar_tab("ai")
        self.ai_panel.activate()

    def action_ai_settings(self) -> None:
        self.ai_panel.open_setup()

    # =========================================================== tools actions
    def action_command_palette(self) -> None:
        commands = []
        for info in ACTIONS:
            commands.append(
                {
                    "title": info["title"],
                    "category": info["category"],
                    "icon": info.get("icon"),
                    "glyph": info.get("glyph") or "•",
                    "accel": info.get("display") or "",
                    "callback": (lambda n=info["name"]: self._act(n)),
                }
            )
        palette = CommandPalette(commands)
        palette.open(self)

    def action_theme(self) -> None:
        try:
            self.theme_btn.popup()
        except Exception:
            self.theme_popover.popup()

    def action_preferences(self) -> None:
        self.show_preferences()

    def action_spellcheck(self) -> None:
        enabled = not bool(self.settings.get("spellcheck", False))
        self.set_spellcheck(enabled)

    def action_shortcuts(self) -> None:
        sections: list[tuple[str, list[tuple[str, str]]]] = []
        order: list[str] = []
        grouped: dict[str, list[tuple[str, str]]] = {}
        for info in ACTIONS:
            display = info.get("display") or ""
            if not display:
                continue
            category = info["category"]
            if category not in grouped:
                grouped[category] = []
                order.append(category)
            grouped[category].append((info["title"], display))
        for category in order:
            sections.append((category, grouped[category]))
        dialog = ShortcutsDialog(sections)
        dialog.present(self)

    def action_about(self) -> None:
        about = Adw.AboutDialog()
        about.set_application_name(__app_name__)
        about.set_application_icon(__app_id__)
        about.set_developer_name("FanWord · AI vibe-coded")
        about.set_version(__version__)
        about.set_comments(
            __tagline__
            + "\n\nA modern desktop word processor built with GTK 4, libadwaita, "
            "Python and a lot of AI conversation. Rich text, templates, tables, "
            "images, themes, an AI writing assistant, command palette, autosave "
            "recovery and beautiful exports."
        )
        try:
            about.set_developers(["FanWord contributors", "Vibe-coded with AI"])
            about.set_designers(["FanWord"])
            about.set_copyright("© 2026 FanWord contributors")
            about.set_license_type(Gtk.License.MIT_X11)
        except Exception:
            pass
        about.present(self)

    # ===================================================== properties & page
    def action_properties(self) -> None:
        if not self._require_doc():
            return
        assert self.document is not None
        stats = dict(self._stats or self._blank_stats())
        dialog = DocumentPropertiesDialog(self.document, stats, self._on_properties_applied)
        dialog.present(self)

    def _on_properties_applied(self) -> None:
        if self.document is not None:
            self.document.mark_modified()
            self.editor.buffer.set_modified(True)
        self._sync_doc_chip()
        self._sync_status_dirty()
        self._update_info()
        self._update_recents()
        self._toast("Document properties updated", 2)

    def action_page_setup(self) -> None:
        if not self._require_doc():
            return
        assert self.document is not None
        dialog = PageSetupDialog(self.document, self._on_page_setup_applied)
        dialog.present(self)

    def _on_page_setup_applied(self) -> None:
        if self.document is not None:
            self.editor.buffer.set_modified(True)
        self._apply_page_geometry()
        self._update_info()
        self._sync_status_dirty()
        self._focus_editor()
        self._toast("Page setup updated", 2)
