"""Importers: HTML, Markdown, plain text and Office documents → FanWord runs."""

from __future__ import annotations

import html as html_lib
import re
import uuid
from html.parser import HTMLParser
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf

from .editor_core import iter_at_line
from .exporters import ConversionError, _libreoffice, _pandoc, convert_office_to_html
from .model import (
    Document,
    apply_loaded_metadata,
    load_native,
    new_document,
    pixbuf_from_base64,
    pixbuf_to_base64,
)

HEADINGS = {f"h{i}": f"style-h{i}" for i in range(1, 7)}
BLOCK_TAGS = {
    "p",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "blockquote",
    "pre",
    "li",
    "ul",
    "ol",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "td",
    "th",
    "section",
    "article",
    "header",
    "footer",
    "main",
    "aside",
    "figure",
    "figcaption",
    "center",
    "dl",
    "dt",
    "dd",
}
INLINE_TAGS = {
    "b": {"bold"},
    "strong": {"bold"},
    "i": {"italic"},
    "em": {"italic"},
    "cite": {"italic"},
    "var": {"italic"},
    "u": {"underline"},
    "ins": {"underline"},
    "s": {"strikethrough"},
    "strike": {"strikethrough"},
    "del": {"strikethrough"},
    "sup": {"superscript"},
    "sub": {"subscript"},
    "smallcaps": {"smallcaps"},
    "code": {"code"},
    "kbd": {"code"},
    "samp": {"code"},
    "tt": {"code"},
    "mark": {"bg:#ffe27a"},
    "small": {"size:9"},
}
ALIGN_MAP = {
    "left": "align-left",
    "start": "align-left",
    "center": "align-center",
    "right": "align-right",
    "end": "align-right",
    "justify": "align-justify",
}
BULLETS = ["•", "◦", "▪"]


def color_to_hex(value: str) -> str | None:
    value = (value or "").strip()
    if not value or value in ("transparent", "inherit", "initial", "none"):
        return None
    rgba = Gdk.RGBA()
    try:
        if not rgba.parse(value):
            return None
    except Exception:
        return None
    if rgba.alpha < 0.05:
        return None
    r, g, b = (max(0, min(255, round(c * 255))) for c in (rgba.red, rgba.green, rgba.blue))
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_css_size(value: str) -> float | None:
    value = (value or "").strip().lower()
    match = re.match(r"([\d.]+)\s*(pt|px|em|rem|%|cm|mm|in)?", value)
    if not match:
        return None
    try:
        number = float(match.group(1))
    except ValueError:
        return None
    unit = match.group(2) or "pt"
    if unit == "px":
        number *= 0.75
    elif unit in ("em", "rem"):
        number *= 11.0
    elif unit == "%":
        number *= 0.11
    elif unit == "cm":
        number *= 28.3465
    elif unit == "mm":
        number *= 2.83465
    elif unit == "in":
        number *= 72.0
    if number <= 0:
        return None
    return max(6.0, min(96.0, number))


def parse_style(style: str | None) -> set[str]:
    tags: set[str] = set()
    if not style:
        return tags
    for declaration in style.split(";"):
        if ":" not in declaration:
            continue
        prop, value = declaration.split(":", 1)
        prop = prop.strip().lower()
        value = value.strip().lower()
        if not value:
            continue
        if prop == "text-align":
            mapped = ALIGN_MAP.get(value)
            if mapped:
                tags.add(mapped)
        elif prop == "font-weight":
            if value in ("bold", "bolder") or (value.isdigit() and int(value) >= 600):
                tags.add("bold")
        elif prop == "font-style":
            if value in ("italic", "oblique"):
                tags.add("italic")
        elif prop in ("text-decoration", "text-decoration-line"):
            if "underline" in value:
                tags.add("underline")
            if "line-through" in value:
                tags.add("strikethrough")
        elif prop == "color":
            hexed = color_to_hex(value)
            if hexed:
                tags.add(f"fg:{hexed}")
        elif prop == "background-color" or prop == "background":
            hexed = color_to_hex(value)
            if hexed:
                tags.add(f"bg:{hexed}")
        elif prop == "font-size":
            size = parse_css_size(value)
            if size is not None:
                tags.add(f"size:{size:g}")
        elif prop == "font-family":
            family = value.split(",")[0].strip().strip("'\"")
            if family and family not in ("inherit", "initial"):
                tags.add(f"font:{family}")
        elif prop == "font-variant":
            if "small-caps" in value:
                tags.add("smallcaps")
    return tags


def _load_image(src: str, base_dir: str | None = None) -> str | None:
    """Return PNG base64 for an <img> source, or None."""
    src = (src or "").strip()
    if not src:
        return None
    pixbuf = None
    if src.startswith("data:"):
        match = re.match(r"data:([^;,]+)?(;base64)?,(.*)", src, re.DOTALL)
        if not match:
            return None
        payload = match.group(3)
        try:
            if match.group(2):
                import base64

                raw = base64.b64decode(payload)
            else:
                from urllib.parse import unquote_to_bytes

                raw = unquote_to_bytes(payload)
            loader = GdkPixbuf.PixbufLoader()
            loader.write(raw)
            loader.close()
            pixbuf = loader.get_pixbuf()
        except Exception:
            return None
        if pixbuf is None:
            return None
    else:
        if base_dir is None:
            return None
        from urllib.parse import unquote

        path = Path(unquote(src))
        if not path.is_absolute():
            path = Path(base_dir) / path
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
        except Exception:
            return None
    try:
        try:
            oriented = pixbuf.apply_embedded_orientation()
            if oriented is not None:
                pixbuf = oriented
        except Exception:
            pass
        width, height = pixbuf.get_width(), pixbuf.get_height()
        max_w = 1400
        if width > max_w:
            pixbuf = pixbuf.scale_simple(max_w, int(height * max_w / width), GdkPixbuf.InterpType.BILINEAR)
        return pixbuf_to_base64(pixbuf) or None
    except Exception:
        return None


class _HTMLToRuns(HTMLParser):
    def __init__(self, base_dir: str | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.base_dir = base_dir
        self.runs: list[dict] = []
        self.tables: dict[str, dict] = {}
        self.title_parts: list[str] = []
        self._in_title = False
        self._skip_depth = 0
        self._block_stack: list[dict] = []
        self._inline_stack: list[dict] = []
        self._pre_depth = 0
        self._pending_newline = False
        self._list_stack: list[dict] = []
        self._table_depth = 0
        self._table_rows: list[list[str]] = []
        self._table_row: list[str] | None = None
        self._table_cell: list[str] | None = None
        self._table_header_row = False
        self._table_first_row = True
        self._first_pre_chunk = False

    # ------------------------------------------------------------ emission
    def _append(self, run: dict) -> None:
        run.setdefault("type", "text")
        if (
            run.get("type") == "text"
            and self.runs
            and self.runs[-1].get("type") == "text"
            and self.runs[-1].get("tags") == run.get("tags")
        ):
            self.runs[-1]["text"] += run["text"]
        else:
            self.runs.append(run)

    def _tags(self) -> list[str]:
        found: set[str] = set()
        for context in self._block_stack:
            found |= context["tags"]
        for context in self._inline_stack:
            found |= context["tags"]
        return sorted(found)

    def _at_line_start(self) -> bool:
        if not self.runs:
            return True
        last = self.runs[-1]
        return last.get("type") == "text" and last["text"].endswith("\n")

    def _flush_break(self) -> None:
        if not self._pending_newline:
            return
        self._pending_newline = False
        while self.runs and self.runs[-1].get("type") == "text" and not self.runs[-1]["text"]:
            self.runs.pop()
        if not self.runs:
            return
        last = self.runs[-1]
        if last.get("type") == "text":
            last["text"] = last["text"].rstrip(" ")
            if last["text"].endswith("\n"):
                return
            if not last["text"]:
                self.runs.pop()
                self._flush_break()
                return
        self._append({"text": "\n", "tags": []})

    def _block_end(self) -> None:
        if self._pre_depth:
            self._pending_newline = True
        else:
            self._pending_newline = True

    # -------------------------------------------------------------- parsing
    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        attr = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("script", "style", "head", "meta", "link", "title"):
            if tag == "title":
                self._in_title = True
            elif tag in ("script", "style"):
                self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._in_title = True
            return

        if self._table_depth and tag not in ("table",):
            if tag == "tr":
                if self._table_row is not None:
                    self._close_row()
                self._table_row = []
                self._table_first_row = len(self._table_rows) == 0
                self._table_header_row = False
                return
            if tag in ("td", "th"):
                if self._table_row is None:
                    self._table_row = []
                self._table_cell = []
                if tag == "th":
                    self._table_header_row = True
                return
            if tag in ("br", "p", "div"):
                if self._table_cell is not None:
                    self._table_cell.append(" ")
                return
            if tag == "img":
                return
            if tag == "table":
                self._table_depth += 1
                return

        if tag == "table":
            self._flush_break()
            self._table_depth = 1
            self._table_rows = []
            self._table_row = None
            self._table_cell = None
            self._table_header_row = False
            self._table_first_row = True
            return
        if tag in ("thead", "tbody", "tfoot", "colgroup", "col"):
            return

        if tag == "br":
            self._hard_break()
            return
        if tag == "hr":
            self._flush_break()
            self._append({"text": "─" * 46 + "\n", "tags": ["hr"]})
            self._pending_newline = False
            return
        if tag == "img":
            self._insert_image(attr)
            return

        extra = parse_style(attr.get("style"))
        align_attr = ALIGN_MAP.get((attr.get("align") or "").lower())
        if align_attr:
            extra.add(align_attr)

        if tag == "a":
            href = attr.get("href", "").strip()
            if href and not href.lower().startswith(("javascript:", "#")):
                self._inline_stack.append({"tag": "a", "tags": {f"link:{href}"}})
            else:
                self._inline_stack.append({"tag": "a", "tags": set()})
            return
        if tag == "span" or tag == "font":
            if tag == "font":
                if attr.get("color"):
                    hexed = color_to_hex(attr["color"])
                    if hexed:
                        extra.add(f"fg:{hexed}")
                if attr.get("face"):
                    extra.add(f"font:{attr['face'].split(',')[0].strip()}")
            self._inline_stack.append({"tag": tag, "tags": extra})
            return
        if tag in INLINE_TAGS:
            self._inline_stack.append({"tag": tag, "tags": set(INLINE_TAGS[tag]) | extra})
            return

        if tag in ("ul", "ol"):
            self._flush_break()
            depth = len(self._list_stack)
            self._list_stack.append({"kind": "bullet" if tag == "ul" else "number", "counter": 0, "depth": depth})
            return
        if tag == "li":
            self._flush_break()
            if self._list_stack:
                top = self._list_stack[-1]
                top["counter"] += 1
                depth = min(2, top["depth"])
                if top["kind"] == "bullet":
                    tag_name = f"list-bullet-{depth}"
                    prefix = BULLETS[depth] + "  "
                else:
                    tag_name = f"list-number-{depth}"
                    prefix = f"{top['counter']}.  "
            else:
                tag_name = "list-bullet-0"
                prefix = "•  "
            extra.add(tag_name)
            self._block_stack.append({"tag": "li", "tags": extra})
            self._flush_break()
            self._append({"text": prefix, "tags": self._tags()})
            return
        if tag in ("p", "div") and not extra:
            # Lightweight block boundary without paragraph styling.
            self._block_stack.append({"tag": tag, "tags": set()})
            return
        if tag in HEADINGS:
            extra.add(HEADINGS[tag])
        elif tag == "blockquote":
            extra.add("style-quote")
        elif tag == "pre":
            extra.add("style-codeblock")
            self._pre_depth += 1
            self._first_pre_chunk = True
        elif tag == "figcaption":
            extra.add("style-caption")

        if tag in BLOCK_TAGS:
            self._block_stack.append({"tag": tag, "tags": extra})
        else:
            self._inline_stack.append({"tag": tag, "tags": extra})

    def handle_startendtag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in ("img", "br", "hr", "meta", "link", "input", "col"):
            self.handle_starttag(tag, attrs)
            return
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
            return
        if tag in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag in ("head", "meta", "link"):
            return
        if self._skip_depth:
            return

        if self._table_depth:
            if tag in ("td", "th"):
                self._close_cell()
                return
            if tag == "tr":
                self._close_row()
                return
            if tag == "table":
                self._table_depth -= 1
                if self._table_depth == 0:
                    self._finalize_table()
                return
            if tag in ("thead", "tbody", "tfoot"):
                return

        if tag in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            self._block_end()
            return
        if tag == "li":
            self._pop_context("li", block=True)
            return
        if tag == "a":
            self._pop_context("a", block=False)
            return
        if tag in ("span", "font"):
            self._pop_context(tag, block=False)
            return
        if tag in INLINE_TAGS:
            self._pop_context(tag, block=False)
            return
        if tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)
            self._pop_context("pre", block=True)
            return
        if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "center", "figcaption", "figure"):
            self._pop_context(tag, block=True)
            return

    def _pop_context(self, tag: str, block: bool) -> None:
        stack = self._block_stack if block else self._inline_stack
        for index in range(len(stack) - 1, -1, -1):
            if stack[index]["tag"] == tag:
                del stack[index:]
                if block:
                    self._block_end()
                return

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._skip_depth:
            return
        if self._table_depth:
            if self._table_cell is not None:
                if self._table_cell:
                    self._table_cell.append(data)
                else:
                    text = data.lstrip() if not self.runs and self._table_first_row else data
                    self._table_cell.append(data)
            return
        if self._pre_depth:
            if self._first_pre_chunk:
                self._first_pre_chunk = False
                if data.startswith("\n"):
                    data = data[1:]
            if not data:
                return
            self._flush_break()
            tags = self._tags()
            parts = data.split("\n")
            for index, part in enumerate(parts):
                if part:
                    self._append({"text": part, "tags": tags})
                if index < len(parts) - 1:
                    self._append({"text": "\n", "tags": tags})
            return

        text = re.sub(r"\s+", " ", data)
        if not text:
            return
        if self._pending_newline and not text.strip():
            return
        if text == " " and self._at_line_start():
            return
        self._flush_break()
        if text.startswith(" ") and (not self.runs or (self.runs[-1].get("type") == "text" and self.runs[-1]["text"].endswith(("\n", " ")))):
            text = text.lstrip(" ")
        if not text:
            return
        self._append({"text": text, "tags": self._tags()})

    # ------------------------------------------------------------- helpers
    def _hard_break(self) -> None:
        self._flush_break()
        while self.runs and self.runs[-1].get("type") == "text" and not self.runs[-1]["text"]:
            self.runs.pop()
        if self.runs and self.runs[-1].get("type") == "text":
            self.runs[-1]["text"] = self.runs[-1]["text"].rstrip(" ")
        self._append({"text": "\n", "tags": []})

    def _insert_image(self, attr: dict) -> None:
        data = _load_image(attr.get("src", ""), self.base_dir)
        if not data:
            return
        self._flush_break()
        if self.runs and not self._at_line_start():
            self._append({"text": "\n", "tags": []})
        self.runs.append({"type": "image", "data": data})
        self._append({"text": "\n", "tags": []})
        self._pending_newline = False

    def _close_cell(self) -> None:
        if self._table_cell is None:
            return
        text = "".join(self._table_cell)
        text = re.sub(r"\s+", " ", text).strip()
        if self._table_row is None:
            self._table_row = []
        self._table_row.append(text)
        if self._table_header_row and len(self._table_row) == 1:
            self._table_header_row = True
        self._table_cell = None

    def _close_row(self) -> None:
        self._close_cell()
        if self._table_row is not None:
            if any(str(cell).strip() for cell in self._table_row) or len(self._table_row) > 1:
                self._table_rows.append(self._table_row)
            self._table_row = None

    def _finalize_table(self) -> None:
        self._close_row()
        rows = self._table_rows or [[""]]
        # Drop fully empty trailing rows produced by pretty-printed HTML.
        while len(rows) > 1 and not any(str(c).strip() for c in rows[-1]):
            rows.pop()
        cols = max((len(r) for r in rows), default=1)
        rows = [[str(c) for c in r] + [""] * (cols - len(r)) for r in rows]
        table_id = uuid.uuid4().hex[:10]
        tag_name = f"table:{table_id}"
        header = True
        lines = ["\t".join(r) for r in rows]
        text = "\n".join(lines) + "\n"
        if header:
            self._append({"text": lines[0] + "\n", "tags": [tag_name, "table-header"]})
            rest = "\n".join(lines[1:]) + ("\n" if len(lines) > 1 else "")
            if rest:
                self._append({"text": rest, "tags": [tag_name]})
        else:
            self._append({"text": text, "tags": [tag_name]})
        self.tables[table_id] = {
            "rows": len(rows),
            "cols": cols,
            "header": header,
            "data": rows,
        }
        self._table_rows = []
        self._table_row = None
        self._table_cell = None
        self._pending_newline = False


def _clean_runs(runs: list[dict]) -> list[dict]:
    cleaned: list[dict] = []
    for run in runs:
        if run.get("type") == "text":
            if not run.get("text"):
                continue
            if cleaned and cleaned[-1].get("type") == "text" and cleaned[-1].get("tags") == run.get("tags"):
                cleaned[-1]["text"] += run["text"]
            else:
                cleaned.append({"type": "text", "text": run["text"], "tags": list(run.get("tags", []))})
        else:
            cleaned.append(run)
    # Trim leading newlines.
    while cleaned and cleaned[0].get("type") == "text":
        cleaned[0]["text"] = cleaned[0]["text"].lstrip("\n")
        if cleaned[0]["text"]:
            break
        cleaned.pop(0)
    # Trim trailing whitespace unless the trailing content is a table.
    while cleaned and cleaned[-1].get("type") == "text":
        last = cleaned[-1]
        if any(tag.startswith("table:") for tag in last.get("tags", [])):
            break
        last["text"] = last["text"].rstrip("\n ")
        if last["text"]:
            break
        cleaned.pop()
    return cleaned


def import_html(html_text: str, base_dir: str | None = None) -> dict:
    parser = _HTMLToRuns(base_dir)
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        pass
    runs = _clean_runs(parser.runs)
    title = re.sub(r"\s+", " ", "".join(parser.title_parts)).strip()
    return {"runs": runs, "tables": parser.tables, "title": title or None}


# ================================================================== Markdown
def _md_inline(text: str) -> str:
    text = html_lib.escape(text, quote=False)
    tokens: list[str] = []

    def stash(value: str) -> str:
        tokens.append(value)
        return f"\x00{len(tokens) - 1}\x00"

    text = re.sub(r"`([^`]+)`", lambda m: stash(f"<code>{m.group(1)}</code>"), text)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)",
        lambda m: stash(f'<img src="{m.group(2)}" alt="{m.group(1)}">'),
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)",
        lambda m: stash(f'<a href="{m.group(2)}">{m.group(1)}</a>'),
        text,
    )
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__(.+?)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", text)
    text = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<em>\1</em>", text)
    text = re.sub(r"~~(.+?)~~", r"<del>\1</del>", text)
    text = re.sub(r"  \n", "<br>\n", text)
    for index, value in enumerate(tokens):
        text = text.replace(f"\x00{index}\x00", value)
    return text


def markdown_to_html(md: str) -> str:
    """Small dependency-free Markdown subset → HTML (fallback when Pandoc is absent)."""
    lines = md.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    paragraph: list[str] = []
    list_stack: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            out.append("<p>" + _md_inline("\n".join(paragraph)) + "</p>")
            paragraph.clear()

    def close_lists(to_depth: int = 0) -> None:
        while len(list_stack) > to_depth:
            out.append(f"</{list_stack.pop()}>")

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence = stripped[:3]
            flush_paragraph()
            close_lists()
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                code.append(lines[i])
                i += 1
            out.append("<pre><code>" + html_lib.escape("\n".join(code)) + "</code></pre>")
            i += 1
            continue

        if not stripped:
            flush_paragraph()
            i += 1
            continue

        match = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", stripped)
        if match:
            flush_paragraph()
            close_lists()
            level = len(match.group(1))
            out.append(f"<h{level}>{_md_inline(match.group(2))}</h{level}>")
            i += 1
            continue

        if re.match(r"^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$", stripped):
            flush_paragraph()
            close_lists()
            out.append("<hr>")
            i += 1
            continue

        # Pipe tables
        if "|" in stripped and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$", lines[i + 1]):
            flush_paragraph()
            close_lists()

            def cells(row: str) -> list[str]:
                row = row.strip()
                if row.startswith("|"):
                    row = row[1:]
                if row.endswith("|"):
                    row = row[:-1]
                return [c.strip() for c in row.split("|")]

            rows = [cells(stripped)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i].strip()))
                i += 1
            cols = max(len(r) for r in rows)
            table = ["<table><thead><tr>"]
            head = rows[0] + [""] * (cols - len(rows[0]))
            table.extend(f"<th>{_md_inline(c)}</th>" for c in head[:cols])
            table.append("</tr></thead><tbody>")
            for row in rows[1:]:
                row = row + [""] * (cols - len(row))
                table.append("<tr>" + "".join(f"<td>{_md_inline(c)}</td>" for c in row[:cols]) + "</tr>")
            table.append("</tbody></table>")
            out.append("".join(table))
            continue

        if stripped.startswith(">"):
            flush_paragraph()
            close_lists()
            quoted: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quoted.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote><p>" + _md_inline("\n".join(quoted)) + "</p></blockquote>")
            continue

        list_match = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if list_match:
            flush_paragraph()
            indent = len(list_match.group(1).replace("\t", "    "))
            depth = min(3, indent // 2 + 1)
            kind = "ol" if list_match.group(2)[0].isdigit() else "ul"
            while len(list_stack) > depth:
                out.append(f"</{list_stack.pop()}>")
            while len(list_stack) < depth:
                out.append(f"<{kind}>")
                list_stack.append(kind)
            out.append(f"<li>{_md_inline(list_match.group(3))}</li>")
            i += 1
            continue

        close_lists()
        paragraph.append(line)
        i += 1

    flush_paragraph()
    close_lists()
    return "<html><body>\n" + "\n".join(out) + "\n</body></html>"


# ================================================================== dispatch
SUPPORTED_IMPORT = {
    ".fanword",
    ".txt",
    ".text",
    ".md",
    ".markdown",
    ".html",
    ".htm",
    ".docx",
    ".odt",
    ".rtf",
    ".doc",
    ".wps",
    ".epub",
}

OPEN_FILTERS = [
    ("FanWord documents", ["*.fanword"]),
    ("Documents", ["*.fanword", "*.docx", "*.odt", "*.rtf", "*.doc", "*.html", "*.htm", "*.md", "*.markdown", "*.txt"]),
    ("All files", ["*"]),
]


def import_document(path: str | Path) -> tuple[Document, list[dict], dict[str, dict]]:
    """Load any supported file as (Document, runs, tables).

    Foreign formats are imported into an unsaved native document so saving
    never overwrites the original file with JSON.
    """
    source = Path(path).expanduser()
    if not source.exists():
        raise ConversionError(f"File not found:\n{source}")
    ext = source.suffix.lower()
    if ext == ".fanword":
        document, runs, images = load_native(source)
        # Older files may carry a separate images list.
        for image in images:
            if isinstance(image, dict) and image.get("data"):
                entry = {"type": "image", "data": image["data"]}
                if image.get("width") is not None:
                    entry["width"] = image["width"]
                if image.get("height") is not None:
                    entry["height"] = image["height"]
                runs.append(entry)
        return document, runs, document.tables

    if ext in (".txt", ".text", ".log", ""):
        try:
            text = source.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = source.read_text(encoding="latin-1")
        document = new_document(None)
        document.metadata["title"] = source.stem
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        runs = [{"text": text, "tags": []}] if text else []
        return document, runs, {}

    document = new_document(None)
    document.metadata["title"] = source.stem
    if ext in (".html", ".htm"):
        html_text = source.read_text(encoding="utf-8", errors="replace")
        base_dir = str(source.parent)
    elif ext in (".md", ".markdown"):
        if _pandoc():
            html_text, base_dir = convert_office_to_html(source)
        else:
            html_text = markdown_to_html(source.read_text(encoding="utf-8", errors="replace"))
            base_dir = str(source.parent)
    elif ext in (".docx", ".odt", ".rtf", ".doc", ".wps", ".epub"):
        html_text, base_dir = convert_office_to_html(source)
    else:
        raise ConversionError(f"Unsupported file type: {ext or 'unknown'}")
    result = import_html(html_text, base_dir)
    runs = result["runs"]
    tables = result["tables"]
    if result.get("title"):
        document.metadata["title"] = result["title"]
    document.metadata["modified"] = document.metadata.get("modified") or ""
    if not runs:
        runs = []
    return document, runs, tables


def apply_document_tables(document: Document, tables: dict) -> None:
    document.tables.update(tables or {})
