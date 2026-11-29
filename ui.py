
import sys
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel,
    QStackedWidget, QLineEdit, QFileDialog
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from app_config import get_logo_path
from ui.components.branding import create_logo_label


app = QApplication(sys.argv)

window = QWidget()
window.setWindowTitle("Flutter Installer")
window.setWindowIcon(QIcon(str(get_logo_path())))
window.setFixedSize(480, 410)

main_layout = QVBoxLayout(window)
main_layout.setContentsMargins(30, 26, 30, 24)

pages = QStackedWidget()
main_layout.addWidget(pages)


# -------------------------
# SHARED HEADER
# -------------------------

def create_header():
    header = QHBoxLayout()

    logo = create_logo_label(24)

    app_name = QLabel("Flutter Installer")
    app_name.setStyleSheet("""
        font-size: 15px;
        font-weight: bold;
        color: #171717;
    """)

    header.addWidget(logo)
    header.addWidget(app_name)
    header.addStretch()

    return header


def create_footer():
    footer = QLabel("Flutter Environment Setup · v1.0")
    footer.setStyleSheet("""
        color: #A3A3A3;
        font-size: 11px;
    """)
    return footer


# -------------------------
# PAGE 1 - WELCOME
# -------------------------

welcome_page = QWidget()
layout = QVBoxLayout(welcome_page)
layout.setContentsMargins(0, 0, 0, 0)
layout.setSpacing(14)

layout.addLayout(create_header())

title = QLabel("Get started with Flutter.")
title.setStyleSheet("""
    font-size: 25px;
    font-weight: bold;
    color: #202124;
""")

description = QLabel(
    "Set up your Android and Flutter development "
    "environment in a few simple steps."
)
description.setWordWrap(True)
description.setStyleSheet("""
    color: #777777;
    font-size: 13px;
""")

layout.addSpacing(18)
layout.addWidget(title)
layout.addWidget(description)
layout.addStretch()

install_button = QPushButton("Install Flutter")
install_button.setFixedHeight(44)

layout.addWidget(install_button)
layout.addSpacing(8)
layout.addWidget(create_footer())


# -------------------------
# PAGE 2 - INSTALLATION LOCATION
# -------------------------

directory_page = QWidget()
layout = QVBoxLayout(directory_page)
layout.setContentsMargins(0, 0, 0, 0)
layout.setSpacing(12)

layout.addLayout(create_header())

# Step indicator
step = QLabel("STEP 1 OF 3")
step.setStyleSheet("""
    color: #2563EB;
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 1px;
""")

layout.addSpacing(14)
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
    line-height: 18px;
""")

layout.addWidget(title)
layout.addWidget(description)

layout.addSpacing(12)

# Location label
location_label = QLabel("INSTALLATION LOCATION")
location_label.setStyleSheet("""
    color: #404040;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.5px;
""")

layout.addWidget(location_label)

# Path input + Browse button
path_row = QHBoxLayout()
path_row.setSpacing(8)

path_input = QLineEdit("D:/flutter")
path_input.setFixedHeight(42)
path_input.setPlaceholderText("Select installation directory")

browse_button = QPushButton("Browse")
browse_button.setFixedSize(82, 42)

path_row.addWidget(path_input)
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

# Bottom navigation
bottom_row = QHBoxLayout()

back_button = QPushButton("Back")
back_button.setObjectName("secondaryButton")
back_button.setFixedSize(80, 40)

bottom_row.addWidget(back_button)
bottom_row.addStretch()

continue_button = QPushButton("Continue  →")
continue_button.setFixedSize(120, 40)

bottom_row.addWidget(continue_button)

layout.addLayout(bottom_row)
layout.addSpacing(8)
layout.addWidget(create_footer())


# -------------------------
# NAVIGATION
# -------------------------

pages.addWidget(welcome_page)
pages.addWidget(directory_page)


def go_to_directory():
    pages.setCurrentWidget(directory_page)


def go_back():
    pages.setCurrentWidget(welcome_page)


def browse_directory():
    directory = QFileDialog.getExistingDirectory(
        window,
        "Choose Flutter Installation Directory",
        path_input.text()
    )

    if directory:
        path_input.setText(directory)


def continue_installation():
    directory = path_input.text().strip()

    if not directory:
        path_input.setFocus()
        return

    print("Flutter installation directory:", directory)

    # Next step will go here.


install_button.clicked.connect(go_to_directory)
back_button.clicked.connect(go_back)
browse_button.clicked.connect(browse_directory)
continue_button.clicked.connect(continue_installation)


# -------------------------
# STYLING
# -------------------------

window.setStyleSheet("""
    QWidget {
        background-color: #FFFFFF;
        font-family: "Segoe UI";
    }

    QPushButton {
        background-color: #2563EB;
        color: white;
        border: none;
        border-radius: 6px;
        font-size: 13px;
        font-weight: bold;
    }

    QPushButton:hover {
        background-color: #1D4ED8;
    }

    QPushButton:pressed {
        background-color: #1E40AF;
    }

    QPushButton#secondaryButton {
        background-color: #F3F4F6;
        color: #404040;
    }

    QPushButton#secondaryButton:hover {
        background-color: #E5E7EB;
    }

    QLineEdit {
        background-color: #FFFFFF;
        border: 1px solid #D4D4D4;
        border-radius: 6px;
        padding: 0px 11px;
        color: #262626;
        font-size: 13px;
        selection-background-color: #2563EB;
    }

    QLineEdit:focus {
        border: 1px solid #2563EB;
    }
""")


window.show()
sys.exit(app.exec())
