from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.components.branding import create_logo_label
from ui.theme import set_widget_stylesheet


class ProjectHubPage(QWidget):
    create_project_clicked = Signal()
    choose_project_clicked = Signal()
    project_selected = Signal(dict)
    settings_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("projectHub")
        self.setStyleSheet("""
            QWidget#projectHub {
                background-color: #FFFFFF;
                color: #242424;
                font-family: "Segoe UI";
            }
            QWidget#projectSidebar {
                background-color: #EFF6FF;
                border-right: 1px solid #DBEAFE;
            }
            QWidget#projectHub QLabel {
                background-color: transparent;
            }
            QListWidget {
                background-color: transparent;
                border: none;
                outline: none;
                color: #343434;
                font-size: 13px;
            }
            QListWidget::item {
                padding: 10px 9px;
                border-radius: 4px;
            }
            QListWidget::item:hover {
                background-color: #E8F1FF;
            }
            QListWidget::item:selected {
                background-color: #DBEAFE;
                color: #242424;
            }
            QPushButton#hubActionButton {
                background-color: #FFFFFF;
                color: #252525;
                border: 1px solid #BFDBFE;
                border-radius: 6px;
                font-size: 13px;
                font-weight: 600;
                padding: 0 14px;
            }
            QPushButton#hubActionButton:hover {
                background-color: #EFF6FF;
                border-color: #60A5FA;
            }
            QPushButton#hubActionButton:pressed {
                background-color: #DBEAFE;
            }
            QPushButton#hubPrimaryButton {
                background-color: #2563EB;
                color: #FFFFFF;
                border: 1px solid #2563EB;
            }
            QPushButton#hubPrimaryButton:hover {
                background-color: #1D4ED8;
                border-color: #1D4ED8;
            }
            QPushButton#hubPrimaryButton:pressed {
                background-color: #1E40AF;
                border-color: #1E40AF;
            }
        """)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("projectSidebar")
        sidebar.setFixedWidth(250)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(18, 22, 14, 18)
        sidebar_layout.setSpacing(12)

        projects_heading = QLabel("PROJECTS")
        projects_heading.setStyleSheet(
            "font-size: 10px; font-weight: 700; letter-spacing: 1px; "
            "color: #77756F; margin-top: 4px;"
        )
        sidebar_layout.addWidget(projects_heading)

        self.project_list = QListWidget()
        self.project_list.setSpacing(2)
        self.project_list.itemClicked.connect(self._open_item)
        sidebar_layout.addWidget(self.project_list, 1)

        self.settings_button = QToolButton()
        self.settings_button.setObjectName("settingsIconButton")
        self.settings_button.setText("⚙")
        self.settings_button.setToolTip("Settings")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.setFixedSize(40, 40)
        self.settings_button.setStyleSheet("""
            QToolButton#settingsIconButton {
                background-color: #FFFFFF;
                color: #404040;
                border: 1px solid #BFDBFE;
                border-radius: 6px;
                font-family: "Segoe UI Symbol";
                font-size: 20px;
            }
            QToolButton#settingsIconButton:hover {
                background-color: #EFF6FF;
                border-color: #60A5FA;
            }
            QToolButton#settingsIconButton:pressed {
                background-color: #DBEAFE;
            }
        """)
        self.settings_button.clicked.connect(self.settings_clicked.emit)
        sidebar_layout.addWidget(
            self.settings_button,
            alignment=Qt.AlignmentFlag.AlignLeft,
        )

        root.addWidget(sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(46, 34, 46, 34)
        content_layout.setSpacing(0)

        brand_row = QHBoxLayout()
        self.logo_label = create_logo_label(24)
        self.brand_label = QLabel("Flutter Toolkit")
        self.brand_label.setStyleSheet(
            "font-size: 14px; font-weight: 700; color: #252525;"
        )
        brand_row.addWidget(self.logo_label)
        brand_row.addWidget(self.brand_label)
        brand_row.addStretch()
        content_layout.addLayout(brand_row)

        title = QLabel("Your projects")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        title.setStyleSheet("font-size: 23px; font-weight: 650; color: #242424;")
        content_layout.addStretch(1)
        content_layout.addWidget(title)

        description = QLabel("Pick up where you left off, or start something new.")
        description.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        description.setStyleSheet("font-size: 13px; color: #77756F; margin-top: 7px;")
        content_layout.addWidget(description)

        actions = QHBoxLayout()
        actions.setSpacing(14)
        actions.setContentsMargins(0, 30, 0, 0)
        actions.addStretch(1)

        self.choose_button = QPushButton("Open Existing Project")
        self.choose_button.setObjectName("hubPrimaryButton")
        self.choose_button.setFixedSize(190, 46)
        self.choose_button.clicked.connect(self.choose_project_clicked.emit)
        actions.addWidget(self.choose_button)

        self.create_button = QPushButton("Create New Project")
        self.create_button.setObjectName("hubActionButton")
        self.create_button.setFixedSize(190, 46)
        self.create_button.clicked.connect(self.create_project_clicked.emit)
        actions.addWidget(self.create_button)
        actions.addStretch(1)

        content_layout.addLayout(actions)
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.status_label.setStyleSheet("font-size: 12px; color: #77756F; margin-top: 18px;")
        content_layout.addWidget(self.status_label)
        content_layout.addStretch(1)
        root.addWidget(content, 1)

    def set_projects(
        self,
        projects: list[dict],
        active_project: dict | None = None,
    ):
        self.project_list.clear()
        for project in projects:
            item = QListWidgetItem(project["name"])
            item.setData(Qt.ItemDataRole.UserRole, project)
            item.setToolTip(project["path"])
            self.project_list.addItem(item)
            if (
                active_project is not None
                and project["path"] == active_project["path"]
            ):
                self.project_list.setCurrentItem(item)

    def set_status(self, message: str, success: bool = True):
        color = "#62645D" if success else "#A33A32"
        set_widget_stylesheet(
            self.status_label,
            f"font-size: 12px; color: {color}; margin-top: 18px;"
        )
        self.status_label.setText(message)

    def _open_item(self, item: QListWidgetItem):
        project = item.data(Qt.ItemDataRole.UserRole)
        if project is not None:
            self.project_selected.emit(project)
