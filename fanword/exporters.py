"""Document exporters and Office import/export bridges."""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .model import (
    Document,
    first_tag,
    page_dimensions,
    paragraph_text,
    paragraphs,
    pixbuf_to_base64,
    plain_text_from_buffer,
)

ACCENT = "#3584e4"
INK = "#1d1d1f"
DIM = "#6f6e6b"
CODE_BG = "#f1f0ed"


class ConversionError(Exception):
    pass


# ================================================================== HTML
def _inline_html(segments: list[dict]) -> str:
    out: list[str] = []
    for seg in segments:
        if seg["type"] == "image":
            data = pixbuf_to_base64(seg["pixbuf"])
            if data:
                style = "max-width:100%;height:auto;display:inline-block;vertical-align:middle;"
                width = seg.get("width")
                if width:
                    try:
                        style = f"width:{float(width) * 0.75:.1f}pt;" + style
                    except (TypeError, ValueError):
                        pass
                out.append(
                    f'<img src="data:image/png;base64,{data}" alt="Image" '
                    f'style="{style}">'
                )
            continue
        text = html.escape(seg["text"], quote=False)
        tags = seg["tags"]
        styles: list[str] = []
        weight = italic = underline = strike = sup = sub = smallcaps = code = False
        fg = bg = size = family = link = None
        for tag in tags:
            if tag == "bold":
                weight = True
            elif tag == "italic":
                italic = True
            elif tag in ("underline", "double-underline"):
                underline = True
            elif tag == "strikethrough":
                strike = True
            elif tag == "superscript":
                sup = True
            elif tag == "subscript":
                sub = True
            elif tag == "smallcaps":
                smallcaps = True
            elif tag == "code":
                code = True
            elif tag.startswith("fg:"):
                fg = tag[3:]
            elif tag.startswith("bg:"):
                bg = tag[3:]
            elif tag.startswith("size:"):
                size = tag[5:]
            elif tag.startswith("font:"):
                family = tag[5:]
            elif tag.startswith("link:"):
                link = tag[5:]
        if weight:
            styles.append("font-weight:700")
        if italic:
            styles.append("font-style:italic")
        decorations = []
        if underline:
            decorations.append("underline")
        if strike:
            decorations.append("line-through")
        if decorations:
            styles.append("text-decoration:" + " ".join(decorations))
        if smallcaps:
            styles.append("font-variant:small-caps")
        if fg:
            styles.append("color:" + html.escape(fg))
        if bg:
            styles.append(f"background-color:{html.escape(bg)};padding:0 2px;border-radius:2px")
        if size:
            styles.append("font-size:" + html.escape(size) + "pt")
        if family:
            styles.append("font-family:'" + html.escape(family, quote=True) + "',monospace")
        if code:
            styles.append(
                "font-family:'DejaVu Sans Mono','Liberation Mono',monospace;"
                f"background-color:{CODE_BG};padding:1px 3px;border-radius:3px"
            )
        if sup:
            text = f"<sup>{text}</sup>"
        if sub:
            text = f"<sub>{text}</sub>"
        if styles:
            text = f'<span style="{";".join(styles)}">{text}</span>'
        if link:
            text = f'<a href="{html.escape(link, quote=True)}">{text}</a>'
        out.append(text)
    return "".join(out)


def _paragraph_css(tags) -> str:
    tags = set(tags)
    style = "style-normal"
    for name in (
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
    ):
        if name in tags:
            style = name
            break
    css: list[str] = [
        "font-size:11pt",
        "line-height:1.55",
        "margin:0 0 8pt 0",
    ]
    presets = {
        "style-title": ["font-size:30pt", "font-weight:800", "line-height:1.12", "margin:0 0 12pt 0"],
        "style-subtitle": ["font-size:15pt", "font-style:italic", f"color:{DIM}", "line-height:1.3", "margin:0 0 14pt 0"],
        "style-h1": ["font-size:24pt", "font-weight:800", "line-height:1.2", "margin:18pt 0 8pt 0"],
        "style-h2": ["font-size:20pt", "font-weight:750", "line-height:1.2", "margin:15pt 0 6pt 0"],
        "style-h3": ["font-size:17pt", "font-weight:700", "line-height:1.25", "margin:12pt 0 5pt 0"],
        "style-h4": ["font-size:14.5pt", "font-weight:700", "margin:10pt 0 4pt 0"],
        "style-h5": ["font-size:12.5pt", "font-weight:700", "margin:8pt 0 3pt 0"],
        "style-h6": ["font-size:11pt", "font-weight:700", "margin:6pt 0 2pt 0"],
        "style-quote": [
            "font-style:italic",
            f"color:{DIM}",
            f"border-left:3pt solid {ACCENT}",
            "padding-left:16pt",
            "margin:6pt 0 10pt 0",
        ],
        "style-codeblock": [
            "font-family:'DejaVu Sans Mono','Liberation Mono',monospace",
            "font-size:10pt",
            f"background-color:{CODE_BG}",
            "padding:8pt 10pt",
            "border-radius:6px",
            "white-space:pre-wrap",
            "line-height:1.45",
        ],
        "style-caption": [
            "font-size:9.5pt",
            "font-style:italic",
            f"color:{DIM}",
            "text-align:center",
            "margin:4pt 0 10pt 0",
        ],
    }
    if style in presets:
        css = list(presets[style])
    elif style not in ("style-normal", "style-quote", "style-codeblock"):
        css = presets.get("style-normal", css)
    align = first_tag(tags, "align-")
    if align:
        css.append(
            "text-align:"
            + {"align-left": "left", "align-center": "center", "align-right": "right", "align-justify": "justify"}.get(
                align, "left"
            )
        )
    pf = first_tag(tags, "pf:")
    if pf:
        try:
            parts = pf[3:].split(",")
            left, right, first, before, after = (float(parts[i]) for i in range(5))
            spacing = float(parts[5]) if len(parts) > 5 else 1.0
            if left:
                css.append(f"margin-left:{left * 0.75:.1f}pt")
            if right:
                css.append(f"margin-right:{right * 0.75:.1f}pt")
            if first:
                css.append(f"text-indent:{first * 0.75:.1f}pt")
            if before:
                css.append(f"margin-top:{before * 0.75:.1f}pt")
            if after:
                css.append(f"margin-bottom:{after * 0.75:.1f}pt")
            if spacing and abs(spacing - 1.0) > 0.001:
                css.append(f"line-height:{spacing * 1.4:.2f}")
        except (ValueError, IndexError):
            pass
    list_tag = first_tag(tags, "list-")
    if list_tag:
        try:
            level = int(list_tag.rsplit("-", 1)[1])
        except ValueError:
            level = 0
        css.append(f"margin-left:{(34 + level * 24) * 0.75:.1f}pt")
        css.append("text-indent:-13.5pt")
        css.append("margin-bottom:2pt")
    return ";".join(css)


def _html_table(data: list[list[str]], header: bool) -> str:
    rows = [list(row) for row in data if row is not None]
    if not rows:
        rows = [[""]]
    cols = max(len(row) for row in rows)
    out = [
        '<table style="border-collapse:collapse;width:100%;margin:8pt 0 12pt 0;font-size:10.5pt;">'
    ]
    for r, row in enumerate(rows):
        row = row + [""] * (cols - len(row))
        is_head = header and r == 0
        out.append("<tr>")
        for cell in row:
            cell_tag = "th" if is_head else "td"
            bg = "background-color:#f1f0ed;" if is_head else ""
            weight = "font-weight:700;" if is_head else ""
            out.append(
                f'<{cell_tag} style="border:1px solid #cfcdc8;padding:5pt 7pt;text-align:left;{bg}{weight}">'
                f"{html.escape(str(cell))}</{cell_tag}>"
            )
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def build_html(buffer, document: Document, anchor_resolver=None, size_resolver=None) -> str:
    page = document.page
    width_pt, height_pt = page_dimensions(page)
    margin_top = float(page.get("margin_top", 72.0))
    margin_bottom = float(page.get("margin_bottom", 72.0))
    margin_left = float(page.get("margin_left", 72.0))
    margin_right = float(page.get("margin_right", 72.0))
    title = html.escape(document.display_title())
    author = html.escape(document.metadata.get("author", ""))
    subject = html.escape(document.metadata.get("subject", ""))
    keywords = html.escape(document.metadata.get("keywords", ""))
    description = html.escape(document.metadata.get("comments", ""))
    language = html.escape((document.metadata.get("language") or "en").split("-")[0])

    body_parts: list[str] = []
    paras = paragraphs(buffer, anchor_resolver, size_resolver)
    index = 0
    while index < len(paras):
        par = paras[index]
        tags = set(par["tags"])
        table_tag = first_tag(tags, "table:")
        if table_tag:
            group = [par]
            j = index + 1
            while j < len(paras) and table_tag in set(paras[j]["tags"]):
                group.append(paras[j])
                j += 1
            table_id = table_tag.split(":", 1)[1]
            meta = document.tables.get(table_id)
            if isinstance(meta, dict) and meta.get("data"):
                data = meta["data"]
                header = bool(meta.get("header", True))
            else:
                data = [paragraph_text(p).split("\t") for p in group]
                header = True
            body_parts.append(_html_table(data, header))
            index = j
            continue
        if "hr" in tags:
            body_parts.append(
                f'<hr style="border:none;border-top:1px solid {DIM};margin:12pt 0;">'
            )
            index += 1
            continue
        if "pagebreak" in tags:
            body_parts.append(
                '<hr style="border:none;border-top:1px dashed #b8b6b1;margin:18pt 0;page-break-after:always;">'
            )
            index += 1
            continue
        css = _paragraph_css(tags)
        inner = _inline_html(par["segments"])
        if not inner:
            inner = "<br>"
        if "style-h1" in tags or "style-title" in tags:
            wrapper = "h1"
        elif "style-h2" in tags:
            wrapper = "h2"
        elif "style-h3" in tags:
            wrapper = "h3"
        elif "style-h4" in tags:
            wrapper = "h4"
        elif "style-h5" in tags:
            wrapper = "h5"
        elif "style-h6" in tags:
            wrapper = "h6"
        elif "style-quote" in tags:
            wrapper = "blockquote"
        elif "style-codeblock" in tags:
            wrapper = "pre"
        else:
            wrapper = "p"
        body_parts.append(f'<{wrapper} style="{css}">{inner}</{wrapper}>')
        index += 1

    return f"""<!DOCTYPE html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="author" content="{author}">
<meta name="description" content="{description or subject}">
<meta name="keywords" content="{keywords}">
<meta name="generator" content="FanWord 1.0 (AI vibe coded)">
<style>
  @page {{ size: {width_pt:.2f}pt {height_pt:.2f}pt; margin: {margin_top:.2f}pt {margin_right:.2f}pt {margin_bottom:.2f}pt {margin_left:.2f}pt; }}
  html {{ background: #eceae6; }}
  body {{ margin: 0; padding: 26px 0; background: #eceae6; color: {INK};
         font-family: Georgia, "Times New Roman", "Liberation Serif", serif; }}
  .page {{ box-sizing: border-box; width: {width_pt:.2f}pt; min-height: {height_pt:.2f}pt;
          margin: 0 auto; padding: {margin_top:.2f}pt {margin_right:.2f}pt {margin_bottom:.2f}pt {margin_left:.2f}pt;
          background: #ffffff; box-shadow: 0 10px 34px rgba(0,0,0,0.14); overflow-wrap: break-word; }}
  p, h1, h2, h3, h4, h5, h6, blockquote, pre {{ white-space: pre-wrap; }}
  a {{ color: {ACCENT}; }}
  img {{ max-width: 100%; height: auto; }}
  table {{ border-collapse: collapse; }}
  @media print {{
    html, body {{ background: #ffffff; padding: 0; }}
    .page {{ width: auto; min-height: 0; margin: 0; padding: 0; box-shadow: none; }}
  }}
</style>
</head>
<body>
<div class="page">
{chr(10).join(body_parts)}
</div>
</body>
</html>
"""


def export_html(
    path: str | Path, buffer, document: Document, anchor_resolver=None, size_resolver=None
) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        build_html(buffer, document, anchor_resolver, size_resolver), encoding="utf-8"
    )


# ============================================================== Markdown
def _inline_md(segments: list[dict]) -> str:
    out: list[str] = []
    for seg in segments:
        if seg["type"] == "image":
            data = pixbuf_to_base64(seg["pixbuf"])
            if data:
                out.append(f"![image](data:image/png;base64,{data})")
            continue
        tags = set(seg["tags"])
        text = seg["text"]
        if "code" in tags:
            text = "`" + text.replace("`", "\\`") + "`"
        else:
            text = re.sub(r"([\\`*_\[\]<>])", r"\\\1", text)
            if "strikethrough" in tags:
                text = f"~~{text}~~"
            if "italic" in tags and "bold" in tags:
                text = f"***{text}***"
            elif "bold" in tags:
                text = f"**{text}**"
            elif "italic" in tags:
                text = f"*{text}*"
            if "underline" in tags or "double-underline" in tags:
                text = f"<u>{text}</u>"
            if "superscript" in tags:
                text = f"<sup>{text}</sup>"
            if "subscript" in tags:
                text = f"<sub>{text}</sub>"
            if "smallcaps" in tags:
                text = f'<span style="font-variant:small-caps">{text}</span>'
            if tags & {"fg:", "bg:"} or any(tag.startswith(("fg:", "bg:", "size:", "font:")) for tag in tags):
                css = []
                for tag in tags:
                    if tag.startswith("fg:"):
                        css.append(f"color:{tag[3:]}")
                    elif tag.startswith("bg:"):
                        css.append(f"background-color:{tag[3:]}")
                    elif tag.startswith("size:"):
                        css.append(f"font-size:{tag[5:]}pt")
                    elif tag.startswith("font:"):
                        css.append(f"font-family:{tag[5:]}")
                text = f'<span style="{";".join(css)}">{text}</span>'
        link = None
        for tag in tags:
            if tag.startswith("link:"):
                link = tag[5:]
                break
        if link:
            text = f"[{text}]({link})"
        out.append(text)
    return "".join(out)


def _md_table(data: list[list[str]], header: bool) -> str:
    rows = [list(row) for row in data if row]
    if not rows:
        return ""
    cols = max(len(row) for row in rows)
    rows = [row + [""] * (cols - len(row)) for row in rows]

    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(cell(c) for c in rows[0]) + " |"]
    lines.append("| " + " | ".join("---" for _ in range(cols)) + " |")
    for row in rows[1:]:
        lines.append("| " + " | ".join(cell(c) for c in row) + " |")
    return "\n".join(lines)


def build_markdown(buffer, document: Document, anchor_resolver=None, size_resolver=None) -> str:
    paras = paragraphs(buffer, anchor_resolver, size_resolver)
    blocks: list[str] = []
    kinds: list[str] = []

    def add(kind: str, text: str) -> None:
        if kind in ("ul", "ol") and kinds and kinds[-1] == kind:
            blocks[-1] += "\n" + text
            return
        if kind == "code" and kinds and kinds[-1] == "code":
            blocks[-1] += "\n" + text
            return
        blocks.append(text)
        kinds.append(kind)

    index = 0
    while index < len(paras):
        par = paras[index]
        tags = set(par["tags"])
        table_tag = first_tag(tags, "table:")
        if table_tag:
            group = [par]
            j = index + 1
            while j < len(paras) and table_tag in set(paras[j]["tags"]):
                group.append(paras[j])
                j += 1
            table_id = table_tag.split(":", 1)[1]
            meta = document.tables.get(table_id)
            if isinstance(meta, dict) and meta.get("data"):
                data = meta["data"]
            else:
                data = [paragraph_text(p).split("\t") for p in group]
            add("table", _md_table(data, True))
            index = j
            continue
        if "hr" in tags:
            add("hr", "---")
            index += 1
            continue
        if "pagebreak" in tags:
            add("pagebreak", "<!-- pagebreak -->")
            index += 1
            continue
        if "style-codeblock" in tags:
            lines: list[str] = []
            j = index
            while j < len(paras) and "style-codeblock" in set(paras[j]["tags"]):
                lines.append(paragraph_text(paras[j]))
                j += 1
            code_body = "\n".join(lines)
            add("code", f"```\n{code_body}\n```")
            index = j
            continue
        inline = _inline_md(par["segments"])
        style = "style-normal"
        for name in (
            "style-title",
            "style-subtitle",
            "style-h1",
            "style-h2",
            "style-h3",
            "style-h4",
            "style-h5",
            "style-h6",
            "style-quote",
            "style-caption",
        ):
            if name in tags:
                style = name
                break
        if style == "style-title" or style == "style-h1":
            add("heading", "# " + inline)
        elif style == "style-h2":
            add("heading", "## " + inline)
        elif style == "style-h3":
            add("heading", "### " + inline)
        elif style == "style-h4":
            add("heading", "#### " + inline)
        elif style == "style-h5":
            add("heading", "##### " + inline)
        elif style == "style-h6":
            add("heading", "###### " + inline)
        elif style == "style-subtitle":
            add("quote", f"*{inline}*")
        elif style == "style-quote":
            add("quote", "> " + inline)
        elif style == "style-caption":
            add("caption", f"*{inline}*")
        elif any(tag.startswith("list-bullet-") for tag in tags):
            add("ul", re.sub(r"^[•◦▪]\s+", "- ", inline))
        elif any(tag.startswith("list-number-") for tag in tags):
            add("ol", re.sub(r"^(\d+)\.\s+", r"\1. ", inline))
        else:
            add("paragraph", inline)
        index += 1
    text = "\n\n".join(blocks)
    if not text.endswith("\n"):
        text += "\n"
    return text


def export_markdown(
    path: str | Path, buffer, document: Document, anchor_resolver=None, size_resolver=None
) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        build_markdown(buffer, document, anchor_resolver, size_resolver), encoding="utf-8"
    )


# ============================================================== plain text
def export_plain_text(path: str | Path, buffer, document: Document | None = None) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(plain_text_from_buffer(buffer), encoding="utf-8")


# ============================================================== Office
def _pandoc() -> str | None:
    return shutil.which("pandoc")


def _libreoffice() -> str | None:
    return shutil.which("libreoffice") or shutil.which("soffice")


def available_converters() -> dict[str, bool]:
    return {
        "pandoc": bool(_pandoc()),
        "libreoffice": bool(_libreoffice()),
    }


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise ConversionError(f"Command not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ConversionError("The converter timed out.") from exc


def export_office(
    path: str | Path,
    buffer,
    document: Document,
    anchor_resolver,
    fmt: str,
    size_resolver=None,
) -> None:
    fmt = fmt.lower().lstrip(".")
    if fmt not in ("docx", "odt", "rtf", "epub"):
        raise ConversionError(f"Unsupported Office format: {fmt}")
    pandoc = _pandoc()
    libreoffice = _libreoffice()
    if not pandoc and not libreoffice:
        raise ConversionError(
            "Exporting to this format needs Pandoc or LibreOffice.\n"
            "Install one of them, for example:  sudo apt install pandoc libreoffice-writer"
        )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fanword-export-") as tmp:
        tmp_path = Path(tmp)
        html_path = tmp_path / "document.html"
        export_html(html_path, buffer, document, anchor_resolver, size_resolver)
        if fmt == "docx" and pandoc:
            result = _run([pandoc, str(html_path), "-f", "html", "-t", "docx", "-o", str(target)])
            if result.returncode == 0 and target.exists() and target.stat().st_size > 0:
                return
            error = result.stderr
        elif fmt == "odt" and pandoc and not libreoffice:
            result = _run([pandoc, str(html_path), "-f", "html", "-t", "odt", "-o", str(target)])
            if result.returncode == 0 and target.exists() and target.stat().st_size > 0:
                return
            error = result.stderr
        else:
            if not libreoffice:
                raise ConversionError(
                    f"Exporting to {fmt.upper()} needs LibreOffice (or Pandoc for DOCX).\n"
                    "Install it with:  sudo apt install libreoffice-writer"
                )
            outdir = tmp_path / "out"
            outdir.mkdir()
            convert_to = {"docx": "docx", "odt": "odt", "rtf": "rtf", "epub": "epub"}.get(fmt, fmt)
            result = _run(
                [
                    libreoffice,
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    convert_to,
                    "--outdir",
                    str(outdir),
                    str(html_path),
                ]
            )
            produced = outdir / f"document.{fmt}"
            if not produced.exists():
                candidates = list(outdir.glob(f"*.{fmt}"))
                produced = candidates[0] if candidates else produced
            if result.returncode == 0 and produced.exists():
                if target.exists():
                    target.unlink()
                shutil.move(str(produced), str(target))
                return
            error = result.stderr or result.stdout or "Unknown converter error"
        raise ConversionError(f"Could not export {fmt.upper()}:\n{error.strip()[:600]}")


def convert_office_to_html(path: str | Path) -> tuple[str, str]:
    """Convert an Office/HTML/Markdown file to HTML; returns (html, base_dir)."""
    source = Path(path)
    ext = source.suffix.lower().lstrip(".")
    if ext in ("html", "htm"):
        return source.read_text(encoding="utf-8", errors="replace"), str(source.parent)
    pandoc = _pandoc()
    libreoffice = _libreoffice()
    tmpdir = tempfile.mkdtemp(prefix="fanword-import-")
    tmp_path = Path(tmpdir)
    try:
        if ext == "docx" and pandoc:
            out_html = tmp_path / "document.html"
            result = _run(
                [
                    pandoc,
                    str(source),
                    "-f",
                    "docx",
                    "-t",
                    "html",
                    "--extract-media",
                    str(tmp_path),
                    "-o",
                    str(out_html),
                ]
            )
            if result.returncode == 0 and out_html.exists():
                return out_html.read_text(encoding="utf-8", errors="replace"), tmpdir
            error = result.stderr
        elif ext in ("md", "markdown") and pandoc:
            out_html = tmp_path / "document.html"
            result = _run([pandoc, str(source), "-f", "markdown", "-t", "html", "-o", str(out_html)])
            if result.returncode == 0 and out_html.exists():
                return out_html.read_text(encoding="utf-8", errors="replace"), str(source.parent)
            error = result.stderr
        elif ext in ("docx", "odt", "rtf", "doc", "wps", "html", "htm", "md", "markdown"):
            if not libreoffice:
                raise ConversionError(
                    f"Opening .{ext} files needs LibreOffice"
                    + (" or Pandoc" if ext == "docx" else "")
                    + ".\nInstall it with:  sudo apt install libreoffice-writer"
                )
            convert_from = ext
            outdir = tmp_path / "out"
            outdir.mkdir()
            # LibreOffice can import Word 2003 XML, RTF and ODT, but not Markdown.
            if ext in ("md", "markdown"):
                raise ConversionError(
                    "Opening Markdown files needs Pandoc.\nInstall it with:  sudo apt install pandoc"
                )
            result = _run(
                [
                    libreoffice,
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "html",
                    "--outdir",
                    str(outdir),
                    str(source),
                ]
            )
            produced = outdir / (source.stem + ".html")
            if not produced.exists():
                candidates = list(outdir.glob("*.html"))
                produced = candidates[0] if candidates else produced
            if result.returncode == 0 and produced.exists():
                return produced.read_text(encoding="utf-8", errors="replace"), str(outdir)
            error = result.stderr or result.stdout or "Unknown converter error"
        else:
            raise ConversionError(f"Unsupported file type: .{ext}")
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    shutil.rmtree(tmpdir, ignore_errors=True)
    raise ConversionError(f"Could not convert the file:\n{(error or '').strip()[:600]}")
