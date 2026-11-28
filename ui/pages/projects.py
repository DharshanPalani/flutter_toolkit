from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.components.header import create_footer, create_header


class ProjectPage(QWidget):
    create_project_clicked = Signal()
    choose_project_clicked = Signal()
    open_project_clicked = Signal()
    run_project_clicked = Signal()
    reload_project_clicked = Signal()

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(create_header())

        title = QLabel("Flutter Projects")
        title.setStyleSheet(
            "font-size: 24px; font-weight: bold; color: #171717;"
        )
        layout.addWidget(title)

        description = QLabel(
            "Create a project or continue working on an existing one."
        )
        description.setWordWrap(True)
        description.setStyleSheet("color: #737373; font-size: 12px;")
        layout.addWidget(description)

        project_buttons = QHBoxLayout()
        project_buttons.setSpacing(8)
        self.create_button = QPushButton("Create Project")
        self.create_button.setFixedHeight(38)
        self.choose_button = QPushButton("Open Existing Project")
        self.choose_button.setObjectName("secondaryButton")
        self.choose_button.setFixedHeight(38)
        project_buttons.addWidget(self.create_button)
        project_buttons.addWidget(self.choose_button)
        layout.addLayout(project_buttons)

        self.project_label = QLabel("No project selected")
        self.project_label.setWordWrap(True)
        self.project_label.setStyleSheet(
            "color: #404040; font-size: 12px; font-weight: bold;"
        )
        layout.addWidget(self.project_label)

        self.action_row = QHBoxLayout()
        self.action_row.setSpacing(8)
        self.open_button = QPushButton("Open Project")
        self.run_button = QPushButton("Run Project")
        self.reload_button = QPushButton("Reload Project")
        for button in (self.open_button, self.run_button, self.reload_button):
            button.setFixedHeight(38)
            self.action_row.addWidget(button)
        self.action_container = QWidget()
        self.action_container.setLayout(self.action_row)
        self.action_container.hide()
        layout.addWidget(self.action_container)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #737373; font-size: 12px;")
        layout.addWidget(self.status_label)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(250)
        self.output.setPlaceholderText("Flutter command output will appear here.")
        self.output.setStyleSheet(
            "background-color: #F9FAFB; border: 1px solid #E5E7EB; "
            "border-radius: 6px; color: #404040; font-family: Consolas; "
            "font-size: 10px;"
        )
        layout.addWidget(self.output, 1)

        layout.addWidget(create_footer())

        self.create_button.clicked.connect(self.create_project_clicked.emit)
        self.choose_button.clicked.connect(self.choose_project_clicked.emit)
        self.open_button.clicked.connect(self.open_project_clicked.emit)
        self.run_button.clicked.connect(self.run_project_clicked.emit)
        self.reload_button.clicked.connect(self.reload_project_clicked.emit)

    def set_project(self, project: dict | None):
        if project is None:
            self.project_label.setText("No project selected")
            self.project_label.setToolTip("")
            self.action_container.hide()
            self.set_running(False, False)
            return

        self.project_label.setText(f"{project['name']}  ·  {project['path']}")
        self.project_label.setToolTip(project["path"])
        self.action_container.show()
        self.set_running(False, False)

    def set_running(self, running: bool, can_reload: bool = False):
        self.run_button.setText("Stop Project" if running else "Run Project")
        self.reload_button.setEnabled(can_reload)
        self.create_button.setEnabled(not running)
        self.choose_button.setEnabled(not running)

    def set_status(self, message: str, success: bool = True):
        color = "#16A34A" if success else "#DC2626"
        self.status_label.setStyleSheet(
            f"color: {color}; font-size: 12px;"
        )
        self.status_label.setText(message)

    def append_output(self, text: str):
        if text:
            self.output.insertPlainText(text)
            self.output.ensureCursorVisible()

    def clear_output(self):
        self.output.clear()
