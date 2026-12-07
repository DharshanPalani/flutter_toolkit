"""The panel docked at the bottom of the editor.

The panel replaces the old floating "Project Console" window: problems, raw
output, the run session and the build checklist now live inside the main window
where a terminal belongs. Like the rest of :mod:`ui.panels` it only composes
dumb widgets and forwards their signals, so the host window still decides what
"Run" means.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui.panels.build_checklist import BuildChecklistPanel
from ui.panels.execution_status import ExecutionStatusPanel
from ui.panels.output_console import OutputConsolePanel
from ui.panels.run_controls import RunControlsPanel
from ui.theme import set_widget_stylesheet

TAB_PROBLEMS = 0
TAB_OUTPUT = 1
TAB_TERMINAL = 2
TAB_BUILD = 3

_STYLE = """
    QWidget#editorPanel {
        background-color: #F8F8F8;
        border-top: 1px solid #E5E5E5;
    }
    QWidget#editorPanel QWidget#panelPage {
        background-color: #F8F8F8;
    }
    QWidget#editorPanel QLabel {
        background-color: transparent;
    }
    QTabWidget#panelTabs::pane {
        border: none;
        background-color: #F8F8F8;
    }
    QTabWidget#panelTabs QTabBar {
        background-color: transparent;
    }
    QTabWidget#panelTabs QTabBar::tab {
        background-color: transparent;
        color: #616161;
        border: none;
        border-bottom: 1px solid transparent;
        padding: 5px 9px;
        margin-right: 1px;
        font-size: 11px;
        font-weight: 600;
    }
    QTabWidget#panelTabs QTabBar::tab:hover {
        color: #242424;
    }
    QTabWidget#panelTabs QTabBar::tab:selected {
        color: #242424;
        border-bottom: 1px solid #2563EB;
    }
    QPushButton#panelActionButton {
        background-color: transparent;
        color: #616161;
        border: none;
        font-size: 11px;
        padding: 2px 6px;
    }
    QPushButton#panelActionButton:hover {
        color: #242424;
    }
    QLabel#panelPlaceholder {
        color: #8C8C8C;
        font-size: 12px;
    }
"""

_TAB_LABELS = ("PROBLEMS", "OUTPUT", "TERMINAL", "BUILD")


class EditorPanel(QWidget):
    """Bottom panel: problems, output, run session and build progress."""

    run_project_clicked = Signal()
    reload_project_clicked = Signal()
    restart_project_clicked = Signal()
    open_project_clicked = Signal()
    close_requested = Signal()
    reveal_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("editorPanel")
        set_widget_stylesheet(self, _STYLE)
        self.setMinimumHeight(120)

        self._project: dict | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("panelTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setCornerWidget(self._build_actions(), Qt.Corner.TopRightCorner)
        layout.addWidget(self.tabs, 1)

        self.problems_hint = QLabel(
            "No problems have been detected in the workspace."
        )
        self.problems_hint.setObjectName("panelPlaceholder")
        self.problems_hint.setWordWrap(True)
        self.problems_hint.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.tabs.addTab(
            self._padded(self.problems_hint), _TAB_LABELS[TAB_PROBLEMS]
        )

        self.output_console = OutputConsolePanel(show_heading=False)
        self.tabs.addTab(self.output_console, _TAB_LABELS[TAB_OUTPUT])

        self.controls = RunControlsPanel()
        self.controls.run_clicked.connect(self.run_project_clicked)
        self.controls.reload_clicked.connect(self.reload_project_clicked)
        self.controls.restart_clicked.connect(self.restart_project_clicked)
        self.controls.open_in_vscode_clicked.connect(self.open_project_clicked)
        self.status_panel = ExecutionStatusPanel()

        terminal = QWidget()
        terminal.setObjectName("panelPage")
        terminal_layout = QVBoxLayout(terminal)
        terminal_layout.setContentsMargins(12, 10, 12, 10)
        terminal_layout.setSpacing(10)
        terminal_layout.addWidget(self.controls)
        terminal_layout.addWidget(self.status_panel)
        terminal_layout.addStretch(1)
        self.tabs.addTab(terminal, _TAB_LABELS[TAB_TERMINAL])

        self.checklist = BuildChecklistPanel()
        self.build_hint = QLabel("Run the project to see its build steps here.")
        self.build_hint.setObjectName("panelPlaceholder")

        build = QWidget()
        build.setObjectName("panelPage")
        build_layout = QVBoxLayout(build)
        build_layout.setContentsMargins(12, 10, 12, 10)
        build_layout.setSpacing(8)
        build_layout.addWidget(self.build_hint)
        build_layout.addWidget(self.checklist)
        build_layout.addStretch(1)
        self.tabs.addTab(build, _TAB_LABELS[TAB_BUILD])

        self.tabs.setCurrentIndex(TAB_TERMINAL)
        self.set_project(None)

    # Construction helpers

    def _build_actions(self) -> QWidget:
        actions = QWidget()
        layout = QHBoxLayout(actions)
        layout.setContentsMargins(0, 2, 8, 0)
        layout.setSpacing(2)

        self.clear_button = self._action_button(
            "Clear", "Clear the output log."
        )
        self.clear_button.clicked.connect(self.clear_output)
        layout.addWidget(self.clear_button)

        self.close_button = self._action_button(
            "\u00d7", "Hide the panel (Ctrl+J)."
        )
        self.close_button.clicked.connect(self.close_requested)
        layout.addWidget(self.close_button)
        return actions

    def _action_button(self, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("panelActionButton")
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(22)
        return button

    @staticmethod
    def _padded(widget: QWidget, horizontal: int = 14, vertical: int = 12) -> QWidget:
        container = QWidget()
        container.setObjectName("panelPage")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(horizontal, vertical, horizontal, vertical)
        layout.setSpacing(0)
        layout.addWidget(widget)
        return container

    # Project API

    @property
    def project(self) -> dict | None:
        return self._project

    def set_project(self, project: dict | None) -> None:
        new_project = dict(project) if project else None
        same_project = self._is_same_project(new_project)
        self._project = new_project
        if not self._project:
            self.output_console.set_project_type("flutter")
            self.checklist.set_project_type("flutter")
            self.controls.set_project(None)
            self.status_panel.reset()
            self.build_hint.setVisible(True)
            self.tabs.setTabToolTip(TAB_TERMINAL, "")
            return

        name = (
            self._project.get("name")
            or Path(str(self._project.get("path", ""))).name
            or "Project"
        )
        project_path = str(self._project.get("path", ""))
        is_android = self._project.get("type", "flutter") == "android"
        project_type = "android" if is_android else "flutter"
        self.output_console.set_project_type(project_type)
        self.checklist.set_project_type(project_type)
        self.tabs.setTabToolTip(TAB_TERMINAL, f"{name} \u2014 {project_path}")
        if same_project:
            # Re-pointing at the same project must not wipe a live run.
            return
        self.controls.set_project(self._project)
        self.status_panel.reset()
        self.build_hint.setVisible(True)

    def _is_same_project(self, project: dict | None) -> bool:
        if self._project is None or project is None:
            return False
        return str(self._project.get("path", "")) == str(project.get("path", ""))

    # Run state API

    def set_running(self, running: bool, can_reload: bool = False) -> None:
        self.controls.set_running(running, can_reload)

    def set_status(self, message: str, success: bool = True) -> None:
        self.status_panel.set_message(message, success=success)

    def set_execution_status(self, phase: str, message: str) -> None:
        self.status_panel.set_phase(phase, message)
        self.checklist.update_for_phase(phase)
        self.build_hint.setVisible(self.checklist.row_count == 0)
        if phase == "stopping":
            self.controls.mark_stopping()

    def append_output(self, text: str) -> None:
        self.output_console.append(text)

    def clear_output(self) -> None:
        self.output_console.clear()

    @property
    def output_text(self) -> str:
        return self.output_console.text

    # Visibility

    def reveal(self) -> None:
        """Ask the page that hosts the panel to show and size it."""
        self.reveal_requested.emit()

    def is_open(self) -> bool:
        return not self.isHidden()

    def refresh_theme(self, dark: bool) -> None:
        """Re-apply the panel palette after a light/dark switch."""
        set_widget_stylesheet(self, _STYLE)
        self.update()
