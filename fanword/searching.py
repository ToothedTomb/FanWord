"""Find & replace, spell checking, clipboard actions and the context menu."""

from __future__ import annotations

import re

from gi.repository import Gdk, Gio, GLib, Gtk

from .editor_core import INTERNAL_PREFIXES

WORD_RE = re.compile(r"[^\W\d_][^\W\d_'’\-]*", re.UNICODE)
SPELL_CHAR_CHECK = re.compile(r"^[^\W\d_][^\W\d_'’\-]*$", re.UNICODE)


class SearchSpellMixin:
    # -------------------------------------------------------------- helpers
    def _clipboard(self):
        display = Gdk.Display.get_default()
        return display.get_clipboard() if display is not None else None

    def _set_clipboard_text(self, text: str) -> None:
        clipboard = self._clipboard()
        if clipboard is None:
            return
        provider = Gdk.ContentProvider.new_for_bytes(
            "text/plain;charset=utf-8", GLib.Bytes.new(text.encode("utf-8"))
        )
        clipboard.set_content(provider)

    def copy_selection(self) -> bool:
        bounds = self.buffer.get_selection_bounds()
        if not bounds:
            return False
        text = self.buffer.get_text(bounds[0], bounds[1], True)
        self._set_clipboard_text(text)
        return True

    def cut_selection(self) -> bool:
        if not self.copy_selection():
            return False
        self.buffer.begin_user_action()
        try:
            self.buffer.delete_selection(False, True)
        finally:
            self.buffer.end_user_action()
        self._queue_state()
        return True

    def paste_clipboard(self) -> None:
        clipboard = self._clipboard()
        if clipboard is None:
            return

        def done(clip, result):
            try:
                text = clip.read_text_finish(result)
            except Exception:
                text = None
            if text:
                self.insert_plain_text(text)

        clipboard.read_text_async(None, done)

    def select_all(self) -> None:
        self.buffer.select_range(self.buffer.get_start_iter(), self.buffer.get_end_iter())

    def undo(self) -> None:
        try:
            if self.buffer.can_undo():
                self.buffer.undo()
                self._queue_state()
        except Exception:
            pass

    def redo(self) -> None:
        try:
            if self.buffer.can_redo():
                self.buffer.redo()
                self._queue_state()
        except Exception:
            pass

    # ------------------------------------------------------------- search
    def _schedule_search(self) -> None:
        if self._replacing:
            return
        if not self._search.get("query"):
            return
        if self._search_source:
            return
        self._search_source = GLib.timeout_add(220, self._search_timeout)

    def _search_timeout(self) -> bool:
        self._search_source = 0
        self._recompute_search(preserve_index=True)
        return False

    def set_search(
        self,
        query: str,
        *,
        case: bool = False,
        regex: bool = False,
        word: bool = False,
    ) -> int:
        self._search.update(
            {"query": query or "", "case": bool(case), "regex": bool(regex), "word": bool(word)}
        )
        return self._recompute_search()

    def clear_search(self) -> None:
        if self._search_source:
            GLib.source_remove(self._search_source)
            self._search_source = 0
        self._search.update({"query": "", "matches": [], "index": 0, "consumed": False})
        self._remove_search_tags()
        self.emit("search-changed", {"count": 0, "index": 0, "error": None})

    def _remove_search_tags(self) -> None:
        buffer = self.buffer
        start, end = buffer.get_start_iter(), buffer.get_end_iter()
        for name in ("search-match", "search-current"):
            tag = buffer.get_tag_table().lookup(name)
            if tag is not None:
                buffer.remove_tag(tag, start, end)

    def _text_with_map(self):
        buffer = self.buffer
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        total = buffer.get_char_count()
        if len(text) == total:
            return text, None
        mapping: list[int] = []
        it = buffer.get_start_iter()
        while not it.is_end():
            if it.get_child_anchor() is None:
                mapping.append(it.get_offset())
            it.forward_char()
        return text, mapping

    @staticmethod
    def _map_range(mapping, start: int, end: int):
        if mapping is None:
            return start, end
        if not mapping or start >= len(mapping):
            return None, None
        b_start = mapping[start]
        last = min(end - 1, len(mapping) - 1)
        b_end = mapping[last] + 1
        return b_start, b_end

    def _recompute_search(self, preserve_index: bool = False) -> int:
        buffer = self.buffer
        query = self._search.get("query", "")
        self._remove_search_tags()
        if not query:
            self._search.update({"matches": [], "index": 0, "consumed": False})
            self.emit("search-changed", {"count": 0, "index": 0, "error": None})
            return 0
        pattern = query
        if not self._search.get("regex"):
            pattern = re.escape(pattern)
        if self._search.get("word"):
            pattern = r"(?<!\w)(?:" + pattern + r")(?!\w)"
        flags = re.MULTILINE | (0 if self._search.get("case") else re.IGNORECASE)
        error = None
        try:
            compiled = re.compile(pattern, flags)
        except re.error as exc:
            error = str(exc)
            self._search.update({"matches": [], "index": 0, "consumed": False})
            self.emit("search-changed", {"count": 0, "index": 0, "error": error})
            return 0
        text, mapping = self._text_with_map()
        matches: list[tuple[int, int]] = []
        for match in compiled.finditer(text):
            if match.end() <= match.start():
                continue
            b_start, b_end = self._map_range(mapping, match.start(), match.end())
            if b_start is None:
                continue
            matches.append((b_start, b_end))
        old_index = self._search.get("index", 0)
        cursor_offset = buffer.get_iter_at_mark(buffer.get_insert()).get_offset()
        if preserve_index and matches and 0 <= old_index < len(matches):
            index = old_index
        else:
            index = 0
            for i, (b_start, b_end) in enumerate(matches):
                if b_end > cursor_offset:
                    index = i
                    break
        self._search["matches"] = matches
        self._search["index"] = index if matches else 0
        self._search["consumed"] = False
        self._apply_search_highlights()
        self.emit(
            "search-changed",
            {"count": len(matches), "index": self._search["index"] if matches else 0, "error": error},
        )
        return len(matches)

    def _apply_search_highlights(self) -> None:
        buffer = self.buffer
        start, end = buffer.get_start_iter(), buffer.get_end_iter()
        match_tag = buffer.get_tag_table().lookup("search-match")
        current_tag = buffer.get_tag_table().lookup("search-current")
        if match_tag is None or current_tag is None:
            return
        buffer.remove_tag(match_tag, start, end)
        buffer.remove_tag(current_tag, start, end)
        matches = self._search.get("matches", [])
        for b_start, b_end in matches:
            buffer.apply_tag(match_tag, buffer.get_iter_at_offset(b_start), buffer.get_iter_at_offset(b_end))
        index = self._search.get("index", 0)
        if matches and 0 <= index < len(matches):
            b_start, b_end = matches[index]
            buffer.apply_tag(current_tag, buffer.get_iter_at_offset(b_start), buffer.get_iter_at_offset(b_end))

    def _select_current_match(self) -> bool:
        matches = self._search.get("matches", [])
        if not matches:
            return False
        index = max(0, min(self._search.get("index", 0), len(matches) - 1))
        self._search["index"] = index
        self._apply_search_highlights()
        b_start, b_end = matches[index]
        start = self.buffer.get_iter_at_offset(b_start)
        end = self.buffer.get_iter_at_offset(b_end)
        self.buffer.select_range(start, end)
        self.scroll_to_iter(start, 0.1, True, 0.0, 0.3)
        self.emit(
            "search-changed",
            {"count": len(matches), "index": index, "error": None},
        )
        return True

    def find_next(self) -> bool:
        if not self._search.get("query"):
            return False
        matches = self._search.get("matches", [])
        if not matches:
            self._recompute_search()
            matches = self._search.get("matches", [])
        if not matches:
            return False
        if self._search.get("consumed"):
            self._search["index"] = (self._search.get("index", 0) + 1) % len(matches)
        self._search["consumed"] = True
        return self._select_current_match()

    def find_previous(self) -> bool:
        if not self._search.get("query"):
            return False
        matches = self._search.get("matches", [])
        if not matches:
            self._recompute_search()
            matches = self._search.get("matches", [])
        if not matches:
            return False
        self._search["index"] = (self._search.get("index", 0) - 1) % len(matches)
        self._search["consumed"] = True
        return self._select_current_match()

    def replace_current(self, replacement: str) -> bool:
        matches = self._search.get("matches", [])
        if not matches:
            self._recompute_search()
            matches = self._search.get("matches", [])
        if not matches:
            return False
        index = max(0, min(self._search.get("index", 0), len(matches) - 1))
        b_start, b_end = matches[index]
        buffer = self.buffer
        self._replacing = True
        buffer.begin_user_action()
        try:
            buffer.delete(buffer.get_iter_at_offset(b_start), buffer.get_iter_at_offset(b_end))
            if replacement:
                buffer.insert(buffer.get_iter_at_offset(b_start), replacement)
            buffer.place_cursor(buffer.get_iter_at_offset(b_start + len(replacement)))
        finally:
            buffer.end_user_action()
            self._replacing = False
        self._recompute_search()
        return True

    def replace_all(self, replacement: str) -> int:
        matches = self._search.get("matches", [])
        if not matches:
            self._recompute_search()
            matches = list(self._search.get("matches", []))
        if not matches:
            return 0
        count = len(matches)
        buffer = self.buffer
        self._replacing = True
        buffer.begin_user_action()
        try:
            for b_start, b_end in reversed(matches):
                buffer.delete(buffer.get_iter_at_offset(b_start), buffer.get_iter_at_offset(b_end))
                if replacement:
                    buffer.insert(buffer.get_iter_at_offset(b_start), replacement)
        finally:
            buffer.end_user_action()
            self._replacing = False
        self._recompute_search()
        return count

    def search_state(self) -> dict:
        matches = self._search.get("matches", [])
        return {
            "count": len(matches),
            "index": self._search.get("index", 0),
            "error": None,
        }

    # --------------------------------------------------------- spellcheck
    @staticmethod
    def spellcheck_available() -> bool:
        try:
            import enchant  # noqa: F401
            return True
        except Exception:
            pass
        try:
            import gi

            gi.require_version("Enchant", "2.0")
            from gi.repository import Enchant  # noqa: F401
            return True
        except Exception:
            return False

    def _load_dictionary(self) -> bool:
        if self._dictionary is not None:
            return True
        try:
            import enchant
        except Exception:
            try:
                import gi

                gi.require_version("Enchant", "2.0")
                from gi.repository import Enchant as gi_enchant

                broker = gi_enchant.Broker()
                dictionary = broker.request_dict("en_US") or broker.request_dict("en")
                if dictionary is None:
                    return False
                self._dictionary = _GIDictionaryAdapter(dictionary)
                return True
            except Exception:
                return False
        for language in ("en_US", "en_GB", None):
            try:
                self._dictionary = enchant.Dict(language) if language else enchant.Dict()
                return True
            except Exception:
                continue
        return False

    def set_spellcheck(self, enabled: bool) -> bool:
        if not enabled:
            self._spell_enabled = False
            if self._spell_source:
                GLib.source_remove(self._spell_source)
                self._spell_source = 0
            self._remove_spell_tags()
            return True
        if not self._load_dictionary():
            self._spell_enabled = False
            return False
        self._spell_enabled = True
        self._run_spellcheck()
        return True

    def _remove_spell_tags(self) -> None:
        tag = self.buffer.get_tag_table().lookup("spell-error")
        if tag is not None:
            self.buffer.remove_tag(tag, self.buffer.get_start_iter(), self.buffer.get_end_iter())

    def _schedule_spellcheck(self) -> None:
        if not self._spell_enabled or self._dictionary is None:
            return
        if self._spell_source:
            return
        self._spell_source = GLib.timeout_add(1100, self._spell_timeout)

    def _spell_timeout(self) -> bool:
        self._spell_source = 0
        self._run_spellcheck()
        return False

    def _run_spellcheck(self) -> None:
        self._remove_spell_tags()
        if not self._spell_enabled or self._dictionary is None:
            return
        tag = self.buffer.get_tag_table().lookup("spell-error")
        if tag is None:
            return
        text, mapping = self._text_with_map()
        if len(text) > 400_000:
            text = text[:400_000]
        checked = 0
        for match in WORD_RE.finditer(text):
            word = match.group(0)
            if len(word) < 2 or word.isupper():
                continue
            lowered = word.lower()
            if lowered in self._ignored_words:
                continue
            checked += 1
            if checked > 6000:
                break
            try:
                ok = self._dictionary.check(word)
            except Exception:
                return
            if ok:
                continue
            b_start, b_end = self._map_range(mapping, match.start(), match.end())
            if b_start is None:
                continue
            self.buffer.apply_tag(
                tag, self.buffer.get_iter_at_offset(b_start), self.buffer.get_iter_at_offset(b_end)
            )

    def spell_suggestions(self, word: str) -> list[str]:
        if self._dictionary is None:
            return []
        try:
            return list(self._dictionary.suggest(word))[:6]
        except Exception:
            return []

    def add_to_dictionary(self, word: str) -> None:
        if self._dictionary is None:
            return
        try:
            self._dictionary.add_to_personal(word)
        except Exception:
            self._ignored_words.add(word.lower())
        self._run_spellcheck()

    def ignore_word(self, word: str) -> None:
        self._ignored_words.add(word.lower())
        self._run_spellcheck()

    def word_at_iter(self, it):
        buffer = self.buffer
        probe = it.copy()
        char = probe.get_char() if not probe.is_end() else ""
        if not char or not (char.isalnum() or char in "'’-"):
            # Allow clicking just after a word.
            back = it.copy()
            if back.backward_char():
                prev = back.get_char()
                if prev.isalnum() or prev in "'’-":
                    probe = back
                else:
                    return None
            else:
                return None
        start = probe.copy()
        while not start.is_start():
            prev = start.copy()
            prev.backward_char()
            value = prev.get_char()
            if value.isalnum() or value in "'’-_":
                start = prev
            else:
                break
        end = probe.copy()
        while not end.is_end():
            value = end.get_char()
            if value.isalnum() or value in "'’-_":
                end.forward_char()
            else:
                break
        if start.get_offset() >= end.get_offset():
            return None
        word = buffer.get_text(start, end, False)
        return start, end, word

    def _is_misspelled_at(self, it) -> bool:
        tag = self.buffer.get_tag_table().lookup("spell-error")
        return tag is not None and tag in it.get_tags()

    def _replace_word_range(self, start_offset: int, end_offset: int, replacement: str) -> None:
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            buffer.delete(buffer.get_iter_at_offset(start_offset), buffer.get_iter_at_offset(end_offset))
            buffer.insert(buffer.get_iter_at_offset(start_offset), replacement)
            buffer.place_cursor(buffer.get_iter_at_offset(start_offset + len(replacement)))
        finally:
            buffer.end_user_action()
        if self._spell_enabled:
            self._run_spellcheck()

    # ---------------------------------------------------------- context menu
    def _show_context_menu(self, x: float, y: float) -> None:
        it = self.get_iter_at_location(int(x), int(y))
        if it is None:
            return
        self.buffer.place_cursor(it)
        word_info = self.word_at_iter(it)
        misspelled = bool(word_info) and self._is_misspelled_at(it)
        link = self.link_at_iter(it)
        if self._context_popover is not None:
            try:
                self._context_popover.popdown()
            except Exception:
                pass
            self._context_popover = None

        popover = Gtk.Popover()
        popover.set_has_arrow(True)
        popover.set_parent(self)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        box.set_size_request(246, -1)
        popover.set_child(box)

        def add_header(text: str) -> None:
            label = Gtk.Label(label=text, xalign=0)
            label.add_css_class("fw-tiny")
            label.add_css_class("fw-dim")
            label.set_margin_start(8)
            label.set_margin_top(4)
            label.set_margin_bottom(2)
            box.append(label)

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

        if misspelled and word_info is not None:
            w_start, w_end, word = word_info
            so, eo = w_start.get_offset(), w_end.get_offset()
            add_header(f"“{word}”")
            suggestions = self.spell_suggestions(word)
            if suggestions:
                for suggestion in suggestions:
                    add_button(
                        suggestion,
                        lambda s=suggestion: self._replace_word_range(so, eo, s),
                    )
            else:
                label = Gtk.Label(label="No spelling suggestions", xalign=0)
                label.add_css_class("fw-dim")
                label.set_margin_start(8)
                box.append(label)
            add_separator()
            add_button("Add to Dictionary", lambda: self.add_to_dictionary(word), "list-add-symbolic")
            add_button("Ignore Once", lambda: self.ignore_word(word), "edit-clear-symbolic")
            add_separator()

        if link:
            add_button("Open Link", lambda: self._open_uri(link), "adw-external-link-symbolic")
            add_button("Copy Link", lambda: self._set_clipboard_text(link), "edit-copy-symbolic")
            add_button("Remove Link", self.remove_link, "edit-delete-symbolic")
            add_separator()

        add_button("Undo", self.undo, "edit-undo-symbolic")
        add_button("Redo", self.redo, "edit-redo-symbolic")
        add_separator()
        add_button("Cut", self.cut_selection, "edit-cut-symbolic")
        add_button("Copy", self.copy_selection, "edit-copy-symbolic")
        add_button("Paste", self.paste_clipboard, "edit-paste-symbolic")
        add_button("Paste as Plain Text", self.paste_clipboard, "edit-paste-symbolic")
        add_button("Select All", self.select_all, "edit-select-all-symbolic")
        add_separator()
        add_button("Bold", self.toggle_bold, "format-text-bold-symbolic")
        add_button("Italic", self.toggle_italic, "format-text-italic-symbolic")
        add_button("Underline", self.toggle_underline, "format-text-underline-symbolic")
        add_button("Clear Formatting", self.clear_formatting, "edit-clear-all-symbolic")

        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rect)
        popover.connect("closed", self._on_context_closed)
        self._context_popover = popover
        popover.popup()

    def _on_context_closed(self, popover) -> None:
        def cleanup():
            try:
                popover.unparent()
            except Exception:
                pass
            if self._context_popover is popover:
                self._context_popover = None
            return False

        GLib.idle_add(cleanup)

    def _open_uri(self, uri: str) -> None:
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except Exception:
            pass


class _GIDictionaryAdapter:
    """Tiny adapter so GI Enchant dictionaries behave like pyenchant ones."""

    def __init__(self, dictionary) -> None:
        self._dictionary = dictionary

    def check(self, word: str) -> bool:
        try:
            return bool(self._dictionary.check(word))
        except Exception:
            return True

    def suggest(self, word: str) -> list[str]:
        try:
            return list(self._dictionary.suggest(word))
        except Exception:
            return []

    def add_to_personal(self, word: str) -> None:
        try:
            self._dictionary.add_to_personal(word)
        except Exception:
            pass
