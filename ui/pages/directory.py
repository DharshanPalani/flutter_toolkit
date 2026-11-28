
import os
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit,
    QFileDialog
)
from PySide6.QtCore import Signal

from ui.components.header import create_header, create_footer


def _default_install_path() -> str:
    if Path("D:/").exists():
        return "D:/mobile_app_development"
    drive = os.path.splitdrive(os.getcwd())[0] or "C:"
    return f"{drive}/FlutterDev"


class DirectoryPage(QWidget):

    back_clicked = Signal()
    continue_clicked = Signal(str)

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)

        layout.addLayout(create_header())

        layout.addSpacing(8)

        step = QLabel("STEP 1 OF 3")
        step.setStyleSheet("""
            color: #2563EB;
            font-size: 10px;
            font-weight: bold;
            letter-spacing: 1px;
        """)

        layout.addWidget(step)

        title = QLabel("Where should Flutter live?")
        title.setStyleSheet("""
            font-size: 24px;
            font-weight: bold;
            color: #171717;
        """)

        description = QLabel(
            "Choose a location for your Flutter SDK. "
            "We'll keep everything organized in this directory."
        )
        description.setWordWrap(True)
        description.setStyleSheet("""
            color: #737373;
            font-size: 12px;
        """)

        layout.addWidget(title)
        layout.addWidget(description)

        layout.addSpacing(12)

        location_label = QLabel("INSTALLATION LOCATION")
        location_label.setStyleSheet("""
            color: #404040;
            font-size: 11px;
            font-weight: bold;
        """)

        layout.addWidget(location_label)

        # Path input
        path_row = QHBoxLayout()
        path_row.setSpacing(8)

        self.path_input = QLineEdit(_default_install_path())
        self.path_input.setFixedHeight(40)
        self.path_input.setPlaceholderText(
            "Select installation directory"
        )

        browse_button = QPushButton("Browse")
        browse_button.setFixedSize(82, 40)
        browse_button.clicked.connect(self.browse_directory)

        path_row.addWidget(self.path_input)
        path_row.addWidget(browse_button)

        layout.addLayout(path_row)

        # Information note
        info_row = QHBoxLayout()
        info_row.setSpacing(7)

        info_icon = QLabel("ⓘ")
        info_icon.setStyleSheet("""
            color: #737373;
            font-size: 14px;
        """)

        info_text = QLabel(
            "The directory will be created automatically "
            "if it doesn't exist."
        )
        info_text.setWordWrap(True)
        info_text.setStyleSheet("""
            color: #737373;
            font-size: 11px;
        """)

        info_row.addWidget(info_icon)
        info_row.addWidget(info_text, 1)

        layout.addLayout(info_row)

        layout.addStretch()

        # Navigation
        bottom_row = QHBoxLayout()

        back_button = QPushButton("Back")
        back_button.setObjectName("secondaryButton")
        back_button.setFixedSize(80, 40)
        back_button.clicked.connect(self.back_clicked.emit)

        continue_button = QPushButton("Continue  →")
        continue_button.setFixedSize(120, 40)
        continue_button.clicked.connect(self.continue_to_next)

        bottom_row.addWidget(back_button)
        bottom_row.addStretch()
        bottom_row.addWidget(continue_button)

        layout.addLayout(bottom_row)
        layout.addSpacing(8)
        layout.addWidget(create_footer())

    def browse_directory(self):
        directory = QFileDialog.getExistingDirectory(
            self,
            "Choose Flutter Installation Directory",
            self.path_input.text()
        )

        if directory:
            self.path_input.setText(directory)

    def continue_to_next(self):
        path = self.path_input.text().strip()

        if path:
            self.continue_clicked.emit(path)

    def get_installation_path(self):
        return self.path_input.text().strip()
