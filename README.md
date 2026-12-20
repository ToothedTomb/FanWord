# FanWord

**Write beautifully. Vibe coded with AI.**

FanWord is a modern, AI vibe-coded word processor for the Linux desktop, built with
GTK 4, libadwaita and Python. It aims to cover the everyday LibreOffice Writer
workflow — rich text, styles, lists, tables, images, find & replace, spell
checking, PDF and Office exports — in a focused, good-looking editor.

## Features

- **Rich text editing** — bold, italic, underline, strikethrough, superscript,
  subscript, small caps, inline code, links, colours and font family/size.
- **Paragraph styles** — Title, Subtitle, Headings 1–6, Quote, Code Block,
  Caption and Normal, with a live Styles sidebar.
- **Paragraph tools** — alignment, bulleted and numbered lists (up to 3 levels),
  indentation, line spacing and paragraph spacing.
- **Tables** — insert, navigate and edit cells, toggle the header row, add/remove
  rows and columns, delete tables.
- **Images** — embed PNG/JPEG/GIF/WebP/SVG images at their true aspect ratio.
  Click an image to select it, drag the corner handle to resize, double-click for
  an exact size (width, height or % of original), or right-click for quick sizes,
  fit-page-width, original size and delete. Sizes are saved in `.fanword` files
  and honoured in HTML/PDF/Office exports; the full-resolution image is kept.
- **Inserts** — horizontal rules, page breaks, current date/time, special
  characters and hyperlinks.
- **Find & Replace** — match case, whole words, regular expressions, highlight
  all matches and replace-all.
- **Document tools** — Document Properties, Page Setup (A3–Tabloid, Letter,
  Legal, portrait/landscape, margins), live Outline navigator, word/character
  statistics, reading time, optional word goal.
- **Focus & writing modes** — focus mode, typewriter mode and zoom controls.
- **AI writing assistant** — a built-in chatbot in the sidebar (`Ctrl+Shift+A`).
  Connect an API key once, then chat, brainstorm or ask it to continue, improve,
  shorten, fix grammar or summarize — replies can stream straight into the
  document at the cursor or over the selected text. Works with OpenAI, Anthropic
  Claude, Google Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI Grok, local
  Ollama and any OpenAI-compatible endpoint.
- **AI image generation** — describe a picture (or type a prompt in the AI box)
  and FanWord generates it with your AI provider and pastes it straight into the
  document at the cursor. Includes style chips, a preview, and an **Insert again**
  button. Works with OpenAI, Google Gemini, xAI, OpenRouter and compatible custom
  endpoints; the image model can be overridden in AI settings.
- **Photo search** — find free-licensed photos from Openverse (with Wikimedia
  Commons as a fallback), preview thumbnails and click to insert. An optional
  italic credit caption with title, creator, licence and source is added
  automatically.
- **Text colour & highlighter** — 12 text colours and 10 highlighter presets
  with custom colour support; highlights are revealed immediately after applying
  without losing your place in the document.
- **Command palette** — press `Ctrl+Shift+P` to search and run any action.
- **Autosave recovery** — periodically writes unsaved work and offers to restore
  drafts after a crash or unexpected exit.
- **11 themes + accent colours** — System, Paper, Sepia, Rose, Solarized,
  Graphite, Midnight, Forest, Ocean, Mono and High Contrast, each with light/dark
  aware palettes.
- **Exports** — PDF (built-in vector renderer), HTML, Markdown and plain text;
  DOCX, ODT, RTF and EPUB via `pandoc` or LibreOffice when installed.
- **Import** — `.fanword`, `.txt`, `.md`, `.html`, `.docx`, `.odt`, `.rtf`,
  `.epub`.

## AI writing assistant

Open the AI tab in the sidebar, press the sparkle button in the header, or hit
`Ctrl+Shift+A`. The first time you send a prompt, FanWord asks for a provider
and API key in a setup dialog. You can also manage it from
**Preferences → AI Assistant** or **AI Provider & API Key…** in the main menu.

- **Write mode** (the `Write` pill under the prompt box, on by default): replies
  stream directly into the document at the cursor. If text is selected, the
  selection is used as context and replaced by the AI's reply. Press the stop
  button (or `Esc`) to keep whatever was written so far.
- **Chat mode** (`Write` off): replies stay in the chat panel, with `Insert`,
  `Replace` and `Copy` buttons under each message.
- **Context** (the `Context` pill, on by default): sends the selected text or
  the document (up to 12,000 characters) along with each request.
- **Quick actions** in an empty chat: Continue writing, Improve writing, Make it
  shorter, Fix grammar, Summarize, Generate image and Find photos. Enter sends a
  prompt; Shift+Enter adds a new line.
- **Generate image**: use the image button in the prompt bar, the **Generate
  image** quick action, or just type a picture description and click the image
  button. With an empty prompt a dialog asks for a description and offers style
  chips (Photo, Watercolour, Digital art, Oil painting, Sketch, 3D render,
  Minimal). FanWord generates the picture, previews it in the chat bubble and
  pastes it into the document at the cursor; **Insert again** adds another copy.
  Use the `Image model` field in AI settings to override the provider default
  (for example `gpt-image-1` or `gemini-2.5-flash-image`). Supported providers:
  OpenAI, Google Gemini, xAI, OpenRouter and compatible custom endpoints.
- **Find photos**: use the search button in the prompt bar, the **Find photos**
  quick action, or type a short query in the prompt box first. The dialog
  searches Openverse (free-licensed images) and falls back to Wikimedia Commons,
  loads thumbnails asynchronously, and inserts the chosen full-resolution photo
  at the cursor. Leave **Add photo credit caption** ticked to include an italic
  caption with the title, creator, licence and source. Photo search needs no
  extra API key.
- **Providers**: OpenAI, Anthropic (Claude), Google Gemini, OpenRouter, Groq,
  Mistral AI, DeepSeek, xAI (Grok), Ollama (local, no key) and a custom
  OpenAI-compatible endpoint (base URL + optional key). AI requests use only the
  Python standard library, so no extra packages are needed.
- **Gemini models**: defaults to `gemini-3.5-flash-lite`; `gemini-helium` and
  `gemini-3.8-flash` are also suggested. Google retired older models such as
  `gemini-2.5-flash` and `gemini-2.0-flash`, so saved settings using those names
  are migrated automatically to a current model.
- **Privacy**: API keys are stored locally in plain text in
  `~/.config/fanword/config.json` (or `$XDG_CONFIG_HOME/fanword/config.json`)
  and are only sent to the provider you choose. Chat history lives in memory
  for the current window session and is not written to disk. Image prompts are
  sent to your configured AI provider; photo search queries are sent to
  Openverse/Wikimedia Commons and the chosen photo is downloaded from its source
  (API keys are never sent when downloading a generated image or photo).

## Run from source

```bash
python3 -m fanword [FILE ...]
```

Requirements: Python 3.10+, PyGObject, GTK 4, libadwaita 1 and Pycairo. On
Debian/Ubuntu:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 \
     python3-cairo xdg-utils
# optional extras
sudo apt install python3-enchant pandoc libreoffice-writer
```

- Optional: `python3-enchant` (or `gir1.2-enchant`) enables spell checking.
- Optional: `pandoc` and/or LibreOffice enable DOCX/ODT/RTF/EPUB export and
  import. PDF/HTML/Markdown/TXT work without them.
- In headless/VM environments without GPU acceleration, launch with
  `GSK_RENDERER=cairo`.

## PyInstaller bundle

A prebuilt, relocatable Linux x86-64 bundle is produced by `FanWord.spec`:

```text
dist/FanWord/FanWord                 # executable
dist/FanWord/_internal/              # bundled Python, GTK4, libadwaita, typelibs, icons…
dist/FanWord/install-desktop.sh      # optional app-grid launcher + `fanword` symlink
dist/FanWord-1.0.0-linux-x64.tar.gz  # distributable archive
```

Run it with:

```bash
./dist/FanWord/FanWord
./dist/FanWord/FanWord path/to/document.fanword
```

To add a desktop entry and an `~/.local/bin/fanword` command:

```bash
./dist/FanWord/install-desktop.sh
```

### Rebuilding the bundle

Build prerequisites:

- PyInstaller 6.x (in this workspace it was installed in a throwaway venv):
  `python3 -m pip install pyinstaller` or use any environment where
  `pyinstaller` is on `PATH`.
- GTK 4, libadwaita, PyGObject and Pycairo installed for the build interpreter.
- Linux build tools required by PyInstaller: `binutils` (`objdump`),
  `glib-compile-schemas` (`libglib2.0-bin`) and the shared Python library
  matching the interpreter (e.g. `libpython3.13`).

Then run:

```bash
./build_pyinstaller.sh
# or point at a specific PyInstaller installation:
PYINSTALLER=/path/to/venv/bin/pyinstaller ./build_pyinstaller.sh
```

What `FanWord.spec` does:

- Starts from `packaging/fanword_entry.py`, which calls `fanword.__main__.main`.
- Uses PyInstaller's PyGObject hooks with a `hooksconfig` override so `Gtk` and
  `Gdk` are collected as **4.0** instead of the Gtk hook's default 3.0.
- Bundles the Adwaita icon theme, GLib schemas, GdkPixbuf loaders and the GTK,
  GDK-Pixbuf, Pango, Cairo, Graphene, HarfBuzz, Gsk and libadwaita libraries.
- Includes `fanword/data/style.css` at `_internal/fanword/data/style.css`, which
  is where `themes.py` looks for it at runtime.

Notes:

- The bundle is built on Debian testing/trixie (glibc 2.41). It runs on systems
  with the same or newer glibc; for older distros rebuild on the target distro.
- `pandoc` / `libreoffice` are external converters and are **not** bundled;
  built-in PDF/HTML/Markdown/TXT exports work without them.
- The one-folder layout is used instead of `--onefile` because GTK apps start
  faster and are more reliable when their data files live on disk.

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| New / Open / Save / Save As | `Ctrl+N` / `Ctrl+O` / `Ctrl+S` / `Ctrl+Shift+S` |
| Close document / Quit | `Ctrl+W` / `Ctrl+Q` |
| Export PDF / Print preview | `Ctrl+Shift+E` / `Ctrl+P` |
| Undo / Redo | `Ctrl+Z` / `Ctrl+Shift+Z` or `Ctrl+Y` |
| Bold / Italic / Underline | `Ctrl+B` / `Ctrl+I` / `Ctrl+U` |
| Clear formatting | `Ctrl+M` |
| Normal text / Heading 1–6 | `Ctrl+Alt+0` / `Ctrl+Alt+1…6` |
| Quote / Code block | `Ctrl+Alt+Q` / `Ctrl+Alt+C` |
| Insert image / table / link / rule | `Ctrl+Alt+I` / `Ctrl+Alt+T` / `Ctrl+K` / `Ctrl+Alt+H` |
| Page break / Insert date | `Ctrl+Enter` / `Ctrl+Alt+D` |
| Find / Find next / previous / Replace | `Ctrl+F` / `F3` / `Shift+F3` / `Ctrl+H` |
| Focus mode / Typewriter / Fullscreen | `Ctrl+Shift+F` / `Ctrl+Shift+T` / `F11` |
| Toggle sidebar / Status bar | `F9` / — |
| Zoom in / out / reset | `Ctrl++` / `Ctrl+-` / `Ctrl+0` |
| Command palette | `Ctrl+Shift+P` |
| AI writing assistant | `Ctrl+Shift+A` |
| Spell checking | `F7` |
| Preferences / Shortcuts / About | `Ctrl+,` / `Ctrl+?` / — |

## Project layout

```text
fanword/
  app.py            Application lifecycle, accelerators, recovery prompt
  window.py         Main window, action registry, toolbar, status bar, exports
  editor_core.py    Text buffer, tags, page metrics, outline/stats, spellcheck hooks
  formatting.py     Inline/paragraph formatting, lists, tables, images, links
  image_widget.py   Resizable inline image widget with drag handle and selection
  searching.py      Find & replace, spell checking, clipboard, context menu
  dialogs.py        Find bar, command palette, preferences, page setup, shortcuts…
  panels.py         Theme popover, special-character picker
  ai.py             AI providers, API-key config, streaming chat + image generation
  ai_panel.py       AI Assistant sidebar chat, image/photo actions + setup dialog
  photos.py         Free photo search (Openverse + Wikimedia) and download client
  photo_dialog.py   Image prompt dialog and PhotoSearchDialog with thumbnail grid
  themes.py         11 palette-driven themes + accent colours + CSS generation
  model.py          Document model, .fanword format, recovery, page sizes
  importers.py      HTML/Markdown/plain-text and Office import
  exporters.py      HTML/Markdown/TXT/Office exporters
  pdf.py            Built-in vector PDF renderer (PangoCairo)
  templates.py      Built-in templates
  data/style.css    Base stylesheet
packaging/
  fanword_entry.py  PyInstaller entry point
  install-desktop.sh, SVG icon, .desktop entry
FanWord.spec        PyInstaller specification
build_pyinstaller.sh
```

## License / provenance

FanWord is an AI vibe-coded project: the implementation, stylesheet, themes and
documentation were generated with AI assistance and assembled into a working
GTK application.
