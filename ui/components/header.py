from PySide6.QtWidgets import QHBoxLayout, QLabel

from ui.components.branding import create_logo_label


def create_header():
    header = QHBoxLayout()
    header.setSpacing(9)

    logo = create_logo_label(24)

    name = QLabel("Flutter Toolkit")
    name.setStyleSheet("""
        color: #171717;
        font-size: 15px;
        font-weight: bold;
    """)

    header.addWidget(logo)
    header.addWidget(name)
    header.addStretch()

    return header


def create_footer():
    footer = QLabel("Flutter Toolkit")
    footer.setStyleSheet("""
        color: #A3A3A3;
        font-size: 11px;
    """)
    return footer
