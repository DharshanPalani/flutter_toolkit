"""A standalone window with everything that happens while a project runs.

The window is deliberately thin: it composes the small panels from
:mod:`ui.panels` and forwards their signals.  Re-arranging the layout, moving it
into a dock, or swapping a panel only touches this module.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.panels.build_checklist import BuildChecklistPanel
from ui.panels.execution_status import ExecutionStatusPanel
from ui.panels.output_console import OutputConsolePanel
from ui.panels.run_controls import RunControlsPanel
from ui.theme import set_widget_stylesheet

_STYLE = """
    QWidget#projectConsole {
        background-color: #FFFFFF;
        color: #242424;
        font-family: "Segoe UI";
    }
    QWidget#projectConsole QLabel {
        background-color: transparent;
    }
    QWidget#consoleHeader {
        background-color: #EFF6FF;
        border-bottom: 1px solid #DBEAFE;
    }
    QLabel#consoleProjectTitle {
        color: #282828;
        font-size: 14px;
        font-weight: 650;
    }
    QLabel#consoleProjectPath {
        color: #77756F;
        font-size: 11px;
    }
    QPushButton#consoleCloseButton {
        background-color: #FFFFFF;
        color: #343434;
        border: 1px solid #BFDBFE;
        border-radius: 4px;
        font-size: 12px;
        font-weight: 500;
        padding: 0 12px;
    }
    QPushButton#consoleCloseButton:hover {
        background-color: #DBEAFE;
    }
    QWidget#consoleBody {
        background-color: #FFFFFF;
    }
"""


class ProjectConsoleWindow(QWidget):
    """Shows the run controls, build checklist and output of one project."""

    run_project_clicked = Signal()
    reload_project_clicked = Signal()
    restart_project_clicked = Signal()
    open_project_clicked = Signal()
    open_editor_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setObjectName("projectConsole")
        set_widget_stylesheet(self, _STYLE)
        self.setWindowTitle("Project Console")
        self.setMinimumSize(620, 520)
        self.resize(780, 640)

        self._project: dict | None = None
        self._placed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())

        body = QWidget()
        body.setObjectName("consoleBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 16, 18, 16)
        body_layout.setSpacing(12)

        self.controls = RunControlsPanel()
        self.controls.run_clicked.connect(self.run_project_clicked)
        self.controls.reload_clicked.connect(self.reload_project_clicked)
        self.controls.restart_clicked.connect(self.restart_project_clicked)
        self.controls.open_editor_clicked.connect(self.open_editor_clicked)
        self.controls.open_in_vscode_clicked.connect(self.open_project_clicked)
        body_layout.addWidget(self.controls)

        self.status_panel = ExecutionStatusPanel()
        body_layout.addWidget(self.status_panel)

        self.checklist = BuildChecklistPanel()
        body_layout.addWidget(self.checklist)

        self.output_console = OutputConsolePanel()
        body_layout.addWidget(self.output_console, 1)

        layout.addWidget(body, 1)
        self.set_project(None)

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("consoleHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 10, 16, 10)
        header_layout.setSpacing(12)

        text_column = QVBoxLayout()
        text_column.setContentsMargins(0, 0, 0, 0)
        text_column.setSpacing(1)

        self.project_title = QLabel("No project selected")
        self.project_title.setObjectName("consoleProjectTitle")
        text_column.addWidget(self.project_title)

        self.project_path = QLabel("Open a project to follow its build here.")
        self.project_path.setObjectName("consoleProjectPath")
        text_column.addWidget(self.project_path)
        header_layout.addLayout(text_column, 1)

        self.close_button = QPushButton("Close")
        self.close_button.setObjectName("consoleCloseButton")
        self.close_button.setFixedHeight(30)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip("Hide the project console.")
        self.close_button.clicked.connect(self.close)
        header_layout.addWidget(self.close_button)
        return header


    # Project API

    @property
    def project(self) -> dict | None:
        return self._project

    def set_project(self, project: dict | None) -> None:
        new_project = dict(project) if project else None
        same_project = self._is_same_project(new_project)
        self._project = new_project
        if not self._project:
            self.project_title.setText("No project selected")
            self.project_title.setToolTip("")
            self.project_path.setText("Open a project to follow its build here.")
            self.project_path.setToolTip("")
            self.setWindowTitle("Project Console")
            self.output_console.set_project_type("flutter")
            self.checklist.set_project_type("flutter")
            self.controls.set_project(None)
            self.status_panel.reset()
            return

        name = (
            self._project.get("name")
            or Path(str(self._project.get("path", ""))).name
            or "Project"
        )
        project_path = str(self._project.get("path", ""))
        is_android = self._project.get("type", "flutter") == "android"
        self.project_title.setText(name)
        self.project_title.setToolTip(project_path)
        self.project_path.setText(project_path)
        self.project_path.setToolTip(
            "Native Android (Java) project that builds with the bundled "
            "Gradle Wrapper."
            if is_android
            else "Flutter project."
        )
        self.setWindowTitle(f"{name} — Project Console")
        self.output_console.set_project_type("android" if is_android else "flutter")
        self.checklist.set_project_type("android" if is_android else "flutter")
        if same_project:
            # Re-showing the window must not wipe a live run's progress.
            return
        self.controls.set_project(self._project)
        self.status_panel.reset()

    def _is_same_project(self, project: dict | None) -> bool:
        if self._project is None or project is None:
            return False
        return str(self._project.get("path", "")) == str(project.get("path", ""))

    # Run state API (forwarded to the panels)

    def set_running(self, running: bool, can_reload: bool = False) -> None:
        self.controls.set_running(running, can_reload)

    def set_status(self, message: str, success: bool = True) -> None:
        self.status_panel.set_message(message, success=success)

    def set_execution_status(self, phase: str, message: str) -> None:
        self.status_panel.set_phase(phase, message)
        self.checklist.update_for_phase(phase)
        if phase == "stopping":
            self.controls.mark_stopping()

    def append_output(self, text: str) -> None:
        self.output_console.append(text)

    def clear_output(self) -> None:
        self.output_console.clear()

    def reveal(self) -> None:
        """Show the window in front of the main window, on first use only."""
        if not self._placed:
            self._placed = True
            self._place_over_parent()
        self.show()
        self.raise_()
        self.activateWindow()

    def _place_over_parent(self) -> None:
        """Center the console over the window that owns it."""
        anchor = self.parentWidget()
        if anchor is None or not anchor.isVisible():
            return
        anchor_geometry = anchor.frameGeometry()
        screen = anchor.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        width = min(self.width(), max(520, area.width() - 120))
        height = min(self.height(), max(400, area.height() - 120))
        self.resize(width, height)
        x = anchor_geometry.x() + (anchor_geometry.width() - width) // 2
        y = anchor_geometry.y() + (anchor_geometry.height() - height) // 2
        self.move(max(area.x(), x), max(area.y(), y))
