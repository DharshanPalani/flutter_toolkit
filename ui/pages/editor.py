"""The editor workspace: project explorer, file tabs and editor toolbars."""

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui.editor.file_tree import ProjectFileTree
from ui.editor.tab import FileEditorTab
from ui.theme import DARK_THEME, current_theme, set_widget_stylesheet

_EDITOR_STYLE = """
    QWidget#editorWorkspace {
        background-color: #FFFFFF;
        color: #242424;
    }
    QWidget#editorToolbar {
        background-color: #EFF6FF;
        border-bottom: 1px solid #DBEAFE;
    }
    QPushButton#editorToolButton {
        background-color: #FFFFFF;
        color: #343434;
        border: 1px solid #BFDBFE;
        border-radius: 4px;
        padding: 0 10px;
        font-size: 12px;
        font-weight: 500;
        min-height: 28px;
    }
    QPushButton#editorToolButton:hover {
        background-color: #DBEAFE;
    }
    QPushButton#editorToolButton:disabled {
        color: #A3A3A3;
        border-color: #E5E7EB;
        background-color: #F8FAFC;
    }
    QPushButton#editorPrimaryButton {
        background-color: #2563EB;
        color: #FFFFFF;
        border: 1px solid #2563EB;
        border-radius: 4px;
        padding: 0 12px;
        font-size: 12px;
        font-weight: 600;
        min-height: 28px;
    }
    QPushButton#editorPrimaryButton:hover {
        background-color: #1D4ED8;
    }
    QPushButton#editorPrimaryButton:disabled {
        background-color: #93B4F5;
        color: #FFFFFF;
        border-color: #93B4F5;
    }
    QLabel#editorProjectLabel {
        color: #282828;
        font-size: 13px;
        font-weight: 650;
    }
    QWidget#editorExplorer {
        background-color: #F8FAFC;
        border-right: 1px solid #DBEAFE;
    }
    QLabel#editorExplorerHeading {
        color: #77756F;
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1px;
    }
    QTreeWidget#projectTree {
        background-color: transparent;
        border: none;
        outline: none;
        color: #343434;
        font-size: 12px;
    }
    QTreeWidget#projectTree::item {
        padding: 3px 2px;
        border-radius: 4px;
    }
    QTreeWidget#projectTree::item:hover {
        background-color: #EFF6FF;
    }
    QTreeWidget#projectTree::item:selected {
        background-color: #DBEAFE;
        color: #242424;
    }
    QTabWidget#editorTabs::pane {
        border: none;
        border-top: 1px solid #DBEAFE;
        background-color: #FFFFFF;
    }
    QTabWidget#editorTabs QTabBar::tab {
        background-color: #F3F4F6;
        color: #525252;
        border: 1px solid #E5E7EB;
        border-bottom: none;
        border-top-left-radius: 4px;
        border-top-right-radius: 4px;
        padding: 5px 10px;
        margin-right: 2px;
        font-size: 12px;
    }
    QTabWidget#editorTabs QTabBar::tab:selected {
        background-color: #FFFFFF;
        color: #171717;
        border-color: #DBEAFE;
    }
    QWidget#editorModeRow {
        background-color: #F8FAFC;
    }
    QLabel#editorModeLabel {
        color: #77756F;
        font-size: 11px;
        font-weight: 600;
    }
    QComboBox#editorModeSelector {
        background-color: #FFFFFF;
        color: #242424;
        border: 1px solid #D4D4D4;
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 11px;
        min-height: 20px;
    }
    QPlainTextEdit#codeEditor {
        background-color: #FFFFFF;
        color: #171717;
        border: none;
        selection-background-color: #DBEAFE;
        selection-color: #171717;
        font-family: Consolas;
        font-size: 12px;
        padding: 4px;
    }
    QLabel#editorEmptyHint {
        color: #77756F;
        font-size: 12px;
        background-color: #FFFFFF;
    }
    QWidget#editorStatusBar {
        background-color: #EFF6FF;
        border-top: 1px solid #DBEAFE;
    }
    QLabel#editorFileNameLabel {
        color: #242424;
        font-size: 11px;
        font-weight: 600;
    }
    QLabel#editorNoticeLabel {
        color: #77756F;
        font-size: 11px;
    }
    QLabel#editorPositionLabel {
        color: #77756F;
        font-size: 11px;
    }
"""


class EditorPage(QWidget):
    """Edit a project's files without leaving Flutter Toolkit."""

    back_clicked = Signal()
    show_console_clicked = Signal()
    run_project_clicked = Signal()
    open_project_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("editorWorkspace")
        set_widget_stylesheet(self, _EDITOR_STYLE)

        self._project: dict | None = None
        self._dark = current_theme() == DARK_THEME
        self._tabs_by_path: dict[str, FileEditorTab] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_toolbar())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_explorer())
        splitter.addWidget(self._build_editor_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([260, 1180])
        layout.addWidget(splitter, 1)

        self._install_shortcuts()
        self._update_project_actions()
        self._update_actions()
        self._update_status()

    # Construction

    def _build_toolbar(self) -> QWidget:
        toolbar = QWidget()
        toolbar.setObjectName("editorToolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(12, 6, 12, 6)
        toolbar_layout.setSpacing(8)

        self.back_button = QPushButton("‹  Projects")
        self.back_button.setObjectName("editorToolButton")
        self.back_button.setToolTip("Back to your projects")
        self.back_button.clicked.connect(self.back_clicked)
        toolbar_layout.addWidget(self.back_button)

        self.project_label = QLabel("No project")
        self.project_label.setObjectName("editorProjectLabel")
        toolbar_layout.addWidget(self.project_label, 1)

        self.undo_button = self._tool_button("Undo", "Undo (Ctrl+Z)")
        self.undo_button.clicked.connect(self._undo)
        toolbar_layout.addWidget(self.undo_button)

        self.redo_button = self._tool_button("Redo", "Redo (Ctrl+Y)")
        self.redo_button.clicked.connect(self._redo)
        toolbar_layout.addWidget(self.redo_button)

        self.find_button = self._tool_button("Find", "Find (Ctrl+F)")
        self.find_button.clicked.connect(lambda: self.show_find(False))
        toolbar_layout.addWidget(self.find_button)

        self.replace_button = self._tool_button("Replace", "Find and replace (Ctrl+H)")
        self.replace_button.clicked.connect(lambda: self.show_find(True))
        toolbar_layout.addWidget(self.replace_button)

        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("editorPrimaryButton")
        self.save_button.setToolTip("Save the current file (Ctrl+S)")
        self.save_button.clicked.connect(self.save_current)
        toolbar_layout.addWidget(self.save_button)

        self.save_all_button = self._tool_button(
            "Save All", "Save all files (Ctrl+Shift+S)"
        )
        self.save_all_button.clicked.connect(self.save_all)
        toolbar_layout.addWidget(self.save_all_button)

        toolbar_layout.addSpacing(8)

        self.console_button = self._tool_button(
            "Console",
            "Show build and run details in the project console (Ctrl+Shift+C)",
        )
        self.console_button.clicked.connect(self.show_console_clicked)
        toolbar_layout.addWidget(self.console_button)

        self.run_button = QPushButton("Run")
        self.run_button.setObjectName("editorPrimaryButton")
        self.run_button.setToolTip("Run the project on the emulator (F5)")
        self.run_button.clicked.connect(self.run_project_clicked)
        toolbar_layout.addWidget(self.run_button)

        self.vscode_button = self._tool_button(
            "VS Code", "Open the project folder in Visual Studio Code"
        )
        self.vscode_button.clicked.connect(self.open_project_clicked)
        toolbar_layout.addWidget(self.vscode_button)
        return toolbar

    def _tool_button(self, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("editorToolButton")
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def _build_explorer(self) -> QWidget:
        explorer = QWidget()
        explorer.setObjectName("editorExplorer")
        explorer.setMinimumWidth(170)
        explorer_layout = QVBoxLayout(explorer)
        explorer_layout.setContentsMargins(10, 8, 6, 8)
        explorer_layout.setSpacing(6)
        heading = QLabel("PROJECT FILES")
        heading.setObjectName("editorExplorerHeading")
        explorer_layout.addWidget(heading)
        self.file_tree = ProjectFileTree()
        self.file_tree.file_open_requested.connect(self.open_file)
        explorer_layout.addWidget(self.file_tree, 1)
        return explorer

    def _build_editor_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("editorPanel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("editorTabs")
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)

        self.empty_hint = QLabel("Open a file from the project tree to start editing.")
        self.empty_hint.setObjectName("editorEmptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)

        self._content_stack = QStackedWidget()
        self._content_stack.addWidget(self.empty_hint)
        self._content_stack.addWidget(self.tabs)
        panel_layout.addWidget(self._content_stack, 1)
        panel_layout.addWidget(self._build_status_bar())
        return panel

    def _build_status_bar(self) -> QWidget:
        status_bar = QWidget()
        status_bar.setObjectName("editorStatusBar")
        status_layout = QHBoxLayout(status_bar)
        status_layout.setContentsMargins(10, 4, 10, 4)
        status_layout.setSpacing(10)

        self.file_status_label = QLabel("No file open")
        self.file_status_label.setObjectName("editorFileNameLabel")
        status_layout.addWidget(self.file_status_label)

        self.notice_label = QLabel("")
        self.notice_label.setObjectName("editorNoticeLabel")
        status_layout.addWidget(self.notice_label, 1)

        self.position_label = QLabel("")
        self.position_label.setObjectName("editorPositionLabel")
        status_layout.addWidget(self.position_label)
        return status_bar

    def _install_shortcuts(self) -> None:
        context = Qt.ShortcutContext.WidgetWithChildrenShortcut
        shortcuts = (
            (QKeySequence.StandardKey.Save, self.save_current),
            (QKeySequence.StandardKey.Find, lambda: self.show_find(False)),
            (QKeySequence("Ctrl+H"), lambda: self.show_find(True)),
            (QKeySequence("Ctrl+Shift+S"), self.save_all),
            (QKeySequence("Ctrl+W"), self.close_current_tab),
            (QKeySequence("F5"), self.run_project_clicked),
            (QKeySequence("Ctrl+Shift+C"), self.show_console_clicked),
        )
        for sequence, handler in shortcuts:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(context)
            shortcut.activated.connect(handler)

    # Project handling

    def set_project(self, project: dict | None) -> None:
        """Point the editor at ``project``; existing tabs are dropped silently.

        Call :meth:`confirm_discard_changes` first when switching projects from
        outside the page so unsaved work is not thrown away without warning.
        """
        if not project:
            self._project = None
            self.project_label.setText("No project")
            self.file_tree.set_root(None)
            self.close_all_tabs(confirm=False)
            self._update_project_actions()
            self._update_actions()
            self._update_status()
            return

        project_path = str(project.get("path", ""))
        if self._project and str(self._project.get("path", "")) == project_path:
            self._project = project
            self._update_project_actions()
            return

        self._project = project
        self.project_label.setText(
            str(project.get("name") or Path(project_path).name or "Project")
        )
        self.project_label.setToolTip(project_path)
        self.file_tree.set_root(project_path or None)
        self.close_all_tabs(confirm=False)
        self._set_notice("")
        self._update_project_actions()
        self._update_actions()
        self._update_status()

    @property
    def project(self) -> dict | None:
        return self._project

    @property
    def project_root(self) -> Path | None:
        if not self._project:
            return None
        path = self._project.get("path")
        return Path(path) if path else None

    def _is_inside_project(self, path: Path) -> bool:
        root = self.project_root
        if root is None:
            return False
        try:
            root_key = os.path.normcase(str(root.resolve()))
            path_key = os.path.normcase(str(path.resolve()))
        except OSError:
            return False
        return path_key == root_key or path_key.startswith(root_key + os.sep)

    # Tabs

    def tab_count(self) -> int:
        return self.tabs.count()

    def current_tab(self) -> FileEditorTab | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, FileEditorTab) else None

    def open_tabs(self) -> list[FileEditorTab]:
        return [
            self.tabs.widget(index)
            for index in range(self.tabs.count())
            if isinstance(self.tabs.widget(index), FileEditorTab)
        ]

    def open_file(self, path: str) -> FileEditorTab | None:
        """Open ``path`` in a tab (or focus it when it is already open)."""
        target = Path(path)
        if self.project_root is None:
            self._set_notice("Select a project before opening files.", False)
            return None
        if not self._is_inside_project(target):
            self._set_notice("Only files inside the project can be edited.", False)
            return None

        key = os.path.normcase(str(target.resolve()))
        existing = self._tabs_by_path.get(key)
        if existing is not None:
            self.tabs.setCurrentWidget(existing)
            existing.focus_editor()
            return existing

        try:
            tab = FileEditorTab(target, self._dark)
        except (OSError, ValueError) as error:
            self._set_notice(str(error), False)
            return None

        self._tabs_by_path[key] = tab
        index = self.tabs.addTab(tab, tab.display_title())
        self.tabs.setTabToolTip(index, str(tab.path))
        tab.modified_changed.connect(
            lambda _modified, tab=tab: self._on_tab_modified(tab)
        )
        tab.cursor_position_changed.connect(self._update_status)
        tab.editor.undoAvailable.connect(self._update_actions)
        tab.editor.redoAvailable.connect(self._update_actions)
        self.tabs.setCurrentWidget(tab)
        tab.focus_editor()
        self._set_notice(f"Opened {tab.file_name}.", True)
        return tab

    def close_current_tab(self) -> bool:
        index = self.tabs.currentIndex()
        if index < 0:
            return True
        return self.close_tab(index)

    def close_tab(self, index: int) -> bool:
        tab = self.tabs.widget(index)
        if not isinstance(tab, FileEditorTab):
            return True
        if tab.has_unsaved_changes() and not self._confirm_discard_tab(tab):
            return False
        self._remove_tab(tab)
        return True

    def _remove_tab(self, tab: FileEditorTab) -> None:
        index = self.tabs.indexOf(tab)
        if index < 0:
            return
        self.tabs.removeTab(index)
        self._tabs_by_path.pop(os.path.normcase(str(tab.path.resolve())), None)
        tab.deleteLater()
        self._update_actions()
        self._update_status()

    def close_all_tabs(self, confirm: bool = True) -> bool:
        if confirm and not self.confirm_discard_changes("close the editor"):
            return False
        while self.tabs.count():
            tab = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if isinstance(tab, FileEditorTab):
                self._tabs_by_path.pop(
                    os.path.normcase(str(tab.path.resolve())),
                    None,
                )
            tab.deleteLater()
        self._update_actions()
        self._update_status()
        return True

    # Saving

    def save_current(self) -> bool:
        tab = self.current_tab()
        if tab is None:
            return False
        return self._save_tab(tab)

    def save_all(self) -> bool:
        saved_any = False
        for tab in self.open_tabs():
            if not tab.has_unsaved_changes():
                continue
            if not self._save_tab(tab):
                return saved_any
            saved_any = True
        if not saved_any:
            self._set_notice("Nothing to save.", True)
        return saved_any

    def _save_tab(self, tab: FileEditorTab) -> bool:
        try:
            tab.save()
        except OSError as error:
            self._set_notice(f"Could not save {tab.file_name}: {error}", False)
            QMessageBox.warning(self, "Save failed", f"Could not save {tab.path}.\n\n{error}")
            return False
        self._set_notice(f"Saved {tab.file_name}.", True)
        self._update_actions()
        self._update_status()
        return True

    # Editor commands

    def _undo(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.editor.undo()

    def _redo(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.editor.redo()

    def show_find(self, replace: bool = False) -> None:
        tab = self.current_tab()
        if tab is None:
            self._set_notice("Open a file to search in it.", False)
            return
        tab.show_find(replace)

    # Status and theme

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        for tab in self.open_tabs():
            tab.refresh_theme(dark)

    def _set_notice(self, message: str, success: bool = True) -> None:
        color = "#15803D" if success else "#A33A32"
        set_widget_stylesheet(self.notice_label, f"color: {color};")
        self.notice_label.setText(message)

    def _update_project_actions(self) -> None:
        has_project = self._project is not None
        for button in (
            self.console_button,
            self.run_button,
            self.vscode_button,
        ):
            button.setEnabled(has_project)

    def set_running(self, running: bool) -> None:
        """Keep the toolbar's run button in sync with the run state."""
        if running:
            self.run_button.setText("Stop")
            self.run_button.setToolTip("Stop the running project (F5)")
        else:
            self.run_button.setText("Run")
            self.run_button.setToolTip("Run the project on the emulator (F5)")

    def _update_actions(self) -> None:
        tab = self.current_tab()
        has_tab = tab is not None
        can_undo = False
        can_redo = False
        if tab is not None:
            document = tab.editor.document()
            can_undo = document.isUndoAvailable()
            can_redo = document.isRedoAvailable()
        self.undo_button.setEnabled(can_undo)
        self.redo_button.setEnabled(can_redo)
        self.find_button.setEnabled(has_tab)
        self.replace_button.setEnabled(has_tab)
        self.save_button.setEnabled(has_tab and tab.has_unsaved_changes())
        self.save_all_button.setEnabled(
            any(t.has_unsaved_changes() for t in self.open_tabs())
        )

    def _update_status(self) -> None:
        tab = self.current_tab()
        if tab is None:
            self._content_stack.setCurrentWidget(self.empty_hint)
            self.file_status_label.setText("No file open")
            self.position_label.setText("")
            return
        self._content_stack.setCurrentWidget(self.tabs)
        self.file_status_label.setText(
            f"{tab.file_name}  ·  {tab.language.label}  ·  {tab.document.newline_label}"
        )
        self.position_label.setText(tab.cursor_summary())

    def _on_current_tab_changed(self, _index: int) -> None:
        self._update_actions()
        self._update_status()

    def _on_tab_modified(self, tab: FileEditorTab) -> None:
        index = self.tabs.indexOf(tab)
        if index >= 0:
            self.tabs.setTabText(index, tab.display_title())
        self._update_actions()
        self._update_status()

    # Unsaved-change guards

    def has_unsaved_changes(self) -> bool:
        return any(tab.has_unsaved_changes() for tab in self.open_tabs())

    def confirm_discard_changes(self, action: str = "continue") -> bool:
        """Ask the user about unsaved edits before leaving the editor.

        Returns ``True`` when it is safe to ``action`` (edits saved or
        discarded) and ``False`` when the user cancelled.
        """
        dirty = [tab for tab in self.open_tabs() if tab.has_unsaved_changes()]
        if not dirty:
            return True

        names = ", ".join(tab.file_name for tab in dirty[:3])
        if len(dirty) > 3:
            names += f" and {len(dirty) - 3} more"
        box = QMessageBox(self)
        box.setWindowTitle("Unsaved changes")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"{len(dirty)} file(s) have unsaved changes: {names}.")
        box.setInformativeText(f"Save before you {action}?")
        save_button = box.addButton("Save All", QMessageBox.ButtonRole.AcceptRole)
        discard_button = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(save_button)
        box.exec()

        clicked = box.clickedButton()
        if clicked is save_button:
            return not any(
                tab.has_unsaved_changes() and not self._save_tab(tab) for tab in dirty
            )
        if clicked is discard_button:
            return True
        return False

    def _confirm_discard_tab(self, tab: FileEditorTab) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Unsaved changes")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"{tab.file_name} has unsaved changes.")
        box.setInformativeText("Save before closing the tab?")
        save_button = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        discard_button = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(save_button)
        box.exec()

        clicked = box.clickedButton()
        if clicked is save_button:
            return self._save_tab(tab)
        if clicked is discard_button:
            return True
        return False



