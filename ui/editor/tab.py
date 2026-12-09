"""A single open file inside the editor: document state plus its views."""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ui.designer.layout_designer import LayoutDesigner
from ui.editor.code_editor import CodeEditor
from ui.editor.document import FileDocument
from ui.editor.file_types import (
    MODE_CODE,
    MODE_DESIGN,
    LanguageSpec,
    editor_modes_for_path,
    language_for_path,
)
from ui.editor.find_bar import FindReplaceBar


class FileEditorTab(QWidget):
    """Hosts the editing views of one file.

    Code mode is the text editor. Android layout XML files also get a Design
    mode backed by :class:`~ui.designer.layout_designer.LayoutDesigner`, and
    that is the mode those files open in.

    For those files the two modes are one layout: the designer reads the code
    view's text when it is shown and writes its own changes back as a real edit,
    so undo, the dirty marker and saving keep working without either mode owning
    the file.
    """

    modified_changed = Signal(bool)
    cursor_position_changed = Signal()
    mode_changed = Signal(str)
    # ``message, success`` for the status bar; used when a layout is unreadable.
    notice_requested = Signal(str, bool)

    def __init__(self, path: str | Path, dark: bool = False, parent=None):
        super().__init__(parent)
        self.document = FileDocument.load(path)
        self.language: LanguageSpec = language_for_path(self.document.path)
        self.modes = editor_modes_for_path(self.document.path)
        self._dark = dark
        self._mode_views: dict[str, QWidget] = {}
        self._mode_id = self.modes[0].id
        # The code the designer was last built from, so switching to Design can
        # skip a reparse that would throw the current tree (and its preserved
        # attributes) away.
        self._design_text: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._view_stack = QStackedWidget()
        self.editor = CodeEditor(self.language, dark)
        self.editor.setPlainText(self.document.text)
        self.editor.document().setModified(False)
        self._register_view(MODE_CODE, self.editor)

        self.design: LayoutDesigner | None = None
        if any(mode.id == MODE_DESIGN for mode in self.modes):
            self.design = LayoutDesigner(self.document.path, dark)
            self.design.mode_requested.connect(self.set_mode)
            self.design.layout_changed.connect(self._on_design_changed)
            self.design.notice_requested.connect(self.notice_requested.emit)
            self._register_view(MODE_DESIGN, self.design)

        layout.addWidget(self._view_stack, 1)

        self.find_bar = FindReplaceBar()
        self.find_bar.attach(self.editor)
        layout.addWidget(self.find_bar)

        self.editor.document().modificationChanged.connect(self._on_modified_changed)
        self.editor.cursorPositionChanged.connect(self.cursor_position_changed)
        self._show_view(self._mode_id)

    def _register_view(self, mode_id: str, widget: QWidget) -> None:
        self._mode_views[mode_id] = widget
        self._view_stack.addWidget(widget)

    def _show_view(self, mode_id: str) -> None:
        view = self._mode_views.get(mode_id)
        if view is None:
            return
        if self.design is not None and mode_id == MODE_DESIGN:
            self._sync_design_from_code()
        self._mode_id = mode_id
        self._view_stack.setCurrentWidget(view)
        if self.design is not None:
            self.design.set_mode(mode_id)

    # Design and code

    def _sync_design_from_code(self) -> None:
        """Build the design from the code when the text changed since last time."""
        if self.design is None:
            return
        text = self.editor.toPlainText()
        if text == self._design_text:
            return
        self._design_text = text
        error = self.design.load_xml(text)
        if error is not None:
            self.notice_requested.emit(
                f"Design mode cannot show this layout. {error}", False
            )

    def _on_design_changed(self) -> None:
        """Write a design edit into the code view as one ordinary edit."""
        if self.design is None:
            return
        text = self.design.to_xml()
        if text is None:
            # The layout could not be read, so the banner explains why; the file
            # is never replaced by a tree the designer only partly understands.
            return
        self._design_text = text
        self._replace_code(text)

    def _replace_code(self, text: str) -> bool:
        """Replace the whole code view in one undo step; ``True`` if it changed."""
        if self.editor.toPlainText() == text:
            return False
        cursor = QTextCursor(self.editor.document())
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        return True

    # Identity and state

    @property
    def path(self) -> Path:
        return self.document.path

    @property
    def file_name(self) -> str:
        return self.document.path.name

    @property
    def mode_id(self) -> str:
        return self._mode_id

    @property
    def mode_views(self) -> dict[str, QWidget]:
        """The widgets backing each mode, keyed by mode id."""
        return dict(self._mode_views)

    def is_modified(self) -> bool:
        return self.editor.document().isModified()

    def has_unsaved_changes(self) -> bool:
        return self.is_modified()

    def display_title(self) -> str:
        """Tab label: just the file name; unsaved state is drawn by the tab bar."""
        return self.file_name

    def cursor_summary(self) -> str:
        cursor = self.editor.textCursor()
        return f"Ln {cursor.blockNumber() + 1}, Col {cursor.positionInBlock() + 1}"

    # Modes

    def set_mode(self, mode_id: str) -> None:
        """Switch this file between its views, e.g. Design and Code."""
        if mode_id == self._mode_id or mode_id not in self._mode_views:
            return
        self._show_view(mode_id)
        self.mode_changed.emit(mode_id)
        self.cursor_position_changed.emit()

    def has_mode(self, mode_id: str) -> bool:
        return mode_id in self._mode_views

    # Actions

    def save(self) -> None:
        self.document.save(self.editor.toPlainText())
        self.editor.document().setModified(False)

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.editor.refresh_theme(dark)
        if self.design is not None:
            self.design.refresh_theme(dark)

    def focus_editor(self) -> None:
        if self._mode_id == MODE_CODE:
            self.editor.setFocus()
        elif self.design is not None:
            self.design.palette.list.setFocus()

    def show_find(self, replace: bool = False) -> None:
        # Searching is a text operation, so it always lands in the code view.
        self.set_mode(MODE_CODE)
        self.find_bar.open_for(replace)

    def _on_modified_changed(self, modified: bool) -> None:
        self.document.modified = modified
        self.modified_changed.emit(modified)

