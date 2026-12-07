"""Run, reload and hot-restart controls for the selected project."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ui.theme import set_widget_stylesheet

_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #343434;
        border: 1px solid #BFDBFE;
        border-radius: 4px;
        font-size: 12px;
        font-weight: 500;
        padding: 0 12px;
        min-height: 30px;
    }
    QPushButton:hover {
        background-color: #DBEAFE;
    }
    QPushButton:disabled {
        color: #A3A3A3;
        border-color: #E5E7EB;
        background-color: #F8FAFC;
    }
    QPushButton#consoleRunButton {
        background-color: #2563EB;
        color: #FFFFFF;
        border-color: #2563EB;
        font-weight: 600;
    }
    QPushButton#consoleRunButton:hover {
        background-color: #1D4ED8;
        border-color: #1D4ED8;
    }
    QPushButton#consoleRunButton:disabled {
        background-color: #93B4F5;
        border-color: #93B4F5;
        color: #FFFFFF;
    }
"""


class RunControlsPanel(QWidget):
    """Buttons that start, stop and refresh a project run.

    The panel never talks to the controller directly: it only emits signals so
    the host window decides what a click means.
    """

    run_clicked = Signal()
    reload_clicked = Signal()
    restart_clicked = Signal()
    open_editor_clicked = Signal()
    open_in_vscode_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("runControls")
        set_widget_stylesheet(self, _STYLE)

        self._project: dict | None = None
        self._project_type = "flutter"
        self._running = False
        self._can_reload = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.run_button = self._button("Run Project", "consoleRunButton")
        self.run_button.setToolTip("Build and launch the project on the emulator.")
        self.run_button.clicked.connect(self.run_clicked)
        layout.addWidget(self.run_button)

        self.reload_button = self._button("Reload")
        self.reload_button.clicked.connect(self.reload_clicked)
        layout.addWidget(self.reload_button)

        self.restart_button = self._button("Hot Restart")
        self.restart_button.clicked.connect(self.restart_clicked)
        layout.addWidget(self.restart_button)

        layout.addStretch(1)

        self.editor_button = self._button("Open Editor")
        self.editor_button.setToolTip("Go back to the code editor.")
        self.editor_button.clicked.connect(self.open_editor_clicked)
        layout.addWidget(self.editor_button)

        self.open_button = self._button("Open in VS Code")
        self.open_button.setToolTip("Open the project folder in Visual Studio Code.")
        self.open_button.clicked.connect(self.open_in_vscode_clicked)
        layout.addWidget(self.open_button)

        self.set_project(None)

    def _button(self, text: str, object_name: str = "") -> QPushButton:
        button = QPushButton(text)
        if object_name:
            button.setObjectName(object_name)
        button.setFixedHeight(32)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    @property
    def project(self) -> dict | None:
        return self._project

    @property
    def project_type(self) -> str:
        return self._project_type

    @property
    def running(self) -> bool:
        return self._running

    def set_project(self, project: dict | None) -> None:
        self._project = dict(project) if project else None
        self._project_type = (project or {}).get("type", "flutter")
        is_android = self._project_type == "android"
        self.reload_button.setVisible(True)
        self.reload_button.setToolTip(
            "Rebuilds the APK and restarts the app on the emulator."
            if is_android
            else "Applies a hot reload to the running Flutter app."
        )
        self.restart_button.setVisible(not is_android)
        self.set_running(False, False)

    def set_running(self, running: bool, can_reload: bool = False) -> None:
        self._running = running
        self._can_reload = can_reload
        has_project = self._project is not None
        if running:
            can_stop = can_reload or self._project_type == "android"
            self.run_button.setText("Stop Project" if can_stop else "Cancel Run")
        else:
            self.run_button.setText("Run Project")
        self.run_button.setEnabled(has_project)
        self.reload_button.setEnabled(running and can_reload)
        self.restart_button.setEnabled(running and can_reload)
        self.editor_button.setEnabled(has_project)
        self.open_button.setEnabled(has_project and not running)

    def mark_stopping(self) -> None:
        self.run_button.setText("Stopping...")
        self.run_button.setEnabled(False)
