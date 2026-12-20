"""The FanWord editor widget: formatting + search/spell + core."""

from __future__ import annotations

from .editor_core import EditorBase
from .formatting import FormattingMixin
from .searching import SearchSpellMixin


class Editor(FormattingMixin, SearchSpellMixin, EditorBase):
    """Rich-text editor used by every FanWord window."""

    pass
