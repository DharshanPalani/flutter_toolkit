from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class SettingsPage(QWidget):
    back_clicked = Signal()
    refresh_emulators_clicked = Signal()

    def __init__(self):
        super().__init__()

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("settingsSidebar")
        sidebar.setFixedWidth(205)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(20, 20, 16, 18)
        sidebar_layout.setSpacing(12)

        sidebar_heading = QHBoxLayout()
        sidebar_heading.setContentsMargins(2, 0, 0, 0)
        sidebar_heading.setSpacing(8)

        self.back_button = QToolButton()
        self.back_button.setObjectName("settingsBackButton")
        self.back_button.setText("‹")
        self.back_button.setToolTip("Back to Projects")
        self.back_button.setAccessibleName("Back to Projects")
        self.back_button.setFixedSize(32, 32)
        self.back_button.clicked.connect(self.back_clicked.emit)
        sidebar_heading.addWidget(self.back_button)

        sidebar_title = QLabel("Settings")
        sidebar_title.setObjectName("settingsSidebarTitle")
        sidebar_title.setStyleSheet(
            "font-size: 16px; font-weight: 650; color: #242424;"
        )
        sidebar_heading.addWidget(sidebar_title)
        sidebar_heading.addStretch()
        sidebar_layout.addLayout(sidebar_heading)

        section_label = QLabel("TOOLS")
        section_label.setObjectName("settingsSectionLabel")
        section_label.setStyleSheet(
            "font-size: 10px; font-weight: 700; letter-spacing: 1px; "
            "color: #77756F; padding: 4px 8px; margin-top: 12px;"
        )
        sidebar_layout.addWidget(section_label)

        self.emulator_tab_button = QPushButton("Emulators")
        self.emulator_tab_button.setObjectName("settingsNavButton")
        self.emulator_tab_button.setCheckable(True)
        self.emulator_tab_button.setChecked(True)
        self.emulator_tab_button.setFixedHeight(40)
        sidebar_layout.addWidget(self.emulator_tab_button)
        sidebar_layout.addStretch()

        root.addWidget(sidebar)

        content = QWidget()
        content.setObjectName("settingsContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 24, 28, 24)
        content_layout.setSpacing(0)

        heading = QHBoxLayout()
        title = QLabel("Emulator management")
        title.setStyleSheet(
            "font-size: 20px; font-weight: 650; color: #242424;"
        )
        heading.addWidget(title, 1)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setObjectName("settingsRefreshButton")
        self.refresh_button.setFixedSize(82, 32)
        self.refresh_button.clicked.connect(self.refresh_emulators_clicked.emit)
        heading.addWidget(self.refresh_button)
        content_layout.addLayout(heading)

        description = QLabel(
            "Android Virtual Devices available to Flutter Toolkit."
        )
        description.setStyleSheet(
            "font-size: 12px; color: #77756F; margin: 8px 0 18px 0;"
        )
        content_layout.addWidget(description)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: #E5E7EB;")
        content_layout.addWidget(divider)
        content_layout.addSpacing(14)

        self.avd_home_label = QLabel("")
        self.avd_home_label.setWordWrap(True)
        self.avd_home_label.setStyleSheet(
            "font-size: 11px; color: #77756F; margin-bottom: 8px;"
        )
        content_layout.addWidget(self.avd_home_label)

        self.emulator_list = QListWidget()
        self.emulator_list.setStyleSheet("""
            QListWidget {
                background-color: #FFFFFF;
                border: 1px solid #E5E7EB;
                border-radius: 6px;
                color: #242424;
                font-size: 13px;
                padding: 4px;
            }
            QListWidget::item {
                padding: 11px 10px;
                border-bottom: 1px solid #F3F4F6;
            }
        """)
        content_layout.addWidget(self.emulator_list, 1)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "font-size: 12px; color: #77756F; margin-top: 10px;"
        )
        content_layout.addWidget(self.status_label)
        root.addWidget(content, 1)

        self.setStyleSheet("""
            QWidget#settingsSidebar {
                background-color: #F8FAFC;
                border-right: 1px solid #E5E7EB;
            }
            QWidget#settingsSidebar QLabel {
                background-color: transparent;
            }
            QWidget#settingsContent {
                background-color: #FFFFFF;
            }
            QPushButton#settingsNavButton {
                background-color: transparent;
                color: #404040;
                border: none;
                border-radius: 5px;
                font-size: 12px;
                font-weight: 600;
                text-align: left;
                padding: 0 12px;
            }
            QPushButton#settingsNavButton:checked {
                background-color: #EAF2FF;
                color: #1D4ED8;
            }
            QToolButton#settingsBackButton {
                background-color: transparent;
                color: #404040;
                border: 1px solid transparent;
                border-radius: 5px;
                font-size: 28px;
                padding-bottom: 4px;
            }
            QToolButton#settingsBackButton:hover {
                background-color: #F3F4F6;
                border-color: #E5E7EB;
            }
            QPushButton#settingsRefreshButton {
                background-color: #FFFFFF;
                color: #404040;
                border: 1px solid #D1D5DB;
                border-radius: 5px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#settingsRefreshButton:hover {
                background-color: #F9FAFB;
                border-color: #9CA3AF;
            }
        """)

    def set_emulators(self, names: list[str], avd_home: str | Path):
        avd_home = Path(avd_home)
        self.avd_home_label.setText(f"AVD location: {avd_home}")
        self.emulator_list.clear()
        for name in names:
            item = QListWidgetItem(name)
            item.setToolTip(str(avd_home / f"{name}.avd"))
            self.emulator_list.addItem(item)

        count = len(names)
        if count:
            self.status_label.setStyleSheet(
                "font-size: 12px; color: #77756F; margin-top: 10px;"
            )
            self.status_label.setText(
                f"{count} emulator{'s' if count != 1 else ''} available"
            )
        else:
            self.status_label.setStyleSheet(
                "font-size: 12px; color: #77756F; margin-top: 10px;"
            )
            self.status_label.setText("No emulators found in this location.")

    def set_error(self, message: str):
        self.emulator_list.clear()
        self.avd_home_label.clear()
        self.status_label.setStyleSheet(
            "font-size: 12px; color: #DC2626; margin-top: 10px;"
        )
        self.status_label.setText(message)
