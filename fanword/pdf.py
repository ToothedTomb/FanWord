"""Paginated PDF export using Cairo + Pango (no external tools required)."""

from __future__ import annotations

import datetime
import html as html_lib
from pathlib import Path

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, Pango, PangoCairo

from .model import Document, first_tag, page_dimensions, paragraphs
from .themes import LIGHT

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
    "style-codeblock": 10.0,
    "style-quote": 11.5,
}
STYLE_WEIGHTS = {
    "style-title": 800,
    "style-h1": 800,
    "style-h2": 750,
    "style-h3": 700,
    "style-h4": 700,
    "style-h5": 700,
    "style-h6": 700,
    "style-codeblock": 400,
    "style-quote": 400,
}
STYLE_MARGINS = {
    # style: (before, after) in pt
    "style-normal": (0.0, 6.0),
    "style-title": (0.0, 12.0),
    "style-subtitle": (0.0, 12.0),
    "style-h1": (14.0, 8.0),
    "style-h2": (12.0, 6.0),
    "style-h3": (10.0, 5.0),
    "style-h4": (8.0, 4.0),
    "style-h5": (7.0, 3.0),
    "style-h6": (6.0, 2.0),
    "style-quote": (7.0, 9.0),
    "style-codeblock": (8.0, 9.0),
    "style-caption": (2.0, 10.0),
}
STYLE_ORDER = (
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
)
ALIGN_MAP = {
    "align-left": Pango.Alignment.LEFT,
    "align-center": Pango.Alignment.CENTER,
    "align-right": Pango.Alignment.RIGHT,
    "align-justify": Pango.Alignment.LEFT,
}
BODY_FONT = "Georgia"
MONO_FONT = "DejaVu Sans Mono"
SANS_FONT = "DejaVu Sans"


def parse_pf(name: str) -> dict:
    values = {"left": 0.0, "right": 0.0, "first": 0.0, "before": 0.0, "after": 0.0, "spacing": 1.0}
    try:
        parts = name[3:].split(",")
        keys = ["left", "right", "first", "before", "after"]
        for index, key in enumerate(keys):
            if index < len(parts):
                values[key] = float(parts[index])
        if len(parts) > 5:
            values["spacing"] = max(0.6, min(4.0, float(parts[5])))
    except (ValueError, IndexError):
        pass
    return values


def _pango_size(pt: float) -> int:
    return max(1, int(round(pt * Pango.SCALE)))


class _PDFLayout:
    def __init__(
        self,
        buffer,
        document: Document,
        anchor_resolver=None,
        palette: dict | None = None,
        size_resolver=None,
    ):
        self.buffer = buffer
        self.document = document
        self.resolve = anchor_resolver
        self.size_resolver = size_resolver
        self.palette = dict(LIGHT)
        if palette:
            self.palette.update(palette)
        self.page_w, self.page_h = page_dimensions(document.page)
        self.mt = float(document.page.get("margin_top", 72.0))
        self.mb = float(document.page.get("margin_bottom", 72.0))
        self.ml = float(document.page.get("margin_left", 72.0))
        self.mr = float(document.page.get("margin_right", 72.0))
        self.content_w = max(72.0, self.page_w - self.ml - self.mr)
        self.content_h = max(72.0, self.page_h - self.mt - self.mb)
        self.body_top = self.mt
        self.body_bottom = self.page_h - self.mb
        self.pages: list[list[dict]] = []
        self.y = self.body_top
        self.pctx: Pango.Context | None = None
        self.new_page()

    # ------------------------------------------------------------- helpers
    def new_page(self) -> None:
        self.pages.append([])
        self.y = self.body_top

    @property
    def at_top(self) -> bool:
        return self.y <= self.body_top + 0.01

    @property
    def remaining(self) -> float:
        return self.body_bottom - self.y

    def add_op(self, op: dict) -> None:
        self.pages[-1].append(op)

    def make_layout(self, markup: str | None = None, text: str | None = None) -> Pango.Layout:
        layout = Pango.Layout.new(self.pctx)
        if markup is not None:
            try:
                layout.set_markup(markup, -1)
            except Exception:
                layout.set_text(markup, -1)
        else:
            layout.set_text(text or "", -1)
        return layout

    # -------------------------------------------------------------- colors
    def _escape_color(self, value: str | None) -> str | None:
        if not value:
            return None
        value = value.strip()
        if not value.startswith("#") or len(value) not in (4, 7):
            if len(value) == 4:
                value = "#" + "".join(ch * 2 for ch in value[1:])
            else:
                return None
        if len(value) == 4:
            value = "#" + "".join(ch * 2 for ch in value[1:])
        try:
            int(value[1:], 16)
        except ValueError:
            return None
        return value

    # ----------------------------------------------------------- paragraphs
    def _style_of(self, tags: set[str]) -> str:
        for name in STYLE_ORDER:
            if name in tags:
                return name
        return "style-normal"

    def _paragraph_markup(self, segments: list[dict], tags: set[str], style: str, pf: dict | None) -> tuple[str, dict]:
        base_size = STYLE_SIZES.get(style, 11.0)
        base_weight = STYLE_WEIGHTS.get(style, 400)
        base_italic = style in ("style-subtitle", "style-quote", "style-caption")
        base_family = MONO_FONT if style == "style-codeblock" else BODY_FONT
        ink = self.palette.get("ink", "#1d1d1f")
        dim = self.palette.get("ink_dim", "#6f6e6b")
        code_bg = "#f1f0ed"
        code_ink = "#2a2825"
        accent = self.palette.get("accent", "#3584e4")
        parts: list[str] = []
        for seg in segments:
            if seg.get("type") != "text":
                continue
            text = seg.get("text", "")
            if not text:
                continue
            seg_tags = set(seg.get("tags", []))
            size = base_size
            weight = base_weight
            italic = base_italic
            family = base_family
            fg: str | None = None
            bg: str | None = None
            underline: str | None = None
            strike = False
            rise = 0
            scale = 1.0
            smallcaps = False
            if style == "style-quote":
                fg = dim
            if style == "style-caption":
                fg = dim
            if style == "style-subtitle":
                fg = dim
            if style == "style-codeblock":
                fg = code_ink
            for tag in seg_tags:
                if tag == "bold":
                    weight = max(weight, 700)
                elif tag == "italic":
                    italic = True
                elif tag in ("underline", "double-underline"):
                    underline = "double" if tag == "double-underline" else "single"
                elif tag == "strikethrough":
                    strike = True
                elif tag == "superscript":
                    rise = 6000
                    scale *= 0.72
                elif tag == "subscript":
                    rise = -3000
                    scale *= 0.72
                elif tag == "smallcaps":
                    smallcaps = True
                elif tag == "code":
                    family = MONO_FONT
                    bg = code_bg
                    fg = code_ink
                elif tag.startswith("fg:"):
                    fg = tag[3:]
                elif tag.startswith("bg:"):
                    bg = tag[3:]
                elif tag.startswith("size:"):
                    try:
                        size = max(4.0, min(144.0, float(tag[5:])))
                    except ValueError:
                        pass
                elif tag.startswith("font:"):
                    family = tag[5:]
                elif tag.startswith("link:"):
                    fg = accent
                    underline = "single"
            # Pango markup absolute size attribute is in Pango units (1024/pt).
            attrs = [
                f'size="{int(round(size * scale * 1024))}"',
                f'weight="{int(weight)}"',
            ]
            if italic:
                attrs.append('style="italic"')
            if family:
                escaped_family = html_lib.escape(family, quote=True)
                attrs.append(f'font_family="{escaped_family}"')
            fg = self._escape_color(fg)
            if fg and fg.lower() != ink.lower():
                attrs.append(f'foreground="{fg}"')
            bg = self._escape_color(bg)
            if bg:
                attrs.append(f'background="{bg}"')
            if underline:
                attrs.append(f'underline="{underline}"')
            if strike:
                attrs.append('strikethrough="true"')
            if rise:
                attrs.append(f'rise="{rise}"')
            if smallcaps:
                attrs.append('variant="small-caps"')
            escaped = html_lib.escape(text, quote=False)
            parts.append(f"<span {' '.join(attrs)}>{escaped}</span>")
        markup = "".join(parts) or f'<span size="{int(round(base_size * 1024))}" font_family="{base_family}"> </span>'
        return markup, {"size": base_size, "family": base_family, "italic": base_italic}

    def _paragraph_margins(self, style: str, tags: set[str], pf: dict | None) -> tuple[float, float]:
        before, after = STYLE_MARGINS.get(style, (0.0, 6.0))
        if style.startswith("style-h") and style not in ("style-h1",):
            pass
        if any(tag.startswith("list-") for tag in tags) and style == "style-normal":
            before, after = 0.0, 2.0
        if pf is not None:
            before = pf["before"] * 0.75
            after = pf["after"] * 0.75
        return max(0.0, before), max(0.0, after)

    def _list_indent(self, tags: set[str]) -> tuple[float, float]:
        for tag in tags:
            if tag.startswith("list-bullet-") or tag.startswith("list-number-"):
                try:
                    level = int(tag.rsplit("-", 1)[1])
                except ValueError:
                    level = 0
                left = (34 + level * 24) * 0.75
                return left, -18.0 * 0.75
        return 0.0, 0.0

    def layout_paragraph(
        self,
        par: dict,
        keep_together: bool = False,
        suppress_before: bool = False,
        suppress_after: bool = False,
    ) -> None:
        segments = par.get("segments", [])
        tags = set(par.get("tags", []))
        # Split around images, laying out text chunks and images in order.
        chunk: list[dict] = []
        chunks: list[tuple[str, object]] = []
        for seg in segments:
            if seg.get("type") == "image":
                if chunk:
                    chunks.append(("text", chunk))
                    chunk = []
                chunks.append(("image", seg))
            else:
                chunk.append(seg)
        if chunk or not chunks:
            chunks.append(("text", chunk))
        for kind, payload in chunks:
            if kind == "image":
                if payload is not None:
                    self.layout_image(
                        payload.get("pixbuf") if isinstance(payload, dict) else payload,
                        payload.get("width") if isinstance(payload, dict) else None,
                    )
            else:
                self._layout_text_chunk(
                    payload, tags, keep_together, suppress_before, suppress_after
                )

    def _layout_text_chunk(
        self,
        segments: list[dict],
        tags: set[str],
        keep_together: bool = False,
        suppress_before: bool = False,
        suppress_after: bool = False,
    ) -> None:
        style = self._style_of(tags)
        pf_tag = first_tag(tags, "pf:")
        pf = parse_pf(pf_tag) if pf_tag else None
        is_code = style == "style-codeblock"
        is_quote = style == "style-quote"
        is_list = any(tag.startswith("list-") for tag in tags)

        list_left, list_first = self._list_indent(tags) if is_list else (0.0, 0.0)
        pf_left = pf["left"] * 0.75 if pf else 0.0
        pf_right = pf["right"] * 0.75 if pf else 0.0
        pf_first = pf["first"] * 0.75 if pf else 0.0
        extra_left = 0.0
        pad = 0.0
        if is_quote:
            extra_left += 16.0
        if is_code:
            pad = 8.0
            extra_left += pad
        left_indent = list_left + pf_left + extra_left
        right_indent = pf_right + (pad if is_code else 0.0)
        width = max(60.0, self.content_w - left_indent - right_indent)
        x0 = self.ml + left_indent
        first_indent = pf_first if pf is not None else (list_first if is_list else 0.0)

        markup, base = self._paragraph_markup(segments, tags, style, pf)
        layout = self.make_layout(markup)
        layout.set_width(int(width * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_indent(int(first_indent * Pango.SCALE))
        align_tag = first_tag(tags, "align-") or "align-left"
        alignment = ALIGN_MAP.get(align_tag, Pango.Alignment.LEFT)
        if align_tag == "align-justify" and not is_code:
            alignment = Pango.Alignment.LEFT
        layout.set_alignment(alignment)
        if is_code:
            layout.set_alignment(Pango.Alignment.LEFT)
        spacing = pf["spacing"] if pf else 1.0
        if abs(spacing - 1.0) > 0.001:
            extra = (spacing - 1.0) * base["size"] * 1.3
            layout.set_spacing(int(extra * Pango.SCALE))
        layout.set_justify(align_tag == "align-justify" and not is_code)

        before, after = self._paragraph_margins(style, tags, pf)
        if is_code:
            before, after = 8.0, 9.0
        if suppress_before:
            before = 0.0
        if suppress_after:
            after = 0.0
        line_count = layout.get_line_count()
        if line_count < 1:
            line_count = 1
        pixel_w, pixel_h = layout.get_pixel_size()
        if pixel_h <= 0:
            pixel_h = base["size"] * 1.4

        tops: list[float] = []
        for index in range(line_count):
            line = layout.get_line(index)
            rect = layout.index_to_pos(line.start_index)
            tops.append(rect.y / Pango.SCALE)
        # Normalise so the first line's top is 0 and derive bottoms.
        tops = [max(0.0, top - tops[0]) for top in tops]
        bottoms = tops[1:] + [max(pixel_h, tops[-1] + base["size"] * 1.3)]

        # Avoid orphaned headings at the bottom of a page.
        if style.startswith("style-h") or style in ("style-title", "style-subtitle"):
            if not self.at_top:
                needed = min(bottoms[-1], base["size"] * 1.6 + 18.0) + before
                if needed > self.remaining:
                    self.new_page()

        if not self.at_top:
            self.y += before
        elif self.at_top and not self.pages[-1]:
            self.y += 0.0

        start = 0
        first_chunk = True
        while start < line_count:
            avail = self.body_bottom - self.y
            if avail < 8:
                self.new_page()
                avail = self.remaining
            top_start = tops[start]
            end = start
            while end < line_count and (bottoms[end] - top_start) <= avail + 0.05:
                end += 1
            if end == start:
                if not self.at_top:
                    self.new_page()
                    continue
                end = min(line_count, start + 1)
            chunk_top = tops[start]
            chunk_bottom = bottoms[end - 1]
            chunk_h = max(1.0, chunk_bottom - chunk_top)
            draw_y = self.y

            if is_code:
                self.add_op(
                    {
                        "type": "rect",
                        "x": self.ml + pf_left - 2.0,
                        "y": draw_y - 2.0,
                        "w": self.content_w - pf_left - pf_right + 4.0,
                        "h": chunk_h + 4.0,
                        "color": "#f1f0ed",
                        "radius": 0.0,
                    }
                )
            if is_quote:
                self.add_op(
                    {
                        "type": "rect",
                        "x": self.ml + pf_left,
                        "y": draw_y,
                        "w": 2.6,
                        "h": chunk_h,
                        "color": self.palette.get("accent", "#3584e4"),
                        "radius": 1.0,
                    }
                )
            self.add_op(
                {
                    "type": "text",
                    "layout": layout,
                    "x": x0,
                    "y": draw_y - chunk_top,
                    "clip": (self.ml - 2.0, draw_y - 1.5, self.content_w + 4.0, chunk_h + 3.0),
                }
            )
            self.y = draw_y + chunk_h
            start = end
            first_chunk = False
            if start < line_count:
                self.new_page()
        self.y += after

    # --------------------------------------------------------------- images
    def layout_image(self, pixbuf, width_px=None) -> None:
        try:
            pw, ph = pixbuf.get_width(), pixbuf.get_height()
        except Exception:
            return
        if pw <= 0 or ph <= 0:
            return
        try:
            natural_width = float(width_px) * 0.75 if width_px else pw * 0.75
        except (TypeError, ValueError):
            natural_width = pw * 0.75
        width = min(self.content_w, natural_width)
        height = ph * width / pw
        max_h = self.content_h
        if height > max_h:
            width *= max_h / height
            height = max_h
        if self.remaining < height + 6 and not self.at_top:
            self.new_page()
        if not self.at_top:
            self.y += 4.0
        x = self.ml + (self.content_w - width) / 2.0
        self.add_op(
            {
                "type": "image",
                "pixbuf": pixbuf,
                "x": x,
                "y": self.y,
                "w": width,
                "h": height,
            }
        )
        self.y += height + 8.0

    # ------------------------------------------------------------------- hr
    def layout_hr(self) -> None:
        if self.remaining < 24 and not self.at_top:
            self.new_page()
        if not self.at_top:
            self.y += 8.0
        self.add_op(
            {
                "type": "line",
                "x1": self.ml + self.content_w * 0.08,
                "x2": self.ml + self.content_w * 0.92,
                "y": self.y + 4.0,
                "color": "#b8b6b1",
                "width": 0.8,
            }
        )
        self.y += 18.0

    # --------------------------------------------------------------- tables
    def _cell_layout(self, text: str, width: float, header: bool) -> Pango.Layout:
        size = 10.0
        weight = 700 if header else 400
        markup = (
            f'<span size="{int(size * 1024)}" weight="{weight}" font_family="{SANS_FONT}">'
            + html_lib.escape(text or "", quote=False)
            + "</span>"
        )
        layout = self.make_layout(markup or " ")
        layout.set_width(int(max(12.0, width - 10.0) * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        return layout

    def layout_table(self, data: list[list[str]], header: bool) -> None:
        rows = [[str(cell) for cell in row] for row in data if row is not None]
        if not rows:
            return
        cols = max(len(row) for row in rows)
        rows = [row + [""] * (cols - len(row)) for row in rows]
        # Column widths based on the longest text in each column.
        natural: list[float] = []
        for c in range(cols):
            longest = max(len(rows[r][c]) for r in range(len(rows)))
            natural.append(max(3.0, min(26.0, float(longest))))
        total = sum(natural) or 1.0
        widths = [self.content_w * value / total for value in natural]
        # Enforce a minimum column width while keeping the total.
        min_w = min(44.0, self.content_w / max(1, cols))
        for _ in range(3):
            deficit = sum(max(0.0, min_w - w) for w in widths)
            if deficit <= 0.01:
                break
            flexible = [i for i, w in enumerate(widths) if w > min_w]
            pool = sum(widths[i] for i in flexible)
            if pool <= 0:
                break
            for i in flexible:
                widths[i] -= deficit * widths[i] / pool
            widths = [max(min_w, w) for w in widths]
        scale = self.content_w / sum(widths) if sum(widths) else 1.0
        widths = [w * scale for w in widths]

        cell_height_cache: dict[tuple[int, int], tuple[Pango.Layout, float]] = {}

        def cell(r: int, c: int) -> tuple[Pango.Layout, float]:
            key = (r, c)
            if key not in cell_height_cache:
                is_head = header and r == 0
                layout = self._cell_layout(rows[r][c], widths[c], is_head)
                _w, h = layout.get_pixel_size()
                cell_height_cache[key] = (layout, max(13.0, float(h)))
            return cell_height_cache[key]

        def row_height(r: int) -> float:
            return max(cell(r, c)[1] for c in range(cols)) + 10.0

        if not self.at_top:
            if self.remaining < row_height(0) + 10:
                self.new_page()
        if not self.at_top:
            self.y += 4.0

        r = 0
        while r < len(rows):
            h = row_height(r)
            if self.y + h > self.body_bottom + 0.05:
                if not self.at_top:
                    self.new_page()
                    if header and r > 0:
                        header_h = row_height(0)
                        cells = [cell(0, c)[0] for c in range(cols)]
                        self.add_op(
                            {
                                "type": "table_row",
                                "cells": cells,
                                "x": self.ml,
                                "widths": widths,
                                "y": self.y,
                                "height": header_h,
                                "header": True,
                            }
                        )
                        self.y += header_h
                if self.y + h > self.body_bottom + 0.05 and self.at_top:
                    # Row taller than a whole page: clip to remaining height.
                    h = max(12.0, self.remaining)
            cells = [cell(r, c)[0] for c in range(cols)]
            self.add_op(
                {
                    "type": "table_row",
                    "cells": cells,
                    "x": self.ml,
                    "widths": widths,
                    "y": self.y,
                    "height": h,
                    "header": header and r == 0,
                }
            )
            self.y += h
            r += 1
        self.y += 9.0

    # ------------------------------------------------------------ main pass
    def paginate(self) -> None:
        paras = paragraphs(self.buffer, self.resolve, self.size_resolver)
        index = 0
        while index < len(paras):
            par = paras[index]
            tags = set(par.get("tags", []))
            # Merge adjacent paragraphs carrying the same table tag.
            table_tag = None
            for tag in tags:
                if tag.startswith("table:"):
                    table_tag = tag
                    break
            if table_tag is not None:
                group = [par]
                j = index + 1
                while j < len(paras) and table_tag in set(paras[j].get("tags", [])):
                    group.append(paras[j])
                    j += 1
                table_id = table_tag.split(":", 1)[1]
                meta = self.document.tables.get(table_id)
                if isinstance(meta, dict) and meta.get("data"):
                    data = meta["data"]
                    header = bool(meta.get("header", True))
                else:
                    from .model import paragraph_text

                    data = [paragraph_text(p).split("\t") for p in group]
                    header = True
                self.layout_table(data, header)
                index = j
                continue
            if "hr" in tags:
                self.layout_hr()
                index += 1
                continue
            if "pagebreak" in tags:
                if self.pages[-1] or not self.at_top:
                    self.new_page()
                index += 1
                continue
            prev_code = index > 0 and "style-codeblock" in set(paras[index - 1].get("tags", []))
            next_code = (
                index + 1 < len(paras) and "style-codeblock" in set(paras[index + 1].get("tags", []))
            )
            self.layout_paragraph(
                par, suppress_before=prev_code, suppress_after=next_code
            )
            index += 1

    # -------------------------------------------------------------- tokens
    def _substitute(self, text: str, page_no: int, total_pages: int) -> str:
        if not text:
            return ""
        title = self.document.display_title()
        date = datetime.date.today().strftime("%B %d, %Y")
        return (
            text.replace("{page}", str(page_no))
            .replace("{pages}", str(total_pages))
            .replace("{title}", title)
            .replace("{date}", date)
        )


def _set_source_hex(cr: cairo.Context, value: str) -> None:
    rgba = Gdk.RGBA()
    try:
        if not rgba.parse(value):
            rgba.parse("#000000")
    except Exception:
        rgba.parse("#000000")
    cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)


def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    import math

    r = max(0.0, min(r, w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _draw_header_footer(cr: cairo.Context, layout_engine: _PDFLayout, page_no: int, total: int) -> None:
    page = layout_engine.document.page
    fields = [
        ("header_left", "left", float(page.get("header_distance", 36.0))),
        ("header_center", "center", float(page.get("header_distance", 36.0))),
        ("header_right", "right", float(page.get("header_distance", 36.0))),
        ("footer_left", "left", None),
        ("footer_center", "center", None),
        ("footer_right", "right", None),
    ]
    dim = "#7a7874"
    for key, align, top in fields:
        raw = str(page.get(key, "") or "")
        if not raw.strip():
            continue
        text = layout_engine._substitute(raw, page_no, total)
        markup = f'<span size="{int(8.8 * 1024)}" foreground="{dim}" font_family="{BODY_FONT}">{html_lib.escape(text, quote=False)}</span>'
        layout = layout_engine.make_layout(markup)
        width, height = layout.get_pixel_size()
        if align == "left":
            x = layout_engine.ml
        elif align == "center":
            x = layout_engine.ml + (layout_engine.content_w - width) / 2.0
        else:
            x = layout_engine.ml + layout_engine.content_w - width
        if top is None:
            distance = float(page.get("footer_distance", 36.0))
            y = layout_engine.page_h - distance - height
        else:
            y = top
        cr.save()
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)
        cr.restore()


def _render_pdf(surface: cairo.PDFSurface, cr: cairo.Context, engine: _PDFLayout) -> None:
    total = len(engine.pages)
    ink = engine.palette.get("ink", "#1d1d1f")
    for page_index, ops in enumerate(engine.pages):
        cr.save()
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(0, 0, engine.page_w, engine.page_h)
        cr.fill()
        cr.restore()

        for op in ops:
            kind = op["type"]
            if kind == "rect":
                _set_source_hex(cr, op.get("color", "#000000"))
                _rounded_rect(cr, op["x"], op["y"], op["w"], op["h"], op.get("radius", 0.0))
                cr.fill()
            elif kind == "line":
                _set_source_hex(cr, op.get("color", "#000000"))
                cr.set_line_width(op.get("width", 1.0))
                cr.move_to(op["x1"], op["y"])
                cr.line_to(op["x2"], op["y"])
                cr.stroke()
            elif kind == "text":
                _set_source_hex(cr, ink)
                cr.save()
                cx, cy, cw, ch = op["clip"]
                cr.rectangle(cx, cy, cw, ch)
                cr.clip()
                cr.move_to(op["x"], op["y"])
                PangoCairo.show_layout(cr, op["layout"])
                cr.restore()
            elif kind == "image":
                pixbuf = op["pixbuf"]
                pw, ph = pixbuf.get_width(), pixbuf.get_height()
                if pw <= 0 or ph <= 0:
                    continue
                cr.save()
                cr.translate(op["x"], op["y"])
                cr.scale(op["w"] / pw, op["h"] / ph)
                Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
                cr.rectangle(0, 0, pw, ph)
                cr.fill()
                cr.restore()
            elif kind == "table_row":
                x = op["x"]
                y = op["y"]
                h = op["height"]
                widths = op["widths"]
                if op.get("header"):
                    _set_source_hex(cr, "#f1f0ed")
                    cr.rectangle(x, y, sum(widths), h)
                    cr.fill()
                cx = x
                _set_source_hex(cr, ink)
                for col, layout in enumerate(op["cells"]):
                    w = widths[col]
                    if col < len(op["cells"]):
                        cr.save()
                        cr.rectangle(cx + 1.0, y + 0.5, w - 2.0, h - 1.0)
                        cr.clip()
                        cr.move_to(cx + 5.0, y + 5.0)
                        PangoCairo.show_layout(cr, layout)
                        cr.restore()
                    cx += w
                _set_source_hex(cr, "#cfcdc8")
                cr.set_line_width(0.6)
                cr.rectangle(x, y, sum(widths), h)
                cr.stroke()
                cx = x
                for w in widths[:-1]:
                    cx += w
                    cr.move_to(cx, y)
                    cr.line_to(cx, y + h)
                    cr.stroke()

        _draw_header_footer(cr, engine, page_index + 1, total)
        cr.show_page()


def export_pdf(
    path: str | Path,
    buffer,
    document: Document,
    anchor_resolver=None,
    palette: dict | None = None,
    size_resolver=None,
) -> int:
    """Render the buffer to a paginated PDF. Returns the page count."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    page_w, page_h = page_dimensions(document.page)
    surface = cairo.PDFSurface(str(target), page_w, page_h)
    cr = cairo.Context(surface)
    pctx = PangoCairo.create_context(cr)
    PangoCairo.context_set_resolution(pctx, 72.0)
    engine = _PDFLayout(buffer, document, anchor_resolver, palette, size_resolver)
    engine.pctx = pctx
    engine.paginate()
    try:
        meta = document.metadata
        title = document.display_title()
        surface.set_metadata(cairo.PDF_METADATA_TITLE, title)
        surface.set_metadata(cairo.PDF_METADATA_AUTHOR, meta.get("author", "") or "FanWord")
        surface.set_metadata(cairo.PDF_METADATA_SUBJECT, meta.get("subject", "") or "")
        surface.set_metadata(cairo.PDF_METADATA_KEYWORDS, meta.get("keywords", "") or "")
        surface.set_metadata(cairo.PDF_METADATA_CREATOR, "FanWord 1.0 (AI vibe coded)")
    except Exception:
        pass
    _render_pdf(surface, cr, engine)
    surface.finish()
    return len(engine.pages)
