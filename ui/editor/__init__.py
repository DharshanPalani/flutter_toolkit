"""Built-in lightweight code editor for Flutter Toolkit projects.

The package is intentionally layered so new editing modes (for example a visual
XML layout designer) can be added without touching the file-open/save flow:

* :mod:`ui.editor.file_types` – language and mode registry keyed by file name.
* :mod:`ui.editor.document` – on-disk text handling.
* :mod:`ui.editor.highlighter` – Qt syntax highlighting rules.
* :mod:`ui.editor.code_editor` – the ``QPlainTextEdit`` based editor widget.
* :mod:`ui.editor.find_bar` – find and replace.
* :mod:`ui.editor.file_tree` – project explorer.
* :mod:`ui.editor.tab` – one open file (document + views).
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

__all__ = [
    "MODE_CODE",
    "MODE_DESIGN",
    "CodeEditor",
    "EditorMode",
    "LanguageSpec",
    "editor_modes_for_path",
    "is_editable_path",
    "is_xml_layout",
    "language_for_path",
]
