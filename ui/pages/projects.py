from PySide6.QtCore import QElapsedTimer, Signal, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import set_widget_stylesheet


class ProjectPage(QWidget):
    back_clicked = Signal()
    open_project_clicked = Signal()
    run_project_clicked = Signal()
    reload_project_clicked = Signal()
    restart_project_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("projectWorkspace")
        self.setStyleSheet("""
            QWidget#projectWorkspace {
                background-color: #FFFFFF;
                color: #242424;
                font-family: "Segoe UI";
            }
            QWidget#projectWorkspace QLabel {
                background-color: transparent;
            }
            QWidget#workspaceToolbar {
                background-color: #EFF6FF;
                border-bottom: 1px solid #DBEAFE;
            }
            QPlainTextEdit {
                background-color: #F8FAFC;
                border: 1px solid #DBEAFE;
                border-radius: 4px;
                color: #343434;
                font-family: Consolas;
                font-size: 11px;
            }
            QLabel#runStatus {
                color: #62645D;
                font-size: 12px;
            }
            QLabel#runElapsed {
                color: #8A8983;
                font-size: 11px;
            }
            QLabel#checklistLabel {
                color: #62645D;
                font-size: 12px;
            }
            QLabel#checklistMarker {
                color: #8A8983;
                font-size: 13px;
                font-weight: 700;
            }
            QProgressBar#checklistActivity {
                background-color: #E5E7EB;
                border: none;
                border-radius: 2px;
                min-height: 4px;
                max-height: 4px;
            }
            QProgressBar#checklistActivity::chunk {
                background-color: #2563EB;
                border-radius: 2px;
            }
            QPushButton#workspaceSecondaryButton {
                background-color: #FFFFFF;
                color: #343434;
                border: 1px solid #BFDBFE;
                border-radius: 4px;
                font-size: 12px;
                font-weight: 500;
                padding: 0 12px;
            }
            QPushButton#workspaceSecondaryButton:hover {
                background-color: #DBEAFE;
            }
            QPushButton#runProjectButton {
                background-color: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 4px;
                font-size: 12px;
                font-weight: 600;
                padding: 0 18px;
            }
            QPushButton#runProjectButton:hover {
                background-color: #1D4ED8;
            }
            QPushButton#runProjectButton:pressed {
                background-color: #1E40AF;
            }
            QPushButton#runProjectButton:disabled {
                background-color: #93B4F5;
                color: #FFFFFF;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setObjectName("workspaceToolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(16, 10, 16, 10)
        toolbar_layout.setSpacing(10)

        self.back_button = QPushButton("‹  Projects")
        self.back_button.setObjectName("workspaceSecondaryButton")
        self.back_button.setFixedHeight(34)
        self.back_button.clicked.connect(self.back_clicked.emit)
        toolbar_layout.addWidget(self.back_button)

        self.project_label = QLabel("No project selected")
        self.project_label.setStyleSheet(
            "color: #282828; font-size: 14px; font-weight: 650;"
        )
        toolbar_layout.addWidget(self.project_label, 1)

        self.open_button = QPushButton("Open in VS Code")
        self.open_button.setObjectName("workspaceSecondaryButton")
        self.run_button = QPushButton("Run Project")
        self.run_button.setObjectName("runProjectButton")
        self.reload_button = QPushButton("Reload")
        self.reload_button.setObjectName("workspaceSecondaryButton")
        self.reload_button.setToolTip("Applies a hot reload to the running Flutter app.")
        self.restart_button = QPushButton("Hot Restart")
        self.restart_button.setObjectName("workspaceSecondaryButton")
        self.restart_button.setToolTip("Restarts the running Flutter app.")
        for button in (
            self.open_button,
            self.run_button,
            self.reload_button,
            self.restart_button,
        ):
            button.setFixedHeight(34)
            toolbar_layout.addWidget(button)
        layout.addWidget(toolbar)

        work_area = QWidget()
        work_layout = QVBoxLayout(work_area)
        work_layout.setContentsMargins(22, 20, 22, 14)
        work_layout.setSpacing(10)

        self.workspace_heading = QLabel("Workspace")
        self.workspace_heading.setStyleSheet(
            "font-size: 20px; font-weight: 650; color: #282828;"
        )
        work_layout.addWidget(self.workspace_heading)

        self.workspace_hint = QLabel(
            "Open the project in VS Code to edit."
        )
        self.workspace_hint.setStyleSheet("font-size: 12px; color: #77756F;")
        work_layout.addWidget(self.workspace_hint)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 6, 0, 0)
        status_row.setSpacing(9)

        self.status_label = QLabel("Ready to run")
        self.status_label.setObjectName("runStatus")
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label, 1)

        self.elapsed_label = QLabel("")
        self.elapsed_label.setObjectName("runElapsed")
        status_row.addWidget(self.elapsed_label)
        work_layout.addLayout(status_row)

        self.checklist = QWidget()
        self.checklist_layout = QVBoxLayout(self.checklist)
        self.checklist_layout.setContentsMargins(0, 2, 0, 0)
        self.checklist_layout.setSpacing(5)
        self.checklist.hide()
        self._checklist_rows = {}
        self._checklist_current = None
        work_layout.addWidget(self.checklist)

        self._run_elapsed = QElapsedTimer()
        self._execution_active = False
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._update_elapsed_label)
        work_layout.addStretch(1)

        output_heading = QLabel("OUTPUT")
        output_heading.setStyleSheet(
            "font-size: 10px; font-weight: 700; letter-spacing: 1px; color: #77756F;"
        )
        work_layout.addWidget(output_heading)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(250)
        self.output.setPlaceholderText("Flutter command output will appear here.")
        self.output.setMinimumHeight(140)
        work_layout.addWidget(self.output, 1)
        layout.addWidget(work_area, 1)

        self.open_button.clicked.connect(self.open_project_clicked.emit)
        self.run_button.clicked.connect(self.run_project_clicked.emit)
        self.reload_button.clicked.connect(self.reload_project_clicked.emit)
        self.restart_button.clicked.connect(self.restart_project_clicked.emit)
        self._has_project = False
        self._project_type = "flutter"
        self.set_project(None)

    def set_project(self, project: dict | None):
        if project is None:
            self._has_project = False
            self._project_type = "flutter"
            self.project_label.setText("No project selected")
            self.project_label.setToolTip("")
            self.workspace_heading.setText("Workspace")
            self.workspace_hint.setText("Open the project in VS Code to edit.")
            self.workspace_hint.setToolTip("")
            self.output.setPlaceholderText(
                "Flutter command output will appear here."
            )
            self.set_execution_status("idle", "Ready to run")
            self.set_running(False, False)
            self.open_button.setEnabled(False)
            self.run_button.setEnabled(False)
            self.reload_button.show()
            self.reload_button.setToolTip(
                "Applies a hot reload to the running Flutter app."
            )
            self.restart_button.show()
            return

        self._has_project = True
        self._project_type = project.get("type", "flutter")
        is_android = self._project_type == "android"
        self.project_label.setText(project["name"])
        self.project_label.setToolTip(project["path"])
        self.workspace_heading.setText(project["name"])
        self.workspace_hint.setText(project["path"])
        self.workspace_hint.setToolTip(
            "Native Android (Java) project that builds with the bundled Gradle Wrapper."
            if is_android
            else "Flutter project."
        )
        self.output.setPlaceholderText(
            "Gradle build output will appear here."
            if is_android
            else "Flutter command output will appear here."
        )
        self.reload_button.setVisible(True)
        self.reload_button.setToolTip(
            "Rebuilds the APK and restarts the app on the emulator."
            if is_android
            else "Applies a hot reload to the running Flutter app."
        )
        self.restart_button.setVisible(not is_android)
        self.set_execution_status("idle", "Ready to run")
        self.open_button.setEnabled(True)
        self.run_button.setEnabled(True)
        self.set_running(False, False)

    def set_running(self, running: bool, can_reload: bool = False):
        if running:
            if can_reload or self._project_type == "android":
                self.run_button.setText("Stop Project")
            else:
                self.run_button.setText("Cancel Run")
        else:
            self.run_button.setText("Run Project")
        self.run_button.setEnabled(self._has_project)
        self.reload_button.setEnabled(running and can_reload)
        self.restart_button.setEnabled(running and can_reload)
        self.open_button.setEnabled(self._has_project and not running)
        self.back_button.setEnabled(not running)

    def set_status(self, message: str, success: bool = True):
        self.set_execution_status(
            "idle" if success else "failed",
            message,
        )

    def set_execution_status(self, phase: str, message: str):
        active = phase in {
            "checking_device",
            "selecting_emulator",
            "starting_emulator",
            "waiting_for_device",
            "checking_flutter",
            "resolving_dependencies",
            "building",
            "installing",
            "launching",
            "reloading",
            "restarting",
            "stopping",
        }
        if active:
            if not self._execution_active:
                self._run_elapsed.start()
                self._elapsed_timer.start()
                self._execution_active = True
            self._update_elapsed_label()
        else:
            if self._execution_active:
                elapsed = self._run_elapsed.elapsed() // 1000
                self._elapsed_timer.stop()
                self._execution_active = False
                if phase in ("failed", "cancelled", "stopped"):
                    self.elapsed_label.setText(
                        f"Finished in {elapsed // 60:02d}:{elapsed % 60:02d}"
                    )
                else:
                    self.elapsed_label.clear()
            elif phase == "idle":
                self.elapsed_label.clear()

        self._update_checklist(phase)
        color = (
            "#A33A32" if phase == "failed"
            else "#15803D" if phase == "running"
            else "#2563EB" if phase in ("reloading", "restarting")
            else "#62645D"
        )
        set_widget_stylesheet(self.status_label, f"color: {color};")
        self.status_label.setText(message)
        if phase == "stopping":
            self.run_button.setText("Stopping...")
            self.run_button.setEnabled(False)

    def _checklist_steps(self) -> dict[str, tuple[str, str]]:
        steps = {
            "checking_device": ("device", "Checking for Android emulator"),
            "selecting_emulator": ("selection", "Selecting Android emulator"),
            "starting_emulator": ("emulator", "Starting Android emulator"),
            "waiting_for_device": ("boot", "Waiting for Android emulator to start"),
            "resolving_dependencies": ("dependencies", "Resolving dependencies"),
            "building": ("build", "Building app with Gradle"),
            "installing": ("install", "Installing app on emulator"),
            "launching": ("launch", "Launching app on emulator"),
        }
        if self._project_type == "android":
            steps["building"] = ("build", "Building the APK with Gradle")
            steps["reloading"] = ("reload", "Reloading the app on the emulator")
            steps["stopping"] = ("stop", "Stopping run session")
        else:
            steps["checking_flutter"] = ("flutter", "Preparing Flutter app")
            steps["reloading"] = ("reload", "Applying hot reload")
            steps["restarting"] = ("restart", "Restarting app")
            steps["stopping"] = ("stop", "Stopping Flutter run session")
        return steps

    def _update_checklist(self, phase: str):
        steps = self._checklist_steps()

        if phase == "reloading" and self._project_type == "android":
            # Reloading re-runs the build, install, and launch steps from scratch.
            self._clear_checklist()

        if phase == "idle" or phase == "checking_device":
            self._clear_checklist()
        if phase == "running":
            self._set_checklist_row_state(self._checklist_current, "complete")
            self._checklist_current = None
            return
        if phase in ("failed", "cancelled", "stopped"):
            state = "failed" if phase == "failed" else "cancelled"
            self._set_checklist_row_state(self._checklist_current, state)
            self._checklist_current = None
            return

        step = steps.get(phase)
        if step is None:
            return
        key, label = step
        if key != self._checklist_current:
            self._set_checklist_row_state(self._checklist_current, "complete")
            self._add_checklist_row(key, label)
            self._checklist_current = key
        self._set_checklist_row_state(key, "active")
        self.checklist.show()

    def _add_checklist_row(self, key: str, label: str):
        row = QWidget(self.checklist)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        marker = QLabel("·")
        marker.setObjectName("checklistMarker")
        marker.setFixedWidth(14)
        row_layout.addWidget(marker)

        text = QLabel(label)
        text.setObjectName("checklistLabel")
        row_layout.addWidget(text, 1)

        activity = QProgressBar()
        activity.setObjectName("checklistActivity")
        activity.setRange(0, 0)
        activity.setTextVisible(False)
        activity.setFixedWidth(38)
        activity.hide()
        row_layout.addWidget(activity)

        self.checklist_layout.addWidget(row)
        self._checklist_rows[key] = (marker, text, activity)

    def _set_checklist_row_state(self, key: str | None, state: str):
        if key is None or key not in self._checklist_rows:
            return
        marker, text, activity = self._checklist_rows[key]
        activity.setVisible(state == "active")
        if state == "complete":
            marker.setText("✓")
            set_widget_stylesheet(
                marker,
                "color: #15803D; font-weight: 700;",
            )
            set_widget_stylesheet(text, "color: #15803D;")
        elif state == "failed":
            marker.setText("!")
            set_widget_stylesheet(
                marker,
                "color: #A33A32; font-weight: 700;",
            )
            set_widget_stylesheet(text, "color: #A33A32;")
        elif state == "cancelled":
            marker.setText("–")
            set_widget_stylesheet(marker, "color: #8A8983;")
            set_widget_stylesheet(text, "color: #8A8983;")
        else:
            marker.setText("●")
            set_widget_stylesheet(marker, "color: #2563EB;")
            set_widget_stylesheet(text, "color: #343434;")

    def _clear_checklist(self):
        while self.checklist_layout.count():
            item = self.checklist_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._checklist_rows.clear()
        self._checklist_current = None
        self.checklist.hide()

    def _update_elapsed_label(self):
        elapsed = self._run_elapsed.elapsed() // 1000
        self.elapsed_label.setText(
            f"{elapsed // 60:02d}:{elapsed % 60:02d} elapsed"
        )

    def append_output(self, text: str):
        if text:
            self.output.insertPlainText(text)
            self.output.ensureCursorVisible()

    def clear_output(self):
        self.output.clear()
