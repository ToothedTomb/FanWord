"""Document model, page geometry and the native .fanword format."""

from __future__ import annotations

import base64
import datetime
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from gi.repository import GdkPixbuf, GLib

from .editor_core import INTERNAL_PREFIXES

NATIVE_EXTENSION = "fanword"
NATIVE_FORMAT = "fanword"
NATIVE_VERSION = 1

PAGE_SIZES: dict[str, tuple[float, float]] = {
    "A4": (595.28, 841.89),
    "A5": (419.53, 595.28),
    "A3": (841.89, 1190.55),
    "B5": (498.9, 708.66),
    "Letter": (612.0, 792.0),
    "Legal": (612.0, 1008.0),
    "Executive": (522.0, 756.0),
    "Tabloid": (792.0, 1224.0),
}

PAGE_SIZE_LABELS = {
    "A4": "A4 (210 × 297 mm)",
    "A5": "A5 (148 × 210 mm)",
    "A3": "A3 (297 × 420 mm)",
    "B5": "B5 (176 × 250 mm)",
    "Letter": "US Letter (8.5 × 11 in)",
    "Legal": "US Legal (8.5 × 14 in)",
    "Executive": "US Executive (7.25 × 10.5 in)",
    "Tabloid": "US Tabloid (11 × 17 in)",
}

DEFAULT_METADATA: dict[str, str] = {
    "title": "",
    "subject": "",
    "author": "",
    "company": "",
    "manager": "",
    "category": "",
    "keywords": "",
    "comments": "",
    "language": "en-US",
    "created": "",
    "modified": "",
}

DEFAULT_PAGE: dict[str, object] = {
    "size": "A4",
    "orientation": "portrait",
    "margin_top": 72.0,
    "margin_bottom": 72.0,
    "margin_left": 72.0,
    "margin_right": 72.0,
    "header_left": "",
    "header_center": "",
    "header_right": "",
    "footer_left": "",
    "footer_center": "",
    "footer_right": "",
    "header_distance": 36.0,
    "footer_distance": 36.0,
}

PT_PER_PX = 0.75
PX_PER_PT = 4.0 / 3.0


def now_iso() -> str:
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def new_document(path: str | None = None) -> "Document":
    document = Document(path=path)
    stamp = now_iso()
    document.metadata["created"] = stamp
    document.metadata["modified"] = stamp
    return document


@dataclass
class Document:
    path: str | None = None
    metadata: dict = field(default_factory=lambda: dict(DEFAULT_METADATA))
    page: dict = field(default_factory=lambda: dict(DEFAULT_PAGE))
    tables: dict = field(default_factory=dict)

    # ------------------------------------------------------------- naming
    def display_title(self) -> str:
        title = (self.metadata.get("title") or "").strip()
        if title:
            return title
        if self.path:
            return Path(self.path).stem
        return "Untitled"

    def file_label(self) -> str:
        if self.path:
            return str(Path(self.path))
        return "Not saved yet"

    def mark_modified(self) -> None:
        self.metadata["modified"] = now_iso()

    # ------------------------------------------------------------ geometry
    def page_dimensions(self) -> tuple[float, float]:
        return page_dimensions(self.page)

    def page_dimensions_px(self, zoom: float = 1.0) -> tuple[float, float]:
        width, height = page_dimensions(self.page)
        return width * PX_PER_PT * zoom, height * PX_PER_PT * zoom

    def margins_px(self, zoom: float = 1.0) -> dict[str, float]:
        return {
            "top": float(self.page.get("margin_top", 72.0)) * PX_PER_PT * zoom,
            "bottom": float(self.page.get("margin_bottom", 72.0)) * PX_PER_PT * zoom,
            "left": float(self.page.get("margin_left", 72.0)) * PX_PER_PT * zoom,
            "right": float(self.page.get("margin_right", 72.0)) * PX_PER_PT * zoom,
        }


def page_dimensions(page: dict) -> tuple[float, float]:
    size = str(page.get("size", "A4"))
    width, height = PAGE_SIZES.get(size, PAGE_SIZES["A4"])
    if str(page.get("orientation", "portrait")) == "landscape":
        width, height = height, width
    return width, height


def apply_loaded_metadata(document: Document, data: dict) -> None:
    for key, value in (data.get("metadata") or {}).items():
        if key in DEFAULT_METADATA:
            document.metadata[key] = "" if value is None else str(value)
    for key, value in (data.get("page") or {}).items():
        if key in DEFAULT_PAGE:
            template = DEFAULT_PAGE[key]
            if isinstance(template, float):
                try:
                    document.page[key] = float(value)
                except (TypeError, ValueError):
                    pass
            else:
                document.page[key] = str(value)
    tables = data.get("tables")
    if isinstance(tables, dict):
        document.tables = tables


# ------------------------------------------------------------------ pixbufs
def pixbuf_to_base64(pixbuf: GdkPixbuf.Pixbuf) -> str:
    try:
        result = pixbuf.save_to_bufferv("png", [], [])
        ok, data = result[0], result[1]
        if ok and data:
            return base64.b64encode(data).decode("ascii")
    except Exception:
        pass
    try:
        fd, tmp = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            pixbuf.savev(tmp, "png", [], [])
            with open(tmp, "rb") as handle:
                return base64.b64encode(handle.read()).decode("ascii")
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    except Exception:
        return ""


def pixbuf_from_base64(data: str) -> GdkPixbuf.Pixbuf | None:
    try:
        raw = base64.b64decode(data)
        loader = GdkPixbuf.PixbufLoader()
        loader.write(raw)
        loader.close()
        return loader.get_pixbuf()
    except Exception:
        return None


# ---------------------------------------------------------------- run walker
def _clean_tags(tags) -> list[str]:
    names: list[str] = []
    for tag in tags:
        name = tag.get_property("name")
        if not name or name.startswith(INTERNAL_PREFIXES):
            continue
        names.append(name)
    return names


def iter_runs(buffer, anchor_resolver=None):
    """Yield text and image runs with their tags.

    Child anchors count as one character in GtkTextBuffer offsets but are
    skipped by get_text(), so the walker keeps explicit track of them.
    """
    total = buffer.get_char_count()
    full_text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
    anchor_map: dict[int, object] = {}
    if len(full_text) != total:
        it = buffer.get_start_iter()
        while not it.is_end():
            anchor = it.get_child_anchor()
            if anchor is not None:
                anchor_map[it.get_offset()] = anchor
            it.forward_char()
        del full_text
    anchor_offsets = sorted(anchor_map)
    ai = 0
    it = buffer.get_start_iter()
    while not it.is_end():
        offset = it.get_offset()
        if offset in anchor_map:
            yield {
                "type": "image",
                "anchor": anchor_map[offset],
                "tags": _clean_tags(it.get_tags()),
            }
            it.forward_char()
            continue
        while ai < len(anchor_offsets) and anchor_offsets[ai] <= offset:
            ai += 1
        next_anchor = anchor_offsets[ai] if ai < len(anchor_offsets) else None
        start = it.copy()
        tags = _clean_tags(it.get_tags())
        probe = it.copy()
        moved = probe.forward_to_tag_toggle(None)
        seg_end = probe.get_offset() if moved else total
        if next_anchor is not None and next_anchor < seg_end:
            seg_end = next_anchor
        if seg_end <= offset:
            seg_end = min(total, offset + 1)
        end_it = buffer.get_iter_at_offset(seg_end)
        text = buffer.get_text(start, end_it, False)
        if text:
            yield {"type": "text", "text": text, "tags": tags}
        it = end_it


def paragraphs(buffer, anchor_resolver=None, size_resolver=None) -> list[dict]:
    """Group buffer content into paragraphs of tagged segments."""
    result: list[dict] = []
    current: dict = {"segments": [], "tags": set()}
    for run in iter_runs(buffer, anchor_resolver):
        if run["type"] == "image":
            pixbuf = anchor_resolver(run["anchor"]) if anchor_resolver else None
            if pixbuf is None:
                continue
            if not current["segments"]:
                current["tags"] = set(run.get("tags", []))
            segment = {"type": "image", "pixbuf": pixbuf, "tags": list(run.get("tags", []))}
            if size_resolver is not None:
                try:
                    size = size_resolver(run["anchor"])
                    if size:
                        width, height = size
                        segment["width"] = float(width)
                        segment["height"] = float(height)
                except Exception:
                    pass
            current["segments"].append(segment)
            continue
        text = run["text"]
        tags = list(run.get("tags", []))
        parts = text.split("\n")
        for index, part in enumerate(parts):
            if index > 0:
                if not current["segments"]:
                    current["tags"] = set(tags)
                result.append(current)
                current = {"segments": [], "tags": set()}
            if part:
                if not current["segments"]:
                    current["tags"] = set(tags)
                current["segments"].append({"type": "text", "text": part, "tags": tags})
    if current["segments"] or not result:
        result.append(current)
    return result


def paragraph_text(paragraph: dict) -> str:
    return "".join(seg["text"] for seg in paragraph["segments"] if seg["type"] == "text")


def tag_has(tags, prefix_or_name: str) -> bool:
    for tag in tags:
        if tag == prefix_or_name or tag.startswith(prefix_or_name):
            return True
    return False


def first_tag(tags, prefix_or_name: str, default=None):
    for tag in tags:
        if tag == prefix_or_name or tag.startswith(prefix_or_name):
            return tag
    return default


# ---------------------------------------------------------------- native i/o
def build_native(document: Document, buffer, anchor_resolver=None, size_resolver=None) -> dict:
    runs: list[dict] = []
    for run in iter_runs(buffer, anchor_resolver):
        if run["type"] == "image":
            pixbuf = anchor_resolver(run["anchor"]) if anchor_resolver else None
            if pixbuf is None:
                continue
            data = pixbuf_to_base64(pixbuf)
            if data:
                entry = {"type": "image", "data": data}
                if size_resolver is not None:
                    try:
                        size = size_resolver(run["anchor"])
                        if size:
                            width, height = size
                            entry["width"] = round(float(width), 2)
                            entry["height"] = round(float(height), 2)
                    except Exception:
                        pass
                runs.append(entry)
            continue
        runs.append({"text": run["text"], "tags": run["tags"]})
    return {
        "format": NATIVE_FORMAT,
        "version": NATIVE_VERSION,
        "app": "FanWord",
        "metadata": dict(document.metadata),
        "page": dict(document.page),
        "tables": document.tables,
        "runs": runs,
    }


def save_native(
    path: str | Path,
    document: Document,
    buffer,
    anchor_resolver=None,
    size_resolver=None,
) -> None:
    document.mark_modified()
    data = build_native(document, buffer, anchor_resolver, size_resolver)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=1)
    fd, tmp = tempfile.mkstemp(prefix=".fanword-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_native(path: str | Path) -> tuple[Document, list[dict], list[dict]]:
    target = Path(path)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("format") != NATIVE_FORMAT:
        raise ValueError("Not a FanWord document")
    document = new_document(str(target))
    apply_loaded_metadata(document, raw)
    runs = raw.get("runs")
    if not isinstance(runs, list):
        raise ValueError("Corrupt FanWord document: missing runs")
    images = raw.get("images") if isinstance(raw.get("images"), list) else []
    return document, runs, images


def read_recovery(path: str | Path) -> dict | None:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("format") == NATIVE_FORMAT:
            return raw
    except Exception:
        pass
    return None


# ------------------------------------------------------------------- helpers
def plain_text_from_buffer(buffer) -> str:
    parts: list[str] = []
    for run in iter_runs(buffer):
        if run["type"] == "image":
            parts.append("[Image]")
        else:
            parts.append(run["text"])
    return "".join(parts)


def safe_filename(name: str, default: str = "Untitled") -> str:
    name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "-", name).strip(" .-")
    return name or default
