"""The editor workspace: project explorer, file tabs and the bottom panel.

Layout follows the proportions of a desktop IDE: a quiet header, an explorer on
the left, the tabbed code area on the right and one dockable panel underneath
that holds problems, output, the run session and build progress. The panel is
hidden until it is needed so the code area keeps the full height.
"""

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
from ui.editor.file_types import MODE_CODE
from ui.editor.mode_switch import ModeSwitch
from ui.editor.panel import TAB_TERMINAL, EditorPanel
from ui.editor.tab import FileEditorTab
from ui.editor.tab_bar import EditorTabBar
from ui.theme import DARK_THEME, current_theme, set_widget_stylesheet

_EDITOR_STYLE = """
    QWidget#editorWorkspace {
        background-color: #FFFFFF;
        color: #242424;
    }
    QWidget#editorWorkspace QLabel {
        background-color: transparent;
    }
    QWidget#editorToolbar {
        background-color: #F8F8F8;
        border-bottom: 1px solid #E5E5E5;
    }
    QPushButton#editorToolButton {
        background-color: transparent;
        color: #343434;
        border: 1px solid transparent;
        border-radius: 3px;
        padding: 0 8px;
        font-size: 12px;
        min-height: 24px;
    }
    QPushButton#editorToolButton:hover {
        background-color: #ECECEC;
        border-color: #E5E5E5;
    }
    QPushButton#editorToolButton:pressed {
        background-color: #E4EAF3;
    }
    QPushButton#editorToolButton:disabled {
        color: #8C8C8C;
    }
    QPushButton#editorPrimaryButton {
        background-color: #2563EB;
        color: #FFFFFF;
        border: none;
        border-radius: 3px;
        padding: 0 14px;
        font-size: 12px;
        font-weight: 600;
        min-height: 24px;
    }
    QPushButton#editorPrimaryButton:hover {
        background-color: #1D4ED8;
    }
    QPushButton#editorPrimaryButton:disabled {
        background-color: #93B4F5;
        color: #FFFFFF;
    }
    QLabel#editorProjectLabel {
        color: #242424;
        font-size: 12px;
        font-weight: 600;
    }
    QWidget#editorExplorer {
        background-color: #F8F8F8;
        border-right: 1px solid #E5E5E5;
    }
    QLabel#editorExplorerHeading {
        color: #8C8C8C;
        font-size: 10px;
        font-weight: 600;
    }
    QWidget#editorExplorerHeader {
        background-color: transparent;
    }
    QTreeWidget#projectTree {
        background-color: transparent;
        border: none;
        outline: none;
    }
    QTabWidget#editorTabs::pane {
        border: none;
        background-color: #FFFFFF;
    }
    QLabel#editorEmptyHint {
        color: #8C8C8C;
        font-size: 12px;
        background-color: #FFFFFF;
    }
    QPlainTextEdit#codeEditor {
        background-color: #FFFFFF;
        color: #242424;
        selection-background-color: #E4EAF3;
        selection-color: #242424;
        font-family: Consolas;
        font-size: 12px;
    }
    QWidget#editorStatusBar {
        background-color: #F8F8F8;
        border-top: 1px solid #E5E5E5;
    }
    QLabel#editorStatusLabel {
        color: #616161;
        font-size: 11px;
    }
    QLabel#editorNoticeLabel {
        color: #616161;
        font-size: 11px;
    }
    QLabel#editorPositionLabel {
        color: #616161;
        font-size: 11px;
    }
    QPushButton#editorStatusButton {
        background-color: transparent;
        color: #616161;
        border: none;
        font-size: 11px;
        padding: 0 6px;
    }
    QPushButton#editorStatusButton:hover {
        color: #242424;
    }
    QPushButton#editorStatusButton:checked {
        color: #242424;
    }
    QSplitter::handle {
        background-color: #E5E5E5;
    }
    QSplitter::handle:hover {
        background-color: #8C8C8C;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 10px;
        margin: 0;
    }
    QScrollBar::handle:vertical {
        background-color: #C8C8C8;
        border-radius: 4px;
        min-height: 24px;
    }
    QScrollBar::handle:vertical:hover {
        background-color: #B0B0B0;
    }
    QScrollBar:horizontal {
        background: transparent;
        height: 10px;
        margin: 0;
    }
    QScrollBar::handle:horizontal {
        background-color: #C8C8C8;
        border-radius: 4px;
        min-width: 24px;
    }
    QScrollBar::handle:horizontal:hover {
        background-color: #B0B0B0;
    }
    QScrollBar::add-line, QScrollBar::sub-line {
        width: 0;
        height: 0;
    }
    QScrollBar::add-page, QScrollBar::sub-page {
        background: transparent;
    }
"""


class EditorPage(QWidget):
    """Edit a project's files without leaving Flutter Toolkit."""

    back_clicked = Signal()
    run_project_clicked = Signal()
    reload_project_clicked = Signal()

    def __init__(self, panel: EditorPanel | None = None):
        super().__init__()
        self.setObjectName("editorWorkspace")
        set_widget_stylesheet(self, _EDITOR_STYLE)

        self._project: dict | None = None
        self._dark = current_theme() == DARK_THEME
        self._tabs_by_path: dict[str, FileEditorTab] = {}
        self._panel_height = 240
        self._running = False
        self._can_reload = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_toolbar())

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setHandleWidth(1)
        self.main_splitter.addWidget(self._build_explorer())
        self.main_splitter.addWidget(self._build_editor_panel())
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([240, 1200])

        self.panel = panel if panel is not None else EditorPanel()
        self.panel.reveal_requested.connect(self._on_panel_reveal_requested)
        self.panel.close_requested.connect(self.hide_panel)
        self.panel.setVisible(False)

        self.body_splitter = QSplitter(Qt.Orientation.Vertical)
        self.body_splitter.setChildrenCollapsible(False)
        self.body_splitter.setHandleWidth(1)
        self.body_splitter.addWidget(self.main_splitter)
        self.body_splitter.addWidget(self.panel)
        self.body_splitter.setStretchFactor(0, 1)
        self.body_splitter.setStretchFactor(1, 0)
        self.body_splitter.setCollapsible(0, False)
        self.body_splitter.setCollapsible(1, False)
        self.body_splitter.setSizes([640, 0])
        layout.addWidget(self.body_splitter, 1)
        layout.addWidget(self._build_status_bar())

        self._install_shortcuts()
        self._update_project_actions()
        self._update_status()

    # Construction

    def _build_toolbar(self) -> QWidget:
        toolbar = QWidget()
        toolbar.setObjectName("editorToolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(8, 5, 10, 5)
        toolbar_layout.setSpacing(6)

        self.back_button = self._tool_button("‹  Projects", "Back to your projects")
        self.back_button.clicked.connect(self.back_clicked)
        toolbar_layout.addWidget(self.back_button)

        self.project_label = QLabel("No project")
        self.project_label.setObjectName("editorProjectLabel")
        self.project_label.setContentsMargins(4, 0, 0, 0)
        toolbar_layout.addWidget(self.project_label)

        toolbar_layout.addStretch(1)

        # Only layout XML files have a second editing mode, so the switch hides
        # itself for every other file and leaves the toolbar unchanged.
        self.mode_switch = ModeSwitch()
        self.mode_switch.setToolTip(
            "Switch between the visual designer and the code editor"
        )
        self.mode_switch.setVisible(False)
        self.mode_switch.mode_changed.connect(self._on_mode_requested)
        toolbar_layout.addWidget(self.mode_switch)

        self.run_button = QPushButton("Run")
        self.run_button.setObjectName("editorPrimaryButton")
        self.run_button.setToolTip("Run the project on the emulator (F5)")
        self.run_button.setFixedHeight(24)
        self.run_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_button.clicked.connect(self.run_project_clicked)
        toolbar_layout.addWidget(self.run_button)

        self.reload_button = self._tool_button(
            "Reload", "Apply a hot reload to the running app"
        )
        self.reload_button.clicked.connect(self.reload_project_clicked)
        toolbar_layout.addWidget(self.reload_button)
        return toolbar

    def _tool_button(self, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("editorToolButton")
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(24)
        return button

    def _build_explorer(self) -> QWidget:
        explorer = QWidget()
        explorer.setObjectName("editorExplorer")
        explorer.setMinimumWidth(180)
        explorer_layout = QVBoxLayout(explorer)
        explorer_layout.setContentsMargins(0, 0, 0, 0)
        explorer_layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("editorExplorerHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 10, 12, 6)
        header_layout.setSpacing(6)
        heading = QLabel("PROJECT FILES")
        heading.setObjectName("editorExplorerHeading")
        header_layout.addWidget(heading, 1)
        explorer_layout.addWidget(header)

        self.file_tree = ProjectFileTree()
        self.file_tree.file_open_requested.connect(self.open_file)
        explorer_layout.addWidget(self.file_tree, 1)
        return explorer

    def _build_editor_panel(self) -> QWidget:
        editor_panel = QWidget()
        editor_panel.setObjectName("editorArea")
        panel_layout = QVBoxLayout(editor_panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)

        self.tab_bar = EditorTabBar()
        self.tabs = QTabWidget()
        self.tabs.setObjectName("editorTabs")
        self.tabs.setTabBar(self.tab_bar)
        self.tabs.setTabsClosable(False)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tab_bar.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)

        self.empty_hint = QLabel(
            "Open a file from the project explorer to start editing."
        )
        self.empty_hint.setObjectName("editorEmptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)

        self._content_stack = QStackedWidget()
        self._content_stack.addWidget(self.empty_hint)
        self._content_stack.addWidget(self.tabs)
        panel_layout.addWidget(self._content_stack, 1)
        return editor_panel

    def _build_status_bar(self) -> QWidget:
        status_bar = QWidget()
        status_bar.setObjectName("editorStatusBar")
        status_layout = QHBoxLayout(status_bar)
        status_layout.setContentsMargins(12, 3, 8, 3)
        status_layout.setSpacing(12)

        self.file_status_label = QLabel("No file open")
        self.file_status_label.setObjectName("editorStatusLabel")
        status_layout.addWidget(self.file_status_label)

        self.notice_label = QLabel("")
        self.notice_label.setObjectName("editorNoticeLabel")
        status_layout.addWidget(self.notice_label, 1)

        self.position_label = QLabel("")
        self.position_label.setObjectName("editorPositionLabel")
        status_layout.addWidget(self.position_label)

        self.panel_toggle_button = QPushButton("Panel")
        self.panel_toggle_button.setObjectName("editorStatusButton")
        self.panel_toggle_button.setCheckable(True)
        self.panel_toggle_button.setToolTip("Show or hide the panel (Ctrl+J)")
        self.panel_toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.panel_toggle_button.setFixedHeight(20)
        self.panel_toggle_button.clicked.connect(self.toggle_panel)
        status_layout.addWidget(self.panel_toggle_button)
        return status_bar

    def _install_shortcuts(self) -> None:
        # Undo and redo stay on the editor's own Ctrl+Z / Ctrl+Y bindings; the
        # toolbar no longer carries buttons for them.
        context = Qt.ShortcutContext.WidgetWithChildrenShortcut
        shortcuts = (
            (QKeySequence.StandardKey.Save, self.save_current),
            (QKeySequence.StandardKey.Find, lambda: self.show_find(False)),
            (QKeySequence("Ctrl+H"), lambda: self.show_find(True)),
            (QKeySequence("Ctrl+Shift+S"), self.save_all),
            (QKeySequence("Ctrl+W"), self.close_current_tab),
            (QKeySequence("Ctrl+J"), self.toggle_panel),
            (QKeySequence("Ctrl+Shift+C"), self.toggle_panel),
            (QKeySequence("F5"), self.run_project_clicked),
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
        self.tab_bar.set_dirty(index, False)
        tab.modified_changed.connect(
            lambda _modified, tab=tab: self._on_tab_modified(tab)
        )
        tab.cursor_position_changed.connect(self._update_status)
        tab.mode_changed.connect(self._on_tab_mode_changed)
        tab.notice_requested.connect(self._set_notice)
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
        self._update_status()
        return True

    # Editor commands

    def show_find(self, replace: bool = False) -> None:
        tab = self.current_tab()
        if tab is None:
            self._set_notice("Open a file to search in it.", False)
            return
        tab.show_find(replace)

    # Editing modes

    def set_mode(self, mode_id: str) -> None:
        """Switch the current file to ``mode_id`` (Design or Code)."""
        tab = self.current_tab()
        if tab is None:
            return
        tab.set_mode(mode_id)

    def _on_mode_requested(self, mode_id: str) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.set_mode(mode_id)

    def _on_tab_mode_changed(self, _mode_id: str) -> None:
        tab = self.current_tab()
        if tab is not None:
            self.mode_switch.set_mode(tab.mode_id)
        self._update_status()

    def _sync_mode_switch(self, tab: FileEditorTab | None) -> None:
        """Show the toolbar switch only for files with more than one mode."""
        if tab is None or len(tab.modes) < 2:
            self.mode_switch.setVisible(False)
            return
        self.mode_switch.set_modes(tab.modes)
        self.mode_switch.set_mode(tab.mode_id)
        self.mode_switch.setVisible(True)

    # Status, theme and panel

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.file_tree.refresh_theme(dark)
        self.tab_bar.refresh_theme(dark)
        self.mode_switch.refresh_theme(dark)
        self.panel.refresh_theme(dark)
        for tab in self.open_tabs():
            tab.refresh_theme(dark)

    def _set_notice(self, message: str, success: bool = True) -> None:
        color = "#15803D" if success else "#A33A32"
        set_widget_stylesheet(self.notice_label, f"color: {color};")
        self.notice_label.setText(message)

    def _update_project_actions(self) -> None:
        has_project = self._project is not None
        self.run_button.setEnabled(has_project)
        # Reloading only means something while a run session accepts it.
        self.reload_button.setEnabled(
            has_project and self._running and self._can_reload
        )
        is_android = (self._project or {}).get("type") == "android"
        self.reload_button.setToolTip(
            "Rebuild the APK and restart the app on the emulator"
            if is_android
            else "Apply a hot reload to the running app"
        )

    def set_running(self, running: bool, can_reload: bool = False) -> None:
        """Keep the toolbar's run controls in sync with the run state."""
        self._running = running
        self._can_reload = can_reload
        if running:
            self.run_button.setText("Stop")
            self.run_button.setToolTip("Stop the running project (F5)")
        else:
            self.run_button.setText("Run")
            self.run_button.setToolTip("Run the project on the emulator (F5)")
        self._update_project_actions()

    # Panel

    def reveal_panel(self, tab: int | None = None) -> None:
        """Show the bottom panel, restoring the height it last had."""
        if tab is not None:
            self.panel.tabs.setCurrentIndex(tab)
        self.panel_toggle_button.setChecked(True)
        if not self.panel.isHidden():
            return
        height = max(self.panel.minimumHeight(), self._panel_height)
        total = self.body_splitter.height() or height * 3
        self.body_splitter.setSizes([max(total - height, 120), height])
        self.panel.setVisible(True)

    def hide_panel(self) -> None:
        sizes = self.body_splitter.sizes()
        if len(sizes) == 2 and sizes[1] > 0:
            self._panel_height = sizes[1]
        self.panel.setVisible(False)
        self.panel_toggle_button.setChecked(False)

    def toggle_panel(self) -> None:
        if self.panel.isHidden():
            self.reveal_panel()
        else:
            self.hide_panel()

    @property
    def panel_visible(self) -> bool:
        """True while the panel is shown, even if the page is not on screen."""
        return not self.panel.isHidden()

    def _on_panel_reveal_requested(self) -> None:
        self.reveal_panel(TAB_TERMINAL)

    def _update_status(self) -> None:
        tab = self.current_tab()
        self._sync_mode_switch(tab)
        if tab is None:
            self._content_stack.setCurrentWidget(self.empty_hint)
            self.file_status_label.setText("No file open")
            self.position_label.setText("")
            return
        self._content_stack.setCurrentWidget(self.tabs)
        self.file_status_label.setText(
            f"{tab.file_name}  ·  {tab.language.label}  ·  {tab.document.newline_label}"
        )
        # In Design mode there is no text cursor to report.
        self.position_label.setText(
            tab.cursor_summary() if tab.mode_id == MODE_CODE else ""
        )

    def _on_current_tab_changed(self, _index: int) -> None:
        self._update_status()

    def _on_tab_modified(self, tab: FileEditorTab) -> None:
        index = self.tabs.indexOf(tab)
        if index >= 0:
            self.tab_bar.set_dirty(index, tab.has_unsaved_changes())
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



