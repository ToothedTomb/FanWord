"""Formatting, lists, tables, images and insertable blocks for the editor."""

from __future__ import annotations

import datetime
import re
import uuid

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from .editor_core import (
    ALIGN_TAGS,
    iter_at_line,
    iter_at_line_offset,
    BASE_LINE_HEIGHT,
    LIST_BULLETS,
    LIST_PREFIX_RE,
    NUMBER_PREFIX_RE,
    STYLE_TAGS,
    TOGGLE_TAGS,
    parse_pf_name,
    rgba,
    set_tag_rgba,
)


class FormattingMixin:
    # ------------------------------------------------------------- targeting
    def _target_range(self):
        bounds = self.buffer.get_selection_bounds()
        if bounds:
            return bounds[0], bounds[1], True
        cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        return cursor, cursor.copy(), False

    def _selected_lines(self) -> list[int]:
        buffer = self.buffer
        bounds = buffer.get_selection_bounds()
        if not bounds:
            return [buffer.get_iter_at_mark(buffer.get_insert()).get_line()]
        start, end = bounds
        start_line, end_line = start.get_line(), end.get_line()
        if end.get_line_offset() == 0 and end_line > start_line:
            end_line -= 1
        return list(range(start_line, end_line + 1))

    def _line_bounds(self, line: int, include_newline: bool = True):
        buffer = self.buffer
        start = iter_at_line(buffer, line)
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        if include_newline and not end.is_end():
            end.forward_char()
        return start, end

    def _line_text(self, line: int) -> str:
        start, end = self._line_bounds(line, include_newline=False)
        return self.buffer.get_text(start, end, False)

    def _lines_range(self, lines: list[int]):
        if not lines:
            return None, None
        start, _ = self._line_bounds(min(lines))
        _, end = self._line_bounds(max(lines))
        return start, end

    def _range_has_tag(self, start, end, tag) -> bool:
        if tag is None:
            return False
        if start.get_offset() == end.get_offset():
            return tag in start.get_tags()
        last = end.copy()
        last.backward_char()
        return tag in start.get_tags() and tag in last.get_tags()

    def _word_range_at_cursor(self):
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        if cursor.is_end():
            return None
        char = cursor.get_char()
        word_chars = "'’-_"
        if not (char.isalnum() or char in word_chars):
            return None
        start = cursor.copy()
        while not start.is_start():
            probe = start.copy()
            probe.backward_char()
            value = probe.get_char()
            if value.isalnum() or value in word_chars:
                start = probe
            else:
                break
        end = cursor.copy()
        while not end.is_end():
            value = end.get_char()
            if value.isalnum() or value in word_chars:
                end.forward_char()
            else:
                break
        if start.equal(end):
            return None
        return start, end

    def _remove_prefix_tags(self, prefix: str, start, end) -> None:
        for tag in self._tags_with_prefix(prefix):
            self.buffer.remove_tag(tag, start, end)

    def _apply_tag(self, tag_name: str, start, end) -> None:
        tag = self.ensure_tag(tag_name)
        if tag is not None:
            self.buffer.apply_tag(tag, start, end)

    def _cursor_mark(self):
        return self.buffer.create_mark(
            None, self.buffer.get_iter_at_mark(self.buffer.get_insert()), True
        )

    def _restore_cursor(self, mark) -> None:
        it = self.buffer.get_iter_at_mark(mark)
        self.buffer.place_cursor(it)
        self.buffer.delete_mark(mark)

    # -------------------------------------------------------------- inline
    def toggle_inline(self, name: str, exclusive: tuple[str, ...] = ()) -> None:
        buffer = self.buffer
        start, end, has_selection = self._target_range()
        tag = buffer.get_tag_table().lookup(name)
        if tag is None:
            return
        if not has_selection:
            word = self._word_range_at_cursor()
            if word is not None:
                start, end = word
            else:
                active = self._range_has_tag(start, end, tag)
                active = self._pending_toggles.get(name, active)
                self._pending_toggles[name] = not active
                for other in exclusive:
                    self._pending_toggles.pop(other, None)
                self._queue_state()
                return
        active = self._range_has_tag(start, end, tag)
        buffer.begin_user_action()
        try:
            if active:
                buffer.remove_tag(tag, start, end)
            else:
                for other in exclusive:
                    other_tag = buffer.get_tag_table().lookup(other)
                    if other_tag is not None:
                        buffer.remove_tag(other_tag, start, end)
                buffer.apply_tag(tag, start, end)
            self._pending_toggles.pop(name, None)
            for other in exclusive:
                self._pending_toggles.pop(other, None)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def toggle_bold(self) -> None:
        self.toggle_inline("bold")

    def toggle_italic(self) -> None:
        self.toggle_inline("italic")

    def toggle_underline(self) -> None:
        buffer = self.buffer
        start, end, _ = self._target_range()
        double = buffer.get_tag_table().lookup("double-underline")
        if double is not None and self._range_has_tag(start, end, double):
            buffer.begin_user_action()
            buffer.remove_tag(double, start, end)
            buffer.end_user_action()
            self._queue_state()
            return
        self.toggle_inline("underline", ("double-underline",))

    def toggle_strikethrough(self) -> None:
        self.toggle_inline("strikethrough")

    def toggle_superscript(self) -> None:
        self.toggle_inline("superscript", ("subscript",))

    def toggle_subscript(self) -> None:
        self.toggle_inline("subscript", ("superscript",))

    def toggle_smallcaps(self) -> None:
        self.toggle_inline("smallcaps")

    def toggle_code(self) -> None:
        self.toggle_inline("code")

    def _set_direct(self, prefix: str, tag_name: str | None) -> None:
        buffer = self.buffer
        start, end, has_selection = self._target_range()
        if not has_selection:
            word = self._word_range_at_cursor()
            if word is not None:
                start, end = word
            else:
                self._pending_direct[prefix] = tag_name
                self._queue_state()
                return
        buffer.begin_user_action()
        try:
            self._remove_prefix_tags(prefix, start, end)
            if tag_name:
                tag = self.ensure_tag(tag_name)
                if tag is not None:
                    buffer.apply_tag(tag, start, end)
            self._pending_direct.pop(prefix, None)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def set_font_family(self, family: str) -> None:
        if family:
            self._set_direct("font:", f"font:{family}")

    def set_font_size(self, size: float) -> None:
        if size <= 0:
            return
        size = max(4.0, min(200.0, float(size)))
        self._set_direct("size:", f"size:{size:g}")

    def change_font_size(self, delta: float) -> None:
        state = self.get_state()
        current = state.get("size") or 11.0
        self.set_font_size(current + delta)

    def set_foreground(self, color: str | None) -> None:
        self._set_direct("fg:", f"fg:{color}" if color else None)

    def set_background(self, color: str | None) -> None:
        self._set_direct("bg:", f"bg:{color}" if color else None)

    # ---------------------------------------------------------- paragraphs
    def apply_alignment(self, align: str) -> None:
        if align not in ALIGN_TAGS:
            return
        lines = self._selected_lines()
        start, end = self._lines_range(lines)
        if start is None:
            return
        if start.get_offset() == end.get_offset():
            for name in ALIGN_TAGS:
                self._pending_paragraph.discard(name)
            self._pending_paragraph.add(align)
            self._queue_state()
            return
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            for name in ALIGN_TAGS:
                tag = buffer.get_tag_table().lookup(name)
                if tag is not None:
                    buffer.remove_tag(tag, start, end)
            self._apply_tag(align, start, end)
            for name in ALIGN_TAGS:
                self._pending_paragraph.discard(name)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def apply_paragraph_style(self, style: str) -> None:
        if style not in STYLE_TAGS:
            style = "style-normal"
        lines = self._selected_lines()
        start, end = self._lines_range(lines)
        if start is None:
            return
        if start.get_offset() == end.get_offset():
            for name in STYLE_TAGS:
                self._pending_paragraph.discard(name)
            if style != "style-normal":
                self._pending_paragraph.add(style)
                self._pending_direct.pop("size:", None)
                self._pending_direct.pop("font:", None)
            self._queue_state()
            return
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            for name in STYLE_TAGS:
                tag = buffer.get_tag_table().lookup(name)
                if tag is not None:
                    buffer.remove_tag(tag, start, end)
            if style != "style-normal":
                self._apply_tag(style, start, end)
                if style in ("style-title", "style-subtitle") or style.startswith("style-h"):
                    for tag in self._tags_with_prefix("size:"):
                        buffer.remove_tag(tag, start, end)
                    for tag in self._tags_with_prefix("font:"):
                        buffer.remove_tag(tag, start, end)
            for name in STYLE_TAGS:
                self._pending_paragraph.discard(name)
            self._pending_direct.pop("size:", None)
            self._pending_direct.pop("font:", None)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def get_pf(self) -> dict:
        for name in self._pending_paragraph:
            if name.startswith("pf:"):
                return parse_pf_name(name)
        cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        for tag in cursor.get_tags():
            name = tag.get_property("name") or ""
            if name.startswith("pf:"):
                return parse_pf_name(name)
        return {"left": 0, "right": 0, "first": 0, "before": 0, "after": 0, "spacing": 1.0}

    def apply_pf(
        self,
        left: int = 0,
        right: int = 0,
        first: int = 0,
        before: int = 0,
        after: int = 0,
        spacing: float = 1.0,
    ) -> None:
        left = max(0, min(360, int(left)))
        right = max(0, min(360, int(right)))
        first = max(-120, min(240, int(first)))
        before = max(0, min(200, int(before)))
        after = max(0, min(200, int(after)))
        spacing = max(0.6, min(4.0, float(spacing)))
        name = f"pf:{left},{right},{first},{before},{after},{spacing:.2f}"
        lines = self._selected_lines()
        start, end = self._lines_range(lines)
        if start is None:
            return
        if start.get_offset() == end.get_offset():
            for pending in list(self._pending_paragraph):
                if pending.startswith("pf:"):
                    self._pending_paragraph.discard(pending)
            self._pending_paragraph.add(name)
            self._queue_state()
            return
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            for tag in self._tags_with_prefix("pf:"):
                buffer.remove_tag(tag, start, end)
            self._apply_tag(name, start, end)
            for pending in list(self._pending_paragraph):
                if pending.startswith("pf:"):
                    self._pending_paragraph.discard(pending)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def shift_indent(self, direction: int) -> None:
        if self._list_info(self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_line()):
            self.change_list_level(direction)
            return
        pf = self.get_pf()
        pf["left"] = max(0, pf["left"] + direction * 24)
        self.apply_pf(**pf)

    def reset_paragraph(self) -> None:
        self.apply_pf()
        self.apply_alignment("align-left")

    # ---------------------------------------------------------------- lists
    def _list_info(self, line: int):
        it = iter_at_line(self.buffer, line)
        for tag in it.get_tags():
            name = tag.get_property("name") or ""
            if name.startswith("list-bullet-"):
                try:
                    return ("bullet", int(name.rsplit("-", 1)[1]))
                except ValueError:
                    return ("bullet", 0)
            if name.startswith("list-number-"):
                try:
                    return ("number", int(name.rsplit("-", 1)[1]))
                except ValueError:
                    return ("number", 0)
        return None

    def _list_prefix(self, kind: str, level: int, number: int = 1) -> str:
        level = max(0, min(2, level))
        if kind == "number":
            return f"{max(1, number)}.  "
        return LIST_BULLETS[level] + "  "

    def _remove_list_line(self, line: int) -> None:
        buffer = self.buffer
        start, end = self._line_bounds(line)
        text = self._line_text(line)
        match = LIST_PREFIX_RE.match(text)
        if match:
            prefix_end = start.copy()
            prefix_end.forward_chars(match.end())
            buffer.delete(start, prefix_end)
            start, end = self._line_bounds(line)
        for tag in self._tags_with_prefix("list-"):
            buffer.remove_tag(tag, start, end)

    def _apply_list_line(self, line: int, kind: str, level: int, number: int = 1) -> None:
        buffer = self.buffer
        self._remove_list_line(line)
        start, end = self._line_bounds(line)
        for name in STYLE_TAGS:
            tag = buffer.get_tag_table().lookup(name)
            if tag is not None:
                buffer.remove_tag(tag, start, end)
        for name in ALIGN_TAGS:
            tag = buffer.get_tag_table().lookup(name)
            if tag is not None:
                buffer.remove_tag(tag, start, end)
        for tag in self._tags_with_prefix("pf:"):
            buffer.remove_tag(tag, start, end)
        tag = buffer.get_tag_table().lookup(f"list-{kind}-{max(0, min(2, level))}")
        buffer.insert(start, self._list_prefix(kind, level, number))
        start, end = self._line_bounds(line)
        if tag is not None:
            buffer.apply_tag(tag, start, end)

    def toggle_list(self, kind: str) -> None:
        buffer = self.buffer
        lines = self._selected_lines()
        all_same = all(
            (info := self._list_info(line)) is not None and info[0] == kind for line in lines
        )
        mark = self._cursor_mark()
        buffer.begin_user_action()
        try:
            for line in reversed(lines):
                info = self._list_info(line)
                if all_same:
                    self._remove_list_line(line)
                else:
                    level = info[1] if info else 0
                    self._apply_list_line(line, kind, level, 1)
            self._renumber_lists()
        finally:
            buffer.end_user_action()
        self._restore_cursor(mark)
        self._queue_state()

    def remove_list(self) -> None:
        buffer = self.buffer
        lines = self._selected_lines()
        mark = self._cursor_mark()
        buffer.begin_user_action()
        try:
            for line in reversed(lines):
                self._remove_list_line(line)
        finally:
            buffer.end_user_action()
        self._restore_cursor(mark)
        self._queue_state()

    def _renumber_lists(self) -> None:
        if getattr(self, "_renumbering", False):
            return
        self._renumbering = True
        buffer = self.buffer
        counters: dict[int, int] = {}
        previous = None
        try:
            for line in range(buffer.get_line_count()):
                info = self._list_info(line)
                if info is None:
                    counters.clear()
                    previous = None
                    continue
                kind, level = info
                if kind == "bullet":
                    counters.clear()
                    previous = (kind, level)
                    continue
                if previous == ("number", level):
                    counters[level] = counters.get(level, 1) + 1
                else:
                    counters[level] = 1
                for deeper in [key for key in counters if key > level]:
                    del counters[deeper]
                previous = (kind, level)
                number = counters[level]
                text = self._line_text(line)
                match = NUMBER_PREFIX_RE.match(text)
                if match and match.group(1) == str(number):
                    continue
                start = iter_at_line(buffer, line)
                if match:
                    end = start.copy()
                    end.forward_chars(match.end())
                    buffer.delete(start, end)
                buffer.insert(start, self._list_prefix("number", level, number))
                start, end = self._line_bounds(line)
                tag = buffer.get_tag_table().lookup(f"list-number-{level}")
                if tag is not None:
                    buffer.apply_tag(tag, start, end)
        finally:
            self._renumbering = False

    def _clear_line_paragraph_tags(self, line: int) -> None:
        buffer = self.buffer
        start, end = self._line_bounds(line)
        for name in STYLE_TAGS:
            tag = buffer.get_tag_table().lookup(name)
            if tag is not None:
                buffer.remove_tag(tag, start, end)
        for name in ALIGN_TAGS:
            tag = buffer.get_tag_table().lookup(name)
            if tag is not None:
                buffer.remove_tag(tag, start, end)
        for tag in self._tags_with_prefix("pf:"):
            buffer.remove_tag(tag, start, end)

    def _handle_enter(self) -> bool:
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line = cursor.get_line()
        info = self._list_info(line)
        if info is not None:
            return self._list_enter()
        self.clear_pending_styles()
        line_tags = {tag.get_property("name") for tag in iter_at_line(buffer, line).get_tags()}
        reset_style = any(
            name in line_tags
            for name in (
                "style-title",
                "style-subtitle",
                "style-h1",
                "style-h2",
                "style-h3",
                "style-h4",
                "style-h5",
                "style-h6",
                "style-caption",
            )
        )
        reset_align = any(
            name in line_tags
            for name in ("style-title", "style-h1", "style-h2", "style-h3", "style-h4", "style-h5", "style-h6")
        )
        buffer.begin_user_action()
        try:
            bounds = buffer.get_selection_bounds()
            if bounds:
                buffer.delete(bounds[0], bounds[1])
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
            buffer.insert(cursor, "\n")
            new_line = buffer.get_iter_at_mark(buffer.get_insert()).get_line()
            if reset_style:
                start, end = self._line_bounds(new_line)
                for name in STYLE_TAGS:
                    tag = buffer.get_tag_table().lookup(name)
                    if tag is not None:
                        buffer.remove_tag(tag, start, end)
                for tag in self._tags_with_prefix("pf:"):
                    buffer.remove_tag(tag, start, end)
            if reset_align:
                start, end = self._line_bounds(new_line)
                for name in ALIGN_TAGS:
                    tag = buffer.get_tag_table().lookup(name)
                    if tag is not None:
                        buffer.remove_tag(tag, start, end)
        finally:
            buffer.end_user_action()
        self._queue_state()
        return True

    def _list_enter(self) -> bool:
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line = cursor.get_line()
        info = self._list_info(line)
        if info is None:
            return False
        self.clear_pending_styles()
        kind, level = info
        text = self._line_text(line)
        match = LIST_PREFIX_RE.match(text)
        content = text[match.end() :] if match else text
        if not content.strip():
            mark = self._cursor_mark()
            buffer.begin_user_action()
            try:
                self._remove_list_line(line)
            finally:
                buffer.end_user_action()
            self._restore_cursor(mark)
            return True

        mark = buffer.create_mark(None, cursor, False)
        buffer.begin_user_action()
        try:
            buffer.insert(cursor, "\n")
            after = buffer.get_iter_at_mark(mark)
            new_line = after.get_line()
            self._clear_line_paragraph_tags(new_line)
            start, end = self._line_bounds(new_line)
            tag = buffer.get_tag_table().lookup(f"list-{kind}-{level}")
            if tag is not None:
                buffer.apply_tag(tag, start, end)
            buffer.insert(start, self._list_prefix(kind, level, 1))
            start, end = self._line_bounds(new_line)
            if tag is not None:
                buffer.apply_tag(tag, start, end)
            self._renumber_lists()
            start, end = self._line_bounds(new_line)
            if tag is not None:
                buffer.apply_tag(tag, start, end)
            # Re-read the real prefix length after renumbering.
            real_text = self._line_text(new_line)
            real_match = LIST_PREFIX_RE.match(real_text)
            prefix_len = real_match.end() if real_match else len(self._list_prefix(kind, level, 1))
            new_cursor = iter_at_line_offset(buffer, new_line, prefix_len)
            buffer.place_cursor(new_cursor)
        finally:
            buffer.end_user_action()
        try:
            buffer.delete_mark(mark)
        except Exception:
            pass
        self._queue_state()
        return True

    def change_list_level(self, direction: int) -> None:
        buffer = self.buffer
        lines = self._selected_lines()
        mark = self._cursor_mark()
        buffer.begin_user_action()
        try:
            for line in reversed(lines):
                info = self._list_info(line)
                if info is None:
                    continue
                kind, level = info
                level = max(0, min(2, level + direction))
                self._apply_list_line(line, kind, level, 1)
            self._renumber_lists()
        finally:
            buffer.end_user_action()
        self._restore_cursor(mark)
        self._queue_state()

    def _handle_tab(self, shift: bool) -> bool:
        cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        info = self._list_info(cursor.get_line())
        if info is not None:
            self.change_list_level(-1 if shift else 1)
            return True
        if shift:
            self.shift_indent(-1)
            return True
        return False

    def _handle_backspace(self) -> bool:
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line = cursor.get_line()
        info = self._list_info(line)
        if info is None:
            return False
        text = self._line_text(line)
        match = LIST_PREFIX_RE.match(text)
        if match and cursor.get_line_offset() <= match.end():
            mark = self._cursor_mark()
            buffer.begin_user_action()
            try:
                self._remove_list_line(line)
            finally:
                buffer.end_user_action()
            self._restore_cursor(mark)
            return True
        return False

    # --------------------------------------------------------------- images
    def insert_image(self, path: str) -> bool:
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        except Exception:
            return False
        return self.insert_pixbuf(pixbuf)

    def insert_pixbuf(
        self, pixbuf: GdkPixbuf.Pixbuf | None, caption: str | None = None
    ) -> bool:
        """Insert a pixbuf at the cursor; optionally add an italic caption line."""
        if pixbuf is None:
            return False
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        caption_text = " ".join(str(caption or "").split())
        buffer.begin_user_action()
        try:
            if cursor.get_line_offset() > 0 and self._line_text(cursor.get_line()).strip():
                buffer.insert(cursor, "\n")
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
            offset = cursor.get_offset()
            self._insert_pixbuf_at(offset, pixbuf)
            buffer.insert(buffer.get_iter_at_offset(offset + 1), "\n")
            cursor_offset = offset + 2
            if caption_text:
                buffer.insert(buffer.get_iter_at_offset(cursor_offset), caption_text)
                start = buffer.get_iter_at_offset(cursor_offset)
                end = buffer.get_iter_at_offset(cursor_offset + len(caption_text))
                tag = self.ensure_tag("style-caption")
                if tag is not None:
                    buffer.apply_tag(tag, start, end)
                buffer.insert(buffer.get_iter_at_offset(cursor_offset + len(caption_text)), "\n")
                cursor_offset += len(caption_text) + 1
            buffer.place_cursor(buffer.get_iter_at_offset(cursor_offset))
        finally:
            buffer.end_user_action()
        self._queue_state()
        return True

    # --------------------------------------------------------------- tables
    def insert_table(
        self,
        rows: int = 3,
        cols: int = 3,
        data: list[list[str]] | None = None,
        header: bool = True,
    ) -> str:
        rows = max(1, min(60, int(rows)))
        cols = max(1, min(16, int(cols)))
        if data:
            rows = len(data)
            cols = max(len(row) for row in data)
        else:
            data = []
            for r in range(rows):
                row = []
                for c in range(cols):
                    if header and r == 0:
                        row.append(f"Header {c + 1}")
                    else:
                        row.append("")
                data.append(row)
        clean = [
            [(str(cell).replace("\t", " ").replace("\n", " ")) for cell in row]
            + [""] * (cols - len(row))
            for row in data
        ]
        table_id = uuid.uuid4().hex[:10]
        text = "\n".join("\t".join(row) for row in clean)
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        buffer.begin_user_action()
        try:
            if cursor.get_line_offset() > 0 and self._line_text(cursor.get_line()).strip():
                buffer.insert(cursor, "\n")
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
            start_offset = cursor.get_offset()
            buffer.insert(cursor, text + "\n")
            start = buffer.get_iter_at_offset(start_offset)
            end = buffer.get_iter_at_offset(start_offset + len(text) + 1)
            tag_name = f"table:{table_id}"
            self._apply_tag(tag_name, start, end)
            header_start = buffer.get_iter_at_offset(start_offset)
            header_end = header_start.copy()
            header_end.forward_to_line_end()
            if header:
                self._apply_tag("table-header", header_start, header_end)
            buffer.place_cursor(buffer.get_iter_at_offset(start_offset))
        finally:
            buffer.end_user_action()
        if self.document is not None:
            self.document.tables[table_id] = {
                "rows": rows,
                "cols": cols,
                "header": bool(header),
                "data": clean,
            }
        else:
            if not hasattr(self, "_local_tables"):
                self._local_tables = {}
            self._local_tables[table_id] = {
                "rows": rows,
                "cols": cols,
                "header": bool(header),
                "data": clean,
            }
        self._queue_state()
        return table_id

    def _table_tags(self):
        return self._tags_with_prefix("table:")

    def find_table_at_cursor(self) -> dict | None:
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        line = cursor.get_line()
        table_tag = None
        for tag in iter_at_line(buffer, line).get_tags():
            if (tag.get_property("name") or "").startswith("table:"):
                table_tag = tag
                break
        if table_tag is None:
            return None
        name = table_tag.get_property("name")
        table_id = name.split(":", 1)[1]
        # Walk to the first/last line carrying the tag.
        first_line = line
        while first_line > 0:
            prev = iter_at_line(buffer, first_line - 1)
            if table_tag in prev.get_tags():
                first_line -= 1
            else:
                break
        last_line = line
        while last_line < buffer.get_line_count() - 1:
            nxt = iter_at_line(buffer, last_line + 1)
            if table_tag in nxt.get_tags():
                last_line += 1
            else:
                break
        start = iter_at_line(buffer, first_line)
        end = iter_at_line(buffer, last_line)
        end.forward_to_line_end()
        if not end.is_end():
            end.forward_char()
        text = buffer.get_text(start, end, False).rstrip("\n")
        parsed = [row.split("\t") for row in text.split("\n")]
        meta = None
        if self.document is not None:
            meta = self.document.tables.get(table_id)
        elif hasattr(self, "_local_tables"):
            meta = self._local_tables.get(table_id)
        if meta is None:
            meta = {
                "rows": len(parsed),
                "cols": max((len(row) for row in parsed), default=1),
                "header": True,
                "data": parsed,
            }
        return {
            "id": table_id,
            "tag": table_tag,
            "start": start,
            "end": end,
            "lines": (first_line, last_line),
            "data": [row[:] for row in meta.get("data", parsed)],
            "header": bool(meta.get("header", True)),
            "rows": int(meta.get("rows", len(parsed))),
            "cols": int(meta.get("cols", max((len(r) for r in parsed), default=1))),
        }

    def update_table(
        self, table_id: str, data: list[list[str]], header: bool = True
    ) -> bool:
        table = self.find_table_at_cursor()
        if table is None or table["id"] != table_id:
            # Locate by tag name anywhere in the buffer.
            target = self.buffer.get_tag_table().lookup(f"table:{table_id}")
            if target is None:
                return False
            it = self.buffer.get_start_iter()
            while not it.is_end() and target not in it.get_tags():
                if not it.forward_to_tag_toggle(target):
                    break
            if target not in it.get_tags():
                return False
            line = it.get_line()
            self.buffer.place_cursor(it)
            table = self.find_table_at_cursor()
            if table is None:
                return False
        rows = len(data)
        cols = max((len(row) for row in data), default=1)
        clean = [
            [str(cell).replace("\t", " ").replace("\n", " ") for cell in row]
            + [""] * (cols - len(row))
            for row in data
        ]
        text = "\n".join("\t".join(row) for row in clean) + "\n"
        buffer = self.buffer
        start, end = table["start"], table["end"]
        buffer.begin_user_action()
        try:
            buffer.delete(start, end)
            start = iter_at_line(buffer, table["lines"][0])
            start_offset = start.get_offset()
            buffer.insert(start, text)
            new_start = buffer.get_iter_at_offset(start_offset)
            new_end = buffer.get_iter_at_offset(start_offset + len(text))
            self._apply_tag(f"table:{table_id}", new_start, new_end)
            if header:
                hstart = buffer.get_iter_at_offset(start_offset)
                hend = hstart.copy()
                hend.forward_to_line_end()
                self._apply_tag("table-header", hstart, hend)
            buffer.place_cursor(buffer.get_iter_at_offset(start_offset))
        finally:
            buffer.end_user_action()
        if self.document is not None:
            self.document.tables[table_id] = {
                "rows": rows,
                "cols": cols,
                "header": bool(header),
                "data": clean,
            }
        elif hasattr(self, "_local_tables"):
            self._local_tables[table_id] = {
                "rows": rows,
                "cols": cols,
                "header": bool(header),
                "data": clean,
            }
        self._queue_state()
        return True

    # ---------------------------------------------------------------- links
    def insert_link(self, url: str, text: str | None = None) -> None:
        if not url:
            return
        buffer = self.buffer
        bounds = buffer.get_selection_bounds()
        buffer.begin_user_action()
        try:
            if bounds:
                start, end = bounds
                for tag in self._tags_with_prefix("link:"):
                    buffer.remove_tag(tag, start, end)
                self._apply_tag(f"link:{url}", start, end)
            else:
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
                insert_text = text or url
                buffer.insert(cursor, insert_text)
                start = buffer.get_iter_at_offset(cursor.get_offset())
                end = buffer.get_iter_at_offset(cursor.get_offset() + len(insert_text))
                for tag in self._tags_with_prefix("link:"):
                    buffer.remove_tag(tag, start, end)
                self._apply_tag(f"link:{url}", start, end)
                buffer.place_cursor(end)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def link_at_iter(self, it) -> str | None:
        for tag in it.get_tags():
            name = tag.get_property("name") or ""
            if name.startswith("link:"):
                return name[5:]
        return None

    def _open_link_at_iter(self, it) -> bool:
        url = self.link_at_iter(it)
        if not url:
            return False
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
        except Exception:
            return False
        return True

    def remove_link(self) -> None:
        buffer = self.buffer
        start, end, has_selection = self._target_range()
        if not has_selection:
            cursor = buffer.get_iter_at_mark(buffer.get_insert())
            # Expand to the current link run.
            left = cursor.copy()
            while not left.is_start():
                probe = left.copy()
                probe.backward_char()
                if not self.link_at_iter(probe):
                    break
                left = probe
            right = cursor.copy()
            while not right.is_end():
                probe = right.copy()
                probe.forward_char()
                if not self.link_at_iter(probe):
                    break
                right = probe
            start, end = left, right
        buffer.begin_user_action()
        try:
            for tag in self._tags_with_prefix("link:"):
                buffer.remove_tag(tag, start, end)
        finally:
            buffer.end_user_action()
        self._queue_state()

    # --------------------------------------------------------------- blocks
    def _ensure_block_start(self) -> None:
        buffer = self.buffer
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        if cursor.get_line_offset() > 0 and self._line_text(cursor.get_line()).strip():
            buffer.insert(cursor, "\n")

    def insert_hr(self) -> None:
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            self._ensure_block_start()
            cursor = buffer.get_iter_at_mark(buffer.get_insert())
            start_offset = cursor.get_offset()
            buffer.insert(cursor, "─" * 46 + "\n")
            start = buffer.get_iter_at_offset(start_offset)
            end = start.copy()
            end.forward_to_line_end()
            self._apply_tag("hr", start, end)
            buffer.place_cursor(buffer.get_iter_at_offset(start_offset + 47))
        finally:
            buffer.end_user_action()
        self._queue_state()

    def insert_pagebreak(self) -> None:
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            self._ensure_block_start()
            cursor = buffer.get_iter_at_mark(buffer.get_insert())
            start_offset = cursor.get_offset()
            line = "· " * 26
            buffer.insert(cursor, line + "\n")
            start = buffer.get_iter_at_offset(start_offset)
            end = start.copy()
            end.forward_to_line_end()
            self._apply_tag("pagebreak", start, end)
            buffer.place_cursor(buffer.get_iter_at_offset(start_offset + len(line) + 1))
        finally:
            buffer.end_user_action()
        self._queue_state()

    def insert_plain_text(self, text: str) -> None:
        buffer = self.buffer
        buffer.begin_user_action()
        try:
            buffer.delete_selection(False, True)
            buffer.insert_at_cursor(text)
        finally:
            buffer.end_user_action()
        self._queue_state()

    def insert_special_char(self, char: str) -> None:
        self.insert_plain_text(char)

    def insert_datetime(self, fmt: str = "%B %d, %Y") -> None:
        self.insert_plain_text(datetime.datetime.now().strftime(fmt))

    # ------------------------------------------------------------- clearing
    def clear_formatting(self, keep_style: bool = False) -> None:
        buffer = self.buffer
        lines = self._selected_lines()
        start, end = self._lines_range(lines)
        if start is None:
            return
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        style = "style-normal"
        align = "align-left"
        for tag in cursor.get_tags():
            name = tag.get_property("name") or ""
            if name in STYLE_TAGS:
                style = name
            elif name in ALIGN_TAGS:
                align = name
        mark = self._cursor_mark()
        buffer.begin_user_action()
        try:
            for line in reversed(lines):
                self._remove_list_line(line)
            start, end = self._lines_range(lines)
            buffer.remove_all_tags(start, end)
            if keep_style:
                self._apply_tag(style, start, end)
                self._apply_tag(align, start, end)
        finally:
            buffer.end_user_action()
        self.clear_pending_styles()
        self._restore_cursor(mark)
        self._queue_state()

    # ---------------------------------------------------------- smart typing
    def _handle_smart_typing(self, keyval, shift: bool) -> bool:
        if not getattr(self, "smart_quotes", False):
            return False
        buffer = self.buffer
        if keyval not in (Gdk.KEY_quotedbl, Gdk.KEY_apostrophe, Gdk.KEY_minus, Gdk.KEY_period):
            return False
        bounds = buffer.get_selection_bounds()
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        prev_char = ""
        next_char = ""
        probe = cursor.copy()
        if probe.backward_char():
            prev_char = probe.get_char()
        probe = cursor.copy()
        if not probe.is_end():
            next_char = probe.get_char()

        replacement = None
        delete_count = 0
        if keyval == Gdk.KEY_quotedbl:
            if not prev_char or prev_char.isspace() or prev_char in "([{<—–-":
                replacement = "“"
            else:
                replacement = "”"
        elif keyval == Gdk.KEY_apostrophe:
            if prev_char.isalnum() and (not next_char or next_char.isalnum()):
                replacement = "’"
            elif prev_char.isalnum() or prev_char in ")]}>":
                replacement = "’"
            elif not prev_char or prev_char.isspace() or prev_char in "([{<—–-":
                replacement = "‘"
            else:
                replacement = "’"
        elif keyval == Gdk.KEY_minus:
            if prev_char == "-":
                before = cursor.copy()
                before.backward_char()
                if before.backward_char() and before.get_char() == "-":
                    return False
                replacement = "—"
                delete_count = 1
        elif keyval == Gdk.KEY_period:
            if prev_char == ".":
                before = cursor.copy()
                before.backward_char()
                if before.backward_char() and before.get_char() == ".":
                    replacement = "…"
                    delete_count = 2

        if replacement is None:
            return False
        buffer.begin_user_action()
        try:
            if bounds:
                buffer.delete_selection(False, True)
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
            if delete_count:
                start = cursor.copy()
                start.backward_chars(delete_count)
                buffer.delete(start, cursor)
                cursor = buffer.get_iter_at_mark(buffer.get_insert())
            buffer.insert(cursor, replacement)
        finally:
            buffer.end_user_action()
        return True
