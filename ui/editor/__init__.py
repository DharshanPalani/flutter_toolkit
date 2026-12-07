"""Built-in lightweight code editor for Flutter Toolkit projects.

The package is intentionally layered so new editing modes (for example a visual
XML layout designer) can be added without touching the file-open/save flow:

* :mod:`ui.editor.file_types` – language and mode registry keyed by file name.
* :mod:`ui.editor.document` – on-disk text handling.
* :mod:`ui.editor.highlighter` – Qt syntax highlighting rules.
* :mod:`ui.editor.code_editor` – the ``QPlainTextEdit`` based editor widget.
* :mod:`ui.editor.find_bar` – find and replace.
* :mod:`ui.editor.file_tree` – project explorer, with collapsed single-child
  directory chains.
* :mod:`ui.editor.explorer_delegate` – row painting for the explorer.
* :mod:`ui.editor.file_icons` – the explorer's vector icon set.
* :mod:`ui.editor.tab` – one open file (document + views).
* :mod:`ui.editor.tab_bar` – the editor's tab strip.
* :mod:`ui.editor.mode_switch` – the Design / Code switch in the toolbar.
* :mod:`ui.editor.panel` – the bottom panel (problems, output, run, build).
* :mod:`ui.editor.palette` – colours shared by the self-painted widgets.

The visual layout designer lives in :mod:`ui.designer`; the tab mounts it as the
Design mode of Android layout XML files.
"""

from ui.editor.code_editor import CodeEditor
from ui.editor.file_types import (
    MODE_CODE,
    MODE_DESIGN,
    EditorMode,
    LanguageSpec,
    editor_modes_for_path,
    is_editable_path,
    is_xml_layout,
    language_for_path,
)
from ui.editor.panel import EditorPanel

__all__ = [
    "MODE_CODE",
    "MODE_DESIGN",
    "CodeEditor",
    "EditorMode",
    "EditorPanel",
    "LanguageSpec",
    "editor_modes_for_path",
    "is_editable_path",
    "is_xml_layout",
    "language_for_path",
]
