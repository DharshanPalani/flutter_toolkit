"""A single open file inside the editor: document state plus its views."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ui.editor.code_editor import CodeEditor
from ui.editor.document import FileDocument
from ui.editor.file_types import (
    MODE_CODE,
    LanguageSpec,
    editor_modes_for_path,
    language_for_path,
)
from ui.editor.find_bar import FindReplaceBar


class FileEditorTab(QWidget):
    """Hosts the editing views of one file.

    Only the Code view exists today. Keeping the views in a
    :class:`QStackedWidget` with a mode selector means a future Design view for
    XML layouts can be added without changing how tabs are opened or saved.
    """

    modified_changed = Signal(bool)
    cursor_position_changed = Signal()

    def __init__(self, path: str | Path, dark: bool = False, parent=None):
        super().__init__(parent)
        self.document = FileDocument.load(path)
        self.language: LanguageSpec = language_for_path(self.document.path)
        self.modes = editor_modes_for_path(self.document.path)
        self._dark = dark
        self._mode_views: dict[str, QWidget] = {}
        self._mode_id = MODE_CODE

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._mode_row = QWidget()
        self._mode_row.setObjectName("editorModeRow")
        mode_layout = QHBoxLayout(self._mode_row)
        mode_layout.setContentsMargins(8, 4, 8, 4)
        mode_layout.setSpacing(6)
        mode_label = QLabel("Mode")
        mode_label.setObjectName("editorModeLabel")
        mode_layout.addWidget(mode_label)
        self.mode_selector = QComboBox()
        self.mode_selector.setObjectName("editorModeSelector")
        self._populate_modes()
        self.mode_selector.currentIndexChanged.connect(self._on_mode_selected)
        mode_layout.addWidget(self.mode_selector)
        mode_layout.addStretch(1)
        layout.addWidget(self._mode_row)
        self._mode_row.setVisible(len(self.modes) > 1)

        self._view_stack = QStackedWidget()
        self.editor = CodeEditor(self.language, dark)
        self.editor.setPlainText(self.document.text)
        self.editor.document().setModified(False)
        self._register_view(MODE_CODE, self.editor)
        layout.addWidget(self._view_stack, 1)

        self.find_bar = FindReplaceBar()
        self.find_bar.attach(self.editor)
        layout.addWidget(self.find_bar)

        self.editor.document().modificationChanged.connect(self._on_modified_changed)
        self.editor.cursorPositionChanged.connect(self.cursor_position_changed)

    def _populate_modes(self) -> None:
        for mode in self.modes:
            self.mode_selector.addItem(mode.label, mode.id)
            index = self.mode_selector.count() - 1
            if not mode.available:
                model_item = self.mode_selector.model().item(index)
                if model_item is not None:
                    model_item.setEnabled(False)
                self.mode_selector.setItemData(
                    index,
                    mode.description or "Coming soon",
                    Qt.ItemDataRole.ToolTipRole,
                )
        self.mode_selector.setCurrentIndex(0)

    def _register_view(self, mode_id: str, widget: QWidget) -> None:
        self._mode_views[mode_id] = widget
        self._view_stack.addWidget(widget)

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

    def is_modified(self) -> bool:
        return self.editor.document().isModified()

    def has_unsaved_changes(self) -> bool:
        return self.is_modified()

    def display_title(self) -> str:
        """Tab label: the file name plus a dot when there are unsaved edits."""
        return f"{self.file_name} •" if self.has_unsaved_changes() else self.file_name

    def cursor_summary(self) -> str:
        cursor = self.editor.textCursor()
        return f"Ln {cursor.blockNumber() + 1}, Col {cursor.positionInBlock() + 1}"

    # Actions

    def save(self) -> None:
        self.document.save(self.editor.toPlainText())
        self.editor.document().setModified(False)

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.editor.refresh_theme(dark)

    def focus_editor(self) -> None:
        self.editor.setFocus()

    def show_find(self, replace: bool = False) -> None:
        self.find_bar.open_for(replace)

    def _on_modified_changed(self, modified: bool) -> None:
        self.document.modified = modified
        self.modified_changed.emit(modified)

    def _on_mode_selected(self, _index: int) -> None:
        mode_id = self.mode_selector.currentData()
        if mode_id is None or mode_id == self._mode_id:
            return
        view = self._mode_views.get(mode_id)
        if view is None:
            self._sync_mode_selector()
            return
        self._mode_id = mode_id
        self._view_stack.setCurrentWidget(view)

    def _sync_mode_selector(self) -> None:
        index = self.mode_selector.findData(self._mode_id)
        if index >= 0:
            self.mode_selector.blockSignals(True)
            self.mode_selector.setCurrentIndex(index)
            self.mode_selector.blockSignals(False)
